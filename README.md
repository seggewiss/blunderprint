<h1 align="center">Blunderprint</h1>

<p align="center">
  <a href="https://github.com/seggewiss/blunderprint/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/seggewiss/blunderprint/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://github.com/seggewiss/blunderprint/tags"><img alt="Latest version" src="https://img.shields.io/github/v/tag/seggewiss/blunderprint?label=version"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-blue"></a>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-blue">
</p>

<p align="center"><img src="docs/images/today.png" alt="Today: Start training, the day's plan with a timer per task, this week's minutes and focus" width="820"></p>

Blunderprint is the desktop app I use for my own chess training. It imports games from chess.com, Lichess and
over-the-board PGNs, analyses every move with Stockfish, and sorts each mistake into a category: a hung piece,
an allowed tactic, a missed mate, time trouble and so on. Training then focuses on the most costly category:
Lichess puzzles on that theme, spaced-repetition cards built from your own mistakes, and a weekly plan.

Everything runs locally. Games and statistics stay in one SQLite file.

## A personal project

I built Blunderprint for myself. The code is public in case it's useful to someone, but it isn't a product and
comes without support:

- I don't take feature requests, and I only work on what I want to.
- Issues and pull requests may be closed without a reply.
- If you want it to work differently, fork it. The MIT license allows that.

## Features

Five places in the side rail, the coach beside any of them:

| Place | What it does |
|---|---|
| **Today** | One button, **Start training**: your due drill cards, then five puzzles on this week's theme (about ten minutes). Below it: the game you left off (*Continue*), the day's plan with a timer per task, your week goal with the days you trained, and *This week's focus*: your most frequent mistake type over the last 20 analysed games, with one button to practise just those cards. |
| **Train** | **Drill**: each of your mistakes and each missed puzzle becomes a card on an adaptive schedule (see below). The solution is the best move a player a bit stronger than you would find, not an engine move. **Puzzles**: Lichess puzzles by theme and difficulty; rated results count on your Lichess account. **Endgames**: K+Q vs K, K+R vs K, K+P vs K, Lucena and Philidor against perfect defence from the Lichess tablebase. **Play**: real Lichess games with clocks; finished games are imported and analysed. |
| **Games** | Every game with accuracy and ?!/?/?? counts. Open one for the board, evaluation graph, engine arrows, *My mistakes* (correct a category if the app got it wrong) and *My notes* (hide the engine and write your own analysis first). *Copy PGN* and *Export PGN…* take one game, the selected ones or the ones shown to Lichess, ChessBase or any chess program. |
| **Progress** | Rating, accuracy and blunders over time, mistake types, the game phase where they happen, which pieces you hang, results per opening, training minutes per area, and the coach's weekly review. |
| **Plan** | Three tabs. *Week*: your schedule by day; choose a task to change its day, length and what to do. *Milestones*: three phases from beginner to 2000 over the board. *Books and courses*: what you own and how far you are, which the coach builds the plan on. |
| **Coach** (Ctrl J) | An optional AI coach (Claude, by Anthropic) in a panel beside the screen you're on. It reads your statistics and writes a weekly review with concrete plan changes, or answers questions about your games and changes your plan when you ask. You apply every change yourself with one click. |

Puzzles, Play, Drill and Endgames also work on a **DGT Pegasus** electronic board (experimental, see below).

### Keyboard and undo

- **Ctrl K** finds anything: a game by opponent, opening or date, the drill cards of one mistake type, a setting,
  an action such as *Back up now*. **?** shows every shortcut.
- **Ctrl 1–5** go to the five places, **Ctrl J** opens the coach, **Ctrl .** hides the menu (focus mode).
- Deleting games, ticking off a task, taking out a drill card or changing its category shows **Undo** for ten
  seconds; **Ctrl Z** takes the last of these back.
- In the drill: **Space** next card, **H** hint, **F** flip the board, **G** open the game, **Z** take back your
  answer, **Esc** leave a training session.
- In a game: **Ctrl Shift C** copies it as PGN, **Ctrl S** opens *Export PGN…*.

<p align="center">
  <img src="docs/images/game.png" alt="A game opened at a mistake: the move played, the better move and why, the evaluation graph" width="49%">
  <img src="docs/images/progress.png" alt="Progress: rating, errors per game, accuracy, mistake types" width="49%">
</p>

## Install

There are no downloads: you run Blunderprint from a checkout and, on Windows, can build a portable app from it.
You need Python 3.12 or newer.

