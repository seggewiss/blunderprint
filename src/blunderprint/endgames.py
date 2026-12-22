"""Basic endgames: positions to play out against perfect defence, judged move by move.

The opponent and the judge is the Lichess tablebase (tablebase.lichess.ovh, free, no account): for every
position with up to 7 pieces it knows the result with best play and the best move. Only the position (FEN)
is sent. Without a connection, Stockfish plays the other side and only the end of the game is judged.

A topic is mastered after 3 clean successes in a row (no slip, no hint, no takeback). K+P vs K is mastered
when each of its positions has been solved cleanly once.
"""
from __future__ import annotations

import json
import random
import re
import sqlite3
import time
import urllib.error
import urllib.parse
from dataclasses import dataclass

import chess

from . import db, pgnio, plan
from .phone import Spans

TABLEBASE = "https://tablebase.lichess.ovh/standard"
MASTERY = 3          # clean successes in a row
HOLD_MOVES = 12      # a draw-to-hold position is held after this many of your moves
RETRY_AFTER_429 = 2.0  # s
GIVEN_UP = "Given up."

SCHEMA = """
CREATE TABLE IF NOT EXISTS endgame_attempts (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    date     TEXT NOT NULL,
    time     TEXT,
    topic    TEXT NOT NULL,
    position TEXT NOT NULL,
    fen      TEXT NOT NULL,
    success  INTEGER NOT NULL,
    clean    INTEGER NOT NULL,
    moves    INTEGER,
    best     INTEGER,
    note     TEXT
);
CREATE INDEX IF NOT EXISTS endgame_attempts_topic ON endgame_attempts(topic, id);
"""


@dataclass(frozen=True)
class Position:
    id: str
    topic: str
    name: str
    fen: str
    player: chess.Color
    goal: str          # 'win' | 'draw'
    lesson: str
    until: str = "mate"  # win goals: 'mate', or 'promotion' (queening while still winning counts)


@dataclass(frozen=True)
class Topic:
    id: str
    name: str
    intro: str
    random: bool = False           # a new random position each time
    milestone: str | None = None   # ticked off on the Plan tab when the topic is mastered


TOPICS = [
    Topic("kqk", "K+Q vs K",
          "Mate the lone king with king and queen. Box the king in with the queen a knight's move away, "
          "shrink the box, bring your own king, then mate. Watch out for stalemate.",
          random=True, milestone=plan.KQK_MILESTONE),
    Topic("krk", "K+R vs K",
          "Mate with king and rook. Cut the king off with the rook, walk your king up into opposition, "
          "check to push it back one rank. Keep the rook away from the enemy king.",
          random=True, milestone=plan.KRK_MILESTONE),
    Topic("kpk", "K+P vs K",
          "King and pawn against king: opposition, key squares and the rule of the square. "
          "Win positions: queen the pawn (the queen must not be lost). Draw positions: hold the draw.",
          milestone="K+P vs K: opposition and the rule of the square, no mistakes"),
    Topic("rook", "Rook endings",
          "The two rook endings every player needs: Lucena (win: build a bridge) and Philidor (draw: "
          "rook on the third rank, then check from behind)."),
]
TOPIC = {t.id: t for t in TOPICS}

