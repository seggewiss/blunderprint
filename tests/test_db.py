"""Database setup, settings, the default plan, and importing a Chess Trainer data folder."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from blunderprint import coach, db, plan


def test_new_database_gets_the_default_plan(con: sqlite3.Connection):
    tasks = con.execute("SELECT COUNT(*) FROM plan_tasks").fetchone()[0]
    assert tasks == sum(len(v) for v in plan.DEFAULT_WEEK.values())
    milestones = con.execute("SELECT COUNT(*) FROM milestones").fetchone()[0]
    assert milestones == sum(len(v) for v in plan.MILESTONES.values())


def test_default_plan_uses_known_areas():
    for day, tasks in plan.DEFAULT_WEEK.items():
        assert 0 <= day <= 6
        for area, minutes, title, detail in tasks:
            assert area in plan.AREAS, area
            assert minutes > 0 and title and detail


def test_every_mistake_category_has_help_and_a_focus():
    assert set(plan.CATEGORIES) <= set(plan.CATEGORY_HELP)
    assert set(plan.FOCUS) <= set(plan.CATEGORIES)


def test_settings_defaults_and_round_trip(con: sqlite3.Connection):
    assert db.get("depth") == "16"
    assert db.get("not-a-setting") == ""
    assert db.get("coach_about") == coach.ABOUT_DEFAULT
    db.put("depth", "20")
    assert db.get("depth") == "20"


def test_usernames_merge_both_sites(con: sqlite3.Connection):
    db.put("usernames", "alice, Bob")
    db.put("chesscom_user", "bob")
    db.put("lichess_user", "carol")
    assert db.usernames() == ["alice", "Bob", "carol"]


def test_init_is_idempotent(con: sqlite3.Connection):
    before = con.execute("SELECT COUNT(*) FROM plan_tasks").fetchone()[0]
    db.init(con)
    db.init(con)
    assert con.execute("SELECT COUNT(*) FROM plan_tasks").fetchone()[0] == before


def test_legacy_area_names_are_renamed(con: sqlite3.Connection):
    con.execute("INSERT INTO plan_tasks(weekday, sort, area, minutes, title, detail) "
                "VALUES (0, 9, 'Stappen', 20, 'My workbook', 'my own words')")
    con.execute("INSERT INTO training_log(date, area, minutes) VALUES ('2026-12-01', 'Stappen', 20)")
    con.commit()
    db.init(con)
    assert con.execute("SELECT COUNT(*) FROM plan_tasks WHERE area='Stappen'").fetchone()[0] == 0
    row = con.execute("SELECT area, title, detail FROM plan_tasks WHERE title='My workbook'").fetchone()
    assert tuple(row) == ("Workbook", "My workbook", "my own words")
    assert con.execute("SELECT area FROM training_log").fetchone()[0] == "Workbook"


# ----------------------------------------------------------------------------- Chess Trainer import

def test_import_legacy_data_copies_everything_once(tmp_path: Path):
    old = tmp_path / "ChessTrainer"
    (old / "engines").mkdir(parents=True)
    (old / "engines" / "stockfish.exe").write_bytes(b"x")
    writer = sqlite3.connect(old / db.DB_FILE)
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
    writer.execute("INSERT INTO settings VALUES ('chesscom_user', 'someone')")
    writer.commit()  # the writer stays open: the row is still only in the write-ahead log
    new = tmp_path / "Blunderprint"
    new.mkdir()
    try:
        assert db.import_legacy_data(old, new)
        copied = sqlite3.connect(new / db.DB_FILE)
        assert copied.execute("SELECT value FROM settings WHERE key='chesscom_user'").fetchone()[0] == "someone"
        copied.close()
        assert (new / "engines" / "stockfish.exe").read_bytes() == b"x"
        assert (old / db.DB_FILE).exists()  # the old folder is left alone
        assert not db.import_legacy_data(old, new)  # never over existing data
    finally:
        writer.close()


def test_import_legacy_data_without_an_old_folder(tmp_path: Path):
    new = tmp_path / "Blunderprint"
    new.mkdir()
    assert not db.import_legacy_data(tmp_path / "missing", new)
    assert not (new / db.DB_FILE).exists()


def test_engine_dirs_cover_the_portable_app_the_checkout_and_the_data_folder(data_dir: Path):
    dirs = db.engine_dirs()
    assert db.app_dir() / "engines" in dirs
    assert data_dir / "engines" in dirs
    assert db.asset("icon.ico").is_file()
