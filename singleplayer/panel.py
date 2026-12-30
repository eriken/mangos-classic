#!/usr/bin/env python3
"""A local web page to run the server and the bot tests, and to look up characters.

Usage: singleplayer/panel.py [--port <n>] [--open]
  --port   port on 127.0.0.1 (default 8090)
  --open   open the page in the browser

It only uses what the scripts use: server.sh, the remote console (ra.py), the list of tests that
bottest.sh keeps, and the server's log; characters and their gear come from the databases (panel_data.py),
their pictures and models from the game client (panel_art.py; WOW_DATA names its Data folder if it is not
~/Games/wow-1.12.1/client/Data). Stopping the panel (Ctrl-C) leaves the server and its tests running. It answers this computer only, and refuses requests that other websites make through the browser.
"""
import argparse
import json
import os
import re
import shutil
import signal
import socketserver
import struct
import subprocess
import sys
import threading

import time
import webbrowser
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

sys.dont_write_bytecode = True  # no __pycache__ in the repo
from job import Job  # noqa: E402
from panel_art import ART, FOLDER  # noqa: E402
from panel_auctions import Auctions
from panel_data import Data  # noqa: E402
from panel_metrics import BY, SPANS, Metrics  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("WOW_CLASSIC_ROOT") or os.path.dirname(os.path.dirname(HERE))
SERVER = os.path.join(ROOT, "server")
# When the first world bots began; the page shows the age of the world. For a fresh set (worldbots.sh --delete-all) set it anew.
WORLD_BEGAN = time.mktime(time.strptime("2026-12-19 13:41", "%Y-%m-%d %H:%M"))
LOG = os.path.join(SERVER, "logs", "mangosd-stdout.log")
CATALOG = os.path.join(SERVER, "logs", "bottest", "tests.txt")
BENILLA = os.path.join(ROOT, "benilla", "target", "release", "benilla")
SPECTATOR = "SPECTATOR"  # the account that watches, made by the server; its password is the same
NO_SPECTATOR = "The spectator is not in the game"
MAX_MATCHES = 200
MAX_TIMES = 20
MAX_EVENTS = 200  # kept per attempt


def run(args, timeout):
    """Returns (ok, output) of a command, stdout and stderr together."""
    try:
        done = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout,
                              stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return False, "%s did not answer within %d s" % (os.path.basename(args[0]), timeout)
    return done.returncode == 0, (done.stdout + done.stderr).strip()


def ra(*commands):
    return run([sys.executable, os.path.join(HERE, "ra.py"), *commands], 15)


def clock_time(t):
    """"15:04", with the date when that was not today. Not done in the page: a browser that hides its
    user's time zone would show UTC."""
    at = time.localtime(t)
    return time.strftime("%H:%M" if at[:3] == time.localtime()[:3] else "%d %b %H:%M", at)


# ---- the server's log ----

