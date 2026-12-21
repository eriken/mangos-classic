-- Bots keep out of areas rated above their level. Moonglade is rated 15 from the client's exploration level, but it is
-- a sanctuary, and druids are sent there at level 10 for Bear Form. Rated 10 here, with its four sub-areas.
-- playerbots makes this table at the first server start and fills in only the areas that are missing.
CREATE TABLE IF NOT EXISTS `ai_playerbot_zone_level` (`id` bigint(20) NOT NULL, `level` bigint(20) NOT NULL, PRIMARY KEY (`id`));
REPLACE INTO `ai_playerbot_zone_level` (`id`, `level`) VALUES (493, 10), (656, 10), (2361, 10), (2362, 10), (2363, 10);
