"""Setting up a book exercise on the Pegasus (mobile_setup.py): the steps and their words, the board's occupancy driving them
(fed through mobile_eboard's feed, as the Pegasus sends it), the wrong-square box in singular and plural, the done state
that sets the board to the exercise, the lights, and no board. No Bluetooth: the messages are built the way the board
sends them."""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable

import chess
import pytest

from blunderprint import books, eboard, mobile_eboard, mobile_setup

FEN = "6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1"  # kings g1 and g8, white rook a1, white pawns f2 g2 h2, black pawns f7 g7 h7
ROOKS_FEN = "4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1"  # kings e1 and e8, white rooks a1 and h1
START = [chess.square_name(sq) for sq in chess.Board().piece_map()]
LIGHTS_OFF = eboard.LEDS_OFF.hex()
NOTE = ("The Pegasus feels where pieces stand, not which ones. At the end, one look from the board to the screen is the "
        "only check.")


def call(fn: Callable[..., str], *args: object) -> dict:
    return json.loads(fn(*args))


def frame(kind: int, data: bytes) -> bytes:
    """One message as the board sends it: its type, 0, the total length, then the data."""
    return bytes([kind, 0, 3 + len(data)]) + data


def board_msg(squares: list[str]) -> bytes:
    """The board's position dump (type 134): one byte per field, 1 where a piece stands."""
    occupied = {chess.parse_square(name) for name in squares}
    return frame(eboard.MSG_BOARD, bytes(1 if eboard.field_to_square(f) in occupied else 0 for f in range(64)))


def field_msg(square: str, placed: bool) -> bytes:
    return frame(eboard.MSG_FIELD, bytes([eboard.square_to_field(chess.parse_square(square)), 1 if placed else 0]))


def feed(*messages: bytes) -> dict:
    return call(mobile_eboard.eboard_feed, b"".join(messages).hex())


def leds(*squares: str) -> str:
    return eboard.leds_command({chess.parse_square(s) for s in squares}).hex()


def exercise(con: sqlite3.Connection, fen: str = FEN) -> str:
    """A book with one page of one exercise; its uid."""
    book = books.create(con, "Stappen")
    page = books.save_page(con, book, 14, [fen])
    return con.execute("SELECT uid FROM book_exercises WHERE page_uid=?", (page,)).fetchone()[0]


@pytest.fixture(autouse=True)
def fresh_board(monkeypatch: pytest.MonkeyPatch) -> None:
    """The board is connected in every test, with no position read yet and no setup or lights sent."""
    monkeypatch.setattr(mobile_eboard, "_tracker", eboard.Tracker())
    monkeypatch.setattr(mobile_eboard, "_parser", eboard.Parser())
    for name, value in (("_state", "connected"), ("_name", "DGT_PEGASUS_X"), ("_detail", ""), ("_battery", None),
                        ("_screen_open", False), ("_interactive", False), ("_last", None), ("_leds_sent", None)):
        monkeypatch.setattr(mobile_eboard, name, value)
    monkeypatch.setattr(mobile_setup, "_setup", None)
    monkeypatch.setattr(mobile_setup, "_leds_sent", None)


# ---------------------------------------------------------------- the steps and their words

def test_the_steps_come_in_order_with_their_words(con: sqlite3.Connection) -> None:
    uid = exercise(con)
    feed(board_msg([]))  # an empty board: no clearing step
    view = call(mobile_setup.setup_start, uid)
    assert view["title"] == "Set up exercise 1"
    assert view["sub"] == "Stappen · page 14"
    assert [s["text"] for s in view["steps"]] == ["Kings g1, g8", "White rook a1", "White pawns f2 g2 h2",
                                                  "Black pawns f7 g7 h7"]
    assert [s["current"] for s in view["steps"]] == [True, False, False, False]
    assert not any(s["done"] for s in view["steps"])
    assert view["current"] == {"title": "Kings on g1 and g8",
                               "text": "Step 1 of 4. Put them on the lit squares; the next step starts by itself."}
    assert view["leds"] == leds("g1", "g8")
    assert view["wrong"] is None and view["done"] is None and view["no_board"] is None
    assert view["note"] == NOTE
    assert view["buttons"] == [{"id": "all", "label": "Light all squares"}, {"id": "screen", "label": "Solve on screen"}]


def test_a_board_with_pieces_is_cleared_first(con: sqlite3.Connection) -> None:
    uid = exercise(con)
    feed(board_msg(START))
    view = call(mobile_setup.setup_start, uid)
    assert view["steps"][0] == {"text": "Board cleared", "done": False, "current": True}
    assert len(view["steps"]) == 5
    assert view["current"] == {"title": "Clear the board", "text": "Take every piece off the board."}
    assert view["leds"] == eboard.leds_command(set(chess.Board().piece_map())).hex()  # every piece to lift
    feed(board_msg([]))  # the pieces come off
    view = call(mobile_setup.setup_occupancy)
    assert view["steps"][0] == {"text": "Board cleared", "done": True, "current": False}
    assert view["current"] == {"title": "Kings on g1 and g8",
                               "text": "Step 2 of 5. Put them on the lit squares; the next step starts by itself."}


