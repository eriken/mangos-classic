"""How the world bots get on, for panel.py: from the logs playerbots writes (deaths.csv, fights.csv, potions.csv) and
the characters database. Reads only.

Sums are given per bot a day, by the time each bot has been there, so that they can be compared however many bots there are."""
import collections
import csv
import datetime
import os
import re

import deaths

LOGS = os.path.dirname(deaths.LOG)
SPANS = {1: 12, 6: 12, 24: 24, 72: 24}  # hours looked back: how many bars its chart has
FIRST_100 = (1476, 1575)  # guids of the bots of 2026-12-19 and 20; later ones came in waves
TRIAL = {(3, 7), (5, 2)}  # race and class: dwarf shamans and undead paladins, since 2026-12-25
FACTIONS = {"alliance": (1, 3, 4, 7), "horde": (2, 5, 6, 8)}
AGAIN = datetime.timedelta(minutes=30)
SHOWN = 200  # deaths in one list
LATEST = 10  # and on the page itself
BY = {"class": lambda d: d["class"].capitalize(), "bot": lambda d: d["bot"], "zone": lambda d: d["zone"],
      "cause": lambda d: re.sub(r" \(\d+\)$", "", d["cause"]),  # whatever its level
      "all": lambda d: "All deaths",
      "doing": lambda d: d["doing"].split(" [")[0]}  # "loot [A] from [B]" is looting


def stamp(at):
    """As the logs write it, so that lines can be compared without reading each time."""
    return at.strftime("%Y-%m-%d %H:%M:%S")


def lines(name, since, names):
    path = os.path.join(LOGS, name)
    if os.path.exists(path):
        with open(path, newline="", errors="replace") as f:
            for row in csv.reader(f):
                if len(row) > 8 and row[0] >= since and row[1] in names:
                    yield row


def listed(some, bots):
    """Deaths as the page lists them."""
    return [{"at": d["at"].strftime("%d %b %H:%M"), "bot": d["bot"], "id": bots[d["bot"]]["id"], "class": d["class"].capitalize(), "level": d["level"],
             "zone": d["zone"], "cause": d["cause"], "doing": d["doing"], "attackers": d["attackers"]} for d in some]


def mean(values):
    values = list(values)
    return sum(values) / len(values) if values else None


