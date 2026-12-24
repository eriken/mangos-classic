-- What was put up at the auction houses and what became of it, for the panel's Auctions page. The server fills it
-- (AuctionEntry::LogListed and LogEnded) and forgets what ended more than 14 days ago when it starts.
-- outcome: 0 still up, 1 sold, 2 expired, 3 withdrawn. listed is 0 for auctions older than this table.
-- An auction's number can come back after a restart, so it is no key; only one with it is up at a time.
CREATE TABLE IF NOT EXISTS auction_history (
  id INT UNSIGNED NOT NULL AUTO_INCREMENT,
  auction INT UNSIGNED NOT NULL,
  houseid INT UNSIGNED NOT NULL,
  item INT UNSIGNED NOT NULL,
  count INT UNSIGNED NOT NULL,
  suffix INT NOT NULL DEFAULT 0,
  seller INT UNSIGNED NOT NULL DEFAULT 0,
  buyer INT UNSIGNED NOT NULL DEFAULT 0,
  buyout INT UNSIGNED NOT NULL DEFAULT 0,
  price INT UNSIGNED NOT NULL DEFAULT 0,
  listed BIGINT UNSIGNED NOT NULL DEFAULT 0,
  ended BIGINT UNSIGNED NOT NULL DEFAULT 0,
  outcome TINYINT UNSIGNED NOT NULL DEFAULT 0,
  PRIMARY KEY (id),
  KEY auction (auction, outcome),
  KEY ended (outcome, ended),
  KEY listed (listed)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb3;
