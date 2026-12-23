"""The phone's Games (mobile_games.py) on a throwaway database: the list's filters, search and lines, a game's view when
it isn't and is analysed (its board, graph, moves, mistakes, detail), step and goto, flip, notes, the category of a
mistake, the actions on a game, and analysing a game on the phone (the engine is stood in for)."""
from __future__ import annotations

import io
import json
import sqlite3

import chess
import chess.pgn
import pytest

from blunderprint import analysis, db, mobile_games, pgnio, phone

PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.10"]
[White "OpponentOne"]
[Black "TestPlayer"]
[Result "0-1"]

1. Nf3 d5 2. d4 Nf6 3. b3 e6 4. c4 Bb4+ 0-1
"""


class Recorder:
    """A progress object: what the app's would show."""

    def __init__(self) -> None:
        self.texts: list[str] = []

    def report(self, text: str) -> None:
        self.texts.append(text)


@pytest.fixture(autouse=True)
def no_game_open(monkeypatch: pytest.MonkeyPatch) -> None:
    """No game is open at the start of a test (the phone keeps one open between calls)."""
    monkeypatch.setattr(mobile_games, "_open", None)


@pytest.fixture
def game(con: sqlite3.Connection) -> int:
    return pgnio.import_text(con, PGN, ["TestPlayer"])[0][0]


