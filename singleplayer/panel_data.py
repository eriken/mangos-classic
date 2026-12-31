"""Characters and their gear for panel.py, read from the databases and the client's files. Reads only.

The server keeps an online character in memory and saves it now and then, so the database can be some
minutes behind the game.
"""
import os
import re
import struct
import subprocess
import threading

import deaths  # singleplayer/deaths.py
from panel_art import Client, Looks

PAGE = 100  # characters per request
SORTS = {"name": lambda c: c["name"].lower(), "level": lambda c: (c["level"], c["xp"]), "race": lambda c: c["race"], "class": lambda c: c["class"],
         "talents": lambda c: max(c["talents"], key=lambda t: t["points"])["name"] if any(t["points"] for t in c["talents"]) else None,
         "zone": lambda c: c["zone"] or None, "gear": lambda c: c["gear"], "quests": lambda c: c["quests"], "deaths": lambda c: c["deaths"],
         "money": lambda c: c["money"], "played": lambda c: c["played"]}  # what the list can be sorted by
FACTION_RACES = {"alliance": (1, 3, 4, 7), "horde": (2, 5, 6, 8)}

QUALITIES = ["poor", "common", "uncommon", "rare", "epic", "legendary", "artifact"]
EQUIPMENT = ["Head", "Neck", "Shoulders", "Shirt", "Chest", "Waist", "Legs", "Feet", "Wrists", "Hands", "Ring",
             "Ring", "Trinket", "Trinket", "Back", "Main hand", "Off hand", "Ranged", "Tabard"]  # slots 0-18
WORN_AS = {1: "Head", 2: "Neck", 3: "Shoulders", 4: "Shirt", 5: "Chest", 6: "Waist", 7: "Legs", 8: "Feet",
           9: "Wrists", 10: "Hands", 11: "Ring", 12: "Trinket", 13: "One-hand", 14: "Off hand", 15: "Ranged",
           16: "Back", 17: "Two-hand", 18: "Bag", 19: "Tabard", 20: "Chest", 21: "Main hand", 22: "Off hand",
           23: "Held in off hand", 24: "Projectile", 25: "Thrown", 26: "Ranged", 27: "Quiver", 28: "Relic"}
STAT_NAMES = ["Strength", "Agility", "Stamina", "Intellect", "Spirit"]
STATS = {0: "Mana", 1: "Health", 3: "Agility", 4: "Strength", 5: "Intellect", 6: "Spirit", 7: "Stamina"}
SCHOOLS = ["", "Holy", "Fire", "Nature", "Frost", "Shadow", "Arcane"]
BINDS = {1: "Binds when picked up", 2: "Binds when equipped", 3: "Binds when used", 4: "Quest item"}
TRIGGERS = {0: "Use", 1: "Equip", 2: "Chance on hit", 4: "Use", 5: "Use", 6: "Use"}
STANDINGS = [(42000, "Exalted"), (21000, "Revered"), (9000, "Honored"), (3000, "Friendly"), (0, "Neutral"),
             (-3000, "Unfriendly"), (-6000, "Hostile"), (-42000, "Hated")]
SKILL_KINDS = {11: "Professions", 9: "Secondary skills", 6: "Weapon skills"}  # by SkillLine's category
# Where Spell.dbc keeps the values that descriptions refer to; the first of three where each effect has one.
FIELD = {"chance": 25, "charges": 26, "duration": 30, "stack": 39, "dice": 64, "base_dice": 67, "points": 76,
         "radius": 88, "period": 94, "chain": 100, "misc": 106, "per_combo": 112, "max_level": 159, "targets": 163}
