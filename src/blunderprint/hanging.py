"""What's hanging?: a position from your own game, and every piece on it that can simply be taken, yours and theirs (the
phone's Train). Worked out from the board alone: no engine. No Qt here.

A piece can simply be taken when capturing it wins material once every exchange on its square is played out: it's
undefended, or attacked by something cheaper, or attacked more often than it's defended. Only legal captures count, so a
pinned piece neither takes nor defends."""
from __future__ import annotations

import dataclasses
import random
import sqlite3

import chess

from . import own, stats
from .analysis import NAME, VAL

FROM_PLY = 8       # not the first moves: nothing hangs there yet
NOTHING = 0.2      # about this share of the positions has nothing hanging…
AGAIN = 0.25       # …and this share is one you missed on an earlier day
APART = 4          # moves (plies) between two positions of the same game
LOOK_AT = 40       # positions looked at to find the kind that's wanted

UNDEFENDED = "undefended"
CANT_TAKE_BACK = "its defender can't take back"
OUTNUMBERED = "attacked more often than it's defended"


def _captures(board: chess.Board, square: chess.Square) -> list[chess.Move]:
    """The legal captures on a square, the cheapest attacker first (the king last)."""
    moves = [m for m in board.generate_legal_captures(to_mask=chess.BB_SQUARES[square]) if m.promotion in (None, chess.QUEEN)]
    return sorted(moves, key=lambda m: _worth(board, m.from_square) or 100)


def _worth(board: chess.Board, square: chess.Square) -> int:
    return VAL[board.piece_type_at(square) or chess.KING]


def _gain(board: chess.Board, square: chess.Square) -> int:
    """What the side to move wins on this square at best, in pawns; it may also leave it alone (0)."""
    captures = _captures(board, square)
    return max(0, _taking(board, captures[0])) if captures else 0


def _taking(board: chess.Board, move: chess.Move) -> int:
    after = board.copy(stack=False)
    after.push(move)
    promoted = VAL[chess.QUEEN] - VAL[chess.PAWN] if move.promotion else 0
    return _worth(board, move.to_square) + promoted - _gain(after, move.to_square)


def takeable(board: chess.Board, color: chess.Color) -> dict[chess.Square, str]:
    """This side's pieces (pawns too, not the king) that can simply be taken, with the reason."""
    b = board.copy(stack=False)
    b.turn = not color
    b.ep_square = None
    out: dict[chess.Square, str] = {}
    for square in chess.scan_forward(b.occupied_co[color]):
        if b.piece_type_at(square) == chess.KING:
            continue
        captures = _captures(b, square)
        if not captures or _taking(b, captures[0]) <= 0:
            continue
        first = captures[0]
        after = b.copy(stack=False)
        after.push(first)
        attacker = b.piece_type_at(first.from_square) or chess.PAWN
        if not _captures(after, square):
            out[square] = CANT_TAKE_BACK if b.attackers(color, square) else UNDEFENDED
        elif _worth(b, first.from_square) < _worth(b, square):
            out[square] = f"attacked by a {NAME[attacker]}"
        else:
            out[square] = OUTNUMBERED
    return out


def answer(board: chess.Board) -> dict[chess.Square, str]:
    """Every piece that can simply be taken, both sides'."""
    return {**takeable(board, chess.WHITE), **takeable(board, chess.BLACK)}


@dataclasses.dataclass(frozen=True)
class Position:
    """A position of your own game, with you to move."""
    game: sqlite3.Row
    ply: int
    fen: str
    last: str | None  # the opponent's move that led there (uci)


def positions(con: sqlite3.Connection) -> list[Position]:
    """The positions you had to move in, in your analysed games that count. Not when you're in check: then most captures
    aren't yours to make."""
    out = []
    for g in stats.user_games(con, analyzed_only=True):
        before = None
        for r in con.execute("SELECT ply, color, uci, fen_before FROM moves WHERE game_id=? ORDER BY ply", (g["id"],)):
            if r["color"] == g["user_color"] and r["fen_before"] and r["ply"] >= FROM_PLY:
                out.append(Position(g, r["ply"], r["fen_before"], before))
            before = r["uci"]
    return out


def pick(con: sqlite3.Connection, rng: random.Random, today: str, last_game: str = "") -> Position | None:
    """The next position: one you missed on an earlier day, now and then; else one that's new, mostly with something
    hanging; else any. None when there's no analysed game."""
    everything = positions(con)
    if not everything:
        return None
    seen: dict[tuple[str, int], sqlite3.Row] = {(r["game_hash"], r["ply"]): r for r in own.attempts(con, own.HANGING)}
    by_key = {(p.game["hash"], p.ply): p for p in everything}
    missed = [by_key[k] for k, r in seen.items() if not r["success"] and r["date"] < today and k in by_key]
    if missed and rng.random() < AGAIN:
        return rng.choice(missed)
    plies: dict[str, list[int]] = {}
    for game_hash, ply in seen:
        plies.setdefault(game_hash, []).append(ply)
    new = [p for p in everything if all(abs(p.ply - ply) >= APART for ply in plies.get(p.game["hash"], []))]
    pool = [p for p in new if p.game["hash"] != last_game] or new
    if not pool:
        pool = [p for p in everything if p.game["hash"] != last_game] or everything
    sample = rng.sample(pool, min(LOOK_AT, len(pool)))
    wanted = rng.random() >= NOTHING
    fits = [p for p in sample if not chess.Board(p.fen).is_check()] or sample
    return next((p for p in fits if bool(answer(chess.Board(p.fen))) == wanted), fits[0])


@dataclasses.dataclass(frozen=True)
class Result:
    """Your taps against the answer. reasons: why each piece hangs."""
    found: list[chess.Square]
    missed: list[chess.Square]
    wrong: list[chess.Square]
    reasons: dict[chess.Square, str]

    @property
    def right(self) -> bool:
        return not self.missed and not self.wrong


def check(board: chess.Board, tapped: set[chess.Square]) -> Result:
    reasons = answer(board)
    return Result([s for s in reasons if s in tapped], [s for s in reasons if s not in tapped],
                  sorted(tapped - reasons.keys()), reasons)


def score(con: sqlite3.Connection) -> tuple[int, int]:
    """How many positions you answered so far, and how many of them right."""
    rows = own.attempts(con, own.HANGING)
    return len(rows), sum(bool(r["success"]) for r in rows)
