"""Train › Play on the phone: a real game on Lichess (someone on Lichess, a friend, or the Lichess computer), played on the
screen or the Pegasus. Looking for an opponent and the game itself run on background threads (_spawn). They change one
game under a lock, and the screen polls play_view(). A finished game goes into the Games tab the way the PC does it, and
no engine runs during a game. Every public function returns a JSON string (phone.answer). No Qt here."""
from __future__ import annotations

import dataclasses
import json
import math
import sqlite3
import threading
import time
from collections.abc import Callable
from typing import cast

import chess

from . import db, lichess, phone, play

_api = lichess  # the network layer (seeks, challenges, the game stream and its moves): tests put a fake here

CLOCKS = ["10+5", "15+10", "30+0"]
DEFAULT_CLOCK = "15+10"
COLOURS = [{"id": "random", "label": "Random"}, {"id": "white", "label": "White"}, {"id": "black", "label": "Black"}]
BUTTON_LABELS = {"seek": "Find an opponent", "friend": "Send the challenge", "ai": "Start the game"}
SCREEN_TITLE = "Play on Lichess"
SCREEN_TEXT = ("Real games on Lichess, here in the app. No engine help while you play: Stockfish looks at the game after "
               "it ends.")
NEED_CONNECT = "Playing games needs a Lichess connection."
NEED_APPROVE = "Press Connect again in Settings and approve playing games on Lichess first."
CONNECT_FIRST = "Connect your Lichess account in Settings first."
CHESSCOM = {"title": "Play on Chess.com",
            "text": "Hands the Pegasus to the Chess.com app; take it back here with one tap.",
            "button": "Play on Chess.com"}
ACTIONS = {"draw": "draw/yes", "resign": "resign", "abort": "abort", "claim": "claim-victory"}
LOW_MS = 60_000  # the clock turns red under a minute
OVER_TEXT = ("It's in the Games tab now and gets analysed there. Next: write down your own thoughts on the game first, "
             "then look at the engine. No rematch on tilt.")
NOT_IMPORTED = "It couldn't be read: sync Lichess in the Games tab."
BROKE_OFF = "The connection to Lichess broke off."
RECONNECTING = "The connection to Lichess broke off. Reconnecting… (your clock keeps running)"
RESEEK_S = 4.0       # a seek that ended without a game is posted again after this
JOIN_DELAY_S = 3.0   # an accepted challenge's game is joined this long after, if the event stream hasn't brought it
EVENT_RETRY_S = 3.0
EVENT_RETRIES = 5
GAME_RETRIES = 5
PGN_TRIES = 4
PGN_WAIT_S = 1.5
ONGOING_EVERY_S = 60.0


@dataclasses.dataclass
class _Over:
    """How a finished game ends on the screen: its result, the sentence under it, and its id in Games (None: not kept)."""
    result: str
    text: str
    game_id: int | None


_lock = threading.RLock()  # guards everything below: the workers and the screen's calls both change it
_state = "idle"           # idle, waiting (for an opponent), playing, over
_gen = 0                  # counts the waits: a worker from an older wait stops
_wait_for = -1            # the wait whose seek or challenge loop has been started
_session: play.PlaySession | None = None  # the setup of the wait or the game
_game: play.LiveGame | None = None
_over: _Over | None = None
_logged = ""              # the plan's sentence for the game ('12 min of play logged for today.')
_minutes = 0.0            # how long the game took, for the plan
_started = 0.0            # time.time() when the game began
_wait_started = 0.0       # time.monotonic() when the wait began
_problem = ""             # why the setup didn't start: shown on the setup screen
_warning = ""             # trouble during the game: shown on the game screen
_challenge_id = ""        # the challenge to a friend (its game id once accepted)
_claim_at: float | None = None  # time.monotonic() from which a claim of victory is allowed
_tok = ""                 # the Lichess token for this game
_me = ""                  # the player's Lichess name
_streams: dict[str, lichess.Stream] = {}  # the open streams by name: events, wait, game
_ongoing: list[dict] = []  # the games going on, as /api/account/playing lists them
_ongoing_checked = -1e9   # time.monotonic() of the last look