# The method for each topic, shown before the first attempt of the day (HTML, steps in order)
METHOD = {
    "kqk": [
        "<b>Box the king in.</b> Put your queen a knight's move away from the enemy king. The king is now "
        "shut in a box it can't leave.",
        "<b>Shrink the box.</b> Whenever the king moves, follow it with the queen so it stays a knight's move "
        "away. The box gets smaller until the king is stuck on the edge, moving between two squares.",
        "<b>Stop and bring your king.</b> Now the queen waits: don't bring it any closer, that's where "
        "stalemate happens. Walk your own king up until it protects a square next to the enemy king.",
        "<b>Mate on the edge.</b> Give mate with the queen on the edge line, protected by your king "
        "(or with the queen directly in front of the enemy king, your king guarding it).",
        "<b>Every queen move:</b> does the enemy king still have a legal move? If not and it isn't check, it's "
        "stalemate.",
    ],
    "krk": [
        "<b>Cut the king off.</b> Put the rook on the line (rank or file) next to the enemy king, so the king "
        "is shut in on one side. Keep the rook far from the king so it can't be attacked.",
        "<b>Bring your king.</b> Walk it towards the enemy king, staying on your side of the rook's line.",
        "<b>Check in the opposition.</b> When the kings stand face to face with one square between them, "
        "check with the rook: the king has to step back one line.",
        "<b>Waiting move.</b> If the enemy king doesn't stand opposite yours, make a quiet rook move along "
        "its line (far from the king). The king then has to walk into the opposition, or give up more room.",
        "<b>Repeat</b> until the king is on the edge: the check in the opposition is then mate. If the king "
        "attacks your rook, move the rook to the far end of the same line.",
    ],
    "kpk": [
        "<b>King first.</b> The attacking king goes in front of its pawn; the pawn only advances when it is "
        "safe. A pawn pushed too early gets stopped.",
        "<b>Opposition.</b> Kings on the same file with one square between them: the side <i>not</i> to move "
        "has the opposition. The attacker needs it to get past; the defender needs it to stop him.",
        "<b>Key squares.</b> If the attacking king reaches a square two ranks in front of the pawn (or next to "
        "that square), it wins whoever is to move. With the pawn on e4: d6, e6 and f6.",
        "<b>Spare tempo.</b> A pawn move that changes nothing else hands the move to the opponent and can "
        "win the opposition back.",
        "<b>Defending.</b> Stay in front of the pawn. When the enemy king steps forward, step in front of it "
        "(opposition). When the pawn advances to your king's rank, go straight back, not sideways.",
        "<b>Rule of the square.</b> Draw a square from the pawn to its queening rank. If your king can step "
        "into it on its move, it catches the pawn (unless the other king helps the pawn).",
    ],
    "rook": [
        "<b>Lucena (win).</b> Your king stands on the queening square, the pawn on the 7th, the enemy king is "
        "cut off by your rook. 1) Check the enemy king one more file away. 2) Put the rook on the 4th rank. "
        "3) Walk your king out; when the checks come close, the rook blocks them on the 4th rank: the bridge.",
        "<b>Philidor (draw).</b> Your king stands in front of the pawn. 1) Put your rook on your 3rd rank "
        "(the 6th for Black) and leave it there: the enemy king can't come forward. 2) When the pawn steps "
        "onto that rank, the king has no shelter any more: take the rook to the back and check it from behind, "
        "again and again. 3) Keep your king on the queening square or next to it.",
    ],
}


def method_html(topic: str) -> str:
    return "<ol style='margin-left:-20px'>" + "".join(f"<li>{s}</li>" for s in METHOD[topic]) + "</ol>"


def method_spans(topic: str) -> list[Spans]:
    """The same steps as styled text: <b> becomes the "b" style, <i> is dropped (the phone has no italics)."""
    out: list[Spans] = []
    for step in METHOD[topic]:
        parts: Spans = []
        bold = False
        for tok in re.split(r"(</?[bi]>)", step):
            if tok == "<b>":
                bold = True
            elif tok == "</b>":
                bold = False
            elif tok in ("<i>", "</i>") or not tok:
                continue
            else:
                parts.append(["b" if bold else "", tok])
        out.append(parts)
    return out

