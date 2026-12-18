"""Engine analysis: evaluate every position, judge every move, explain the mistakes.

Judgement follows Lichess: a move is judged by how much it drops the mover's winning
chances (win %, from the engine's centipawn score). 5+ points = inaccuracy,
10+ = mistake, 15+ = blunder. The category is decided from what the engine's lines
do to the material balance in the next few moves, plus the game phase and the clock.
"""
from __future__ import annotations

import io
import math
import os
import shutil
import sqlite3
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import chess
import chess.engine
import chess.pgn

from . import db
from .pgnio import base_and_inc

MATE = 10000
VAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}
NAME = {chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop",
        chess.ROOK: "rook", chess.QUEEN: "queen", chess.KING: "king"}

INACCURACY, MISTAKE, BLUNDER = 5.0, 10.0, 15.0


# ------------------------------------------------------------------ engine

def find_engine(configured: str = "") -> str | None:
    candidates: list[Path] = []
    if configured:
        candidates.append(Path(configured))
    pattern = "*.exe" if os.name == "nt" else "*"
    for folder in db.engine_dirs():
        if folder.is_dir():
            found_here = [p for p in sorted(folder.glob(pattern)) if p.is_file() and os.access(p, os.X_OK)]
            candidates += [p for p in found_here if p.name.lower().startswith("stockfish")] + found_here
    found = shutil.which("stockfish")
    if found:
        candidates.append(Path(found))
    for c in candidates:
        if c.is_file():
            return str(c)
    return None


def open_engine(path: str, threads: int | None = None) -> chess.engine.SimpleEngine:
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    engine = chess.engine.SimpleEngine.popen_uci(path, **kwargs)
    if not threads:
        threads = max(1, min(4, (os.cpu_count() or 2) - 2))
    opts = {}
    if "Threads" in engine.options:
        opts["Threads"] = threads
    if "Hash" in engine.options:
        opts["Hash"] = 128
    if opts:
        engine.configure(opts)
    return engine


def limit_from_settings(con: sqlite3.Connection | None = None) -> chess.engine.Limit:
    try:
        depth = int(db.get("depth", con))
    except ValueError:
        depth = 16
    try:
        movetime = float(db.get("movetime", con))
    except ValueError:
        movetime = 1.0
    return chess.engine.Limit(depth=depth, time=movetime)


# ------------------------------------------------------------------ maths

def win_pct(cp: int) -> float:
    """Winning chances 0..100 for the side the score is from."""
    if cp >= MATE - 1000:
        return 100.0
    if cp <= -(MATE - 1000):
        return 0.0
    c = max(-1000, min(1000, cp))
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * c)) - 1)


def move_accuracy(drop: float) -> float:
    return max(0.0, min(100.0, 103.1668 * math.exp(-0.04354 * drop) - 3.1669))


def judgement_for(drop: float) -> str:
    if drop >= BLUNDER:
        return "blunder"
    if drop >= MISTAKE:
        return "mistake"
    if drop >= INACCURACY:
        return "inaccuracy"
    return ""


def pov(cp_white: int, color: chess.Color) -> int:
    return cp_white if color == chess.WHITE else -cp_white


# Categories whose move gives something away by itself: never "only let the chance go"
LOSES_SOMETHING = {"Hung a piece", "Allowed a tactic", "Allowed mate"}


ABOUT_EQUAL = (42.0, 58.0)  # win %: 'about equal' (explain.STANDINGS), about -0.9 to +0.9


def only_missed(cp_after: int, before_cp: int, prev_cp: int | None = None) -> bool:
    """Whether a move that misses the chance is no mistake in itself: it keeps what the player had before the chance
    came, that is before the opponent's last move (or before this move, if that was worse). Scores from the mover's
    view. It keeps it when it loses less than a mistake's worth of winning chances (10 %) against that, or when it
    was about equal then and still is: 9.Na4 at -0.2 after Black's 8...Ne7 blunder (+8.2), when it was +0.8 before
    it, only let the chance go. 13.Qa3 from +0.1 to -1.2 is a mistake in itself, and so is allowing mate."""
    ref = before_cp if prev_cp is None else min(before_cp, prev_cp)
    if cp_after <= -(MATE - 1000) < ref:
        return False
    low, high = ABOUT_EQUAL
    after, had = win_pct(cp_after), win_pct(ref)
    return after > had - MISTAKE or (had < high and after >= low)


