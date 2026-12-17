# VANILLA.md: how 1.12.1 behaved, with evidence

This server aims to play like World of Warcraft did at patch 1.12.1 (2006, client build 5875), the last patch before The Burning Crusade.
When it is unclear how something worked, or when CMaNGOS, vMaNGOS and memory disagree, the question
is settled here with evidence, and the decision is recorded so it is made only once.

## Sources, strongest first

1. **The 1.12.1 client's own data**: DBC files (spells, items, talents, areas) and the client's
   behaviour. What the client shows is what 1.12.1 shipped.
2. **Blizzard's own records from the time**: 1.x patch notes, the official site and forum posts
   (archived on the Wayback Machine).
3. **Blizzard's Classic era data** (World of Warcraft Classic, 2019, built from 1.12 data): readable
   on [Wowhead Classic](https://www.wowhead.com/classic). Strong for numbers, but Classic changed some
   things on purpose (for example content released in phases, with 1.12 item stats from day one,
   and a modern client and server underneath), so check that Classic didn't diverge before relying
   on it.
4. **[vMaNGOS](https://github.com/vmangos/core)**: an emulator focused on vanilla accuracy, with
   per-patch content. Its code and commit messages often cite evidence; follow that evidence rather
   than taking vMaNGOS on trust.
5. **Archived wikis and fan sites from 2004-2006**: WoWWiki, Thottbot, Allakhazam (Wayback Machine).
   Good for how things felt and worked; weaker for exact numbers.
6. **Recorded footage from the time**: videos and screenshots, for behaviour that left no text.

Memory, ours or anyone's, is a lead to check, not evidence.

## How a decision is recorded

One entry per question, newest first, in this format:

```md
### Short question, as a title

- **Status**: open | decided | implemented (commit, repo)
- **Question**: what is unclear or disputed, and where it shows up in play.
- **Evidence**: each source, with a link (Wayback Machine for old pages) and what it says.
- **Decision**: what 1.12.1 did, and how sure we are.
- **Change**: what we changed, in which fork and commit; or why nothing needs to change.
```

When a fix is ported from vMaNGOS, the entry names the vMaNGOS commit, and the commit message
credits it. vMaNGOS code is read and the change written anew for CMaNGOS: the two diverged about ten
years ago, so its commits are never cherry-picked.

## Entries

None yet.
