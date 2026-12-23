"""The default training plan, milestones and the advice behind each mistake category.

Written for an adult improver from beginner to about 2000 over the board, training about an hour a day.
Everything here is editable in the app (Plan tab); "Reset to recommended plan" restores these values.
Texts marked _V1 are older wordings: the migrations in db.py replace them in existing databases.
"""
from __future__ import annotations

AREAS = [
    "Workbook",
    "Puzzles",
    "Play",
    "Analysis",
    "Endgame",
    "Strategy",
    "Openings",
    "Drill",
    "Review",
    "Club",
    "Other",
]

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

LEGACY_AREAS = {"Stappen": "Workbook"}  # area names before 1.0, renamed in existing databases
_WORKBOOK = (
    "The next pages of your exercise workbook (for example the Steps Method), on a real board. Don't touch "
    "the pieces: find the answer, write it down, then check it. Mark every miss with a dot; redo the dots on "
    "Sunday. Finish a level's extra workbook before starting the next level."
)
PUZZLES_V1 = (  # the text before 1.3, replaced in existing databases
    "10 puzzles on this week's theme (see 'This week's focus'). Lichess > Puzzles > Puzzle themes "
    "(untimed) or chess.com Custom Puzzles. Calculate the whole line before you move. "
    "If you miss one, say in one sentence what you overlooked."
)
_PUZZLES = (
    "10 Lichess puzzles on this week's theme: press Start puzzles. Untimed: calculate the whole line before "
    "you move. If you miss one, say in one sentence what you overlooked. Missed puzzles come back in the Drill."
)
PLAY_V1 = (  # the texts before 1.4, replaced in existing databases
    "ONE rapid game, 15+10 or longer (never 10+0 for training). Before every move: "
    "1) What does my opponent's last move want? 2) Checks, captures, threats, for both sides. "
    "3) Is the square I'm moving to safe? No rematch on tilt: one game, then analyse."
)
ANALYSIS_V1 = (
    "Import the game (Games > Sync or Paste PGN). FIRST write your own notes: where were you unsure, "
    "what did you miss? THEN show the engine. Check the category of every ?? and fix it if it's wrong."
)
_PLAY = (
    "ONE slow game, 15+10 or longer (never 10+0 for training): press Play on Lichess. Before every move: "
    "1) What does my opponent's last move want? 2) Checks, captures, threats, for both sides. "
    "3) Is the square I'm moving to safe? No rematch on tilt: one game, then analyse."
)
_ANALYSIS = (
    "A game played in the app is imported and analysed by itself: press Open the game. Other games: Games > Sync "
    "or Paste PGN. FIRST write your own notes: where were you unsure, what did you miss? THEN show the engine. "
    "Check the category of every ?? and fix it if it's wrong."
)
ENDGAME_V1 = (  # the text before 1.6, replaced in existing databases
    "Basic endgames, in this order: K+Q vs K, K+R vs K, K+P vs K (opposition, rule of the square), "
    "then Silman's Complete Endgame Course, 'Unrated' and 'Class E' parts. Set the position up in Fritz 21 "
    "and play it against the engine until you succeed 3 times in a row. Then move to the next topic."
)
_ENDGAME = (
    "Basic endgames in this app: press Start endgames (works on the Pegasus too). In this order: K+Q vs K, "
    "K+R vs K, K+P vs K (opposition, rule of the square), then Lucena and Philidor. The tablebase defends "
    "perfectly; a topic is done after 3 clean successes in a row. After that: Silman's Complete Endgame "
    "Course, 'Unrated' and 'Class E' parts."
)
_STRATEGY = (
    "An annotated master game on a real board, for example from Chernev's 'Logical Chess: Move by Move'. "
    "Half a game per session. Before reading a comment, guess the move."
)
_OPENINGS = (
    "One chapter of your repertoire (for example the Italian with c3 and d3 as White; 1...e5 against 1.e4 and a "
    "Queen's Gambit setup against 1.d4 as Black). Play the main line 3 times on your board and say the plan out "
    "loud. Only learn lines that came up in your own games this week."
)
DRILL_V1 = "Own-mistakes drill in this app (Drill tab): every due card. Find the move you should have played."
DRILL_TITLE_V1 = "Own-mistakes drill"
DRILL_TITLE = "Drill: own mistakes, missed puzzles"
_DRILL = ("Drill tab in this app: every due card. Own mistakes: find the move you should have played. "
          "Missed puzzles: solve the whole line.")
_REVIEW = (
    "Progress tab: look at the top mistake category of your last 20 games. It sets next week's puzzle theme. "
    "Then redo all workbook exercises you marked with a dot this week."
)
_CLUB = (
    "If your club meets tonight, go. A club game or training replaces today's 'Play' block. "
    "Analyse that game here tomorrow."
)