POSITIONS = [
    Position("kpk-front", "kpk", "King in front of the pawn", "8/8/3k4/8/8/3K4/3P4/8 w - - 0 1", chess.WHITE, "win",
             "Your king goes first, the pawn follows. Get your king in front of the pawn and take the opposition.",
             until="promotion"),
    Position("kpk-tempo", "kpk", "The spare pawn move", "8/8/8/4k3/8/4K3/4P3/8 b - - 0 1", chess.WHITE, "win",
             "Black moves first. Gain ground with your king; keep the pawn move e2-e3 in reserve to win the "
             "opposition when you need it.", until="promotion"),
    Position("kpk-opposition", "kpk", "Defend: take the opposition", "4k3/8/8/4K3/4P3/8/8/8 b - - 0 1",
             chess.BLACK, "draw",
             "Only one move holds. Stand directly in front of the white king with one square between you."),
    Position("kpk-diagonal", "kpk", "Defend: stay in front", "8/8/4k3/8/3PK3/8/8/8 b - - 0 1", chess.BLACK, "draw",
             "Only one move holds: go in front of the pawn, so the white king can't get there."),
    Position("kpk-square", "kpk", "The rule of the square", "8/8/8/1k6/6P1/8/8/K7 b - - 0 1", chess.BLACK, "draw",
             "Draw the square from the pawn to its queening square. Step into it and you catch the pawn."),
    Position("lucena", "rook", "Lucena: build a bridge", "1K6/1P1k4/8/8/8/8/r7/2R5 w - - 0 1", chess.WHITE, "win",
             "Check the black king one file further away, then put your rook on the 4th rank. When the rook "
             "checks run out, it blocks them.", until="promotion"),
    Position("philidor", "rook", "Philidor: the third-rank defence", "4k3/R7/8/4PK2/8/8/8/1r6 b - - 0 1",
             chess.BLACK, "draw",
             "Put your rook on the 6th rank and keep it there until the pawn advances. Then check the white king "
             "from behind; it has no shelter."),
]
POSITION = {p.id: p for p in POSITIONS}


def init(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)


def positions(topic: str) -> list[Position]:
    return [p for p in POSITIONS if p.topic == topic]


# ------------------------------------------------------------------ random positions

def random_position(topic: str, rng: random.Random | None = None) -> Position:
    """K+Q vs K or K+R vs K, White to move, the black king away from the edge so there's work to do."""
    rng = rng or random.Random()
    piece = chess.QUEEN if topic == "kqk" else chess.ROOK
    middle = [s for s in chess.SQUARES if 2 <= chess.square_file(s) <= 5 and 2 <= chess.square_rank(s) <= 5]
    while True:
        bk = rng.choice(middle)
        wk, wp = rng.sample([s for s in chess.SQUARES if s != bk], 2)
        b = chess.Board(None)
        b.set_piece_at(wk, chess.Piece(chess.KING, chess.WHITE))
        b.set_piece_at(wp, chess.Piece(piece, chess.WHITE))
        b.set_piece_at(bk, chess.Piece(chess.KING, chess.BLACK))
        b.turn = chess.WHITE
        if chess.square_distance(wk, bk) < 3 or not b.is_valid():
            continue
        t = TOPIC[topic]
        return Position(f"{topic}-random", topic, f"{t.name}, random", b.fen(), chess.WHITE, "win", t.intro)


# ------------------------------------------------------------------ tablebase

RANK = {"loss": 0, "draw": 1, "win": 2}

# categories from the point of view of the side to move -> practical result for that side
_SIDE = {
    "win": "win", "syzygy-win": "win", "maybe-win": "win",
    "cursed-win": "draw", "draw": "draw", "blessed-loss": "draw",
    "maybe-loss": "loss", "syzygy-loss": "loss", "loss": "loss",
}
_FLIP = {"win": "loss", "draw": "draw", "loss": "win"}


@dataclass
class MoveInfo:
    move: chess.Move
    san: str
    result: str | None   # for the side making the move
    dtm: int | None      # plies to mate after the move, when known


@dataclass
class Probe:
    result: str | None     # for the side to move: 'win' | 'draw' | 'loss' (None: unknown)
    best: chess.Move | None  # the best move for the side to move (longest resistance when losing)
    dtm: int | None        # plies to mate with best play, when known
    moves: list[MoveInfo] = None  # every legal move, best first

    def info(self, move: chess.Move) -> MoveInfo | None:
        return next((m for m in self.moves or [] if m.move == move), None)

    def keeping(self, goal: str) -> list[MoveInfo]:
        """The moves that keep at least `goal` for the side to move, best first."""
        return [m for m in self.moves or [] if m.result is not None and RANK[m.result] >= RANK[goal]]


