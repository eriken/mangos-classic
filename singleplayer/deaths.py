#!/usr/bin/env python3
"""Sum up the world bots' deaths from <root>/server/logs/deaths.csv, our measure of how well they get on.

Usage: singleplayer/deaths.py [--hours N] [--bot NAME] [--top N]
  --hours N   only the last N hours (default: everything in the file)
  --bot NAME  list that bot's deaths one by one
  --top N     rows per table (default 10)

The file is written by playerbots (AiPlayerbot.AllowedLogFiles = deaths.csv) and appended to across restarts.
Test bots die there too; they are deleted after their test, so only names still in the characters database
count, which leaves the world bots. Lines from before 2026-12-21 12:30 lack the killer.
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
CLASSES = {1: "warrior", 2: "paladin", 3: "hunter", 4: "rogue", 5: "priest", 7: "shaman", 8: "mage", 9: "warlock", 11: "druid"}


def world_bots():
    out = subprocess.run([MYSQL, "-umangos", "-N", "classiccharacters", "-e", "select name from characters"],
                         env={**os.environ, "MYSQL_PWD": "mangos"}, capture_output=True, text=True, check=True).stdout
    return set(out.split())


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
    deaths = []
    with open(LOG, newline="") as f:
        for row in csv.reader(f):
            if len(row) < 14 or row[1] not in names:
                continue
            at = datetime.datetime.strptime(row[0][:19], "%Y-%m-%d %H:%M:%S")
            if since and at < since:
                continue
            extra = row[14:18] if len(row) >= 18 else ["", "0", "0", ""]
            killer = extra[0] and f"{extra[0]} ({extra[1]})"
            how = extra[3]
            if how in ("exhaustion", "drowning", "fall", "lava", "slime", "fire"):
                cause = how
            else:
                cause = killer or (row[6] if row[6] != "none" else "unknown")
            deaths.append({"at": at, "bot": row[1], "class": CLASSES.get(int(row[3]), row[3]), "level": int(float(row[4])),
                           "zone": row[11], "doing": row[12], "cause": cause, "how": how})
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


if __name__ == "__main__":
    main()
