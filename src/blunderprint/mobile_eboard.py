"""The DGT Pegasus on the phone. Kotlin moves the Bluetooth bytes; this module says what they mean: the session's UUIDs and
commands, what the board sent (its position, the pieces lifted and placed, the battery), the move the board shows, the
lights to copy, the status lines and the Settings card. The rules and words are the desktop's (eboard.py and
ui/eboard_link.py), with the Android wording for Bluetooth. Every public function returns a JSON string (phone.answer).
Call these from one thread at a time: the board's bytes and the screen's calls share one state. No Qt here."""
from __future__ import annotations

import chess

from . import db, eboard, phone

CCCD = "00002902-0000-1000-8000-00805f9b34fb"  # the Bluetooth descriptor that turns notifications on
AFTER_KEY_MS = 300        # after the developer key, before the first commands
DUMP_TRIES = 5            # the board's position is asked for this many times...
DUMP_EVERY_MS = 1500      # ...this far apart, until it answers
BATTERY_EVERY_S = 120     # the battery is asked for this often while connected
SETTLE_MS = 250           # a move counts once the pieces have stood still this long
ADDRESS, NAME, HANDOFF = "eboard_address", "eboard_name", "eboard_handoff"  # device-local: not in sync.SYNCED_SETTINGS

STATES = ("off", "searching", "slow", "connecting", "connected", "lost", "failed", "no_position", "bluetooth_off",
          "no_permission", "no_bluetooth")
RUNNING = ("searching", "slow", "connecting", "connected", "lost")  # the app is looking for the board or has it
WORDS = {  # what the card and the status line say when the board isn't connected
    "searching": "Looking for the board… (switch it on; it must not be connected to a PC or another program)",
    "slow": "Board not found yet. Is it switched on and not connected to your PC? Still looking…",
    "lost": "The board disconnected. Looking for it again…",
    "no_position": "The board didn't accept the connection (it sent no position). Switch it off and on, then connect again.",
    "bluetooth_off": "Bluetooth is off. Switch it on, then press Connect board.",
    "no_permission": "The app needs the Bluetooth permission to find the board.",
    "no_bluetooth": "This phone has no Bluetooth.",
}
OFF = "Not connected. Switch the Pegasus on and press Connect board."
OFF_KNOWN = "Not connected. Last board: {name}"
FAILED = "Couldn't use the board. Press Connect board to try again."  # when Kotlin gives no words of its own
TITLE = "Electronic board"
DESCRIPTION = ("Play puzzles, Lichess games and drills on a DGT Pegasus over Bluetooth. Moves you make on the board are "
               "played in the app; the board's lights show the moves you need to copy onto it (your opponent's reply, a "
               "take-back). The board can only be connected to one device at a time, so disconnect it from your PC first. "
               "Captures: lift both pieces, then place yours. Castling: move the king first, then the rook.")
RECONNECT = "The app connects to it again when it starts."
BUTTON_LABELS = {"connect": "Connect board", "disconnect": "Disconnect", "forget": "Forget this board",
                 "permission": "Allow Bluetooth"}
HANDOFF_BANNER = "The Pegasus is free for Chess.com. Connect it in the Chess.com app."
HANDOFF_BUTTON = "Take the board back"

_tracker = eboard.Tracker()              # the board's pieces against the position the screen shows
_parser = eboard.Parser()                # joins the board's notifications into whole messages
_state = "off"                           # the connection (STATES)
_name = ""                               # the board's name, once it has been found
_detail = ""                             # the words for "failed", when Kotlin has some
_battery: tuple[int, bool] | None = None  # percent, charging
_screen_open = False                     # a board screen is open (Drill, Puzzles, Endgames or Play)
_interactive = False                     # ...and it waits for your move
_last: chess.Move | None = None          # the screen's last move: its squares stay lit until it's copied
_leds_sent: frozenset[int] | None = None  # the lights as last sent (None: nothing sent yet)


# ------------------------------------------------------------------ the words

def _known() -> bool:
    """A board was connected before: its address is kept."""
    return bool(db.get(ADDRESS))


def _saved_name() -> str:
    return db.get(NAME) or db.get(ADDRESS)


def _connection_text() -> str:
    """The connection's words, for the card and the status line when the board isn't connected."""
    if _state == "off":
        return OFF_KNOWN.format(name=_saved_name()) if _known() else OFF
    if _state == "connecting":
        return f"Connecting to {_name or 'the board'}…"
    if _state == "connected":
        text = f"Connected to {_name or 'the board'}"
        if _battery is not None:
            pct, charging = _battery
            text += f" · battery {pct}%" + (" (charging)" if charging else "")
        return text
    if _state == "failed":
        return _detail or FAILED
    return WORDS[_state]


