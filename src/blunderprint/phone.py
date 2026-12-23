"""What the phone's training screens share (mobile_train, mobile_puzzles, mobile_endgames): JSON answers, Stockfish on
the phone, the board as the screens get it, and styled text. No Qt here."""
from __future__ import annotations

import functools
import json
from collections.abc import Callable, Iterable

import chess
import chess.engine

from . import analysis, board_svg

_engine_path: str | None = None  # the app's Stockfish (libstockfish.so in the app's native library folder)
_engine: chess.engine.SimpleEngine | None = None

# Styled text: a list of [style, text] pairs. Styles are space-separated words: "b" (bold), and one colour of
# "good", "warning", "serious", "critical", "muted" or "accent". The desktop turns the same pairs into HTML (spans_html).
Spans = list[list[str]]


def answer[**P](fn: Callable[P, dict]) -> Callable[P, str]:
    """A function's dict as JSON; a failure as {"error": "error", "text": …} instead of an exception."""
    @functools.wraps(fn)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> str:
        try:
            return json.dumps(fn(*args, **kwargs), ensure_ascii=False)
        except Exception as exc:
            return json.dumps({"error": "error", "text": f"Something went wrong: {exc}", "message": str(exc)},
                              ensure_ascii=False)
    return wrapper


# ------------------------------------------------------------------ Stockfish

def use_engine(path: str | None) -> None:
    """The phone's Stockfish, set once at start (mobile.start)."""
    global _engine_path
    _engine_path = path or None


def engine_path() -> str | None:
    """The phone's Stockfish, or one found on this computer (tests, the desktop)."""
    return _engine_path or analysis.find_engine()


def engine() -> chess.engine.SimpleEngine:
    """Stockfish, started on first use and kept. Raises RuntimeError when the phone has none."""
    global _engine
    if _engine is None:
        path = engine_path()
        if not path:
            raise RuntimeError("No chess engine found.")
        _engine = analysis.open_engine(path)
    return _engine


def close_engine() -> None:
    global _engine
    if _engine is not None:
        try:
            _engine.quit()
        except (chess.engine.EngineError, OSError):
            pass
        _engine = None


# ------------------------------------------------------------------ the board

def board_view(board: chess.Board, orientation: chess.Color, lastmove: chess.Move | None = None, arrows=(),
               interactive: bool = False, ask_promotion: bool = True, fill: dict[int, str] | None = None) -> dict:
    """The board for a phone screen: the desktop's picture, and the moves you may make on it (none when it isn't
    your turn). The phone draws the selection and the targets itself, in board_svg's fill colours."""
    return {
        "svg": board_svg.svg(board, orientation, lastmove, arrows, fill),
        "fen": board.fen(),
        "flip": orientation == chess.BLACK,
        "legal": [m.uci() for m in board.legal_moves] if interactive else [],
        "promotion": "ask" if ask_promotion else "queen",
    }


def turn_view(board: chess.Board, last: str | None, waiting: bool = False) -> dict:
    """The turn line (ui/turn_line.py): 'Black to play' and the last move, or 'Black moves first…' while a puzzle's
    first move is still to come."""
    side = "White" if board.turn == chess.WHITE else "Black"
    if waiting:  # the board waits for the opponent's first move: it's the opponent's turn
        return {"color": side.lower(), "text": f"{side} moves first…", "last": None}
    return {"color": side.lower(), "text": f"{side} to play", "last": last}


def spans(*parts: tuple[str, str] | list[str] | str) -> Spans:
    """Styled text from parts: a plain string, or (style, text)."""
    out: Spans = []
    for p in parts:
        if isinstance(p, str):
            if p:
                out.append(["", p])
        elif p[1]:
            out.append([p[0], p[1]])
    return out


def plain(s: Iterable[list[str]]) -> str:
    """The words of styled text, for tests and logs."""
    return "".join(t for _style, t in s)