def _spawn(fn: Callable[..., None], *args: object) -> None:
    """Runs fn on a daemon thread (tests replace this with a direct call, or a recorder)."""
    threading.Thread(target=fn, args=args, daemon=True).start()


# ------------------------------------------------------------------ small helpers

def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _color_of(value: object) -> str | None:
    if isinstance(value, str) and value in ("white", "black"):
        return value
    return None


def _level(value: object) -> int:
    """The computer's level 1-8 (3 when it isn't a number)."""
    if isinstance(value, bool):
        return 3
    if isinstance(value, (int, float)):
        return max(1, min(8, int(value)))
    if isinstance(value, str) and value.strip().isdigit():
        return max(1, min(8, int(value)))
    return 3


def _options(text: str) -> dict[str, object]:
    raw: object = json.loads(text or "{}")
    if not isinstance(raw, dict):
        raise ValueError("The game's options must be an object.")
    return cast("dict[str, object]", raw)


def _legal_move(board: chess.Board, uci: str) -> chess.Move:
    try:
        move = chess.Move.from_uci(uci)
    except ValueError:
        raise ValueError("That move isn't legal here.") from None
    if move not in board.legal_moves:
        raise ValueError("That move isn't legal here.")
    return move


def _forget_token(exc: Exception) -> None:
    """Lichess no longer takes the connection (or not for games): the token is forgotten, or only the play permission.
    Called from a worker, so it has a database connection of its own."""
    if not isinstance(exc, (lichess.NotConnected, lichess.MissingScope)):
        return
    con = db.connect()
    try:
        if isinstance(exc, lichess.NotConnected):
            lichess.forget(con)
        else:
            lichess.lost_play_scope(con)
    finally:
        con.close()


# ------------------------------------------------------------------ the streams and the lock

def _close(name: str) -> None:
    stream = _streams.pop(name, None)
    if stream is not None:
        stream.close()


def _keep(name: str, stream: lichess.Stream, live: Callable[[], bool]) -> bool:
    """Remembers a stream, so a stop can close it. A stream nobody wants any more is closed at once (False)."""
    with _lock:
        if not live():
            stream.close()
            return False
        _streams[name] = stream
        return True


def _waiting_at(gen: int) -> bool:
    with _lock:
        return _state == "waiting" and _gen == gen


def _playing_game(game_id: str) -> bool:
    with _lock:
        return _state == "playing" and _game is not None and _game.id == game_id


def _stop_waiting_locked() -> None:
    """Caller holds the lock: whatever is waiting stops (its streams close; Lichess drops the seek or the challenge)."""
    global _gen, _state
    _gen += 1
    _close("events")
    _close("wait")
    if _state == "waiting":
        _state = "idle"


def _wait_failed(gen: int, msg: str) -> None:
    """The wait ends, and the setup screen says why."""
    global _problem
    with _lock:
        if not _waiting_at(gen):
            return
        _stop_waiting_locked()
        _problem = msg


def _failed(gen: int, exc: Exception) -> None:
    """A start or a wait that Lichess didn't take: the setup screen says why."""
    _forget_token(exc)
    _wait_failed(gen, str(exc) or type(exc).__name__)


def _enter_game_locked(game_id: str, color_name: str | None, tok: str) -> None:
    """Caller holds the lock: the game goes on the screen. The caller starts its stream."""
    global _game, _state, _claim_at, _warning, _started, _over, _logged, _problem, _tok
    color = chess.WHITE if color_name == "white" else chess.BLACK if color_name == "black" else None
    _game = play.LiveGame(id=game_id, color=color)
    _state, _claim_at, _warning, _over, _logged, _problem = "playing", None, "", None, "", ""
    _started, _tok = time.time(), tok


def _join(gen: int, game_id: str, color_name: str | None) -> None:
    """The game a wait was for has started (or was accepted): the screen shows it, and its stream opens."""
    with _lock:
        if not _waiting_at(gen):
            return
        _stop_waiting_locked()
        tok = _tok
        _enter_game_locked(game_id, color_name, tok)
    _spawn(_game_loop, game_id, tok)


