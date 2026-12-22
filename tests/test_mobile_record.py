"""Recording a game over the Pegasus (mobile_record.py): the start position's wait, the moves from the board and from taps,
an illegal move, the take-back on the lights, the end and the save into Games (over the board, with the PGN headers), and
leaving the screen. No Bluetooth: the board's messages are built the way it sends them."""
from __future__ import annotations

import io
import json
import sqlite3
from collections.abc import Callable

import chess
import chess.pgn
import pytest

from blunderprint import db, eboard, mobile_eboard, mobile_record

START = [chess.square_name(sq) for sq in chess.Board().piece_map()]
AFTER_E4 = chess.Board()
AFTER_E4.push_uci("e2e4")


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


def move_on_board(lift: str, place: str) -> dict:
    """A move made on the Pegasus: the pieces lifted and placed, then the move the board shows, played on the screen."""
    feed(field_msg(lift, False), field_msg(place, True))
    return call(mobile_record.record_move, call(mobile_eboard.eboard_detect)["move"])


@pytest.fixture(autouse=True)
def fresh_board(monkeypatch: pytest.MonkeyPatch) -> None:
    """The board is connected in every test, with no game, no screen open and no lights sent."""
    monkeypatch.setattr(mobile_eboard, "_tracker", eboard.Tracker())
    monkeypatch.setattr(mobile_eboard, "_parser", eboard.Parser())
    for name, value in (("_state", "connected"), ("_name", "DGT_PEGASUS_X"), ("_detail", ""), ("_battery", None),
                        ("_screen_open", False), ("_interactive", False), ("_last", None), ("_leds_sent", None)):
        monkeypatch.setattr(mobile_eboard, name, value)
    monkeypatch.setattr(mobile_record, "_game", None)
    monkeypatch.setattr(mobile_record, "_side", chess.WHITE)
    monkeypatch.setattr(mobile_record, "_opponent", "")
    monkeypatch.setattr(mobile_record, "_leds_sent", None)


# ---------------------------------------------------------------- the start position

def test_the_screen_waits_for_the_start_position(con: sqlite3.Connection) -> None:
    feed(board_msg([sq for sq in START if sq != "e2"]))  # e2 is empty: the start position is not there yet
    view = call(mobile_record.record_screen)
    assert view["title"] == "Record a game"
    assert view["sides"] == [{"id": "white", "label": "White"}, {"id": "black", "label": "Black"}]
    assert view["side"] == "white" and view["opponent"] == ""
    assert view["waiting"] == "Waiting for the start position…"
    assert view["start"] == {"label": "Start recording", "enabled": False}
    assert view["leds"] == leds("e2")  # the square that differs is lit
    assert view["no_board"] is None
    assert "moves" not in call(mobile_record.record_begin)  # not started: the screen again
    assert call(mobile_record.record_begin)["start"]["enabled"] is False


def test_the_start_position_starts_the_game(con: sqlite3.Connection) -> None:
    feed(board_msg(START))
    view = call(mobile_record.record_screen)
    assert view["waiting"] == "" and view["start"] == {"label": "Start recording", "enabled": True}
    game = call(mobile_record.record_begin)
    assert game["moves"] == []
    assert game["status"] == "White to move."
    assert game["board"]["fen"] == chess.STARTING_FEN
    assert game["board"]["flip"] is False
    assert game["buttons"] == [{"id": "takeback", "label": "Take back", "enabled": False},
                               {"id": "end", "label": "End the game", "enabled": True}]


def test_no_board_says_so(con: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mobile_eboard, "_state", "off")
    view = call(mobile_record.record_screen)
    assert view["no_board"] == {"title": "Recording needs the Pegasus.", "buttons": [{"id": "connect", "label": "Connect"}]}
    assert view["start"]["enabled"] is False and view["leds"] == ""


def test_the_colour_and_the_opponent_are_set_on_the_screen(con: sqlite3.Connection) -> None:
    assert call(mobile_record.record_set, "side", "black")["side"] == "black"
    assert call(mobile_record.record_set, "opponent", "  Anna ")["opponent"] == "Anna"
    assert call(mobile_record.record_set, "side", "red")["error"] == "error"
    assert call(mobile_record.record_set, "colour", "white")["error"] == "error"


# ---------------------------------------------------------------- the moves

def test_moves_come_from_the_board_and_from_taps(con: sqlite3.Connection) -> None:
    feed(board_msg(START))
    call(mobile_record.record_begin)
    view = move_on_board("e2", "e4")
    assert view["moves"] == ["1. e4"]
    assert view["status"] == "Black to move."
    assert view["board"]["fen"] == AFTER_E4.fen()
    view = move_on_board("e7", "e5")
    assert view["moves"] == ["1. e4", "1... e5"]
    assert view["status"] == "White to move."
    view = call(mobile_record.record_move, "g1f3")  # a tap on the screen
    assert view["moves"] == ["1. e4", "1... e5", "2. Nf3"]