class TestLog:
    """Follows the server's log and keeps one record per test attempt. server.sh empties the log at
    each start, so the attempts are those since then."""

    QUEUED = re.compile(r"\[TestQueue\] .*? \| (\S+) \| queued (\S+), started (\S+)")
    START = re.compile(r"\[TestAction\] Bot (\S+) starting test: (\S+)(?: at (\d+))?")
    STEP = re.compile(r"\[TestAction\] Bot (\S+) cmd\[\d+\]: (.*?)(?: => .*)?$")
    OBSERVE = re.compile(r"\[TestAction\] Bot (\S+) observing test .*?, elapsed (\d+)s, (.*)")
    VERDICT = re.compile(r"\[TestAction\] Bot (\S+) test ([A-Z]+): (.*)")
    LIFE = re.compile(r"\[Test(Death|Revive|Boss)\] .*? \| (\S+) \| (.*)")
    PARTY = re.compile(r"\[TestParty\] .*? \| (\S+) \| \d+ bot\(s\): (.*)")
    MEMBER = re.compile(r"(\S+) (\d+) (.+?) (\w+) \((\d+/\d+/\d+)\)(?: (.+))?$")
    KILL = re.compile(r"(.+) killed \((\d+) of (\d+)\)")

    def __init__(self):
        self.reset(None)

    def reset(self, pid):
        self.pid = pid
        self.offset = 0
        self.ready = False
        self.attempts = []
        self.current = {}  # leader -> its running attempt
        self.times = {}  # leader of an attempt about to start -> when it was queued and started

    def update(self, pid):
        size = os.path.getsize(LOG) if os.path.exists(LOG) else 0
        if size < self.offset or (pid and pid != self.pid):
            self.reset(pid)
        if size == self.offset:
            return
        with open(LOG, "rb") as f:
            f.seek(self.offset)
            data = f.read(size - self.offset)
        end = data.rfind(b"\n") + 1  # leave a half-written line for next time
        self.offset += end
        for line in data[:end].split(b"\n"):
            if line.startswith(b"[Test"):
                self.read(line.decode("utf-8", "replace").rstrip())
            elif b"SERVER STARTUP TIME" in line:
                self.ready = True

    def read(self, line):
        if m := self.QUEUED.match(line):
            self.times[m[1]] = [int(time.mktime(time.strptime(t, "%Y-%m-%d_%H-%M-%S"))) for t in m.groups()[1:]]
            return
        if m := self.START.match(line):
            queued, started = self.times.pop(m[1], (None, None))
            attempt = {"queued": queued, "started": started, "id": len(self.attempts) + 1, "test": m[2], "leader": m[1], "verdict": None,
                       "message": "", "step": "starting", "elapsed": None, "since": int(m[3]) if m[3] else None, "party": [], "events": [],
                       "deaths": 0, "bosses": [], "boss_count": None, "now": {}}
            self.attempts.append(attempt)
            self.current[m[1]] = attempt
            return
        for pattern, use in ((self.OBSERVE, self.observe), (self.STEP, self.step), (self.LIFE, self.life),
                             (self.PARTY, self.party), (self.VERDICT, self.verdict)):
            if m := pattern.match(line):
                groups = m.groups()
                leader = groups[1] if pattern is self.LIFE else groups[0]
                if leader in self.current:
                    use(self.current[leader], *groups)
                return

    def step(self, attempt, _, text):
        attempt["step"] = text

    def observe(self, attempt, _, elapsed, rest):
        attempt["elapsed"] = int(elapsed)
        now = {"leader_alive": "alive: no" not in rest}
        if m := re.search(r"party: (\d+)/(\d+) alive, (\d+) in combat", rest):
            now.update(alive=int(m[1]), size=int(m[2]), fighting=int(m[3]))
        if m := re.search(r"goal (\d+) yd", rest):
            now["goal"] = int(m[1])
        if m := re.search(r"target: (.+?) HP=(\d+)%", rest):
            now.update(target=m[1], target_hp=int(m[2]))
        attempt["now"] = now

    def life(self, attempt, kind, _, text):
        at = re.search(r"(\d+)s into the test", text)
        if at:
            attempt["elapsed"] = max(attempt["elapsed"] or 0, int(at[1]))
        if kind == "Death":
            attempt["deaths"] += 1
        if kind == "Boss" and (m := self.KILL.match(text)):
            attempt["bosses"].append(m[1])
            attempt["boss_count"] = int(m[3])
            # The status line is up to 30 s old: without this the dead boss still shows as being fought.
            for key in ("target", "target_hp", "goal"):
                attempt["now"].pop(key, None)
            attempt["now"]["killed"] = m[1]
        text = re.sub(r",? \d+s into the test", "", text)
        attempt["events"].append({"kind": kind.lower(), "at": int(at[1]) if at else None, "text": text})
        del attempt["events"][:-MAX_EVENTS]

    def party(self, attempt, _, text):
        members = []
        for part in text.split(", "):
            if m := self.MEMBER.match(part):
                members.append({"name": m[1], "level": int(m[2]), "race": m[3], "class": m[4],
                                "talents": m[5], "role": m[6] or ""})
        attempt["party"] = members

    def verdict(self, attempt, leader, verdict, message):
        attempt["verdict"] = verdict
        attempt["message"] = message
        del self.current[leader]


# ---- the server's state ----