def _warn(game_id: str, text: str) -> None:
    """Trouble on the game screen. The game goes on; the clock keeps running on Lichess."""
    global _warning
    with _lock:
        if _playing_game(game_id):
            _warning = text


def _snapshot() -> dict:
    with _lock:
        return _view()


# ------------------------------------------------------------------ the screen's view

def _waiting_text() -> str:
    if _state != "waiting" or _session is None:
        return ""
    secs = int(time.monotonic() - _wait_started)
    stamp = f"{secs // 60}:{secs % 60:02d}"
    if _session.opponent == "seek":
        return f"Looking for an opponent… {stamp}"
    if _session.opponent == "friend":
        return f"Waiting for {_session.friend} to accept… {stamp}"
    return "Starting the game…"


def _side(g: play.LiveGame | None, color: chess.Color | None) -> dict:
    """One player's name, clock, and whether the clock is low (under a minute)."""
    if g is None or color is None:
        return {"name": "", "clock": "", "low": False}
    ms = g.clock_ms(color)
    clock = play.fmt_clock(ms) if (g.initial_ms or ms) else "–"
    return {"name": g.name(color), "clock": clock, "low": bool(g.initial_ms) and ms < LOW_MS}


def _status(g: play.LiveGame) -> phone.Spans:
    """The line under the board, in the desktop's words (ui/play_tab.py _turn_text)."""
    if _state == "over":
        if _over is None:
            return phone.spans(("b", g.result_text()), ("", " Getting the game from Lichess…"))
        return phone.spans(("b", _over.result), ("", f" {_logged}" if _logged else ""))
    if _warning:
        return phone.spans(("serious", _warning))
    if g.color is None or not g.white:
        return phone.spans("Connecting to the game…")
    if g.pending:
        return phone.spans("Sending your move…")
    if g.my_turn:
        parts: list[tuple[str, str]] = [("b", "Your move.")]
        left = g.first_move_left()
        if left is not None and len(g.moves) < 2:
            parts.append(("", f" Make your first move within {math.ceil(left / 1000)} s, or Lichess aborts the game."))
        return phone.spans(*parts)
    if g.offer("draw", mine=True):
        return phone.spans(f"You offered a draw. Waiting for {g.opponent}…")
    return phone.spans(f"Waiting for {g.opponent}…")


def _offer(g: play.LiveGame) -> dict | None:
    """The opponent's offer waiting for an answer: a draw or a takeback."""
    if _state != "playing" or g.color is None:
        return None
    if g.offer("draw", mine=False):
        return {"text": "Your opponent offers a draw.", "accept": "Accept", "decline": "Decline", "kind": "draw"}
    if g.offer("takeback", mine=False):
        return {"text": "Your opponent asks to take back their last move.", "accept": "Accept", "decline": "Decline",
                "kind": "takeback"}
    return None


def _buttons(g: play.LiveGame) -> list[dict]:
    """The game's buttons. Before two moves the game can only be aborted; a claim shows once the opponent has left."""
    if _state != "playing" or g.color is None:
        return []
    abortable = len(g.server_moves) < 2
    out = [{"id": "draw", "label": "Offer draw",
            "enabled": not abortable and g.opponent_human and not g.offer("draw", mine=True)},
           {"id": "abort", "label": "Abort", "enabled": True} if abortable
           else {"id": "resign", "label": "Resign", "enabled": True}]
    if _claim_at is not None:
        wait = math.ceil(_claim_at - time.monotonic())
        out.append({"id": "claim", "label": f"Claim victory in {wait} s" if wait > 0 else "Claim victory",
                    "enabled": wait <= 0})
    out.append({"id": "website", "label": "Open on Lichess", "enabled": True})
    return out


