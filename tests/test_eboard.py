"""DGT Pegasus protocol: message parsing, LED commands, and recognising moves from lifted and placed pieces."""
from __future__ import annotations

import chess
import pytest

from blunderprint import eboard
from blunderprint.eboard import Tracker


def sq(name: str) -> int:
    return chess.parse_square(name)


def tracker(fen: str = chess.STARTING_FEN) -> Tracker:
    t = Tracker()
    b = chess.Board(fen)
    t.set_position(b)
    t.set_occupancy(set(b.piece_map()))
    return t


def lift(t: Tracker, *squares: str) -> None:
    for s in squares:
        t.field_changed(sq(s), False)


def place(t: Tracker, *squares: str) -> None:
    for s in squares:
        t.field_changed(sq(s), True)


def ucis(moves) -> list[str]:
    return sorted(m.uci() for m in moves)


# ------------------------------------------------------------------------------------- protocol

def test_field_numbers_run_from_a8_to_h1():
    assert eboard.field_to_square(0) == sq("a8")
    assert eboard.field_to_square(63) == sq("h1")
    assert all(eboard.square_to_field(eboard.field_to_square(f)) == f for f in range(64))


def test_parser_joins_split_messages_and_splits_joined_ones():
    p = eboard.Parser()
    assert p.feed(bytes([0x8E, 0, 5, 12])) == []
    msgs = p.feed(bytes([1, 0xA0, 0, 12, 50, 0, 0, 0, 0, 0, 0, 0, 1]))
    assert [(m.type, m.data) for m in msgs] == [
        (eboard.MSG_FIELD, bytes([12, 1])),
        (eboard.MSG_BATTERY, bytes([50, 0, 0, 0, 0, 0, 0, 0, 1])),
    ]
    assert eboard.battery_percent(msgs[1].data) == (57, True)


def test_board_dump():
    dump = bytes([1] * 16 + [0] * 32 + [1] * 16)
    assert eboard.occupancy_from_dump(dump) == set(chess.Board().piece_map())


def test_dump_without_developer_key_is_refused():
    assert eboard.occupancy_from_dump(bytes([0x7F] * 64)) is None


