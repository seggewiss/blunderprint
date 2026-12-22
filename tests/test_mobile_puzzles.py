"""The phone's puzzles (mobile_puzzles.py) without the network: the Lichess batch is replaced by a stand-in. A solved
puzzle, a missed one (a Drill card for tomorrow, the solution from where you went wrong), Skip, the end of a session
with its summary, the offline words, and puzzles already played are not offered again."""
from __future__ import annotations

import datetime as dt
import json
import urllib.error
from typing import Any

import pytest

from blunderprint import lichess, mobile_puzzles, puzzles

SETUP_FEN = "7k/5ppp/8/8/8/8/5PPP/R5K1 b - - 0 1"   # black's f7f6 comes first, then white's Ra8#
MATE_FEN = "6k1/5ppp/8/8/8/8/5PPP/R2R2K1 w - - 0 1"  # white plays Ra8# at once
OFFLINE = "This phone is offline. Missed puzzles in the Drill work without a connection."


def puzzle_row(pid: str, fen: str, moves: str, setup: int) -> dict[str, Any]:
    """A puzzle as lichess.normalize makes it."""
    return {"id": pid, "fen": fen, "moves": moves, "setup": setup, "rating": 1412, "themes": "mateIn1 mate short",
            "url": f"https://lichess.org/training/{pid}", "game_url": ""}


class Batch:
    """Lichess's batch answer: the same puzzles for every theme asked (the library keeps each one once)."""

    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []
        self.error: Exception | None = None
        self.calls: list[tuple[str, str, int, str]] = []

    def fetch(self, angle: str, difficulty: str, nb: int, tok: str = "") -> tuple[list[dict[str, Any]], None]:
        self.calls.append((angle, difficulty, nb, tok))
        if self.error is not None:
            raise self.error
        return [dict(item) for item in self.items], None


@pytest.fixture(autouse=True)
def fresh_session(monkeypatch: pytest.MonkeyPatch) -> None:
    """One phone session at a time: each test starts with none."""
    monkeypatch.setattr(mobile_puzzles, "_play", mobile_puzzles._Play())


@pytest.fixture
def batch(monkeypatch: pytest.MonkeyPatch) -> Batch:
    stand_in = Batch()
    monkeypatch.setattr(lichess, "fetch", stand_in.fetch)
    return stand_in


def test_the_screen_offers_the_themes_and_the_saved_difficulty() -> None:
    screen = json.loads(mobile_puzzles.puzzles_screen())
    assert screen["themes"][0][0] == "" and screen["themes"][0][1].startswith("This week's focus: ")
    assert ["mix", "Healthy mix"] in screen["themes"]
    assert screen["difficulties"][2] == ["normal", "Normal"] and screen["difficulty"] == "normal"
    assert screen["prompt"] == "Choose a theme and press Start puzzles."


def test_a_solved_puzzle_locks_and_is_recorded_without_a_rating(con, batch: Batch) -> None:
    batch.items = [puzzle_row("setupS", SETUP_FEN, "f7f6 a1a8", 1)]
    view = json.loads(mobile_puzzles.puzzles_start("", "normal", False))
    assert view["state"] == "play" and view["heading"] == "Puzzle 1 of 10"
    assert view["top"] == "Puzzles · puzzle 1 of 10 · 0 solved"
    assert view["then"] == "continue" and view["delay_ms"] == 600
    assert view["turn"] == {"color": "black", "text": "Black moves first…", "last": None}
    assert view["board"]["legal"] == []
    assert batch.calls[0][1] == "normal" and batch.calls[0][3] == ""  # no token on the phone

    view = json.loads(mobile_puzzles.puzzles_continue())
    assert "then" not in view
    assert view["turn"]["text"] == "White to play" and view["turn"]["last"] == "1...f6"
    assert "a1a8" in view["board"]["legal"]

    view = json.loads(mobile_puzzles.puzzles_move("a1a8"))
    assert view["state"] == "locked" and view["turn"] is None
    assert view["result"] == {"kind": "solved", "title": "✓ Solved: 2.Ra8#", "note": "", "grade": []}
    assert view["solution"] is None and view["board"]["legal"] == []
    assert view["category"]["detail"] == "Puzzle rating 1412" and view["next_label"] == "Next puzzle"
    assert json.loads(mobile_puzzles.puzzles_pgn())["name"] == "Lichess puzzle setupS.pgn"

    rows = con.execute("SELECT win, rated, source FROM puzzle_attempts").fetchall()
    assert [tuple(r) for r in rows] == [(1, 0, "new")]
    assert con.execute("SELECT COUNT(*) FROM puzzle_drill").fetchone()[0] == 0


