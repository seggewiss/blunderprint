"""The phone's Progress and the coach's review to read (mobile_progress.py) on a throwaway database: the empty library, the
tiles and their subs, the charts, the bars, the openings and the recent mistakes of a few analysed games, the coach's
card, and the review's keys and words (the latest, an older one, the phase's two wordings)."""
from __future__ import annotations

import json
import sqlite3

import pytest

from blunderprint import coach, db, mobile_progress, pgnio, stats

PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "{date}"]
[White "{opponent}"]
[Black "TestPlayer"]
[Result "{result}"]

1. Nf3 d5 2. d4 Nf6 3. b3 e6 4. c4 Bb4+ {result}
"""

REVIEW = {
    "headline": "Stop hanging pieces",
    "assessment": "You hang **pieces** early.\n\nSecond paragraph with **bold** end.",
    "weaknesses": [
        {"title": "Leaves pieces undefended", "evidence": "2 of 4 errors", "fix": "Check what each move leaves."},
        {"title": "Misses checks", "evidence": "1 of 4 errors", "fix": "List your checks first."},
    ],
    "focus_this_week": "Look at undefended pieces. Then recheck.",
    "puzzle_theme": "'Hanging piece'",
    "plan_changes": [
        {"action": "add", "task_id": 0, "weekday": 0, "area": "Puzzles", "minutes": 10, "title": "Puzzles",
         "detail": "10 puzzles on 'Hanging piece'", "reason": "Two hung pieces last week.",
         "summary": "Add a Puzzles task on Monday"},
        {"action": "remove", "task_id": 0, "weekday": -1, "area": "", "minutes": 0, "title": "", "detail": "",
         "reason": "Never ticked.", "summary": "Remove the Strategy task"},
    ],
    "recommended_phase": 2,
    "phase_reason": "Numbers look ok.",
    "resources": [{"name": "Silman", "kind": "book", "verdict": "already owned", "why": "You own it.", "when": ""}],
    "club_and_coach": "",
    "data_gaps": "",
    "next_review_days": 7,
}


def _view(text: str) -> dict:
    return json.loads(text)


def _import(con: sqlite3.Connection, opponent: str, date: str, result: str) -> int:
    return pgnio.import_text(con, PGN.format(date=date, opponent=opponent, result=result), ["TestPlayer"])[0][0]


def _set(con: sqlite3.Connection, gid: int, *, analysed: bool = True, accuracy: float | None = None,
         blunders: int | None = None, mistakes: int | None = None, elo: int | None = None,
         opening: str = "Italian Game") -> None:
    con.execute("""UPDATE games SET analyzed=?, accuracy=?, n_blunders=?, n_mistakes=?, user_elo=?, time_class='rapid',
                   opening=? WHERE id=?""",
                (1 if analysed else 0, accuracy, blunders, mistakes, elo, opening, gid))


def _judge(con: sqlite3.Connection, gid: int, ply: int, san: str, judgement: str, category: str, phase: str,
           tags: str | None = None, best: str | None = None) -> None:
    con.execute("""INSERT INTO moves(game_id, ply, color, san, judgement, category, phase, tags, best_san)
                   VALUES (?,?,?,?,?,?,?,?,?)""", (gid, ply, "black", san, judgement, category, phase, tags, best))


@pytest.fixture
def library(con: sqlite3.Connection) -> dict[str, int]:
    """Three games of TestPlayer (Black): A won and analysed, B lost and analysed, C drawn and not analysed."""
    a = _import(con, "OpponentOne", "2026.12.01", "0-1")
    b = _import(con, "OpponentTwo", "2026.12.05", "1-0")
    c = _import(con, "OpponentThree", "2026.12.08", "1/2-1/2")
    _set(con, a, accuracy=80, blunders=1, mistakes=1, elo=1200)
    _set(con, b, accuracy=70, blunders=0, mistakes=2, elo=1230)
    _set(con, c, analysed=False, elo=1250, opening="Sicilian Defence")
    _judge(con, a, 3, "Nf6", "mistake", "Hung a piece", "opening", tags="queen", best="Bf5")
    _judge(con, a, 7, "Bb4", "blunder", "Opening", "middlegame", best="a6")
    _judge(con, b, 3, "Nf6", "mistake", "Hung a piece", "opening", tags="knight", best="Bf5")
    _judge(con, b, 5, "d5", "mistake", "Positional", "endgame", best="Bf5")
    con.execute("INSERT INTO training_log(date, area, minutes, task) VALUES (?,?,?,?)",
                (db.today(), "Puzzles", 30, "Puzzles"))
    con.commit()
    return {"a": a, "b": b, "c": c}


@pytest.fixture
def reviews(con: sqlite3.Connection) -> dict[str, int]:
    """An older review and the latest one, with the first change already applied and the phase to move to."""
    db.put("phase", "1", con)
    old = coach.save_review(con, {"headline": "Older habit", "assessment": "", "weaknesses": [],
                                  "focus_this_week": "", "puzzle_theme": "", "plan_changes": [], "resources": []},
                            0.1, "model", 1)
    new = coach.save_review(con, REVIEW, 0.2, "model", 2)
    con.execute("UPDATE coach_reviews SET uid='r-old' WHERE id=?", (old,))
    con.execute("UPDATE coach_reviews SET uid='r-new' WHERE id=?", (new,))
    coach.mark_applied(con, new, 0)
    con.commit()
    return {"old": old, "new": new}


# ------------------------------------------------------------------ an empty library

def test_an_empty_library_says_so(con: sqlite3.Connection) -> None:
    screen = _view(mobile_progress.progress_screen())
    assert screen["title"] == "Progress" and screen["tc"] == "all" and screen["last"] == 20
    assert screen["scope"] == {"head": "All 0 games count.",
                               "rest": "To leave out bullet or other clocks, choose the games that count in Plan.",
                               "change": "Change on your PC: Plan › Games that count."}
    assert screen["empty"] == {"title": "No analysed games yet",
                               "text": "Progress fills in once your games are analysed: on your PC, or here while the "
                                       "phone charges."}
    assert [t["value"] for t in screen["tiles"]] == ["0", "–", "–", "–", "–"]
    assert screen["tiles"][0]["sub"] == "of 0 games in range"
    assert all(t["good"] is None for t in screen["tiles"])
    assert screen["coach"] == {"title": "No review yet", "text": "Your PC's coach writes one: Coach › Write a new review."}
    assert screen["rating"]["series"] == [] and screen["errors"]["series"] == [] and screen["accuracy"]["series"] == []
    assert all(bar["rows"] == [] for bar in screen["bars"])
    assert screen["openings"]["rows"] == [] and screen["recent"]["rows"] == []


def test_an_empty_library_has_no_review_to_read(con: sqlite3.Connection) -> None:
    out = _view(mobile_progress.coach_review())
    assert out == {"error": "none", "text": "There's no coach review yet. Your PC's coach writes one: Coach › Write a new "
                                            "review."}


# ------------------------------------------------------------------ the analysed games

def test_the_scope_line_counts_the_games(library: dict[str, int]) -> None:
    screen = _view(mobile_progress.progress_screen())
    assert screen["scope"]["head"] == "All 3 games count." and screen["empty"] is None


def test_tiles_and_their_subs(library: dict[str, int]) -> None:
    tiles = {t["title"]: t for t in _view(mobile_progress.progress_screen())["tiles"]}
    assert list(tiles) == ["Games analysed", "Accuracy", "Blunders per game", "Score", "Current rating"]
    assert tiles["Games analysed"] == {"title": "Games analysed", "value": "2", "sub": "of 3 games in range", "good": None}
    assert tiles["Accuracy"] == {"title": "Accuracy", "value": "75%", "sub": "average", "good": None}
    assert tiles["Blunders per game"] == {"title": "Blunders per game", "value": "0.5", "sub": "average", "good": None}
    assert tiles["Score"] == {"title": "Score", "value": "50%", "sub": "1 win in 3 games", "good": None}
    assert tiles["Current rating"] == {"title": "Current rating", "value": "1250", "sub": "rapid", "good": None}


def test_the_rating_tile_shows_a_change_from_20_rated_games(library: dict[str, int], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mobile_progress, "RATED_FROM", 3)
    tiles = {t["title"]: t for t in _view(mobile_progress.progress_screen())["tiles"]}
    assert tiles["Current rating"]["sub"] == "rapid · +50 in range" and tiles["Current rating"]["good"] is True


def test_the_range_and_the_time_control_filter_the_games(library: dict[str, int]) -> None:
    last_two = _view(mobile_progress.progress_screen(last=2))
    assert last_two["last"] == 2 and last_two["tiles"][0]["value"] == "1"
    assert last_two["tiles"][0]["sub"] == "of 2 games in range"
    blitz = _view(mobile_progress.progress_screen(tc="blitz"))
    assert blitz["tc"] == "blitz" and blitz["tiles"][0]["value"] == "0" and blitz["tiles"][0]["sub"] == "of 0 games in range"


def test_the_filter_choices(library: dict[str, int]) -> None:
    screen = _view(mobile_progress.progress_screen())
    assert screen["tcs"][0] == {"id": "all", "label": "All types"}
    assert [t["label"] for t in screen["tcs"]] == ["All types", "Rapid", "Blitz", "Bullet", "Classical", "Daily"]
    assert screen["ranges"] == [{"id": 20, "label": "Last 20 games"}, {"id": 50, "label": "Last 50 games"},
                                {"id": 100, "label": "Last 100 games"}, {"id": 0, "label": "All games"}]


def test_the_rating_chart_has_the_pcs_colour_and_days(library: dict[str, int]) -> None:
    rating = _view(mobile_progress.progress_screen())["rating"]
    assert rating["title"] == "Rating over time"
    assert rating["text"] == "Your rating after each game that counts, per time control"
    (line,) = rating["series"]
    assert line["name"] == "Rapid" and line["color"] == "#338ced"
    xs = [p[0] for p in line["points"]]
    assert xs == pytest.approx([0.0, 4.0, 7.0])
    assert [p[1] for p in line["points"]] == [1200, 1230, 1250]
    assert line["points"][0][2] == stats.short_date("2026-12-01")


def test_the_error_and_accuracy_charts_are_rolling_over_the_analysed_games(library: dict[str, int]) -> None:
    screen = _view(mobile_progress.progress_screen())
    errors = screen["errors"]
    assert errors["title"] == "Errors per game" and errors["text"] == "Rolling average over 10 games. Down is good."
    blunders, mistakes = errors["series"]
    assert (blunders["name"], mistakes["name"]) == ("Blunders", "Mistakes")
    assert blunders["color"] == "#338ced" and mistakes["color"] == "#e76624"
    assert [p[:2] for p in blunders["points"]] == [[1, 1.0], [2, 0.5]]
    assert [p[:2] for p in mistakes["points"]] == [[1, 1.0], [2, 1.5]]
    assert blunders["points"][0][2] == "Game 1 · " + stats.short_date("2026-12-01")
    accuracy = screen["accuracy"]
    assert accuracy["title"] == "Accuracy"
    assert accuracy["text"] == "Rolling average over 10 games (Lichess-style accuracy)"
    (line,) = accuracy["series"]
    assert [p[:2] for p in line["points"]] == [[1, 80.0], [2, 75.0]]


def test_the_bars_count_the_mistakes_phases_pieces_and_minutes(library: dict[str, int]) -> None:
    bars = {b["id"]: b for b in _view(mobile_progress.progress_screen())["bars"]}
    assert list(bars) == ["cats", "phases", "pieces", "areas"]
    assert bars["cats"]["title"] == "Your mistake types"
    assert bars["cats"]["rows"][0] == {"label": "Hung a piece", "value": 2.0, "text": "2 of 4 errors (50%)"}
    assert [r["label"] for r in bars["cats"]["rows"]] == ["Hung a piece", "Opening", "Positional"]
    assert bars["phases"]["title"] == "When it goes wrong"
    assert bars["phases"]["rows"] == [{"label": "Opening", "value": 2.0, "text": "2 errors"},
                                      {"label": "Middlegame", "value": 1.0, "text": "1 error"},
                                      {"label": "Endgame", "value": 1.0, "text": "1 error"}]
    assert bars["pieces"]["empty"] == "No hung pieces in these games"
    assert sorted(r["label"] for r in bars["pieces"]["rows"]) == ["Knight", "Queen"]
    assert bars["pieces"]["rows"][0]["text"] == "1 time"
    assert bars["areas"]["title"] == "Training time, last 28 days" and bars["areas"]["empty"] == "Nothing logged yet"
    assert bars["areas"]["rows"] == [{"label": "Puzzles", "value": 30.0, "text": "30 min (0.5 h)"}]


def test_openings_and_recent_mistakes_with_their_game_and_ply(library: dict[str, int]) -> None:
    screen = _view(mobile_progress.progress_screen())
    openings = screen["openings"]
    assert openings["title"] == "Openings" and openings["text"] == "Score and errors per opening, most played first"
    assert openings["rows"] == [
        {"title": "Italian Game", "line": "Black · 2 games · score 50% · accuracy 75% · 0.5 blunders/game"},
        {"title": "Sicilian Defence", "line": "Black · 1 game · score 50%"},
    ]
    recent = screen["recent"]
    assert recent["title"] == "Recent mistakes and blunders" and recent["text"] == "Tap one to open it in the game"
    assert len(recent["rows"]) == 4
    newest = recent["rows"][0]
    assert newest == {"title": "2026-12-05 · OpponentTwo", "line": "3...d5?  Positional · better was Bf5",
                      "game_id": library["b"], "ply": 5, "color": "#f18a59"}
    oldest = recent["rows"][-1]
    assert oldest["line"] == "2...Nf6?  Hung a piece · better was Bf5" and oldest["game_id"] == library["a"]
    assert oldest["ply"] == 3


# ------------------------------------------------------------------ the coach's card and the review

def test_the_coach_card_shows_the_latest_review(library: dict[str, int], reviews: dict[str, int]) -> None:
    card = _view(mobile_progress.progress_screen())["coach"]
    assert card == {"title": "Coach's review", "headline": "Stop hanging pieces",
                    "date": stats.short_date(db.today()), "button": "Read it"}


def test_the_coach_review_to_read(reviews: dict[str, int]) -> None:
    out = _view(mobile_progress.coach_review())
    assert out["title"] == "Coach's review" and out["date"] == stats.short_date(db.today())
    assert out["headline"] == "Stop hanging pieces"
    assert out["assessment"] == [
        [["", "You hang "], ["b", "pieces"], ["", " early."]],
        [["", "Second paragraph with "], ["b", "bold"], ["", " end."]],
    ]
    assert out["weaknesses"] == [
        {"n": 1, "title": "Leaves pieces undefended", "evidence": "2 of 4 errors", "fix": "Check what each move leaves."},
        {"n": 2, "title": "Misses checks", "evidence": "1 of 4 errors", "fix": "List your checks first."},
    ]
    assert out["week"] == {"title": "THIS WEEK", "focus": "Look at undefended pieces. Then recheck.",
                           "theme": "Puzzle theme: 'Hanging piece'"}
    assert out["changes"]["title"] == "SUGGESTED PLAN CHANGES"
    first, second = out["changes"]["rows"]
    assert first == {"summary": "Add a Puzzles task on Monday", "reason": "Two hung pieces last week.",
                     "detail": "What exactly: 10 puzzles on 'Hanging piece'", "state": "Applied"}
    assert second == {"summary": "Remove the Strategy task", "reason": "Never ticked.", "detail": "",
                      "state": "Apply it on your PC"}
    assert out["phase"] == {"title": "TRAINING PHASE", "text": "Move to Phase 2: Club player. Numbers look ok."}
    assert out["resources"] == {"title": "BOOKS, COURSES AND OTHER RESOURCES",
                                "rows": [{"title": "Silman (book)", "text": "Already owned · You own it.", "url": ""}]}
    assert out["older"] == [{"uid": "r-old", "date": stats.short_date(db.today()), "headline": "Older habit"}]


def test_an_older_review_by_its_uid(reviews: dict[str, int]) -> None:
    out = _view(mobile_progress.coach_review("r-old"))
    assert out["headline"] == "Older habit" and out["changes"] is None and out["resources"] is None
    assert out["weaknesses"] == [] and out["older"] == []


def test_a_review_that_is_not_here(reviews: dict[str, int]) -> None:
    assert _view(mobile_progress.coach_review("nobody"))["error"] == "none"


def test_the_phase_says_stay_when_the_review_keeps_it(con: sqlite3.Connection) -> None:
    db.put("phase", "1", con)
    stay = dict(REVIEW, recommended_phase=1, plan_changes=[])
    coach.save_review(con, stay, 0.1, "model", 2)
    out = _view(mobile_progress.coach_review())
    assert out["phase"] == {"title": "TRAINING PHASE", "text": "Stay in Phase 1: Foundation. Numbers look ok."}
    assert out["changes"] is None
