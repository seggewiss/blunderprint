"""The DGT Pegasus on the phone (mobile_eboard.py): the session's commands, what the board sends read into the position, the
move it shows, the lights, the status words for each connection state, the Settings card, remembering and forgetting the
board, and the hand-off to Chess.com. No Bluetooth: the messages are built the way the board sends them."""
from __future__ import annotations

import json
from collections.abc import Callable

import chess
import pytest

from blunderprint import eboard, mobile_eboard, sync


def call(fn: Callable[..., str], *args: object) -> dict:
    return json.loads(fn(*args))


def frame(kind: int, data: bytes) -> bytes:
    """One message as the board sends it: its type, 0, the total length, then the data."""
    return bytes([kind, 0, 3 + len(data)]) + data


DUMP = frame(eboard.MSG_BOARD, bytes([1] * 16 + [0] * 32 + [1] * 16))  # the start position's pieces


def field_msg(square: str, placed: bool) -> bytes:
    return frame(eboard.MSG_FIELD, bytes([eboard.square_to_field(chess.parse_square(square)), 1 if placed else 0]))


def feed(*messages: bytes) -> dict:
    return call(mobile_eboard.eboard_feed, b"".join(messages).hex())


@pytest.fixture(autouse=True)
def fresh_board(monkeypatch: pytest.MonkeyPatch) -> None:
    """The board's state starts clean in every test: no position, no connection, no lights sent."""
    monkeypatch.setattr(mobile_eboard, "_tracker", eboard.Tracker())
    monkeypatch.setattr(mobile_eboard, "_parser", eboard.Parser())
    for name, value in (("_state", "off"), ("_name", ""), ("_detail", ""), ("_battery", None), ("_screen_open", False),
                        ("_interactive", False), ("_last", None), ("_leds_sent", None)):
        monkeypatch.setattr(mobile_eboard, name, value)


def test_the_session_gives_the_uuids_and_the_commands():
    s = call(mobile_eboard.eboard_session)
    assert s["service"] == eboard.SERVICE
    assert s["rx"] == eboard.RX and s["tx"] == eboard.TX
    assert s["cccd"] == "00002902-0000-1000-8000-00805f9b34fb"
    assert s["key"] == eboard.DEVELOPER_KEY.hex()
    assert s["start"] == [eboard.LEDS_OFF.hex(), "44", "4c"]  # D (field updates), L (battery)
    assert s["dump"] == "42" and s["battery"] == "4c"  # B (board dump)
    assert s["leds_off"] == "60020000"
    assert (s["after_key_ms"], s["dump_tries"], s["dump_every_ms"], s["battery_every_s"], s["settle_ms"]) == (
        300, 5, 1500, 120, 250)


def test_a_move_on_the_board_is_read_and_detected(con):
    call(mobile_eboard.eboard_connection, "connected", "DGT_PEGASUS_X")
    call(mobile_eboard.eboard_position, chess.STARTING_FEN, "", True)
    assert feed(DUMP)["dumped"] is True
    lifted = feed(field_msg("e2", False))
    assert lifted["settle"] is True
    assert lifted["status"] == "Pegasus: board differs from the screen on e2"
    placed = feed(field_msg("e4", True))
    assert placed["settle"] is True
    assert placed["status"] == "Pegasus: move seen…"
    assert call(mobile_eboard.eboard_detect)["move"] == "e2e4"


def test_the_lights_show_the_move_to_copy_then_go_out(con):
    call(mobile_eboard.eboard_connection, "connected", "DGT_PEGASUS_X")
    feed(DUMP)
    after = chess.Board()
    after.push_uci("e2e4")
    shown = call(mobile_eboard.eboard_position, after.fen(), "e2e4", False)
    assert shown["leds"] == eboard.leds_command({chess.parse_square("e2"), chess.parse_square("e4")}).hex()
    assert shown["status"] == "Pegasus: copy the lit move onto the board (e2–e4)"
    off = call(mobile_eboard.eboard_position, "", "", False)
    assert off["leds"] == eboard.LEDS_OFF.hex()


def test_a_board_that_sends_no_position_is_not_taken(con):
    assert feed(frame(eboard.MSG_BOARD, bytes([0x7F] * 64)))["dumped"] is False


