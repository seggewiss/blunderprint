"""Analysis on the phone while it charges: the games that count and that no device has analysed yet, with the phone's
Stockfish. A game is only taken once this device has had it at least grace_minutes (so a PC that's on gets it first),
and right before it's saved a sync round runs and the game is checked again: when another device analysed it meanwhile,
it's skipped. After each save another sync round sends it on. The Android app runs analysis_run from a WorkManager job
(charging, battery not low); this module keeps the rules, the first-seen times and the status line. The first-seen
times are kept on this device only. Every public function returns a JSON string (phone.answer). No Qt here."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
from collections.abc import Callable
from typing import Protocol

import chess.engine

from . import analysis, db, mobile, phone, scope

ENABLED = "analyse_charging"     # device-local: "1" (on, the default) or "0"
FIRST_SEEN = "phone_first_seen"  # device-local: {game hash: when this device first saw the game}
LAST = "phone_last_analysis"     # device-local: the status line of the last run
TITLE = "Analyse games while charging"
HELP = "Only games no device has analysed yet. Your PC analyses them too when it's on."
NOTHING = "Nothing to analyse."
WAITS = "Waits for the charger."
GRACE_MINUTES = 60


class Progress(Protocol):
    def report(self, text: str) -> None: ...


def _enabled(con: sqlite3.Connection) -> bool:
    return db.get(ENABLED, con) != "0"


def _settings(con: sqlite3.Connection) -> dict:
    """The card: the switch, its help line and the status: the last run's, else whether games wait for the charger."""
    enabled = _enabled(con)
    status = db.get(LAST, con) or ""
    if enabled and status in ("", NOTHING):  # games still in the hour's grace wait too, as the Games place says
        status = WAITS if _eligible(con, 0) else NOTHING
    return {"enabled": enabled, "title": TITLE, "help": HELP, "status": status if enabled else ""}


def _when(text: object) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(text))
    except ValueError:
        return None


def _seen(con: sqlite3.Connection) -> dict[str, str]:
    try:
        raw = json.loads(db.get(FIRST_SEEN, con) or "{}")
    except ValueError:
        return {}
    return raw if isinstance(raw, dict) else {}


def _eligible(con: sqlite3.Connection, grace_minutes: int) -> list[int]:
    """The games to analyse now: counting, not analysed, and first seen on this device at least grace_minutes ago.
    Games this device hasn't seen before are noted as seen now, and the notes of deleted games are dropped."""
    now = dt.datetime.now()
    cond, params = scope.where(con)
    rows = con.execute(f"SELECT g.id, g.hash FROM games g WHERE g.analyzed=0 AND {cond} "
                       "ORDER BY g.date DESC, g.id DESC", params).fetchall()
    seen = _seen(con)
    library = {r[0] for r in con.execute("SELECT hash FROM games")}
    stamp = now.isoformat(timespec="seconds")
    changed = False
    for h in [h for h in seen if h not in library]:
        del seen[h]
        changed = True
    for r in rows:
        if r["hash"] not in seen:
            seen[r["hash"]] = stamp
            changed = True
    if changed:
        db.put(FIRST_SEEN, json.dumps(seen, sort_keys=True), con)
    cutoff = now - dt.timedelta(minutes=grace_minutes)
    out = []
    for r in rows:
        first = _when(seen.get(r["hash"]))
        if first is not None and first <= cutoff:
            out.append(r["id"])
    return out


@phone.answer
def analysis_settings() -> dict:
    """The switch and its help line, and the status of the last run."""
    return _settings(db.db())


@phone.answer
def analysis_enable(on: bool) -> dict:
    """Analyse games while charging: on or off on this phone."""
    con = db.db()
    db.put(ENABLED, "1" if on else "0", con)
    return _settings(con)


@phone.answer
def analysis_pending(grace_minutes: int = GRACE_MINUTES) -> dict:
    """How many games the phone would analyse now, and which."""
    ids = _eligible(db.db(), grace_minutes)
    return {"count": len(ids), "ids": ids}


# The app's Python calls all run on one thread, so a screen never waits for another. A game's analysis takes half a
# minute, so it runs on a second thread with its own connection and its own Stockfish: analysis_game there, then
# analysis_save (and the sync rounds around it) back on the main one.
_results: dict[int, analysis.GameAnalysis] = {}
_engine: chess.engine.SimpleEngine | None = None


ENGINE_FAILED = "The phone's chess engine stopped. Try again; your PC analyses it too when it's on."


class EngineFailed(Exception):
    """The phone's Stockfish couldn't start or died during a game; the next game starts a new one."""


def _analysis_engine() -> chess.engine.SimpleEngine:
    global _engine
    if _engine is None:
        path = phone.engine_path()
        if not path:
            raise EngineFailed("No chess engine found.")
        try:
            _engine = analysis.open_engine(path, 2)
        except (chess.engine.EngineError, OSError) as exc:
            raise EngineFailed(str(exc)) from exc
    return _engine


def _drop_engine() -> None:
    global _engine
    if _engine is not None:
        try:
            _engine.quit()
        except (chess.engine.EngineError, OSError, TimeoutError):
            pass
    _engine = None


