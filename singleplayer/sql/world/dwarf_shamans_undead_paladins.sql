-- Dwarf shamans (3, 7) and undead paladins (5, 2), an experiment of 2026-12-25 at the user's wish: both classes on both sides.
-- Their lessons all come from trainers, since the class quests are for the other side. The server hands a shaman without those quests
-- the four totems (Player::GiveTotemsWithoutQuests), and the horse is the skeletal one any undead buys.

-- Where they start, as every dwarf and undead does.
DELETE FROM playercreateinfo WHERE (race, class) IN ((3, 7), (5, 2));
INSERT INTO playercreateinfo (race, class, map, zone, position_x, position_y, position_z, orientation)
  SELECT race, IF(race = 3, 7, 2), map, zone, position_x, position_y, position_z, orientation FROM playercreateinfo WHERE (race, class) IN ((3, 1), (5, 1));

-- Their stats: the class as another race has it, plus what the two races differ by as warriors. For troll and
-- tauren shamans this rule gives the game's own numbers.
DELETE FROM player_levelstats WHERE (race, class) IN ((3, 7), (5, 2));
INSERT INTO player_levelstats (race, class, level, str, agi, sta, inte, spi)
  SELECT own.race, c.class, c.level, c.str + own.str - other.str, c.agi + own.agi - other.agi, c.sta + own.sta - other.sta,
         c.inte + own.inte - other.inte, c.spi + own.spi - other.spi
  FROM player_levelstats c
  JOIN player_levelstats other ON other.race = c.race AND other.class = 1 AND other.level = c.level
  JOIN player_levelstats own ON own.race = IF(c.class = 7, 3, 5) AND own.class = 1 AND own.level = c.level
  WHERE (c.race, c.class) IN ((2, 7), (3, 2));

-- What they know: what both races of the class share, and what both classes of the race share.
DELETE FROM playercreateinfo_spell WHERE (race, class) IN ((3, 7), (5, 2));
INSERT INTO playercreateinfo_spell (race, class, Spell, Note)
  SELECT 3, 7, a.Spell, a.Note FROM playercreateinfo_spell a JOIN playercreateinfo_spell b ON b.Spell = a.Spell AND b.race = 8 AND b.class = 7
    WHERE a.race = 2 AND a.class = 7 AND a.Spell <> 669 -- Orcish
  UNION SELECT 3, 7, a.Spell, a.Note FROM playercreateinfo_spell a JOIN playercreateinfo_spell b ON b.Spell = a.Spell AND b.race = 3 AND b.class = 5
    WHERE a.race = 3 AND a.class = 2;
INSERT INTO playercreateinfo_spell (race, class, Spell, Note)
  SELECT 5, 2, a.Spell, a.Note FROM playercreateinfo_spell a JOIN playercreateinfo_spell b ON b.Spell = a.Spell AND b.race = 3 AND b.class = 2
    WHERE a.race = 1 AND a.class = 2 AND a.Spell <> 668 -- Common
  UNION SELECT 5, 2, a.Spell, a.Note FROM playercreateinfo_spell a JOIN playercreateinfo_spell b ON b.Spell = a.Spell AND b.race = 5 AND b.class = 5
    WHERE a.race = 5 AND a.class = 1;

-- Buttons: attack, the first two spells, the racials, drink and food.
DELETE FROM playercreateinfo_action WHERE (race, class) IN ((3, 7), (5, 2));
INSERT INTO playercreateinfo_action (race, class, button, action, type) VALUES
  (3, 7, 0, 6603, 0), (3, 7, 1, 403, 0), (3, 7, 2, 331, 0), (3, 7, 3, 20594, 0), (3, 7, 4, 2481, 0), (3, 7, 10, 159, 128), (3, 7, 11, 4540, 128),
  (5, 2, 0, 6603, 0), (5, 2, 1, 20154, 0), (5, 2, 2, 635, 0), (5, 2, 3, 20577, 0), (5, 2, 10, 159, 128), (5, 2, 11, 4604, 128);

-- Clothes and weapon. The other pairs have theirs in the client's CharStartOutfit.dbc.
DELETE FROM playercreateinfo_item WHERE (race, class) IN ((3, 7), (5, 2));
INSERT INTO playercreateinfo_item (race, class, itemid, amount) VALUES
  (3, 7, 153, 1), (3, 7, 154, 1), (3, 7, 36, 1), (3, 7, 159, 2), (3, 7, 4540, 4), (3, 7, 6948, 1),
  (5, 2, 45, 1), (5, 2, 43, 1), (5, 2, 44, 1), (5, 2, 2361, 1), (5, 2, 159, 2), (5, 2, 4604, 4), (5, 2, 6948, 1);

