"""Shared fixtures. Every test runs against a fresh data folder, can't reach Lichess by accident and can't keep the PC
awake."""
from __future__ import annotations

import os
import shutil
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

# Before blunderprint is imported anywhere: lichess.BASE is read at import time. Port 9 (discard) refuses.
os.environ["BLUNDERPRINT_LICHESS"] = "http://127.0.0.1:9"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")  # offscreen Qt draws boxes without it

from blunderprint import awake, db


class FakePower:
    """Stands in for Windows' power requests (awake.py): which kinds are set, which handles are open."""

    def __init__(self) -> None:
        self.kinds: set[int] = set()
        self.open: set[int] = set()
        self.created = 0
        self.reason = ""
        self.refuse: str | None = None  # "create", or "set" (the second kind, after the display is set)
        self.error = 5  # ERROR_ACCESS_DENIED

    def create(self, reason: str) -> int | None:
        if self.refuse == "create":
            return None
        self.created += 1
        self.reason = reason
        self.open.add(self.created)
        return self.created

    def set(self, handle: int, kind: int) -> bool:
        if self.refuse == "set" and self.kinds:
            return False
        self.kinds.add(kind)
        return True

    def clear(self, handle: int, kind: int) -> bool:
        self.kinds.discard(kind)
        return True

    def close(self, handle: int) -> None:
        self.open.discard(handle)

    def last_error(self) -> int:
        return self.error


@pytest.fixture(autouse=True)
def power(monkeypatch: pytest.MonkeyPatch) -> FakePower:
    """Every test acts as on Windows, with a stand-in for its power requests: no test keeps the PC awake."""
    fake = FakePower()
    monkeypatch.setattr(awake, "supported", lambda: True)
    monkeypatch.setattr(awake, "_request", awake.KeepAwake(lambda: fake))
    return fake


@pytest.fixture(autouse=True)
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A new, empty data folder per test, and no cached GUI-thread connection from an earlier test."""
    folder = tmp_path / "data"
    monkeypatch.setenv("BLUNDERPRINT_DATA", str(folder))
    monkeypatch.setattr(db, "_main", None)
    yield folder
    if db._main is not None:
        db._main.close()
        db._main = None


@pytest.fixture
def con(data_dir: Path) -> sqlite3.Connection:
    """The app's main connection on a freshly initialised database."""
    return db.db()


def find_stockfish() -> str | None:
    from blunderprint import analysis

    return analysis.find_engine(os.environ.get("BLUNDERPRINT_ENGINE", "")) or shutil.which("stockfish")


@pytest.fixture
def engine_path() -> str:
    path = find_stockfish()
    if not path:
        pytest.skip("no Stockfish found (run tools/fetch_stockfish.py or set BLUNDERPRINT_ENGINE)")
    return path