def test_battery_and_your_move_show_in_the_status_line(con):
    call(mobile_eboard.eboard_connection, "connected", "DGT_PEGASUS_X")
    call(mobile_eboard.eboard_position, chess.STARTING_FEN, "", True)
    battery = frame(eboard.MSG_BATTERY, bytes([50, 0, 0, 0, 0, 0, 0, 0, 1]))  # 57 %, charging
    feed(DUMP, battery)
    assert call(mobile_eboard.eboard_status)["line"] == "Pegasus: your move · battery 57% (charging)"
    settings = call(mobile_eboard.eboard_settings)
    assert settings["status"] == "Connected to DGT_PEGASUS_X · battery 57% (charging)"
    assert settings["connected"] is True
    assert settings["reconnect_line"] == "The app connects to it again when it starts."


@pytest.mark.parametrize(("state", "name", "detail", "words"), [
    ("searching", "", "", "Looking for the board… (switch it on; it must not be connected to a PC or another program)"),
    ("slow", "", "", "Board not found yet. Is it switched on and not connected to your PC? Still looking…"),
    ("connecting", "DGT_PEGASUS_X", "", "Connecting to DGT_PEGASUS_X…"),
    ("lost", "DGT_PEGASUS_X", "", "The board disconnected. Looking for it again…"),
    ("failed", "", "Lost the board: link down.", "Lost the board: link down."),
    ("failed", "", "", "Couldn't use the board. Press Connect board to try again."),
    ("no_position", "", "", "The board didn't accept the connection (it sent no position). "
                            "Switch it off and on, then connect again."),
    ("bluetooth_off", "", "", "Bluetooth is off. Switch it on, then press Connect board."),
    ("no_permission", "", "", "The app needs the Bluetooth permission to find the board."),
    ("no_bluetooth", "", "", "This phone has no Bluetooth."),
])
def test_each_connection_state_has_its_words(con, state, name, detail, words):
    status = call(mobile_eboard.eboard_connection, state, name, detail)
    assert status == {"line": "Pegasus: " + words, "connected": False, "known": False}
    assert call(mobile_eboard.eboard_settings)["status"] == words


def test_an_unknown_state_is_an_error(con):
    assert call(mobile_eboard.eboard_connection, "bogus")["error"] == "error"


def test_nothing_shows_before_a_board_was_connected(con):
    assert call(mobile_eboard.eboard_status) == {"line": "", "connected": False, "known": False}
    settings = call(mobile_eboard.eboard_settings)
    assert settings["status"] == "Not connected. Switch the Pegasus on and press Connect board."
    assert settings["buttons"] == [{"id": "connect", "label": "Connect board"}]


def test_the_board_is_remembered_on_this_phone_only(con):
    card = call(mobile_eboard.eboard_remember, "AA:BB:CC:DD:EE:FF", "DGT_PEGASUS_X")
    assert card["address"] == "AA:BB:CC:DD:EE:FF"
    assert card["known"] is True
    assert [b["id"] for b in card["buttons"]] == ["connect", "forget"]
    assert call(mobile_eboard.eboard_status)["line"] == "Pegasus: not connected · Connect"
    assert call(mobile_eboard.eboard_settings)["status"] == "Not connected. Last board: DGT_PEGASUS_X"
    assert "eboard_address" not in sync.SYNCED_SETTINGS and "eboard_name" not in sync.SYNCED_SETTINGS
    forgotten = call(mobile_eboard.eboard_forget)
    assert forgotten["address"] == "" and forgotten["known"] is False
    assert forgotten["buttons"] == [{"id": "connect", "label": "Connect board"}]


def test_no_permission_offers_the_permission_button(con):
    call(mobile_eboard.eboard_connection, "no_permission")
    assert call(mobile_eboard.eboard_settings)["buttons"] == [{"id": "permission", "label": "Allow Bluetooth"}]


def test_the_board_can_go_to_chesscom_and_come_back(con):
    on = call(mobile_eboard.eboard_handoff, True)
    assert on == {"banner": "The Pegasus is free for Chess.com. Connect it in the Chess.com app.",
                  "button": "Take the board back", "on": True}
    assert call(mobile_eboard.eboard_handoff_state)["on"] is True
    assert call(mobile_eboard.eboard_handoff, False) == {"banner": "", "button": "", "on": False}
    assert call(mobile_eboard.eboard_handoff_state)["on"] is False
    assert "eboard_handoff" not in sync.SYNCED_SETTINGS
