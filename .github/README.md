# mangos-classic, single-player fork

A fork of [CMaNGOS Classic](https://github.com/cmangos/mangos-classic) for one purpose: a
single-player World of Warcraft 1.12.1 (vanilla) server on macOS, where
[playerbots](https://github.com/cmangos/playerbots) populate the world and fill your party.

The work lives on the `singleplayer` branch; `master` mirrors upstream. Upstream's own README is
[`README.md`](../README.md).

## What is different from upstream

- `singleplayer/`: scripts that set up and run the whole thing natively on macOS (Apple Silicon):
  build, databases, data extraction from your own 1.12.1 client, start and stop, and taking in
  upstream updates. Plus our config defaults (localhost only, Warden off, a small bot population).
- Two build fixes: the map extractors are allowed on Apple Silicon, and the playerbots module can be
  built from a checkout outside the source tree.
- [`VANILLA.md`](../VANILLA.md): how disputes about 1.12.1 behaviour are settled with evidence.
- [`CLAUDE.md`](../CLAUDE.md): the full working notes, from the folder layout to the setup steps.

It is used together with forks of [playerbots](https://github.com/eriken/playerbots) and
[classic-db](https://github.com/eriken/classic-db) (the world database), and
[benilla](https://github.com/eriken/benilla), a native 1.12.1 client, side by side in one folder.

No game files are included. You need your own World of Warcraft 1.12.1 client (build 5875).

## Credit

This is the work of the [CMaNGOS](https://github.com/cmangos) project and its contributors (see
[`AUTHORS.md`](../AUTHORS.md) and the git history), the playerbots authors, and the projects they
build on. Changes here that are not specific to single player are offered upstream.

## License

GPL-2.0, as upstream: see [`LICENSE`](../LICENSE).
