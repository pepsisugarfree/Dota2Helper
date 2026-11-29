Dota 2 Helper is a desktop app for Dota 2 players with a window (`python main.py`) and a console (`python main.py --console`). It has two parts:

- **Player statistics** - by Steam ID or nickname (players with a similar nickname are shown as a list with avatars) it shows the nickname, rank, number of matches, winrate, average KDA, the last 20 matches (hero, result, K/D/A, lane, duration), the top 5 heroes and charts: KDA in each match, wins and losses of the last matches and winrate on the top heroes.
- **Counter picks** - you enter 1 to 5 enemy heroes (with autocomplete or clicks), and the app shows the 10 heroes with the biggest total advantage against that team and against whom each of them is strong. Heroes of your team add their synergy, taken heroes are left out, and a role (carry, mid, offlane, support) keeps only the heroes that play it. Lineups can be saved and loaded, the last one opens on the next start.

## OpenDota instead of STRATZ

The concept planned the STRATZ API. The app uses [OpenDota](https://www.opendota.com) instead:

- STRATZ needs a personal token for every request, and a token can't be put into a public repository or an exe. OpenDota works without a key, so the app runs right after the download.
- OpenDota has an SQL "explorer" over all public matches. The app counts every pair of heroes there itself: Divine+ matches of the current patch (~600 000 matches, parts of them are asked in parallel, ~10 seconds on the first start), so the counter picks are based on high-rank games of this patch, not on all ranks.
- For players it has the same data the concept needs: profile, wins and losses, recent matches and heroes (`/players/{id}`, `/wl`, `/recentMatches`, `/heroes`).
- REST with JSON instead of GraphQL, so the standard `urllib` is enough and `requests` isn't needed.

## New patches

On every start the app asks OpenDota for the current patch (one small request). The stats are downloaded again when a new patch is out or when they are older than 3 days; the window does it in the background and shows the progress in the status bar. Without the internet or if the download fails, the old stats are used.

A player must have "Expose Public Match Data" turned on in the Dota 2 settings, otherwise OpenDota (and STRATZ) can't see the matches.

## How the counter picks are counted

A strong hero wins against almost everyone, which is its strength and not a counter pick. So the advantage of a hero against an enemy is how much more it wins against him than expected from the winrates of the two heroes (expected = logistic of the difference of their log-odds winrates). A pair has a few hundred games, so 800 imaginary games with the expected result are added: a pair needs many games to move far from the expectation. The total of a hero is the sum of its advantages against all enemies plus its synergy with your heroes (the same idea for two heroes in one team, 2000 imaginary games). The roles come from the lanes of public matches and a hand-written table of how often a hero is played as a support.

## Commands

| | |
|---|---|
| `player [steam id or nickname] [--refresh]` | statistics of a player; without an ID it asks for one |
| `search <nickname>` | players with a nickname like this one |
| `recent` | players looked up before |
| `counters [heroes] [--role=R] [--count=N]` | best picks against the enemies; without heroes it asks |
| `enemy <heroes>`, `ally <heroes>` | fill in the lineup |
| `remove <hero>`, `role <r>`, `lineup`, `clear` | change and show the lineup |
| `heroes [--role=R] [--attr=A]`, `hero <name>` | hero info, its counters and portrait |
| `save <name>`, `load [name]`, `saves` | saves of lineups |
| `refresh`, `portraits`, `help`, `exit` | system |

A Steam ID can be a Friend ID (`105248644`), a Steam ID 64 (`76561198065514372`) or a `steamcommunity.com/profiles/...` link. Heroes can be written short or by nicknames (`am`, `sf`, `cm`, `naix`, `wisp`, `necro`), the same works in the search fields of the window; names with spaces go with commas: `counters crystal maiden, axe`.

## Dependencies

- Python 3.10+ with tkinter (comes with the python.org installer)
- matplotlib for the charts: `python -m pip install matplotlib` (Pillow comes with it and opens the Steam avatars, which are JPG)
- pytest for the tests, PyInstaller for the build

Data is kept in `%USERPROFILE%\.dota2helper`: `cache/` (heroes and match stats of the patch), `players/` (players, kept for 10 minutes), `images/` (hero portraits, attribute icons, avatars), `saves/` (lineups).

## Windows build

Ready programs need no Python: download `Dota2Helper-windows.zip` from [Releases](https://github.com/pepsisugarfree/Dota2Helper/releases). It has `Dota2Helper.exe` (the window) and `Dota2Helper-console.exe` (the console, takes the same commands, e.g. `Dota2Helper-console.exe counters pudge, axe`). The internet is needed on the first start to download the stats.

To build them yourself:

```
python -m pip install matplotlib pyinstaller
python build.py
```

The exe files and the zip appear in `dist/` (it isn't in the repository, the build makes it). `python build.py --debug` makes a debug build: a folder `dist/Dota2Helper-debug/` with the exe and its libraries, and the window keeps a console where errors are printed.

## Structure

- `core/` - heroes and matchups, roles, counter picker, lineups and saves, player and match statistics
- `data/` - OpenDota client and JSON parsing, cache of heroes, match stats and players, portraits and avatars
- `cli/` - console interface: parser, command strategies, renderers, tables
- `gui/` - window on tkinter: the player page with matplotlib charts, the counter pick page with the hero grid, hero cards and the hero page
- `main.py` - start of the app, `main_console.py` - start of the console exe, `build.py` - builds the exe files
- `tests/` - tests
