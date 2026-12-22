#!/usr/bin/env python3
"""What the world bots buy, drink and spend on potions, from <root>/server/logs/potions.csv.

Usage: singleplayer/potions.py [--hours N]
  --hours N   only the last N hours (default: everything in the file)

Written by playerbots (AiPlayerbot.AllowedLogFiles = potions.csv), a line for each auction bought and each potion drunk.
Bots stock up first, so for the running cost look at what they drink, valued at the average price paid for that potion.
"""
import argparse
import collections
import csv
import datetime
import os

from deaths import ROOT, world_bots

LOG = os.path.join(ROOT, "server", "logs", "potions.csv")


def gold(copper):
    return f"{copper / 10000:.2f}g"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--hours", type=float)
    args = parser.parse_args()

    now = datetime.datetime.now()
    since = now - datetime.timedelta(hours=args.hours) if args.hours else datetime.datetime.min
    names = world_bots()
    rows, begins = [], None
    if os.path.exists(LOG):
        with open(LOG, newline="") as f:
            for row in csv.reader(f):
                if len(row) != 9:
                    continue
                at = datetime.datetime.strptime(row[0][:19], "%Y-%m-%d %H:%M:%S")
                begins = begins or at
                if at >= since and row[1] in names:
                    rows.append((int(row[2]), row[3], row[5], int(row[6]), int(row[7])))
    if not rows:
        print("No potions bought or drunk by world bots in that time.")
        return

    days = (now - max(since, begins)).total_seconds() / 86400
    items = collections.defaultdict(lambda: [0, 0, 0])  # bought, copper, drunk
    for _, what, item, count, copper in rows:
        entry = items[item]
        if what == "bought":
            entry[0] += count
            entry[1] += copper
        else:
            entry[2] += count

    print(f"{len(names)} world bots over {days * 24:.1f} hours\n")
    print(f"  {'potion':<26}{'bought':>8}{'each':>8}{'drunk':>8}{'worth':>9}")
    spent = drunk = unpriced = 0
    for item, (bought, copper, used) in sorted(items.items()):
        each = copper / bought if bought else None
        spent += copper
        if each is None:
            unpriced += used
        else:
            drunk += used * each
        print(f"  {item:<26}{bought:>8}{'-' if each is None else f'{each:.0f}c':>8}{used:>8}{'-' if each is None else gold(used * each):>9}")
    per = len(names) * days
    print(f"\nSpent  {gold(spent)}, {gold(spent / per)} per bot a day")
    print(f"Drunk  {gold(drunk)}, {gold(drunk / per)} per bot a day" + (f" (without {unpriced} of kinds nobody bought)" if unpriced else ""))


if __name__ == "__main__":
    main()
