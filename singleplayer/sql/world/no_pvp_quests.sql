-- No PvP quests, for players and bots alike (2026-12-22, the user's choice): nobody offers the quests that the game marks as
-- PvP (Type 41) any more. Besides the battlegrounds' those are Arena Master and Arena Grandmaster in Stranglethorn, and some
-- of the holidays, the Hinterlands, Alterac Valley's recruiters, Silithus and the Eastern Plaguelands. 41 of 100 bots
-- carried a quest for Warsong Gulch, where they never go. Quests against the other side's creatures are not marked and stay.
-- The quests themselves stay in quest_template, and one that is already in a log can still be handed in.
DELETE FROM creature_questrelation WHERE quest IN (SELECT entry FROM quest_template WHERE Type = 41);
DELETE FROM gameobject_questrelation WHERE quest IN (SELECT entry FROM quest_template WHERE Type = 41);
UPDATE item_template SET startquest = 0 WHERE startquest IN (SELECT entry FROM quest_template WHERE Type = 41);
