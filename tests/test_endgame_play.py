"""One endgame attempt (endgame_play.Attempt), the phone's endgame functions (mobile_endgames) and the words they share
with the Endgames tab. The tablebase is a stand-in (endgames.probe monkeypatched), so no test reaches Lichess."""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable

import chess
import chess.engine
import pytest

from blunderprint import endgame_play, endgames, mobile_endgames, phone

FLIP = {"win": "loss", "draw": "draw", "loss": "win"}

# White to move: Qg7 is mate in one, Qf6+ is the slip (only a draw), Qf7-f6 throws the win away
MATE = endgames.Position("test-mate", "kqk", "Mate in one", "7k/5Q2/6K1/8/8/8/8/8 w - - 0 1", chess.WHITE, "win",
                         "Queen to g7 is mate.")
KPK = endgames.POSITION["kpk-front"]


def plain(spans) -> str:
    return phone.plain(spans)


def tablebase(player: chess.Color, *, keep: str = "win", draw: tuple[str, ...] = (), best: str | None = None,
              dtm: int | None = None, fail: bool = False) -> Callable[[chess.Board], endgames.Probe]:
    """A stand-in for endgames.probe: moves in `draw` throw the result away, the others keep it. `best` is the best
    move for the player (else the first legal move). fail: the tablebase can't be reached."""
    def probe(board: chess.Board) -> endgames.Probe:
        if fail:
            raise OSError("the tablebase can't be reached")
        mover = board.turn
        keeps = keep if mover == player else FLIP[keep]
        best_move = chess.Move.from_uci(best) if best and mover == player else next(iter(board.legal_moves), None)
        moves = [endgames.MoveInfo(mv, board.san(mv), "draw" if mv.uci() in draw else keeps, None)
                 for mv in board.legal_moves]
        moves.sort(key=lambda m: m.move != best_move)  # best first, as the tablebase lists them
        return endgames.Probe(keeps, best_move, dtm if mover == player else None, moves)
    return probe


class FakeEngine:
    """Stockfish's stand-in: plays the first legal move."""

    def play(self, board: chess.Board, limit: chess.engine.Limit) -> chess.engine.PlayResult:
        return chess.engine.PlayResult(next(iter(board.legal_moves)), None)


def no_engine() -> FakeEngine:
    raise RuntimeError("No chess engine found.")


def attempts(con: sqlite3.Connection) -> list[tuple[int, int]]:
    return [(r[0], r[1]) for r in con.execute("SELECT success, clean FROM endgame_attempts ORDER BY id")]


# ------------------------------------------------------------------ one attempt

def test_a_clean_win_is_solved_cleanly(con, monkeypatch):
    monkeypatch.setattr(endgames, "probe", tablebase(chess.WHITE, dtm=1))
    seen: list[bool] = []
    att = endgame_play.Attempt(no_engine, on_finish=seen.append)
    att.start(MATE)
    assert att.state == "player" and att.best == 1
    assert plain(att.feedback) == "With best play: mate in 1."
    assert att.buttons["takeback"] is False and att.buttons["hint"] is True

    assert att.move("f7g7")
    assert att.state == "over" and att.clean
    assert plain(att.feedback) == ("Solved cleanly. Checkmate. You needed 1 move (best possible: 1).\n"
                                   "K+Q vs K: 1 of 3 clean in a row.")
    assert att.buttons["next"] is True and att.buttons["again"] == "New position"
    assert seen == [True]
    assert attempts(con) == [(1, 1)]


def test_a_slip_then_take_back_is_not_clean(con, monkeypatch):
    monkeypatch.setattr(endgames, "probe", tablebase(chess.WHITE, draw=("f7f6",), best="f7g7", dtm=1))
    seen: list[bool] = []
    att = endgame_play.Attempt(no_engine, on_finish=seen.append)
    att.start(MATE)

    assert att.move("f7f6")
    assert att.state == "slip" and not att.clean and att.slips == 1
    text = plain(att.feedback)
    assert text.startswith("Qf6+ gives away the win. With best play it's now only a draw.")
    assert "Better: Qg7" in text and "Take it back to see them on the board." in text
    assert att.buttons["takeback_primary"] is True and att.buttons["playon"] is True

    att.take_back()
    assert att.state == "player" and not att.clean and att.player_moves == 0
    assert att.board.fen() == chess.Board(MATE.fen).fen()
    assert len(att.arrows) == 3 and att.arrows[0].head == chess.G7
    assert plain(att.feedback).startswith("Taken back. The green arrows show moves that keep the win: Qg7")

    assert att.move("f7g7")
    assert att.state == "over" and not att.clean
    assert plain(att.feedback) == ("Solved, but not cleanly. Checkmate. You needed 1 move (best possible: 1). Slips: 1.\n"
                                   "K+Q vs K: 0 of 3 clean in a row.")
    assert seen == [True]
    assert attempts(con) == [(1, 0)]