def _sync_text() -> str:
    """What the board needs now, in the desktop's words (ui/eboard_link.py sync_text)."""
    t = _tracker
    if t.occupied is None:
        return "reading the board…"
    if not _screen_open:
        return "open Puzzles, Play, Endgames or Drill to use it"
    diff = t.differences()
    if not diff:
        return "your move" if _interactive else "board matches the screen"
    if len(diff) > 12:
        return f"set up the position shown on screen ({len(diff)} squares differ)"
    if t.detect():
        return "move seen…"
    last = _last
    if last is not None and diff & {last.from_square, last.to_square}:
        return (f"copy the lit move onto the board ({chess.square_name(last.from_square)}–"
                f"{chess.square_name(last.to_square)})")
    names = ", ".join(chess.square_name(s) for s in sorted(diff))
    if not t.armed:
        return f"finish setting up the position ({names} still differ); moves count once it matches"
    return f"board differs from the screen on {names}"


def _line() -> str:
    """The status line under a board screen: 'Pegasus: your move · battery 80%', or the connection's words."""
    if _state == "connected":
        text = "Pegasus: " + _sync_text()
        if _battery is not None:
            pct, charging = _battery
            text += f" · battery {pct}%" + (" (charging)" if charging else "")
        return text
    if _state == "off":  # hidden until a board was connected once
        return "Pegasus: not connected · Connect" if _known() else ""
    return "Pegasus: " + _connection_text()


def _status() -> dict:
    return {"line": _line(), "connected": _state == "connected", "known": _known()}


def _settings() -> dict:
    buttons: list[dict] = []
    if _state == "no_permission":
        buttons.append({"id": "permission", "label": BUTTON_LABELS["permission"]})
    elif _state == "no_bluetooth":
        pass
    elif _state in RUNNING:
        buttons.append({"id": "disconnect", "label": BUTTON_LABELS["disconnect"]})
    else:
        buttons.append({"id": "connect", "label": BUTTON_LABELS["connect"]})
    if _known() and _state != "no_bluetooth":
        buttons.append({"id": "forget", "label": BUTTON_LABELS["forget"]})
    return {
        "title": TITLE,
        "description": DESCRIPTION,
        "status": _connection_text(),
        "connected": _state == "connected",
        "known": _known(),
        "address": db.get(ADDRESS),
        "buttons": buttons,
        "reconnect_line": RECONNECT if _state == "connected" else "",
    }


# ------------------------------------------------------------------ the lights

def _lit() -> set[int]:
    """The squares to light now: where the board differs from the screen, nothing without a screen."""
    if not _screen_open or _tracker.occupied is None:
        return set()
    return _tracker.leds(_last)


def _leds_now() -> str:
    """The lights' command in hex, when it has changed since it was last sent; '' when nothing needs sending."""
    global _leds_sent
    if _state != "connected" or _tracker.occupied is None:
        return ""
    lit = _lit()
    key = frozenset(lit)
    if key == _leds_sent:
        return ""
    _leds_sent = key
    return eboard.leds_command(lit).hex()


# ------------------------------------------------------------------ the session

@phone.answer
def eboard_session() -> dict:
    """What Kotlin needs to talk to the board: the service and characteristics, the developer key, and the commands in
    hex. Order: notifications on (CCCD), the key, AFTER_KEY_MS later the 'start' commands, then 'dump' every DUMP_EVERY_MS
    (DUMP_TRIES times) until eboard_feed says dumped; 'battery' every battery_every_s; 'leds_off' when the screen closes."""
    return {
        "service": eboard.SERVICE,
        "rx": eboard.RX,
        "tx": eboard.TX,
        "cccd": CCCD,
        "key": eboard.DEVELOPER_KEY.hex(),
        "after_key_ms": AFTER_KEY_MS,
        "start": [eboard.LEDS_OFF.hex(), eboard.FIELD_UPDATES.hex(), eboard.BATTERY.hex()],
        "dump": eboard.BOARD_DUMP.hex(),
        "dump_tries": DUMP_TRIES,
        "dump_every_ms": DUMP_EVERY_MS,
        "battery": eboard.BATTERY.hex(),
        "battery_every_s": BATTERY_EVERY_S,
        "leds_off": eboard.LEDS_OFF.hex(),
        "settle_ms": SETTLE_MS,
    }