# weekday -> [(area, minutes, title, detail)]
DEFAULT_WEEK: dict[int, list[tuple[str, int, str, str]]] = {
    0: [  # Monday, 60
        ("Workbook", 20, "Exercise workbook", _WORKBOOK),
        ("Puzzles", 10, "Themed puzzles", _PUZZLES),
        ("Endgame", 20, "Endgame technique", _ENDGAME),
        ("Drill", 10, DRILL_TITLE, _DRILL),
    ],
    1: [  # Tuesday, 60
        ("Workbook", 15, "Exercise workbook", _WORKBOOK),
        ("Play", 30, "One slow game (15+10)", _PLAY),
        ("Analysis", 15, "Analyse that game", _ANALYSIS),
    ],
    2: [  # Wednesday, 60
        ("Workbook", 20, "Exercise workbook", _WORKBOOK),
        ("Puzzles", 10, "Themed puzzles", _PUZZLES),
        ("Strategy", 25, "Annotated master game", _STRATEGY),
        ("Drill", 5, DRILL_TITLE, _DRILL),
    ],
    3: [  # Thursday, 60
        ("Workbook", 15, "Exercise workbook", _WORKBOOK),
        ("Play", 30, "One slow game, or the club evening", _PLAY + " " + _CLUB),
        ("Analysis", 15, "Analyse that game", _ANALYSIS),
    ],
    4: [  # Friday, 45
        ("Workbook", 20, "Exercise workbook", _WORKBOOK),
        ("Puzzles", 10, "Themed puzzles", _PUZZLES),
        ("Openings", 15, "Opening repertoire", _OPENINGS),
    ],
    5: [  # Saturday, 90
        ("Workbook", 15, "Exercise workbook", _WORKBOOK),
        ("Play", 30, "One slow game (15+10)", _PLAY),
        ("Analysis", 15, "Analyse that game", _ANALYSIS),
        ("Endgame", 20, "Endgame technique", _ENDGAME),
        ("Drill", 10, DRILL_TITLE, _DRILL),
    ],
    6: [  # Sunday, 75
        ("Workbook", 20, "Exercise workbook + redo the dots", _WORKBOOK),
        ("Strategy", 25, "Annotated master game", _STRATEGY),
        ("Openings", 15, "Opening repertoire", _OPENINGS),
        ("Review", 15, "Weekly review", _REVIEW),
    ],
}

PHASES = {
    1: ("Foundation", "Until your first over-the-board rating (about 1200-1400). Workbook levels 1-3, basic endgames, "
                      "slow games, join a club."),
    2: ("Club player", "About 1400-1700 over the board. Workbook levels 4-5, Woodpecker Method, a full team season, "
                       "weekend opens, a coach."),
    3: ("Push to 2000", "1700-2000+ over the board. Workbook level 6, pawn-structure plans, theoretical endgames, "
                        "week-long opens."),
}

YUSUPOV_ORANGE = "Yusupov orange set (under 1500): Build Up Your Chess 1, Boost Your Chess 1, Chess Evolution 1"
YUSUPOV_BLUE = "Yusupov blue set (up to 1800): Build Up 2, Boost 2, Chess Evolution 2"
YUSUPOV_GREEN = "Yusupov green set (up to 2100): Build Up 3, Boost 3, Chess Evolution 3"
# (phase, old title, new titles): the series is read by colour, one of each title per level
MILESTONE_FIXES = [
    (2, "Yusupov: Build Up Your Chess 1", [YUSUPOV_ORANGE, YUSUPOV_BLUE]),
    (3, "Yusupov: Boost Your Chess 1-3", [YUSUPOV_GREEN]),
]
KQK_MILESTONE = "Mate with K+Q vs K in the Endgames tab, 3 times in a row"
KRK_MILESTONE = "Mate with K+R vs K in the Endgames tab, 3 times in a row"
# 1.6: the basic mates are trained in the app, not in Fritz (renamed in place, done or not)
MILESTONE_RENAMES = [
    ("Mate with K+Q vs K against Fritz, 3 times in a row", KQK_MILESTONE),
    ("Mate with K+R vs K against Fritz, 3 times in a row", KRK_MILESTONE),
]

SLOW_GAMES_MILESTONE = "30 slow games analysed in this app"             # counted by milestones.py
BLUNDERS_MILESTONE = "Fewer than 1 blunder per game (last 20 games)"

