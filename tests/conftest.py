"""Shared fixtures. Every test runs against a fresh data folder and can't reach Lichess by accident."""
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

from blunderprint import db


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
