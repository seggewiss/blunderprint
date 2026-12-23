# Changelog

All notable changes to Blunderprint are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Phone: *Picked for you* on Today: one of *Play it out*, *What's hanging?* and *Where did it go wrong?* a day, chosen
  from what your games show you need and how long ago you last did it, with the reason.
- Phone: *A 15+10 game every day* in Plan puts a slow game and its analysis on every day. On Today both have a button
  that starts them, and they tick themselves; a game you didn't analyse stays open for two days.
- Phone: *Winning and lost positions* in Progress: how many of the games you were clearly winning you won, and how many
  lost ones you saved, with the games to tap.
- Phone: *Train › Play it out*: play on from the winning positions in games you didn't win, against Stockfish, until you
  win or the win is gone. Then it names the move that let it slip.
- Phone: *Train › What's hanging?*: tap every piece that can simply be taken in a position from your own games.
- Phone: *Where did it go wrong?*, in Train and in a game's menu: flag your own mistakes with the engine hidden, then
  compare with what Stockfish found.
- Phone: a mistake in a game says why it was one: what it left loose, what answers it, what that costs, and the point of
  the better move.
- Phone: Plan shows your phase's milestones. The ones the app can count fill in and tick themselves: slow games
  analysed, blunders per game and the endgames.
- Phone: what you did well, beside your mistakes. A game opens on your best move and has a *Good* tab; the Games list
  names the best thing in a game; Today shows your best move of the week; a solved drill card says you missed that move
  in your game, and a session names the mistakes you put right; Progress gets *Getting better* and *Your best moves*.
  The rating tile shows a change only from 20 rated games on.
- Phone: the DGT Pegasus over Bluetooth, Lichess sign-in and real Lichess games in Train › Play, and handing the board to the Chess.com app.
- Phone: set up a book exercise on the Pegasus step by step with its lights, and record a game played over the board on the Pegasus (Train › Play), saved to Games.
- Games, Plan and analysis on your phone: your games with their board, graph, mistakes and notes; this week's plan
  to tick off; and games analysed while the phone charges.
- Blunderprint on your phone, first version (`android/`): add the phone once by scanning a code from the desktop, and
  it downloads your library and shows Today: what's due, new games, your day's tasks to tick off, the week and this
  week's focus. It syncs when it opens, every 15 minutes and soon after a change.