_cache: dict[str, Probe] = {}


def probe(board: chess.Board) -> Probe:
    """Ask the Lichess tablebase about a position (up to 7 pieces). Raises OSError/ValueError when it can't."""
    key = board.fen()
    if key in _cache:
        return _cache[key]
    p = _probe(board)
    if len(_cache) > 2000:
        _cache.clear()
    _cache[key] = p
    return p


def _probe(board: chess.Board) -> Probe:
    url = TABLEBASE + "?" + urllib.parse.urlencode({"fen": board.fen()})
    try:
        raw = pgnio._get(url)
    except urllib.error.HTTPError as exc:
        if exc.code != 429:
            raise
        time.sleep(RETRY_AFTER_429)  # too many requests: Lichess asks for a pause
        raw = pgnio._get(url)
    data = json.loads(raw)
    result = _SIDE.get(data.get("category") or "")
    moves = []
    for m in data.get("moves") or []:
        try:
            mv = chess.Move.from_uci(m["uci"])
        except (KeyError, ValueError):
            continue
        if mv not in board.legal_moves:
            continue
        after = _SIDE.get(m.get("category") or "")  # for the opponent, who moves next
        d = m.get("dtm")
        moves.append(MoveInfo(mv, board.san(mv), _FLIP[after] if after else None,
                              abs(d) if isinstance(d, int) else None))
    dtm = data.get("dtm")
    return Probe(result, moves[0].move if moves else None, abs(dtm) if isinstance(dtm, int) else None, moves)


def slow_note(before: Probe, move: chess.Move, threshold: int = 4) -> str | None:
    """'Faster: Qc6 (then mate in 5 instead of 8).' when a winning move takes clearly longer than the best one.
    Counts your moves still to come after the move, like 'Still winning: mate in N'."""
    mine = before.info(move)
    best = before.moves[0] if before.moves else None
    if (mine is None or best is None or mine.result != "win" or best.result != "win"
            or mine.dtm is None or best.dtm is None or mine.move == best.move):
        return None
    if mine.dtm - best.dtm < threshold:
        return None
    return f"Faster: {best.san} (then mate in {(best.dtm + 1) // 2} instead of {(mine.dtm + 1) // 2})."


def slip_reason(before: chess.Board, move: chess.Move, player: chess.Color) -> str | None:
    """A plain-words reason why a move throws away the result, when there's an obvious one."""
    after = before.copy(stack=False)
    after.push(move)
    if after.is_stalemate():
        return "It's stalemate: the king has no move and isn't in check."
    for sq, piece in after.piece_map().items():
        if piece.color != player or piece.piece_type == chess.KING:
            continue
        if after.is_attacked_by(not player, sq) and not after.is_attacked_by(player, sq):
            name = chess.piece_name(piece.piece_type)
            return f"Your {name} on {chess.square_name(sq)} can be taken."
    if after.is_repetition(3):
        return "The same position for the third time: a draw."
    return None


def _listed(keeping: list[MoveInfo], limit: int = 3) -> str:
    """'Qc6 or Qd5 (and 2 more).' the moves that keep the result, or '' when there are none."""
    sans = [m.san for m in keeping[:limit]]
    if not sans:
        return ""
    more = len(keeping) - len(sans)
    listed = sans[0] if len(sans) == 1 else ", ".join(sans[:-1]) + " or " + sans[-1]
    return listed + (f" (and {more} more)" if more > 0 else "") + "."


def better_text(keeping: list[MoveInfo], limit: int = 3) -> str:
    listed = _listed(keeping, limit)
    return f"Better: {listed}" if listed else ""


def result_for(player: chess.Color, board: chess.Board, p: Probe) -> str | None:
    """The tablebase result for the player, from a probe of `board`."""
    if p.result is None:
        return None
    return p.result if board.turn == player else _FLIP[p.result]