def _notification(g: play.LiveGame) -> dict:
    """The notification shown while a game runs: whose move, and the clock of the side to move."""
    if _state != "playing" or g.color is None:
        return {"title": "", "text": ""}
    clock = play.fmt_clock(g.clock_ms(g.board.turn))
    text = f"Your move · {clock}" if g.my_turn else f"{g.opponent} to move · {clock}"
    return {"title": f"Lichess game against {g.opponent}", "text": text}


def _over_dict() -> dict | None:
    if _over is None:
        return None
    return {"result": _over.result, "text": _over.text, "game_id": _over.game_id}


def _view() -> dict:
    """The screen as it is now. Call with the lock held."""
    out: dict = {"state": _state, "waiting_text": _waiting_text(), "board": None, "me": _side(None, None),
                 "opp": _side(None, None), "status": [], "offer": None, "buttons": [], "over": _over_dict(),
                 "notification": {"title": "", "text": ""}, "url": ""}
    if _state == "idle":
        out["status"] = phone.spans(("serious", _problem)) if _problem else []
        return out
    g = _game
    if g is None or _state == "waiting":
        return out
    orientation = g.color if g.color is not None else chess.WHITE
    last = g.board.peek() if g.board.move_stack else None
    interactive = _state == "playing" and bool(g.white) and g.my_turn and not g.pending
    out["url"] = f"https://lichess.org/{g.id}"
    out["me"] = _side(g, g.color)
    out["opp"] = _side(g, None if g.color is None else not g.color)
    out["board"] = phone.board_view(g.board, orientation, last, [], interactive)
    out["status"] = _status(g)
    out["offer"] = _offer(g)
    out["buttons"] = _buttons(g)
    out["notification"] = _notification(g)
    return out


# ------------------------------------------------------------------ the setup

def _resume_view() -> dict | None:
    """The game that's still going on (from Lichess's list), when the setup is showing."""
    if _state not in ("idle", "over") or not _ongoing:
        return None
    game = _ongoing[0]
    opp = (game.get("opponent") or {}).get("username") or "your opponent"
    left = game.get("secondsLeft")
    mins = f", {left // 60} min left on your clock" if isinstance(left, int) else ""
    turn = "your move" if game.get("isMyTurn") else "their move"
    return {"text": f"A game against {opp} is still going on ({turn}{mins}).", "button": "Continue it"}


def _fetch_ongoing(tok: str) -> None:
    """Worker thread: the games going on now, for the resume line."""
    global _ongoing
    try:
        games = _api.playing(tok)
    except Exception as exc:
        _forget_token(exc)
        return
    with _lock:
        _ongoing = [g for g in games if lichess.playable(g)]


def _refresh_ongoing(force: bool = False) -> None:
    """Asks Lichess for the games going on, in the background, at most once a minute."""
    global _ongoing_checked
    con = db.db()
    if not lichess.can_play(con) or _state not in ("idle", "over"):
        return
    if not force and time.monotonic() - _ongoing_checked < ONGOING_EVERY_S:
        return
    _ongoing_checked = time.monotonic()
    tok = lichess.token(con)
    if tok:
        _spawn(_fetch_ongoing, tok)


@phone.answer
def play_screen() -> dict:
    """The Play setup: its words and options, the card for signing in or approving games, and the game still going on."""
    con = db.db()
    signed_in = lichess.connected(con)
    can_play = lichess.can_play(con)
    _refresh_ongoing()
    need: dict | None = None
    if not signed_in:
        need = {"text": NEED_CONNECT, "button": "Connect Lichess"}
    elif not can_play:
        need = {"text": NEED_APPROVE, "button": "Connect again"}
    return {
        "signed_in": signed_in,
        "can_play": can_play,
        "need": need,
        "resume": _resume_view(),
        "title": SCREEN_TITLE,
        "text": SCREEN_TEXT,
        "opponents": [{"id": key, "label": label} for key, label in play.OPPONENTS.items()],
        "clocks": CLOCKS,
        "default_clock": DEFAULT_CLOCK,
        "colours": COLOURS,
        "buttons": BUTTON_LABELS,
        "chesscom": CHESSCOM,
    }


