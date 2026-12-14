# Changelog

All notable changes to Blunderprint are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- *Books and courses* in the Plan tab: list the books, workbooks, courses and software you own, with their
  status and where you are. The AI coach reads the list and builds plan tasks on it.
- The coach chat can change your weekly plan: ask for a change and the answer lists the proposed changes
  with *Apply* links. Nothing changes until you press one. Follow-up questions include the plan as it is now.
- Drill: *Ask the coach why* opens a coach chat about your move against Stockfish's.

### Changed

- Drill cards from your games no longer ask for engine moves. A card's solution is the best move a player
  about 200 points stronger than you would find. [Maia](https://maiachess.com), a network trained on human
  games, says which moves those players look at, and Stockfish picks the best of them and of the checks and
  captures. Your answer is judged against that move, not Stockfish's first choice. Cards where only an engine
  finds a clear improvement are set aside. *Settings > Drill solutions* picks another level (1100–1900). The
  Windows release bundles Leela Chess Zero (lc0) and the Maia networks for this; from source, run
  `python tools/fetch_maia.py`.
- Drill cards from your games accept any good move, not just Stockfish's: a move counts unless it is a mistake
  (10+ % winning chances lost), misses a mate or a material-winning tactic, or repeats the game move.
- Drill answers say why in chess terms, not in winning chances. They cover:
  - what your move attacks, takes, protects or leaves without a defender;
  - forks, pins and mate threats;
  - what the opponent answers and what it does;
  - what the line wins or loses.

  Every answer also says how things stood before your move, with the material count. It then says what your
  move and the game move did to that, so a correct move in a lost position reads as "the best there is".
  A miss gives a hint that doesn't give the solution away. *Show solution* explains both the solution and
  the game move. *Ask the coach why* is offered after every answer, misses included.

### Fixed

- Mate distances were shown halved ("mate in 2" for a mate in 4).
- Electronic board: a half-finished setup could be read as your answer. Moves now count only after the
  board fully matches the position on screen.

## [1.0.0] - 2026-12-13

First public release. Blunderprint grew out of a private app called Chess Trainer (versions 1.0 to 1.6);
its features are all here.

### Added

- Game import from chess.com and Lichess, and PGN for over-the-board games.
- Stockfish analysis of every move with Lichess-style judgements (inaccuracy, mistake, blunder) and mistake
  categories: hung a piece, allowed a tactic, allowed mate, missed mate, missed tactic, opening, endgame
  technique, positional, time trouble.
- *This week's focus*: the most frequent mistake type over the last 20 analysed games, with advice and a
  matching Lichess puzzle theme.
- Spaced-repetition drill from your own mistakes and missed puzzles.
- Lichess puzzles by theme and difficulty, with results synced to your Lichess account (OAuth with PKCE).
- Real Lichess games with clocks: lobby seeks, challenges to a friend, the Lichess computer.
- Endgame trainer against the Lichess tablebase: K+Q vs K, K+R vs K, K+P vs K, Lucena, Philidor.
- Editable weekly plan with timers, training log, streaks and milestones in three phases.
- Progress charts: rating, accuracy, blunders, mistake types, game phases, hung pieces, openings, minutes.
- Optional AI coach (Claude) through Claude Code or an Anthropic API key: weekly review with plan changes,
  and chat about your games.
- Experimental DGT Pegasus support over Bluetooth LE for Puzzles, Play, Drill and Endgames.
- Portable Windows build on the signed python.org runtime with Stockfish 19.

### Changed (for Chess Trainer users)

- The data folder is now `%LOCALAPPDATA%\Blunderprint`. On first start, Blunderprint copies the Chess Trainer
  database once; the old folder is left as it was.
- The plan area "Stappen" is now called "Workbook". Your own task titles and texts stay as you wrote them.
- The automatic weekly coach review is off by default. Tick it in Settings > AI coach.
- The environment variables are now `BLUNDERPRINT_DATA` and `BLUNDERPRINT_LICHESS`.

[Unreleased]: https://github.com/seggewiss/blunderprint/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/seggewiss/blunderprint/releases/tag/v1.0.0