@phone.answer
def eboard_connection(state: str, name: str = "", detail: str = "") -> dict:
    """The connection as Kotlin sees it (one of STATES). name: the board's name; detail: the words for 'failed'.
    Returns the status line."""
    global _state, _name, _detail, _battery, _leds_sent, _parser
    if state not in STATES:
        raise ValueError(f"Unknown board state: {state}")
    _state, _detail = state, detail
    if name:
        _name = name
    if state != "connected":  # the position and the lights are the board's again when it comes back
        _tracker.occupied = None
        _battery = None
        _leds_sent = None
        _parser = eboard.Parser()
    return _status()


@phone.answer
def eboard_feed(hex_text: str) -> dict:
    """What the board sent, as hex (one notification): the position (dumped), the pieces lifted and placed (settle: a move
    may be complete, so Kotlin calls eboard_detect after settle_ms), the battery. leds: the lights' hex when they change."""
    global _battery
    dumped = False
    settle = False
    for msg in _parser.feed(bytes.fromhex(hex_text)):
        if msg.type == eboard.MSG_BOARD:
            occupied = eboard.occupancy_from_dump(msg.data)
            if occupied is not None:
                _tracker.set_occupancy(occupied)
                dumped = True
        elif msg.type == eboard.MSG_FIELD and len(msg.data) >= 2:
            if msg.data[0] < 64:
                _tracker.field_changed(eboard.field_to_square(msg.data[0]), msg.data[1] == 1)
                settle = True
        elif msg.type == eboard.MSG_BATTERY:
            reading = eboard.battery_percent(msg.data)
            if reading is not None:
                _battery = reading
    if dumped and _screen_open and _interactive and _tracker.detect():
        settle = True  # the position arrived with a move already on the board
    return {"dumped": dumped, "settle": settle, "leds": _leds_now(), "status": _line()}


@phone.answer
def eboard_detect() -> dict:
    """The move the board shows (uci), or '' when none is complete. Only while a screen waits for your move. Kotlin plays
    it on the screen, then calls eboard_position with the new position."""
    move = ""
    if _screen_open and _interactive and _tracker.occupied is not None:
        found = _tracker.detect()
        if len(found) == 1:
            move = found[0].uci()
    return {"move": move, "leds": _leds_now(), "status": _line()}


@phone.answer
def eboard_position(fen: str, lastmove: str, interactive: bool) -> dict:
    """The board screen's position, every time it changes. fen '' when no board screen is open (the lights go off).
    lastmove: the screen's last move in uci, or ''. interactive: it's your move on the screen."""
    global _screen_open, _interactive, _last
    if not fen:
        _screen_open, _interactive, _last = False, False, None
    else:
        board = chess.Board(fen)
        if _tracker.board.fen() != board.fen():
            _tracker.set_position(board)
        _screen_open, _interactive = True, bool(interactive)
        _last = chess.Move.from_uci(lastmove) if lastmove else None
    return {"leds": _leds_now(), "status": _line()}


@phone.answer
def eboard_status() -> dict:
    """The status line under a board screen, and whether the board is connected and known."""
    return _status()


@phone.answer
def eboard_settings() -> dict:
    """The Settings card: its words, the buttons for the connection's state, and the saved board."""
    return _settings()


@phone.answer
def eboard_remember(address: str, name: str) -> dict:
    """Keeps the board's address and name on this phone (not synced). Returns the card."""
    db.put(ADDRESS, address)
    db.put(NAME, name)
    return _settings()


@phone.answer
def eboard_forget() -> dict:
    """Forgets the saved board, so the next connect finds any Pegasus. Returns the card."""
    db.put(ADDRESS, "")
    db.put(NAME, "")
    return _settings()


# ------------------------------------------------------------------ Chess.com

def _handoff_view(on: bool) -> dict:
    return {"banner": HANDOFF_BANNER if on else "", "button": HANDOFF_BUTTON if on else "", "on": on}


@phone.answer
def eboard_handoff(on: bool) -> dict:
    """The board is handed to the Chess.com app (on) or taken back (off). Kept on this phone only. Kotlin drops the
    Bluetooth link while it's on."""
    db.put(HANDOFF, "1" if on else "0")
    return _handoff_view(bool(on))


@phone.answer
def eboard_handoff_state() -> dict:
    """Whether the board is with the Chess.com app now, for the Train banner (same shape as eboard_handoff)."""
    return _handoff_view(db.get(HANDOFF) == "1")
