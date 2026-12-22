"""Setting up a book exercise on the DGT Pegasus (mobile_setup): the pieces are put on the board step by step, the board's
lights showing the squares of each step. The Pegasus feels where pieces stand, not which ones, so a step is done when
exactly its squares (and those of the steps before it) are filled. Once the position stands, the board is set to the
exercise (mobile_eboard), so the move on the board is detected like any other. The occupancy and the lights come from
mobile_eboard and eboard (the desktop's encoding). Every public function returns a JSON string (phone.answer). No Qt here.
"""
from __future__ import annotations

import dataclasses

import chess

from . import books, db, eboard, mobile_eboard, phone

TITLE = "Set up exercise {n}"
SUB = "{book} · page {page}"
NOTE = ("The Pegasus feels where pieces stand, not which ones. At the end, one look from the board to the screen is the "
        "only check.")
BUTTONS = [{"id": "all", "label": "Light all squares"}, {"id": "screen", "label": "Solve on screen"}]
CLEARED = "Board cleared"
CLEAR_TITLE = "Clear the board"
CLEAR_TEXT = "Take every piece off the board."
STEP_TEXT = "Step {i} of {k}. Put them on the lit squares; the next step starts by itself."
DONE = {"title": "The position stands.", "text": "Make your move on the board."}
NO_BOARD = {"title": "The Pegasus isn't connected",
            "text": "Turn it on, or set the position up by hand from the screen.",
            "buttons": [{"id": "connect", "label": "Connect"}, {"id": "screen", "label": "Set up by hand"}]}
WRONG_ONE_TITLE = "Something stands on {sq}, which stays empty"
WRONG_ONE_TEXT = "Take it off; {sq} is lit. The setup goes on by itself."
WRONG_MANY_TITLE = "Something stands on {sq}, which stay empty"
WRONG_MANY_TEXT = "Take them off; {sq} are lit. The setup goes on by itself."
ORDER = (chess.KING, chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT, chess.PAWN)  # the steps, after the clearing
KIND_WORDS = {chess.KING: ("king", "kings"), chess.QUEEN: ("queen", "queens"), chess.ROOK: ("rook", "rooks"),
              chess.BISHOP: ("bishop", "bishops"), chess.KNIGHT: ("knight", "knights"), chess.PAWN: ("pawn", "pawns")}
COLOUR_WORDS = {chess.WHITE: "White", chess.BLACK: "Black"}


@dataclasses.dataclass(frozen=True)
class _Step:
    """One step: its line in the steps list, its big words while it's current, and the squares it fills."""
    text: str
    title: str
    squares: frozenset[int]   # the squares of this step only; the clearing has none
    clear: bool = False       # the clearing: every piece comes off the board


@dataclasses.dataclass
class _Setup:
    """The exercise being set up: its words, its position and its steps."""
    title: str
    sub: str
    fen: str                  # the exercise's position, side to move included
    steps: list[_Step]
    show_all: bool = False    # "Light all squares" is on
    handed: bool = False      # the position stood once: the board is set to it


_setup: _Setup | None = None              # the exercise being set up; None: none
_leds_sent: frozenset[int] | None = None  # the lights as last sent (None: nothing sent yet)


# ------------------------------------------------------------------ the board (mobile_eboard's state)

def _connected() -> bool:
    return mobile_eboard._state == "connected"  # pyright: ignore[reportPrivateUsage]


def _occupied() -> set[int] | None:
    """The occupied squares the board reports, None until it has sent its position."""
    return mobile_eboard._tracker.occupied  # pyright: ignore[reportPrivateUsage]


# ------------------------------------------------------------------ the steps

def _join(items: list[str]) -> str:
    """'7', '7 and 11', '7, 9 and 11'."""
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _noun(kind: chess.PieceType, count: int) -> str:
    singular, plural = KIND_WORDS[kind]
    return singular if count == 1 else plural


def _squares(board: chess.Board, kind: chess.PieceType, colour: chess.Color) -> list[int]:
    return sorted(board.pieces(kind, colour))


def _steps(board: chess.Board, clear: bool) -> list[_Step]:
    """The steps for the position: the clearing (when asked for), the kings, then each kind of piece, white before black."""
    steps: list[_Step] = []
    if clear:
        steps.append(_Step(text=CLEARED, title=CLEAR_TITLE, squares=frozenset(), clear=True))
    kings = _squares(board, chess.KING, chess.WHITE) + _squares(board, chess.KING, chess.BLACK)
    if kings:
        names = [chess.square_name(sq) for sq in kings]
        noun = _noun(chess.KING, len(names)).capitalize()
        steps.append(_Step(text=f"{noun} {', '.join(names)}", title=f"{noun} on {_join(names)}",
                           squares=frozenset(kings)))
    for kind in ORDER[1:]:
        for colour in (chess.WHITE, chess.BLACK):
            squares = _squares(board, kind, colour)
            if not squares:
                continue
            names = [chess.square_name(sq) for sq in squares]
            noun = _noun(kind, len(names))
            who = COLOUR_WORDS[colour]
            steps.append(_Step(text=f"{who} {noun} {' '.join(names)}", title=f"{who} {noun} on {_join(names)}",
                               squares=frozenset(squares)))
    return steps