- Train on your phone: *Start training* on Today runs Train 10 min (your due drill cards, then 5 puzzles on this
  week's theme), and the new *Train* place has the Drill, Lichess puzzles and Endgames. Stockfish comes with the app,
  so the drill and endgames work offline. Answers sync to your PC like answers made there. Cards whose human move
  your PC hasn't worked out yet wait for it.
- *Settings › Sync and devices* lists your devices with when each was last seen. *Add a device…* shows a QR code and
  a setup code for a new device, and says when it has connected. *Remove…* beside a device stops it syncing at once.
- Export games as PGN from where you look at them: *Copy PGN* (Ctrl Shift C) and *Export PGN…* (Ctrl S) in an
  open game, *Export PGN…* in the Games list for the selected games, the games shown or all, and *Copy PGN* and
  *Export 3 games as PGN…* in the list's right-click menu.
- The export dialog chooses what goes into the file: your notes, your marked mistakes, Stockfish's better line as
  a variation, evaluations (`[%eval]`) and clock times, with a preview of the first game. The choice is kept for
  next time and for *Copy PGN*.
- *Plan › Games that count*: choose which games Progress, this week's focus, the drill, the drill's rating and the
  coach learn from, by source, clock (for example only 15+10, plus any over-the-board game) and first day. The
  panel beside it shows what counts, what doesn't and why, and how many drill cards are paused. Changes apply at
  once; nothing is deleted.
- Switch chess.com, Lichess or over-the-board games off in *Settings › Where your games come from*. A source
  that's off isn't synced and its games are hidden, until you tick it again. *Delete these games…* removes them
  for good, with undo.
- *Leave out of training* and *Count it again* in the Games list's right-click menu, for single games such as a
  bullet game played for fun.
- *Sync when the app starts* in Settings (off by default).
- *Settings › Screen lock*: while Blunderprint is open, Windows doesn't lock the PC or turn the screen off on its
  own, so it no longer locks in the middle of a puzzle or a game on the Pegasus. On from the start; untick it to
  get Windows' usual lock back at once. Closing the app ends it too. Windows only for now.
- The Games list has *From* and *Clock* columns, and a *Show* menu for all games, the games that count or the
  others. Games that don't count are dimmed, with the reason in *Status*. Progress says above its charts which
  games it counts.
- *Export PGN…* on a locked Drill card or puzzle shows the position's PGN: the card's category, your move with
  what it costs, and the move it wanted as a variation with its reason. *Copy to clipboard* (the default) pastes
  into Fritz or any other chess program with Ctrl V; *Save as file…* saves it, and the toast after saving has
  *Open*. Ctrl C copies it without the dialog.
- A locked drill card shows the move it wanted: a green arrow beside your move's arrow, why it works (what it
  wins, the threat it stops, or that it's a quiet move), and its line to play through on the board with ‹ › or
  ← →. After a mistake, *Your move* plays your move's line instead.
- Puzzles show the solution after a miss or *Skip*, with a green arrow, its point and the puzzle's line.
- *Settings › Sync and devices*: connect this PC to your own sync backend, a small service in your free Cloudflare
  account (`backend/README.md` sets it up once). New chess.com and Lichess games then arrive every hour, also while
  this PC is off, with a short message and *Show* when they come in; this PC syncs when it starts and every 5
  minutes. The card shows whether you're up to date, the day's share of the free limit, your devices and a copy of
  your library kept there once a day (the last 14), which *Download a copy…* saves among your backups. *Stop
  syncing on this PC…* asks first; your games stay here and the backend keeps what it has.
- Phone: Books — photograph a page of an exercise book, check the diagrams it read, and solve them; missed exercises
  come back in the Drill.
- Phone: Progress with the PC's charts, the coach's weekly review to read, and a home-screen card with today's drill and tasks.

### Changed

- Drill and Puzzles give no hints. Before your move the panel says only whose turn it is ("White to play") and the
  last move, which the board shows too, drill cards included. No category, theme, opponent or game move, until
  the card locks.
- One try, three outcomes. *Solved* (Good): the move, or one about as good that loses nothing the move keeps.
  *Sound, not the best* (Hard): your move gives nothing away but lets the chance go, so the card comes back sooner
  until you find the move. *Mistake* (Again): your move loses material or leaves you clearly worse than before the
  chance came. In a puzzle the first wrong move, or *Skip*, misses it. Then the card locks with its category and
  only *Next* and *Export PGN…*. *Hint*, *Show solution*, *Open the game*, *Ask the coach why*, *Too easy*, *Felt
  hard* and undoing an answer are gone, and so are *Show solution* and *Open on Lichess* in Puzzles.
- The board in Drill and Puzzles is bigger: the side column has a fixed width and the board takes the rest. While
  you play puzzles, the setup card folds into a bar with *End session*.
- A locked drill card says what your move costs in your move's own line ("In that line you lose a pawn"), not
  "the opponent answers…: it takes your…". A game move that only let the chance go is no longer called a blunder:
  "In the game you played 9.Re1: sound, but it let the chance go."
- *Wrong card? ▾* is one menu with *Not a human move*, *Wrong category…* (once the card is locked) and *Suspend
  card*. *Skip* in Puzzles locks the puzzle and shows the solution, instead of going straight to the next one.
- *Games (PGN)* in Settings and *Export games as PGN* in Ctrl K open the export dialog. Its defaults give the same
  file as before. Each move's comment is now one `{ }`, evaluation first, the way Lichess writes it.
- One *Sync games* button (and Ctrl K command) syncs every source that's on, in place of *Sync chess.com* and
  *Sync Lichess*.
- New games are analysed automatically only when they count; the others when you ask (right-click, *Analyse
  again*). *Analyse new games* and *Re-analyse* in Settings work on the games that count.
- With sync on, *Sync games* asks your backend for new games now. It fetches directly when the backend can't be
  reached, and fetches a site directly when that site turns the backend away (Lichess does when others share the
  backend's address). *Sync when the app starts* makes way for syncing at start and every 5 minutes. *Restore a
  backup* puts the backup back on every device you sync and keeps what was added since.

### Fixed

- Phone: *Skip* on the last drill card of *Start training* goes on to the puzzles, instead of leaving an empty drill.
- Focus mode ends with the training session (Leave, Finish, End session), and when you go to another place. The
  session bar's *Focus mode* button turns into *Show the menu* while it's on, in Drill and in Puzzles.

## [1.1.0] - 2026-12-16

A new desktop layout: a side rail with five places, a shorter Today that starts with *Start training*, and a
Plan you can read. Drill solutions are now moves a slightly stronger player would find, not engine moves, and
cards come back on an adaptive schedule. Your games, cards and plan carry over.

### Added

- A side rail with five places: Today, Train (Drill, Puzzles, Endgames, Play), Games, Progress and Plan. The
  coach opens beside any screen (Ctrl J) instead of replacing it. Ctrl 1–5 go to the places.
- Ctrl K finds anything: games by opponent, opening or date, the drill cards of one mistake type, settings and
  actions. **?** shows every keyboard shortcut. Ctrl . hides the menu (focus mode).
- Undo: deleting games, ticking off a task, logging training, taking out a drill card and changing its category
  show *Undo* for ten seconds, and Ctrl Z takes the last of these back. Deleting games no longer asks first.
- Today: *Start training* runs your due drill cards, then five puzzles on this week's theme. *Continue* reopens
  the game you left at the move you were on. A week goal with the days you trained, rest days and two freezes
  for missed weeks. *Practise* drills just the cards of this week's focus.
- Drill: up to three hints (H): what the game move allowed, the piece, the square. After an answer, the moves
  players at your level play in the position. *Not a human move*, *Wrong category* and *Suspend card* fix a
  card on the spot. Z takes back your last answer.
- Automatic daily backups (the newest 14 are kept), *Back up now* and *Restore* in Settings.
- Export your games as PGN with your notes and marked mistakes, your statistics as CSV, and your weekly plan as
  a calendar file.
- *Books and courses* in the Plan tab: list the books, workbooks, courses and software you own, with their
  status and where you are. The AI coach reads the list and builds plan tasks on it.
- The coach chat can change your weekly plan: ask for a change and the answer lists the proposed changes
  with *Apply* links. Nothing changes until you press one. Follow-up questions include the plan as it is now.
- Drill: *Ask the coach why* opens a coach chat about your move against Stockfish's.

### Changed

- Drill cards come back on an adaptive schedule (FSRS) instead of after a fixed 1, 3, 7, 14, 30 and 60 days.
  Answers are graded for you (right first try *Good*, after a hint *Hard*, wrong or shown *Again*); *Too easy*
  and *Felt hard* change the grade. Settings > Training sets the recall target (90 %), a daily limit (30 cards,
  a backlog spreads over the next days) and the week goal. Your cards keep their due dates.
- Today shows less text: each task's length ("25 min") stands apart from its *Start timer* button, and a
  running timer reads "12:40 left" with Pause and Resume.
- The Plan has three tabs: Week, Milestones and Books and courses. The week reads as a list by day, with each
  task's length and the first sentence of what to do; choose a task to change it in a panel beside the list
  instead of in table cells. Day tiles show the minutes per day. Deleting a task and *Reset to the recommended
  plan* show *Undo* instead of asking first. Ctrl N adds a task.
- Milestones show one phase at a time with a progress bar; *Make this my phase* replaces the phase menu.
- The coach's weekly review moved to Progress > Coach review.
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

[Unreleased]: https://github.com/seggewiss/blunderprint/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/seggewiss/blunderprint/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/seggewiss/blunderprint/releases/tag/v1.0.0
