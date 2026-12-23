"""What the phone app calls (Kotlin, through Chaquopy): joining a library, sync rounds, the Sync and devices screen and
Today. Every public function returns a JSON string and never raises. No Qt here."""
from __future__ import annotations

import datetime as dt
import functools
import json
import os
import sqlite3
from collections.abc import Callable
from typing import Protocol

from . import coach, daily, db, phone, picks, plan, praise, scope, secret, stats, sync, sync_words, training

HERE = "phone"
EVERY = 15                 # minutes between sync rounds on the phone
REMOVED = "sync_removed"   # device-local settings: not in sync.SYNCED_SETTINGS
STATE, MESSAGE = "sync_state", "sync_message"

JOIN_ERRORS = {  # the limit's words name the time, so _words makes them when used
    "not_ours": "This isn't a Blunderprint code. Scan the one in Settings › Sync and devices on your PC.",
    "code": "This setup code doesn't work: it was used already, or it's more than a day old. Press Add a device… on "
            "your PC for a new one.",
    "address": "No Blunderprint backend answers at this address. Check it against what your PC shows.",
    "unreachable": "No Blunderprint backend answers at this address. Check it against what your PC shows.",
    "offline": "This phone is offline. Connect when you're back online.",
}

_status: dict | None = None  # the backend's status, as the last refresh brought it


class Progress(Protocol):
    def update(self, done: int, total: int) -> None: ...


def _words(kind: str, fallback: str) -> str:
    if kind == "limit":
        return (f"Cloudflare's free limit for today is used up. Connect again after {sync_words.utc_midnight()} "
                "(midnight UTC).")
    return JOIN_ERRORS.get(kind, fallback)


def _answer[**P](fn: Callable[P, dict]) -> Callable[P, str]:
    """A function's dict as JSON; a failure as the words of an error instead of an exception."""
    @functools.wraps(fn)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> str:
        try:
            return json.dumps(fn(*args, **kwargs), ensure_ascii=False)
        except sync.SyncError as exc:
            return json.dumps({"error": exc.kind, "text": _words(exc.kind, f"Something went wrong: {exc}"),
                               "message": str(exc)}, ensure_ascii=False)
        except Exception as exc:
            return json.dumps({"error": "error", "text": f"Something went wrong: {exc}", "message": str(exc)},
                              ensure_ascii=False)
    return wrapper


def _s(n: int) -> str:
    return "" if n == 1 else "s"


def _forget(con: sqlite3.Connection) -> None:
    """The backend doesn't know this phone any more: sync stops here, without asking the backend again."""
    sync.uninstall(con)
    db.put(sync.TOKEN, "", con)
    db.put(sync.DEVICE, "", con)
    db.put(REMOVED, "1", con)


def _remote(con: sqlite3.Connection) -> sync.Backend:
    remote = sync.backend(con)
    if remote is None:
        raise sync.SyncError("auth", "This phone isn't connected.")
    return remote


def _round_failed(con: sqlite3.Connection, exc: sync.SyncError) -> dict:
    if exc.kind == "auth":
        _forget(con)
        return {"state": "removed"}
    kind_state = {"offline": sync_words.OFFLINE, "limit": sync_words.LIMIT}.get(exc.kind, sync_words.UNREACHABLE)
    db.put(STATE, kind_state, con)
    db.put(MESSAGE, str(exc), con)
    return {"state": kind_state, "message": str(exc)}


def _state() -> dict:
    con = db.db()
    connected = sync.connected(con)
    removed = db.get(REMOVED, con) == "1"
    return {"connected": connected, "removed": removed,
            "stopped": bool(db.get(sync.ADDRESS, con)) and not connected and not removed}


def _source_names(con: sqlite3.Connection) -> list[str]:
    """The sources the desktop card names: chess.com and Lichess, when they're on and the username is set."""
    sc = scope.Scope.load(con)
    return [scope.ORIGIN_NAMES[o] for o, key in (("chess.com", "chesscom_user"), ("lichess", "lichess_user"))
            if sc.use[o] and db.get(key, con).strip()]


def _last_sync(con: sqlite3.Connection) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(db.get(sync.LAST_SYNC, con))
    except ValueError:
        return None


