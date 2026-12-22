#!/usr/bin/env python3
"""Compare what bots expected of the fights they started with what came, from <root>/server/logs/fights.csv.

Usage: singleplayer/fights.py [--hours N] [--solo] [--mobs]
  --hours N   only the last N hours (default: everything in the file)
  --solo      leave out bots in a group
  --mobs      the creatures whose fights the estimate gets most wrong

Written by playerbots (AiPlayerbot.AllowedLogFiles = fights.csv), a line for each fight a bot chose outside dungeons.
pull says how a pull went, or after "no:" why a mob with company wasn't pulled; empty if there was no need.
An extra is any creature other than the target that went for the bot or its pet. Test bots are in it too.
"""
import argparse
import collections
import csv
import datetime
import os

LOG = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "server", "logs", "fights.csv")
COLUMNS = "time bot cls level target tlevel expected one many extras met lasted died group x y map pull".split()
BANDS = [(0, 0.05), (0.05, 0.2), (0.2, 0.4), (0.4, 0.6), (0.6, 0.8), (0.8, 1.01)]


def fights(hours, solo):
    since = datetime.datetime.now() - datetime.timedelta(hours=hours) if hours else datetime.datetime.min
    with open(LOG, newline="", errors="replace") as file:
        for row in csv.reader(file):
            if len(row) == len(COLUMNS) - 1:
                row.append("")  # from before bots pulled (2026-12-22)
            if len(row) != len(COLUMNS):
                continue
            fight = dict(zip(COLUMNS, row))
            if datetime.datetime.strptime(fight["time"][:19], "%Y-%m-%d %H:%M:%S") < since or (solo and fight["group"] == "1"):
                continue
            for name in ("expected", "one", "many"):
                fight[name] = float(fight[name])
            for name in ("extras", "died", "lasted", "level", "tlevel"):
                fight[name] = int(fight[name])
            yield fight


def table(title, rows, chance, happened):
    print(f"\n{title}\n  predicted      fights  predicted  really   died")
    for low, high in BANDS:
        band = [f for f in rows if low <= f[chance] < high]
        if band:
            n = len(band)
            print(f"  {low:4.0%} - {min(high, 1):4.0%}  {n:7}  {sum(f[chance] for f in band) / n:8.0%}  {sum(map(happened, band)) / n:6.0%}"
                  f"  {sum(f['died'] for f in band) / n:5.1%}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--hours", type=float)
    parser.add_argument("--solo", action="store_true")
    parser.add_argument("--mobs", action="store_true")
    args = parser.parse_args()
    rows = list(fights(args.hours, args.solo))
    if not rows:
        print("no fights")
        return
    n = len(rows)
    print(f"{n} fights of {len({f['bot'] for f in rows})} bots, {rows[0]['time'][:16]} to {rows[-1]['time'][:16]}; "
          f"extras {sum(f['extras'] for f in rows) / n:.2f} each, expected {sum(f['expected'] for f in rows) / n:.2f}; "
          f"{sum(f['died'] for f in rows)} died")
    print("\n  extras  fights   died")
    for extras in range(5):
        band = [f for f in rows if (f["extras"] == extras if extras < 4 else f["extras"] >= 4)]
        if band:
            print(f"  {extras}{'+' if extras == 4 else ' '}     {len(band):6}  {sum(f['died'] for f in band) / len(band):5.1%}")
    table("Any extra", rows, "one", lambda f: f["extras"] > 0)
    table("More than one extra", rows, "many", lambda f: f["extras"] > 1)
    print("\nPulls\n  outcome                      fights  expected  extras   died")
    for pull, count in collections.Counter(f["pull"] or "walked up to it" for f in rows).most_common():
        some = [f for f in rows if (f["pull"] or "walked up to it") == pull]
        print(f"  {pull:27}  {count:6}  {sum(f['expected'] for f in some) / count:8.2f}  {sum(f['extras'] for f in some) / count:6.2f}"
              f"  {sum(f['died'] for f in some) / count:5.1%}")

    if args.mobs:
        mobs = collections.defaultdict(list)
        for fight in rows:
            mobs[fight["target"]].append(fight)
        worst = sorted(mobs.items(), key=lambda m: -abs(sum(f["extras"] - f["expected"] for f in m[1])))
        print("\nMost wrong about\n  fights  expected  extras")
        for name, group in worst[:15]:
            print(f"  {len(group):6}  {sum(f['expected'] for f in group) / len(group):8.2f}  {sum(f['extras'] for f in group) / len(group):6.2f}  {name}")


if __name__ == "__main__":
    main()