def worse(result: str | None, goal: str) -> bool:
    return result is not None and RANK[result] < RANK[goal]


# ------------------------------------------------------------------ the end of an attempt

def outcome(board: chess.Board, pos: Position, player_moves: int, promoted: bool) -> tuple[str, str] | None:
    """('success'|'fail', why) when the attempt is over by the rules or by reaching the goal, else None.
    A slip (a move that changes the tablebase result) is judged by the caller, not here."""
    if board.is_checkmate():
        if board.turn != pos.player:
            return "success", "Checkmate."
        return "fail", "You were mated."
    if board.is_stalemate():
        return ("success", "Stalemate: a draw.") if pos.goal == "draw" else ("fail", "Stalemate: only a draw.")
    if board.is_insufficient_material():
        why = "Nothing left to mate with: a draw."
        return ("success", why) if pos.goal == "draw" else ("fail", why)
    if board.is_repetition(3):
        why = "The same position three times: a draw."
        return ("success", why) if pos.goal == "draw" else ("fail", why)
    if board.halfmove_clock >= 100:
        why = "50 moves without a capture or pawn move: a draw."
        return ("success", why) if pos.goal == "draw" else ("fail", why)
    if pos.goal == "win" and pos.until == "promotion" and promoted:
        return "success", "The pawn is a queen and the win is safe."
    if pos.goal == "draw" and player_moves >= HOLD_MOVES:
        return "success", f"Held for {HOLD_MOVES} moves: the draw is safe."
    return None


def describe_pieces(board: chess.Board) -> str:
    """'White Kd3, Pd2 · Black Kd6': what to put on a real board."""
    order = [chess.KING, chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT, chess.PAWN]
    out = []
    for color, name in ((chess.WHITE, "White"), (chess.BLACK, "Black")):
        items = []
        for pt in order:
            for sq in sorted(board.pieces(pt, color)):
                items.append(f"{chess.piece_symbol(pt).upper()}{chess.square_name(sq)}")
        out.append(f"{name} {', '.join(items)}")
    return " · ".join(out)


# ------------------------------------------------------------------ words (the Endgames tab and the phone share them)

def prompt_text(pos: Position) -> Spans:
    who = "White" if pos.player == chess.WHITE else "Black"
    if pos.goal == "win":
        goal = "mate the lone king" if pos.until == "mate" else "queen the pawn safely"
    else:
        goal = f"hold the draw ({HOLD_MOVES} moves)"
    return [["b", f"You play {who}: {goal}."]]


def lesson_spans(pos: Position) -> Spans:
    """The position's name, then its lesson unless the topic's text already says it (random positions)."""
    out: Spans = [["b", f"{pos.name}."]]
    if pos.lesson != TOPIC[pos.topic].intro:
        out.append(["", f" {pos.lesson}"])
    return out


def setup_text(board: chess.Board) -> Spans:
    side = "White" if board.turn == chess.WHITE else "Black"
    return [["muted", f"Pieces: {describe_pieces(board)}. {side} to move."]]


def best_play_spans(best: int) -> Spans:
    return [["muted", f"With best play: mate in {best}."]]


def still_spans(res: str | None, p: Probe, pos: Position, player_moves: int) -> Spans:
    """What the tablebase says after a move that kept the result; [] when there's nothing to say."""
    if res == "win":
        if pos.until == "mate" and p.dtm:
            return [["good", "Still winning"], ["", f": mate in {(p.dtm + 1) // 2} with best play."]]
        return [["good", "Still winning."]]
    if res == "draw":
        return [["good", "Still a draw."], ["", f" Move {player_moves} of {HOLD_MOVES}."]]
    return []