def _screen() -> dict:
    con = db.db()
    badge, style, text, button = sync_words.pill(db.get(STATE, con) or sync_words.OK, sync.pending(con),
                                                 _last_sync(con), here=HERE, every=EVERY)
    rows = sync_words.details(_status, db.get(sync.ADDRESS, con), _source_names(con), here=HERE)
    games = con.execute("SELECT COUNT(*) FROM games").fetchone()[0]
    cards = con.execute("SELECT COUNT(*) FROM drill").fetchone()[0]
    return {
        "badge": badge,
        "style": style,
        "text": text,
        "button": button,
        "rows": [[k, v] for k, v in rows.items() if k not in ("Copies", "Devices")],  # pairs: the order holds in JSON
        "library": f"Your library: {games:,} game{_s(games)}, {cards:,} drill card{_s(cards)}",
        "devices": [{"id": d["id"], "name": d.get("name") or "A device", "you": bool(d.get("you")),
                     "line": sync_words.device_line(d, HERE)} for d in (_status or {}).get("devices") or []],
    }


def _first_sentence(text: str) -> str:
    """The desktop's rule for the focus card: one sentence."""
    text = (text or "").strip()
    return text.split(". ")[0].rstrip(".") + "." if text else ""


def _best_move(con: sqlite3.Connection, day: dt.date) -> dict | None:
    """Today's card for your best move of the last 7 days, and the game and move it opens (at: mobile_games.game_open)."""
    found = praise.best_of_week(con, day)
    if found is None:
        return None
    g, move = found
    opponent = f" against {g['opponent']}" if g["opponent"] else ""
    return {"title": "Your best move this week", "text": f"{move.label}{opponent} {move.does}",
            "line": f"{praise.day_text(g['date'])} · Show it on the board ›", "game_id": g["id"], "at": move.ply}


def _today() -> dict:
    con = db.db()
    day = dt.date.today()
    set_aside = training.stored_level(con) is not None  # as the phone's Drill counts (no Maia here)
    n = stats.drill_due(con, set_aside=set_aside)
    fresh = con.execute("SELECT origin FROM games WHERE imported_at >= ?",
                        ((day - dt.timedelta(days=1)).isoformat(),)).fetchall()
    origins = {r[0] or "otb" for r in fresh}
    names = [scope.ORIGIN_NAMES[o] for o in scope.ORIGIN_NAMES if o in origins]
    daily.settle(con, day)
    more = daily.details(con, day)
    planned = con.execute("SELECT * FROM plan_tasks WHERE weekday=? ORDER BY sort", (day.weekday(),)).fetchall()
    done = {r[0] for r in con.execute("SELECT plan_task FROM training_log WHERE date=? AND plan_task IS NOT NULL",
                                      (day.isoformat(),))}
    tasks = [{"id": t["id"], "title": t["title"], "minutes": t["minutes"], "done": t["id"] in done,
              **more.get(t["id"], {"line": "", "action": None})} for t in planned]
    goal = stats.week_goal(con)
    week = sum(d["minutes"] for d in stats.week_days(con, day))
    row, review = coach.latest_review(con)
    if review and row is not None:
        focus_title = review.get("headline", "")
        focus_text = _first_sentence(review.get("focus_this_week", ""))
    else:
        f = stats.focus(con)
        cat = f[0] if f else "Hung a piece"
        focus_title, advice, _theme = plan.FOCUS[cat]
        focus_text = _first_sentence(advice)
    hero_title, hero_line = training.hero(con, set_aside)
    return {
        "date": f"{day:%a} {day.day} {day:%b}",
        "hero_title": hero_title,
        "hero_line": hero_line,
        "due": n,
        "best_move": _best_move(con, day),
        "games_line": (f"{len(fresh)} new game{_s(len(fresh))} since yesterday, from {sync_words.sources_text(names)}."
                       if fresh else ""),
        "pick": picks.card(con, day),
        "tasks": tasks,
        "rest_day": "" if tasks else "Rest day. Nothing planned for today.",
        "week_line": f"{week} of {goal} min" if goal else f"{week} min",
        "week_minutes": week,
        "week_goal": goal,
        "focus_title": focus_title,
        "focus_text": focus_text,
    }


