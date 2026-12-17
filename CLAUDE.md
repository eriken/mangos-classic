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
singleplayer/server.sh start|stop|restart|status  # realmd + mangosd in the background
```

- `build.sh` builds with playerbots and the extractors, and points CMake at `<root>/playerbots`
  (`FETCHCONTENT_SOURCE_DIR_PLAYERBOTS`) instead of fetching upstream's moving `master`.
- `db.sh` writes classic-db's (gitignored) `InstallFullDB.config` and runs its installer, with the
  playerbots SQL from `<root>/playerbots/sql` (`PLAYERBOTS_SQL_PATH`, our classic-db change). It refuses
  to replace existing databases without `--force`, which deletes every character and account.
  `update` reinstalls only the world database, reruns the playerbots world SQL (it drops and recreates
  its own tables) and applies core updates; playerbots *character* SQL holds bot data, so new files
  there are applied by hand. Both back up characters and accounts to `<root>/server/backups` first.
- `extract.sh` reads the client's `Data` folder (`WOW_DATA`, the variable benilla uses too) and writes
  `<root>/server/data`. Each stage leaves a `.done-<stage>` marker and is skipped next time.
- `server.sh start` runs `configure.sh` first, so the config always matches our overrides. mangosd
  opens its port before it loads the world, so readiness is its `SERVER STARTUP TIME` log line: about
  100 s on the first start (the bots' equipment cache), about 16 s after. `stop` takes about 20 s while
  mangosd saves every bot.
- Config: `singleplayer/config/<name>.conf` holds only the keys we change, each with its reason.
  `configure.sh` writes `<root>/server/etc/*.conf` from the `.dist` files plus those overrides, and fails
  on a key the `.dist` file lacks, so an upstream rename can't drop a setting silently. Personal changes
  go in `<root>/server/etc/<name>.local.conf`, which wins and is not committed.
- Accounts: upstream's seeded local test accounts, password equal to the name: `ADMINISTRATOR` (GM
  level 3), `GAMEMASTER`, `MODERATOR`, `PLAYER`.
- Play: `cd <root>/benilla && WOW_DATA=/path/to/WoW/Data cargo run --release -p benilla`.

## What Phase 0 established (2026-12-17)

- Native build: about 4 minutes on an M3 Pro; Homebrew `boost`, `mysql@8.4`, `icu4c@79` (the newest
  versioned ICU; an older one fails the ICU check), `openssl@3`, `cmake`, `ninja`, `ccache`.
- The extractors work on Apple Silicon (upstream blocks all ARM; our first commit allows Apple).
  dbc and maps about 1 min, vmaps under 30 s, mmaps about 4 min with 12 threads.
- mmaps are required with playerbots: with `mmap.enabled = 0` mangosd stops at startup.
- `InstallFullDB.sh -InstallAll root "" DeleteAll` drops the empty password argument and then waits for
  a typed confirmation; piping `DeleteAll` on stdin with only the user argument works. About 3.5 min.
- Warden must be off for benilla (see `singleplayer/config/anticheat.conf`).
- 50 random bots: about 6.5% CPU and 2.3 GB of memory; they move, level, earn money and change zones.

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

Step by step, with a check-in between steps. Confirm before anything that leaves this machine (pushes,
pull requests upstream) and before deleting anything.
