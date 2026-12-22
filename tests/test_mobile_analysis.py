"""The phone's background analysis (mobile_analysis.py) on a throwaway database: the switch, which games wait (the grace
of an hour from when this device first saw them, counting games that no device has analysed), a run that analyses and
saves, the progress text, a game another device analysed meanwhile (skipped, not saved), a stop, and a run with the
switch off. The engine and the analysis are stood in for, and there's no sync round (no backend)."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3

import pytest

from blunderprint import analysis, db, mobile_analysis, pgnio, phone

PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.10"]
[White "OpponentOne"]
[Black "TestPlayer"]
[Result "0-1"]

1. Nf3 d5 2. d4 Nf6 3. b3 e6 4. c4 Bb4+ 0-1
"""
HELP = "Only games no device has analysed yet. Your PC analyses them too when it's on."


class Recorder:
    def __init__(self) -> None:
        self.texts: list[str] = []

    def report(self, text: str) -> None:
        self.texts.append(text)


@pytest.fixture
def game(con: sqlite3.Connection) -> int:
    return pgnio.import_text(con, PGN, ["TestPlayer"])[0][0]


def _seen_hours_ago(con: sqlite3.Connection, hours: float) -> None:
    """This device first saw every game `hours` ago."""
    hashes = [r[0] for r in con.execute("SELECT hash FROM games")]
    when = (dt.datetime.now() - dt.timedelta(hours=hours)).isoformat(timespec="seconds")
    db.put(mobile_analysis.FIRST_SEEN, json.dumps(dict.fromkeys(hashes, when)), con)


def _pending(grace: int = 60) -> int:
    return json.loads(mobile_analysis.analysis_pending(grace))["count"]


def _fake_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(phone, "engine", lambda: None)
    monkeypatch.setattr(mobile_analysis, "_analysis_engine", lambda: None)


def _fake_analysis(monkeypatch: pytest.MonkeyPatch, reports: bool = False) -> list[int]:
    """analysis.analyse_game without an engine: an empty analysis, and one progress report when reports."""
    calls: list[int] = []

    def fake(engine, pgn, user_color, time_control, limit, progress=None, cancelled=None):
        calls.append(1)
        if reports and progress is not None:
            progress(1, 9)  # the start position of a game with eight moves
        return analysis.GameAnalysis()
    monkeypatch.setattr(analysis, "analyse_game", fake)
    return calls


# ------------------------------------------------------------------ the switch and the status

def test_the_switch_is_on_by_default_and_kept_on_this_phone(con: sqlite3.Connection) -> None:
    settings = json.loads(mobile_analysis.analysis_settings())
    assert settings == {"enabled": True, "title": "Analyse games while charging", "help": HELP,
                        "status": "Nothing to analyse."}
    off = json.loads(mobile_analysis.analysis_enable(False))
    assert off["enabled"] is False and db.get("analyse_charging") == "0"
    assert json.loads(mobile_analysis.analysis_settings())["enabled"] is False


def test_the_status_says_a_game_waits_for_the_charger(con: sqlite3.Connection, game: int) -> None:
    assert json.loads(mobile_analysis.analysis_settings())["status"] == "Waits for the charger."  # in its grace too
    _seen_hours_ago(con, 2)
    assert json.loads(mobile_analysis.analysis_settings())["status"] == "Waits for the charger."
    mobile_analysis.analysis_enable(False)
    assert json.loads(mobile_analysis.analysis_settings())["status"] == ""


# ------------------------------------------------------------------ which games wait

def test_a_game_waits_an_hour_after_this_device_first_saw_it(con: sqlite3.Connection, game: int) -> None:
    assert _pending() == 0
    seen = json.loads(db.get(mobile_analysis.FIRST_SEEN, con))
    assert len(seen) == 1 and list(seen) == [con.execute("SELECT hash FROM games").fetchone()[0]]
    _seen_hours_ago(con, 2)
    assert _pending() == 1 and _pending(grace=180) == 0


