"""Automatic backups: a daily copy of the database in the data folder's `backups` folder, the newest 14 kept.

Copies are made with SQLite's backup API, which reads a consistent snapshot (changes still in the write-ahead log
included) while the app keeps running.
"""
from __future__ import annotations

import datetime as dt
import sqlite3
from pathlib import Path

from . import db

PREFIX = "blunderprint-"
SUFFIX = ".db"


def folder() -> Path:
    p = db.data_dir() / "backups"
    p.mkdir(parents=True, exist_ok=True)
    return p


def backups(where: Path | None = None) -> list[Path]:
    """The backups, newest first (names sort by time)."""
    return sorted((where or folder()).glob(f"{PREFIX}*{SUFFIX}"), reverse=True)


def taken(path: Path) -> dt.datetime | None:
    try:
        return dt.datetime.strptime(path.stem[len(PREFIX):], "%Y-%m-%d_%H%M%S")
    except ValueError:
        return None


def keep_count(con: sqlite3.Connection | None = None) -> int:
    try:
        return max(1, int(db.get("backup_keep", con) or 14))
    except ValueError:
        return 14


def due(where: Path | None = None, today: dt.date | None = None) -> bool:
    """No backup made today yet."""
    day = (today or dt.date.today()).isoformat()
    return not any(p.name.startswith(PREFIX + day) for p in backups(where))


def make(con: sqlite3.Connection, where: Path | None = None, keep: int | None = None,
         now: dt.datetime | None = None) -> Path:
    """Copy the database; then delete all but the newest `keep` copies."""
    where = where or folder()
    where.mkdir(parents=True, exist_ok=True)
    stamp = (now or dt.datetime.now()).replace(microsecond=0)
    path = where / f"{PREFIX}{stamp:%Y-%m-%d_%H%M%S}{SUFFIX}"
    while path.exists():  # two copies in one second: never overwrite one
        stamp += dt.timedelta(seconds=1)
        path = where / f"{PREFIX}{stamp:%Y-%m-%d_%H%M%S}{SUFFIX}"
    dst = sqlite3.connect(path)
    try:
        con.backup(dst)
    finally:
        dst.close()
    prune(where, keep if keep is not None else keep_count(con))
    return path


def prune(where: Path, keep: int) -> list[Path]:
    gone = backups(where)[keep:]
    for p in gone:
        p.unlink(missing_ok=True)
    return gone


def restore(con: sqlite3.Connection, path: Path) -> Path:
    """Replace the database's contents with a backup. A copy of the current state is made first and returned."""
    safety = make(con, keep=max(keep_count(con), len(backups()) + 1))
    src = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        src.backup(con)
    finally:
        src.close()
    db.init(con)  # an older backup may predate a migration
    return safety
