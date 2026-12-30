# wow-classic: single-player vanilla with bots

This is a fork of [cmangos/mangos-classic](https://github.com/cmangos/mangos-classic) for one goal: a
single-player World of Warcraft 1.12.1 (vanilla, pre-TBC) server for macOS, where bots are integral.
They populate the world and fill your party. Accuracy to 1.12.1 matters more than features.

## The folders

All checkouts sit side by side in one root folder (`<root>`). There is no umbrella repo: this fork
holds the tooling, config defaults and docs for the whole set.

| Folder | What it is | Remotes |
|---|---|---|
| `mangos-classic/` | this repo: the server, plus `singleplayer/` | `origin` our fork, `upstream` cmangos |
| `playerbots/` | fork of [cmangos/playerbots](https://github.com/cmangos/playerbots) | `origin` our fork, `upstream` cmangos |
| `classic-db/` | fork of [cmangos/classic-db](https://github.com/cmangos/classic-db): world DB and its installer | `origin` our fork, `upstream` cmangos |
| `benilla/` | fork of [benilla-dev/benilla](https://github.com/benilla-dev/benilla), the native 1.12.1 client we test with; its own `AGENTS.md` rules apply there; its upstream branch is `main` | `origin` our fork, `upstream` benilla-dev |
| `server/` | build output and runtime: `bin/`, `etc/`, `data/`, `logs/`; not a repo | none |

The game client's data (MPQs, and the dbc/maps/vmaps/mmaps extracted from them) lives outside every repo
and is never committed. Neither are credentials, beyond upstream's documented local defaults.

## Branches and upstream

- Our work is on `singleplayer`, the default branch on GitHub. Each fork's upstream branch (`master`;
  `main` in benilla) mirrors upstream and carries nothing of ours.
- Updating: `singleplayer/update-upstream.sh [--dry-run]` does it for all four forks: fetch upstream,
  fast-forward the upstream branch, merge it into `singleplayer`, and stop on a conflict. It pushes
  nothing; it prints what to rebuild, update and test first. Merge, don't rebase: the branch is public.
- Keep our changes small and separate, one concern per commit, so merges stay easy. General fixes (not
  single-player policy) are candidates to send upstream as pull requests; that shrinks what we carry.
- Our own files live in `singleplayer/` and this file, so they never conflict with upstream.
- Before changing something, check whether upstream has already fixed it.

## Build and run (macOS, Apple Silicon)

Setup from scratch, in order (about 15 minutes; MySQL 8.4 from Homebrew must be running):

```sh
singleplayer/build.sh [--clean]                   # build and install into <root>/server (4-5 min clean)
singleplayer/db.sh install [--force]              # databases from <root>/classic-db (3.5 min)
singleplayer/db.sh update                         # after upstream SQL changes; keeps characters (1 min)
WOW_DATA=/path/to/WoW/Data singleplayer/extract.sh [--force]   # dbc, maps, vmaps, mmaps (6 min)
singleplayer/server.sh start|stop|restart|status  # realmd + mangosd in the background, and the panel
singleplayer/server.sh panel                      # start or restart only the panel
singleplayer/panel.py [--port <n>] [--open]       # web page: server, bot tests, characters (port 8090)
```

Bot tests (see "Bot tests" below):

```sh
singleplayer/bottest.sh list [<category> [<word>...]]  # find tests: list dungeons ragefire
singleplayer/bottest.sh <test>...                 # run them on the server (started if down, left up)
```

- `build.sh` builds with playerbots and the extractors, and points CMake at `<root>/playerbots`
  (`FETCHCONTENT_SOURCE_DIR_PLAYERBOTS`) instead of fetching upstream's moving `master`.
- `db.sh` writes classic-db's (gitignored) `InstallFullDB.config` and runs its installer, with the
  playerbots SQL from `<root>/playerbots/sql` (`PLAYERBOTS_SQL_PATH`, our classic-db change). It refuses
  to replace existing databases without `--force`, which deletes every character and account.
  Both end with our own world changes, `singleplayer/sql/world/*.sql` (each can run more than once).
  `update` reinstalls only the world database, reruns the playerbots world SQL (it drops and recreates
  its own tables) and applies core updates; playerbots *character* SQL holds bot data, so new files
  there are applied by hand. Both back up characters and accounts to `<root>/server/backups` first.
- `extract.sh` reads the client's `Data` folder (`WOW_DATA`, the variable benilla uses too) and writes
  `<root>/server/data`. Each stage leaves a `.done-<stage>` marker and is skipped next time.
- Roads (2026-12-21): the client has no list of roads, only road textures. `extract.sh`'s `roads` stage runs
  `ad_roads` (`contrib/extractor/roads.cpp`), which writes `server/data/roads/`, a grid per tile of where the
  ground is road. It counts terrain painted with a texture in `singleplayer/roads.txt`, building floors (city
  streets) with one, and 5-yard corridors along the patrol routes of friendly creatures (`singleplayer/road-patrols.py`;
  most of Orgrimmar is not painted as road). `MoveMapGen` marks ground there as `NAV_AREA_ROAD` (7), flagged as
  ordinary ground, so only a filter that prices areas sees it: bots pay 2 for other ground (`PathFinder::createFilter`; 1.5 until
  2026-12-23).
  A walk of 60 to 1500 yards is planned in one go on the mesh (`PathFinder::setLongSearch`, `WorldPosition::getPathFromPath`),
  a longer one in pieces; where that doesn't arrive, bots follow the travel-node paths stored in
  `ai_playerbot_travelnode_path` (world database). `AiPlayerbot.RepathTravelNodes = 1` (our playerbots change) works them out again on the current
  meshes at that start and saves them, keeping nodes and links. It happens by itself: `db.sh` (which reloads the
  paths from playerbots' SQL) and `extract.sh`'s mmaps stage remove the marker `server/data/.travel-paths-current`,
  and `server.sh start` without it switches the key on for that start (minutes longer) and writes the marker.
  That start also puts a travel node on every 200 yards of road, named `Road <map> <x> <y>` (`TravelNodeMap::addRoadNodes`, 2026-12-25). The
  stored nodes stand in the middle of each named area, camps included, and every route went from one to the next: the way through the
  Wetlands led into the camps of the Dragonmaw, spiders and gnolls. On 157 trips it was 29% to 48% on road, 10% shorter, and 35% fewer
  hostile creatures stood within 20 yards. Test: `travel_wetlands_by_road`. The next start must find every link calculated, else it works on all again and drops half. To compare trips, `rndbot debug <bot> position path
  <from>|<to> tofile` writes the points to `server/logs/paths.csv`.
  Ground within reach of guards and townsfolk hostile to one faction only has areas of its own (`HeldGround`, 14 to 17, set when
  a tile loads, 2026-12-23): a living bot of the other faction pays 10 for it and goes around, for all others it is ordinary
  ground or road. Tests: `movement_around_enemy_town`, `movement_through_own_town`.
  A stored route is chosen by travel time, flights and boats included; then its stretches on foot are chosen again with yards off
  the road counting double (`TravelNodeMap::preferRoads`, 2026-12-23).
  First done on 2026-12-21: inside Orgrimmar the stored paths went from 43% to 63% on road.
  After changing the road list: stop the server, `extract.sh --redo roads mmaps`, start.
  Bridges are models without road paint, so `MoveMapGen` marks the decks of models with "bridge" in the name as road
  itself (`MapBuilder::markBridges`, 2026-12-22): before, the way through the gully under Brill's bridge was as cheap as
  crossing it. A bot plans from the nearby travel node that makes the whole trip shortest, not from the nearest one, which
  can lie behind it (`TravelNodeMap::getRoute`). Tests: `movement_bridge_*`.
  Kerbs, rims of platforms and the sides of stairs (narrow strips half a yard or more above the floor beside them) are
  `NAV_AREA_LEDGE` (6, `MapBuilder::markLedges`, 2026-12-24); bots pay 8 for them, so they walk on the floor.
- One spot in the navigation meshes cut in two (bots stop short, `rndbot debug <bot> position path <map x y z>|<map x y z>`
  says "No path found"): give its tile its own settings in `contrib/extractor_scripts/config.json` and rebuild only that tile,
  about 3 s: `MoveMapGen <map> --tile Y,X` with the other options from `extract.sh`, in a scratch `--workdir` with links to
  `server/data`'s folders and an empty `mmaps/`; then copy the `.mmtile` over with the server stopped. Bridges in `offmesh.txt`
  don't work for bots: they are flagged as magma and steep ground too, which bots refuse.
- The panel, both servers and the client that Watch opens each run as a launchd job of their own (`job.py`, labels
  `wow-classic.*`). Started from a shell in an app they belong to that app's group, and once the app has updated itself macOS
  clears the whole group away when its last window closes (2026-12-30: closing a Watch window stopped all three).
- `server.sh start` runs `configure.sh` first, so the config always matches our overrides. mangosd
  opens its port before it loads the world, so readiness is its `SERVER STARTUP TIME` log line: about
  100 s on the first start (the bots' equipment cache), about 16 s after. `stop` takes about 20 s while
  mangosd saves every bot.
- Config: `singleplayer/config/<name>.conf` holds only the keys we change, each with its reason.
  `configure.sh` writes `<root>/server/etc/*.conf` from the `.dist` files plus those overrides, and fails
  on a key the `.dist` file lacks, so an upstream rename can't drop a setting silently. Personal changes
  go in `<root>/server/etc/<name>.local.conf`, which wins and is not committed. The servers import each `.conf` into a
  `<name>.db` beside it when they start and rename it `.conf.old`; as the files are written anew for every start, a
  change made with `config set` lasts until the next one. `config show` in the console says what differs from the defaults.
- The panel's character page shows the character in 3D with its gear, like an armory. `panel_art.py` reads the
  client's MPQ archives (`WOW_DATA`, else `~/Games/wow-1.12.1/client/Data`) and says which files make up a
  character; `panel_model.js` decodes the BLP and M2 files and draws them with WebGL. The rules come from
  benilla (`benilla-formats/src/characters`). Attributes are summed from level and gear, not asked of the server.
- `panel.py` (with `panel.html` and `panel_data.py`, Python standard library only) is our local control page: start, stop and
  restart the server; search, queue and cancel bot tests; follow the attempts since the server started
  (party, deaths, revivals, boss kills, verdict). It reads the log and calls `server.sh`, `ra.py` and
  `bottest.sh list --refresh`, so it needs changing when the `[Test...]` log lines or the `pending` format do. It
  listens on 127.0.0.1, checks the Host header and wants an `X-Panel` header on every action, so other
  websites can't use it. `server.sh start` starts it, `server.sh stop` leaves it running for its Start
  button, and stopping it leaves the server running. After changing its Python files: `server.sh panel`.
- "Watch" on a running test or an online character (in the list and in its pop-up) spectates it in benilla (the release build); with one open
  already it only moves that one. Settings are in `<root>/server/watch`, the log in `server/logs/watch-stdout.log`.
- A spectator is no character and no game master: it is whoever logs in on the account `SPECTATOR` (no rights; the
  server creates it when missing). The server makes up its body in memory (`src/game/Entities/Spectator.cpp`), which is never
  saved, seen or counted (`Player::TakesNoPart`), moves the camera, follows the target between maps and dungeon copies
  without binding to them, refuses every action of the client, sends the target's group as its own raid, and colours
  npcs as the target sees them. `.spectate <name>`, from the console or the spectator itself, picks the target. Its
  screen is the 1.12 addon `singleplayer/addons/Spectator`, which the panel copies into that benilla at each start.
  Click a member, or press 1 to 5, to follow that one.
- Spectating shows the buffs and debuffs of the followed one and of its target. Icons and stacks are what the client has
  anyway; the client is never told the time left on others' auras, so the server sends it (`SendSpectatedAuraTimes`), and it
  lists an enemy's buffs only with `UNIT_FLAG_AURAS_VISIBLE`, which only a spectator is sent on every unit.
- Cast bars: of the followed one (below the middle of the screen), its target (under its frame) and the rest of a party (in their
  cells). An addon learns only of its own character's casts, so the server sends these too (`SendSpectatedCasts`).
- Whom the spectator itself clicks on gets a frame of the same kind at the right, "Your target", with aura times and casts too
  (`GetSpectatorsPick`). The followed one takes no notice of it.
- The map hides what the client's own character has not explored; the spectator's body has explored everything.
- The panel's Characters page is a list, a row each, read 100 at a time as you scroll; a row opens the character over it
  (`#characters/<number or name>`). It only reads: gear, bags, talents, skills and reputation from the databases
  (an online character as last saved), names and spell texts from the dbc files. The core does not store
  character stats (`character_stats` is empty), so they are not shown. A running test's party links to
  its bots' sheets; the framework deletes them when the test ends. Every heading sorts, over all characters
  (`SORTS` in `panel_data.py`); `overview()` therefore works out every match for each page.
- The Tests and Metrics pages look and work alike: filters on one line, rows, and a row's details over the page (`#tests/<id>`,
  `#tests/run`, `#metrics/<class|bot|zone|cause|doing|all>/<value>`), all in the one dialog `#sheet`. A character linked from another page opens over that page
  (`#<page>/character/<number or name>`).
- The Auctions page (`panel_auctions.py`) shows the three houses: what is for sale, what was listed and what was sold. The game
  forgets an auction once it is over, so the server keeps the table `auction_history` (`singleplayer/sql/characters/auction_history.sql`;
  written in `AuctionEntry::SaveToDB` and `DeleteFromDB`), since 2026-12-24, 14 days back. Lists that load as they are scrolled: `endless()` in `panel.html`.
- The Metrics page (`panel_metrics.py`) is about the world bots: deaths, repeats, fights lost alone, levels and potions, each
  beside the period before, by class, bot, zone, killer and errand. The latest ten deaths are on the page, whatever the period. The first 100 bots and the newer ones can be
  told apart (by guid), and so can the trial of dwarf shamans and undead paladins (by race and class): new waves die a lot at level 1 and would hide a change among the others.
  Its figures don't grow with the number of bots: rates are per bot a day, by the time each bot has been there; the rest are
  shares or averages. Keep it so for new ones.
- Accounts: upstream's seeded local test accounts, password equal to the name: `ADMINISTRATOR` (GM
  level 3), `GAMEMASTER`, `MODERATOR`, `PLAYER`.
- Play: `cd <root>/benilla && WOW_DATA=/path/to/WoW/Data cargo run --release -p benilla`.

## What Phase 0 established (2026-12-17)

- Native build: about 4 minutes on an M3 Pro; Homebrew `boost`, `mysql@8.4` (the database; the server
  talks to it through Boost.MySQL since 2026-12-24), `openssl@3`, `cmake`, `ninja`, `ccache`. `build.sh` takes the
  libraries of the system: without `SYSTEM_BOOST` and the like, CMake downloads them.
- The extractors work on Apple Silicon (upstream blocks all ARM; our first commit allows Apple).
  dbc and maps about 1 min, vmaps under 30 s, mmaps about 4 min with 12 threads.
- mmaps are required with playerbots: with `mmap.enabled = 0` mangosd stops at startup.
- `InstallFullDB.sh -InstallAll root "" DeleteAll` drops the empty password argument and then waits for
  a typed confirmation; piping `DeleteAll` on stdin with only the user argument works. About 3.5 min.
- Warden must be off for benilla (see `singleplayer/config/anticheat.conf`).
- 50 random bots: about 6.5% CPU and 2.3 GB of memory; they move, level, earn money and change zones.

## World bots

The world holds 200 bots, 100 Alliance and 100 Horde, that started at level 1 (20 on 2026-12-19, 80 on
2026-12-20, 50 on 2026-12-24 with a chosen role: 9 tanks, 12 healers, 29 for damage; 10 on 2026-12-25 and 10 on 2026-12-26, below; 30 drawn at random on 2026-12-26) and level by themselves: `DisableRandomLevels = 1` (nobody is handed a level, gear or a teleport) and
`RandomBotAutoCreate = 0` (the server makes none). `DisableActivityPriorities = 1` keeps them all awake:
by default at most 10% of the bots are while no player is online. `singleplayer/worldbots.sh --delete-all` deletes all
world bots and makes a fresh set, `--add` makes only the ones missing from the list in the script. Test bots are separate and only live for
their test. With random levels off `PlayerbotFactory::Randomize` does nothing except for a bot created
at a chosen level, which still needs its spells and skills.

Dwarf shamans and undead paladins exist on this realm since 2026-12-25, as a trial with ten bots of each (five since 2026-12-26):
`singleplayer/sql/world/dwarf_shamans_undead_paladins.sql` gives them their starting data and trainers of their own (creatures 190001 to
190006: Anvilmar, Kharanos, Ironforge; Deathknell, Brill, Undercity). Class quests stay with the other side, so these trainers also teach
the spells from them (rows with a `condition_id`, which bots check too), and `Player::GiveTotemsWithoutQuests` hands dwarves the four totems at
levels 4, 10, 20 and 30. Undead paladins buy the skeletal horse. `rndbot create` makes them only when asked for by race and class. Not done: creating one in the client
(`CharBaseInfo.dbc` lacks the pairs), the class sets' quests from level 50, and drops limited to one side (conditions 3 and 4). Tests:
`dwarf_shaman_*`, `undead_paladin_*`, `human_paladin_wants_no_redemption_lesson`, `spawn_dwarf_shaman`, `spawn_undead_paladin`.

Potions are the bots' own since 2026-12-22: no free ones under the item cheat, nor healthstones and runes. They come from
the auction house, where the core's AuctionHouseBot (`BUILD_AHBOT`, `singleplayer/config/ahbot.conf`, table `ahbot_items`)
sells healing and mana potions and nothing else, in nobody's name. It adds none of a potion with 40 stacks on sale in that house (`AuctionHouseBot.Stock.Max`). A bot at an auction house fills up to four
stacks of healing potions, and two of mana potions if it has mana (`ItemUsageValue::PotionsWanted`), with half of its spare money (beyond the first stack, what repairs, lessons and travel leave),
and makes a trip for them only when it has no healing potions, up to 4,000 yards (`PotionTravelBudget`) and from level 10. `singleplayer/potions.py` sums up what they buy, drink and spend (`potions.csv`). Arrows and bullets are
bought from vendors (hunters keep four stacks, rogues and warriors one); bandages are still free. Rogues and warriors
learn a bow, gun or crossbow and buy one, to pull with; never throwing weapons.

A PvE realm since 2026-12-22, and nobody offers quests marked PvP (`Type` 41) or for a battleground: `singleplayer/sql/world/no_pvp_quests.sql`.

Bots swim since 2026-12-22: `MoveSplineInit::Launch` lays a bot's path through deep water just under the surface (unless it ends
well below), and `Unit::UpdateBotSwimming` tells the clients that it swims, which nothing else does for a bot.

Before a bot on its own picks a fight, `PullRisk` (playerbots, strategy/values/PullRiskValue.cpp) estimates by the core's
rules who else would come: more than one likely extra makes it prefer another mob, about two or more of its own level make
it leave the mob alone. `singleplayer/fights.py` compares these estimates with what came (`fights.csv`). With company around, it pulls (strategy "solo pull",
SoloPullValue.cpp plans it, SoloPullStrategy.cpp carries it out): it opens from afar or steps into the mob's sight, falls back
to a quiet spot and fights there. fights.csv says how each pull went, or why there was none. For tests that
need level, empty ground: map 1, -6360 -3960 -58.5 (Shimmering Flats), nothing within 95 yards. Run tests that share a spot one at a time.

## Bot tests

playerbots ships a test framework (`playerbot/strategy/tests/`) that runs scripted scenarios with
temporary bots and reports PASS, FAIL or ABORT, with no client. Upstream compiles it out unless
`GenerateBotTests` is defined; `build.sh` defines it through `CMAKE_CXX_FLAGS` (no source change
to switch it on), so the normal server can run tests. Nothing runs unless a test is asked for.

- `bottest.sh` runs tests on the normal server, starting it if it is down; either way it stays up
  afterwards (tests share the world with you). It sends `rndbot runtest <name>`
  through mangosd's remote console (`singleplayer/ra.py`; `Ra.Enable` on 127.0.0.1 in our config,
  upstream's local `ADMINISTRATOR` account) and follows `rndbot runtest pending` until its tests are
  done. Every line is timestamped: whether the server was up or started; each attempt's start, party
  (bot count; name, level, race, class, talent points per tree and tank/healer role per bot),
  party deaths and revivals, and verdict with their counts, from `server/logs/mangosd-stdout.log`;
  and every `--every` seconds (30) a status report with each running attempt's step, or how many of the party are alive and in combat, the distance to the
  goal (reach tests), and the leader's combat state, target, target health and distance. It
  follows its own queue entries by position and their attempts by host bot, so tests others queue
  meanwhile, even of the same name, stay out. The summary (test and attempt counts, then one line per
  attempt) also goes to `<root>/server/logs/bottest/<time>.txt`. No backup or cleanup: the framework
  deletes its temporary bots (made on the random-bot accounts) itself.
- About 12,600 tests: 8,100 quest, 2,400 character-creation, 1,050 movement, 930 dungeon and raid
  boss scenarios (`scenario_boss_`, `scenario_reach_`, `scenario_trash_` + `<map>_<boss>`) and about 100
  others. Since 2026-12-19 each dungeon test runs at one suitable level instead of three (`_min`, plain
  = lowest + 10, `_max`): two above the boss, 60 at most and for raids, in rare gear. Raids get the best up to
  their own tier (`gear=best:<item level>`, `RaidTierItemLevel` in RegisterInstance.cpp: 72 for Molten
  Core, Onyxia, Zul'Gurub and Ruins of Ahn'Qiraj, 77 Blackwing Lair, 83 Temple of Ahn'Qiraj, no limit
  for Naxxramas). It goes by item level, so low items of a later raid can slip in.
- Gear comes from `ai_playerbot_equip_cache` (characters database), built on the first start (50 s).
  Until 2026-12-19 ours was cut off after warriors, paladins and 3 hunter levels, so every other class
  ran nearly naked: earlier survival results are too pessimistic. It now rebuilds itself if incomplete.
  World bots dressed before that are dressed again, once, when they wear four items or fewer at level 10 or
  higher (`RandomPlayerbotMgr::ProcessBot`; the log says "was dressed again").
- The test queue runs at most 50 bots at once, so a 40-player raid waits until dungeon tests finish.
  `singleplayer/ra.py "rndbot runtest cancel <name prefix>"` (or `*`) drops waiting tests;
  `"rndbot runtest stop <leader>"` (or `*`) ends running ones, which get the result CANCELLED and are not repeated.
- `scenario_clear_<dungeon>` (2026-12-19, so far `ragefire_chasm` and `deadmines`) is a full clear: from the entrance
  through every boss in order. The `bosses cleared` monitor only sends the leader to the next living
  boss and logs each kill (`[TestBoss]`). It fails when nobody is alive inside, or after an hour. Add a
  dungeon to the table in `GenerateDungeonClearTest` (RegisterInstance.cpp) with its bosses in order.
- A stuck bot explains itself: `singleplayer/ra.py "rndbot debug <bot> stuck"` (also `why`, `engine`,
  `position path`, `values <name>`).
- `bottest.sh list` shows them as a tree (dungeons by dungeon and boss, quests by continent, zone and
  quest) that folds into counts until it fits in 100 lines; words narrow it (`list quests elwynn`).
  `singleplayer/bottest-list.py` does the grouping, from the client's Map, AreaTable and QuestSort dbc
  files and the world database. It reads `<root>/server/logs/bottest/tests.txt`, asked from the server
  once and again after a rebuild (or with `list --refresh`). A prefix given to run runs every match;
  `"<prefix> <n>"` runs n random ones.
- Our playerbots changes for this, in `playerbot/strategy/tests/`, `PlayerbotMgr.cpp/.h` and
  `strategy/Engine.cpp`:
  - a `[TestQueue]` log line when a test starts, with when it was queued and started; `pending` shows
    `queued=<unix time>`, and the panel shows both;
  - a `[TestParty]` log line when a test starts observing;
  - `[TestDeath]` and `[TestRevive]` log lines for every party member during a test: who, health and
    attackers on the tick before, how many are left alive;
  - a count on a list (`runtest ?<prefix> <n>`) raises the list's 200-line limit instead of picking
    random tests;
  - boss tests turn off the party's travel and roaming strategies after teleporting (new script
    command `party strategy <co|nc> <changes>`): in about 40% of runs a bot walked off toward a city
    errand before the pull, where the boss could not reach it. Reach tests do the same for travel and
    rpg: about half of the Horde leaders left Ragefire Chasm for Orgrimmar before the boss was set as
    the destination (0 of 18 after it);
  - the `test` action is exempt from relevance multipliers (test builds only): a rogue's stealth
    multiplier zeroed it after Vanish, and the test stopped without ever timing out;
  - a verdict is credited to the queue entry whose host bot ran it, not the first in-flight entry of
    that name; `pending` shows `host=<bot>` while in flight;
  - boss tests move the arrival point toward the boss until it has solid ground without lava or
    slime within 4 yards (new script command `safe spot <entry>`): the computed point is interpolated
    between travel nodes and can float over a drop. At Taragaman it was the lava pit's edge, and a
    leader that stepped off took 605-610 lava damage (`EnvironmentalDamage.Min/Max`), killing every
    host under about 600 health;
  - the fight pull sends the boss at the party's tank (by spec), or else the member with the most
    health, instead of the host; the observe line shows the host's health.
- The scenarios are synthetic: GM teleport next to the boss, everything else within 500 yards killed,
  a scripted pull with leashing off, a fresh bot party with a bot as leader. They test the bots'
  combat AI against the real boss, not a dungeon run with you in the party.
- Creatures used to be updated only near a real player (a playerbots optimization in `Map::Update`), so
  with only bots around they stood still and hardly hit: a party lowered to level 1 killed Emperor
  Thaurissan without a death. Our `Map.cpp` change removes that, in dungeons and the open world. Cost
  with 50 bots and nobody online, same uptime: 11% of a core before, 17% after. Dungeon
  results from before it (2026-12-18) say nothing about survival. After it, Ragefire Chasm at +10: Taragaman 7 of 7 PASS and Bazzalan 1 of 1 (one death in
  all); at `_min`, Thaurissan ABORT (three retries used) and Rivendare FAIL.
- A boss test is lost only when the whole party is dead (FAIL, no retry); the fight goes on when the
  leader dies. Dead members stay where they fell until someone resurrects them (script command
  `party wait for resurrect`); by default a dead bot releases and revives outside the dungeon. Boss
  tests before this change ended as ABORT, and were retried, when the leader died.
- Bots recover from deaths in a dungeon (general behaviour, not only in tests): a dead bot stays where it
  fell while a living group member there can resurrect it (priest, paladin, shaman; a druid with
  Rebirth ready, in combat), for at most 3 minutes after the last fight, then releases as before. The
  resurrector walks to any group member within sight, and a bot leader does not travel on meanwhile.
  A healer that followed its dead leader used to fail every cast because it counted as moving
  (`ResurrectPartyMemberAction::Execute`). Reach tests therefore no longer ABORT when the leader dies;
  they FAIL on a wipe. With deaths forced, most were revived within 10-25 s.
  On 2026-12-19 three delays went: the resurrector looked only within sight distance (60 yards) while
  everyone waited for it, sat down to drink between failed casts, and went back to following its leader
  between checks. Any living priest, paladin or shaman resurrects, whatever its role, out of combat
  only. `party_resurrect_by_<role>_<class>_<near|far>` covers this with the healer dead: 9-34 s in 9 of
  10, 84 s for a priest that had to fight and drink on the way. With only a druid left the dead member
  releases and runs back (about 2-3 minutes), and the leader waits: upstream's `GroupReadyValue`.
- Parties rest for mana (2026-12-19, `PartyRecoveringManaValue` in playerbots). Out of combat a bot
  leader waits, and everybody short of mana drinks until full, when a healer is below 85%, the other mana
  users together are below 75%, or one of them is below 40%. A fight by anybody within 60 yards ends it and
  wakes the drinkers, and so do two minutes (then no new wait for two minutes). Not in battlegrounds.
  Before, the leader waited only until 40%, and bots started drinking only below 65%. With a real player
  leading nobody is held back, but the bots do drink. Tests: `party_mana_*`, script command `party mana`.
- Dungeon test parties always have a priest, paladin or shaman (`mgroup ... resurrector=1`).
- Since 2026-12-19 they also have a real tank and healer: `HandleGroup` now passes the role it picked to the
  new bot, which chooses its talent build by it. Before, any build came out and most parties had no tank.
  Tanks are warriors and paladins; our builds have none for a tanking druid. Every five-player dungeon test is led
  by a protection warrior, for now, to make runs comparable (`$(leader)` in `RegisterInstance.cpp`).
- Bots walk by the navmesh, which has no doors, so they pass closed ones. The Deadmines' Iron Clad Door is the
  exception since 2026-12-19: the party's leader fires the cannon and waits until it opens (`fire deadmines cannon`).
  They need no gunpowder, as the server does not ask for it; a real player's client does.
- The Deadmines ship has water in its hull that no path leaves. Bots seldom get in, we don't know how; one that does
  is put back beside its party (`leave deadmines hull`). The log line "is in the Deadmines ship's hull" tells where it
  was before. Tests: `movement_deadmines_ship_from_hull` and `_deck`.
- The tank leads the dungeon tests and, in any dungeon, starts the fights: the others attack only what already
  fights while a living tank is there (`AttackAnythingAction::isUseful`).
- In five-player dungeons the first tank marks a skull (`dungeon skull needed` runs `mark rti`): the enemy with the
  least health, casters first, until it dies. The others attack the skull, and without one the enemy with the least
  health. Once the skull is on the tank, the tank goes for the enemy it has the least threat on. A player who tanks
  marks for themselves. Raids are unchanged. Deadmines with this, 2026-12-19: 4 of 4 clears, no deaths.
- In five-player dungeons bots use crowd control only once there is a skull and the pull is dangerous: five or more
  enemies, or three when the healer is below half mana or somebody below 40% health (`CcTargetValue.cpp`). They hold
  one enemy of three, two of more, never with fear, and attack held ones last; area spells wait. Holding on every
  pull of three made Deadmines about 11 minutes slower and saved nobody.
- Five-player test parties have five different classes. Only a tank may double up: a Horde leader who is a
  damage-dealing warrior still needs a warrior tank.
- With nobody online, playerbots throttles bots, and until 2026-12-19 only a test's host was exempt: the
  rest of its party slept up to a minute at a time. Results and times from before that are pessimistic.
- Lava, two changes (2026-12-19). (1) Bots do not path over steep ground (50-60 degrees), so on a ledge
  with no other way off they found no path, and the pathfinder fell back to a straight line to the goal,
  140 yards across Ragefire's lava in one case. `PathFinder::calculate` now searches again with steep
  ground when a bot gets nowhere. This is the likely cause of a whole party walking into lava on
  2026-12-18, which was never traced itself. (2) `StopBeforeLava` in `MoveSplineInit.cpp` cuts every
  walked bot path about two yards before lava (not slime, falls, flights, transports or real players; a bot
  already in lava can walk out); without it, bots backing off or chasing at an edge went in. A bot on a
  spot with lava all round would now stand still. At first it also stopped at narrow cracks over deep
  lava, and a party stood at one in Ragefire for good (`movement_ragefire_stuck_spot`); cracks up to 5
  yards wide and at least 3 above the lava no longer count. Until 2026-12-20 it cut flights as well, and bots fell
  off the gryphon over Ironforge's forge. Lava 10 yards or more below does not count either: in Blackrock
  Mountain bots go straight down through the air, and hung there. Tests: `movement_over_lava_*`, `movement_leaves_lava_ledge`,
  `movement_stops_before_lava`.
- Results from before 2026-12-19 used `gear=best`, an optimistic ceiling. An ABORT (for example a
  leader that left the dungeon) is retried, up to three attempts. Results vary between runs: repeat a test
  before drawing a conclusion.
- First run (2026-12-18), Ragefire Chasm, Taragaman: `_max` PASS in 82 s; `_min` PASS on the second
  attempt; the +10 run FAIL (a bot stuck in combat with no target); `scenario_trash_` ABORT twice (the
  leader's quest/travel AI walked out of the instance). After the travel and stealth fixes, 8 runs
  at +10: 7 PASS, 1 ABORT after three attempts, no hangs. Those ABORTs ("Bot died", which only means
  the host died; nothing waits for a revive) were the lava; after the safe spot, 12 of 12 PASS on the
  first attempt, with mage and hunter hosts.

## Accuracy

- Disputes about how 1.12.1 behaved are settled with evidence and recorded in `VANILLA.md`, which ranks
  the sources (client data, Blizzard's own records, Classic data on Wowhead Classic, vMaNGOS, archived
  wikis) and gives the format of an entry.
- [vMaNGOS](https://github.com/vmangos/core) is a reference only. Its code diverged from CMaNGOS about ten
  years ago: read it, then write the change for CMaNGOS, crediting it in the commit. No cherry-picks.

## Plan

0. Feasibility test: done.
1. Forks, scripts and docs: done.
2. Bots for single player: party bots, numbers, behaviour.
3. Accuracy and progression, with vMaNGOS as a reference.
4. A headless test harness.
5. Our own features.

## Working style

Step by step, with a check-in between steps. Confirm before pull requests upstream and before deleting
anything.

Commit and push each fix to `singleplayer` on our forks as soon as it is built and tested, without asking.
When one investigation turns up several issues, treat each as its own piece of work: fix it, test it,
commit and push it, then go on to the next. Don't let them pile up into one uncommitted stretch.