def _analysed(con: sqlite3.Connection, gid: int) -> None:
    """The game with its analysis: every move a row, and Black's 2...Nf6 (index 3) a mistake that Bf5 was better than."""
    game_obj = chess.pgn.read_game(io.StringIO(PGN))
    assert game_obj is not None
    board = game_obj.board()
    for ply, move in enumerate(game_obj.mainline_moves()):
        judged = ply == 3
        con.execute("""INSERT INTO moves(game_id, ply, color, san, uci, fen_before, eval_before, eval_after, best_uci,
                                         best_san, best_line, reply_line, win_drop, cp_loss, accuracy, judgement, category)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (gid, ply, "white" if board.turn == chess.WHITE else "black", board.san(move), move.uci(),
                     board.fen(), 20, 150 if judged else 30, "c8f5" if judged else None, "Bf5" if judged else None,
                     "2... Bf5 3. c4" if judged else "", "3. c4 e6" if judged else "", 0.0, 0, 90.0,
                     "mistake" if judged else "", "Hung a piece" if judged else None))
        board.push(move)
    con.execute("UPDATE games SET analyzed=1, accuracy=71, n_inacc=0, n_mistakes=1, n_blunders=0 WHERE id=?", (gid,))
    con.commit()


def _view(text: str) -> dict:
    return json.loads(text)


# ------------------------------------------------------------------ the list

def test_the_list_shows_the_games_that_count(game: int) -> None:
    screen = _view(mobile_games.games_screen())
    assert screen["title"] == "Games" and screen["query"] == ""
    assert [f["label"] for f in screen["filters"]] == ["All games (1)", "Games that count (1)", "Games that don't (0)"]
    assert [f["selected"] for f in screen["filters"]] == [False, True, False]
    assert screen["count_line"] == "1 game, all count for training"
    assert screen["waiting_line"] == ("1 game waits for analysis. The phone analyses it while it charges, or your PC "
                                      "does when it's on.")
    (row,) = screen["rows"]
    assert row["id"] == game and row["opponent"] == "OpponentOne"
    assert row["result"] == "Win" and row["result_style"] == "good" and row["dimmed"] is False
    assert "Black" in row["line2"] and row["line3"] == "Not analysed"
    assert screen["empty"] is None


def test_an_empty_library_says_so(con: sqlite3.Connection) -> None:
    screen = _view(mobile_games.games_screen())
    assert screen["rows"] == [] and screen["waiting_line"] == ""
    assert screen["empty"] == {"heading": "No games yet",
                               "text": "Sync games asks your backend for your newest Lichess and Chess.com games."}


def test_search_and_the_other_filter(game: int) -> None:
    assert _view(mobile_games.games_screen(query="opponent"))["rows"][0]["id"] == game
    nobody = _view(mobile_games.games_screen(query="nobody"))
    assert nobody["rows"] == [] and nobody["empty"]["heading"] == 'No games match "nobody".'
    assert _view(mobile_games.games_screen(show="other"))["rows"] == []


def test_a_game_left_out_moves_to_the_other_filter(game: int) -> None:
    out = _view(mobile_games.game_action(game, "leave_out"))
    assert out["toast"] == "Left the game out of training. Its drill cards are paused."
    assert _view(mobile_games.games_screen())["rows"] == []
    other = _view(mobile_games.games_screen(show="other"))
    (row,) = other["rows"]
    assert row["dimmed"] is True and row["line3"].endswith("Left out by you")
    assert other["count_line"] == "1 game, 0 count for training, 1 don't"


def test_an_analysed_row_gives_accuracy_and_marks(con: sqlite3.Connection, game: int) -> None:
    _analysed(con, game)
    (row,) = _view(mobile_games.games_screen())["rows"]
    assert row["line3"] == "Accuracy 71% · 1 ?"


# ------------------------------------------------------------------ a game

def test_a_game_that_is_not_analysed_opens_at_the_start(game: int) -> None:
    view = _view(mobile_games.game_open(game))
    assert view["analysed"] is False and view["graph"] is None and view["mistakes"] == []
    assert view["title"] == "OpponentOne vs TestPlayer" and view["header"] == "OpponentOne vs TestPlayer · 0-1"
    assert view["ply"] == 0 and view["last_ply"] == 8 and view["label"] == "Start position"
    assert view["board"]["flip"] is True  # Black's side is at the bottom
    assert phone.plain(view["detail"]) == mobile_games.NOT_ANALYSED
    assert view["mistakes_empty"] == "Analyse the game to see your mistakes."
    assert len(view["moves"]) == 4 and view["moves"][0]["white"]["san"] == "Nf3"
    assert view["sub"].endswith("not analysed yet")


def test_stepping_goto_and_flip(game: int) -> None:
    mobile_games.game_open(game)
    assert _view(mobile_games.game_step("forward"))["label"] == "1.Nf3"
    assert _view(mobile_games.game_step("end"))["label"] == "4...Bb4+"
    assert _view(mobile_games.game_goto(3))["label"] == "2.d4"
    assert _view(mobile_games.game_step("back"))["ply"] == 2
    assert _view(mobile_games.game_step("start"))["ply"] == 0
    assert _view(mobile_games.game_flip())["board"]["flip"] is False


def test_an_analysed_game_opens_at_your_first_mistake(con: sqlite3.Connection, game: int) -> None:
    _analysed(con, game)
    view = _view(mobile_games.game_open(game))
    assert view["analysed"] is True and view["ply"] == 3 and view["label"] == "2...Nf6"
    assert "Mistake, Hung a piece" in phone.plain(view["detail"])
    assert view["graph"]["marks"] == [{"ply": 4, "style": "serious"}]
    assert len(view["graph"]["points"]) == 8
    (mistake,) = view["mistakes"]
    assert mistake == {"ply": 4, "move": "2...Nf6", "mark": "?", "style": "serious", "category": "Hung a piece",
                       "better": "Bf5"}
    assert view["moves"][1]["black"] == {"ply": 4, "san": "Nf6", "mark": "?", "style": "serious"}


def test_the_position_after_a_mistake_says_what_was_better(con: sqlite3.Connection, game: int) -> None:
    _analysed(con, game)
    mobile_games.game_open(game)
    view = _view(mobile_games.game_goto(4))
    text = phone.plain(view["detail"])
    assert text.startswith("2...Nf6? · eval ") and "Mistake, Hung a piece. Better was Bf5 (2... Bf5 3. c4)." in text


def test_a_mistake_is_shown_with_its_arrows(con: sqlite3.Connection, game: int) -> None:
    _analysed(con, game)
    mobile_games.game_open(game)
    view = _view(mobile_games.game_goto(4, focus=True))
    assert view["ply"] == 3 and view["label"] == "2...Nf6"
    assert "<svg" in view["board"]["svg"]
    assert "Better (green arrow): 2...Bf5." in phone.plain(view["detail"])


def test_the_category_of_a_mistake_is_changed_and_restored(con: sqlite3.Connection, game: int) -> None:
    _analysed(con, game)
    mobile_games.game_open(game)
    options = _view(mobile_games.game_categories(4))["options"]
    assert {o["id"]: o["selected"] for o in options}["Hung a piece"] is True
    _view(mobile_games.game_set_category(4, "Opening"))
    assert con.execute("SELECT user_category FROM moves WHERE game_id=? AND ply=3", (game,)).fetchone()[0] == "Opening"
    assert _view(mobile_games.game_view())["mistakes"][0]["category"] == "Opening"
    _view(mobile_games.game_set_category(4, "Hung a piece"))  # the automatic one: stored as NULL
    assert con.execute("SELECT user_category FROM moves WHERE game_id=? AND ply=3", (game,)).fetchone()[0] is None


def test_hide_the_engine(con: sqlite3.Connection, game: int) -> None:
    _analysed(con, game)
    mobile_games.game_open(game)
    view = _view(mobile_games.game_hide_engine(True))
    assert view["hide_engine"] is True and view["graph"] is None and view["detail"] == []
    assert view["hidden_text"] == "Engine hidden. Write your own notes first." and view["mistakes"] == []
    assert view["moves"][1]["black"]["mark"] == ""
    assert "accuracy" not in view["sub"] and "blunders" not in view["sub"]
    shown = _view(mobile_games.game_hide_engine(False))
    assert shown["graph"] is not None and "blunders" in shown["sub"]


def test_notes_are_saved(game: int) -> None:
    mobile_games.game_open(game)
    assert json.loads(mobile_games.game_notes("I was unsure about the bishop.")) == {"saved": "Saved"}
    view = _view(mobile_games.game_view())
    assert view["notes"] == "I was unsure about the bishop." and view["notes_hint"].startswith("Write down what you thought")


def test_the_game_as_pgn(game: int) -> None:
    mobile_games.game_open(game)
    out = _view(mobile_games.game_pgn())
    assert "Nf3" in out["pgn"] and out["name"].endswith(".pgn")


# ------------------------------------------------------------------ actions on a game

def test_the_actions_on_a_game(game: int) -> None:
    actions = _view(mobile_games.game_actions(game))
    assert [a["id"] for a in actions["actions"]] == ["open", "leave_out", "white", "black", "share"]
    assert _view(mobile_games.game_action(game, "leave_out"))["toast"]
    again = _view(mobile_games.game_actions(game))["actions"]
    assert "count_again" in [a["id"] for a in again] and "leave_out" not in [a["id"] for a in again]
    assert _view(mobile_games.game_action(game, "count_again"))["toast"] == "The game counts again."
    assert _view(mobile_games.game_action(game, "white"))["toast"] == "You played White in this game."
    assert db.db().execute("SELECT user_color FROM games WHERE id=?", (game,)).fetchone()[0] == "white"
    assert "Nf3" in _view(mobile_games.game_action(game, "share"))["pgn"]
    assert _view(mobile_games.game_action(game, "website"))["url"] == ""


def test_sync_games_without_a_backend(con: sqlite3.Connection) -> None:
    out = _view(mobile_games.games_sync())
    assert out["state"] == "not_connected" and out["toast"].startswith("This phone isn't connected.")


def test_analyse_now_runs_the_engine(con: sqlite3.Connection, game: int, monkeypatch: pytest.MonkeyPatch) -> None:
    """Analyse now: the analysis on the app's analysis thread (game_analyse), then the save (game_analysed)."""
    from blunderprint import mobile_analysis

    calls: list[str] = []

    def fake(engine, pgn, user_color, time_control, limit, progress=None, cancelled=None):
        calls.append(pgn)
        assert progress is not None
        progress(5, 9)  # the fifth position: after four moves of eight
        return analysis.GameAnalysis()
    monkeypatch.setattr(mobile_analysis, "_analysis_engine", lambda: None)
    monkeypatch.setattr(analysis, "analyse_game", fake)
    mobile_games.game_open(game)
    rec = Recorder()
    assert _view(mobile_games.game_analyse(rec)) == {"ok": True}
    assert len(calls) == 1 and rec.texts == ["Analysing… move 4 of 8"]
    view = _view(mobile_games.game_analysed())
    assert view["analysed"] is True and view["analysing"] is False


def test_analyse_now_says_when_the_engine_dies(con: sqlite3.Connection, game: int,
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    """Stockfish crashing (EngineTerminatedError) gives words, not silence; the game stays not analysed."""
    import chess.engine

    from blunderprint import mobile_analysis

    def crash(*args, **kwargs):
        raise chess.engine.EngineTerminatedError("engine process died unexpectedly (exit code: -11)")
    monkeypatch.setattr(mobile_analysis, "_analysis_engine", lambda: None)
    monkeypatch.setattr(analysis, "analyse_game", crash)
    mobile_games.game_open(game)
    out = _view(mobile_games.game_analyse(Recorder()))
    assert out == {"ok": False, "error": "engine", "text": mobile_analysis.ENGINE_FAILED}
    assert _view(mobile_games.game_analysed())["analysed"] is False
    assert _view(mobile_analysis.analysis_game(game)) == {"ok": False, "stopped": False, "engine_failed": True}


def test_a_game_that_is_not_open_is_an_error(con: sqlite3.Connection) -> None:
    assert "error" in _view(mobile_games.game_view())