def test_a_hint_makes_the_attempt_not_clean(con, monkeypatch):
    monkeypatch.setattr(endgames, "probe", tablebase(chess.WHITE, best="f7g7", dtm=1))
    att = endgame_play.Attempt(no_engine)
    att.start(MATE)

    att.hint()
    assert plain(att.feedback) == "Hint: Qg7#. (This attempt no longer counts as clean.)"
    assert len(att.arrows) == 1 and att.arrows[0].head == chess.G7
    assert not att.clean

    assert att.move("f7g7")
    assert att.state == "over" and not att.clean
    assert plain(att.feedback).startswith("Solved, but not cleanly. Checkmate.")
    assert attempts(con) == [(1, 0)]


def test_give_up_records_a_failure(con, monkeypatch):
    monkeypatch.setattr(endgames, "probe", tablebase(chess.WHITE))
    seen: list[bool] = []
    att = endgame_play.Attempt(no_engine, on_finish=seen.append)
    att.start(KPK)

    att.give_up()
    assert att.state == "over"
    assert plain(att.feedback) == "Not this time. Given up."
    assert att.buttons["giveup"] is False and att.buttons["next"] is True and att.buttons["again"] == "Again"
    assert seen == [False]
    assert attempts(con) == [(0, 0)]


def test_offline_the_tablebase_words_show_and_stockfish_plays(con, monkeypatch):
    monkeypatch.setattr(endgames, "probe", tablebase(chess.WHITE, fail=True))
    att = endgame_play.Attempt(lambda: FakeEngine())
    att.start(MATE)
    assert att.state == "player" and att.best is None  # no tablebase: no 'With best play' line

    assert att.move("f7f6")
    assert att.state == "thinking" and att.offline
    assert plain(att.feedback) == ("The Lichess tablebase can't be reached. "
                                   "Stockfish plays the other side; only the end of the game is judged.")

    att.opponent()
    assert att.state == "player" and att.board.turn == chess.WHITE
    assert plain(att.feedback).startswith("The Lichess tablebase can't be reached.")


def test_no_opponent_at_all_says_so_and_stops(con, monkeypatch):
    monkeypatch.setattr(endgames, "probe", tablebase(chess.WHITE, fail=True))
    att = endgame_play.Attempt(no_engine)
    att.start(MATE)
    att.move("f7f6")
    att.opponent()
    assert att.state == "over"
    assert plain(att.feedback) == ("No opponent: No chess engine found. "
                                   "(no tablebase connection and no engine, see Settings).")
    assert attempts(con) == []  # nothing is recorded: the attempt just stops


def test_an_illegal_move_is_refused(monkeypatch):
    monkeypatch.setattr(endgames, "probe", tablebase(chess.WHITE))
    att = endgame_play.Attempt(no_engine)
    att.start(MATE)
    assert not att.move("a1h8") and not att.move("nonsense")
    assert att.state == "player" and att.board.fen() == chess.Board(MATE.fen).fen()


def test_positions_come_in_the_desktop_order(con):
    assert endgame_play.first_position(con, "kpk").id == "kpk-front"
    assert endgame_play.following_position(con, KPK).id == "kpk-tempo"
    assert endgame_play.first_position(con, "kqk").topic == "kqk"


@pytest.mark.engine
def test_stockfish_plays_when_the_tablebase_is_offline(engine_path, monkeypatch):
    monkeypatch.setattr(endgames, "probe", tablebase(chess.WHITE, fail=True))
    phone.use_engine(engine_path)
    try:
        att = endgame_play.Attempt(phone.engine)
        att.start(MATE)
        assert att.move("f7f6")
        att.opponent()
        assert att.state == "player" and att.board.turn == chess.WHITE
        assert att.offline
    finally:
        phone.close_engine()


# ------------------------------------------------------------------ the phone's functions

@pytest.fixture
def phone_endgames(monkeypatch: pytest.MonkeyPatch):
    """The module's state starts empty: no attempt, no session counts."""
    monkeypatch.setattr(mobile_endgames, "_attempt", None)
    monkeypatch.setattr(mobile_endgames, "_session", [0, 0])
    monkeypatch.setattr(mobile_endgames, "_session_start", None)
    return mobile_endgames