@phone.answer
def play_start(options_json: str) -> dict:
    """Starts a game. Options: {"opponent": "seek"|"friend"|"ai", "clock": "15+10", "rated": true, "friend": "name",
    "level": 1-8, "colour": "random"|"white"|"black"}. Returns the screen."""
    opts = _options(options_json)
    opponent = _text(opts.get("opponent", "seek")) or "seek"
    if opponent not in play.OPPONENTS:
        raise ValueError("Choose someone on Lichess, a friend or the Lichess computer.")
    found = play.clock_in(_text(opts.get("clock", DEFAULT_CLOCK)))
    if found is None:
        raise ValueError("Choose a clock such as 10+5 or 15+10.")
    minutes, increment = found
    colour = _text(opts.get("colour", "random")) or "random"
    if colour not in ("random", "white", "black"):
        raise ValueError("Choose a colour: random, white or black.")
    session = play.PlaySession(minutes=minutes, increment=increment, opponent=opponent,
                               rated=opts.get("rated", True) is not False, color=colour,
                               friend=_text(opts.get("friend", "")).strip(), level=_level(opts.get("level", 3)),
                               title="Game", why="")
    return _begin(session)


def _begin(s: play.PlaySession) -> dict:
    """Starts looking for an opponent (or the game against the Lichess computer), after the setup's checks."""
    global _state, _session, _tok, _me, _wait_started, _problem, _challenge_id, _game, _over, _logged, _warning
    global _claim_at
    con = db.db()
    with _lock:
        if _state == "playing":
            return _view()
        tok = lichess.token(con)
        if not tok:
            problem = CONNECT_FIRST
        elif not lichess.can_play(con):
            problem = NEED_APPROVE
        else:
            problem = s.problem()
        if problem:
            _stop_waiting_locked()
            if _state != "over":
                _state = "idle"
            _problem = problem
            return _view()
        _stop_waiting_locked()
        _state, _session, _tok, _me = "waiting", s, tok, lichess.account_name(con)
        _game, _over, _logged, _warning, _claim_at = None, None, "", "", None
        _problem, _challenge_id = "", ""
        _wait_started = time.monotonic()
        gen = _gen
    if s.opponent == "ai":
        _spawn(_start_ai, gen, tok, s)
    else:
        _spawn(_event_loop, gen, tok, s)
    return _snapshot()


@phone.answer
def play_resume() -> dict:
    """Continues the game that's still going on (the setup's resume line)."""
    global _me, _session
    con = db.db()
    tok = lichess.token(con)
    with _lock:
        if _state not in ("idle", "over") or not _ongoing or not tok:
            return _view()
        info = _ongoing.pop(0)
        game_id = _text(info.get("gameId") or info.get("id"))
        if not game_id:
            return _view()
        _session, _me = None, lichess.account_name(con)
        _enter_game_locked(game_id, _color_of(info.get("color")), tok)
    _spawn(_game_loop, game_id, tok)
    return _snapshot()


@phone.answer
def play_stop() -> dict:
    """Stop looking for an opponent: the seek or the challenge is cancelled."""
    global _problem
    with _lock:
        if _state == "waiting":
            _stop_waiting_locked()
            _problem = ""
        return _view()


@phone.answer
def play_new() -> dict:
    """Back to the setup after a game (the game itself stays in Games)."""
    global _state, _game, _over, _logged, _warning, _problem
    with _lock:
        if _state == "over":
            _state, _game, _over, _logged, _warning, _problem = "idle", None, None, "", "", ""
    _refresh_ongoing(force=True)
    return _snapshot()


@phone.answer
def play_view() -> dict:
    """The game screen as it is now: the state, board, clocks, status, offer, buttons and notification. Kotlin polls it:
    every 300 ms on the screen, every second in the foreground service."""
    return _snapshot()


# ------------------------------------------------------------------ looking for an opponent (worker threads)

