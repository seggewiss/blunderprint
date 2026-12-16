"""The week goal (rest days, freezes), daily backups, and exporting games, statistics and the plan."""
from __future__ import annotations

import datetime as dt
import io
import sqlite3

import chess.pgn

from blunderprint import backup, db, export, pgnio, stats

PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.10"]
[White "OpponentOne"]
[Black "TestPlayer"]
[Result "0-1"]

1. Nf3 d5 2. d4 Nf6 3. b3 e6 4. c4 Bb4+ 0-1
"""


# ------------------------------------------------------------------ week goal

def test_weeks_on_goal_counts_a_run():
    assert stats.weeks_on_goal([100, 150, 160], 0, 150) == (2, 1)  # the first week missed: a freeze used
    assert stats.weeks_on_goal([150, 150], 150, 150) == (3, 2)     # this week counts once it's reached
    assert stats.weeks_on_goal([150, 150], 20, 150) == (2, 2)      # and doesn't break the run before that


def test_freezes_run_out_and_come_back():
    assert stats.weeks_on_goal([150, 0, 0, 0], 0, 150) == (0, 0)   # two freezes, then the run ends
    assert stats.weeks_on_goal([0, 0, 150, 150, 150, 150], 0, 150) == (4, 1)  # four weeks on goal earn one back
    assert stats.weeks_on_goal([], 0, 0) == (0, stats.FREEZES)


def test_week_days_and_rest_days(con: sqlite3.Connection):
    con.execute("DELETE FROM plan_tasks WHERE weekday=6")
    wednesday = dt.date(2026, 12, 16)
    con.execute("INSERT INTO training_log(date, area, minutes) VALUES (?, 'Puzzles', 30)",
                ((wednesday - dt.timedelta(days=1)).isoformat(),))
    con.commit()
    days = stats.week_days(con, wednesday)
    assert [d["date"].weekday() for d in days] == list(range(7))
    assert days[1]["minutes"] == 30 and days[2]["today"] and days[3]["future"]
    assert days[6]["rest"] and 6 in stats.rest_days(con)


def test_week_goal_setting_or_the_plan(con: sqlite3.Connection):
    assert stats.week_goal(con) == stats.planned_week(con)
    db.put("week_goal", "120")
    assert stats.week_goal(con) == 120


def test_weekly_minutes_from_the_first_week(con: sqlite3.Connection):
    today = dt.date(2026, 12, 16)
    for day, m in (("2026-11-30", 40), ("2026-12-03", 20), ("2026-12-15", 25)):
        con.execute("INSERT INTO training_log(date, area, minutes) VALUES (?, 'Drill', ?)", (day, m))
    con.commit()
    assert stats.weekly_minutes(con, today) == ([60, 0], 25)


# ------------------------------------------------------------------ backup

def test_daily_backup_and_pruning(con: sqlite3.Connection, tmp_path):
    where = tmp_path / "backups"
    assert backup.due(where)
    for day in range(1, 5):
        backup.make(con, where, keep=3, now=dt.datetime(2026, 12, day, 9, 0, 0))
    names = [p.name for p in backup.backups(where)]
    assert names == ["blunderprint-2026-12-04_090000.db", "blunderprint-2026-12-03_090000.db",
                     "blunderprint-2026-12-02_090000.db"]
    assert not backup.due(where, dt.date(2026, 12, 4)) and backup.due(where, dt.date(2026, 12, 5))
    assert backup.taken(backup.backups(where)[0]) == dt.datetime(2026, 12, 4, 9, 0, 0)
    copy = sqlite3.connect(backup.backups(where)[0])
    assert copy.execute("SELECT COUNT(*) FROM plan_tasks").fetchone()[0] > 0
    copy.close()


def test_restore_brings_back_the_old_state(con: sqlite3.Connection):
    db.put("chesscom_user", "before")
    saved = backup.make(con)
    db.put("chesscom_user", "after")
    safety = backup.restore(con, saved)
    assert db.get("chesscom_user") == "before"
    assert safety.exists() and safety != saved


# ------------------------------------------------------------------ export

def test_pgn_export_has_notes_and_marked_mistakes(con: sqlite3.Connection):
    new, _, _ = pgnio.import_text(con, PGN, ["TestPlayer"])
    gid = new[0]
    con.execute("UPDATE games SET notes='I was short of time.' WHERE id=?", (gid,))
    con.execute("INSERT INTO moves(game_id, ply, color, san, judgement, category, best_san) "
                "VALUES (?, 3, 'black', 'Nf6', 'mistake', 'Missed tactic', 'c5')", (gid,))
    con.commit()
    text = export.games_pgn(con)
    game = chess.pgn.read_game(io.StringIO(text))
    assert game is not None and game.comments == ["I was short of time."]
    node = game.variations[0].variations[0].variations[0].variations[0]  # ply 3: 2...Nf6
    assert chess.pgn.NAG_MISTAKE in node.nags
    assert node.comments == ["Mistake: Missed tactic, better was c5."]


def test_csv_and_calendar(con: sqlite3.Connection):
    pgnio.import_text(con, PGN, ["TestPlayer"])
    lines = export.games_csv(con).splitlines()
    assert lines[0].startswith("date,white,black") and "OpponentOne" in lines[1]
    ics = export.plan_ics(con, dt.date(2026, 12, 16))
    assert ics.startswith("BEGIN:VCALENDAR\r\n") and ics.rstrip().endswith("END:VCALENDAR")
    assert ics.count("BEGIN:VEVENT") == con.execute("SELECT COUNT(*) FROM plan_tasks").fetchone()[0]
    assert "RRULE:FREQ=WEEKLY;BYDAY=" in ics
    assert all(len(line.encode()) <= 75 for line in ics.split("\r\n"))
