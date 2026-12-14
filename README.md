<h1 align="center">Blunderprint</h1>

<p align="center">
  <b>Find the chess mistakes you keep making, across all your games, and train them away.</b>
</p>

<p align="center">
  <a href="https://github.com/seggewiss/blunderprint/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/seggewiss/blunderprint/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://github.com/seggewiss/blunderprint/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/seggewiss/blunderprint"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-blue"></a>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-blue">
</p>

<p align="center"><img src="docs/images/today.png" alt="The Today tab: the day's plan, minutes trained and this week's focus" width="820"></p>

Blunderprint is a desktop app for adult improvers. It imports your games from chess.com, Lichess and
over-the-board PGNs, analyses every move with Stockfish, and sorts each mistake into a category: a hung piece,
an allowed tactic, a missed mate, time trouble and so on. Then it works out which kind of mistake costs you the
most and trains exactly that: Lichess puzzles on the matching theme, a spaced-repetition drill built from your
own blunders, and a weekly plan that adapts.

Everything runs on your computer. Your games and statistics stay in one local SQLite file.

## Features

| Tab | What it does |
|---|---|
| **Today** | The day's plan with timers, minutes trained, your streak, and *This week's focus*: your most frequent mistake type over the last 20 analysed games, what to do about it and which puzzle theme to train. |
| **Games** | Every game with accuracy and ?!/?/?? counts. Open one for the board, evaluation graph, engine arrows, *My mistakes* (correct a category if the app got it wrong) and *My notes* (hide the engine and write your own analysis first). |
| **Play** | Real Lichess games with clocks: a seek in the lobby, a challenge to a friend, or the Lichess computer. Finished games are imported and analysed. |
| **Puzzles** | Lichess puzzles by theme and difficulty, solved like on lichess.org. Rated results count on your Lichess account. |
| **Endgames** | K+Q vs K, K+R vs K, K+P vs K, Lucena and Philidor against perfect defence from the Lichess tablebase. |
| **Drill** | Each of your mistakes and each missed puzzle becomes a card, repeated after 1, 3, 7, 14, 30 and 60 days. The solution is the best move a player a bit stronger than you would find, not an engine move (see below). |
| **Progress** | Rating, accuracy and blunders over time, mistake types, the game phase where they happen, which pieces you hang, results per opening, training minutes per area. |
| **Coach** | An optional AI coach (Claude, by Anthropic) that reads your statistics and writes a weekly review with concrete plan changes, or answers questions about your games and changes your plan when you ask. You apply every change yourself with one click. |
| **Plan** | An editable weekly schedule, milestones in three phases from beginner to 2000 over the board, and your books and courses, which the coach builds the plan on. |

Puzzles, Play and Endgames also work on a **DGT Pegasus** electronic board (experimental, see below).

<p align="center">
  <img src="docs/images/game.png" alt="A game with the evaluation graph and judged moves" width="49%">
  <img src="docs/images/progress.png" alt="The Progress tab: rating, errors per game, accuracy, mistake types" width="49%">
</p>

## Install

### Windows

1. Download `Blunderprint-<version>-windows-x64.zip` from the [latest release](https://github.com/seggewiss/blunderprint/releases/latest).
2. Unzip it where you want to keep it (for example `Documents`) and double-click `Blunderprint.cmd`.
   On first start the app offers to add itself to your Desktop and Start menu.

The folder holds everything the app needs: its own Python runtime (`runtime`, signed by the Python Software
Foundation), Stockfish, and Leela Chess Zero with the Maia networks (`engines`). Nothing is installed
system-wide, and removing the folder removes the app.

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

To look around without an account, create a data folder with sample games and point the app at it:

```powershell
python tools/demo_data.py demo-data
$env:BLUNDERPRINT_DATA = "demo-data"; blunderprint
```

## Getting started

1. **Settings**: enter your chess.com and/or Lichess username and save. Press **Connect Lichess** to play
   games in the app and have solved puzzles count on your Lichess account.
2. **Games**: press **Sync**. New games are analysed in the background. Over-the-board games: use
   **Paste PGN** or **Open PGN file**.
3. **Today**: tick off each task, or press **Start** for a countdown. Puzzle, Play and Endgame tasks have
   buttons that open the right session and tick the task off when you're done.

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

Stockfish's first choice is often a move no club player would ever look at. So a drill card's solution is the
best move a **human** would find instead. [Maia](https://maiachess.com), a neural network trained on millions of
Lichess games at fixed ratings, says which moves players of your rating plus 200 actually play (at least 5% of
them). Stockfish then picks the best of those, plus any check or capture, which you should always look at. Any
move about as good counts. When only an engine finds a clear improvement on your game move, the card is set
aside. **Settings > Drill solutions** picks another level, from 1100 to 1900.

Every answer says **why** in chess terms, read off the board:
- what your move takes, attacks, protects or leaves without a defender;
- whether it's a fork, a pin, or stops or allows a mate;
- what the opponent answers and what that does;
- what the line wins or loses, with the moves.

A miss also gets a hint that doesn't give the solution away, for example "Black threatens mate with Qxh2#" or
"There's a move here that wins a bishop. Start with your checks."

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
- Tested on Windows 11 with Pegasus firmware 1.1. Reports from other setups are welcome; please open an issue.

## Your data

Everything is stored in one SQLite file: `%LOCALAPPDATA%\Blunderprint\trainer.db` on Windows,
`~/Library/Application Support/Blunderprint` on macOS, `~/.local/share/Blunderprint` on Linux.
**Settings > Open data folder** shows it. Back up that one file to keep your history.

The Anthropic API key and the Lichess token are encrypted with Windows DPAPI (only your Windows account on
this computer can read them) or kept in the system keyring on macOS and Linux.

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md) for the setup, tests and conventions, and
[docs/architecture.md](docs/architecture.md) for how the code is organised.

## License

Blunderprint is released under the [MIT License](LICENSE). The Windows release bundles
[Stockfish](https://stockfishchess.org) and [Leela Chess Zero](https://lczero.org) with the
[Maia](https://github.com/CSSLab/maia-chess) networks, which are GPLv3 and run as separate programs. See
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for all bundled components and their licenses.

Puzzles, the tablebase and online play come from [Lichess](https://lichess.org), a free and open-source
chess server. Please consider [supporting it](https://lichess.org/patron).