def test_the_phone_plays_a_move_and_the_reply_waits_for_continue(con, monkeypatch, phone_endgames):
    monkeypatch.setattr(endgames, "probe", tablebase(chess.WHITE))
    view = json.loads(phone_endgames.endgames_start("kpk"))
    assert view["state"] == "player" and view["top"] == "K+P vs K · This session: nothing yet"
    assert view["prompt"] == [["b", "You play White: queen the pawn safely."]]
    assert view["setup"] == [["muted", "Pieces: White Kd3, Pd2 · Black Kd6. White to move."]]
    assert "d3e3" in view["board"]["legal"] and view["board"]["flip"] is False and view["board"]["promotion"] == "ask"

    view = json.loads(phone_endgames.endgames_move("d3e3"))
    assert view["state"] == "thinking" and view["then"] == "continue" and view["delay_ms"] == 400
    assert view["board"]["legal"] == []
    assert plain(view["feedback"]) == "Still winning."

    view = json.loads(phone_endgames.endgames_continue())
    assert view["state"] == "player" and "then" not in view
    assert view["buttons"]["takeback"] is True

    assert json.loads(phone_endgames.endgames_done()) == {"message": ""}  # nothing finished: nothing to log


def test_the_session_counts_a_finished_attempt(con, monkeypatch, phone_endgames):
    monkeypatch.setattr(endgames, "probe", tablebase(chess.WHITE))
    json.loads(phone_endgames.endgames_start("kpk"))
    screen = json.loads(phone_endgames.endgames_screen())
    assert screen["session_line"] == "This session: nothing yet" and screen["can_done"] is False

    view = json.loads(phone_endgames.endgames_giveup())
    assert view["state"] == "over" and view["top"] == "K+P vs K · This session: 0 of 1 solved"
    assert view["buttons"]["again"] == "Again" and view["buttons"]["next"] is True
    screen = json.loads(phone_endgames.endgames_screen())
    assert screen["session_line"] == "This session: 0 of 1 solved" and screen["can_done"] is True
    kpk = next(t for t in screen["topics"] if t["id"] == "kpk")
    assert kpk["selected"] is True and kpk["line"].startswith("0 of 5 positions solved cleanly")
    assert screen["show_method"] is False  # tried today: the method folds away

    message = json.loads(phone_endgames.endgames_done())["message"]
    assert message and message != "This session: 0 of 1 solved"
    assert json.loads(phone_endgames.endgames_screen())["session_line"] == "This session: nothing yet"


def test_the_phone_refuses_moves_outside_an_attempt(phone_endgames):
    view = json.loads(phone_endgames.endgames_view())
    assert view["error"] == "error" and "No endgame is running" in view["text"]
    assert json.loads(phone_endgames.endgames_start("nope"))["error"] == "error"


def test_the_screen_lists_the_topics_and_the_method(phone_endgames):
    screen = json.loads(phone_endgames.endgames_screen())
    assert [t["id"] for t in screen["topics"]] == ["kqk", "krk", "kpk", "rook"]
    assert [t["selected"] for t in screen["topics"]] == [True, False, False, False]
    assert screen["show_method"] is True and screen["method"][0][0] == ["b", "Box the king in."]
    assert screen["session_line"] == "This session: nothing yet" and screen["can_done"] is False


# ------------------------------------------------------------------ the words the desktop and the phone share

def test_method_steps_keep_their_bold_words():
    first = endgames.method_spans("kqk")[0]
    assert first[0] == ["b", "Box the king in."]
    assert plain(first).startswith("Box the king in. Put your queen a knight's move away")


def test_the_tab_and_the_phone_say_the_same_for_the_same_situation(con, qtbot, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtGui import QTextDocument

    from blunderprint.ui import theme
    from blunderprint.ui.endgames_tab import EndgamesTab

    def words(html: str) -> str:
        doc = QTextDocument()
        doc.setHtml(html)
        return doc.toPlainText()

    monkeypatch.setattr(endgames, "probe", tablebase(chess.WHITE, fail=True))
    tab = EndgamesTab()
    qtbot.addWidget(tab)
    tab._went_offline()
    att = endgame_play.Attempt(no_engine)
    att.start(KPK)
    att._went_offline()
    assert tab.feedback.text() == theme.spans_html(att.feedback)
    assert words(tab.feedback.text()) == plain(att.feedback)

    monkeypatch.setattr(endgames, "probe", tablebase(chess.WHITE))
    tab.pos = KPK
    tab.game = chess.Board(KPK.fen)
    tab._finish("fail", endgames.GIVEN_UP)
    att = endgame_play.Attempt(no_engine)
    att.start(KPK)
    att.give_up()
    assert words(tab.feedback.text()) == plain(att.feedback) == "Not this time. Given up."