QUEST_STATES = {"1": "ready", "3": "going", "5": "failed"}  # QuestStatus in QuestDef.h; the others are not in the log
COLORS = re.compile(r"\|c[0-9a-fA-F]{8}|\|H[^|]*\|h|\|h|\|r")  # how the game's texts mark links
# What playerbots calls a bot's actions and events (PlayerbotAI::NoteRecentAct), for people. None: said by another one already.
ACTS = {"KillCreature": "Killed", "StoreLootAction": "Looted", "BuyAction": "Bought", "SellAction": "Sold", "TrainerAction": "Learned",
        "EquipAction": "Put on", "AhAction": "Put up for auction", "AhBidAction": "Bid on", "MailAction": "Took from the mail",
        "SmartDestroyItemAction": "Threw away", "AcceptQuestAction": "Took the quest", "AcceptQuestShareAction": "Took the shared quest",
        "TalkToQuestGiverAction": "Talked about the quest", "QuestUpdateAddKillAction": "Got further with", "QuestUpdateCompleteAction": "Did all of",
        "QuestUpdateFailedTimerAction": "Ran out of time for", "RepairAllAction": "Repaired its gear", "CheckMountStateAction": "Mounted",
        "UseHearthStoneAction": "Used the hearthstone", "ReviveFromCorpseAction": "Came back to life at its body",
        "ReviveFromSpiritHealerAction": "Came back to life at the spirit healer", "AutoSetTalentsAction": "Chose talents",
        "Died": "Died, killed by", "Unstuck": "Was stuck, and tried to get loose", "LeaveGroupAction": "Left the group of", "GuildAcceptAction": "Joined the guild",
        "GuildLeaveAction": "Left the guild", "QuestUpdateAddItemAction": None, "QueryItemUsageAction": None, "XpGainAction": None,
        "AttackAnythingAction": "Went for", "SoloPull": None, "VanishEscape": None, "AltLevelSync": None,
        "move to travel target": "On its way to", "choose travel target": "Decided to", "melee": "Attacked", "attack anything": None,
        "solo pull": "Pulled", "drink": "Drank", "food": "Ate", "flee": "Moved away from", "find corpse": "Ran back to its body",
        "wait out sickness": "Waited out resurrection sickness", "revive from corpse": None, "rpg stay": "Stood about in town",
        "move to rpg target": "Walked to someone in town", "check mail": "Checked the mail", "clean quest log": "Cleaned up its quest log",
        "shoot": "Shot", "hearthstone": None, "update pve strats": None, "pet autocast": None, "equip upgrades": None, "gossip hello": None,
        "rpg gossip talk": None, "talk to quest giver": None, "rpg start quest": None, "rpg end quest": None, "move to loot": "Walked to its loot",
        "move out of enemy contact": "Stepped back", "use bandage": "Used a bandage", "surface": "Swam up for air", "open random item": "Opened something from its bags",
        "loot": None, "open loot": None, "accept all quests": None, "use": "Used something", "item target": None}
WITH_NUMBER = {"QuestUpdateAddKillAction", "QuestUpdateCompleteAction", "QuestUpdateFailedTimerAction"}  # of the quest, not its title
WITHOUT_DETAIL = {"RepairAllAction", "AutoSetTalentsAction", "Unstuck", "UseHearthStoneAction"}
LAST_ACTS = 50
LAST_DEATHS = 10
ESCAPES = {"\\n": "\n", "\\t": "\t", "\\\\": "\\", "\\0": ""}


def text(value):
    """A value typed by the user, as SQL: hexadecimal, so nothing in it can end the string."""
    return "CONVERT(X'%s' USING utf8mb4)" % value.encode("utf-8").hex()


def matches(column, query):
    """SQL: the column contains every word of the query, whatever its case."""
    words = query.lower().split()
    return " AND ".join("INSTR(LOWER(CONVERT(%s USING utf8mb4)), %s) > 0" % (column, text(w)) for w in words) or "1"


