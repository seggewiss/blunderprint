"""The Endgames tab on the phone: the topics, one attempt at a time, and the session's counts. Every public function
returns a JSON string (phone.answer). The words come from endgames.py and the play from endgame_play.Attempt, so the
phone says what the desktop says. No Qt here."""
from __future__ import annotations

import sqlite3
import time

from . import db, endgame_play, endgames, phone

REPLY_DELAY_MS = 400  # the opponent's move comes this long after yours, so you see your own move land

_attempt: endgame_play.Attempt | None = None
_session = [0, 0]                    # attempts, solved: since the last "Done for today"
_session_start: float | None = None  # monotonic time of the session's first attempt


def _counted(success: bool) -> None:
    _session[0] += 1
    if success:
        _session[1] += 1


def _current() -> tuple[endgame_play.Attempt, endgames.Position]:
    if _attempt is None or _attempt.pos is None:
        raise RuntimeError("No endgame is running. Press Start first.")
    return _attempt, _attempt.pos


def _selected(con: sqlite3.Connection) -> str:
    """The topic shown on the screen: the one being played, else the first topic not mastered yet."""
    if _attempt is not None and _attempt.pos is not None:
        return _attempt.pos.topic
    return endgames.next_topic(con)


def _view(error: str = "") -> dict:
    att, pos = _current()
    view: dict = {
        "top": f"{endgames.TOPIC[pos.topic].name} · {endgames.session_text(_session[0], _session[1])}",
        "state": att.state,
        "board": phone.board_view(att.board, pos.player, att.lastmove, att.arrows, interactive=att.state == "player"),
        "prompt": att.prompt,
        "lesson": att.lesson,
        "setup": att.setup,
        "feedback": att.feedback,
        "buttons": att.buttons,
    }
    if att.state == "thinking":  # the opponent's reply: the phone waits, then calls endgames_continue()
        view["then"] = "continue"
        view["delay_ms"] = REPLY_DELAY_MS
    if error:
        view["error"] = error
    return view


def _start(topic: str) -> dict:
    global _attempt, _session_start
    if topic not in endgames.TOPIC:
        raise ValueError(f"There's no topic called {topic}.")
    con = db.db()
    endgames.init(con)
    if _session_start is None:
        _session_start = time.monotonic()
    _attempt = endgame_play.Attempt(phone.engine, on_finish=_counted)
    _attempt.start(endgame_play.first_position(con, topic))
    return _view()


@phone.answer
def endgames_screen() -> dict:
    con = db.db()
    endgames.init(con)
    selected = _selected(con)
    # Each topic carries its intro and method, so the phone shows the chosen one's without asking again.
    topics = [{"id": t.id, "name": t.name, "line": endgames.progress_text(con, t.id),
               "mastered": endgames.mastered(con, t.id), "selected": t.id == selected, "intro": t.intro,
               "method": endgames.method_spans(t.id), "show_method": not endgames.tried_today(con, t.id)}
              for t in endgames.TOPICS]
    return {
        "topics": topics,
        "intro": endgames.TOPIC[selected].intro,
        "method": endgames.method_spans(selected),
        "show_method": not endgames.tried_today(con, selected),
        "session_line": endgames.session_text(_session[0], _session[1]),
        "can_done": _session[0] > 0,
    }


@phone.answer
def endgames_start(topic: str = "") -> dict:
    """Start a topic's first open position (topic "": the first topic not mastered yet)."""
    return _start(topic or endgames.next_topic(db.db()))


@phone.answer
def endgames_view() -> dict:
    return _view()


@phone.answer
def endgames_move(uci: str) -> dict:
    att, _pos = _current()
    if att.move(uci):
        return _view()
    return _view(error="That isn't a legal move here.")


@phone.answer
def endgames_continue() -> dict:
    att, _pos = _current()
    att.opponent()
    return _view()


@phone.answer
def endgames_takeback() -> dict:
    att, _pos = _current()
    att.take_back()
    return _view()


@phone.answer
def endgames_playon() -> dict:
    att, _pos = _current()
    att.play_on()
    return _view()


@phone.answer
def endgames_hint() -> dict:
    att, _pos = _current()
    att.hint()
    return _view()


@phone.answer
def endgames_giveup() -> dict:
    att, _pos = _current()
    att.give_up()
    return _view()


@phone.answer
def endgames_again() -> dict:
    att, _pos = _current()
    att.again()
    return _view()


@phone.answer
def endgames_next() -> dict:
    """The next position (the desktop's Next position); with no attempt running, the next topic's first position."""
    if _attempt is None or _attempt.pos is None:
        return _start(endgames.next_topic(db.db()))
    _attempt.next_position()
    return _view()


@phone.answer
def endgames_done() -> dict:
    """Done for today: ticks off today's Endgame task or logs the minutes, and starts the session's counts again."""
    global _session_start
    elapsed = (time.monotonic() - _session_start) / 60 if _session_start is not None else 0
    message = endgames.finish_session(db.db(), _session[0], _session[1], elapsed)
    _session[0] = 0
    _session[1] = 0
    _session_start = None
    return {"message": message}