def let_go(category: str | None, color: chess.Color, eval_before: int | None, eval_after: int | None,
           prev_eval: int | None = None) -> bool:
    """Whether a game move judged a mistake against the best move only let the chance go (only_missed). Scores from
    White's view, as the moves table stores them; prev_eval is the score before the opponent's last move."""
    if category in LOSES_SOMETHING or eval_before is None or eval_after is None:
        return False
    return only_missed(pov(eval_after, color), pov(eval_before, color),
                       None if prev_eval is None else pov(prev_eval, color))


def clip(cp: int) -> int:
    return max(-1000, min(1000, cp))


def balance(board: chess.Board, color: chess.Color) -> int:
    total = 0
    for piece in board.piece_map().values():
        total += VAL[piece.piece_type] if piece.color == color else -VAL[piece.piece_type]
    return total


def material_swing(board: chess.Board, line: list[chess.Move], color: chess.Color,
                   min_plies: int = 4, max_plies: int = 8) -> int:
    """Material change for `color` along `line`: at least min_plies, then until captures stop."""
    b = board.copy(stack=False)
    start = balance(b, color)
    played, last_capture = 0, False
    for move in line[:max_plies]:
        if played >= min_plies and not last_capture:
            break
        if not b.is_legal(move):
            break
        last_capture = b.is_capture(move)
        b.push(move)
        played += 1
    return balance(b, color) - start


def phase_of(board: chess.Board, ply: int) -> str:
    pieces = sum(1 for p in board.piece_map().values() if p.piece_type not in (chess.PAWN, chess.KING))
    if pieces <= 6:
        return "endgame"
    if ply < 20:
        return "opening"
    return "middlegame"


# ------------------------------------------------------------------ classification

def classify(board: chess.Board, move: chess.Move, best_line: list[chess.Move], reply_line: list[chess.Move],
             cp_before: int, cp_after: int, phase: str, clock: float | None, base: int | None,
             win_before: float, win_after: float) -> tuple[str, list[str]]:
    """cp_before / cp_after are from the mover's point of view."""
    color = board.turn
    tags: list[str] = [phase]
    after = board.copy(stack=False)
    after.push(move)

    # Material outcome at two quiet horizons: the short one catches simple hanging pieces,
    # the long one catches "win a pawn now, the rook three moves later".
    played = [move] + reply_line
    played_swing = min(material_swing(board, played, color, 4, 10), material_swing(board, played, color, 8, 12))
    if best_line:
        best_swing = max(material_swing(board, best_line, color, 4, 10), material_swing(board, best_line, color, 8, 12))
    else:
        best_swing = played_swing
    lost_vs_best = best_swing - played_swing
    best_forcing = bool(best_line) and (board.is_capture(best_line[0]) or board.gives_check(best_line[0]))

    if cp_after <= -(MATE - 1000) and cp_before > -(MATE - 1000):
        category = "Allowed mate"
    elif cp_before >= MATE - 1000 and cp_after < MATE - 1000:
        category = "Missed mate"
    elif lost_vs_best >= 1 and played_swing < 0:
        reply = reply_line[0] if reply_line else None
        if reply is not None and after.is_capture(reply):
            square = reply.to_square
            victim = after.piece_at(square)
            victim_type = victim.piece_type if victim else chess.PAWN  # en passant
            attacker = after.piece_at(reply.from_square)
            defended = after.is_attacked_by(color, square)
            if not defended or (attacker and VAL[victim_type] > VAL[attacker.piece_type]):
                category = "Hung a piece"
                tags.append(NAME[victim_type])
            else:
                category = "Allowed a tactic"
        else:
            category = "Allowed a tactic"
    elif lost_vs_best >= 2 or (lost_vs_best >= 1 and best_forcing):
        category = "Missed tactic"
    elif phase == "opening":
        category = "Opening"
    elif phase == "endgame":
        category = "Endgame technique"
    else:
        category = "Positional"

    if win_before >= 85 and win_after <= 55:
        tags.append("threw away a win")
    if clock is not None and base and clock < max(20.0, 0.1 * base):
        tags.append(category)
        category = "Time trouble"
    return category, tags


