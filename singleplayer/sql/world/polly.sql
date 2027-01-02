-- Plundering the Plunderers (2381), a quest for the Horde's rogues. Who feeds Polly (50) a cracker has the small Polly (18) before
-- them, and she had nothing on her, so the quest could only be done by killing the big one. And the two buttons of Wrenix's
-- machine gave each other's item: the yellow one is labeled Thieves' Tools, the red one E.C.A.C.
UPDATE creature_template SET LootId = 7168 WHERE Entry = 7168;
DELETE FROM creature_loot_template WHERE entry = 7168 AND item = 7968;
INSERT INTO creature_loot_template (entry, item, ChanceOrQuestChance, groupid, mincountOrRef, maxcount, condition_id, comments) VALUES (7168, 7968, -100, 0, 1, 1, 0, 'Southsea Treasure');
UPDATE gossip_menu_option SET action_script_id = 52401 WHERE menu_id = 524 AND id = 0;
UPDATE gossip_menu_option SET action_script_id = 52402 WHERE menu_id = 524 AND id = 1;