class Data:
    def __init__(self, dbc):
        self.dbc = dbc
        self.lock = threading.Lock()
        self.tables = {}
        self.first = None
        self.client = Client()
        self.looks = Looks(self, self.client)
        prefix = subprocess.run(["brew", "--prefix", "mysql@8.4"], capture_output=True, text=True).stdout.strip()
        self.mysql = os.path.join(prefix, "bin", "mysql") if prefix else "mysql"

    def query(self, sql):
        """Rows as dictionaries of strings."""
        done = subprocess.run([self.mysql, "-umangos", "-B", "--default-character-set=utf8mb4", "-e", sql],
                              env={**os.environ, "MYSQL_PWD": "mangos"}, capture_output=True, text=True,
                              errors="replace", timeout=15)
        if done.returncode:
            raise RuntimeError("The database did not answer: " + done.stderr.strip())
        lines = done.stdout.split("\n")[:-1]
        head = lines[0].split("\t") if lines else []
        return [dict(zip(head, (re.sub(r"\\[nt0\\]", lambda m: ESCAPES[m[0]], v) for v in line.split("\t"))))
                for line in lines[1:]]

    def table(self, name):
        """A dbc file, read once: {id: fields}, and a function that reads a string field."""
        with self.lock:
            if name not in self.tables:
                with open(os.path.join(self.dbc, name + ".dbc"), "rb") as f:
                    data = f.read()
                _, count, _, size, _ = struct.unpack("<4s4I", data[:20])
                strings = data[20 + count * size:]
                rows = struct.iter_unpack("<%di" % (size // 4), data[20:20 + count * size])
                self.tables[name] = ({r[0]: r for r in rows},
                                     lambda at: strings[at:strings.index(b"\0", at)].decode("utf-8", "replace"))
            return self.tables[name]

    def rows(self, name):
        """A dbc file's rows in order, for one that has no number of its own in its first field."""
        key = name + " rows"
        with self.lock:
            if key not in self.tables:
                with open(os.path.join(self.dbc, name + ".dbc"), "rb") as f:
                    data = f.read()
                _, count, _, size, _ = struct.unpack("<4s4I", data[:20])
                self.tables[key] = list(struct.iter_unpack("<%di" % (size // 4), data[20:20 + count * size]))
            return self.tables[key]

    def name(self, table, key, field):  # field: where that dbc keeps its English name
        rows, string = self.table(table)
        return string(rows[key][field]) if key in rows else ""

    def enchantment(self, key):
        return self.name("SpellItemEnchantment", key, 13)

    # ---- characters ----

    def characters(self, query, who, race="", klass="", faction="", start=0, sort="level", down=True):
        """A page of the characters that match, from the start-th on, and how many match."""
        # Test bots are on the random-bot accounts too; like in deaths.py they stay out of the list. A running test's
        # party still links to their sheets.
        where = [matches("c.name", query), "NOT EXISTS (SELECT 1 FROM classiccharacters.ai_playerbot_random_bots t"
                                           " WHERE t.bot = c.guid AND t.event = 'temporary')"]
        if who in ("bots", "players"):
            where.append("COALESCE(a.username, '') %s 'RNDBOT%%'" % ("LIKE" if who == "bots" else "NOT LIKE"))
        # Only numbers and the two faction names get into the query.
        if race.isdigit():
            where.append("c.race = %d" % int(race))
        if klass.isdigit():
            where.append("c.class = %d" % int(klass))
        if faction in FACTION_RACES:
            where.append("c.race IN (%s)" % ", ".join(map(str, FACTION_RACES[faction])))
        rows = self.query(
            "SELECT c.guid, c.name, c.race, c.class, c.level, c.online, c.map, c.zone, c.xp, c.money, c.totaltime,"
            " a.username LIKE 'RNDBOT%%' AS bot, x.xp_for_next_level AS needed FROM classiccharacters.characters c"
            " LEFT JOIN classicrealmd.account a ON a.id = c.account"
            " LEFT JOIN classicmangos.player_xp_for_level x ON x.lvl = c.level"
            " WHERE c.deleteDate IS NULL AND %s ORDER BY c.name" % " AND ".join(where))
        # Most of what can be sorted by is worked out here, so all are, for each page.
        found = self.overview(rows) if rows else []
        key = SORTS.get(sort, SORTS["level"])
        known = [c for c in found if key(c) is not None]
        known.sort(key=key, reverse=down)  # keeps the order of names among equals
        shown = known + [c for c in found if key(c) is None]  # those without one come last either way
        return {"found": len(shown), "characters": shown[start:start + PAGE]}

    def overview(self, rows):
        """What a row of the list says about each."""
        guids = ", ".join(r["guid"] for r in rows)
        gear = {r["guid"]: round(float(r["level"])) for r in self.query(  # a shirt and a tabard have no say in it
            "SELECT i.guid, AVG(t.ItemLevel) AS level FROM classiccharacters.character_inventory i"
            " JOIN classiccharacters.item_instance n ON n.guid = i.item JOIN classicmangos.item_template t ON t.entry = n.itemEntry"
            " WHERE i.bag = 0 AND i.slot < 18 AND i.slot != 3 AND i.guid IN (%s) GROUP BY i.guid" % guids)}
        quests = {r["guid"]: int(r["done"]) for r in self.query(
            "SELECT guid, COUNT(*) AS done FROM classiccharacters.character_queststatus"
            " WHERE rewarded = 1 AND guid IN (%s) GROUP BY guid" % guids)}
        known = {r["guid"]: set() for r in rows}
        for r in self.query("SELECT guid, spell FROM classiccharacters.character_spell WHERE disabled = 0 AND guid IN (%s)" % guids):
            known[r["guid"]].add(int(r["spell"]))
        try:
            died = deaths.recent()
        except (OSError, subprocess.SubprocessError, ValueError):
            died = {}
        out = []
        for r in rows:
            needed = int(r["needed"]) if r["needed"].isdigit() else 0
            out.append({**self.person(r), "zone": self.name("AreaTable", int(r["zone"]), 11), "xp": int(r["xp"]) / needed if needed else 0,
                        "money": int(r["money"]), "played": int(r["totaltime"]), "gear": gear.get(r["guid"]), "quests": quests.get(r["guid"], 0),
                        "talents": self.talents(known[r["guid"]], int(r["class"])), "deaths": died.get(r["name"]) if r["bot"] == "1" else None})
        return out

    def person(self, r):
        place = [self.name("AreaTable", int(r["zone"]), 11), self.name("Map", int(r["map"]), 4)]
        return {"id": int(r["guid"]), "name": r["name"], "level": int(r["level"]), "online": r["online"] == "1",
                "race": self.name("ChrRaces", int(r["race"]), 17), "class": self.name("ChrClasses", int(r["class"]), 5),
                "bot": r["bot"] == "1", "place": ", ".join(dict.fromkeys(p for p in place if p))}

    def character(self, key):
        """One character, by its number or its exact name."""
        rows = self.query(
            "SELECT c.*, a.username LIKE 'RNDBOT%%' AS bot, x.xp_for_next_level AS needed, g.name AS guild,"
            " g.EmblemStyle, g.EmblemColor, g.BorderStyle, g.BorderColor, g.BackgroundColor FROM classiccharacters.characters c"
            " LEFT JOIN classicrealmd.account a ON a.id = c.account"
            " LEFT JOIN classicmangos.player_xp_for_level x ON x.lvl = c.level"
            " LEFT JOIN classiccharacters.guild_member m ON m.guid = c.guid"
            " LEFT JOIN classiccharacters.guild g ON g.guildid = m.guildid WHERE c.deleteDate IS NULL AND %s"
            % ("c.guid = " + key if key.isdigit() else "c.name = " + text(key)))
        if not rows:
            return None
        r = rows[0]
        guid = int(r["guid"])
        out = self.person(r)
        needed = int(r["needed"]) if r["needed"].isdigit() else 0
        out.update(money=int(r["money"]), played=int(r["totaltime"]), guild="" if r["guild"] == "NULL" else r["guild"],
                   xp=int(r["xp"]) / needed if needed else 0,
                   talents=self.trees(self.spells(guid), int(r["class"])), skills=self.skills(guid), quests=self.quests(guid),
                   reputation=self.reputation(guid, int(r["race"]), int(r["class"])), **self.belongings(guid))
        # The log has bots only.
        died = deaths.read_deaths({r["name"]})[0][:-LAST_DEATHS - 1:-1] if r["bot"] == "1" else []
        out["died"] = [{"at": d["at"].strftime("%d %b %H:%M"), **{k: d[k] for k in ("level", "zone", "cause", "doing", "attackers")}} for d in died]
        wearing = [i for i in out["worn"] if i["display"]]
        out["look"] = self.looks.look(r, {i["place"]: (i["display"], i["type"]) for i in wearing})
        out["stats"] = self.stats(r, out["worn"])
        for item in out["worn"] + out["bags"] + out["bank"]:
            item.pop("marks")
        return out

    def quests(self, guid):
        """The quests in the log with how far each is, and how many are done."""
        rows = self.query("SELECT s.*, q.* FROM classiccharacters.character_queststatus s JOIN classicmangos.quest_template q ON q.entry = s.quest"
                          " WHERE s.guid = %d AND s.rewarded = 0 AND s.status IN (1, 3, 5)" % guid)
        done = self.query("SELECT COUNT(*) AS n FROM classiccharacters.character_queststatus WHERE guid = %d AND rewarded = 1" % guid)
        wanted = {"item": set(), "creature": set(), "gameobject": set()}
        for r in rows:
            for i in "1234":
                target = int(r["ReqCreatureOrGOId" + i])
                wanted["item"].add(int(r["ReqItemId" + i]))
                wanted["gameobject" if target < 0 else "creature"].add(abs(target))
        names = {kind: {int(n["entry"]): n["name"] for n in self.query("SELECT entry, name FROM classicmangos.%s_template WHERE entry IN (%s)"
                                                                       % (kind, ",".join(map(str, ids))))} for kind, ids in wanted.items() if ids - {0}}
        log = []
        for r in rows:
            ready, goals = r["status"] == "1", []
            for i in "1234":
                target, need = int(r["ReqCreatureOrGOId" + i]), int(r["ReqCreatureOrGOCount" + i])
                if target and need:
                    goals.append([r["ObjectiveText" + i] or names["gameobject" if target < 0 else "creature"].get(abs(target), "?"), int(r["mobcount" + i]), need])
            for i in "1234":
                item, need = int(r["ReqItemId" + i]), int(r["ReqItemCount" + i])
                if item and need:
                    goals.append([names["item"].get(item, "?"), int(r["itemcount" + i]), need])
            if int(r["SpecialFlags"]) & 2:  # a place to find or an event to see
                goals.append([r["EndText"] or "Explore or escort", int(ready or r["explored"] != "0"), 1])
            zone = int(r["ZoneOrSort"])
            log.append({"id": int(r["quest"]), "title": r["Title"], "level": int(r["QuestLevel"]), "state": QUEST_STATES[r["status"]],
                        "place": self.name("AreaTable", zone, 11) if zone > 0 else self.name("QuestSort", -zone, 1), "text": r["Objectives"].replace("$B", " "),
                        "goals": [{"name": n, "have": need if ready else min(have, need), "need": need} for n, have, need in goals]})
        log.sort(key=lambda q: (["ready", "going", "failed"].index(q["state"]), q["place"], q["level"], q["title"]))
        return {"log": log, "done": int(done[0]["n"])}

    def acts(self, lines):
        """What a bot did lately, the latest first, from the lines of "rndbot recent"."""
        found = [f for f in (line.split("\t") for line in lines) if len(f) == 6 and f[0].isdigit()]
        numbers = {f[4] for f in found if f[3] in WITH_NUMBER and f[4].isdigit()}
        titles = {r["entry"]: r["Title"] for r in self.query("SELECT entry, Title FROM classicmangos.quest_template WHERE entry IN (%s)"
                                                             % ",".join(numbers))} if numbers else {}
        out = []
        for first, last, times, what, about, more in found:
            about = COLORS.sub("", about)
            said = ACTS.get(what, what[:1].upper() + what[1:] + (" on" if about else ""))  # a spell, mostly
            if said is None or re.fullmatch("request .*travel target", what) or about == "no destination":
                continue
            if what in WITH_NUMBER:
                about = titles.get(about, about)
            elif what in WITHOUT_DETAIL:
                about = ""
            elif not about:
                said = {"Died, killed by": "Died", "Moved away from": "Moved away", "On its way to": "Travelled", "Decided to": "Decided where to go"}.get(said, said)
            act = {"at": int(last), "times": int(times), "what": said, "about": about}
            if out and (out[-1]["what"], out[-1]["about"]) == (said, about):  # what lay between them was left out
                act["times"] += out.pop()["times"]
            out.append(act)
        return out[:-LAST_ACTS - 1:-1]

    def stats(self, r, worn):
        """Attributes by level and gear, without talents and buffs; health and mana as the server last saved them."""
        rows = self.query("SELECT str, agi, sta, inte, spi FROM classicmangos.player_levelstats"
                          " WHERE race = %s AND class = %s AND level = %s" % (r["race"], r["class"], r["level"]))
        base = [int(v) for v in rows[0].values()] if rows else [0] * 5
        total, bonus = list(base), dict.fromkeys(["armor", "spell damage", "healing", "attack power"] + SCHOOLS[2:], 0)
        order = {4: 0, 3: 1, 7: 2, 5: 3, 6: 4}  # an item's kinds of attribute, in the order of STAT_NAMES
        weapons = {}
        items = {}
        if worn:
            items = {int(i["entry"]): i for i in self.query("SELECT * FROM classicmangos.item_template WHERE entry IN (%s)"
                                                            % ",".join(str(i["id"]) for i in worn))}
        spells = self.table("Spell")[0]
        enchantments = self.table("SpellItemEnchantment")[0]

        def effects(spell):
            for e in range(3) if spell in spells else ():
                s = spells[spell]
                aura, misc, amount = s[91 + e], s[FIELD["misc"] + e], s[FIELD["points"] + e] + s[FIELD["base_dice"] + e]
                if s[61 + e] != 6:  # anything but a lasting effect on the wearer
                    continue
                if aura == 29:
                    for i in range(5) if misc < 0 else [misc]:
                        total[i] += amount
                elif aura == 22:
                    for bit in range(7):
                        if misc >> bit & 1 and bit != 1:
                            bonus[SCHOOLS[bit] if bit else "armor"] += amount
                elif aura == 13 and misc & 126 == 126:
                    bonus["spell damage"] += amount
                elif aura == 135:
                    bonus["healing"] += amount
                elif aura == 99:
                    bonus["attack power"] += amount

        for w in worn:
            t = items.get(w["id"])
            if not t:
                continue
            n = lambda field: int(float(t[field]))
            bonus["armor"] += n("armor")
            for school in SCHOOLS[2:]:
                bonus[school] += n(school.lower() + "_res")
            for i in range(1, 11):
                if n("stat_type%d" % i) in order:
                    total[order[n("stat_type%d" % i)]] += n("stat_value%d" % i)
            for i in range(1, 6):
                if n("spelltrigger_%d" % i) == 1:
                    effects(n("spellid_%d" % i))
            for mark in w["marks"]:
                e = enchantments.get(mark)
                for kind, amount, what in zip(e[1:4], e[4:7], e[10:13]) if e else ():
                    if kind == 3:
                        effects(what)
                    elif kind == 4:
                        bonus[SCHOOLS[what] if what > 1 else "armor"] += amount
                    elif kind == 5 and what in order:
                        total[order[what]] += amount
            if w["place"] in (15, 16, 17) and n("delay") and float(t["dmg_max1"]):
                damage = sum(float(t["dmg_min%d" % i]) + float(t["dmg_max%d" % i]) for i in range(1, 6)) / 2
                weapons[w["slot"]] = round(damage / n("delay") * 1000, 1)
        bonus["armor"] += 2 * total[1]
        power = {1: ("power2", "Rage"), 4: ("power4", "Energy")}.get(int(r["class"]), ("power1", "Mana"))
        groups = [("Attributes", [(name, t, t - b) for name, t, b in zip(STAT_NAMES, total, base)]),
                  ("Defenses", [("Health", int(r["health"]), 0), ("Armor", bonus["armor"], 0)]
                   + [(s + " resistance", bonus[s], 0) for s in SCHOOLS[2:] if bonus[s]]),
                  ("Offense", ([("Mana", int(r["power1"]), 0)] if power[1] == "Mana" else [])
                   + [(slot + " damage per second", v, 0) for slot, v in weapons.items()]
                   + [(k.capitalize() + " from gear", bonus[k], 0) for k in ("attack power", "spell damage", "healing") if bonus[k]])]
        return [{"kind": k, "stats": [{"name": a, "value": v, "gear": g} for a, v, g in rows]} for k, rows in groups if rows]

    def belongings(self, guid):
        rows = self.query(
            "SELECT i.bag, i.slot, i.item, n.itemEntry AS entry, n.count, n.enchantments, n.randomPropertyId AS suffix,"
            " t.name, t.Quality AS quality, t.ItemLevel AS level, t.displayid AS display, t.InventoryType AS type FROM classiccharacters.character_inventory i"
            " JOIN classiccharacters.item_instance n ON n.guid = i.item"
            " LEFT JOIN classicmangos.item_template t ON t.entry = n.itemEntry"
            " WHERE i.guid = %d ORDER BY i.bag, i.slot" % guid)
        worn, bags, bank = [], [], []
        bank_bags = {r["item"] for r in rows if r["bag"] == "0" and 63 <= int(r["slot"]) < 69}
        for r in rows:
            slot, marks = int(r["slot"]), r["enchantments"].split()
            suffix = self.name("ItemRandomProperties", int(r["suffix"]), 7)
            item = {"id": int(r["entry"]), "name": (r["name"] + " " + suffix).strip(), "count": int(r["count"]),
                    "quality": QUALITIES[int(r["quality"])] if r["quality"].isdigit() else "common",
                    "icon": self.looks.icon(int(r["display"])) if r["display"].isdigit() else "",
                    # Seven enchantments of three numbers; the first is the permanent one, 3-6 the suffix's.
                    "enchant": self.enchantment(int(marks[0])) if marks else "",
                    "bonuses": [b for b in (self.enchantment(int(m)) for m in marks[9::3]) if b],
                    "marks": [int(m) for m in marks[::3] if m != "0"]}
            if r["bag"] != "0":
                (bank if r["bag"] in bank_bags else bags).append(item)
            elif slot < 19:
                number = lambda field: int(r[field]) if r[field].isdigit() else 0
                worn.append({"slot": EQUIPMENT[slot], "place": slot, "level": number("level"), "display": number("display"),
                             "type": number("type"), **item})
            elif slot < 39 or 81 <= slot < 97:  # the bags themselves, the backpack, the keyring
                bags.append(item)
            elif slot < 69:
                bank.append(item)
        return {"worn": worn, "bags": bags, "bank": bank}

    def spells(self, guid):
        return {int(r["spell"]) for r in self.query(
            "SELECT spell FROM classiccharacters.character_spell WHERE disabled = 0 AND guid = %d" % guid)}

    def with_first(self, known):
        """The spells known, with the first rank of each. A trainer's higher rank of a talent's spell takes the place of
        the talent's own: a hunter with Aimed Shot (Rank 2) no longer has the first."""
        if self.first is None:
            self.first = {int(r["spell_id"]): int(r["first_spell"]) for r in self.query("SELECT spell_id, first_spell FROM classicmangos.spell_chain")}
        return known | {self.first[s] for s in known if s in self.first}

    def talents(self, known, klass):
        """The points in each talent tree of a class, by the spells known."""
        known = self.with_first(known)
        tabs, string = self.table("TalentTab")
        mine = sorted((t for t in tabs.values() if t[12] == 1 << (klass - 1)), key=lambda t: t[13])
        points = {t[0]: 0 for t in mine}
        for talent in self.table("Talent")[0].values():
            if talent[1] in points:
                points[talent[1]] += max((rank for rank, s in enumerate(talent[4:9], 1) if s and s in known), default=0)
        return [{"name": string(t[1]), "points": points[t[0]]} for t in mine]

    def trees(self, known, klass):
        """Like talents(), with every talent of each tree: where it is, what it does and how many points it has."""
        known = self.with_first(known)
        tabs, string = self.table("TalentTab")
        spells, words = self.table("Spell")
        out = []
        for tab in sorted((t for t in tabs.values() if t[12] == 1 << (klass - 1)), key=lambda t: t[13]):
            mine = sorted((t for t in self.table("Talent")[0].values() if t[1] == tab[0]), key=lambda t: t[2:4])
            index = {t[0]: i for i, t in enumerate(mine)}
            talents = []
            for t in mine:
                ranks = [s for s in t[4:9] if s in spells]
                if not ranks:
                    continue
                rank = max((n for n, s in enumerate(ranks, 1) if s in known), default=0)
                talents.append({"row": t[2], "column": t[3], "name": words(spells[ranks[0]][120]), "rank": rank, "of": len(ranks),
                                "icon": self.name("SpellIcon", spells[ranks[0]][117], 1).split("\\")[-1],
                                "text": self.spell(ranks[max(rank, 1) - 1]), "next": self.spell(ranks[rank]) if 0 < rank < len(ranks) else "",
                                "after": index.get(t[13]) if t[13] else None})  # the talent that has to be full first
            out.append({"name": string(tab[1]), "points": sum(t["rank"] for t in talents), "picture": string(tab[14]), "talents": talents})
        return out

    def skills(self, guid):
        lines, string = self.table("SkillLine")
        kinds = {kind: [] for kind in SKILL_KINDS.values()}
        for r in self.query("SELECT skill, value, max FROM classiccharacters.character_skills WHERE guid = %d" % guid):
            line = lines.get(int(r["skill"]))
            if line and line[1] in SKILL_KINDS and "Racial" not in string(line[3]):
                kinds[SKILL_KINDS[line[1]]].append({"name": string(line[3]), "value": int(r["value"]), "max": int(r["max"])})
        return [{"kind": k, "skills": sorted(v, key=lambda s: s["name"])} for k, v in kinds.items() if v]

    def reputation(self, guid, race, klass):
        factions, string = self.table("Faction")
        out = []
        for r in self.query("SELECT faction, standing, flags FROM classiccharacters.character_reputation"
                            " WHERE flags & 1 AND guid = %d" % guid):  # flag 1: shown in the game's list
            f = factions.get(int(r["faction"]))
            if not f:
                continue
            # The database has what was earned on top of where the race and class begin.
            total = int(r["standing"])
            for i in range(4):
                races, classes = f[2 + i], f[6 + i]
                if (races or classes) and (not races or races >> (race - 1) & 1) and (not classes or classes >> (klass - 1) & 1):
                    total += f[10 + i]
                    break
            at = next((i for i, s in enumerate(STANDINGS) if total >= s[0]), len(STANDINGS) - 1)
            low, standing = STANDINGS[at]
            out.append({"name": string(f[19]), "standing": standing, "points": total - low, "total": total,
                        "of": STANDINGS[at - 1][0] - low if at else 1000})  # points from this standing to the next
        return sorted(out, key=lambda f: (-f["total"], f["name"]))

    # ---- items ----

    def item(self, entry):
        entry = int(entry)
        rows = self.query("SELECT * FROM classicmangos.item_template WHERE entry = %d" % entry)
        if not rows:
            return None
        r = rows[0]
        n = lambda field: int(float(r[field]))
        lines = [BINDS.get(n("bonding")), "Unique" if n("maxcount") == 1 else None]
        kind = next((self.table("ItemSubClass")[1](s[10]) for s in self.rows("ItemSubClass")
                     if s[0] == n("class") and s[1] == n("subclass")), "")
        kind = "" if kind == "Miscellaneous" else kind
        lines.append(", ".join(dict.fromkeys(k for k in (WORN_AS.get(n("InventoryType")), kind) if k)))
        if n("ContainerSlots"):
            lines.append("%d slots" % n("ContainerSlots"))
        damage = [(float(r["dmg_min%d" % i]), float(r["dmg_max%d" % i]), n("dmg_type%d" % i)) for i in range(1, 6)]
        damage = [d for d in damage if d[1]]
        for i, (low, high, school) in enumerate(damage):
            lines.append(" ".join(filter(None, ["+" if i else "", "%d - %d" % (low, high), SCHOOLS[school], "damage"])))
        if damage and n("delay"):
            speed = n("delay") / 1000
            lines.append("Speed %.2f, %.1f damage per second" % (speed, sum(a + b for a, b, _ in damage) / 2 / speed))
        if n("armor"):
            lines.append("%d armor" % n("armor"))
        if n("block"):
            lines.append("%d block" % n("block"))
        for i in range(1, 11):
            if n("stat_value%d" % i) and n("stat_type%d" % i) in STATS:
                lines.append("%+d %s" % (n("stat_value%d" % i), STATS[n("stat_type%d" % i)]))
        for school in SCHOOLS[1:]:
            if n(school.lower() + "_res"):
                lines.append("%+d %s resistance" % (n(school.lower() + "_res"), school))
        if n("MaxDurability"):
            lines.append("Durability %d" % n("MaxDurability"))
        classes = [self.name("ChrClasses", c, 5) for c in sorted(self.table("ChrClasses")[0]) if n("AllowableClass") >> (c - 1) & 1]
        if 0 < len(classes) < 9:
            lines.append("Classes: " + ", ".join(classes))
        if n("RequiredLevel"):
            lines.append("Requires level %d" % n("RequiredLevel"))
        if n("RequiredSkill"):
            lines.append("Requires %s (%d)" % (self.name("SkillLine", n("RequiredSkill"), 3), n("RequiredSkillRank")))
        if n("itemset"):
            lines.append("Set: " + self.name("ItemSet", n("itemset"), 1))
        effects = []
        for i in range(1, 6):
            if spell := n("spellid_%d" % i):
                what = self.spell(spell)
                if what:
                    effects.append("%s: %s" % (TRIGGERS.get(n("spelltrigger_%d" % i), "Effect"), what))
        if n("RandomProperty"):
            effects.append("Gets a random suffix, such as “of the Bear”.")
        return {"id": entry, "name": r["name"], "quality": QUALITIES[n("Quality")], "level": n("ItemLevel"),
                "lines": [line for line in lines if line], "effects": effects, "quote": r["description"],
                "price": n("SellPrice"), "icon": self.looks.icon(n("displayid"))}

    # ---- spell descriptions ----

    # $s1, $12345d, $/10;s1, $*2;s1: a value of this spell or of another, perhaps divided or multiplied.
    VALUE = re.compile(r"\$(?:([/*])(\d+);)?(\d+)?([a-zA-Z])(\d)?")

    def spell(self, key):
        """A spell's description with its values filled in, or its name if it has none."""
        spells, string = self.table("Spell")
        if key not in spells:
            return ""
        description = string(spells[key][138])
        if not description:
            return string(spells[key][120])
        last = [1]  # the number that a following "$lpoint:points;" depends on

        def plural(m):
            return m[1] if last[0] == 1 else m[2]

        def value(m):
            operator, factor, other, letter, index = m.groups()
            spell = spells.get(int(other)) if other else spells[key]
            shown = self.spell_value(spell, letter, int(index or 1) - 1) if spell else None
            if shown is None:
                return m[0]
            if isinstance(shown, str):
                return shown
            low, high = shown
            if operator:
                low, high = (x / int(factor) if operator == "/" else x * int(factor) for x in (low, high))
            last[0] = high
            return "%g" % low if low == high else "%g to %g" % (low, high)

        parts = re.split(r"(\$l[^:;]*:[^;]*;)", description)
        out = ""
        for part in parts:
            m = re.fullmatch(r"\$l([^:;]*):([^;]*);", part)
            out += plural(m) if m else self.VALUE.sub(value, part)
        out = re.sub(r"\$g([^:;]*):([^;]*);", r"\1/\2", out).replace("$z", "your home")  # "his/her"
        return re.sub(r"\s+", " ", out).strip()

    def spell_value(self, s, letter, effect):
        if not 0 <= effect < 3:
            return None
        letter = letter.lower() if letter != "M" else "M"
        dice, base = s[FIELD["dice"] + effect], s[FIELD["base_dice"] + effect]
        points = s[FIELD["points"] + effect]
        low, high = abs(points + base), abs(points + max(dice * base, base))
        low, high = min(low, high), max(low, high)
        duration = self.table("SpellDuration")[0].get(s[FIELD["duration"]], (0, 0))[1]
        period = s[FIELD["period"] + effect]
        real = lambda table, index: struct.unpack("<f", struct.pack("<i", self.table(table)[0][index][1]))[0]
        if letter == "s":
            return low, high
        if letter == "m":
            return low, low
        if letter == "M":
            return high, high
        if letter == "d":
            if duration < 0:
                return "until cancelled"
            seconds = duration / 1000
            for unit, size in (("hour", 3600), ("min", 60)):
                if seconds >= size:
                    amount = seconds / size
                    return "%g %s%s" % (round(amount, 1), unit, "s" if unit == "hour" and amount != 1 else "")
            return "%g sec" % seconds
        if letter == "t":
            return period / 1000, period / 1000
        if letter == "o":
            ticks = duration // period if period and duration > 0 else 1
            return low * ticks, high * ticks
        simple = {"h": s[FIELD["chance"]], "n": s[FIELD["charges"]], "u": s[FIELD["stack"]],
                  "q": s[FIELD["misc"] + effect], "x": s[FIELD["chain"] + effect], "i": s[FIELD["targets"]], "v": s[FIELD["max_level"]]}
        if letter in simple:
            return simple[letter], simple[letter]
        if letter == "b":  # for each combo point
            points = struct.unpack("<f", struct.pack("<i", s[FIELD["per_combo"] + effect]))[0]
            return points, points
        if letter == "a" and s[FIELD["radius"] + effect]:
            radius = real("SpellRadius", s[FIELD["radius"] + effect])
            return radius, radius
        return None

