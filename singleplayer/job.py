#!/usr/bin/env python3
"""Start a program as a launchd job of its own, and print its process id.

Usage: singleplayer/job.py <name> <folder> <log> <program> [argument...]

macOS keeps the programs an app starts together, also those started by a shell in it. After an app has updated itself, the
ones it left behind form a group that macOS clears away as soon as its last window closes: on 2026-12-30 closing the client
opened by the panel's Watch button stopped the panel, realmd and mangosd at once. A launchd job is in nobody's group.
The job lasts until the program ends: nothing starts it again, not even a login. Its definition is <root>/server/run/<name>.plist.
"""
import os
import plistlib
import shutil
import signal
import subprocess
import sys
import time

ROOT = os.environ.get("WOW_CLASSIC_ROOT") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PASSED_ON = ("PATH", "HOME", "USER", "LOGNAME", "SHELL", "TMPDIR", "LANG", "LC_", "MYSQL_", "PYENV_", "WOW_", "BENILLA_", "RA_")  # not the whole shell


def launchctl(*args):
    return subprocess.run(["launchctl", *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, errors="replace")


class Job:
    def __init__(self, name, command, folder, log, env=None):
        label = "wow-classic." + name
        domain = "gui/%d" % os.getuid()
        program = shutil.which(command[0]) or os.path.join(folder, command[0])
        plist = os.path.join(ROOT, "server", "run", name + ".plist")
        with open(log, "w"):  # launchd appends
            pass
        # launchd's own limits are low: 256 open files, and less processor and disk time for what isn't interactive.
        with open(plist, "wb") as f:
            plistlib.dump({"Label": label, "ProgramArguments": [os.path.abspath(program), *command[1:]],
                           "WorkingDirectory": folder, "StandardOutPath": log, "StandardErrorPath": log,
                           "EnvironmentVariables": {k: v for k, v in (env or os.environ).items() if k.startswith(PASSED_ON)},
                           "RunAtLoad": True, "KeepAlive": False, "AbandonProcessGroup": True,
                           "ProcessType": "Interactive", "SoftResourceLimits": {"NumberOfFiles": 10240}}, f)
        os.chmod(plist, 0o600)
        launchctl("bootout", domain + "/" + label)  # the last one: it has ended, but launchd still knows it
        for _ in range(20):  # and may need a moment to forget it
            done = launchctl("bootstrap", domain, plist)
            if done.returncode == 0:
                break
            time.sleep(0.25)
        else:
            raise OSError("launchd did not take %s: %s" % (name, done.stdout.strip()))
        for _ in range(40):
            for line in launchctl("print", domain + "/" + label).stdout.splitlines():
                if line.strip().startswith("pid = "):
                    self.pid = int(line.split("=")[1])
                    return
            time.sleep(0.05)
        raise OSError("%s ended at once (log: %s)" % (name, log))

    def is_running(self):
        try:
            os.kill(self.pid, 0)
            return True
        except OSError:
            return False

    def stop(self, seconds):
        for sig in (signal.SIGTERM, signal.SIGKILL):
            until = time.time() + seconds
            while self.is_running() and time.time() < until:
                if sig:
                    os.kill(self.pid, sig)
                    sig = 0
                time.sleep(0.1)


if __name__ == "__main__":
    if len(sys.argv) < 5:
        sys.exit(__doc__)
    try:
        print(Job(sys.argv[1], sys.argv[4:], os.path.abspath(sys.argv[2]), os.path.abspath(sys.argv[3])).pid)
    except OSError as e:
        sys.exit("job.py: %s" % e)
