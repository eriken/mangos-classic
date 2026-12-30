-- Riding and mounts for less (2026-12-30, the user's choice), for players and bots alike:
--   level 40: training 25 gold instead of 90, a mount 5 gold instead of 10
--   level 60: training 75 gold instead of 900, a mount 15 gold instead of 100
-- Mounts for honor (10 gold) and those of Alterac Valley keep their price.
UPDATE npc_trainer SET spellcost = 250000 WHERE spell = 33389;
UPDATE npc_trainer SET spellcost = 750000 WHERE spell = 33392;
UPDATE item_template SET BuyPrice = 50000 WHERE RequiredSkill = 762 AND RequiredLevel = 40 AND BuyPrice = 100000 AND RequiredHonorRank = 0;
UPDATE item_template SET BuyPrice = 150000 WHERE RequiredSkill = 762 AND RequiredLevel = 60 AND BuyPrice = 1000000 AND RequiredHonorRank = 0 AND SellPrice = 0;
