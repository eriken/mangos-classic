-- What the auction house bot (AuctionHouseBot) sells: healing and mana potions, nothing else (ahbot.conf turns the
-- rest off). Its goods belong to no one, so no bot gets their money or the leftovers.
-- value: price of one in copper, about what the game says it is worth, give or take 10% (AuctionHouseBot.Value.Variance).
-- add_chance: percent, each time the bot visits a house (every 2 minutes); they stay up 12 to 24 hours, so 5 means
-- about 27 lots of a potion in a house. A lot is 1 to 5 potions.
DELETE FROM ahbot_items;
INSERT INTO ahbot_items (item, value, add_chance, min_amount, max_amount) VALUES
  (118, 20, 5, 1, 5),
  (858, 100, 5, 1, 5),
  (929, 300, 5, 1, 5),
  (1710, 500, 5, 1, 5),
  (3928, 1000, 2, 1, 5),
  (13446, 4000, 2, 1, 5),
  (2455, 40, 5, 1, 5),
  (3385, 120, 5, 1, 5),
  (3827, 480, 5, 1, 5),
  (6149, 800, 2, 1, 5),
  (13443, 1600, 2, 1, 5),
  (13444, 6000, 2, 1, 5);
-- In order: Minor, Lesser, plain, Greater, Superior and Major Healing Potion, then the same grades of Mana Potion.