def test_analysed_games_and_games_left_out_do_not_wait(con: sqlite3.Connection, game: int) -> None:
    _seen_hours_ago(con, 2)
    con.execute("UPDATE games SET excluded=1 WHERE id=?", (game,))
    con.commit()
    assert _pending() == 0
    con.execute("UPDATE games SET excluded=NULL, analyzed=1 WHERE id=?", (game,))
    con.commit()
    assert _pending() == 0


def test_a_game_that_was_deleted_leaves_no_first_seen_time(con: sqlite3.Connection, game: int) -> None:
    _seen_hours_ago(con, 2)
    con.execute("DELETE FROM games WHERE id=?", (game,))
    con.commit()
    assert _pending() == 0
    assert json.loads(db.get(mobile_analysis.FIRST_SEEN, con)) == {}


# ------------------------------------------------------------------ a run

def test_a_run_analyses_an_old_game_and_says_so(con: sqlite3.Connection, game: int,
                                                monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_engine(monkeypatch)
    calls = _fake_analysis(monkeypatch)
    _seen_hours_ago(con, 2)
    out = json.loads(mobile_analysis.analysis_run(None))
    assert calls == [1] and (out["analysed"], out["skipped"], out["cards"]) == (1, 0, 0)
    assert out["status"].startswith("Last: analysed 1 game at ")
    assert json.loads(mobile_analysis.analysis_settings())["status"] == out["status"]
    assert con.execute("SELECT analyzed FROM games WHERE id=?", (game,)).fetchone()[0] == 1


def test_a_run_reports_the_game_and_the_move(con: sqlite3.Connection, game: int, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_engine(monkeypatch)
    _fake_analysis(monkeypatch, reports=True)
    _seen_hours_ago(con, 2)
    rec = Recorder()
    json.loads(mobile_analysis.analysis_run(rec))
    assert rec.texts == ["Game 1 of 1 · move 0 of 8"]


def test_nothing_to_analyse_within_the_grace(con: sqlite3.Connection, game: int, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_engine(monkeypatch)
    calls = _fake_analysis(monkeypatch)
    out = json.loads(mobile_analysis.analysis_run(None))
    assert calls == [] and out == {"analysed": 0, "skipped": 0, "cards": 0, "status": "Nothing to analyse."}


def test_a_game_another_device_analysed_meanwhile_is_skipped_not_saved(con: sqlite3.Connection, game: int,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_engine(monkeypatch)
    _fake_analysis(monkeypatch)
    _seen_hours_ago(con, 2)

    def other_device_comes_in() -> None:  # the sync round before saving brings the other device's analysis
        db.db().execute("UPDATE games SET analyzed=1")
        db.db().commit()
    monkeypatch.setattr(mobile_analysis, "_sync", other_device_comes_in)
    out = json.loads(mobile_analysis.analysis_run(None))
    assert (out["analysed"], out["skipped"]) == (0, 1)
    assert out["status"].startswith("Last: analysed 0 games at ")
    assert con.execute("SELECT COUNT(*) FROM moves").fetchone()[0] == 0  # nothing of this phone's was saved


def test_a_stop_drops_the_game_in_hand(con: sqlite3.Connection, game: int, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_engine(monkeypatch)

    def stopped(engine, pgn, user_color, time_control, limit, progress=None, cancelled=None):
        raise analysis.Cancelled()
    monkeypatch.setattr(analysis, "analyse_game", stopped)
    _seen_hours_ago(con, 2)
    out = json.loads(mobile_analysis.analysis_run(None))
    assert (out["analysed"], out["skipped"]) == (0, 0)
    assert con.execute("SELECT analyzed FROM games WHERE id=?", (game,)).fetchone()[0] == 0


def test_a_run_with_the_switch_off_does_not_touch_the_engine(con: sqlite3.Connection, game: int,
                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    def no_engine():
        raise AssertionError("the engine was started with the switch off")
    monkeypatch.setattr(phone, "engine", no_engine)
    _seen_hours_ago(con, 2)
    json.loads(mobile_analysis.analysis_enable(False))
    out = json.loads(mobile_analysis.analysis_run(None))
    assert (out["analysed"], out["skipped"], out["cards"]) == (0, 0, 0)