# ------------------------------------------------------------------ game analysis

@dataclass
class GameAnalysis:
    rows: list[dict] = field(default_factory=list)
    accuracy: float | None = None
    acpl: float | None = None
    counts: dict = field(default_factory=lambda: {"inaccuracy": 0, "mistake": 0, "blunder": 0})


class Cancelled(Exception):
    pass


def evaluate(engine: chess.engine.SimpleEngine, board: chess.Board, limit: chess.engine.Limit) -> tuple[int, list[chess.Move]]:
    """(centipawns from White's view, principal variation)."""
    if board.is_checkmate():
        return (-MATE if board.turn == chess.WHITE else MATE), []
    if board.is_game_over(claim_draw=False):
        return 0, []
    info = engine.analyse(board, limit)
    score = info["score"].white().score(mate_score=MATE)
    return int(score), list(info.get("pv", []))


def cut_by_game_end(board: chess.Board, line: list[chess.Move]) -> bool:
    """Whether a short line is short because the game ends at its end (mate, stalemate)."""
    b = board.copy(stack=False)
    for move in line:
        if not b.is_legal(move):
            return False
        b.push(move)
    return b.is_game_over()


def search_moves(engine: chess.engine.SimpleEngine, board: chess.Board, moves: list[chess.Move],
                 limit: chess.engine.Limit) -> dict[chess.Move, tuple[int, list[chess.Move]]]:
    """Score (mover's view) and line (starting with the move) of each of these moves, from one search with a line
    per move, so they compare fairly: searched separately, the noise between two searches can decide a close call."""
    moves = list(dict.fromkeys(moves))
    out: dict[chess.Move, tuple[int, list[chess.Move]]] = {}
    for info in engine.analyse(board, limit, multipv=len(moves), root_moves=moves):
        pv = list(info.get("pv", []))
        if pv and "score" in info and pv[0] in moves:
            out[pv[0]] = (int(info["score"].pov(board.turn).score(mate_score=MATE)), pv)
    for move in moves:
        after = board.copy()
        after.push(move)
        # An engine that ignores searchmoves or skips a line, or a second line cut short when the time ran out (its
        # score is from an unfinished iteration too): search the position after the move
        if move not in out or (len(out[move][1]) < 4 and not cut_by_game_end(after, out[move][1][1:])):
            cp_white, pv = evaluate(engine, after, limit)
            out[move] = (pov(cp_white, board.turn), [move, *pv])
    return out