-- Lessons: all of the class, and those that others get for quests, only for these races (condition_id has 16 bits here).
DELETE FROM conditions WHERE condition_entry IN (64001, 64002);
INSERT INTO conditions (condition_entry, type, value1, value2, comments) VALUES
  (64001, 14, 4, 64, 'Dwarf shaman'), (64002, 14, 16, 2, 'Undead paladin');
DELETE FROM npc_trainer_template WHERE entry IN (201, 202);
INSERT INTO npc_trainer_template (entry, spell, spellcost, reqskill, reqskillvalue, reqlevel, ReqAbility1, ReqAbility2, ReqAbility3, condition_id)
  SELECT entry + IF(entry = 61, 140, 181), spell, spellcost, reqskill, reqskillvalue, reqlevel, ReqAbility1, ReqAbility2, ReqAbility3, condition_id
  FROM npc_trainer_template WHERE entry IN (61, 21);
INSERT INTO npc_trainer_template (entry, spell, spellcost, reqlevel, condition_id) VALUES
  (201, 8073, 100, 4, 64001),   -- Stoneskin Totem
  (201, 2075, 400, 10, 64001),  -- Searing Totem
  (201, 5396, 2200, 20, 64001), -- Healing Stream Totem
  (202, 7329, 1000, 12, 64002), -- Redemption
  (202, 5503, 4000, 20, 64002); -- Sense Undead

-- The trainers, each made from another class trainer beside the spot (level, faction and flags fit the town).
DROP TEMPORARY TABLE IF EXISTS new_trainers;
CREATE TEMPORARY TABLE new_trainers (entry INT, guid INT, origin INT, name VARCHAR(60), class INT, display INT, equipment INT, gossip INT, x FLOAT, y FLOAT, z FLOAT, o FLOAT);
INSERT INTO new_trainers VALUES
  (190001, 5400001, 926,  'Hilda Windbraid',   7, 7382,  3173, 4516, -6117.5, 386.5,  395.6, 5.6),   -- Anvilmar
  (190002, 5400002, 1232, 'Torvald Stonecall', 7, 7001,  3173, 4516, -5589.8, -539.8, 403.6, 0.6),   -- Kharanos
  (190003, 5400003, 5149, 'Orrin Skybeard',    7, 6845,  3344, 4516, -4597.5, -898.5, 502.9, 4.3),   -- Ironforge
  (190004, 5400004, 2123, 'Brother Aldwin',    2, 2614,  1232, 4677, 1843.5,  1630.5, 97.0,  5.6),   -- Deathknell
  (190005, 5400005, 2129, 'Sister Merrin',     2, 2658,  1232, 4677, 2268.6,  247.6,  41.2,  3.3),   -- Brill
  (190006, 5400006, 4607, 'Osric the Unbowed', 2, 10474, 5149, 4677, 1780.0,  403.5,  -57.1, 2.2);   -- Undercity
DROP TEMPORARY TABLE IF EXISTS made;
CREATE TEMPORARY TABLE made SELECT t.*, n.entry AS new_entry FROM creature_template t JOIN new_trainers n ON n.origin = t.Entry;
UPDATE made m JOIN new_trainers n ON n.entry = m.new_entry
  SET m.Entry = n.entry, m.Name = n.name, m.SubName = IF(n.class = 7, 'Shaman Trainer', 'Paladin Trainer'), m.DisplayId1 = n.display,
      m.EquipmentTemplateId = n.equipment, m.GossipMenuId = n.gossip, m.TrainerClass = n.class, m.TrainerTemplateId = IF(n.class = 7, 201, 202),
      m.NpcFlags = 17, m.AIName = '', m.ScriptName = ''; -- 17: talks and trains, has no quests
ALTER TABLE made DROP COLUMN new_entry;
DELETE FROM creature_template WHERE Entry BETWEEN 190001 AND 190006;
INSERT INTO creature_template SELECT * FROM made;
DELETE FROM creature WHERE guid BETWEEN 5400001 AND 5400006;
INSERT INTO creature (guid, id, map, spawnMask, position_x, position_y, position_z, orientation, spawntimesecsmin, spawntimesecsmax, spawndist, MovementType)
  SELECT guid, entry, 0, 1, x, y, z, o, 180, 180, 0, 0 FROM new_trainers;
DROP TEMPORARY TABLE new_trainers;
DROP TEMPORARY TABLE made;
