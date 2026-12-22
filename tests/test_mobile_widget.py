"""The home-screen card (mobile_widget.py) on a throwaway database: its words for no, one and many cards due, and for the
tasks of the day (none planned, some done, one task)."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3

import pytest

from blunderprint import db, mobile_widget, pgnio

WEDNESDAY = dt.date(2026, 12, 23)  # the default plan has four tasks on Wednesday
PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.10"]
[White "OpponentOne"]
[Black "TestPlayer"]
[Result "0-1"]

1. Nf3 d5 2. d4 Nf6 3. b3 e6 4. c4 Bb4+ 0-1
"""


@pytest.fixture
def wednesday(monkeypatch: pytest.MonkeyPatch) -> dt.date:
    monkeypatch.setattr(mobile_widget, "_today", lambda: WEDNESDAY)
    return WEDNESDAY


def _view() -> dict:
    return json.loads(mobile_widget.widget_view())


def _wednesday_tasks(con: sqlite3.Connection) -> list[int]:
    return [r[0] for r in con.execute("SELECT id FROM plan_tasks WHERE weekday=2 ORDER BY sort, id")]


def _mistakes(con: sqlite3.Connection, plies: list[int]) -> int:
    """An analysed game of yours with a mistake at each ply, each with a drill card due today."""
    gid = pgnio.import_text(con, PGN, ["TestPlayer"])[0][0]
    for ply in plies:
        con.execute("INSERT INTO moves(game_id, ply, color, san, judgement, category) VALUES (?,?,?,?,?,?)",
                    (gid, ply, "black", "Nf6", "mistake", "Hung a piece"))
        con.execute("INSERT INTO drill(game_id, ply, due) VALUES (?,?,?)", (gid, ply, db.today()))
    con.commit()
    return gid


def test_the_card_with_nothing_due_and_the_days_tasks(con: sqlite3.Connection, wednesday: dt.date) -> None:
    planned = len(_wednesday_tasks(con))
    assert planned == 4
    assert _view() == {"title": "Blunderprint", "cards": "No cards due", "tasks": "0 of 4 tasks done today"}


def test_a_task_ticked_today_counts(con: sqlite3.Connection, wednesday: dt.date) -> None:
    con.execute("INSERT INTO training_log(date, area, minutes, task, plan_task) VALUES (?,?,?,?,?)",
                ("2026-12-23", "Workbook", 20, "Exercise workbook", _wednesday_tasks(con)[0]))
    con.commit()
    assert _view()["tasks"] == "1 of 4 tasks done today"


def test_a_task_ticked_on_another_day_does_not_count(con: sqlite3.Connection, wednesday: dt.date) -> None:
    con.execute("INSERT INTO training_log(date, area, minutes, task, plan_task) VALUES (?,?,?,?,?)",
                ("2026-12-22", "Workbook", 20, "Exercise workbook", _wednesday_tasks(con)[0]))
    con.commit()
    assert _view()["tasks"] == "0 of 4 tasks done today"


def test_one_task_is_singular(con: sqlite3.Connection, wednesday: dt.date) -> None:
    con.execute("DELETE FROM plan_tasks WHERE weekday=2")
    con.execute("INSERT INTO plan_tasks(weekday, sort, area, minutes, title, detail) VALUES (2, 0, 'Puzzles', 10, "
                "'Puzzles', '')")
    con.commit()
    assert _view()["tasks"] == "0 of 1 task done today"


def test_a_rest_day_has_nothing_planned(con: sqlite3.Connection, wednesday: dt.date) -> None:
    con.execute("DELETE FROM plan_tasks WHERE weekday=2")
    con.commit()
    assert _view()["tasks"] == "Nothing planned today"


def test_the_cards_due_words_for_none_one_and_many(con: sqlite3.Connection, wednesday: dt.date) -> None:
    assert _view()["cards"] == "No cards due"
    gid = _mistakes(con, [3])
    assert _view()["cards"] == "1 card due"
    con.execute("INSERT INTO moves(game_id, ply, color, san, judgement, category) VALUES (?, 5, 'black', 'd5', "
                "'mistake', 'Positional')", (gid,))
    con.execute("INSERT INTO drill(game_id, ply, due) VALUES (?, 5, ?)", (gid, db.today()))
    con.commit()
    assert _view()["cards"] == "2 cards due"


def test_a_card_set_aside_for_the_drills_level_is_not_due(con: sqlite3.Connection, wednesday: dt.date) -> None:
    gid = _mistakes(con, [3, 5])
    # the PC's solutions: ply 3 has a human move, at ply 5 only an engine finds the fix (set aside, as the Drill says)
    con.execute("INSERT INTO drill_human(game_id, ply, level, uci, san) VALUES (?, 3, 1500, 'e2e4', 'e4')", (gid,))
    con.execute("INSERT INTO drill_human(game_id, ply, level, uci, san) VALUES (?, 5, 1500, NULL, NULL)", (gid,))
    con.commit()
    assert _view()["cards"] == "1 card due"
