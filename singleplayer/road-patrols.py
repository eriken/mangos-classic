#!/usr/bin/env python3
"""Patrol routes of creatures friendly to players, as line segments, for ad_roads (contrib/extractor/roads.cpp).

Guards and townsfolk walk the streets. Where a city's streets are not painted as road (most of Orgrimmar), their
routes tell where the streets are. Hostile creatures' patrols are left out: they roam the wilds.

Usage: singleplayer/road-patrols.py <dbc dir> > segments.txt
Writes one "map x1 y1 x2 y2" line per step between two waypoints, Azeroth and Kalimdor only.
Database access as singleplayer/db.sh: user mangos, password mangos (MYSQL_PWD), database classicmangos.
"""
import os
import struct
import subprocess
import sys

MYSQL = "/opt/homebrew/opt/mysql@8.4/bin/mysql"
MAX_STEP = 40.0             # longer steps are jumps (a teleport, a script), not walks


def faction_templates(dbc_dir):
    """FactionTemplate.dbc: id -> (our mask, friend mask, enemy mask)."""
    with open(os.path.join(dbc_dir, "FactionTemplate.dbc"), "rb") as f:
        data = f.read()
    magic, records, fields, size, _ = struct.unpack_from("<4s4I", data)
    assert magic == b"WDBC"
    result = {}
    for i in range(records):
        row = struct.unpack_from("<%dI" % fields, data, 20 + i * size)
        result[row[0]] = (row[3], row[4], row[5])
    return result


def friendly(template):
    """Friendly to Alliance or Horde players (masks: 1 player, 2 Alliance, 4 Horde, 8 monster)."""
    ours, friends, enemies = template
    return bool((ours | friends) & 6) or (not (ours & 8) and not (enemies & 7))


def query(sql):
    env = dict(os.environ, MYSQL_PWD=os.environ.get("MYSQL_PWD", "mangos"))
    out = subprocess.run([MYSQL, "-umangos", "-N", "-B", "classicmangos", "-e", sql],
                         capture_output=True, text=True, env=env, check=True).stdout
    return [line.split("\t") for line in out.splitlines()]


def main():
    templates = faction_templates(sys.argv[1])
    factions = {int(entry): int(faction) for entry, faction in query("SELECT Entry, Faction FROM creature_template")}

    routes = {}
    for guid, mapid, entry, x, y in query(
            "SELECT w.Id, c.map, c.id, w.PositionX, w.PositionY FROM creature_movement w JOIN creature c ON c.guid = w.Id "
            "WHERE c.map IN (0, 1) ORDER BY w.Id, w.Point"):
        routes.setdefault(("guid", guid), (int(mapid), int(entry), []))[2].append((float(x), float(y)))
    for entry, path, mapid, x, y in query(
            "SELECT w.Entry, w.PathId, MIN(c.map), w.PositionX, w.PositionY FROM creature_movement_template w "
            "JOIN creature c ON c.id = w.Entry WHERE c.map IN (0, 1) GROUP BY w.Entry, w.PathId, w.Point ORDER BY w.Entry, w.PathId, w.Point"):
        routes.setdefault(("entry", entry, path), (int(mapid), int(entry), []))[2].append((float(x), float(y)))

    kept = 0
    for mapid, entry, points in routes.values():
        template = templates.get(factions.get(entry, 0))
        if not template or not friendly(template):
            continue
        kept += 1
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            if ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5 <= MAX_STEP:
                print("%d %.1f %.1f %.1f %.1f" % (mapid, x1, y1, x2, y2))
    print("%d of %d routes are of friendly creatures" % (kept, len(routes)), file=sys.stderr)


if __name__ == "__main__":
    main()
