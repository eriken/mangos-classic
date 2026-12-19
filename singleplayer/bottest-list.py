#!/usr/bin/env python3
"""Show playerbots' test names as a readable tree, for singleplayer/bottest.sh list.

Usage: bottest-list.py <tests.txt> <dbc folder> [<category> [<word> ...]]

Every test is filed under a path (for dungeons: kind > dungeon > boss; for quests: continent > zone >
quest) built from its name, the client's Map.dbc and AreaTable.dbc and the world database. Words keep
only tests whose path or name contains all of them. The tree is printed as deep as fits in
MAX_LINES; deeper levels are folded into counts, with a hint on how to narrow.
"""
import os
import re
import struct
import subprocess
import sys
from collections import defaultdict

MAX_LINES = 100
CATEGORIES = {
    "dungeons": "dungeon and raid bosses: reach the boss, clear trash, kill the boss, full clears",
    "quests": "pick up, travel, do objectives and hand in, per quest",
    "movement": "travel between two places (walk, fly, ships and zeppelins)",
    "characters": "create a character of a level, class and race (Randomize_)",
    "other": "everything else (spawns, groups, labs, teleports, bank, ...)",
}
NOTE = {
    "dungeons": "Parties are two levels above the boss (60 at most, and 60 for raids), in rare gear; raids get the\n"
                "best gear of their tier. scenario_clear_ goes from the entrance through every boss in order.",
    "quests": "Kinds: pickup = accept from the giver; pickup_travel = travel there first;\n"
              "objN_tick = make progress on objective N; objN_clear = finish objective N;\n"
              "move_* = walk between giver, objectives and taker; handin = hand it in.\n"
              "_lN at the end is the bot's level.",
}
# What each level of a category's path is called, for the counts on folded lines.
NOUNS = {
    "dungeons": ["kind", "dungeon", "boss"],
    "quests": ["continent", "zone", "quest"],
    "movement": ["kind", "start"],
    "characters": ["level", "class"],
    "other": ["kind"],
}
PLURAL = {"boss": "bosses", "class": "classes"}
FIRST = ["Eastern Kingdoms", "Kalimdor", "Dungeons and raids", "Battlegrounds", "Dungeons", "Raids"]


def load_dbc(path):
    data = open(path, "rb").read()
    _, count, fields, size, _ = struct.unpack("<4s4I", data[:20])
    strings = data[20 + count * size:]
    rows = [struct.unpack("<%dI" % fields, data[20 + i * size:20 + i * size + fields * 4]) for i in range(count)]

    def text(offset):
        end = strings.index(b"\0", offset)
        return strings[offset:end].decode("utf-8", "replace")
    return rows, text


def slug(name):  # how the test framework turns a map or boss name into part of a test name
    return name.lower().replace(" ", "_").replace("'", "_")


def words_of(text):
    return text.lower().replace("_", " ")


def world_db(sql):
    mysql = os.environ.get("MYSQL", "mysql")
    out = subprocess.run([mysql, "-umangos", "-N", "-B", "-e", sql], env={**os.environ, "MYSQL_PWD": "mangos"},
                         capture_output=True, text=True, check=True).stdout
    return [line.split("\t") for line in out.splitlines()]


def natural(key):  # "level 2" before "level 10"
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", key)]


def nice(text):
    small = {"the", "of", "and", "a", "an", "in", "on", "to", "s"}
    out = []
    for i, w in enumerate(text.split("_")):
        out.append(w if (i and w in small) else w[:1].upper() + w[1:])
    return " ".join(out).replace(" S ", "'s ")