class Panel:
    PENDING = re.compile(r'  (waiting|in-flight|completed) x(\d+) (?:"(.*?)")?((?: (?:age|host|skips|queued)=\S+)*) (.+)$')

    def __init__(self):
        self.lock = threading.Lock()  # guards log, job and the cached state
        self.log = TestLog()
        self.job = None  # the last server.sh run: action, running, ok, output
        self.cached = None
        self.cached_at = 0
        self.catalog_lock = threading.Lock()
        self.watch_lock = threading.Lock()
        self.watching = None  # the benilla we started to watch a test

    @staticmethod
    def pid_of(name):
        try:
            with open(os.path.join(SERVER, "run", name + ".pid")) as f:
                pid = int(f.read())
            os.kill(pid, 0)
            return pid
        except (OSError, ValueError):
            return None

    def is_stopping(self, mangosd):
        """Whether server.sh, also one run in a terminal, is stopping this mangosd."""
        try:
            with open(os.path.join(SERVER, "run", "mangosd.stopping")) as f:
                return int(f.read()) == mangosd
        except (OSError, ValueError):
            return False

    def state(self):
        with self.lock:
            if self.cached is None or time.time() - self.cached_at > 0.8:
                self.cached = self.read_state()
                self.cached_at = time.time()
            return self.cached

    def read_state(self):
        mangosd, realmd = self.pid_of("mangosd"), self.pid_of("realmd")
        self.log.update(mangosd)
        job = dict(self.job) if self.job else None
        if job and job["running"]:
            status = {"start": "starting", "stop": "stopping", "restart": "restarting"}[job["action"]]
        elif mangosd and self.is_stopping(mangosd):
            status = "stopping"
        elif mangosd:
            status = "running" if self.log.ready else "starting"
        else:
            status = "stopped"
        out = {"server": {"status": status, "mangosd": mangosd, "realmd": realmd, "uptime": None, "world": WORLD_BEGAN}, "job": job,
               "waiting": [], "problem": None, "attempts": []}
        if mangosd:
            out["server"]["uptime"] = run(["ps", "-o", "etime=", "-p", str(mangosd)], 5)[1]

        hosts = None  # leaders of the tests that run, or None if the server could not say
        results = {}  # leader -> result of a test the server closed without a verdict in the log
        if status == "running":
            ok, reply = ra("rndbot runtest pending")
            if ok and "pendingTests" in reply:
                hosts = set()
                for line in reply.splitlines():
                    if not (m := self.PENDING.match(line)):
                        continue
                    host = re.search(r"host=(\S+)", m[4])
                    if m[1] == "waiting":
                        queued = re.search(r"queued=(\d+)", m[4])
                        out["waiting"].append({"test": m[5], "queued": clock_time(int(queued[1])) if queued else None})
                    elif m[1] == "in-flight" and host:
                        hosts.add(host[1])
                    elif m[1] == "completed" and host:
                        results[host[1]] = m[3] or ""
            elif not self.pid_of("mangosd") or self.is_stopping(mangosd):
                # It went down while it was being asked, which is no problem when it is meant to.
                out["server"]["status"] = "stopping"
            else:
                out["problem"] = "The server does not answer about its tests: " + reply

        for attempt in self.log.attempts:
            a = dict(attempt)
            if a["queued"]:
                late = a["started"] - a["queued"] >= 60
                a.update(queued=clock_time(a["queued"]), started=clock_time(a["started"]) if late else None)
            if a["verdict"]:
                a["state"] = "done"
            elif not mangosd:
                a.update(state="done", verdict="STOPPED", message="The server stopped before the test ended.")
            elif hosts is not None and a["leader"] in results and a["leader"] not in hosts:
                a.update(state="done", verdict="FAIL", message=results[a["leader"]])
            else:
                a["state"] = "running"
            out["attempts"].append(a)
        return out

    def forget(self):
        self.cached = None

    # ---- actions: each returns (ok, message) ----

    def server(self, action):
        if action not in ("start", "stop", "restart"):
            return False, "Unknown action."
        with self.lock:
            if self.job and self.job["running"]:
                return False, "The server is already busy: %s." % self.job["action"]
            self.job = {"action": action, "running": True, "ok": None, "output": ""}
            self.forget()
        threading.Thread(target=self.server_job, args=(self.job,)).start()
        return True, ""

    @staticmethod
    def server_job(job):
        # A session of its own, so that Ctrl-C on the panel does not reach the server it started.
        done = subprocess.run([os.path.join(HERE, "server.sh"), job["action"]], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                              start_new_session=True)
        job.update(ok=done.returncode == 0, output=done.stdout.strip())
        job["running"] = False

    def queue(self, test, times):
        if test not in self.catalog():
            return False, "There is no test called %s." % test
        if not isinstance(times, int) or not 1 <= times <= MAX_TIMES:
            return False, "Choose 1 to %d runs." % MAX_TIMES
        ok, reply = ra(*["rndbot runtest " + test] * times)
        with self.lock:
            self.forget()
        return ok and reply.count("Queued 1 test") == times, reply

    def cancel(self, test):
        # The command takes a prefix, so a name that others start with would cancel those too.
        waiting = [w["test"] for w in self.state()["waiting"]]
        if test != "*" and test not in waiting:
            return False, "That test is not waiting any more."
        others = {w for w in waiting if w != test and w.startswith(test)}
        if others:
            return False, "This would also cancel " + ", ".join(sorted(others)) + "."
        ok, reply = ra("rndbot runtest cancel " + test)
        with self.lock:
            self.forget()
        return ok and reply.startswith("Cancelled"), reply

    def stop_test(self, leader):
        if not any(a["leader"] == leader and a["state"] == "running" for a in self.state()["attempts"]):
            return False, "That test is not running any more."
        ok, reply = ra("rndbot runtest stop " + leader)
        with self.lock:
            self.forget()
        if not ok or not reply.startswith("Stopping"):
            return False, reply
        if reply.startswith("Stopping 0 "):
            return False, "That test is not running any more."
        return True, "Cancelling the test led by %s." % leader

    def watch(self, name):
        """Spectate a character and its group in benilla: in the one already open, else in a new one."""
        if not re.fullmatch(r"[A-Za-z]{2,12}", name):
            raise ValueError(name)
        with self.watch_lock:
            _, reply = ra("spectate " + name)
            if " watches " not in reply and NO_SPECTATOR not in reply:
                return False, reply.replace("Player not found!", name + " is not in the game.")
            if self.is_watching() and " watches " in reply:
                return True, "Switching the open benilla to %s." % name
            if not os.path.exists(BENILLA):
                return False, "benilla is not built yet: run cargo build --release -p benilla in its folder."
            self.stop_watching()
            home = os.path.join(SERVER, "watch")
            shutil.copytree(os.path.join(HERE, "addons"), os.path.join(home, "AddOns"), dirs_exist_ok=True)
            env = dict(os.environ, WOW_DATA=FOLDER, WOW_CHAR="Spectator", WOW_USER=SPECTATOR, WOW_PASS=SPECTATOR,
                       BENILLA_HOME=home,
                       WOW_UNATTENDED="1",  # picks the realm by itself, and reconnects
                       WOW_BG="0",  # but somebody looks at it: opens in front, and other windows can cover it
                       WOW_WIN="1280x800")
            try:
                self.watching = Job("watch", [BENILLA], home, os.path.join(SERVER, "logs", "watch-stdout.log"), env)
            except OSError as e:
                return False, str(e)
            with open(os.path.join(SERVER, "run", "watch.pid"), "w") as f:
                f.write(str(self.watching.pid))
            threading.Thread(target=self.spectate_from_start, args=(self.watching, name), daemon=True).start()
        return True, "Opening benilla to spectate %s." % name

    def spectate_from_start(self, benilla, name):
        """Point a benilla that is still starting at the character, as soon as the spectator is in the game.
        benilla could send the command itself (WOW_PROBE_CHAT), but then keeps its window above all others."""
        until = time.time() + 90
        while time.time() < until:
            time.sleep(0.5)
            with self.watch_lock:
                if self.watching is not benilla or not benilla.is_running():
                    return
                if NO_SPECTATOR not in ra("spectate " + name)[1]:
                    return

    def is_watching(self):
        if self.watching:
            return self.watching.is_running()
        pid = self.pid_of("watch")  # started by an earlier panel
        return bool(pid) and run(["ps", "-o", "comm=", "-p", str(pid)], 5)[1] == BENILLA

    def stop_watching(self):
        """The account can be in the game once, so a second benilla would throw out the first."""
        if self.watching:
            self.watching.stop(5)
            self.watching = None
        elif self.is_watching():
            os.kill(self.pid_of("watch"), signal.SIGTERM)
            time.sleep(1)

    # ---- the list of tests ----

    def catalog(self):
        with self.catalog_lock:
            binary = os.path.join(SERVER, "bin", "mangosd")
            have = os.path.exists(CATALOG) and os.path.getsize(CATALOG) > 0
            stale = not have or os.path.getmtime(CATALOG) < os.path.getmtime(binary)
            if stale and self.state()["server"]["status"] == "running":
                run([os.path.join(HERE, "bottest.sh"), "list", "--refresh"], 120)
                have = os.path.exists(CATALOG)
            if not have:
                return []
            with open(CATALOG, encoding="utf-8") as f:
                return f.read().splitlines()

    def search(self, query):
        words = query.lower().replace("_", " ").split()
        tests = self.catalog()
        found = [t for t in tests if all(w in t.lower().replace("_", " ") for w in words)]
        return {"total": len(tests), "found": len(found), "tests": found[:MAX_MATCHES]}


