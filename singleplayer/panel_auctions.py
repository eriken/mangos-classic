"""The auction houses for panel.py: what is up (the table auction) and what was listed and sold (auction_history, which the
server keeps, see sql/characters/auction_history.sql). Reads only."""
from panel_data import QUALITIES, matches

PAGE = 100
HOUSES = {"alliance": (1, 2, 3), "horde": (4, 5, 6), "neutral": (7,)}  # by houseid; the cities of a side share one house
KINDS = {0: "Consumable", 1: "Container", 2: "Weapon", 4: "Armor", 5: "Reagent", 6: "Projectile", 7: "Trade goods", 9: "Recipe",
         11: "Quiver", 12: "Quest", 13: "Key", 15: "Miscellaneous"}
OUTCOMES = ["up", "sold", "expired", "withdrawn"]
ITEM = "t.name, t.Quality AS quality, t.ItemLevel AS level, t.displayid AS display, t.class AS kind, t.subclass"
NAMES = "(SELECT name FROM classiccharacters.characters WHERE guid = {0}.%s) AS %s_name"
# What each view can be sorted by, as SQL: only these get into a query. Prices are of one piece.
SORTS = {
    "sale": {"name": "t.name", "kind": "t.class, t.subclass", "level": "t.ItemLevel", "pieces": "pieces", "auctions": "auctions",
             "each": "each_", "ends": "ends"},
    "listed": {"name": "t.name", "kind": "t.class, t.subclass", "level": "t.ItemLevel", "seller": "seller_name", "price": "h.buyout",
               "each": "h.buyout / h.count", "at": "h.listed", "outcome": "h.outcome"},
    "sold": {"name": "t.name", "kind": "t.class, t.subclass", "level": "t.ItemLevel", "seller": "seller_name", "buyer": "buyer_name",
             "price": "h.price", "each": "h.price / h.count", "at": "h.ended"}}
FIRST = {"sale": "name", "listed": "at", "sold": "at"}


def number(value):
    return int(float(value)) if value not in ("NULL", "", None) else None


