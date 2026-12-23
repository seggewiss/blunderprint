"""The games where you stood clearly winning or lost, from the stored evaluations: how often you won the won ones and saved
the lost ones (the phone's Progress), and the winning positions to play out again (playout.py). No engine runs for this
and nothing is stored. No Qt here.

Clearly winning is +3 or better for you by Stockfish, lost is -3 or worse. A position is named by how many moves came
before it, so position i is the one move i (a moves row's ply) was played from; the last one is the end of the game."""
from __future__ import annotations

import dataclasses
import sqlite3

import chess

CLEAR = 300   # centipawns
STAY = 4      # positions in a row that have to be winning before one of them is played out: no one-move chances

WINNING, LOST = "winning", "lost"


@dataclasses.dataclass(frozen=True)
class Swing:
    """One game in which you stood winning, or lost."""
    game: sqlite3.Row
    last: int    # the last such position
    moves: int   # how many moves the game has
    best: int    # your best score in it (your worst, for a lost one), in centipawns

    @property
    def to_the_end(self) -> bool:
        """The final position still stood like that: you lost on time, resigned, or the game was over."""
        return self.last >= self.moves


def scores(con: sqlite3.Connection, g: sqlite3.Row) -> list[int]:
    """The score of every position of an analysed game from your side; [] when a score is missing."""
    rows = con.execute("SELECT eval_before, eval_after FROM moves WHERE game_id=? ORDER BY ply", (g["id"],)).fetchall()
    if not rows or not g["user_color"]:
        return []
    out = [r["eval_before"] for r in rows] + [rows[-1]["eval_after"]]
    if any(s is None for s in out):
        return []
    sign = 1 if g["user_color"] == "white" else -1
    return [sign * s for s in out]


def find(con: sqlite3.Connection, games: list[sqlite3.Row], kind: str) -> list[Swing]:
    """The finished games among these in which you stood winning (or lost), in the order given."""
    sign = 1 if kind == WINNING else -1
    out = []
    for g in games:
        if not g["user_result"]:
            continue
        own = scores(con, g)
        at = [i for i, s in enumerate(own) if sign * s >= CLEAR]
        if at:
            out.append(Swing(g, at[-1], len(own) - 1, sign * max(sign * own[i] for i in at)))
    return out


def kept(kind: str, g: sqlite3.Row) -> bool:
    """You won the won game, or saved the lost one (a win or a draw)."""
    return g["user_result"] == "win" or (kind == LOST and g["user_result"] == "draw")


def to_play(con: sqlite3.Connection, g: sqlite3.Row) -> tuple[int, str, int] | None:
    """The position to play out from a game you were winning (its ply, FEN and your score): your move, in the longest
    stretch in which you stayed winning, once you had been winning for a move. None when you were only winning for a
    moment (then the position asks for one hard move, not for winning a won game)."""
    own = scores(con, g)
    runs: list[list[int]] = []
    for i, s in enumerate(own):
        if s < CLEAR:
            continue
        if runs and runs[-1][-1] == i - 1:
            runs[-1].append(i)
        else:
            runs.append([i])
    longest = max(runs, key=len, default=[])
    if len(longest) < STAY:
        return None
    rows = con.execute("SELECT ply, color, fen_before FROM moves WHERE game_id=? AND ply>=? AND ply<=? ORDER BY ply",
                       (g["id"], longest[2], longest[-1])).fetchall()
    for r in rows:
        if r["color"] == g["user_color"] and r["fen_before"] and not chess.Board(r["fen_before"]).is_game_over():
            return r["ply"], r["fen_before"], own[r["ply"]]
    return None