@_answer
def start(data_dir: str, store: object | None = None, engine_path: str | None = None) -> dict:
    """At app start: the data folder, the keystore for the secrets, the app's Stockfish, and the change log again
    while connected."""
    os.environ["BLUNDERPRINT_DATA"] = data_dir
    if store is not None:
        secret.use_store(store)
    phone.use_engine(engine_path)
    sync.resume(db.db())
    return _state()


@_answer
def state() -> dict:
    return _state()


@_answer
def parse(text: str) -> dict:
    """What the phone scanned: the backend's address and the setup code, or the words for a code that isn't ours."""
    found = sync.parse_join_link(text)
    if found is None:
        return {"error": "not_ours", "text": JOIN_ERRORS["not_ours"]}
    return {"address": found[0], "code": found[1]}


@_answer
def join(address: str, code: str, name: str, progress: Progress | None = None) -> dict:
    """Connect this phone with a setup code and bring the library here. progress.update(rows, total) as rows arrive."""
    con = db.db()
    try:
        remote = sync.connect(con, address, code, name=name, platform="Android")
    except sync.SyncError as exc:
        return {"error": exc.kind, "text": _words(exc.kind, f"Connecting didn't work: {exc}"), "message": str(exc)}
    db.put(REMOVED, "", con)
    try:
        sync.run(con, remote, pulled=progress.update if progress is not None else None)
    except sync.SyncError as exc:
        _round_failed(con, exc)  # connected: the next round goes on where this one stopped
        return {"ok": True, "complete": False}
    db.put(STATE, sync_words.OK, con)
    db.put(MESSAGE, "", con)
    return {"ok": True, "complete": True, "games": con.execute("SELECT COUNT(*) FROM games").fetchone()[0]}


@_answer
def sync_round() -> dict:
    """A sync round: this phone's changes out, the others' in, fetched games imported."""
    con = db.db()
    remote = sync.backend(con)
    if remote is None:
        return {"state": "off"}
    try:
        r = sync.run(con, remote)
    except sync.SyncError as exc:
        return _round_failed(con, exc)
    db.put(STATE, sync_words.OK, con)
    db.put(MESSAGE, "", con)
    return {"state": sync_words.OK, "pushed": r.pushed, "pulled": r.pulled, "new_games": len(r.new_games)}


@_answer
def changes() -> dict:
    """Whether a round is worth starting soon: the changes waiting to go out."""
    return {"pending": sync.pending(db.db())}


@_answer
def sync_screen(refresh: bool = False) -> dict:
    """The Sync and devices screen. refresh: ask the backend for its status first, when connected."""
    global _status
    con = db.db()
    remote = sync.backend(con) if refresh else None
    if remote is not None:
        try:
            _status = remote.status()
        except sync.SyncError as exc:  # the screen goes on with the status it had
            if exc.kind == "auth":
                _forget(con)
    return _screen()


@_answer
def remove(device_id: str) -> dict:
    """Remove another device from the library, then the screen again."""
    global _status
    remote = _remote(db.db())
    remote.remove(device_id)
    _status = remote.status()
    return _screen()


@_answer
def stop() -> dict:
    """Stop syncing on this phone; the backend keeps the library."""
    global _status
    con = db.db()
    sync.disconnect(con)
    db.put(REMOVED, "", con)
    _status = None
    return _state()


@_answer
def today() -> dict:
    return _today()


@_answer
def tick(task_id: int, done: bool) -> dict:
    """Ticks a task off for today, or takes the tick back: the desktop's Today change, then today's numbers."""
    con = db.db()
    task = con.execute("SELECT * FROM plan_tasks WHERE id=?", (task_id,)).fetchone()
    day = db.today()
    if not done and daily.counted(con, task_id, dt.date.today()):
        return _today()  # the game is in the library: its tick stays
    con.execute("DELETE FROM training_log WHERE date=? AND plan_task=?", (day, task_id))
    if done and task is not None:
        con.execute("INSERT INTO training_log(date, area, minutes, task, plan_task) VALUES (?,?,?,?,?)",
                    (day, task["area"], task["minutes"], task["title"], task["id"]))
    con.commit()
    return _today()