def slip_spans(san: str, goal: str, reason: str | None, res: str | None) -> Spans:
    """'Qe6 gives away the win. <reason> With best play it's now only a draw.' Pass res=None when a rule ended the game."""
    lost = "the win" if goal == "win" else "the draw"
    out: Spans = [["serious b", f"{san} gives away {lost}."]]
    if reason:
        out.append(["", f" {reason}"])
    if res is not None:
        out.append(["", f" With best play it's now {'only a draw' if res == 'draw' else 'lost'}."])
    return out


def looking_up_spans() -> Spans:
    return [["", " Looking up the better moves…"]]


def no_lookup_spans() -> Spans:
    return [["", " Take it back and find a better move."]]


def better_spans(keeping: list[MoveInfo]) -> Spans:
    """After a slip: the moves that would have kept the result, then how to see them on the board."""
    better = better_text(keeping)
    head: Spans = [["", "\n"], ["b", better], ["", " "]] if better else [["", " "]]
    return head + [["", "Take it back to see them on the board."]]


def takeback_played_spans() -> Spans:
    return [["", "Taken back. Your move. (A takeback means this attempt isn't clean.)"]]


def takeback_slip_spans(keeping: list[MoveInfo], goal: str) -> Spans:
    if not keeping:
        return [["", "Taken back. Your move."]]
    keep = "win" if goal == "win" else "draw"
    return [["", f"Taken back. The green arrows show moves that keep the {keep}: {_listed(keeping)}"]]


def playon_spans() -> Spans:
    return [["", "Playing on. This attempt can still succeed, but not cleanly."]]


def hint_spans(san: str) -> Spans:
    return [["", "Hint: "], ["b", san], ["", ". (This attempt no longer counts as clean.)"]]


def no_hint_spans(err: object) -> Spans:
    return [["", f"No hint available: {err}"]]


def offline_spans() -> Spans:
    return [["warning", "The Lichess tablebase can't be reached."],
            ["", " Stockfish plays the other side; only the end of the game is judged."]]


def no_opponent_spans(err: object) -> Spans:
    return [["critical", f"No opponent: {err}"], ["", " (no tablebase connection and no engine, see Settings)."]]


def again_label(pos: Position) -> str:
    return "New position" if TOPIC[pos.topic].random else "Again"


def session_text(attempts: int, solved: int) -> str:
    return f"This session: {solved} of {attempts} solved" if attempts else "This session: nothing yet"


def finish_spans(pos: Position, success: bool, clean: bool, why: str, moves: int, best: int | None, slips: int,
                 streak: int | None, ticked: str | None, mastered: bool) -> Spans:
    """The end of an attempt. streak: clean successes in a row (random topics only, else None). ticked: the milestone
    just reached, if any."""
    name = TOPIC[pos.topic].name
    if success:
        head: list[str] = ["good b", "Solved cleanly." if clean else "Solved, but not cleanly."]
    else:
        head = ["serious b", "Not this time."]
    out: Spans = [head, ["", f" {why}"]]
    if success and pos.until == "mate" and pos.goal == "win":
        out.append(["", f" You needed {moves} move{'s' if moves != 1 else ''}"
                        + (f" (best possible: {best})." if best else ".")])
    if slips:
        out.append(["", f" Slips: {slips}."])
    if streak is not None:
        out.append(["", "\n"])
        out.append(["muted", f"{name}: {min(streak, MASTERY)} of {MASTERY} clean in a row."])
    if ticked:
        out += [["", "\n"], ["good b", "Milestone reached:"], ["good", f" {ticked}"]]
    elif mastered:
        out += [["", "\n"], ["good", f"{name} is mastered."]]
    return out


def tried_today(con: sqlite3.Connection, topic: str) -> bool:
    """Has the topic been tried today? (Its method is open before the first attempt of the day.)"""
    init(con)
    return con.execute("SELECT 1 FROM endgame_attempts WHERE topic=? AND date=? LIMIT 1",
                       (topic, db.today())).fetchone() is not None


# ------------------------------------------------------------------ records

