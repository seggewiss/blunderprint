"""DGT Pegasus electronic board: the Bluetooth protocol and working out moves from pieces lifted and placed.

The Pegasus only reports whether each square is occupied, not which piece stands there. A move is
recognised by comparing the board's occupancy with the position the app shows (python-chess).

Protocol (reverse engineered, https://dgtcentaurmods.github.io/pegasus-protocol): a Nordic UART service.
The app writes commands to RX and gets notifications from TX; every message from the board is
[type, 0, total length, data...]. Board field numbers run a8=0, b8=1 ... h1=63.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import chess

SERVICE = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
RX = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"  # app -> board
TX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"  # board -> app (notify)

DEVELOPER_KEY = bytes([0x63, 0x07, 0xBE, 0xF5, 0xAE, 0xDD, 0xA9, 0x5F, 0x00])
RESET = b"@"
BOARD_DUMP = b"B"
FIELD_UPDATES = b"D"
BATTERY = b"L"
VERSION = b"M"
LEDS_OFF = bytes([0x60, 0x02, 0x00, 0x00])

MSG_BOARD = 134
MSG_FIELD = 142
MSG_VERSION = 147
MSG_BATTERY = 160

LED_SPEED = 3
LED_INTENSITY = 2


def looks_like_pegasus(name: str | None) -> bool:
    return bool(name) and "PEGASUS" in name.upper()


def field_to_square(f: int) -> int:
    return chess.square(f % 8, 7 - f // 8)


def square_to_field(sq: int) -> int:
    return (7 - chess.square_rank(sq)) * 8 + chess.square_file(sq)


def leds_command(squares) -> bytes:
    """Light these squares (continuous pulse); an empty set switches every LED off."""
    fields = sorted(square_to_field(s) for s in set(squares))
    if not fields:
        return LEDS_OFF
    body = [0x05, LED_SPEED, 0x00, LED_INTENSITY, *fields, 0x00]
    return bytes([0x60, len(body), *body])


@dataclass
class Message:
    type: int
    data: bytes


class Parser:
    """Joins notification chunks into whole messages (a message may be split or several may arrive at once)."""

    def __init__(self):
        self.buf = bytearray()

    def feed(self, chunk: bytes) -> list[Message]:
        self.buf += chunk
        out = []
        while self.buf:
            if self.buf[0] < 0x80:  # not a message start: resynchronise
                del self.buf[0]
                continue
            if len(self.buf) < 3:
                break
            length = self.buf[2]
            if length < 3:
                del self.buf[0]
                continue
            if len(self.buf) < length:
                break
            out.append(Message(self.buf[0], bytes(self.buf[3:length])))
            del self.buf[:length]
        return out


def occupancy_from_dump(data: bytes) -> set[int] | None:
    """The occupied squares from a board dump (type 134), or None for an unusable dump."""
    if len(data) < 64 or any(b not in (0, 1) for b in data[:64]):
        return None  # 0x7F everywhere: the developer key wasn't accepted
    return {field_to_square(f) for f in range(64) if data[f]}


def battery_percent(data: bytes) -> tuple[int, bool] | None:
    if len(data) < 9:
        return None
    return min(100, data[0] * 114 // 100), data[8] == 1


def occupancy(board: chess.Board) -> set[int]:
    return set(board.piece_map())


@dataclass
class Tracker:
    """Follows the physical board against the position the app shows.

    `occupied` is what the board reports. When it matches `board`, the two are in sync. From there,
    each lift and placement is recorded; a legal move is found when the occupancy equals the position
    after that move. A capture also needs its target square to have been lifted (the captured piece
    taken off), because otherwise lifting the moving piece alone would look the same.

    Moves are only recognised once `armed`: after a new position, the board must first match it
    completely. Otherwise a half-finished setup can look like "position + one legal move" and count
    as an answer before the player has even started.
    """
    board: chess.Board = field(default_factory=chess.Board)
    occupied: set[int] | None = None
    lifted: set[int] = field(default_factory=set)
    armed: bool = False

    def set_position(self, board: chess.Board) -> None:
        self.board = board.copy(stack=False)
        self.lifted.clear()
        self.armed = self.in_sync

    def set_occupancy(self, occupied: set[int]) -> None:
        self.occupied = set(occupied)
        self.lifted.clear()
        self.armed = self.in_sync

    def field_changed(self, square: int, placed: bool) -> None:
        if self.occupied is None:
            return
        if placed:
            self.occupied.add(square)
        else:
            self.occupied.discard(square)
            self.lifted.add(square)
        if self.in_sync:
            self.lifted.clear()
            self.armed = True

    @property
    def in_sync(self) -> bool:
        return self.occupied is not None and self.occupied == occupancy(self.board)

    def differences(self) -> set[int]:
        if self.occupied is None:
            return set()
        return self.occupied ^ occupancy(self.board)

    def detect(self) -> list[chess.Move]:
        """The legal moves the board now shows (promotions: one per piece; the caller asks which)."""
        if self.occupied is None or not self.armed or self.in_sync:
            return []
        found = []
        for move in self.board.legal_moves:
            if move.promotion not in (None, chess.QUEEN):
                continue
            after = self.board.copy(stack=False)
            after.push(move)
            if occupancy(after) != self.occupied:
                continue
            if self.board.is_capture(move) and not self.board.is_en_passant(move) and move.to_square not in self.lifted:
                continue
            if move.from_square not in self.lifted:
                continue
            found.append(move)
        return found

    def leds(self, lastmove: chess.Move | None) -> set[int]:
        """Squares to light: where the board differs, plus the last move's squares while it isn't copied yet."""
        diff = self.differences()
        if not diff:
            return set()
        if len(diff) > 12:  # a whole new position: lighting half the board helps nobody
            return set()
        if lastmove is not None and diff & {lastmove.from_square, lastmove.to_square}:
            diff |= {lastmove.from_square, lastmove.to_square}  # a capture leaves its target square "occupied"
        return diff