def _start_ai(gen: int, tok: str, s: play.PlaySession) -> None:
    """Worker thread: the game against the Lichess computer starts at once."""
    try:
        game = _api.challenge_ai(tok, s.level, s.minutes, s.increment, s.color)
    except Exception as exc:
        _failed(gen, exc)
        return
    game_id = _text(game.get("id") or game.get("gameId"))
    if not game_id:
        _wait_failed(gen, "Lichess didn't start the game.")
        return
    _join(gen, game_id, _color_of(game.get("player") or game.get("color")))


def _start_wait_once(gen: int, tok: str, s: play.PlaySession) -> None:
    """Starts the seek or the challenge once for this wait, after the event stream is open (as the PC does it)."""
    global _wait_for
    with _lock:
        if _wait_for == gen or not _waiting_at(gen):
            return
        _wait_for = gen
    _spawn(_wait_loop, gen, tok, s)


def _on_event(gen: int, s: play.PlaySession, obj: dict) -> None:
    """One event from Lichess: a game that started (ours when this app can play it), or a friend who declined."""
    kind = obj.get("type")
    if kind == "gameStart":
        game = obj.get("game")
        if isinstance(game, dict):
            game_id = _text(game.get("gameId") or game.get("id"))
            if game_id and lichess.playable(game):
                _join(gen, game_id, _color_of(game.get("color")))
    elif kind == "challengeDeclined" and s.opponent == "friend":
        challenge = obj.get("challenge")
        ch: dict = challenge if isinstance(challenge, dict) else {}
        if not _challenge_id or ch.get("id") in (None, _challenge_id):
            reason = _text(ch.get("declineReason"))
            _wait_failed(gen, f"{s.friend} declined the challenge" + (f": {reason}" if reason else "."))


def _event_loop(gen: int, tok: str, s: play.PlaySession) -> None:
    """Worker thread: Lichess's event stream, where a game starts (also one a friend accepted). The seek or the challenge
    is posted once the stream is open. A stream that breaks off is opened again a few times."""
    tries = 0
    while _waiting_at(gen):
        stream = _api.event_stream(tok)
        if not _keep("events", stream, lambda: _waiting_at(gen)):
            return
        try:
            stream.open()
            _start_wait_once(gen, tok, s)
            for obj in stream:
                if obj is not None and _waiting_at(gen):
                    _on_event(gen, s, obj)
        except Exception as exc:
            if not _waiting_at(gen):
                return
            if isinstance(exc, (lichess.NotConnected, lichess.MissingScope, lichess.Refused)):
                _failed(gen, exc)
                return
        if not _waiting_at(gen):
            return
        tries += 1
        if tries > EVENT_RETRIES:
            _wait_failed(gen, f"{BROKE_OFF} Press Find an opponent to try again.")
            return
        time.sleep(EVENT_RETRY_S)


def _on_wait_item(gen: int, s: play.PlaySession, obj: dict) -> bool:
    """One item of a challenge's stream. True when the wait is over (accepted, declined or cancelled)."""
    global _challenge_id
    if "done" in obj:
        if obj.get("done") == "accepted":
            time.sleep(JOIN_DELAY_S)
            if _challenge_id:
                _join(gen, _challenge_id, None)
            else:
                _wait_failed(gen, "Lichess didn't start the game.")
            return True
        what = "declined" if obj.get("done") == "declined" else "cancelled"
        _wait_failed(gen, f"{s.friend} {what} the challenge.")
        return True
    challenge = obj.get("challenge")
    ch: dict = challenge if isinstance(challenge, dict) else obj
    if ch.get("id"):
        _challenge_id = _text(ch.get("id"))
    return False


