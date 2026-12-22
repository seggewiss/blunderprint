"""Lichess on the phone: the account connected once in the browser, the desktop's way (lichess.Login: Lichess's own page,
then back to the app through 127.0.0.1). The token is saved with the phone's keystore (secret.protect) and never syncs.
The browser's answer is waited for on a background thread (_spawn); the screen polls lichess_poll(). Every public
function returns a JSON string (phone.answer). No Qt here."""
from __future__ import annotations

import threading
from collections.abc import Callable

from . import db, lichess, phone

_api = lichess  # the network layer (the browser sign-in and the revoke): tests put a fake here
WAIT_S = 600    # as on the desktop: ten minutes for the browser to come back
NOT_CONNECTED = "Not connected. Puzzles still work, but results stay in this app. Playing games needs a connection."
WAITING = "Waiting for you to approve the connection on lichess.org in your browser…"
NO_ANSWER = "No answer from Lichess. Press Connect to try again."
PUZZLES_ONLY = (" This connection is for puzzles only: press Connect again and approve it on Lichess to play games in "
                "the app too.")


class _Attempt:
    """One sign-in: its Login, whether it was stopped, and the words it ended with."""

    def __init__(self, login: lichess.Login) -> None:
        self.login = login
        self.cancelled = False
        self.done = False
        self.error = ""


_attempt: _Attempt | None = None  # the last sign-in: still waiting, or the one that ended last


def _spawn(fn: Callable[..., None], *args: object) -> None:
    """Runs fn on a daemon thread (tests replace this with a direct call, or a recorder)."""
    threading.Thread(target=fn, args=args, daemon=True).start()


def _button(button_id: str, label: str) -> dict:
    return {"id": button_id, "label": label}


def _waiting() -> bool:
    return _attempt is not None and not _attempt.done


def _stop_attempt() -> None:
    if _attempt is not None and not _attempt.done:
        _attempt.cancelled = True
        _attempt.done = True


def _settings() -> dict:
    con = db.db()
    connected = lichess.connected(con)
    can_play = lichess.can_play(con)
    waiting = _waiting()
    buttons: list[dict]
    if waiting:
        text, buttons = WAITING, [_button("stop", "Stop waiting")]
    elif connected:
        text = f"Connected as {lichess.account_name(con) or '?'}."
        buttons = [_button("disconnect", "Disconnect")]
        if not can_play:
            text += PUZZLES_ONLY
            buttons.insert(0, _button("again", "Connect again"))
    else:
        text, buttons = NOT_CONNECTED, [_button("connect", "Connect Lichess")]
    error = _attempt.error if _attempt is not None and _attempt.done else ""
    if error and not waiting:
        text = f"{error}\n{text}"
    return {"title": "Lichess", "text": text, "connected": connected, "can_play": can_play, "waiting": waiting,
            "buttons": buttons}


def _wait_for_browser(attempt: _Attempt) -> None:
    """Worker thread: waits for the browser to come back with Lichess's answer, then saves the token."""
    try:
        answered = attempt.login.wait(WAIT_S, lambda: attempt.cancelled)
        if attempt.cancelled:
            return
        if not answered:
            attempt.error = NO_ANSWER
            return
        tok, user, expires = attempt.login.finish()
        con = db.connect()  # a connection of its own: the screen's one belongs to the screen's thread
        try:
            lichess.save_token(con, tok, user, expires)
            db.put("lichess_checked", "", con)  # read the puzzle rating next time
        finally:
            con.close()
    except Exception as exc:
        attempt.error = str(exc) or type(exc).__name__
    finally:
        attempt.done = True


@phone.answer
def lichess_settings() -> dict:
    """The Settings card for Lichess: its words, whether it's connected and can play games, and its buttons."""
    return _settings()


@phone.answer
def lichess_connect() -> dict:
    """Starts the sign-in. Returns the Lichess page's address: Kotlin opens it in the browser. The answer is waited for in
    the background; the screen polls lichess_poll()."""
    global _attempt
    _stop_attempt()
    login = _api.Login()
    attempt = _Attempt(login)
    _attempt = attempt
    _spawn(_wait_for_browser, attempt)
    return {"url": login.url}


@phone.answer
def lichess_poll() -> dict:
    """The card while a sign-in runs: lichess_settings plus done (the sign-in has ended) and error (its words, or '')."""
    out = _settings()
    out["done"] = not _waiting()
    out["error"] = _attempt.error if _attempt is not None and _attempt.done else ""
    return out


@phone.answer
def lichess_stop() -> dict:
    """Stop waiting for the browser: the sign-in is dropped."""
    _stop_attempt()
    return _settings()


@phone.answer
def lichess_disconnect() -> dict:
    """Disconnect: the token is revoked on Lichess (when it can be reached) and forgotten here. Puzzles still work.
    The revoke is a network call: Kotlin must not call this on the main thread."""
    _stop_attempt()
    con = db.db()
    _api.disconnect(con)
    db.put("lichess_puzzle_rating", "", con)
    return _settings()
