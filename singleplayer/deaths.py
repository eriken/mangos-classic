#!/usr/bin/env python3
"""Sum up the world bots' deaths from <root>/server/logs/deaths.csv, our measure of how well they get on.

Usage: singleplayer/deaths.py [--hours N] [--bot NAME] [--top N]
  --hours N   only the last N hours (default: everything in the file)
  --bot NAME  list that bot's deaths one by one
  --top N     rows per table (default 10)

The file is written by playerbots (AiPlayerbot.AllowedLogFiles = deaths.csv) and appended to across restarts.
Test bots die there too; only bots on the random-bot accounts that aren't made for a test count. Lines from before 2026-12-21 12:30 lack the killer.
"""
import argparse
import collections
import csv
import datetime
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
LOG = os.path.join(ROOT, "server", "logs", "deaths.csv")
MYSQL = "/opt/homebrew/opt/mysql@8.4/bin/mysql"
ATTACKERS_COUNTED = datetime.datetime(2026, 12, 22, 10, 6, 30)
CLASSES = {1: "warrior", 2: "paladin", 3: "hunter", 4: "rogue", 5: "priest", 7: "shaman", 8: "mage", 9: "warlock", 11: "druid"}


def world_bots():
    # World bots are on the random-bot accounts like test bots, which are marked as temporary.
    sql = ("select c.name from characters c join classicrealmd.account a on a.id = c.account where a.username like 'RNDBOT%' "
           "and not exists (select 1 from ai_playerbot_random_bots t where t.bot = c.guid and t.event = 'temporary')")
    out = subprocess.run([MYSQL, "-umangos", "-N", "classiccharacters", "-e", sql],
                         env={**os.environ, "MYSQL_PWD": "mangos"}, capture_output=True, text=True, check=True).stdout
    return set(out.split())


def read_deaths(names):
    """World bot deaths in the log, oldest first, and when the log begins (its first line, whoever died)."""
    deaths, begins = [], None
    if not os.path.exists(LOG):
        return deaths, begins
    with open(LOG, newline="") as f:
        for row in csv.reader(f):
            if len(row) < 14:
                continue
            at = datetime.datetime.strptime(row[0][:19], "%Y-%m-%d %H:%M:%S")
            begins = begins or at
            if row[1] not in names:
                continue
            extra = row[14:18] if len(row) >= 18 else ["", "0", "0", ""]
            killer = extra[0] and f"{extra[0]} ({extra[1]})"
            how = extra[3]
            if how in ("exhaustion", "drowning", "fall", "lava", "slime", "fire"):
                cause = how
            else:
                cause = killer or (row[6] if row[6] != "none" else "unknown")
            deaths.append({"at": at, "bot": row[1], "class": CLASSES.get(int(row[3]), row[3]), "level": int(float(row[4])),
                           "zone": row[11], "doing": row[12], "cause": cause, "how": how,
                           "attackers": int(row[10] or 0) + 1})
    return deaths, begins


def recent(hours=24):
    """How often each world bot died in the last hours; a bot that didn't is there too, with 0."""
    names = world_bots()
    start = datetime.datetime.now() - datetime.timedelta(hours=hours)
    return dict.fromkeys(names, 0) | collections.Counter(d["bot"] for d in read_deaths(names)[0] if d["at"] >= start)


def metrics(windows=(1, 6, 12, 24), top=5):
    """For the panel: per window of hours, the world bot deaths, per hour and per bot a day, over the part of the
    window the log covers; and the most frequent bots, zones and causes of the longest window."""
    names = world_bots()
    deaths, begins = read_deaths(names)
    now = datetime.datetime.now()
    out = {"bots": len(names), "log_begins": begins.strftime("%Y-%m-%d %H:%M") if begins else None, "windows": []}
    for hours in windows:
        start = now - datetime.timedelta(hours=hours)
        covered = (now - max(start, begins)).total_seconds() / 3600 if begins else 0
        n = sum(1 for d in deaths if d["at"] >= start)
        out["windows"].append({"hours": hours, "deaths": n, "covered": round(covered, 2),
                               "per_hour": round(n / covered, 2) if covered > 0 else None,
                               "per_bot_day": round(n / covered / len(names) * 24, 3) if covered > 0 and names else None})
    start = now - datetime.timedelta(hours=max(windows))
    recent = [d for d in deaths if d["at"] >= start]
    for key, field in (("bots", lambda d: f"{d['bot']} ({d['level']} {d['class']})"), ("zones", lambda d: d["zone"]),
                       ("causes", lambda d: d["cause"])):
        out["top_" + key] = collections.Counter(field(d) for d in recent).most_common(top)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--hours", type=float)
    p.add_argument("--bot")
    p.add_argument("--top", type=int, default=10)
    args = p.parse_args()
    if not os.path.exists(LOG):
        sys.exit("No deaths logged yet: " + LOG)

    names = world_bots()
    since = datetime.datetime.now() - datetime.timedelta(hours=args.hours) if args.hours else None
    deaths = [d for d in read_deaths(names)[0] if not since or d["at"] >= since]
    if not deaths:
        sys.exit("No world bot deaths" + (f" in the last {args.hours:g} hours." if since else "."))

    first, last = deaths[0]["at"], deaths[-1]["at"]
    hours = max((datetime.datetime.now() - (since or first)).total_seconds() / 3600, 1 / 60)
    bots = len(names)
    print(f"{len(deaths)} deaths of {len({d['bot'] for d in deaths})} world bots from {first:%d %b %H:%M} to {last:%H:%M}: "
          f"{len(deaths) / hours:.1f} an hour, {len(deaths) / hours / max(bots, 1) * 24:.2f} per bot a day")

    if args.bot:
        for d in deaths:
            if d["bot"].lower() == args.bot.lower():
                print(f"  {d['at']:%d %b %H:%M}  level {d['level']}  {d['zone']}  {d['cause']}  ({d['doing']})")
        return

    def table(title, key):
        print(f"\n{title}")
        for value, n in collections.Counter(key(d) for d in deaths).most_common(args.top):
            print(f"  {n:4}  {value}")

    table("Most deaths", lambda d: f"{d['bot']} ({d['level']} {d['class']})")
    table("Zones", lambda d: d["zone"])
    table("Causes", lambda d: d["cause"])
    table("Out to do", lambda d: d["doing"])
    # The count was always 0 in lines from before 2026-12-22 10:06.
    counted = [d for d in deaths if d["at"] >= ATTACKERS_COUNTED]
    if counted:
        print("\nCreatures on the bot when it died")
        for n, times in sorted(collections.Counter(d["attackers"] for d in counted).items()):
            print(f"  {times:4}  {n}  ({times / len(counted):.0%})")


if __name__ == "__main__":
    main()
