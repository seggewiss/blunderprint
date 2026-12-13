"""Games on Lichess, played in the app: what a Play task asks for, the game as it goes, and what's kept afterwards.

Fair play: the app never shows an engine during a game. Stockfish sees the game only after it has ended, when it's
imported into the Games tab like any other game.
"""
from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass, field

import chess

from . import db, lichess, pgnio

DEFAULT_CLOCK = (15, 10)  # the plan's slow game when a task names no clock
OPPONENTS = {"seek": "Someone on Lichess", "friend": "A friend", "ai": "Lichess computer"}


def clock_text(minutes: float, increment: int) -> str:
    return f"{int(minutes) if float(minutes).is_integer() else minutes}+{int(increment)}"


# ---------------------------------------------------------------------------------------------- sessions

@dataclass
class PlaySession:
    minutes: float = DEFAULT_CLOCK[0]
    increment: int = DEFAULT_CLOCK[1]
    opponent: str = "seek"   # 'seek' (someone on Lichess), 'friend' or 'ai'
    rated: bool = True
    color: str = "random"
    friend: str = ""
    level: int = 3
    task_id: int | None = None   # the plan task the game ticks off
    title: str = "Game"
    why: str = ""                # where the clock comes from, shown to the player

    @property
    def clock(self) -> str:
        return clock_text(self.minutes, self.increment)

    @property
    def speed(self) -> str:
        return lichess.speed(self.minutes, self.increment)

    @property
    def is_rated(self) -> bool:
        return self.rated and self.opponent != "ai"  # games against the computer are never rated

    def describe(self) -> str:
        who = {"seek": "someone on Lichess", "friend": self.friend.strip() or "a friend",
               "ai": f"the Lichess computer (level {self.level})"}[self.opponent]
        return f"a {self.clock} game against {who}, {'rated' if self.is_rated else 'casual'}"

    def problem(self) -> str:
        """Why Lichess wouldn't start this game, or ''."""
        sp = self.speed
        if self.opponent == "seek" and sp not in lichess.SEEK_SPEEDS:
            return (f"Lichess lets apps look for opponents in rapid and classical games only: at least 8 minutes "
                    f"(e.g. 10+0 or 8+2). {self.clock} is {sp}.")
        if self.opponent != "seek" and sp in ("bullet", "ultraBullet"):
            return f"Lichess doesn't let apps play bullet. {self.clock} is too fast."
        if self.opponent != "seek" and self.increment > lichess.MAX_CHALLENGE_INCREMENT:
            return f"Challenges allow at most {lichess.MAX_CHALLENGE_INCREMENT} seconds of increment."
        if self.opponent != "seek" and not float(self.minutes).is_integer():
            return "Challenges need whole minutes."
        if self.opponent == "friend" and not re.fullmatch(r"[A-Za-z0-9_-]{2,30}", self.friend.strip()):
            return "Enter your friend's Lichess username."
        return ""


_CLOCK = re.compile(r"(?<![\w.+])(\d{1,3})\s*\+\s*(\d{1,3})(?![\w+])")


def clock_in(text: str) -> tuple[int, int] | None:
    """The first time control written like '30+30' in a text."""
    for m in _CLOCK.finditer(text or ""):
        minutes, inc = int(m.group(1)), int(m.group(2))
        if 1 <= minutes <= 180 and inc <= 180:
            return minutes, inc
    return None


def is_play_task(task) -> bool:
    return task["area"] == "Play"


def session_for_task(con: sqlite3.Connection, task) -> PlaySession:
    """The game a Play task asks for: its clock (title first, then the text), someone on Lichess."""
    found = clock_in(task["title"]) or clock_in(task["detail"] or "")
    minutes, inc = found or DEFAULT_CLOCK
    return PlaySession(minutes=minutes, increment=inc, opponent="seek", rated=db.get("play_rated", con) != "0",
                       task_id=task["id"], title=task["title"],
                       why="clock from the task" if found else "the plan's slow game")