def analyse_game(engine: chess.engine.SimpleEngine, pgn: str, user_color: str | None,
                 time_control: str | None, limit: chess.engine.Limit,
                 progress=None, cancelled=None) -> GameAnalysis:
    game = chess.pgn.read_game(io.StringIO(pgn))
    board = game.board()
    boards = [board.copy()]
    moves, clocks = [], []
    for node in game.mainline():
        moves.append(node.move)
        clocks.append(node.clock())
        board.push(node.move)
        boards.append(board.copy())

    evals = []
    for i, b in enumerate(boards):
        if cancelled and cancelled():
            raise Cancelled()
        evals.append(evaluate(engine, b, limit))
        if progress:
            progress(i + 1, len(boards))

    base, _inc = base_and_inc(time_control)
    if time_control and time_control.startswith("1/"):
        base = None  # daily games: the clock means days, not time trouble
    me = None if user_color is None else (chess.WHITE if user_color == "white" else chess.BLACK)

    result = GameAnalysis()
    accs: list[float] = []
    losses: list[int] = []
    for i, move in enumerate(moves):
        b = boards[i]
        color = b.turn
        cp_w_before, best_line = evals[i]
        cp_w_after, reply_line = evals[i + 1]
        cpb, cpa = pov(cp_w_before, color), pov(cp_w_after, color)
        wb, wa = win_pct(cpb), win_pct(cpa)
        best = best_line[0] if best_line else None
        drop = 0.0 if move == best else max(0.0, wb - wa)
        judgement = judgement_for(drop)
        # A lost short mate counts even when the position stays winning (Lichess does the same).
        if not judgement and move != best and cpb >= MATE - 1000 and cpa < MATE - 1000 and MATE - cpb <= 5:
            judgement = "inaccuracy" if cpa > 999 else "mistake" if cpa > 700 else "blunder"
        phase = phase_of(b, i)
        category, tags = (None, [])
        if judgement:
            category, tags = classify(b, move, best_line, reply_line, cpb, cpa, phase, clocks[i], base, wb, wa)
        row = {
            "ply": i,
            "color": "white" if color == chess.WHITE else "black",
            "san": b.san(move),
            "uci": move.uci(),
            "fen_before": b.fen(),
            "eval_before": cp_w_before,
            "eval_after": cp_w_after,
            "win_before": round(wb, 2),
            "win_after": round(wa, 2),
            "best_uci": best.uci() if best else None,
            "best_san": b.san(best) if best else None,
            "best_line": b.variation_san(best_line[:8]) if best_line else "",
            "reply_line": boards[i + 1].variation_san(reply_line[:6]) if reply_line else "",
            "win_drop": round(drop, 2),
            "cp_loss": max(0, clip(cpb) - clip(cpa)),
            "accuracy": round(move_accuracy(drop), 2),
            "judgement": judgement,
            "clock": clocks[i],
            "phase": phase,
            "category": category,
            "tags": ",".join(tags),
        }
        result.rows.append(row)
        if me is not None and color == me:
            accs.append(row["accuracy"])
            losses.append(row["cp_loss"])
            if judgement:
                result.counts[judgement] += 1

    if accs:
        mean = sum(accs) / len(accs)
        harmonic = len(accs) / sum(1 / max(a, 10.0) for a in accs)
        result.accuracy = round((mean + harmonic) / 2, 1)
        result.acpl = round(sum(losses) / len(losses), 1)
    return result


MOVE_COLS = ["ply", "color", "san", "uci", "fen_before", "eval_before", "eval_after", "win_before",
             "win_after", "best_uci", "best_san", "best_line", "reply_line", "win_drop", "cp_loss",
             "accuracy", "judgement", "clock", "phase", "category", "tags"]


def save(con: sqlite3.Connection, game_id: int, analysis: GameAnalysis, depth: int | None) -> None:
    overrides = {r["ply"]: r["user_category"] for r in con.execute(
        "SELECT ply, user_category FROM moves WHERE game_id=? AND user_category IS NOT NULL", (game_id,))}
    con.execute("DELETE FROM moves WHERE game_id=?", (game_id,))
    for row in analysis.rows:
        con.execute(
            f"INSERT INTO moves(game_id, {', '.join(MOVE_COLS)}, user_category) VALUES (?, {', '.join('?' * len(MOVE_COLS))}, ?)",
            [game_id] + [row[c] for c in MOVE_COLS] + [overrides.get(row["ply"])],
        )
    con.execute(
        "UPDATE games SET analyzed=1, depth=?, accuracy=?, acpl=?, n_inacc=?, n_mistakes=?, n_blunders=? WHERE id=?",
        (depth, analysis.accuracy, analysis.acpl, analysis.counts["inaccuracy"],
         analysis.counts["mistake"], analysis.counts["blunder"], game_id),
    )
    user_color = con.execute("SELECT user_color FROM games WHERE id=?", (game_id,)).fetchone()[0]
    cards = [r["ply"] for r in analysis.rows
             if r["judgement"] in ("mistake", "blunder") and r["color"] == user_color]
    if cards:
        con.execute(f"DELETE FROM drill WHERE game_id=? AND ply NOT IN ({','.join('?' * len(cards))})",
                    [game_id] + cards)
    else:
        con.execute("DELETE FROM drill WHERE game_id=?", (game_id,))
    con.execute("DELETE FROM drill_human WHERE game_id=?", (game_id,))  # worked out again from the new analysis
    for ply in cards:
        con.execute("INSERT OR IGNORE INTO drill(game_id, ply, due) VALUES (?,?,?)", (game_id, ply, db.today()))
    con.commit()