def _wait_loop(gen: int, tok: str, s: play.PlaySession) -> None:
    """Worker thread: the seek in the lobby, or the challenge to a friend. A seek that ends without a game is posted again."""
    while _waiting_at(gen):
        if s.opponent == "seek":
            stream = _api.seek_stream(tok, s.minutes, s.increment, s.is_rated, s.color)
        else:
            stream = _api.challenge_stream(tok, s.friend, s.minutes, s.increment, s.is_rated, s.color)
        if not _keep("wait", stream, lambda: _waiting_at(gen)):
            return
        try:
            stream.open()
            for obj in stream:
                if obj is not None and _waiting_at(gen) and _on_wait_item(gen, s, obj):
                    return
        except Exception as exc:
            if _waiting_at(gen):
                _failed(gen, exc)
            return
        if not _waiting_at(gen):
            return
        if s.opponent == "seek":
            time.sleep(RESEEK_S)
            continue
        if _challenge_id:
            time.sleep(JOIN_DELAY_S)
            _join(gen, _challenge_id, None)
        else:
            _wait_failed(gen, "The challenge ended without an answer.")
        return


# ------------------------------------------------------------------ the game (worker threads)

def _game_error(game_id: str, exc: Exception) -> bool:
    """Shows what stopped the game's stream. True when there's no point in opening it again."""
    if isinstance(exc, lichess.Refused):
        _warn(game_id, f"Lichess won't show this game: {exc}")
        return True
    if isinstance(exc, (lichess.NotConnected, lichess.MissingScope)):
        _forget_token(exc)
        _warn(game_id, "The game goes on on Lichess: open it there to finish it.")
        return True
    return False


def _game_loop(game_id: str, tok: str) -> None:
    """Worker thread: the game's stream. Its first report is the whole game; a stream that's cut off is opened again."""
    failures = 0
    while _playing_game(game_id):
        stream = _api.game_stream(tok, game_id)
        if not _keep("game", stream, lambda: _playing_game(game_id)):
            return
        got = False
        try:
            stream.open()
            for obj in stream:
                if obj is not None and _playing_game(game_id):
                    got = True
                    _on_game_item(game_id, obj)
        except Exception as exc:
            if not _playing_game(game_id) or _game_error(game_id, exc):
                return
        if not _playing_game(game_id):
            return
        failures = 0 if got else failures + 1
        if failures > GAME_RETRIES:
            _warn(game_id, "The connection to Lichess broke off. Open the game on Lichess to finish it.")
            return
        _warn(game_id, RECONNECTING)
        time.sleep(min(10.0, 2.0 * max(1, failures)))


def _on_game_item(game_id: str, obj: dict) -> None:
    """One report of the game's stream, put into the game under the lock. A finished game goes to _game_over."""
    global _claim_at, _warning
    with _lock:
        g = _game
        if g is None or g.id != game_id or _state != "playing":
            return
        kind = obj.get("type")
        if kind == "gameFull":
            g.apply_full(obj, _me)
            _warning = ""
        elif kind == "gameState":
            g.apply_state(obj)
            _warning = ""
        elif kind == "opponentGone":
            secs = obj.get("claimWinInSeconds")
            if obj.get("gone"):
                _claim_at = time.monotonic() + (float(secs) if isinstance(secs, (int, float)) else 0.0)
            else:
                _claim_at = None
        over = g.over
    if over:
        _game_over(game_id)


def _game_over(game_id: str) -> None:
    """The game has ended: its stream closes, and the game goes to the Games tab in the background."""
    global _state, _over, _minutes, _claim_at
    with _lock:
        g = _game
        if g is None or g.id != game_id or _state != "playing":
            return
        _state, _claim_at = "over", None
        _minutes = (time.time() - _started) / 60
        _close("game")
        if g.aborted:
            _over = _Over(g.result_text(), "", None)
            return
        tok = _tok
    _spawn(_finish_game, game_id, tok)


def _fetch_pgn(game_id: str, tok: str) -> str:
    """The finished game as PGN. Lichess may need a moment before the export shows the result."""
    pgn = ""
    for attempt in range(PGN_TRIES):
        pgn = _api.export_pgn(game_id, tok)
        if "[Result" in pgn and '[Result "*"]' not in pgn:
            break
        if attempt < PGN_TRIES - 1:
            time.sleep(PGN_WAIT_S)
    return pgn