# ---- the web server ----

class Handler(BaseHTTPRequestHandler):
    panel = None
    data = None
    metrics = None
    auctions = None
    hosts = ()

    def log_message(self, *args):
        pass

    def reply(self, code, body, kind="application/json", keep="no-store"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", keep)
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        # Another site's name pointed at this address would carry its own Host.
        if self.headers.get("Host") in self.hosts:
            return True
        self.reply(403, {"error": "Open the panel at http://%s/." % self.hosts[0]})
        return False

    def do_GET(self):
        if not self.allowed():
            return
        path, _, query = self.path.partition("?")
        if path == "/":
            with open(os.path.join(HERE, "panel.html"), "rb") as f:
                self.reply(200, f.read(), "text/html")
        elif path == "/panel_model.js":
            with open(os.path.join(HERE, "panel_model.js"), "rb") as f:
                self.reply(200, f.read(), "text/javascript")
        elif path == "/art":
            self.art(parse_qs(query).get("file", [""])[0])
        elif path == "/api/state":
            self.reply(200, self.panel.state())
        elif path in ("/api/metrics", "/api/metrics/deaths"):
            self.measure(path.endswith("deaths"), parse_qs(query))
        elif re.fullmatch(r"/api/auctions/(alliance|horde|neutral)(/\d{1,9}-\d{1,9})?", path):
            self.auction_house(path.split("/")[3:], parse_qs(query))
        elif path == "/api/tests":
            self.reply(200, self.panel.search(parse_qs(query).get("q", [""])[0]))
        elif re.fullmatch(r"/api/acts/[A-Za-z]{2,12}", path):
            self.acts(path.split("/")[3])
        elif re.fullmatch(r"/api/(characters(/(\d{1,9}|[A-Za-z]{2,12}))?|items/\d{1,9})", path):
            self.look_up(path.split("/")[2:], parse_qs(query))
        else:
            self.reply(404, {"error": "Not found."})

    def art(self, name):
        """A picture or model from the game client, as it is in its archives."""
        try:
            found = self.data.client.read(name) if ART.fullmatch(name) else None
        except (OSError, struct.error, zlib.error) as e:
            return self.reply(500, {"error": "Can't read the game client: %s" % e})
        if found is None:
            return self.reply(404, {"error": "The game client has no such file."})
        self.reply(200, found, "application/octet-stream", "private, max-age=86400")

    def measure(self, one, query):
        """/api/metrics sums the world bots up; /api/metrics/deaths?by=zone&value=Westfall lists the deaths behind a row."""
        hours, group, faction, klass, by, value = (query.get(key, [""])[0][:100] for key in ("hours", "group", "faction", "class", "by", "value"))
        hours = int(hours) if hours.isdigit() and int(hours) in SPANS else 24
        if one and by not in BY:
            return self.reply(404, {"error": "Not found."})
        try:
            if one:
                self.reply(200, self.metrics.deaths(hours, group, faction, klass, by, value))
            else:
                self.reply(200, self.metrics.summary(hours, group, faction, klass))
        except (RuntimeError, OSError, subprocess.SubprocessError, ValueError) as e:
            self.reply(500, {"error": "Can't read the logs: %s" % e})

    def auction_house(self, path, query):
        """/api/auctions/horde?view=sale|listed|sold is a page of that house; with an item's number and suffix after it, that one."""
        view, words, kind, quality, seller, sort, order, start = (
            query.get(key, [""])[0][:100] for key in ("view", "q", "kind", "quality", "seller", "sort", "order", "from"))
        try:
            if len(path) == 2:
                found = self.auctions.one(path[0], *map(int, path[1].split("-")))
                return self.reply(200, found) if found else self.reply(404, {"error": "There is no such item."})
            self.reply(200, self.auctions.browse(path[0], view if view in ("listed", "sold") else "sale", words, kind, quality, seller, sort,
                                                 order == "desc", int(start) if re.fullmatch("[0-9]{1,6}", start) else 0))
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
            self.reply(500, {"error": str(e)})

    def acts(self, name):
        """/api/acts/<name> is what that bot did lately. The server keeps it in memory: gone after a restart."""
        ok, reply = ra("rndbot recent " + name)
        if not ok:
            return self.reply(503, {"error": "The server is not running."})
        try:
            self.reply(200, {"acts": self.data.acts(reply.splitlines()), "online": "No such bot online" not in reply})
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
            self.reply(500, {"error": str(e)})

    def look_up(self, path, query):
        """/api/characters searches, a page at a time (from=100 for the second); with a number or a name after it, that one. /api/items/<number> is the tooltip of one."""
        words, who, race, klass, faction, start, sort, order = (
            query.get(key, [""])[0][:100] for key in ("q", "who", "race", "class", "faction", "from", "sort", "order"))
        try:
            if len(path) == 2:
                found = (self.data.character if path[0] == "characters" else self.data.item)(path[1])
            else:
                found = self.data.characters(words, who, race, klass, faction, int(start) if re.fullmatch("[0-9]{1,6}", start) else 0,
                                             sort, order == "desc")
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
            return self.reply(500, {"error": str(e)})
        self.reply(200, found) if found else self.reply(404, {"error": "There is no such %s any more." % path[0][:-1]})

    def do_POST(self):
        if not self.allowed():
            return
        # A browser lets another site send this header only with our permission, which we never give.
        if self.headers.get("X-Panel") != "1":
            return self.reply(403, {"error": "Only the panel's own page can do this."})
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 10000)))
            if self.path == "/api/server":
                ok, message = self.panel.server(body["action"])
            elif self.path == "/api/run":
                ok, message = self.panel.queue(body["test"], body["times"])
            elif self.path == "/api/cancel":
                ok, message = self.panel.cancel(body["test"])
            elif self.path == "/api/stop-test":
                ok, message = self.panel.stop_test(body["leader"])
            elif self.path == "/api/watch":
                ok, message = self.panel.watch(body["name"])
            else:
                return self.reply(404, {"error": "Not found."})
        except (ValueError, KeyError, TypeError):
            return self.reply(400, {"error": "Bad request."})
        self.reply(200 if ok else 409, {"message": message} if ok else {"error": message})


class WebServer(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        # HTTPServer looks up the name of its address here. Nothing uses it, but macOS may ask the
        # local network: a permission prompt for "Python", and a start that takes half a minute.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def main():
    parser = argparse.ArgumentParser(description="A local web page for the server, the bot tests and characters.")
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument("--open", action="store_true", help="open the page in the browser")
    args = parser.parse_args()
    Handler.panel = Panel()
    Handler.data = Data(os.path.join(SERVER, "data", "dbc"))
    Handler.metrics = Metrics(Handler.data)
    Handler.auctions = Auctions(Handler.data)
    Handler.hosts = ("127.0.0.1:%d" % args.port, "localhost:%d" % args.port)
    try:
        web = WebServer(("127.0.0.1", args.port), Handler)
    except OSError as e:
        sys.exit("panel.py: can't use port %d: %s" % (args.port, e.strerror))
    url = "http://127.0.0.1:%d/" % args.port
    print("Panel: %s (Ctrl-C stops the panel, not the server)" % url, flush=True)
    if args.open:
        webbrowser.open(url)
    try:
        web.serve_forever()
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
