# Changelog

All notable changes to Blunderprint are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