MILESTONES: dict[int, list[str]] = {
    1: [
        "Finish workbook level 1 (+ its extra workbook)",
        "Finish workbook level 2",
        "Finish workbook level 3",
        KQK_MILESTONE,
        KRK_MILESTONE,
        "K+P vs K: opposition and the rule of the square, no mistakes",
        "Read one beginner's strategy book cover to cover",
        "Play through 10 games of Logical Chess: Move by Move",
        "Your main opening as White: main line and plan from memory",
        "Join a club and play your first rated over-the-board game",
        SLOW_GAMES_MILESTONE,
        BLUNDERS_MILESTONE,
    ],
    2: [
        "Finish workbook level 4",
        "Finish workbook level 5",
        "Silman's endgame course up to Class C",
        "Woodpecker Method: first full cycle",
        YUSUPOV_ORANGE,
        YUSUPOV_BLUE,
        "Play a full team season for your club",
        "Play two weekend opens",
        "Black/White repertoire covers Sicilian, French, Caro-Kann",
        "Start weekly lessons with a coach",
    ],
    3: [
        "Finish workbook level 6",
        "Read Chess Structures (Rios)",
        "Work through 100 Endgames You Must Know",
        YUSUPOV_GREEN,
        "Play a week-long open in the higher rating group",
        "Reach 2000 over the board",
    ],
}

RITUAL = (
    "Before every move, three questions:\n"
    "1. What does my opponent's last move want (threat, attack, plan)?\n"
    "2. Checks, captures, threats: mine and theirs.\n"
    "3. Is the square my piece goes to safe, and what does it stop defending?"
)

CATEGORIES = [
    "Hung a piece",
    "Allowed a tactic",
    "Allowed mate",
    "Missed mate",
    "Missed tactic",
    "Opening",
    "Endgame technique",
    "Positional",
    "Time trouble",
]

CATEGORY_HELP = {
    "Hung a piece": "Your piece could simply be taken (undefended, or taken by something cheaper).",
    "Allowed a tactic": "Your move let the opponent win material with a fork, pin, skewer or similar.",
    "Allowed mate": "After your move the opponent had a forced mate.",
    "Missed mate": "You had a forced mate and played something else.",
    "Missed tactic": "You could have won material by force and missed it.",
    "Opening": "An error in the first 10 moves that doesn't lose material right away.",
    "Endgame technique": "An error with few pieces left that isn't a simple blunder.",
    "Positional": "A middlegame error without an immediate material loss: wrong plan, bad piece placement.",
    "Time trouble": "The error came with very little time on your clock.",
}

# category -> (focus title, what to do this week, puzzle theme)
FOCUS = {
    "Hung a piece": (
        "Stop hanging pieces",
        "Before you let go of a piece, ask: 'Can it be taken? What does this move leave undefended?' "
        "Say it out loud for one week. Puzzles: you take the free piece, so you learn to see it.",
        "Lichess theme 'Hanging piece', then 'Trapped piece'",
    ),
    "Allowed a tactic": (
        "See your opponent's threats",
        "After every opponent move, find its threat before you think about your own plan.",
        "Lichess themes 'Fork', 'Pin', 'Skewer', 'Discovered attack'",
    ),
    "Allowed mate": (
        "King safety",
        "Make luft (h3/h6) once the back rank is weak. After every opponent check or queen move, look at all checks they have next.",
        "Lichess themes 'Mate in 1', 'Mate in 2', 'Back rank mate'",
    ),
    "Missed mate": (
        "Look at every check",
        "Each move, look at every check you have first, even the 'stupid' ones.",
        "Lichess themes 'Mate in 1', 'Mate in 2'",
    ),
    "Missed tactic": (
        "Find your own tactics",
        "Each move, list your checks, captures and threats before choosing.",
        "Lichess themes 'Fork', 'Hanging piece', 'Discovered attack', 'Attacking f2 or f7'",
    ),
    "Opening": (
        "Opening principles",
        "Center pawns, knights before bishops, castle by move 10, don't move the same piece twice, queen out late. "
        "Look up where your game left your repertoire.",
        "Lichess theme 'Opening' + your Italian chapter",
    ),
    "Endgame technique": (
        "Endgame technique",
        "Take the endgame from your game, set it up against an engine and play it out until you convert it.",
        "Lichess theme 'Endgame', and Lichess Practice > Basic endgames",
    ),
    "Positional": (
        "Find a plan",
        "Each move, ask 'What is my worst piece?' and improve it. One annotated master game a day.",
        "Lichess theme 'Advantage' (find the best move without tactics)",
    ),
    "Time trouble": (
        "Manage your clock",
        "Play 15+10. Use at most ~10 seconds per move in the opening and save your time for critical moments. "
        "Under 2 minutes: play safe, simple moves.",
        "Lichess themes 'Mate in 1', 'Hanging piece' (fast, confident pattern recognition)",
    ),
}