def resummarize(con: sqlite3.Connection, game_id: int) -> None:
    """Recompute the per-game numbers and drill cards from stored moves (after the user's side changed)."""
    rows = [dict(r) for r in con.execute("SELECT * FROM moves WHERE game_id=? ORDER BY ply", (game_id,))]
    if not rows:
        return
    user_color = con.execute("SELECT user_color FROM games WHERE id=?", (game_id,)).fetchone()[0]
    result = GameAnalysis(rows=rows)
    mine = [r for r in rows if r["color"] == user_color]
    if mine:
        accs = [r["accuracy"] for r in mine]
        result.accuracy = round((sum(accs) / len(accs) + len(accs) / sum(1 / max(a, 10.0) for a in accs)) / 2, 1)
        result.acpl = round(sum(r["cp_loss"] for r in mine) / len(mine), 1)
        for r in mine:
            if r["judgement"]:
                result.counts[r["judgement"]] += 1
    depth = con.execute("SELECT depth FROM games WHERE id=?", (game_id,)).fetchone()[0]
    save(con, game_id, result, depth)


def analyse_and_store(con: sqlite3.Connection, engine: chess.engine.SimpleEngine, game_id: int,
                      limit: chess.engine.Limit, progress=None, cancelled=None) -> GameAnalysis:
    row = con.execute("SELECT pgn, user_color, time_control FROM games WHERE id=?", (game_id,)).fetchone()
    analysis = analyse_game(engine, row["pgn"], row["user_color"], row["time_control"], limit, progress, cancelled)
    save(con, game_id, analysis, limit.depth)
    return analysis


# ------------------------------------------------------------------ drill

ATTEMPT_LIMIT = chess.engine.Limit(depth=16, time=0.8)
THREAT_LIMIT = chess.engine.Limit(depth=14, time=0.4)  # what the opponent would play if it were their turn
SAME_AS_BEST = 2.0  # win % : below this the move is as good as the engine's, not just good enough

# The three outcomes of a drill try
SOLVED = "solved"           # the move, or one about as good that doesn't lose material the move keeps
SOUND = "sound"             # not the best, but it gives nothing away: no material, and no worse than before the chance
MISTAKE_OUTCOME = "mistake"  # it loses material, or leaves the position clearly worse than before the chance


@dataclass
class Attempt:
    """How a drill answer compares with the card's solution (the human-best move, or else the engine's best),
    both scored in the same search."""
    ok: bool                 # counts as solved: no mistake, blunder, missed mate or missed tactic
    drop: float              # winning chances lost against the solution (0..100)
    verdict: str             # "best" | "good" | "game move" | "mistake" | "missed mate" | "allowed mate" | "missed tactic"
    best_san: str = ""       # the solution
    best_line: str = ""      # the line after the solution, as SAN from the position, starting with it
    human: bool = False      # the solution is the human-best move (human.py), not Stockfish's first choice
    line: str = ""           # the line after the player's move (opponent's best answer first)
    cp_best: int = 0         # the mover's point of view
    cp_played: int = 0
    gained_best: int = 0     # material won along the engine's line, in pawns
    gained_played: int = 0   # material won along the player's line, in pawns
    why: str = ""            # in chess terms (explain.py): why the move fails, works, or why the solution is better
    hint: str = ""           # after a miss: a nudge toward the solution that doesn't give it away
    best_pv: list[chess.Move] = field(default_factory=list)    # from the position, starting with the solution
    played_pv: list[chess.Move] = field(default_factory=list)  # from the position, starting with the player's move
    outcome: str = MISTAKE_OUTCOME  # SOLVED, SOUND (gives nothing away, but lets the chance go) or MISTAKE_OUTCOME
    move_text: str = ""      # the solution's reason: its point, the threat it stops, or that it's a quiet move
    try_text: str = ""       # what the player's move costs, if anything (empty when solved)