def test_an_illegal_move_changes_nothing_and_says_so(con: sqlite3.Connection) -> None:
    feed(board_msg(START))
    call(mobile_record.record_begin)
    view = call(mobile_record.record_move, "e2e5")
    assert view["moves"] == []
    assert view["status"] == "That move isn't legal here. White to move."
    assert call(mobile_record.record_move, "zz")["status"] == "That move isn't legal here. White to move."


def test_a_take_back_shows_on_the_lights_until_it_is_copied(con: sqlite3.Connection) -> None:
    feed(board_msg(START))
    call(mobile_record.record_begin)
    move_on_board("e2", "e4")
    view = call(mobile_record.record_takeback)
    assert view["moves"] == []
    assert view["status"] == "White to move. Copy the take-back onto the board."
    assert view["leds"] == leds("e2", "e4")  # the squares to copy
    assert view["buttons"][0] == {"id": "takeback", "label": "Take back", "enabled": False}
    feed(field_msg("e4", False), field_msg("e2", True))  # the pieces are copied back
    view = call(mobile_record.record_begin)  # the game's view as it is now
    assert view["status"] == "White to move."


def test_a_take_back_with_no_moves_says_so(con: sqlite3.Connection) -> None:
    feed(board_msg(START))
    call(mobile_record.record_begin)
    view = call(mobile_record.record_takeback)
    assert view["status"] == "Nothing to take back. White to move."
    assert view["moves"] == []


# ---------------------------------------------------------------- the end and the save

def test_the_game_ends_and_is_saved_into_games(con: sqlite3.Connection) -> None:
    db.put("usernames", "Robin", con)
    call(mobile_record.record_set, "side", "black")
    call(mobile_record.record_set, "opponent", "Anna")
    feed(board_msg(START))
    call(mobile_record.record_begin)
    call(mobile_record.record_move, "e2e4")
    call(mobile_record.record_move, "e7e5")
    call(mobile_record.record_move, "g1f3")
    end = call(mobile_record.record_end)
    assert end["title"] == "How did it end?"
    assert end["results"] == [{"id": "1-0", "label": "1-0"}, {"id": "1/2-1/2", "label": "½-½"},
                              {"id": "0-1", "label": "0-1"}, {"id": "*", "label": "Unfinished"}]
    assert end["save"] == "Save the game" and end["keep"] == "Keep recording"
    saved = call(mobile_record.record_save, "0-1")
    assert saved["title"] == "Saved: Anna – Robin, 0-1"
    assert saved["text"] == "It's in the Games tab now and gets analysed there."
    assert saved["buttons"] == [{"id": "open", "label": "Open the game"}, {"id": "train", "label": "Back to Train"}]
    row = con.execute("SELECT * FROM games WHERE id=?", (saved["game_id"],)).fetchone()
    assert row["source"] == "pgn" and row["origin"] == "otb"
    assert (row["white"], row["black"]) == ("Anna", "Robin")
    assert row["user_color"] == "black" and row["opponent"] == "Anna" and row["user_result"] == "win"
    assert row["plies"] == 3
    game = chess.pgn.read_game(io.StringIO(row["pgn"]))
    assert game is not None
    headers = game.headers
    assert headers["Event"] == "Over the board"
    assert headers["Date"] == db.today().replace("-", ".")
    assert (headers["White"], headers["Black"], headers["Result"]) == ("Anna", "Robin", "0-1")
    # the game is over: the screen has no game any more
    assert call(mobile_record.record_move, "e2e4")["error"] == "error"


def test_a_game_without_a_name_in_settings_uses_you_and_a_question_mark(con: sqlite3.Connection) -> None:
    feed(board_msg(START))
    call(mobile_record.record_begin)
    call(mobile_record.record_move, "d2d4")
    saved = call(mobile_record.record_save, "*")
    assert saved["title"] == "Saved: You – ?, Unfinished"
    row = con.execute("SELECT * FROM games WHERE id=?", (saved["game_id"],)).fetchone()
    assert (row["white"], row["black"], row["result"]) == ("You", "?", "*")


def test_saving_needs_a_game_a_result_and_a_move(con: sqlite3.Connection) -> None:
    assert call(mobile_record.record_save, "1-0")["error"] == "error"  # no game
    feed(board_msg(START))
    call(mobile_record.record_begin)
    assert call(mobile_record.record_save, "1-0")["error"] == "error"  # no move yet
    call(mobile_record.record_move, "e2e4")
    assert call(mobile_record.record_save, "bogus")["error"] == "error"  # not a result


def test_leaving_the_screen_forgets_the_game_and_turns_the_lights_off(con: sqlite3.Connection) -> None:
    feed(board_msg(START))
    call(mobile_record.record_begin)
    call(mobile_record.record_move, "e2e4")
    assert call(mobile_record.record_stop) == {"leds": eboard.LEDS_OFF.hex()}
    assert call(mobile_record.record_move, "e7e5")["error"] == "error"
    assert con.execute("SELECT COUNT(*) FROM games").fetchone()[0] == 0  # nothing was saved
