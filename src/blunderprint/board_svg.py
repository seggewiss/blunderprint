"""The board as the desktop draws it (python-chess SVG in Blunderprint's colours), for the Qt board widget and the phone.
No Qt here."""
from __future__ import annotations

from dataclasses import dataclass

import chess
import chess.svg

# python-chess 2 draws any object with tail/head/color; colours are looked up as "arrow <name>".
BEST_ARROW = "green"
PLAYED_ARROW = "red"
INFO_ARROW = "blue"
SOUND_ARROW = "yellow"  # a move that gives nothing away but isn't the best

COLORS = {
    "square light": "#f0d9b5",
    "square dark": "#b58863",
    "square light lastmove": "#cdd26a",
    "square dark lastmove": "#aaa23b",
    "arrow green": "#0aac23d0",
    "arrow red": "#dc3c3dc0",
    "arrow blue": "#338cedb0",
    "arrow yellow": "#e0a020c8",
}
SELECTED_FILL = "#338ced90"  # the square of the piece you picked up
TARGET_FILL = "#338ced45"    # the squares it can go to


@dataclass(frozen=True)
class Arrow:
    tail: int
    head: int
    color: str = INFO_ARROW


def svg(board: chess.Board, orientation: chess.Color = chess.WHITE, lastmove: chess.Move | None = None,
        arrows=(), fill: dict[int, str] | None = None) -> str:
    """The board as SVG: coordinates inside the squares, so the board fills the picture edge to edge."""
    check = board.king(board.turn) if board.is_check() else None
    return chess.svg.board(board, orientation=orientation, lastmove=lastmove, check=check, arrows=list(arrows),
                           fill=dict(fill or {}), coordinates="inside", colors=COLORS)


def move_arrows(played: chess.Move | None, best: chess.Move | None, played_color: str) -> list[Arrow]:
    """Your move's arrow in `played_color`, then the move's in green on top; just the green one when they're the same."""
    out: list[Arrow] = []
    if played is not None and played != best:
        out.append(Arrow(played.from_square, played.to_square, played_color))
    if best is not None:
        out.append(Arrow(best.from_square, best.to_square, BEST_ARROW))
    return out
