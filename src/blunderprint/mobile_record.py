"""Recording a game played over the DGT Pegasus (mobile_record): the start position is read from the board, both sides' moves
come from the board (or a tap on the screen), a take-back is shown on the board's lights until it's copied, and the
finished game goes into Games the way a pasted PGN does (pgnio, source "pgn": no link, so it's over the board). The
occupancy and the lights come from mobile_eboard, which the screen's position is set on. Every public function returns a
JSON string (phone.answer). No Qt here."""
from __future__ import annotations

import dataclasses
import json

import chess
import chess.pgn

from . import db, eboard, mobile_eboard, pgnio, phone

TITLE = "Record a game"
SET_UP = "Set up the start position on the board."
WAITING = "Waiting for the start position…"
START = "Start recording"
NO_BOARD = {"title": "Recording needs the Pegasus.", "buttons": [{"id": "connect", "label": "Connect"}]}
SIDES = [{"id": "white", "label": "White"}, {"id": "black", "label": "Black"}]
ILLEGAL = "That move isn't legal here."
NOTHING = "Nothing to take back."
TAKE_BACK_LIT = "Copy the take-back onto the board."
END_TITLE = "How did it end?"
RESULTS = [{"id": "1-0", "label": "1-0"}, {"id": "1/2-1/2", "label": "½-½"}, {"id": "0-1", "label": "0-1"},
           {"id": "*", "label": "Unfinished"}]
RESULT_LABELS = {r["id"]: r["label"] for r in RESULTS}
SAVE, KEEP = "Save the game", "Keep recording"
SAVED_TEXT = "It's in the Games tab now and gets analysed there."
SAVED_BUTTONS = [{"id": "open", "label": "Open the game"}, {"id": "train", "label": "Back to Train"}]
EVENT = "Over the board"
SOURCE = "pgn"          # a pasted PGN's source: no chess.com or Lichess link, so the game is over the board
YOU, NO_NAME = "You", "?"  # the player's name when Settings has none; the opponent's when none is typed
NO_GAME = "No game is being recorded."


@dataclasses.dataclass
class _Game:
    """The game being recorded: the board from the start position, with the moves played so far."""
    board: chess.Board = dataclasses.field(default_factory=chess.Board)
    takeback: bool = False    # a take-back is lit on the board: it's copied when the board matches again


_side: chess.Color = chess.WHITE   # the player's colour
_opponent = ""                     # the opponent's name, as typed
_game: _Game | None = None         # the game being recorded; None: none
_leds_sent: frozenset[int] | None = None  # the start position's lights as last sent (None: nothing sent yet)


# ------------------------------------------------------------------ the board (mobile_eboard's state)

def _connected() -> bool:
    return mobile_eboard._state == "connected"  # pyright: ignore[reportPrivateUsage]


def _occupied() -> set[int] | None:
    """The occupied squares the board reports, None until it has sent its position."""
    return mobile_eboard._tracker.occupied  # pyright: ignore[reportPrivateUsage]


def _at_start() -> bool:
    """The board shows the start position (only its pieces count: the Pegasus senses occupancy)."""
    occupied = _occupied()
    return _connected() and occupied is not None and occupied == eboard.occupancy(chess.Board())


def _hand(board: chess.Board, last: chess.Move | None) -> str:
    """The board's screen shows this position, so the next move on the board is detected. Returns the lights to copy
    (mobile_eboard's hex, '' when they haven't changed)."""
    reply = json.loads(mobile_eboard.eboard_position(board.fen(), last.uci() if last else "", True))
    return str(reply.get("leds", ""))


def _leds(lit: frozenset[int]) -> str:
    """The start position's lights in hex, when they've changed since they were last sent; '' when nothing needs sending."""
    global _leds_sent
    if lit == _leds_sent:
        return ""
    _leds_sent = lit
    return eboard.leds_command(lit).hex()


# ------------------------------------------------------------------ the words of the screens

def _screen() -> dict:
    """The Record screen before a game: the colour you play, the opponent, the wait for the start position and Start."""
    connected = _connected()
    at_start = _at_start()
    occupied = _occupied()
    differs = (occupied ^ eboard.occupancy(chess.Board())) if connected and occupied is not None else set()
    return {
        "title": TITLE,
        "text": SET_UP,
        "sides": SIDES,
        "side": "white" if _side == chess.WHITE else "black",
        "opponent": _opponent,
        "waiting": "" if at_start else WAITING,
        "start": {"label": START, "enabled": at_start},
        "leds": _leds(frozenset(differs)) if connected else "",
        "no_board": None if connected else NO_BOARD,
    }


def _moves(board: chess.Board) -> list[str]:
    """The moves so far, numbered as in a score: '1. e4', '1... e5'."""
    out: list[str] = []
    replay = chess.Board()
    for move in board.move_stack:
        number = replay.fullmove_number
        dots = "." if replay.turn == chess.WHITE else "..."
        out.append(f"{number}{dots} {replay.san(move)}")
        replay.push(move)
    return out


def _need() -> _Game:
    if _game is None:
        raise ValueError(NO_GAME)
    return _game