def _progress(steps: list[_Step], occupied: set[int]) -> int:
    """How many steps stand: up to the last step whose squares, with those of the steps before it, are exactly the
    occupied squares (0: none yet)."""
    done = 0
    filled: set[int] = set()
    for i, step in enumerate(steps):
        filled |= step.squares
        if filled == occupied:
            done = i + 1
    return done


def _wrong(extras: set[int]) -> dict:
    """The box for pieces on squares that must stay empty, naming them."""
    names = _join([chess.square_name(sq) for sq in sorted(extras)])
    if len(extras) == 1:
        return {"title": WRONG_ONE_TITLE.format(sq=names), "text": WRONG_ONE_TEXT.format(sq=names)}
    return {"title": WRONG_MANY_TITLE.format(sq=names), "text": WRONG_MANY_TEXT.format(sq=names)}


def _leds(lit: frozenset[int]) -> str:
    """The lights' command in hex, when they've changed since they were last sent; '' when nothing needs sending."""
    global _leds_sent
    if lit == _leds_sent:
        return ""
    _leds_sent = lit
    return eboard.leds_command(lit).hex()


def _need() -> _Setup:
    if _setup is None:
        raise ValueError("No exercise is being set up. Start with an exercise of a book.")
    return _setup


def _view(setup: _Setup) -> dict:
    """The setup as the phone shows it. When the position stands for the first time, the board is set to the exercise."""
    steps = setup.steps
    n = len(steps)
    connected = _connected()
    occupied: set[int] = (_occupied() or set()) if connected else set()
    full: frozenset[int] = frozenset(sq for step in steps for sq in step.squares)
    if setup.handed:
        done = n
    elif not connected or _occupied() is None:
        done = 0
    else:
        done = _progress(steps, occupied)
    finished = done == n
    if finished and not setup.handed:
        mobile_eboard.eboard_position(setup.fen, "", True)  # the move on the board is detected from now on
        setup.handed = True
    clearing = not finished and done == 0 and bool(steps) and steps[0].clear
    extras = occupied - full if connected and not finished and not clearing else set()
    if not connected or finished:
        lit: frozenset[int] = frozenset()
    elif clearing:
        lit = frozenset(occupied)  # every piece to lift
    else:
        base = full if setup.show_all else steps[done].squares - occupied
        lit = frozenset(base) | frozenset(extras)
    current = None
    if not finished:
        step = steps[done]
        current = ({"title": CLEAR_TITLE, "text": CLEAR_TEXT} if step.clear
                   else {"title": step.title, "text": STEP_TEXT.format(i=done + 1, k=n)})
    return {
        "title": setup.title,
        "sub": setup.sub,
        "steps": [{"text": s.text, "done": i < done, "current": i == done and not finished}
                  for i, s in enumerate(steps)],
        "current": current,
        "wrong": _wrong(extras) if extras else None,
        "note": NOTE,
        "buttons": BUTTONS,
        "done": DONE if finished else None,
        "leds": _leds(lit) if connected else "",
        "no_board": None if connected else NO_BOARD,
    }


# ------------------------------------------------------------------ the public functions

@phone.answer
def setup_start(exercise_uid: str) -> dict:
    """Starts setting up a book exercise on the board: its steps, and the lights for the first one. The clearing is a step
    only when the board has pieces on it (or has not sent its position yet)."""
    global _setup, _leds_sent
    con = db.db()
    row = con.execute("SELECT * FROM book_exercises WHERE uid=?", (exercise_uid,)).fetchone()
    if row is None:
        raise ValueError("That exercise isn't there any more.")
    page = books.page(con, row["page_uid"])
    if page is None:
        raise ValueError("That page isn't there any more.")
    found = books.book(con, page["book_uid"])
    name = found["name"] if found is not None else ""
    occupied = _occupied() if _connected() else None
    clear = occupied is None or bool(occupied)
    _setup = _Setup(title=TITLE.format(n=row["number"]), sub=SUB.format(book=name, page=page["number"]),
                    fen=row["fen"], steps=_steps(chess.Board(row["fen"]), clear))
    _leds_sent = None
    return _view(_setup)


@phone.answer
def setup_occupancy() -> dict:
    """The board's occupancy changed (Kotlin calls it after each feed): the steps move on and the lights follow."""
    return _view(_need())


@phone.answer
def setup_all() -> dict:
    """Light all squares: every square of the exercise's position is lit, until the setup stops."""
    setup = _need()
    setup.show_all = True
    return _view(setup)


@phone.answer
def setup_stop() -> dict:
    """Leaves the setup: the lights go off (leds: the command to send, as eboard_session's leds_off)."""
    global _setup, _leds_sent
    _setup, _leds_sent = None, None
    return {"leds": eboard.LEDS_OFF.hex()}