def material_name(n: int) -> str:
    n = abs(n)
    if n >= 9:
        return "about a queen"
    if n >= 5:
        return "about a rook"
    if n >= 3:
        return "a piece"
    if n == 2:
        return "two pawns"
    return "a pawn"


def score_text(cp: int) -> str:
    # python-chess scores a mate in N moves (not plies) as MATE - N
    if cp >= MATE - 1000:
        return f"mate in {max(1, MATE - cp)}"
    if cp <= -(MATE - 1000):
        return f"getting mated in {max(1, MATE + cp)}"
    return f"{cp / 100:+.1f}"


def keeps_text(cp: int) -> str:
    """How the position stands after a move that counts, from the mover's point of view."""
    w = win_pct(cp)
    if w >= 80:
        return "It keeps a winning position."
    if w >= 60:
        return "It keeps your advantage."
    if w >= 40:
        return "It keeps the balance."
    return "It holds on as well as you can."


def threat(engine: chess.engine.SimpleEngine, board: chess.Board,
           limit: chess.engine.Limit = THREAT_LIMIT) -> tuple[chess.Board, list[chess.Move], int] | None:
    """What the side NOT to move would play if it were its turn: the board it plays from (numbered as it would be),
    its line, and its score from its own view. None in check, or without a line."""
    if board.is_check():
        return None
    b = board.copy(stack=False)
    b.turn = not b.turn
    b.ep_square = None
    if board.turn == chess.BLACK:  # Black was to move at move 14: White's threat would come at move 15
        b.fullmove_number += 1
    if b.is_check() or not b.is_valid():
        return None
    cp_white, pv = evaluate(engine, b, limit)
    return (b, pv, pov(cp_white, b.turn)) if pv else None


def outcome_of(board: chess.Board, a: Attempt, before_cp: int | None, prev_cp: int | None = None) -> str:
    """SOLVED, SOUND or MISTAKE_OUTCOME for a judged try (check_attempt). Material counts as the explanations count
    it (explain.counted: only when the score agrees). A try that loses material the solution keeps is never solved,
    even when the scores are close; one that loses none and keeps what the player had before the chance came
    (only_missed: before the opponent's last move, prev_cp) is sound."""
    from . import explain  # here: explain imports this module

    tried = explain.counted(board, a.played_pv, a.cp_played)[1] if a.played_pv else 0
    kept = explain.counted(board, a.best_pv, a.cp_best)[1] if a.best_pv else 0
    loses = tried < min(0, kept)
    if a.ok and not loses:
        return SOLVED
    if not loses and before_cp is not None and only_missed(a.cp_played, before_cp, prev_cp):
        return SOUND
    return MISTAKE_OUTCOME