def _view(g: _Game, note: str = "", leds: str = "") -> dict:
    """The game as the phone shows it: the board (your colour at the bottom), the moves, whose move it is, the buttons."""
    board = g.board
    if g.takeback and _occupied() == eboard.occupancy(board):
        g.takeback = False  # the take-back is copied
    last = board.peek() if board.move_stack else None
    turn = "White to move." if board.turn == chess.WHITE else "Black to move."
    status = " ".join(part for part in (note, turn, TAKE_BACK_LIT if g.takeback else "") if part)
    return {
        "board": phone.board_view(board, _side, last, interactive=True),
        "moves": _moves(board),
        "status": status,
        "buttons": [{"id": "takeback", "label": "Take back", "enabled": bool(board.move_stack)},
                    {"id": "end", "label": "End the game", "enabled": True}],
        "leds": leds,
    }


def _pgn(board: chess.Board, result: str, white: str, black: str) -> chess.pgn.Game:
    """The game as PGN: the start position and the moves, with the headers Games shows (Event, Date, the names, Result)."""
    game = chess.pgn.Game()
    game.headers["Event"] = EVENT
    game.headers["Date"] = db.today().replace("-", ".")
    game.headers["White"] = white
    game.headers["Black"] = black
    game.headers["Result"] = result
    node: chess.pgn.GameNode = game
    for move in board.move_stack:
        node = node.add_variation(move)
    return game


# ------------------------------------------------------------------ the public functions

@phone.answer
def record_screen() -> dict:
    """The Record screen before the game: who you play, the opponent's name, the wait for the start position (its squares
    are lit until it stands), and the Start button."""
    return _screen()


@phone.answer
def record_set(field: str, value: str) -> dict:
    """Sets the colour you play (side: white or black) or the opponent's name (opponent). Returns the Record screen."""
    global _side, _opponent
    if field == "side":
        if value not in ("white", "black"):
            raise ValueError("You play White or Black.")
        _side = chess.WHITE if value == "white" else chess.BLACK
    elif field == "opponent":
        _opponent = str(value or "").strip()
    else:
        raise ValueError(f"The record screen has no {field}.")
    return _screen()


@phone.answer
def record_begin() -> dict:
    """Starts recording when the board shows the start position. Without the start position, or without the Pegasus, the
    Record screen again (its start button is then disabled, or the no_board card shows). While a game is being recorded
    it returns the game's view as it is now (the take-back is copied once the pieces match)."""
    global _game, _leds_sent
    if _game is not None:
        return _view(_game)
    if not _at_start():
        return _screen()
    _game = _Game()
    _leds_sent = None
    return _view(_game, leds=_hand(_game.board, None))


@phone.answer
def record_move(uci: str) -> dict:
    """A move of either side, from the board (eboard_detect) or a tap on the screen. A legal move is played and the board
    follows; an illegal one changes nothing and the status says so."""
    g = _need()
    try:
        move = chess.Move.from_uci(uci)
    except ValueError:
        return _view(g, note=ILLEGAL)
    if move not in g.board.legal_moves:
        return _view(g, note=ILLEGAL)
    g.board.push(move)
    g.takeback = False
    return _view(g, leds=_hand(g.board, move))


@phone.answer
def record_takeback() -> dict:
    """Takes back the last move. The board's lights show the take-back until the pieces are moved back."""
    g = _need()
    if not g.board.move_stack:
        return _view(g, note=NOTHING)
    g.board.pop()
    g.takeback = True
    last = g.board.peek() if g.board.move_stack else None
    return _view(g, leds=_hand(g.board, last))


@phone.answer
def record_end() -> dict:
    """How the game ended: the results to choose from, then Save the game (or Keep recording, back to the game)."""
    _need()
    return {"title": END_TITLE, "results": RESULTS, "save": SAVE, "keep": KEEP}


@phone.answer
def record_stop() -> dict:
    """Leaves the Record screen without saving: the game in progress is forgotten, the board's screen closes and the
    lights go off (leds: the command to send, as eboard_session's leds_off)."""
    global _game, _leds_sent
    _game, _leds_sent = None, None
    mobile_eboard.eboard_position("", "", False)
    return {"leds": eboard.LEDS_OFF.hex()}


@phone.answer
def record_save(result: str) -> dict:
    """Saves the game to Games, over the board, with the result chosen ('1-0', '1/2-1/2', '0-1' or '*'). The player's name is
    the first Settings name (or 'You'), the opponent's the typed name (or '?'). Returns the saved card with the game's id;
    Kotlin then schedules the game's analysis."""
    global _game, _opponent, _leds_sent
    g = _need()
    if result not in RESULT_LABELS:
        raise ValueError("Choose how the game ended.")
    if not g.board.move_stack:
        raise ValueError("Play at least one move before saving the game.")
    con = db.db()
    names = db.usernames(con)
    you = names[0] if names else YOU
    opponent = _opponent or NO_NAME
    white, black = (you, opponent) if _side == chess.WHITE else (opponent, you)
    side = "white" if _side == chess.WHITE else "black"
    rec = pgnio.record(_pgn(g.board, result, white, black), names, SOURCE, forced_color=side)
    game_id = pgnio.store(con, rec)
    con.commit()
    if game_id is None:  # saved before: the game is there already
        row = con.execute("SELECT id FROM games WHERE hash=?", (rec["hash"],)).fetchone()
        game_id = row[0] if row else None
    _game, _opponent, _leds_sent = None, "", None
    mobile_eboard.eboard_position("", "", False)  # the board's screen is closed: its lights go off
    return {"title": f"Saved: {white} – {black}, {RESULT_LABELS[result]}", "text": SAVED_TEXT, "game_id": game_id,
            "buttons": SAVED_BUTTONS}