class Auctions:
    def __init__(self, data):
        self.data = data

    def houses(self):
        """How many auctions are up in each."""
        up = {int(r["houseid"]): int(r["n"]) for r in self.data.query("SELECT houseid, COUNT(*) AS n FROM classiccharacters.auction GROUP BY houseid")}
        return {name: sum(up.get(i, 0) for i in ids) for name, ids in HOUSES.items()}

    def named(self, query, suffix):
        """SQL: each word is in the item's name or in its suffix ("of the Bear")."""
        rows, string = self.data.table("ItemRandomProperties")
        parts = []
        for word in query.lower().split():
            ids = [str(k) for k, r in rows.items() if word in string(r[7]).lower()]
            parts.append("(%s%s)" % (matches("t.name", word), " OR %s IN (%s)" % (suffix, ", ".join(ids)) if ids else ""))
        return parts

    def item(self, r):
        suffix = int(r["suffix"])
        random = self.data.table("ItemRandomProperties")[0].get(suffix)
        kind, subclass = int(r["kind"]), int(r["subclass"])
        what = next((self.data.table("ItemSubClass")[1](s[10]) for s in self.data.rows("ItemSubClass") if s[0] == kind and s[1] == subclass), "")
        return {"id": int(r["item"]), "suffix": suffix, "name": (r["name"] + " " + self.data.name("ItemRandomProperties", suffix, 7)).strip(),
                "quality": QUALITIES[int(r["quality"])], "level": int(r["level"]), "icon": self.data.looks.icon(int(r["display"])),
                "bonuses": [b for b in (self.data.enchantment(e) for e in (random[2:7] if random else ())) if b],
                "kind": what if what and what != "Miscellaneous" and what != KINDS.get(kind) else "", "class": KINDS.get(kind, "")}

    def person(self, r, who):
        """Who sold or bought: nobody for the server's own goods; a test's bot is gone after it."""
        guid = int(r[who])
        return {"id": guid, "name": "" if r[who + "_name"] == "NULL" else r[who + "_name"]} if guid else None

    def lines(self, rows):
        return [{"id": int(r["id"]), "item": self.item(r), "count": int(r["count"]), "seller": self.person(r, "seller"), "buyer": self.person(r, "buyer"),
                 "buyout": int(r["buyout"]), "price": int(r["price"]), "listed": int(r["listed"]), "ended": int(r["ended"]),
                 "outcome": OUTCOMES[int(r["outcome"])]} for r in rows]

    def browse(self, house, view, query="", kind="", quality="", seller="", sort="", down=False, start=0):
        """A page of one view of a house: "sale" has a row for each kind of item, "listed" and "sold" one for each auction."""
        sale = view == "sale"
        where = ["%s.houseid IN (%s)" % ("a" if sale else "h", ", ".join(map(str, HOUSES[house])))]
        where += self.named(query, "a.item_randompropertyid" if sale else "h.suffix")
        if kind.isdigit():
            where.append("t.class = %d" % int(kind))
        if quality.isdigit():
            where.append("t.Quality >= %d" % int(quality))
        if seller in ("characters", "server"):
            where.append("%s %s 0" % ("a.itemowner" if sale else "h.seller", ">" if seller == "characters" else "="))
        if not sale:
            where.append("h.outcome = 1" if view == "sold" else "h.listed > 0")
        order = SORTS[view].get(sort, SORTS[view][FIRST[view]])
        direction = " DESC" if down else ""
        order = ", ".join(o + direction for o in order.split(", "))
        if order.startswith(("each_", "seller", "buyer")):  # those without one come last either way
            order = "%s IS NULL, %s" % (order.split()[0], order)
        end = " ORDER BY %s, %s LIMIT %d, %d" % (order, "t.name, a.item_template, a.item_randompropertyid" if sale else "h.id DESC", start, PAGE)
        if sale:
            rows = self.data.query(
                "SELECT a.item_template AS item, a.item_randompropertyid AS suffix, " + ITEM + ", COUNT(*) AS auctions, SUM(a.item_count) AS pieces,"
                " MIN(IF(a.buyoutprice, a.buyoutprice / a.item_count, NULL)) AS each_, SUM(a.itemowner > 0) AS theirs, MIN(a.time) AS ends,"
                " COUNT(*) OVER () AS found FROM classiccharacters.auction a JOIN classicmangos.item_template t ON t.entry = a.item_template"
                " WHERE " + " AND ".join(where) + " GROUP BY a.item_template, a.item_randompropertyid" + end)
            out = [{"item": self.item(r), "auctions": int(r["auctions"]), "pieces": int(r["pieces"]), "each": number(r["each_"]),
                    "theirs": int(r["theirs"]), "ends": int(r["ends"])} for r in rows]
        else:
            rows = self.data.query("SELECT h.*, " + ITEM + ", " + ", ".join(NAMES.format("h") % (w, w) for w in ("seller", "buyer"))
                                   + ", COUNT(*) OVER () AS found FROM classiccharacters.auction_history h"
                                   " JOIN classicmangos.item_template t ON t.entry = h.item WHERE " + " AND ".join(where) + end)
            out = self.lines(rows)
        return {"found": int(rows[0]["found"]) if rows else 0, "rows": out, "houses": self.houses()}

    def one(self, house, item, suffix):
        """One kind of item in a house: its auctions, the cheapest first, and what was sold of it lately."""
        of = "houseid IN (%s)" % ", ".join(map(str, HOUSES[house]))
        known = self.data.query("SELECT entry AS item, %d AS suffix, " % suffix + ITEM + " FROM classicmangos.item_template t WHERE entry = %d" % item)
        if not known:
            return None
        up = self.data.query(
            "SELECT a.*, " + NAMES.format("a") % ("itemowner", "itemowner") + ", " + NAMES.format("a") % ("buyguid", "buyguid")
            + ", COUNT(*) OVER () AS found FROM classiccharacters.auction a WHERE a.%s AND a.item_template = %d AND a.item_randompropertyid = %d"
              " ORDER BY a.buyoutprice = 0, a.buyoutprice / a.item_count, a.time LIMIT %d" % (of, item, suffix, PAGE))
        sold = self.data.query("SELECT h.*, " + ITEM + ", " + ", ".join(NAMES.format("h") % (w, w) for w in ("seller", "buyer"))
                               + ", COUNT(*) OVER () AS found FROM classiccharacters.auction_history h JOIN classicmangos.item_template t ON t.entry = h.item"
                                 " WHERE h.%s AND h.item = %d AND h.suffix = %d AND h.outcome = 1 ORDER BY h.ended DESC, h.id DESC LIMIT %d" % (of, item, suffix, PAGE))
        return {"item": self.item(known[0]), "found": int(up[0]["found"]) if up else 0, "sales": int(sold[0]["found"]) if sold else 0, "sold": self.lines(sold),
                "up": [{"id": int(r["id"]), "count": int(r["item_count"]), "buyout": int(r["buyoutprice"]), "bid": int(r["lastbid"]), "start": int(r["startbid"]),
                        "ends": int(r["time"]), "seller": self.person(r, "itemowner"), "bidder": self.person(r, "buyguid")} for r in up]}
