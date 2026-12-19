"""The game client's art for panel.py: files from its MPQ archives, and what a character looks like.

Only reads the client's Data folder. The page decodes and draws the files itself (panel_model.js). The
rules for skin, clothes and geosets (the parts of a model that can be shown or hidden) are the 1.12.1
client's, as worked out in benilla: benilla-formats/src/characters and benilla-app/src/entities/equipment.
"""
import os
import re
import struct
import threading
import zlib

FOLDER = os.environ.get("WOW_DATA") or os.path.expanduser("~/Games/wow-1.12.1/client/Data")


# ---- archives ----

def crypt_table():
    table, seed = [0] * 0x500, 0x100001
    for i in range(256):
        for j in range(i, i + 0x500, 256):
            seed = (seed * 125 + 3) % 0x2AAAAB
            high = (seed & 0xFFFF) << 16
            seed = (seed * 125 + 3) % 0x2AAAAB
            table[j] = high | (seed & 0xFFFF)
    return table


CRYPT = crypt_table()


def hashed(name, kind):
    a, b = 0x7FED7FED, 0xEEEEEEEE
    for c in name.upper().encode("latin-1", "replace"):
        a = CRYPT[kind * 256 + c] ^ (a + b) & 0xFFFFFFFF
        b = (c + a + b + (b << 5) + 3) & 0xFFFFFFFF
    return a