# ---------------------------------------------------------------------------------------------- the game

FINISHED_DRAW = {"draw": "Draw.", "stalemate": "Draw by stalemate.",
                 "insufficientMaterialClaim": "Draw: insufficient material.",
                 "outoftime": "Draw: the clock ran out, but nobody could mate any more."}
_WIN = {"mate": "by checkmate", "resign": "your opponent resigned", "outoftime": "on time",
        "timeout": "your opponent left the game", "cheat": "your opponent was caught cheating",
        "variantEnd": "", "unknownFinish": ""}
_LOSS = {"mate": "by checkmate", "resign": "you resigned", "outoftime": "on time", "timeout": "you left the game",
         "cheat": "", "variantEnd": "", "unknownFinish": ""}


@dataclass
class LiveGame:
    """One game as the Board API reports it. Clocks are milliseconds at the moment of the last report."""
    id: str
    color: chess.Color | None = None      # the player's side (None until known)
    white: dict = field(default_factory=dict)
    black: dict = field(default_factory=dict)
    initial_fen: str = chess.STARTING_FEN
    initial_ms: int = 0
    increment_ms: int = 0
    rated: bool = False
    speed: str = ""
    server_moves: list[str] = field(default_factory=list)
    moves: list[str] = field(default_factory=list)  # server moves + the player's move on its way
    wtime: int = 0
    btime: int = 0
    status: str = "created"
    winner: str | None = None
    offers: dict = field(default_factory=dict)       # wdraw, bdraw, wtakeback, btakeback
    first_move_ms: int | None = None                 # time left for the first move before Lichess aborts
    pending: str | None = None                       # the player's move sent, not yet in a report
    pending_ply: int = 0
    stamp: float = 0.0                               # time.monotonic() of the last report
    board: chess.Board = field(default_factory=chess.Board)
    started: float = field(default_factory=time.time)

    # ---------------------------------------------------------------- reports from Lichess
    def apply_full(self, full: dict, my_id: str = "") -> None:
        self.white, self.black = full.get("white") or {}, full.get("black") or {}
        fen = full.get("initialFen") or "startpos"
        self.initial_fen = chess.STARTING_FEN if fen == "startpos" else fen
        clock = full.get("clock") or {}
        self.initial_ms, self.increment_ms = int(clock.get("initial") or 0), int(clock.get("increment") or 0)
        self.rated, self.speed = bool(full.get("rated")), full.get("speed") or ""
        if self.color is None and my_id:
            if (self.white.get("id") or "").lower() == my_id.lower():
                self.color = chess.WHITE
            elif (self.black.get("id") or "").lower() == my_id.lower():
                self.color = chess.BLACK
        if self.color is None:  # not told and no id matched: the side the computer doesn't play, else White
            self.color = chess.BLACK if self.white.get("aiLevel") else chess.WHITE
        self.apply_state(full.get("state") or {})

    def apply_state(self, st: dict) -> None:
        self.server_moves = (st.get("moves") or "").split()
        board = chess.Board(self.initial_fen)
        for uci in self.server_moves:
            try:
                board.push_uci(uci)
            except ValueError:
                break
        self.board = board
        self.moves = list(self.server_moves)
        if self.pending:
            if len(self.server_moves) > self.pending_ply:
                self.pending = None  # Lichess has it
            else:  # a report from before the move arrived (e.g. a draw offer): keep showing the move
                try:
                    self.board.push_uci(self.pending)
                    self.moves.append(self.pending)
                except ValueError:
                    self.pending = None
        self.wtime, self.btime = int(st.get("wtime", self.wtime)), int(st.get("btime", self.btime))
        self.status = st.get("status") or self.status
        self.winner = st.get("winner")
        self.offers = {k: bool(st.get(k)) for k in ("wdraw", "bdraw", "wtakeback", "btakeback")}
        exp = st.get("expiration") or {}
        self.first_move_ms = int(exp["millisToMove"]) if exp.get("millisToMove") is not None else None
        self.stamp = time.monotonic()

    # ---------------------------------------------------------------- the player's move
    def push_local(self, move: chess.Move) -> str:
        """Play the player's move here at once; Lichess confirms it with its next report. Returns it as UCI."""
        now = time.monotonic()
        me = self.board.turn
        left = self.clock_ms(me, now)
        if me == chess.WHITE:
            self.wtime = left
        else:
            self.btime = left
        self.stamp = now
        self.pending, self.pending_ply = move.uci(), len(self.server_moves)
        self.board.push(move)
        self.moves.append(move.uci())
        self.first_move_ms = None
        return move.uci()

    def rollback(self) -> None:
        """Lichess refused the move: back to what it last reported."""
        self.pending = None
        board = chess.Board(self.initial_fen)
        for uci in self.server_moves:
            board.push_uci(uci)
        self.board = board
        self.moves = list(self.server_moves)

    # ---------------------------------------------------------------- reading it
    @property
    def over(self) -> bool:
        return self.status not in ("created", "started")

    @property
    def aborted(self) -> bool:
        return self.status in ("aborted", "noStart")

    @property
    def my_turn(self) -> bool:
        return not self.over and self.color is not None and self.board.turn == self.color

    @property
    def clock_running(self) -> bool:
        """Lichess starts the clocks once both sides have made their first move."""
        return not self.over and len(self.moves) >= 2

    def clock_ms(self, color: chess.Color, now: float | None = None) -> int:
        base = self.wtime if color == chess.WHITE else self.btime
        if self.clock_running and self.board.turn == color:
            base -= int(((now or time.monotonic()) - self.stamp) * 1000)
        return max(0, base)

    def first_move_left(self, now: float | None = None) -> int | None:
        if self.first_move_ms is None or self.over:
            return None
        return max(0, self.first_move_ms - int(((now or time.monotonic()) - self.stamp) * 1000))

    def player(self, color: chess.Color) -> dict:
        return self.white if color == chess.WHITE else self.black

    def name(self, color: chess.Color) -> str:
        p = self.player(color)
        if p.get("aiLevel"):
            return f"Lichess computer, level {p['aiLevel']}"
        name = p.get("name") or p.get("id") or "Anonymous"
        return f"{p['title']} {name}" if p.get("title") else name

    def rating(self, color: chess.Color) -> str:
        p = self.player(color)
        if not p.get("rating"):
            return ""
        return f"{p['rating']}{'?' if p.get('provisional') else ''}"

    @property
    def opponent(self) -> str:
        return self.name(not self.color) if self.color is not None else "?"

    @property
    def opponent_human(self) -> bool:
        return self.color is not None and not self.player(not self.color).get("aiLevel")

    @property
    def clock(self) -> str:
        return clock_text(self.initial_ms / 60000, self.increment_ms // 1000) if self.initial_ms else "?"

    def offer(self, kind: str, mine: bool) -> bool:
        """Is a draw ('draw') or takeback ('takeback') offer open, by the player (mine) or the opponent?"""
        if self.color is None:
            return False
        side = self.color if mine else not self.color
        return self.offers.get(("w" if side == chess.WHITE else "b") + kind, False)

    def user_result(self) -> str | None:
        """'win', 'loss', 'draw', or None while it's on or when it was aborted."""
        if not self.over or self.aborted or self.color is None:
            return None
        if not self.winner:
            return "draw"
        return "win" if (self.winner == "white") == (self.color == chess.WHITE) else "loss"

    def result_text(self) -> str:
        if self.status == "aborted":
            return "The game was aborted. It doesn't count."
        if self.status == "noStart":
            return "The game didn't start: the first move wasn't made in time. It doesn't count."
        res = self.user_result()
        if res == "draw":
            return FINISHED_DRAW.get(self.status, "Draw.")
        if res in ("win", "loss"):
            how = (_WIN if res == "win" else _LOSS).get(self.status, "")
            head = "You won" if res == "win" else "You lost"
            return f"{head}{' ' + how if how.startswith(('by', 'on')) else (': ' + how) if how else ''}."
        return ""

    def san_moves(self) -> list[str]:
        board = chess.Board(self.initial_fen)
        out = []
        for uci in self.moves:
            try:
                move = board.parse_uci(uci)
            except ValueError:
                break
            out.append(board.san(move))
            board.push(move)
        return out

    def move_text(self) -> str:
        """'1. e4 e5  2. Nf3 …' one move pair per line."""
        sans = self.san_moves()
        start = chess.Board(self.initial_fen)
        num, lines, i = start.fullmove_number, [], 0
        if start.turn == chess.BLACK and sans:
            lines.append(f"{num}. … {sans[0]}")
            i, num = 1, num + 1
        while i < len(sans):
            pair = sans[i:i + 2]
            lines.append(f"{num}. " + "  ".join(pair))
            i, num = i + 2, num + 1
        return "\n".join(lines)


def fmt_clock(ms: int) -> str:
    """1:05:09, 12:31, and tenths under 20 seconds: 0:09.4"""
    ms = max(0, int(ms))
    if ms < 20_000:
        return f"0:{ms // 1000:02d}.{(ms % 1000) // 100}"
    s = ms // 1000
    h, rest = divmod(s, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# ---------------------------------------------------------------------------------------------- afterwards

def import_game(con: sqlite3.Connection, pgn: str, color: chess.Color | None) -> int | None:
    """Store the finished game in the Games tab. Returns its id (also when a sync had already imported it)."""
    games = pgnio.read_games(pgn)
    if not games:
        return None
    side = None if color is None else ("white" if color == chess.WHITE else "black")
    rec = pgnio.record(games[0], db.usernames(con) + [lichess.account_name(con)], "lichess", forced_color=side)
    gid = pgnio.store(con, rec)
    con.commit()
    if gid is None:
        row = con.execute("SELECT id FROM games WHERE hash=?", (rec["hash"],)).fetchone()
        gid = row[0] if row else None
    if gid is not None:
        db.put("play_last_game", f"{db.today()}:{gid}", con)
    return gid


def log_game(con: sqlite3.Connection, s: PlaySession | None, g: LiveGame, minutes: float) -> str:
    """Tick off the game's plan task (or log the minutes it took). Returns a sentence for the player."""
    res = g.user_result()
    if res is None:
        return ""
    today = db.today()
    minutes = max(1, round(minutes))
    note = f"Lichess {g.clock} vs {g.opponent}: {res}"
    if s is not None and s.task_id is not None:
        task = con.execute("SELECT * FROM plan_tasks WHERE id=?", (s.task_id,)).fetchone()
        ticked = con.execute("SELECT 1 FROM training_log WHERE date=? AND plan_task=?", (today, s.task_id)).fetchone()
        if task is not None and not ticked:
            con.execute("INSERT INTO training_log(date, area, minutes, task, note, plan_task) VALUES (?,?,?,?,?,?)",
                        (today, task["area"], minutes, task["title"], note, s.task_id))
            con.commit()
            return f"'{task['title']}' is ticked off on Today ({minutes} min)."
    con.execute("INSERT INTO training_log(date, area, minutes, task, note) VALUES (?,?,?,?,?)",
                (today, "Play", minutes, "Lichess game", note))
    con.commit()
    return f"{minutes} min of play logged for today."


def todays_game(con: sqlite3.Connection) -> int | None:
    """The game to analyse today: the last one played in the app today, else the newest game dated today."""
    last = db.get("play_last_game", con)
    day, _, gid = last.partition(":")
    if day == db.today() and gid.isdigit() and con.execute("SELECT 1 FROM games WHERE id=?", (int(gid),)).fetchone():
        return int(gid)
    row = con.execute("SELECT id FROM games WHERE date=? ORDER BY id DESC LIMIT 1", (db.today(),)).fetchone()
    return row[0] if row else None