def analyse_game(game_id: int, report: Callable[[int, int], None] | None = None,
                 cancelled: Callable[[], bool] | None = None) -> bool:
    """Analyses one game in memory, on the analysis thread, and keeps the result for analysis_save. False when the
    game is gone. A stop raises analysis.Cancelled; an engine that dies raises EngineFailed."""
    con = db.connect()
    try:
        row = con.execute("SELECT pgn, user_color, time_control FROM games WHERE id=?", (game_id,)).fetchone()
        if row is None:
            return False
        limit = analysis.limit_from_settings(con)
    finally:
        con.close()
    engine = _analysis_engine()
    try:
        _results[game_id] = analysis.analyse_game(engine, row["pgn"], row["user_color"], row["time_control"],
                                                  limit, report, cancelled)
    except (chess.engine.EngineError, OSError) as exc:  # EngineTerminatedError too: Stockfish crashed
        _drop_engine()
        raise EngineFailed(str(exc)) from exc
    return True


@phone.answer
def analysis_game(game_id: int, progress: Progress | None = None, number: int = 1, games: int = 1) -> dict:
    """Runs on the app's analysis thread: one game's analysis, kept until analysis_save. "stopped" when the charger
    was pulled (progress.cancelled())."""
    try:
        return {"ok": analyse_game(game_id, _report(progress, number, games), _cancelled(progress)), "stopped": False}
    except analysis.Cancelled:
        return {"ok": False, "stopped": True}
    except EngineFailed:
        return {"ok": False, "stopped": False, "engine_failed": True}


def save_result(con: sqlite3.Connection, game_id: int) -> int | None:
    """Saves a kept analysis unless another device analysed the game meanwhile; the number of new drill cards, or
    None when it wasn't saved."""
    result = _results.pop(game_id, None)
    row = con.execute("SELECT analyzed, user_color FROM games WHERE id=?", (game_id,)).fetchone()
    if result is None or row is None or row["analyzed"]:
        return None
    analysis.save(con, game_id, result, analysis.limit_from_settings(con).depth)
    return sum(1 for r in result.rows if r["judgement"] in ("mistake", "blunder") and r["color"] == row["user_color"])


@phone.answer
def analysis_save(game_id: int) -> dict:
    """On the main thread, after a sync round: saves the game's analysis unless another device got there first."""
    cards = save_result(db.db(), game_id)
    return {"saved": cards is not None, "cards": cards or 0}


@phone.answer
def analysis_finish(analysed: int, skipped: int) -> dict:
    """Records the run for the status line."""
    con = db.db()
    if analysed == 0 and skipped == 0:
        return _done(con, 0, 0, 0, NOTHING)
    when = dt.datetime.now().strftime("%H:%M")
    return _done(con, analysed, skipped, 0, f"Last: analysed {analysed} game{'' if analysed == 1 else 's'} at {when}")


def _sync() -> None:
    """A sync round, as the phone's Sync does it: nothing when this phone isn't connected."""
    json.loads(mobile.sync_round())


def _cancelled(progress: Progress | None) -> Callable[[], bool] | None:
    """progress.cancelled(), when the app's progress object has it: True once the charger is unplugged."""
    probe = getattr(progress, "cancelled", None)
    return (lambda: bool(probe())) if callable(probe) else None


def _report(progress: Progress | None, number: int, games: int) -> Callable[[int, int], None] | None:
    if progress is None:
        return None

    def report(done: int, total: int) -> None:
        progress.report(f"Game {number} of {games} · move {max(done - 1, 0)} of {max(total - 1, 0)}")
    return report


def _done(con: sqlite3.Connection, analysed: int, skipped: int, cards: int, status: str) -> dict:
    db.put(LAST, status, con)
    return {"analysed": analysed, "skipped": skipped, "cards": cards, "status": status}


@phone.answer
def analysis_run(progress: Progress | None = None, grace_minutes: int = GRACE_MINUTES) -> dict:
    """Analyses the games analysis_pending counts, one at a time: a game is analysed in memory, a sync round runs, the
    game is checked (skipped when another device has analysed it), then saved and synced. progress.report(text) gets
    'Game 1 of 2 · move 14 of 62'. A stop (progress.cancelled() says so) drops the game in hand and keeps the others."""
    con = db.db()
    if not _enabled(con):
        return {"analysed": 0, "skipped": 0, "cards": 0, "status": db.get(LAST, con)}
    ids = _eligible(con, grace_minutes)
    if not ids:
        return _done(con, 0, 0, 0, NOTHING)
    cancelled = _cancelled(progress)
    analysed = skipped = cards = 0
    for number, gid in enumerate(ids, start=1):
        try:
            if not analyse_game(gid, _report(progress, number, len(ids)), cancelled):
                skipped += 1
                continue
        except analysis.Cancelled:
            break
        _sync()  # before saving: what the other devices did meanwhile comes in
        new = save_result(con, gid)
        if new is None:
            skipped += 1  # gone, or another device analysed it: its analysis stands
            continue
        analysed += 1
        cards += new
        _sync()  # after saving: the new analysis goes out
    when = dt.datetime.now().strftime("%H:%M")
    status = f"Last: analysed {analysed} game{'' if analysed == 1 else 's'} at {when}"
    return _done(con, analysed, skipped, cards, status)
