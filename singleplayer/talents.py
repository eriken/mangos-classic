#!/usr/bin/env python3
"""Levelling talents for the bots: checks the plans below against the talent trees and prints the lines for
config/aiplayerbot.conf (AiPlayerbot.PremadeSpecLink.<class>.<spec>.<level>).

  python3 singleplayer/talents.py        with the panel running, which knows the trees

Upstream has a build for level 60 only, and fills it from the top row down: a priest starts with ten points in
resistances. A plan is for every spec with that main tree, in steps of five points up to level 40; after that the
bot moves on to its own build for 60. Changing talents costs a bot nothing, it is done as it gains a level.
"""
import json, os, re, sys, urllib.request

PANEL = 'http://localhost:8090/api/characters'
CLASSES = {1: 'Warrior', 2: 'Paladin', 3: 'Hunter', 4: 'Rogue', 5: 'Priest', 7: 'Shaman', 8: 'Mage', 9: 'Warlock', 11: 'Druid'}
LEVELS = [14, 19, 24, 29, 34, 40]  # 5, 10, 15, 20, 25 and 31 points

PLANS = {
    ('Warrior', 0): 'Improved Heroic Strike 3, Improved Rend 2 | Improved Rend 1, Tactical Mastery 4 | Tactical Mastery 1, Anger Management 1, Deep Wounds 3 |'
                    'Two-Handed Weapon Specialization 5 | Sweeping Strikes 1, Impale 2, Improved Overpower 2 | Improved Charge 2, Deflection 3, Mortal Strike 1',
    ('Warrior', 1): 'Cruelty 5 | Unbridled Wrath 5 | Blood Craze 3, Piercing Howl 1, Improved Battle Shout 1 | Enrage 5 | Death Wish 1, Improved Battle Shout 4 |'
                    'Flurry 5, Bloodthirst 1',
    ('Warrior', 2): 'Shield Specialization 5 | Improved Bloodrage 2, Toughness 3 | Last Stand 1, Improved Revenge 3, Improved Shield Block 1 |'
                    'Improved Shield Block 2, Toughness 2, Defiance 1 | Concussion Blow 1, Defiance 4 | One-Handed Weapon Specialization 5, Shield Slam 1',
    ('Paladin', 0): 'Divine Strength 5 | Improved Seal of Righteousness 5 | Healing Light 3, Consecration 1, Divine Intellect 1 | Illumination 5 |'
                    'Divine Favor 1, Divine Intellect 4 | Holy Power 5, Holy Shock 1',
    ('Paladin', 1): 'Redoubt 5 | Toughness 5 | Blessing of Kings 1, Shield Specialization 3, Anticipation 1 | Improved Hammer of Justice 3, Anticipation 2 |'
                    'Blessing of Sanctuary 1, Reckoning 4 | One-Handed Weapon Specialization 5, Holy Shield 1',
    ('Paladin', 2): 'Benediction 5 | Improved Judgement 2, Deflection 3 | Seal of Command 1, Conviction 4 | Conviction 1, Pursuit of Justice 2, Vindication 2 |'
                    'Two-Handed Weapon Specialization 3, Sanctity Aura 1, Vindication 1 | Vengeance 5, Repentance 1',
    ('Hunter', 0): 'Improved Aspect of the Hawk 5 | Thick Hide 3, Improved Revive Pet 2 | Unleashed Fury 5 | Ferocity 5 |'
                   'Intimidation 1, Bestial Discipline 2, Bestial Swiftness 1, Endurance Training 1 | Frenzy 5, Bestial Wrath 1',
    ('Hunter', 1): "Efficiency 5 | Lethal Shots 5 | Aimed Shot 1, Hawk Eye 3, Improved Hunter's Mark 1 | Mortal Shots 5 |"
                   "Scatter Shot 1, Barrage 3, Improved Hunter's Mark 1 | Ranged Weapon Specialization 5, Trueshot Aura 1",
    ('Hunter', 2): 'Monster Slaying 3, Humanoid Slaying 2 | Savage Strikes 2, Humanoid Slaying 1, Deflection 2 | Survivalist 5 | Surefooted 3, Deterrence 1, Deflection 1 |'
                   'Killer Instinct 3, Counterattack 1, Deflection 1 | Lightning Reflexes 5, Wyvern Sting 1',
    ('Rogue', 1): 'Improved Sinister Strike 2, Lightning Reflexes 3 | Deflection 5 | Riposte 1, Precision 4 | Precision 1, Dual Wield Specialization 4 |'
                  'Blade Flurry 1, Dual Wield Specialization 1, Endurance 2, Lightning Reflexes 1 | Aggression 3, Lightning Reflexes 1, Improved Sprint 1, Adrenaline Rush 1',
    ('Priest', 0): 'Wand Specialization 5 | Improved Power Word: Shield 3, Improved Power Word: Fortitude 2 | Inner Focus 1, Meditation 3, Martyrdom 1 | Mental Agility 5 |'
                   'Divine Spirit 1, Mental Strength 4 | Mental Strength 1, Force of Will 4, Power Infusion 1',
    ('Priest', 1): 'Holy Specialization 5 | Divine Fury 5 | Holy Nova 1, Blessed Recovery 3, Inspiration 1 | Searing Light 2, Improved Healing 3 | Spiritual Guidance 5 |'
                   'Spiritual Healing 5, Inspiration 1',
    ('Priest', 2): 'Spirit Tap 5 | Improved Shadow Word: Pain 2, Shadow Focus 3 | Mind Flay 1, Improved Mind Blast 4 | Shadow Weaving 5 |'
                   'Vampiric Embrace 1, Improved Mind Blast 1, Shadow Focus 2, Shadow Reach 1 | Darkness 5, Shadowform 1',
    ('Shaman', 0): 'Concussion 5 | Call of Flame 3, Convection 2 | Elemental Focus 1, Call of Thunder 4 | Call of Thunder 1, Convection 3, Eye of the Storm 1 |'
                   'Elemental Fury 1, Storm Reach 2, Reverberation 2 | Lightning Mastery 5, Elemental Mastery 1',
    ('Shaman', 1): 'Ancestral Knowledge 5 | Thundering Strikes 5 | Two-Handed Axes and Maces 1, Improved Ghost Wolf 2, Improved Lightning Shield 2 | Flurry 5 |'
                   'Elemental Weapons 3, Parry 1, Toughness 1 | Weapon Mastery 5, Stormstrike 1',
    ('Shaman', 2): "Improved Healing Wave 5 | Totemic Focus 5 | Nature's Guidance 3, Totemic Mastery 1, Healing Focus 1 | Tidal Mastery 5 |"
                   "Nature's Swiftness 1, Healing Way 3, Tidal Focus 1 | Purification 5, Tidal Focus 1",
    ('Mage', 0): 'Improved Arcane Missiles 5 | Arcane Concentration 5 | Arcane Resilience 1, Arcane Focus 4 | Arcane Meditation 3, Arcane Focus 1, Arcane Subtlety 1 |'
                 'Presence of Mind 1, Arcane Mind 4 | Arcane Mind 1, Arcane Instability 3, Magic Attunement 1, Arcane Power 1',
    ('Mage', 1): 'Improved Fireball 5 | Ignite 5 | Pyroblast 1, Burning Soul 2, Incinerate 2 | Master of Elements 3, Improved Scorch 2 |'
                 'Blast Wave 1, Critical Mass 3, Improved Scorch 1 | Fire Power 5, Combustion 1',
    ('Mage', 2): 'Improved Frostbolt 5 | Ice Shards 5 | Piercing Ice 3, Improved Frost Nova 2 | Shatter 5 | Ice Block 1, Frost Channeling 3, Cold Snap 1 |'
                 'Permafrost 3, Arctic Reach 2, Ice Barrier 1',
    ('Warlock', 0): 'Improved Corruption 5 | Improved Life Tap 2, Improved Drain Life 3 | Improved Curse of Agony 3, Amplify Curse 1, Improved Drain Life 1 |'
                    'Nightfall 2, Grim Reach 2, Improved Drain Life 1 | Siphon Life 1, Fel Concentration 4 | Shadow Mastery 5, Dark Pact 1',
    ('Warlock', 1): 'Demonic Embrace 5 | Improved Voidwalker 3, Fel Intellect 2 | Fel Domination 1, Fel Stamina 4 | Unholy Power 5 |'
                    'Master Summoner 2, Fel Stamina 1, Fel Intellect 2 | Master Demonologist 5, Fel Intellect 1',
    ('Warlock', 2): 'Improved Shadow Bolt 5 | Bane 5 | Shadowburn 1, Devastation 4 | Devastation 1, Improved Firebolt 2, Destructive Reach 2 |'
                    'Ruin 1, Improved Immolate 4 | Improved Immolate 1, Emberstorm 4, Conflagrate 1',
    ('Druid', 0): "Improved Wrath 5 | Improved Moonfire 5 | Nature's Reach 2, Improved Thorns 3 | Vengeance 5 | Nature's Grace 1, Moonglow 3, Natural Weapons 1 |"
                  'Moonfury 5, Moonkin Form 1',
    ('Druid', 1): 'Ferocity 5 | Thick Hide 3, Brutal Impact 2 | Feline Swiftness 2, Sharpened Claws 3 | Predatory Strikes 3, Primal Fury 2 |'
                  'Savage Fury 2, Blood Frenzy 2, Feral Charge 1 | Heart of the Wild 5, Leader of the Pack 1',
    ('Druid', 2): "Improved Mark of the Wild 5 | Improved Healing Touch 5 | Reflection 3, Insect Swarm 1, Nature's Focus 1 | Improved Rejuvenation 3, Nature's Focus 2 |"
                  "Nature's Swiftness 1, Gift of Nature 4 | Improved Regrowth 5, Gift of Nature 1",
}


