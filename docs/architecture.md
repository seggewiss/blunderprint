# Architecture

Blunderprint is a single-process desktop app: Python 3.12, Qt 6 through PySide6, python-chess, and a
Stockfish process spoken to over UCI. All state lives in one SQLite file. There is no server.

```
src/blunderprint/
├── db.py            SQLite schema, migrations, settings, data folder (and the one-time Chess Trainer import)
├── pgnio.py         PGN parsing; chess.com and Lichess game downloads
├── analysis.py      Stockfish analysis: win chances, judgements, mistake categories, drill cards
├── human.py         Maia in lc0: the moves humans play; each drill card's human-best move, or set aside
├── explain.py       Drill reasons in chess terms: hanging pieces, forks, pins, mate threats, what a line wins
├── srs.py           Drill schedule (FSRS-5): the review log, grades, undo and regrade, daily limit, suspended cards
├── stats.py         Statistics for Progress and Today: due cards, focus, the week goal and its run of weeks
├── backup.py        Daily database copies in the data folder's backups folder, restore
├── export.py        Games as PGN (notes, marks, better lines, evaluations, clocks), statistics as CSV, the plan as iCalendar
├── plan.py          Default weekly plan, milestones, mistake categories and the advice for each
├── lichess.py       Lichess API: OAuth (PKCE), puzzles, Board API games, game export
├── puzzles.py       Puzzle solving rules, puzzle drill schedule, sessions from plan tasks
├── play.py          Lichess games: what a task asks for, live game state, import and logging afterwards
├── endgames.py      Endgame positions, Lichess tablebase probing, outcome rules, mastery
├── eboard.py        DGT Pegasus protocol and the move tracker (pure logic, no Bluetooth)
├── coach.py         AI coach: data snapshot, Claude Code / Anthropic API calls, review and chat storage
├── coach_schema.py  The weekly review's structure (pydantic, imported lazily)
├── secret.py        DPAPI (Windows) or system keyring for the API key and the Lichess token
├── shortcuts.py     Windows Desktop / Start menu shortcuts for the portable build
├── assets/          The app icon
└── ui/              Qt widgets: one module per screen, plus the board, charts, theme and worker threads
    ├── main_window.py  The five places, the coach panel, global shortcuts, undo, Train 10 min, daily backup
    ├── shell.py        Side rail, top bar, Undo toast, coach panel, the page stack
    ├── palette.py      Ctrl K command palette and the ? shortcut sheet
    ├── export_dialog.py  The PGN export dialog (which games, what goes in, preview, Copy or Save)
    ├── icons.py        The line icons (SVG paths drawn in any colour) and the app icon
    └── eboard_link.py  Bluetooth LE connection (bleak on its own asyncio thread) and the board controller
```

## Screens

The side rail holds five places: Today, Train (a tab bar with Drill, Puzzles, Endgames and Play), Games,
Progress (Charts and the coach's review) and Plan, with Coach and Settings at the bottom. The coach's chat is a
panel beside whatever is on screen (`CoachPanel` in a splitter), not a place of its own. `MainWindow.go(widget)`
shows any screen, including one inside Train or Progress; `MainWindow.pages()` lists them all for the self-test.

A screen that changes data the player may regret (delete games, tick a task, take out a card) emits
`undoable(text, fn)`; the window shows a toast with Undo and keeps `fn` for Ctrl Z. Keep `fn` self-contained:
it runs after the screen may have refreshed.

## Layers

- **Domain modules** (everything outside `ui/`) don't import Qt. They take a `sqlite3.Connection` and return
  plain data, so they're tested directly (`tests/`) without a display.
- **UI modules** (`ui/`) build widgets and call the domain modules. Long work runs on `QThread` workers
  (`ui/workers.py`, plus the coach and Lichess stream threads). Workers open their own database connection
  with `db.connect()`; the GUI thread uses `db.db()`.
- **Optional features** import their packages lazily: `anthropic` only when the coach uses an API key, `bleak`
  only when the electronic board connects. The app runs without either installed.

## Data

`db.SCHEMA` creates every table with `CREATE TABLE IF NOT EXISTS`. `db._migrate` brings older databases up to
date in place: new columns, renamed plan texts and areas, new milestones. Migrations only change rows that still
hold an old default text, never what the player wrote. Add a migration whenever a default text or name changes.

The database runs in WAL mode. To copy a live database (tests, imports), use SQLite's backup API, never a plain
file copy, which would miss changes still waiting in the `-wal` file.

## How a game becomes training

1. `pgnio.import_text` stores the PGN, works out which side the player had from their usernames, and the result.
2. `analysis.analyse_game` asks Stockfish for every position. A move's cost is the drop in the mover's winning
   chances (`win_pct`, the Lichess formula). The category comes from what the engine's lines do to material in the
   next few moves, the game phase, and the clock.
3. `analysis.save` stores the moves and turns each of the player's mistakes and blunders into a drill card.
   Then `human.prepare` works out each card's solution: Maia (one node in lc0, so raw move probabilities)
   lists the moves players of the card's level consider, and one Stockfish search with a line per move picks
   the best of them. A card whose only clear improvement is an engine move gets a `drill_human` row with no move:
   it's set aside. The analysis worker does this in the background; the Drill tab does it for any card it shows
   without one. Without lc0 and Maia, the solution is Stockfish's first choice.
4. `stats` and the Today tab pick the most frequent category in the last 20 analysed games (blunders count
   double) and map it, through `plan.FOCUS`, to advice and Lichess puzzle themes.
5. Every drill answer goes through `srs.review`: a row in `drill_reviews` (the grade, hints, seconds, and the
   card's state before, for undo) and the card's cached `due`, `interval`, `stability` and `difficulty`. FSRS
   works out the interval from the grade and the time since the last review; `srs.spread` moves it a day or two
   to the quietest nearby day. Puzzle cards use the same log (`kind` 'puzzle'). Reviews carry a UUID v7 `uid`,
   so the log can later be merged across devices.

## Online services

| Service | Used for | Module |
|---|---|---|
| chess.com published-data API | game archives (no account) | `pgnio` |
| Lichess API | games, puzzles, Board API play, OAuth | `lichess`, `play` |
| Lichess tablebase | endgame opponent and judge (no account) | `endgames` |
| Anthropic / Claude Code | the optional coach | `coach` |

Every request sends `pgnio.USER_AGENT`. `BLUNDERPRINT_LICHESS` points the Lichess client at another server
(the tests point it at a closed port so nothing reaches lichess.org by accident).

## Environment variables

| Variable | Effect |
|---|---|
| `BLUNDERPRINT_DATA` | Use this data folder instead of the default one |
| `BLUNDERPRINT_LICHESS` | Lichess base URL (tests, a local lila instance) |
| `BLUNDERPRINT_ENGINE` | Tests only: the Stockfish binary for the engine tests |
| `ANTHROPIC_BASE_URL` | The coach's API endpoint (point it at a test server for `--coachtest`) |

## Diagnostics

`blunderprint --selftest <folder>` analyses pending games, screenshots every screen, the coach panel and a game, writes
`selftest.txt` and quits. Run it against a fresh portable build with `tools/demo_data.py`'s sample games; CI only
runs the checks on Linux and builds nothing.
Add `--coachtest` to also run a review and a chat; point `ANTHROPIC_BASE_URL` at a test server to avoid costs.