def _store_game(con: sqlite3.Connection, g: play.LiveGame, s: play.PlaySession | None, minutes: float, game_id: str,
                tok: str) -> tuple[_Over, str]:
    """The finished game into the Games tab (its PGN from Lichess), and the plan's time logged. Returns the over screen
    and the plan's sentence."""
    result = g.result_text()
    try:
        pgn = _fetch_pgn(game_id, tok)
    except Exception as exc:
        logged = play.log_game(con, s, g, minutes)
        text = f"Couldn't get the game from Lichess ({exc}). Press Sync games in the Games tab later."
        return _Over(result, text, None), logged
    kept = play.import_game(con, pgn, g.color)
    logged = play.log_game(con, s, g, minutes)
    return _Over(result, OVER_TEXT if kept is not None else NOT_IMPORTED, kept), logged


def _finish_game(game_id: str, tok: str) -> None:
    """Worker thread: the finished game goes into the Games tab, and the over screen gets its words."""
    global _over, _logged
    with _lock:
        g, s, minutes = _game, _session, _minutes
    if g is None or g.id != game_id:
        return
    con = db.connect()  # a connection of its own: the screen's one belongs to the screen's thread
    try:
        over, logged = _store_game(con, g, s, minutes, game_id, tok)
    finally:
        con.close()
    with _lock:
        if _game is g:
            _over, _logged = over, logged


# ------------------------------------------------------------------ the moves, the actions and the offers

@phone.answer
def play_move(uci: str) -> dict:
    """Your move on the board or the screen, in uci. It shows at once and goes to Lichess in the background; Lichess's
    refusal takes it back and says why."""
    with _lock:
        g = _game
        if _state != "playing" or g is None or not g.white or not g.my_turn or g.pending:
            return _view()
        move = _legal_move(g.board, uci)
        san = g.board.san(move)
        sent = g.push_local(move)
        game_id, tok = g.id, _tok
    _spawn(_send_move, game_id, tok, sent, san)
    return _snapshot()


def _send_move(game_id: str, tok: str, uci: str, san: str) -> None:
    """Worker thread: the move goes to Lichess."""
    try:
        _api.send_move(tok, game_id, uci)
    except Exception as exc:
        _forget_token(exc)
        _move_failed(game_id, san, exc)


def _move_failed(game_id: str, san: str, exc: Exception) -> None:
    """Lichess refused the move: it's taken back on the screen, and the reason is shown."""
    global _warning
    with _lock:
        g = _game
        if g is None or g.id != game_id or _state != "playing":
            return
        g.rollback()
        _warning = f"Lichess didn't take {san}: {exc}"


@phone.answer
def play_action(action_id: str) -> dict:
    """A game button: 'draw' (offer a draw), 'resign', 'abort', 'claim' (victory once the opponent has left), or 'website'
    (no call needed: the screen opens url). Resign asks first on the screen."""
    with _lock:
        g = _game
        if _state != "playing" or g is None or action_id == "website":
            return _view()
        if action_id not in ACTIONS:
            raise ValueError(f"Unknown action: {action_id}")
        game_id, tok, action = g.id, _tok, ACTIONS[action_id]
    _spawn(_do_action, game_id, tok, action)
    return _snapshot()


@phone.answer
def play_offer(kind: str, accept: bool) -> dict:
    """Your answer to the opponent's offer: kind 'draw' or 'takeback', accept True or False."""
    if kind not in ("draw", "takeback"):
        raise ValueError(f"Unknown offer: {kind}")
    with _lock:
        g = _game
        if _state != "playing" or g is None or g.color is None:
            return _view()
        g.offers[("w" if (not g.color) == chess.WHITE else "b") + kind] = False  # the opponent's offer is answered
        game_id, tok = g.id, _tok
    _spawn(_do_action, game_id, tok, f"{kind}/{'yes' if accept else 'no'}")
    return _snapshot()


def _do_action(game_id: str, tok: str, action: str) -> None:
    """Worker thread: one game action (a draw, resign, abort, claim, or an answer to an offer)."""
    try:
        _api.game_action(tok, game_id, action)
    except Exception as exc:
        _forget_token(exc)
        _warn(game_id, str(exc) or type(exc).__name__)
