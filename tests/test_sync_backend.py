"""Sync through the real Worker, run on this PC with `wrangler dev` (backend/README.md).

Skipped unless BLUNDERPRINT_TEST_BACKEND names the backend (http://127.0.0.1:8787) and BLUNDERPRINT_TEST_CODES holds
two fresh setup codes from `node setup.mjs local`. The local database may hold rows from earlier runs, so the checks
compare the two devices rather than count rows.
"""
from __future__ import annotations

import os
import sqlite3
import uuid
from pathlib import Path

import pytest

from blunderprint import backup, db, pgnio, secret, sync

ADDRESS = os.environ.get("BLUNDERPRINT_TEST_BACKEND", "")
CODES = [c for c in os.environ.get("BLUNDERPRINT_TEST_CODES", "").split(",") if c]

pytestmark = [
    pytest.mark.backend,
    pytest.mark.skipif(not ADDRESS or len(CODES) < 2, reason="no local sync backend (see backend/README.md)"),
]


@pytest.fixture(autouse=True)
def plain_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(secret, "protect", lambda text: "plain:" + text)
    monkeypatch.setattr(secret, "unprotect", lambda token: token.removeprefix("plain:"))


def device(folder: Path, name: str) -> sqlite3.Connection:
    con = sqlite3.connect(folder / f"{name}.db")
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    db.init(con)
    return con


def test_two_devices_through_the_worker(tmp_path: Path) -> None:
    game = uuid.uuid4().hex[:8]
    url = f"https://lichess.org/{game}"
    a = device(tmp_path, "a")
    ra = sync.connect(a, ADDRESS, CODES[0], name="Test A", platform="Test")
    pgn = f'[Event "Test"]\n[Site "{url}"]\n[White "me"]\n[Black "opp"]\n[Result "1-0"]\n\n1. e4 e5 2. Nf3 Nc6 1-0\n'
    gid = pgnio.import_text(a, pgn, ["me"], source="lichess")[0][0]
    a.executemany("INSERT INTO moves(game_id, ply, san) VALUES (?,?,?)", [(gid, p, f"m{p}") for p in range(1, 5)])
    a.execute("INSERT INTO drill(game_id, ply, due) VALUES (?, 3, '2026-12-21')", (gid,))
    a.commit()
    first = sync.run(a, ra)
    assert first.pushed > 50

    b = device(tmp_path, "b")
    rb = sync.connect(b, ADDRESS, CODES[1], name="Test B", platform="Test")
    sync.run(b, rb)
    gb = b.execute("SELECT id FROM games WHERE hash=?", (url,)).fetchone()
    assert gb is not None
    assert b.execute("SELECT COUNT(*) FROM moves WHERE game_id=?", (gb[0],)).fetchone()[0] == 4
    sync.run(a, ra)
    plan = "SELECT uid, weekday, sort, title, minutes FROM plan_tasks ORDER BY uid"
    assert [tuple(r) for r in a.execute(plan)] == [tuple(r) for r in b.execute(plan)]

    uid = a.execute("SELECT uid FROM plan_tasks ORDER BY weekday, sort").fetchone()[0]
    a.execute("UPDATE plan_tasks SET minutes=55 WHERE uid=?", (uid,))
    a.commit()
    b.execute("UPDATE plan_tasks SET title=? WHERE uid=?", (f"Calculation {game}", uid))
    b.commit()
    for con, remote in ((a, ra), (b, rb), (a, ra)):
        sync.run(con, remote)
    for con in (a, b):
        row = con.execute("SELECT minutes, title FROM plan_tasks WHERE uid=?", (uid,)).fetchone()
        assert (row[0], row[1]) == (55, f"Calculation {game}")
    assert sync.run(a, ra).pushed == 0

    status = ra.status()
    assert status["library"] and status["written_today"] > 0
    assert {d["name"] for d in status["devices"]} >= {"Test A", "Test B"}

    name = sync.upload_copy(a, ra)
    listed = {c["name"]: c for c in ra.copies()}
    assert name in listed and listed[name]["size"] > 0
    path = sync.download_copy(ra, listed[name], where=backup.folder())
    copy = sqlite3.connect(path)
    assert copy.execute("SELECT COUNT(*) FROM games WHERE hash=?", (url,)).fetchone()[0] == 1
    copy.close()

    with pytest.raises(sync.SyncError) as err:
        sync.connect(device(tmp_path, "c"), ADDRESS, CODES[0])  # used already
    assert err.value.kind == "code"
    with pytest.raises(sync.SyncError) as err:
        sync.connect(device(tmp_path, "d"), "http://127.0.0.1:9", CODES[1])  # nothing listens there
    assert err.value.kind in ("unreachable", "offline")

    sync.disconnect(b, rb)
    with pytest.raises(sync.SyncError) as err:
        rb.status()
    assert err.value.kind == "auth"