def check_attempt(engine: chess.engine.SimpleEngine, fen: str, move: chess.Move, game_uci: str | None = None,
                  limit: chess.engine.Limit = ATTEMPT_LIMIT, target_uci: str | None = None,
                  before_cp: int | None = None, prev_cp: int | None = None) -> Attempt:
    """Judge a drill answer like a coach, not like a 3500 engine: any move that isn't a mistake (10+ % winning
    chances lost against the solution), doesn't miss a mate or a tactic, and isn't the game move counts (ok).

    The solution is target_uci, the card's human-best move (human.py), or else the engine's best move. It and the
    player's move are scored in one search, so search noise can't decide between them. before_cp: the position's
    score before the move (mover's view), so the reasons can say the position was already worse; prev_cp: the score
    before the opponent's last move, for the outcome (outcome_of). move_text says why the solution works, try_text
    what the player's move costs."""
    from . import explain  # here: explain imports this module

    board = chess.Board(fen)
    color = board.turn
    target = chess.Move.from_uci(target_uci) if target_uci else None
    if target is None or not board.is_legal(target):
        _cp, pv = evaluate(engine, board, limit)
        target = pv[0] if pv else None
    if target is None:  # no legal move: never a drill card
        return Attempt(ok=False, drop=0.0, verdict="mistake")
    scores = search_moves(engine, board, [target, move], limit)
    cp_best, best_pv = scores[target]
    cp_played, played_pv = scores[move]
    a = Attempt(ok=True, drop=0.0, verdict="best", best_san=board.san(target), best_line=board.variation_san(best_pv[:6]),
                human=target_uci is not None and target.uci() == target_uci, cp_best=cp_best, cp_played=cp_played,
                best_pv=best_pv, played_pv=played_pv)
    a.gained_best = max(material_swing(board, best_pv, color, 4, 10), material_swing(board, best_pv, color, 8, 12))
    after = board.copy(stack=False)
    after.push(move)
    a.line = after.variation_san(played_pv[1:7]) if len(played_pv) > 1 else ""
    a.gained_played = min(material_swing(board, played_pv, color, 4, 10), material_swing(board, played_pv, color, 8, 12))
    # Why the solution works; when it has no point of its own, the threat it stops (one more short search)
    stops = None
    if not explain.sentence(board, target, color):
        try:
            stops = threat(engine, board)
        except chess.engine.EngineError:
            stops = None
    a.move_text = explain.move_reason(board, best_pv, cp_best, before_cp, stops)
    if move == target and not (game_uci and move.uci() == game_uci):
        a.line, a.gained_played = a.best_line, a.gained_best
        a.why = explain.why_move(board, best_pv, cp_best, before_cp)
        a.outcome = SOLVED
        return a
    a.drop = max(0.0, win_pct(a.cp_best) - win_pct(a.cp_played))
    lost = a.gained_best - a.gained_played
    still_winning = win_pct(a.cp_played) >= 90  # missing extra material when already winning easily is fine
    if game_uci and move.uci() == game_uci:
        a.ok, a.verdict = False, "game move"
    elif a.cp_played <= -(MATE - 1000) < a.cp_best:
        a.ok, a.verdict = False, "allowed mate"
    elif a.cp_best >= MATE - 1000 and a.cp_played < MATE - 1000:  # a forced mate is never "good enough" to skip
        a.ok, a.verdict = False, "missed mate"
    elif a.drop >= MISTAKE:
        a.ok, a.verdict = False, "mistake"
    elif lost >= 2 and a.drop >= INACCURACY and not still_winning:
        a.ok, a.verdict = False, "missed tactic"
    else:
        a.verdict = "best" if a.drop < SAME_AS_BEST else "good"
    if not a.ok:
        a.why = explain.why_miss(board, move, played_pv, a.cp_played, before=before_cp)
        a.hint = explain.hint(board, best_pv, a.cp_best, played_pv, a.cp_played)
    elif a.verdict == "best":
        a.why = explain.why_move(board, played_pv, a.cp_played, before_cp)
    else:
        a.why = explain.why_better(board, best_pv, a.cp_best, played_pv, a.cp_played, before_cp)
    a.outcome = outcome_of(board, a, before_cp, prev_cp)
    a.try_text = explain.try_reason(board, played_pv, a.cp_played, a.outcome, before_cp,
                                    game_move=a.verdict == "game move", best=target)
    return a


def schedule(con: sqlite3.Connection, game_id: int, ply: int, success: bool) -> str:
    """Log an answer to an own-mistake card as Good or Again (srs.py); returns the day it comes back."""
    from . import srs
    return srs.review(con, "game", (game_id, ply), srs.GOOD if success else srs.AGAIN).due