def test_a_step_is_done_when_its_squares_are_filled_and_the_next_starts_by_itself(con: sqlite3.Connection) -> None:
    uid = exercise(con)
    feed(board_msg([]))
    call(mobile_setup.setup_start, uid)
    feed(field_msg("g1", True))  # one king of two: the step is not done yet
    assert call(mobile_setup.setup_occupancy)["steps"][0]["done"] is False
    feed(field_msg("g8", True))  # both kings stand
    view = call(mobile_setup.setup_occupancy)
    assert [s["done"] for s in view["steps"]] == [True, False, False, False]
    assert [s["current"] for s in view["steps"]] == [False, True, False, False]
    assert view["current"] == {"title": "White rook on a1",
                               "text": "Step 2 of 4. Put them on the lit squares; the next step starts by itself."}
    assert view["leds"] == leds("a1")


def test_pieces_of_one_kind_are_named_in_the_plural(con: sqlite3.Connection) -> None:
    uid = exercise(con, ROOKS_FEN)
    feed(board_msg([]))
    view = call(mobile_setup.setup_start, uid)
    assert [s["text"] for s in view["steps"]] == ["Kings e1, e8", "White rooks a1 h1"]
    feed(board_msg(["e1", "e8"]))
    view = call(mobile_setup.setup_occupancy)
    assert view["current"]["title"] == "White rooks on a1 and h1"


# ---------------------------------------------------------------- wrong squares

def test_a_piece_on_a_square_that_stays_empty_is_named(con: sqlite3.Connection) -> None:
    uid = exercise(con)
    feed(board_msg([]))
    call(mobile_setup.setup_start, uid)
    feed(board_msg(["g1", "g8", "d4"]))
    view = call(mobile_setup.setup_occupancy)
    assert view["wrong"] == {"title": "Something stands on d4, which stays empty",
                             "text": "Take it off; d4 is lit. The setup goes on by itself."}
    assert view["steps"][0]["done"] is False  # the kings are not done while the extra piece stands
    assert view["leds"] == leds("d4")
    feed(board_msg(["g1", "g8"]))  # taken off
    view = call(mobile_setup.setup_occupancy)
    assert view["wrong"] is None
    assert view["steps"][0]["done"] is True


def test_pieces_on_several_wrong_squares_are_named_together(con: sqlite3.Connection) -> None:
    uid = exercise(con)
    feed(board_msg([]))
    call(mobile_setup.setup_start, uid)
    feed(board_msg(["g1", "g8", "d4", "c3"]))
    view = call(mobile_setup.setup_occupancy)
    assert view["wrong"] == {"title": "Something stands on c3 and d4, which stay empty",
                             "text": "Take them off; c3 and d4 are lit. The setup goes on by itself."}
    assert view["leds"] == leds("c3", "d4")


def test_no_wrong_box_while_the_board_is_being_cleared(con: sqlite3.Connection) -> None:
    uid = exercise(con)
    feed(board_msg(["d4"]))
    view = call(mobile_setup.setup_start, uid)
    assert view["wrong"] is None
    assert view["current"]["title"] == "Clear the board"


# ---------------------------------------------------------------- the done state

def test_the_position_standing_sets_the_board_to_the_exercise(con: sqlite3.Connection) -> None:
    uid = exercise(con)
    feed(board_msg([]))
    call(mobile_setup.setup_start, uid)
    feed(board_msg(["a1", "f2", "g2", "h2", "f7", "g7", "h7", "g1", "g8"]))
    view = call(mobile_setup.setup_occupancy)
    assert view["done"] == {"title": "The position stands.", "text": "Make your move on the board."}
    assert view["current"] is None
    assert all(s["done"] for s in view["steps"]) and not any(s["current"] for s in view["steps"])
    assert view["leds"] == LIGHTS_OFF
    # the board is the exercise's now: a move on the board is detected, for Kotlin to play on the screen
    feed(field_msg("a1", False), field_msg("a2", True))
    assert call(mobile_eboard.eboard_detect)["move"] == "a1a2"


def test_light_all_squares_lights_the_whole_position(con: sqlite3.Connection) -> None:
    uid = exercise(con)
    feed(board_msg([]))
    call(mobile_setup.setup_start, uid)
    view = call(mobile_setup.setup_all)
    assert view["leds"] == leds("a1", "f2", "g2", "h2", "f7", "g7", "h7", "g1", "g8")


# ---------------------------------------------------------------- no board, stopping, errors

def test_no_board_says_so_and_offers_the_way_out(con: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    uid = exercise(con)
    monkeypatch.setattr(mobile_eboard, "_state", "off")
    view = call(mobile_setup.setup_start, uid)
    assert view["no_board"] == {"title": "The Pegasus isn't connected",
                                "text": "Turn it on, or set the position up by hand from the screen.",
                                "buttons": [{"id": "connect", "label": "Connect"},
                                            {"id": "screen", "label": "Set up by hand"}]}
    assert view["leds"] == ""
    assert view["current"]["title"] == "Clear the board"


def test_stopping_turns_the_lights_off(con: sqlite3.Connection) -> None:
    uid = exercise(con)
    feed(board_msg([]))
    call(mobile_setup.setup_start, uid)
    assert call(mobile_setup.setup_stop) == {"leds": LIGHTS_OFF}
    assert call(mobile_setup.setup_occupancy)["error"] == "error"  # no setup any more


def test_an_exercise_that_is_gone_is_an_error(con: sqlite3.Connection) -> None:
    assert call(mobile_setup.setup_start, "no-such-exercise")["error"] == "error"