def decrypted(data, key):
    out, b = [], 0xEEEEEEEE
    for v in struct.unpack("<%dI" % (len(data) // 4), data):
        b = (b + CRYPT[0x400 + (key & 0xFF)]) & 0xFFFFFFFF
        v ^= (key + b) & 0xFFFFFFFF
        key = ((~key << 21) + 0x11111111 | key >> 11) & 0xFFFFFFFF
        b = (v + b + (b << 5) + 3) & 0xFFFFFFFF
        out.append(v)
    return out


class Archive:
    DELETED, COMPRESSED = 0x02000000, 0x200

    def __init__(self, path):
        self.path = path
        with open(path, "rb") as f:
            magic, _, _, _, shift, hashes, blocks, count, block_count = struct.unpack("<4sIIHHIIII", f.read(32))
            if magic != b"MPQ\x1a":
                raise OSError("%s is not an MPQ archive" % path)
            self.sector = 512 << shift
            f.seek(hashes)
            table = decrypted(f.read(count * 16), hashed("(hash table)", 3))
            f.seek(blocks)
            table2 = decrypted(f.read(block_count * 16), hashed("(block table)", 3))
        self.files = {(table[i], table[i + 1]): table[i + 3] for i in range(0, len(table), 4) if table[i + 3] < block_count}
        self.blocks = [table2[i:i + 4] for i in range(0, len(table2), 4)]

    def read(self, key):
        """The file's bytes, or None if a patch deleted it."""
        offset, packed, size, flags = self.blocks[self.files[key]]
        if flags & self.DELETED:
            return None
        with open(self.path, "rb") as f:
            f.seek(offset)
            data = f.read(packed)
        if not flags & self.COMPRESSED:
            return data
        sectors = -(-size // self.sector)
        edges = struct.unpack("<%dI" % (sectors + 1), data[:4 * sectors + 4])
        out = []
        for i in range(sectors):
            part, full = data[edges[i]:edges[i + 1]], min(self.sector, size - i * self.sector)
            if len(part) < full:
                if part[0] != 2:
                    raise OSError("unknown compression %d" % part[0])
                part = zlib.decompress(part[1:])
            out.append(part)
        return b"".join(out)


class Client:
    """The archives that hold what the panel shows; a patch's version of a file comes first."""
    NAMES = ["patch-2.mpq", "patch.mpq", "interface.mpq", "texture.mpq", "model.mpq", "misc.mpq", "base.mpq"]

    def __init__(self):
        self.lock = threading.Lock()
        self.archives = None

    def open(self):
        with self.lock:
            if self.archives is None:
                there = {n.lower(): n for n in os.listdir(FOLDER)} if os.path.isdir(FOLDER) else {}
                self.archives = [Archive(os.path.join(FOLDER, there[n])) for n in self.NAMES if n in there]
            return self.archives

    def find(self, name):
        key = hashed(name, 1), hashed(name, 2)
        return next(((a, key) for a in self.open() if key in a.files), (None, key))

    def has(self, name):
        archive, key = self.find(name)
        return bool(archive) and not archive.blocks[archive.files[key]][3] & Archive.DELETED

    def read(self, name):
        archive, key = self.find(name)
        return archive.read(key) if archive else None


# ---- what a character looks like ----

TILES = [(0, 0, 128, 64), (0, 64, 128, 64), (0, 128, 128, 32), (128, 0, 128, 64),  # on the 256x256 skin
         (128, 64, 128, 32), (128, 96, 128, 64), (128, 160, 128, 64), (128, 224, 128, 32)]
TILE_FOLDERS = ["ArmUpper", "ArmLower", "Hand", "TorsoUpper", "TorsoLower", "LegUpper", "LegLower", "Foot"]
FACE_UPPER, FACE_LOWER = (0, 160, 128, 32), (0, 192, 128, 64)
SHIRT, CHEST, BELT, LEGS, BOOTS, WRISTS, GLOVES, TABARD = range(8)
CLOTHES = {3: SHIRT, 4: CHEST, 5: BELT, 6: LEGS, 7: BOOTS, 8: WRISTS, 9: GLOVES, 18: TABARD}  # by equipment slot
# For each of the clothes above, where it comes in the order of painting on each tile; None: not at all.
N = None
ORDER = [[0, 0, N, 0, 0, N, N, N], [1, 1, N, 1, 1, 1, 1, N], [N, N, N, N, N, 2, N, N], [N, N, N, N, N, 0, 0, N],
         [N, N, N, N, N, N, 2, 0], [N, 2, N, N, N, N, N, N], [N, 3, 0, N, N, N, N, N], [N, N, N, 4, 4, N, N, N]]
HIDE_HELM, HIDE_CLOAK = 0x400, 0x800  # characters.playerFlags


class Looks:
    def __init__(self, data, client):
        self.data, self.client = data, client

    def display(self, number):
        """A row of ItemDisplayInfo with its names read."""
        rows, string = self.data.table("ItemDisplayInfo")
        r = rows.get(number)
        return r and {"models": [string(x) for x in r[1:3]], "textures": [string(x) for x in r[3:5]], "icon": string(r[5]),
                      "groups": r[6:9], "flags": r[9], "helm": r[12:14], "cloth": [string(x) for x in r[14:22]]}

    def icon(self, number):
        rows, string = self.data.table("ItemDisplayInfo")
        return string(rows[number][5]) if number in rows else ""

    def sections(self):
        """CharSections: the textures for (race, sex, kind, style, colour)."""
        rows, string = self.data.table("CharSections")
        out = {}
        for r in sorted(rows.values(), key=lambda r: not r[9] & 1):  # the standard ones last, so that they win
            out[r[1:6]] = [string(x) for x in r[6:9]]
        return out

    def look(self, row, worn):
        """What the page needs to draw a character: files, what goes where, and the visible geosets.
        row: from the characters table. worn: {equipment slot: (display number, inventory type)}."""
        race, sex, flags = int(row["race"]), int(row["gender"]), int(row["playerFlags"])
        looks, more = int(row["playerBytes"]), int(row["playerBytes2"])
        skin, face, hair, hair_colour = (looks >> s & 255 for s in (0, 8, 16, 24))
        beard = more & 255
        races, string = self.data.table("ChrRaces")
        folder, prefix = string(races[race][15]), string(races[race][6])
        gender = "Female" if sex else "Male"
        gear = {slot: self.display(d) for slot, (d, _) in worn.items()}
        gear = {slot: d for slot, d in gear.items() if d}
        if flags & HIDE_HELM:
            gear.pop(0, None)
        if flags & HIDE_CLOAK:
            gear.pop(14, None)
        clothes = [None] * 8
        for slot, index in CLOTHES.items():
            clothes[index] = gear.get(slot)
        section = self.sections()
        texture = lambda kind, style, colour, i: section.get((race, sex, kind, style, colour), ["", "", ""])[i]
        emblem = [int(row[f]) if row[f].lstrip("-").isdigit() else -1 for f in
                  ("BackgroundColor", "BorderStyle", "BorderColor", "EmblemStyle", "EmblemColor")]
        painted = self.paint(clothes, sex, None if -1 in emblem else emblem)
        layers = [(texture(1, face, skin, 0), FACE_LOWER), (texture(1, face, skin, 1), FACE_UPPER),
                  (texture(2, beard, hair_colour, 0), FACE_LOWER), (texture(2, beard, hair_colour, 1), FACE_UPPER),
                  (texture(3, hair, hair_colour, 1), FACE_LOWER), (texture(3, hair, hair_colour, 2), FACE_UPPER)]
        for i, tile, over in (0, 5, 2), (1, 3, 3):  # underwear, where nothing covers it
            if not any(t == tile and order < over for t, order, _ in painted):
                layers.append((texture(4, 0, skin, i), TILES[tile]))
        layers += [(name, TILES[tile]) for tile, _, name in painted]
        hair_file = texture(3, hair, hair_colour, 0) or texture(3, 1, hair_colour, 0)
        textures = {"1": texture(0, 0, skin, 0), "6": hair_file, "8": texture(0, 0, skin, 1)}
        if 14 in gear and gear[14]["textures"][0]:
            textures["2"] = "Item\\ObjectComponents\\Cape\\%s.blp" % gear[14]["textures"][0]
        # The client has none for these two either.
        background = "Interface\\DressUpFrame\\DressUpBackground-" + {"Gnome": "Dwarf", "Troll": "Orc"}.get(folder, folder)
        return {"model": "Character\\%s\\%s\\%s%s.m2" % (folder, gender, folder, gender),
                "textures": {k: v for k, v in textures.items() if v and self.client.has(v)},
                "layers": [{"file": f, "at": at} for f, at in layers if f and self.client.has(f)],
                "geosets": sorted(self.geosets(race, sex, hair, beard, clothes, painted, gear.get(0), gear.get(14))),
                "attached": self.attached(gear, worn, prefix + ("F" if sex else "M")),
                "background": background if self.client.has(background + "1.blp") else ""}

    def paint(self, clothes, sex, emblem):
        """Which clothes are painted on the skin: (tile, order, file)."""
        out = []
        robe = lambda i: bool(clothes[i] and clothes[i]["groups"][2])
        for tile, folder in enumerate(TILE_FOLDERS):
            cells = {}
            for i, d in enumerate(clothes):
                order = ORDER[i][tile]
                if not d or order is None or not d["cloth"][tile]:
                    continue
                if tile == 1 and d["groups"][0]:  # long gloves go over sleeves, sleeves over bracers
                    order = {GLOVES: 6, CHEST: 5}.get(i, order)
                if tile == 6:
                    if i == BOOTS and d["groups"][0]:
                        order = 3
                    elif robe(i):
                        order = 3 if i == LEGS and robe(CHEST) else 4
                base = "Item\\TextureComponents\\%sTexture\\%s_" % (folder, d["cloth"][tile])
                name = next((n for n in (base + "U.blp", base + "FM"[not sex] + ".blp") if self.client.has(n)), None)
                if name:
                    cells[order] = (tile, order, name)
            if emblem and tile in (3, 4) and clothes[TABARD] and clothes[TABARD]["flags"] & 1:  # a guild's tabard
                half = "TU" if tile == 3 else "TL"
                for order, name in ((2, "Background_%02d_" % emblem[0]), (3, "Border_%02d_%02d_" % (emblem[1], emblem[2])),
                                    (4, "Emblem_%02d_%02d_" % (emblem[3], emblem[4]))):
                    cells[order] = (tile, order, "Textures\\GuildEmblems\\%s%s_U.blp" % (name, half))
            out += [cells[order] for order in sorted(cells)]
        return out

    def geosets(self, race, sex, hair, beard, clothes, painted, helm, cloak):
        shown = {g: g * 100 + 1 for g in range(16)}  # one for each group of a hundred: the bare body
        shown[7] = 702
        extra = {0}
        for r in self.data.rows("CharHairGeosets"):
            if r[1:4] == (race, sex, hair):
                shown[0] = max(1, r[4])
                break
        for r in self.data.rows("CharacterFacialHairStyles"):
            if r[:3] == (race, sex, beard):
                shown[1], shown[3], shown[2] = 100 + r[6], 300 + r[7], 200 + r[8]
                break
        if helm and helm["models"][0]:
            hides = self.data.table("HelmetGeosetVisData")[0].get(helm["helm"][sex])
            for group, mask in zip((0, 1, 2, 3, 7), hides[1:6] if hides else ()):
                if mask >> race & 1:
                    shown[group] = group * 100 + 1
        group = lambda i, n: clothes[i]["groups"][n] if clothes[i] else 0
        robe = group(CHEST, 2) or group(LEGS, 2)
        if group(GLOVES, 0):
            shown[4] = 401 + group(GLOVES, 0)
        elif group(CHEST, 0):
            extra.add(801 + group(CHEST, 0))
        if group(SHIRT, 0) and not any(tile == 1 and order > 0 for tile, order, _ in painted):
            extra.add(801 + group(SHIRT, 0))
        if robe:
            for g in 5, 11, 13:
                shown.pop(g)
            extra.add(1301 + robe)
        elif group(BOOTS, 0):
            shown[5] = 501 + group(BOOTS, 0)
        elif group(LEGS, 1):
            extra.add(901 + group(LEGS, 1))
        if not robe and group(TABARD, 0):
            extra.add(1201 + group(TABARD, 0))
        if not group(CHEST, 2) and not group(TABARD, 0):
            if group(SHIRT, 1):
                extra.add(1001 + group(SHIRT, 1))
            if group(LEGS, 0):
                extra.add(1102 + group(LEGS, 0))
        if cloak and cloak["groups"][0]:
            shown[15] = 1501 + cloak["groups"][0]
        return set(shown.values()) | extra

    def attached(self, gear, worn, wearer):
        """Models of their own: helm, shoulders and what is held; "at" is the body's attachment point."""
        out = []

        def add(slot, folder, side, at, suffix=""):
            d = gear.get(slot)
            if not d or not d["models"][side]:
                return
            model = "Item\\ObjectComponents\\%s\\%s%s.m2" % (folder, os.path.splitext(d["models"][side])[0], suffix)
            if self.client.has(model):
                skin = d["textures"][side]
                out.append({"model": model, "at": at, "textures": {"2": "Item\\ObjectComponents\\%s\\%s.blp" % (folder, skin)} if skin else {}})

        add(0, "Head", 0, 11, "_" + wearer)
        add(2, "Shoulder", 0, 6)
        add(2, "Shoulder", 1, 5)
        add(15, "Weapon", 0, 1)
        if 16 in gear:
            shield = worn[16][1] == 14
            add(16, "Shield" if shield else "Weapon", 0, 0 if shield else 2)
        if 15 not in gear and 16 not in gear and 17 in gear:
            add(17, "Weapon", 0, 2 if worn[17][1] == 15 else 1)  # a bow is held in the left hand
        return out


ART = re.compile(r"[\w '()\-.]+(\\[\w '()\-.]+)*\.(blp|m2)", re.I)  # what the page may ask for
