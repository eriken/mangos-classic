-- The Darkmoon Faire is switched off (Event.Disabled in singleplayer/config/mangosd.conf), and with it
-- the only place to hand in a deck. The cards no longer drop.
-- 49003 and 49004 hold nothing but the cards Two to Eight; 19227, 19258, 19268 and 19276 are the aces.
DELETE FROM creature_loot_template WHERE mincountOrRef IN (-49003, -49004) OR item IN (19227, 19258, 19268, 19276);
DELETE FROM reference_loot_template WHERE entry IN (49003, 49004);