def test_led_bytes_match_the_protocol_examples(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(eboard, "LED_SPEED", 7)
    monkeypatch.setattr(eboard, "LED_INTENSITY", 1)
    assert eboard.leds_command({sq("a8"), sq("a7")}).hex(" ") == "60 07 05 07 00 01 00 08 00"
    assert eboard.leds_command(set()).hex(" ") == "60 02 00 00"


def test_looks_like_pegasus():
    assert eboard.looks_like_pegasus("DGT_PEGASUS_P00000000X")
    assert not eboard.looks_like_pegasus("Headphones")
    assert not eboard.looks_like_pegasus(None)


# ---------------------------------------------------------------------------------------- moves

def test_simple_move_needs_lift_and_place():
    t = tracker()
    lift(t, "e2")
    assert t.detect() == []
    place(t, "e4")
    assert ucis(t.detect()) == ["e2e4"]


def test_piece_put_back_is_no_move():
    t = tracker()
    lift(t, "g1")
    place(t, "g1")
    assert t.in_sync
    assert t.detect() == []


CAPTURE_FEN = "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"


def test_capture_attacker_first():
    t = tracker(CAPTURE_FEN)
    lift(t, "e4")
    assert t.detect() == []
    lift(t, "d5")
    assert t.detect() == []
    place(t, "d5")
    assert ucis(t.detect()) == ["e4d5"]


def test_capture_victim_first():
    t = tracker(CAPTURE_FEN)
    lift(t, "d5", "e4")
    place(t, "d5")
    assert ucis(t.detect()) == ["e4d5"]


CASTLING_FEN = "r3k2r/pppqbppp/2np1n2/4p3/2B1P1b1/2NP1N2/PPPQ1PPP/R3K2R w KQkq - 0 1"


def test_short_castling_king_first():
    t = tracker(CASTLING_FEN)
    lift(t, "e1")
    place(t, "g1")
    assert t.detect() == []
    lift(t, "h1")
    place(t, "f1")
    assert ucis(t.detect()) == ["e1g1"]


def test_long_castling_king_first():
    t = tracker(CASTLING_FEN)
    lift(t, "e1")
    place(t, "c1")
    lift(t, "a1")
    place(t, "d1")
    assert ucis(t.detect()) == ["e1c1"]


def test_en_passant_needs_the_captured_pawn_removed():
    t = tracker("rnbqkbnr/ppp1p1pp/8/3pPp2/8/8/PPPP1PPP/RNBQKBNR w KQkq f6 0 3")
    lift(t, "e5")
    place(t, "f6")
    assert t.detect() == []
    lift(t, "f5")
    assert ucis(t.detect()) == ["e5f6"]


def test_promotion_offers_the_queen():
    t = tracker("8/4P1k1/8/8/8/8/6K1/8 w - - 0 1")
    lift(t, "e7")
    place(t, "e8")
    assert ucis(t.detect()) == ["e7e8q"]


def test_copying_the_opponents_move_then_playing_your_own():
    b = chess.Board()
    b.push_uci("e2e4")
    t = tracker()
    t.set_position(b)
    assert t.differences() == {sq("e2"), sq("e4")}
    assert t.leds(b.peek()) == {sq("e2"), sq("e4")}
    lift(t, "e2")
    place(t, "e4")
    assert t.in_sync
    assert t.leds(b.peek()) == set()
    lift(t, "e7")
    place(t, "e5")
    assert ucis(t.detect()) == ["e7e5"]


def test_copying_a_capture_by_swapping_pieces_then_recapturing():
    start = chess.Board(CAPTURE_FEN)
    t = tracker(CAPTURE_FEN)
    after = start.copy()
    after.push_uci("e4d5")
    t.set_position(after)
    assert t.differences() == {sq("e4")}
    assert t.leds(after.peek()) == {sq("e4"), sq("d5")}
    lift(t, "e4")
    assert t.in_sync
    lift(t, "d5")
    place(t, "d5")
    assert t.in_sync
    assert t.detect() == []
    lift(t, "d8")
    assert t.detect() == []
    lift(t, "d5")
    place(t, "d5")
    assert ucis(t.detect()) == ["d8d5"]


PUZZLE_FEN = "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"


def test_half_finished_setup_never_counts_as_a_move():
    # The board still shows the start position; the puzzle wants 1.e4 e5 2.Nf3 Nc6 on it.
    t = tracker()
    t.set_position(chess.Board(PUZZLE_FEN))
    assert not t.armed
    lift(t, "e2")
    place(t, "e4")
    lift(t, "e7")
    place(t, "e5")
    lift(t, "g1")
    place(t, "f3")
    # Now the board is "puzzle position before ...Nc6" = puzzle position + b8-c6 undone. Setting up
    # further by lifting b8 and placing c6 must not be read as a move of the puzzle position.
    lift(t, "b8")
    assert t.detect() == []
    place(t, "c6")
    assert t.in_sync and t.armed
    lift(t, "f1")
    place(t, "b5")
    assert ucis(t.detect()) == ["f1b5"]


def test_setup_matching_a_legal_move_is_ignored_until_synced():
    target = chess.Board(PUZZLE_FEN)
    t = tracker()
    t.set_position(target)
    # Set up the puzzle, but put the f1 bishop on c4 straight away: that's the puzzle + Bc4.
    lift(t, "e2", "e7", "g1", "b8", "f1")
    place(t, "e4", "e5", "f3", "c6", "c4")
    assert not t.in_sync
    assert t.detect() == []
    # Fix it: back to f1 (now in sync and armed), then play Bc4 for real.
    lift(t, "c4")
    place(t, "f1")
    assert t.armed
    lift(t, "f1")
    place(t, "c4")
    assert ucis(t.detect()) == ["f1c4"]


def test_new_position_already_on_the_board_is_armed_at_once():
    t = tracker()
    b = chess.Board()
    t.set_position(b)
    assert t.armed


def test_illegal_placement_lights_both_squares():
    t = tracker()
    lift(t, "e2")
    place(t, "e5")
    assert t.detect() == []
    assert t.leds(None) == {sq("e2"), sq("e5")}


def test_whole_new_position_lights_nothing():
    t = tracker()
    t.set_position(chess.Board("8/8/8/4k3/8/8/4K3/8 w - - 0 1"))
    assert t.leds(None) == set()