### From source (Windows, macOS, Linux)

```powershell
git clone https://github.com/seggewiss/blunderprint
cd blunderprint
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -e ".[all]"
python tools/fetch_stockfish.py   # or put any UCI engine on your PATH as "stockfish"
python tools/fetch_maia.py        # human moves for the Drill; macOS/Linux: also install lc0 (e.g. brew install lc0)
blunderprint
```

The `all` extra installs both optional features: `coach` (the Anthropic SDK for the coach's API-key route) and
`eboard` (Bluetooth for the DGT Pegasus). Windows is the main platform; macOS and Linux run from source.

### Portable Windows app

To start Blunderprint without a terminal, build the portable app in the same checkout. It needs the python.org
Python, not the one from the Microsoft Store.

```powershell
python tools/make_portable.py
```

This writes `dist\Blunderprint`. Double-click `Blunderprint.cmd` in it; on first start the app offers to add
itself to your Desktop and Start menu. The folder holds everything the app needs: its own Python runtime
(`runtime`, signed by the Python Software Foundation), Stockfish, and Leela Chess Zero with the Maia networks
(`engines`). Nothing is installed system-wide.

To update, `git pull` and run `make_portable.py` again: it replaces the folder, and your games and settings stay
in your [data folder](#your-data). Versions up to 1.1.0 are also on the
[releases page](https://github.com/seggewiss/blunderprint/releases) as ready-made zips.

To look around without an account, create a data folder with sample games and point the app at it:

```powershell
python tools/demo_data.py demo-data
$env:BLUNDERPRINT_DATA = "demo-data"; blunderprint
```

## Getting started

1. **Settings**: enter your chess.com and/or Lichess username and save; untick a site you don't play on. Press
   **Connect Lichess** to play games in the app and have solved puzzles count on your Lichess account.
2. **Games**: press **Sync games**. New games are analysed in the background. Over-the-board games: use
   **Paste PGN** or **Open PGN file**.
3. **Plan › Games that count** (optional): train on some of your games only, for example 15+10 and
   over-the-board games, without bullet played for fun. Right-click a single game in Games to leave it out.
4. **Today**: press **Start training**, or work through the plan: tick off each task, or press **Start timer**
   for a countdown of the task's minutes. Puzzle, Play and Endgame tasks have buttons that open the right
   session and tick the task off when you're done.

## How mistakes are judged

Stockfish evaluates every position. A move's cost is the drop in your winning chances (the Lichess method):
5+ points is an inaccuracy, 10+ a mistake, 15+ a blunder. The category comes from the engine's lines:

| Category | Meaning |
|---|---|
| Hung a piece | The opponent can simply take something (undefended, or taken by a cheaper piece) |
| Allowed a tactic | Your move lets the opponent win material with a fork, pin or similar |
| Allowed mate | After your move the opponent has a forced mate |
| Missed mate | You had a forced mate |
| Missed tactic | You could have won material by force |
| Opening / Endgame technique / Positional | An error without immediate material loss, by game phase |
| Time trouble | The error came with less than 10% of your starting time left |

## Drill solutions: human moves, not engine moves

A drill card's solution is the best move a **human** would find, not Stockfish's first choice.
[Maia](https://maiachess.com), a neural network trained on millions of Lichess games at fixed ratings, says which
moves players of your rating plus 200 actually play (at least 5% of them). Stockfish then picks the best of those,
plus any check or capture, which you should always look at. Any move about as good counts. When only an engine
finds a clear improvement on your game move, the card is set aside. **Settings > Drill solutions** picks another
level, from 1100 to 1900.

Every answer says **why** in chess terms, read off the board:
- what your move takes, attacks, protects or leaves without a defender;
- whether it's a fork, a pin, or stops or allows a mate;
- what the opponent answers and what that does;
- what the line wins or loses, with the moves.

A miss also gets a hint that doesn't give the solution away, for example "Black threatens mate with Qxh2#" or
"There's a move here that wins a bishop. Start with your checks." Before you answer, **H** gives up to three
hints: what the game move allowed, which piece to move, and where it goes.

### When cards come back

The drill schedules each card by itself with [FSRS](https://github.com/open-spaced-repetition/fsrs4anki/wiki),
the model modern flashcard apps use. Every answer is graded for you: right first try counts as *Good*, right after
a hint as *Hard*, wrong or shown the solution as *Again* (back tomorrow). *Too easy* and *Felt hard* change the
grade. A card comes back when your chance of still knowing it drops to 90 %, so cards you find hard come back
sooner and easy ones later. **Settings > Training** sets that target, a daily limit (30 cards; a backlog after a
break spreads over the next days) and your week goal.

A card that asks for a move no human would play, or that is filed under the wrong mistake type, can be fixed
right in the drill: *Not a human move*, *Wrong category*, *Suspend card*. **Settings > Training** brings taken-out
cards back.

## Lichess

**Connect Lichess** uses OAuth with PKCE: you approve the app on lichess.org in your browser, and the app
never sees your password. It asks for permission to read and submit puzzles, play the moves you make in the
app, and send the challenges you start. **Disconnect** revokes the token.

- Lichess only lets apps seek opponents in rapid and classical games (at least 8 minutes, e.g. 10+0).
  Blitz works against a friend or the computer, bullet not at all.
- There's no engine help during a game. Stockfish sees the game only after it ends.
- If you close the app during a game, your clock keeps running. The Play tab offers to continue the game when
  you start the app again.

## AI coach (optional)

The coach reaches Claude in one of two ways. Choose in **Settings > AI coach**:

- **Claude Code on this computer**: uses the Claude account [Claude Code](https://claude.com/claude-code)
  is signed in with. Blunderprint runs it with no tools, no saved session and none of your own Claude Code
  setup.
- **Anthropic API key**: create one at [console.anthropic.com](https://console.anthropic.com). A weekly review
  costs roughly $0.10–0.30 and a chat answer a few cents. Each answer shows its cost.

The coach only runs when you ask it to. Ticking *Write the weekly review automatically* lets it write the
review by itself when one is due.

**What's sent**: ratings, statistics, your mistakes with the position and Stockfish's lines, your plan,
training log, milestones, the *About you* text and earlier reviews. **Not sent**: usernames, opponents' names
or PGNs. Without the coach, every other part of the app works the same.

## DGT Pegasus (experimental)

The Puzzles, Play, Drill and Endgames boards can follow a DGT Pegasus over Bluetooth LE. The app connects
in **Settings > Electronic board**, and the board's LEDs light the squares where the board and the screen differ.

- The Pegasus reports only whether a square is occupied, not which piece stands there, so the app works out
  each move from what you lift and put down. For a capture, lift the captured piece first. Castle king first.
- The Bluetooth protocol is not officially documented. Blunderprint follows the community's reverse-engineered
  description at [dgtcentaurmods.github.io](https://dgtcentaurmods.github.io/pegasus-protocol). It isn't affiliated
  with or endorsed by DGT.
- Tested only on Windows 11 with Pegasus firmware 1.1.

## Your data

Everything is stored in one SQLite file: `%LOCALAPPDATA%\Blunderprint\trainer.db` on Windows,
`~/Library/Application Support/Blunderprint` on macOS, `~/.local/share/Blunderprint` on Linux.
**Settings > Open data folder** shows it.

Once a day the app copies that file into the `backups` folder next to it and keeps the newest 14 copies.
**Settings > Your data** makes a backup on demand, restores one (after saving how things are now), and exports
your games as PGN, your statistics as CSV, and your weekly plan as a calendar file for Google Calendar, Outlook or
Apple Calendar.

A PGN export (from Settings, the Games list or an open game) lets you choose what goes in besides the moves: your
notes, your mistakes marked ?!, ?, ?? with the category and the better move, Stockfish's better line as a
variation, an `[%eval]` after every move, and the clock times. A preview shows the first game exactly as written.
With every box off you get a clean PGN, as the game was played.

The Anthropic API key and the Lichess token are encrypted with Windows DPAPI (only your Windows account on
this computer can read them) or kept in the system keyring on macOS and Linux.

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md) for the setup, tests and conventions, and
[docs/architecture.md](docs/architecture.md) for how the code is organised.

## License

Blunderprint is released under the [MIT License](LICENSE). The portable Windows app bundles
[Stockfish](https://stockfishchess.org) and [Leela Chess Zero](https://lczero.org) with the
[Maia](https://github.com/CSSLab/maia-chess) networks, which are GPLv3 and run as separate programs. See
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for all bundled components and their licenses.

Puzzles, the tablebase and online play come from [Lichess](https://lichess.org), a free and open-source
chess server. Please consider [supporting it](https://lichess.org/patron).