def build(tests, dbc):
    maps, mtext = load_dbc(os.path.join(dbc, "Map.dbc"))
    areas, atext = load_dbc(os.path.join(dbc, "AreaTable.dbc"))
    map_name = {r[0]: mtext(r[4]) for r in maps}          # field 4: name, enUS
    map_type = {r[0]: r[2] for r in maps}                 # field 2: 0 world, 1 dungeon, 2 raid, 3 battleground
    area_name = {r[0]: atext(r[11]) for r in areas}       # field 11: name, enUS
    area_map = {r[0]: r[1] for r in areas}                # field 1: map
    sorts, stext = load_dbc(os.path.join(dbc, "QuestSort.dbc"))
    sort_name = {r[0]: stext(r[1]) for r in sorts}        # field 1: name, enUS
    levels = {int(m): (int(lo), int(hi)) for m, lo, hi in world_db(
        "SELECT map, levelMin, levelMax FROM classicmangos.instance_template")}

    instances = sorted(((slug(map_name[m]), m) for m in map_type if map_type[m] in (1, 2)),
                       key=lambda x: -len(x[0]))  # longest first, so "blackrock_spire" beats "blackrock"

    quest_rx = re.compile(r"^quest_([a-z]+)_(\d+)_(\d+)_(.+?)_(\d+)_(.+)_l(\d+)$")
    quest_ids = {int(m[5]) for m in map(quest_rx.match, tests) if m}
    quests = {}
    if quest_ids:
        for entry, zone, title, level in world_db(
                "SELECT entry, ZoneOrSort, Title, QuestLevel FROM classicmangos.quest_template WHERE entry IN (%s)"
                % ",".join(map(str, sorted(quest_ids)))):
            quests[int(entry)] = (int(zone), title, int(level))
    side = {"a": "Alliance", "h": "Horde", "n": "both factions"}

    tree = defaultdict(list)  # category -> [(path tuple, test name)]
    for name in tests:
        if name.startswith("scenario_clear_"):
            rest = name.split("_", 2)[2]
            for s, m in instances:
                if rest == s:
                    lo, hi = levels.get(m, (0, 0))
                    tree["dungeons"].append((("Raids" if map_type[m] == 2 else "Dungeons",
                                              "%s (levels %d-%d)" % (map_name[m], lo, hi), "All bosses"), name))
                    break
            else:
                tree["other"].append((("scenario",), name))
        elif name.startswith("scenario_boss_") or name.startswith("scenario_reach_") or name.startswith("scenario_trash_"):
            rest = name.split("_", 2)[2]
            for s, m in instances:
                if rest.startswith(s + "_"):
                    lo, hi = levels.get(m, (0, 0))
                    kind = "Raids" if map_type[m] == 2 else "Dungeons"
                    span = "level %d" % lo if hi == lo else "levels %d-%d" % (lo, hi) if hi else "levels %d+" % lo
                    tree["dungeons"].append(((kind, "%s (%s)" % (map_name[m], span),
                                              nice(rest[len(s) + 1:])), name))
                    break
            else:
                tree["other"].append((("scenario",), name))
        elif (q := quest_rx.match(name)):
            zone, title, level = quests.get(int(q[5]), (0, nice(q[4]), int(q[3])))
            if zone > 0:
                place = area_name.get(zone, "zone %d" % zone)
                zone_map = area_map.get(zone, -1)
                continent = map_name.get(zone_map, "?")
                if map_type.get(zone_map, 0) in (1, 2):
                    continent = "Dungeons and raids"
                elif map_type.get(zone_map, 0) == 3:
                    continent = "Battlegrounds"
            elif zone < 0:
                continent, place = "Class, profession and holiday quests", sort_name.get(-zone, "sort %d" % -zone)
            else:
                continent, place = "Other quests", "no zone"
            tree["quests"].append(((continent, place, "%s (quest %s, level %d, %s)" % (title, q[5], level, side.get(q[1], q[1]))), name))
        elif name.startswith("movement_"):
            parts = name.split("_")
            tree["movement"].append(((parts[1], parts[2] if len(parts) > 3 else ""), name))
        elif name.startswith("Randomize_"):
            parts = name.split("_")
            tree["characters"].append((("level %s" % parts[1], parts[2]), name))
        else:
            tree["other"].append(((name.split("_")[0],), name))
    return tree


def render(items, depth, nouns):
    """Lines for items as a tree cut at depth (len(path) + 1 shows the test names)."""
    lines = []
    def walk(group, level):
        children = defaultdict(list)
        order = []
        for path, name in group:
            key = path[level] if level < len(path) else None
            if key not in children:
                order.append(key)
            children[key].append((path, name))
        for key in sorted(order, key=lambda k: (k is None, FIRST.index(k) if k in FIRST else len(FIRST), natural(k or ""))):
            sub = children[key]
            indent = "  " * level
            if key is None:
                lines.extend(indent + name for _, name in sorted(sub, key=lambda x: x[1]))
            elif level + 1 >= depth:
                below = {p[level + 1] if level + 1 < len(p) else n for p, n in sub}
                noun = nouns[level + 1] if level + 1 < min(len(sub[0][0]), len(nouns)) else "test"
                if noun != "test" and len(below) != len(sub):
                    lines.append("%s%s: %d %s, %d tests" % (indent, key, len(below),
                                 noun if len(below) == 1 else PLURAL.get(noun, noun + "s"), len(sub)))
                else:
                    lines.append("%s%s: %d test%s" % (indent, key, len(sub), "" if len(sub) == 1 else "s"))
            else:
                lines.append(indent + key)
                walk(sub, level + 1)
    walk(items, 0)
    return lines


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    tests = [t.strip() for t in open(sys.argv[1]) if t.strip()]
    tree = build(tests, sys.argv[2])
    args = sys.argv[3:]

    if not args:
        print("Test categories (%d tests in all):\n" % len(tests))
        for cat, what in CATEGORIES.items():
            print("  %-11s %5d  %s" % (cat, len(tree[cat]), what))
        print("\nNext: singleplayer/bottest.sh list <category> [words], e.g. list dungeons ragefire")
        return

    cat, words = args[0], [words_of(w) for w in args[1:]]
    if cat not in CATEGORIES:
        sys.exit("bottest.sh: unknown category %s (one of: %s)" % (cat, ", ".join(CATEGORIES)))
    items = [(p, n) for p, n in tree[cat] if all(w in words_of(" ".join(p) + " " + n) for w in words)]
    if not items:
        sys.exit("No %s tests match %s" % (cat, " ".join(args[1:])))

    full = max(len(p) for p, _ in items) + 1
    depth = full
    lines = render(items, depth, NOUNS[cat])
    while len(lines) > MAX_LINES and depth > 1:
        depth -= 1
        lines = render(items, depth, NOUNS[cat])
    if len(lines) > MAX_LINES:
        lines = lines[:MAX_LINES] + ["... %d more lines" % (len(lines) - MAX_LINES)]

    if cat in NOTE and depth == full:
        print(NOTE[cat] + "\n")
    print("\n".join(lines))
    if depth < full:
        print("\n%d tests. Add words to narrow it down (any part of a name above), e.g.:" % len(items))
        print("  singleplayer/bottest.sh list %s %s" % (cat, " ".join(args[1:] + ["<word>"])))
    else:
        print("\nRun one: singleplayer/bottest.sh <test name>")


if __name__ == "__main__":
    main()