def fetch(url):
    return json.load(urllib.request.urlopen(url, timeout=20))


def trees():
    """class -> its three trees, each a list of talents in the order of the links"""
    found, start = {}, 0
    while len(found) < len(CLASSES):
        page = fetch(f'{PANEL}?from={start}')['characters']
        if not page:
            sys.exit('no character of: ' + ', '.join(set(CLASSES.values()) - set(found)))
        for c in page:
            if c['class'] not in found and c['class'] in CLASSES.values():
                talents = fetch(f"{PANEL}/{c['name']}")['talents']
                found[c['class']] = [sorted(t['talents'], key=lambda x: (x['row'], x['column'])) for t in talents]
        start += len(page)
    return found


def link(tab, ranks):
    return '-' * tab + ''.join(map(str, ranks)).rstrip('0')


def links(cls, tab, plan, tree):
    """the link after each step; stops at a talent that isn't there, not open yet or already full"""
    names = [t['name'] for t in tree]
    ranks, out = [0] * len(tree), []
    for level, step in zip(LEVELS, plan.split('|'), strict=True):
        parts = [part.strip().rsplit(' ', 1) for part in step.split(',')]
        # Within a build the server fills from the top row, left to right: where the plan has another order it needs more steps.
        reorder = [names.index(n) for n, _ in parts if n in names] != sorted(names.index(n) for n, _ in parts if n in names)
        for n, (name, points) in enumerate(parts):
            if name not in names:
                sys.exit(f'{cls}: no talent "{name}"')
            i, t = names.index(name), tree[names.index(name)]
            if sum(ranks) < 5 * t['row']:
                sys.exit(f'{cls}, level {level}: {name} is in row {t["row"] + 1}, with {sum(ranks)} points spent')
            before = t['after']
            if before is not None and ranks[before] < tree[before]['of']:
                sys.exit(f'{cls}, level {level}: {name} needs {names[before]}')
            ranks[i] += int(points)
            if ranks[i] > t['of']:
                sys.exit(f'{cls}, level {level}: {name} has {t["of"]} ranks')
            if reorder and n < len(parts) - 1:
                out.append((sum(ranks) + 9, link(tab, ranks)))
        want = 31 if level == 40 else level - 9
        if sum(ranks) != want:
            sys.exit(f'{cls} tree {tab}, level {level}: {sum(ranks)} points, not {want}')
        out.append((level, link(tab, ranks)))
    return out


def main():
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    with open(f'{root}/playerbots/playerbot/aiplayerbot.conf.dist.in', encoding='utf-8') as f:
        specs = re.findall(r'^AiPlayerbot\.PremadeSpecLink\.(\d+)\.(\d+)\.(\d+) = (\S+)', f.read(), re.M)
    early = {(c, s) for c, s, level, _ in specs if int(level) < 60}
    grid = trees()
    plans = {key: links(*key, plan, grid[key[0]][key[1]]) for key, plan in PLANS.items()}
    for c, s, level, build in specs:
        if (c, s) in early or int(c) not in CLASSES:
            continue
        points = [sum(map(int, part)) if part else 0 for part in build.split('-')]
        key = (CLASSES[int(c)], points.index(max(points)))
        if key not in plans:
            print(f'no plan for {key}, spec {c}.{s}', file=sys.stderr)
            continue
        for at, step in plans[key]:
            print(f'AiPlayerbot.PremadeSpecLink.{c}.{s}.{at} = {step}')


if __name__ == '__main__':
    main()