class Metrics:
    def __init__(self, data):
        self.data = data

    def bots(self, group, faction, klass):
        rows = self.data.query(
            "SELECT c.guid, c.name, c.race, c.class, c.level, c.money, c.totaltime, (SELECT COUNT(*) FROM classiccharacters.character_queststatus q"
            " WHERE q.guid = c.guid AND q.rewarded = 1) AS quests FROM classiccharacters.characters c WHERE c.deleteDate IS NULL")
        world, out = deaths.world_bots(), {}
        for r in rows:
            trial = (int(r["race"]), int(r["class"])) in TRIAL
            of = "trial" if trial else "first" if FIRST_100[0] <= int(r["guid"]) <= FIRST_100[1] else "later"
            if (r["name"] in world and (group not in ("first", "later", "trial") or group == of)
                    and (faction not in FACTIONS or int(r["race"]) in FACTIONS[faction]) and klass in ("", r["class"])):
                out[r["name"]] = {"id": int(r["guid"]), "class": deaths.CLASSES[int(r["class"])].capitalize(), "level": int(r["level"]),
                                  "money": int(r["money"]), "quests": int(r["quests"]), "played": int(r["totaltime"]) / 3600}
        return out

    def summary(self, hours, group="", faction="", klass=""):
        bots = self.bots(group, faction, klass)
        now = datetime.datetime.now()
        start, before = (now - datetime.timedelta(hours=hours * n) for n in (1, 2))
        since = stamp(start)
        died, begins = deaths.read_deaths(set(bots))
        recent, earlier = [d for d in died if d["at"] >= start], [d for d in died if before <= d["at"] < start]

        def days(begin, end, some=bots):
            """What these bots together have been there for, from begin to end hours ago. A new bot missed part of it."""
            return sum(max(0, min(begin, b["played"]) - end) for b in some.values()) / 24

        def again(some):
            last, n = {}, 0
            for d in some:
                n += d["bot"] in last and d["at"] - last[d["bot"]] <= AGAIN
                last[d["bot"]] = d["at"]
            return n

        # The fights a bot chose by itself: [now, earlier].
        solo, lost, levels = [0, 0], [0, 0], [{}, {}]
        by_gap, by_class = collections.defaultdict(lambda: [0, 0]), collections.defaultdict(lambda: [0, 0])
        for row in lines("fights.csv", stamp(before), bots):
            if len(row) < 17:
                continue
            old, level = row[0] < since, int(row[3])
            first, _ = levels[old].get(row[1], (level, level))
            levels[old][row[1]] = (first, level)
            if row[13] == "1":
                continue
            fell = row[12] == "1"
            solo[old] += 1
            lost[old] += fell
            if not old:
                for count in (by_gap[max(-5, min(4, int(row[5]) - level))], by_class[bots[row[1]]["class"]]):
                    count[0] += 1
                    count[1] += fell
        gained = [{name: last - first for name, (first, last) in some.items()} for some in levels]
        drunk = [0, 0]
        for row in lines("potions.csv", stamp(before), bots):
            drunk[row[0] < since] += int(row[6]) if row[3] == "drunk" else 0

        bars = SPANS[hours]
        width = datetime.timedelta(hours=hours) / bars
        chart = [0] * bars
        for d in recent:
            chart[min(bars - 1, int((d["at"] - start) / width))] += 1
        there = [days(hours, 0), days(hours * 2, hours)]
        # Else there is nothing, or too little, to compare with.
        whole = begins is not None and begins <= before and there[1] > there[0] / 10
        pair = lambda new, old: [new, old if whole else None]
        share = lambda n, of: n / of if of else None
        a_day = lambda new, old: pair(share(new, there[0]), share(old, there[1]))
        classes = []
        for name in sorted({b["class"] for b in bots.values()}):
            mine = {n: b for n, b in bots.items() if b["class"] == name}
            time = days(hours, 0, mine)
            fought, fell = by_class[name]
            classes.append({"class": name, "bots": len(mine), "level": mean(b["level"] for b in mine.values()),
                            "deaths": share(sum(d["bot"] in mine for d in recent), time), "fights": share(fought, time), "lost": share(fell, fought),
                            "gained": share(sum(gained[0].get(m, 0) for m in mine), time), "quests": mean(b["quests"] for b in mine.values()),
                            "money": mean(b["money"] for b in mine.values())})
        of = {b: bots[b] for b in bots}
        most = {by: [[key, n] for key, n in collections.Counter(map(BY[by], recent)).most_common(10)] for by in ("bot", "zone", "cause", "doing")}
        most["bot"] = [[key, n, f"{of[key]['level']} {of[key]['class']}"] for key, n in most["bot"]]
        return {
            "hours": hours, "bots": len(bots), "log_begins": begins.strftime("%d %b %H:%M") if begins else None,
            "died": len(recent), "deaths": a_day(len(recent), len(earlier)), "again": pair(share(again(recent), len(recent)), share(again(earlier), len(earlier))),
            "lost": pair(share(lost[0], solo[0]), share(lost[1], solo[1])), "fights": solo[0],
            "gained": a_day(sum(gained[0].values()), sum(gained[1].values())), "drunk": a_day(*drunk),
            "level": mean(b["level"] for b in bots.values()),
            "chart": [{"from": (start + width * i).strftime("%H:%M" if hours <= 24 else "%d %b %H:%M"),
                       "to": (start + width * (i + 1)).strftime("%H:%M"), "deaths": n,
                       "a_day": share(n, days(hours * (bars - i) / bars, hours * (bars - i - 1) / bars))} for i, n in enumerate(chart)],
            "gaps": [{"gap": gap, "fights": n, "lost": share(fell, n)} for gap, (n, fell) in sorted(by_gap.items())],
            "levels": sorted(collections.Counter(b["level"] for b in bots.values()).items()),
            "classes": classes, "most": most, "latest": listed(died[:-LATEST - 1:-1], bots)}

    def deaths(self, hours, group, faction, klass, by, value):
        """The deaths behind a row, latest first."""
        bots = self.bots(group, faction, klass)
        start = datetime.datetime.now() - datetime.timedelta(hours=hours)
        found = [d for d in deaths.read_deaths(set(bots))[0] if d["at"] >= start and BY[by](d) == value][::-1]
        return {"found": len(found), "bot": bots[value]["id"] if by == "bot" and value in bots else None,
                "deaths": listed(found[:SHOWN], bots)}
