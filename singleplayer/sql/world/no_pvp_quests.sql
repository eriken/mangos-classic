-- No quests for battlegrounds or fighting players, for players and bots alike (2026-12-22, the user's choice). Nobody offers the
-- quests that the game marks as PvP (Type 41), nor the unmarked ones that belong to a battleground: Alterac Valley (2597),
-- Warsong Gulch (3277), Arathi Basin (3358) and the sort for battlegrounds (-25). The mark is also on Arena Master and Arena
-- Grandmaster in Stranglethorn, and on some of the holidays, Silithus and the Eastern Plaguelands.
-- 41 of 100 bots carried a quest for Warsong Gulch, where they never go. Quests against the other side's creatures stay.
-- So do the three Messages to the Wildhammer (Hinterlands), marked PvP though they only involve creatures.
-- The quests themselves stay in quest_template, and one that is already in a log can still be handed in.
DELETE FROM creature_questrelation WHERE quest IN (SELECT entry FROM quest_template WHERE Type = 41 OR ZoneOrSort IN (2597, 3277, 3358, -25));
DELETE FROM gameobject_questrelation WHERE quest IN (SELECT entry FROM quest_template WHERE Type = 41 OR ZoneOrSort IN (2597, 3277, 3358, -25));
UPDATE item_template SET startquest = 0 WHERE startquest IN (SELECT entry FROM quest_template WHERE Type = 41 OR ZoneOrSort IN (2597, 3277, 3358, -25));
INSERT IGNORE INTO creature_questrelation (id, quest) VALUES (14738, 7841), (14738, 7842), (14738, 7843);