def record(con: sqlite3.Connection, pos: Position, fen: str, success: bool, clean: bool, moves: int,
           best: int | None, note: str) -> None:
    import datetime as dt
    init(con)
    con.execute("""INSERT INTO endgame_attempts(date, time, topic, position, fen, success, clean, moves, best, note)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (db.today(), dt.datetime.now().strftime("%H:%M"), pos.topic, pos.id, fen, int(success),
                 int(clean), moves, best, note))
    con.commit()


def streak(con: sqlite3.Connection, topic: str) -> int:
    """Clean successes in a row, most recent first."""
    init(con)
    n = 0
    for r in con.execute("SELECT success, clean FROM endgame_attempts WHERE topic=? ORDER BY id DESC", (topic,)):
        if not (r["success"] and r["clean"]):
            break
        n += 1
    return n


def solved_cleanly(con: sqlite3.Connection, topic: str) -> set[str]:
    init(con)
    return {r[0] for r in con.execute(
        "SELECT DISTINCT position FROM endgame_attempts WHERE topic=? AND success=1 AND clean=1", (topic,))}


def mastered(con: sqlite3.Connection, topic: str) -> bool:
    if TOPIC[topic].random:
        return streak(con, topic) >= MASTERY
    return solved_cleanly(con, topic) >= {p.id for p in positions(topic)}


def progress_text(con: sqlite3.Connection, topic: str) -> str:
    init(con)
    tries = con.execute("SELECT COUNT(*) FROM endgame_attempts WHERE topic=?", (topic,)).fetchone()[0]
    if TOPIC[topic].random:
        s = streak(con, topic)
        state = "mastered" if s >= MASTERY else f"{s} of {MASTERY} clean in a row"
    else:
        done, total = len(solved_cleanly(con, topic)), len(positions(topic))
        state = "mastered" if done >= total else f"{done} of {total} positions solved cleanly"
    return f"{state} · {tries} attempt{'s' if tries != 1 else ''}"


def next_topic(con: sqlite3.Connection) -> str:
    """The first topic in the plan's order that isn't mastered yet (the last one when all are)."""
    for t in TOPICS:
        if not mastered(con, t.id):
            return t.id
    return TOPICS[-1].id


def tick_milestone(con: sqlite3.Connection, topic: str) -> str | None:
    """Mark the topic's milestone done once it's mastered. Returns its title when it was ticked now."""
    title = TOPIC[topic].milestone
    if not title or not mastered(con, topic):
        return None
    row = con.execute("SELECT id, done FROM milestones WHERE title=?", (title,)).fetchone()
    if row is None or row["done"]:
        return None
    con.execute("UPDATE milestones SET done=1, done_date=? WHERE id=?", (db.today(), row["id"]))
    con.commit()
    return title


def is_endgame_task(task) -> bool:
    return task["area"] == "Endgame"


def finish_session(con: sqlite3.Connection, attempts: int, successes: int, elapsed_min: float) -> str:
    """Log a session: tick off today's Endgame task, or log the minutes it took. Returns a sentence."""
    if not attempts:
        return ""
    import datetime as dt
    today = db.today()
    note = f"{attempts} endgame{'s' if attempts != 1 else ''}, {successes} solved"
    task = con.execute("SELECT * FROM plan_tasks WHERE weekday=? AND area='Endgame' ORDER BY sort",
                       (dt.date.today().weekday(),)).fetchone()
    if task is not None:
        ticked = con.execute("SELECT 1 FROM training_log WHERE date=? AND plan_task=?", (today, task["id"])).fetchone()
        if not ticked:
            con.execute("INSERT INTO training_log(date, area, minutes, task, note, plan_task) VALUES (?,?,?,?,?,?)",
                        (today, task["area"], task["minutes"], task["title"], note, task["id"]))
            con.commit()
            return f"'{task['title']}' is ticked off on Today."
    minutes = max(1, round(elapsed_min))
    con.execute("INSERT INTO training_log(date, area, minutes, task, note) VALUES (?,?,?,?,?)",
                (today, "Endgame", minutes, "Endgames tab", note))
    con.commit()
    return f"{minutes} min of endgames logged for today."