def test_a_missed_puzzle_shows_the_solution_and_is_due_tomorrow(con, batch: Batch) -> None:
    batch.items = [puzzle_row("mateM", MATE_FEN, "a1a8", 0)]
    view = json.loads(mobile_puzzles.puzzles_start("", "normal", False))
    assert view["state"] == "play" and "then" not in view  # white moves first here
    assert "d1d2" in view["board"]["legal"]

    view = json.loads(mobile_puzzles.puzzles_move("d1d2"))
    assert view["state"] == "locked"
    assert view["result"] == {
        "kind": "missed", "title": "Missed: 1.Rd2",
        "note": "Lichess counts any other move as a miss. It comes back in the Drill tomorrow.", "grade": []}
    assert view["solution"]["title"] == "The solution: 1.Ra8#"
    assert view["solution"]["moves"] == ["1.Ra8#"]
    assert view["solution"]["at"] == 0 and view["solution"]["yours"] is False
    assert view["solution"]["showing"] == "move" and view["solution"]["reason"]
    assert view["board"]["fen"].startswith("6k1/")

    view = json.loads(mobile_puzzles.puzzles_step(1))
    assert view["solution"]["at"] == 1 and view["board"]["fen"].startswith("R5k1/")
    view = json.loads(mobile_puzzles.puzzles_step(-5))
    assert view["solution"]["at"] == 0 and view["board"]["fen"].startswith("6k1/")
    assert json.loads(mobile_puzzles.puzzles_show("yours"))["solution"]["showing"] == "move"

    tomorrow = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    assert con.execute("SELECT due FROM puzzle_drill WHERE puzzle_id='mateM'").fetchone()[0] == tomorrow
    rated = con.execute("SELECT rated FROM puzzle_attempts WHERE puzzle_id='mateM'").fetchone()[0]
    assert rated == 0


def test_skip_counts_as_missed_and_plays_the_opponents_first_move_first(con, batch: Batch) -> None:
    batch.items = [puzzle_row("setupK", SETUP_FEN, "f7f6 a1a8", 1)]
    mobile_puzzles.puzzles_start("", "normal", False)
    view = json.loads(mobile_puzzles.puzzles_skip())
    assert view["state"] == "locked"
    assert view["result"]["kind"] == "skipped" and view["result"]["title"] == "Skipped"
    assert view["result"]["note"] == "Counted as missed. It comes back in the Drill tomorrow."
    assert view["solution"]["title"] == "The solution: 2.Ra8#" and view["solution"]["moves"] == ["2.Ra8#"]
    assert con.execute("SELECT COUNT(*) FROM puzzle_drill WHERE puzzle_id='setupK'").fetchone()[0] == 1


def test_the_session_ends_with_its_summary_and_the_drill_summary_joined(con, batch: Batch) -> None:
    batch.items = [puzzle_row("setupE", SETUP_FEN, "f7f6 a1a8", 1)]
    view = json.loads(mobile_puzzles.puzzles_start("", "", True, "8 cards, 6 solved"))
    assert view["heading"] == "Puzzle 1 of 5" and view["top"] == "Train 10 min · puzzle 1 of 5 · 0 solved"
    mobile_puzzles.puzzles_continue()
    assert json.loads(mobile_puzzles.puzzles_move("a1a8"))["result"]["kind"] == "solved"

    view = json.loads(mobile_puzzles.puzzles_end())
    assert view["state"] == "done" and view["heading"] == "Session ended"
    assert view["summary"] == "8 cards, 6 solved · 1 puzzles, 1 solved."
    assert view["logged"].endswith("min of puzzles logged for today.")
    assert view["more_label"] == "5 more"
    assert con.execute("SELECT COUNT(*) FROM training_log WHERE area='Puzzles'").fetchone()[0] == 1
    assert json.loads(mobile_puzzles.puzzles_view())["state"] == "done"

    view = json.loads(mobile_puzzles.puzzles_more())  # the same again: this puzzle is played, so none is new
    assert view["state"] == "none" and view["heading"] == "No new puzzles"
    assert view["message"] == puzzles.NO_NEW_TEXT
    assert view["top"] == "Train 10 min · puzzle 1 of 5 · 0 solved"


def test_offline_says_so_and_starting_again_works(batch: Batch) -> None:
    batch.error = urllib.error.URLError("no network")
    view = json.loads(mobile_puzzles.puzzles_start("", "normal", False))
    assert view["state"] == "error" and view["heading"] == "Couldn't load puzzles"
    assert view["error"] == OFFLINE
    assert view["message"] == "Press Start puzzles to try again."

    batch.error = None
    batch.items = [puzzle_row("setupO", SETUP_FEN, "f7f6 a1a8", 1)]
    assert json.loads(mobile_puzzles.puzzles_start("", "normal", False))["state"] == "play"


def test_another_failure_shows_its_own_words(batch: Batch) -> None:
    batch.error = lichess.Refused("Lichess answered 404.")
    view = json.loads(mobile_puzzles.puzzles_start("", "normal", False))
    assert view["state"] == "error" and view["error"] == "Lichess answered 404."


def test_puzzles_already_played_are_not_offered_again(con, batch: Batch) -> None:
    played = puzzle_row("mateP", MATE_FEN, "a1a8", 0)
    puzzles.store(con, played)
    puzzles.record(con, "mateP", "mateIn1", True, False, None)
    batch.items = [played, puzzle_row("setupF", SETUP_FEN, "f7f6 a1a8", 1)]
    view = json.loads(mobile_puzzles.puzzles_start("", "normal", False))
    assert view["board"]["fen"] == SETUP_FEN
    assert view["turn"]["text"] == "Black moves first…"
