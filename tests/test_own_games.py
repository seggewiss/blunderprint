"""Training on your own games on a throwaway database: winning and lost positions counted (swings.py), Play it out
(playout.py), What's hanging? (hanging.py), Where did it go wrong? (spot.py), and the phone's screens for them
(mobile_own.py). Stockfish is a stand-in, except in the one test that asks for a real one."""
from __future__ import annotations

import json
import random
import sqlite3

import chess
import chess.engine
import pytest

from blunderprint import hanging, mobile_own, mobile_progress, own, phone, playout, spot, swings, sync

ROOK_UP = "6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1"


def view(text: str) -> dict:
    out = json.loads(text)
    assert "error" not in out, out
    return out


def plain(v: dict) -> str:
    return phone.plain(v["text"])


def add_game(con: sqlite3.Connection, n: int, result: str, evals: list[int], color: str = "white",
             moves: str = "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d3 d6", judged: dict[int, str] | None = None) -> int:
    """An analysed game that counts. evals: the score (White's view) of every position, one more than the moves used."""
    board, sans = chess.Board(), moves.split()[:len(evals) - 1]
    cur = con.execute("""INSERT INTO games(hash, source, pgn, white, black, result, date, time_class, user_color, user_result,
                                           opponent, analyzed, n_blunders)
                         VALUES (?, 'lichess', ?, 'me', 'them', '*', ?, 'rapid', ?, ?, 'Them', 1, 0)""",
                      (f"h{n}", " ".join(sans) + " *", f"2026-12-{n:02d}", color, result))
    game = cur.lastrowid
    assert game is not None
    for ply, san in enumerate(sans):
        before = board.fen()
        move = board.push_san(san)
        con.execute("""INSERT INTO moves(game_id, ply, color, san, uci, fen_before, eval_before, eval_after, win_drop,
                                         judgement, category)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (game, ply, "white" if ply % 2 == 0 else "black", san, move.uci(), before, evals[ply], evals[ply + 1],
                     0, (judged or {}).get(ply), "Hung a piece" if ply in (judged or {}) else None))
    con.commit()
    return game


# ------------------------------------------------------------------ winning and lost positions

def test_winning_and_lost_games_are_counted_from_your_side(con: sqlite3.Connection) -> None:
    add_game(con, 1, "win", [0, 0, 320, 400, 500])
    add_game(con, 2, "loss", [0, 310, 350, 360, 340, 330, 0, -900])    # winning, then lost
    add_game(con, 3, "draw", [0, 0, 299, 0, 0])                        # never quite winning
    add_game(con, 4, "draw", [0, 0, 400, 500, 0], color="black")       # lost for Black, and saved
    screen = view(mobile_progress.progress_screen())["swings"]
    won, lost = screen["groups"]
    assert won["line"] == "You won 1 of the 2 games where you were clearly winning." and not won["good"]
    assert lost["line"] == "You saved 1 of the 2 games where you were lost." and lost["good"]
    (away,) = won["rows"]
    assert away["line"] == "At best +3.6, winning until move 3, and you lost"
    assert away["ply"] == 5 and not away["good"]
    (saved,) = lost["rows"]
    assert saved["line"] == "At worst -5.0, lost until move 2, and you drew" and saved["good"]
    assert screen["button"] == "Play it out · 1 position"


def test_no_card_without_analysed_games_and_honest_words_without_swings(con: sqlite3.Connection) -> None:
    assert view(mobile_progress.progress_screen())["swings"] is None
    add_game(con, 1, "draw", [0, 10, 20])
    won, lost = view(mobile_progress.progress_screen())["swings"]["groups"]
    assert won["line"] == "You weren't clearly winning in any of these games." and won["rows"] == []
    assert lost["line"] == "You weren't lost in any of these games."


def test_a_game_without_scores_or_result_is_left_out(con: sqlite3.Connection) -> None:
    game = add_game(con, 1, "loss", [0, 400, 400])
    con.execute("UPDATE moves SET eval_before=NULL WHERE game_id=? AND ply=1", (game,))
    other = add_game(con, 2, "loss", [0, 400, 400])
    con.execute("UPDATE games SET user_result=NULL WHERE id=?", (other,))
    games = con.execute("SELECT * FROM games").fetchall()
    assert swings.find(con, games, swings.WINNING) == []


# ------------------------------------------------------------------ Play it out

class Engine:
    """Plays the first legal move and scores the positions from the list, from White's side."""

    def __init__(self, *scores: int) -> None:
        self.scores = list(scores)

    def play(self, board: chess.Board, limit: chess.engine.Limit, *,
             info: chess.engine.Info = chess.engine.INFO_NONE) -> chess.engine.PlayResult:
        cp = self.scores.pop(0) if self.scores else 0
        return chess.engine.PlayResult(next(iter(board.legal_moves)), None,
                                       {"score": chess.engine.PovScore(chess.engine.Cp(cp), chess.WHITE)})


def rook_up(con: sqlite3.Connection, fen: str = ROOK_UP) -> playout.Position:
    game = add_game(con, 1, "loss", [0, 500, 500, 500, 500, 500])
    return playout.Position(con.execute("SELECT * FROM games WHERE id=?", (game,)).fetchone(), 2, fen, 500)


def test_only_positions_that_stayed_winning_in_games_not_won_are_offered(con: sqlite3.Connection) -> None:
    add_game(con, 1, "loss", [0, 0, 400, 500, 500, 500, 500, 0])
    add_game(con, 2, "loss", [0, 0, 900, 0, 0])            # winning for one moment
    add_game(con, 3, "win", [0, 400, 400, 400, 400, 400])  # won
    (pos,) = playout.positions(con)
    assert pos.game["hash"] == "h1" and pos.ply == 4 and pos.score == 500
    assert chess.Board(pos.fen).turn == chess.WHITE
    assert playout.counts(con) == playout.Counts(1, 1)
    own.record(con, own.PLAYOUT, "h1", 4, True)
    assert playout.counts(con) == playout.Counts(1, 0)


def test_checkmate_wins_and_is_recorded(con: sqlite3.Connection) -> None:
    att = playout.Attempt(Engine, rook_up(con))
    assert not att.move("a1a9") and not att.move("a1b2")
    assert att.move("a1a8") and att.state == "over" and att.won
    assert phone.plain(att.feedback) == "Won. Checkmate. You took 1 move."
    (row,) = own.attempts(con, own.PLAYOUT)
    assert row["success"] == 1 and row["game_hash"] == "h1"


def test_stockfish_gives_up_when_it_stays_hopeless(con: sqlite3.Connection) -> None:
    engine = Engine(1200, 1300, 1400)
    att = playout.Attempt(lambda: engine, rook_up(con))
    for uci in ("a1b1", "b1a1", "a1c1"):
        assert att.state == "player" and att.move(uci)
        att.opponent()
    assert att.won and "Stockfish gives up: you're at +14.0" in phone.plain(att.feedback)


def test_the_move_that_let_the_win_go_is_named_with_the_better_one(con: sqlite3.Connection) -> None:
    engine = Engine(520, 30)
    att = playout.Attempt(lambda: engine, rook_up(con))
    att.move("a1b1")
    att.opponent()
    att.move("b1b7")
    att.opponent()
    assert att.state == "over" and att.won is False
    said = phone.plain(att.feedback)
    assert said.startswith("Not won this time. The win is gone.\nIt slipped most with 2.Rb7 (+5.2 to +0.3).")
    assert "Better was 2." in said and len(att.arrows) == 2
    assert att.view_board.fullmove_number == 2 and att.view_board.turn == chess.WHITE
    assert own.attempts(con, own.PLAYOUT)[0]["success"] == 0


def test_stalemate_is_not_a_win(con: sqlite3.Connection) -> None:
    att = playout.Attempt(Engine, rook_up(con, "7k/8/6K1/8/8/8/8/5Q2 w - - 0 1"))
    att.move("f1f7")
    assert att.won is False and "Stalemate: a draw." in phone.plain(att.feedback)


def test_without_stockfish_the_attempt_is_not_counted(con: sqlite3.Connection) -> None:
    def none() -> Engine:
        raise RuntimeError("No chess engine found.")
    att = playout.Attempt(none, rook_up(con))
    att.move("a1b1")
    att.opponent()
    assert att.state == "over" and att.won is None and own.attempts(con, own.PLAYOUT) == []


def test_play_it_out_with_a_real_engine(con: sqlite3.Connection, engine_path: str) -> None:
    engine = chess.engine.SimpleEngine.popen_uci(engine_path)
    try:
        att = playout.Attempt(lambda: engine, rook_up(con, "4k3/8/8/8/8/8/8/3QK2R w K - 0 1"))
        att.move("d1d7")  # gives the queen away for nothing
        att.opponent()
        assert att.state in ("over", "player") and att.scores[-1] < att.scores[0] + 10000
    finally:
        engine.quit()


def test_play_it_out_on_the_phone(con: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    engine = Engine(520, 30)
    monkeypatch.setattr(phone, "engine", lambda: engine)
    empty = view(mobile_own.own_open("playout"))
    assert empty["rows"] == [] and "No game here yet" in plain(empty) and "board" not in empty
    add_game(con, 1, "loss", [0, 0, 400, 500, 500, 500, 500, 0])
    listed = view(mobile_own.own_open("playout"))
    assert listed["rows"][0]["line"] == "+5.0 at move 3, and you lost · not played yet"
    playing = view(mobile_own.own_row(listed["rows"][0]["key"]))
    assert playing["heading"] == "You are White. Win this." and playing["board"]["legal"]
    after = view(mobile_own.own_move("f1c4"))
    assert after["then"] == "continue" and after["board"]["legal"] == []
    assert view(mobile_own.own_continue())["heading"] == "You are White. Win this."
    over = view(mobile_own.own_button("giveup"))
    assert over["heading"] == "Not won" and [b["id"] for b in over["buttons"]] == ["next", "again", "game"]
    assert view(mobile_own.own_back())["rows"][0]["line"].endswith("tried 1 time")
    left = view(mobile_own.own_back())
    assert left["closed"] and left["message"] == "Play it out: 1 position, 0 won. 1 min logged for today."


# ------------------------------------------------------------------ What's hanging?

@pytest.mark.parametrize(("fen", "color", "expected"), [
    ("4k3/8/8/3n4/8/8/8/3RK3 w - - 0 1", chess.BLACK, {"d5": "undefended"}),
    ("4k3/8/2p5/3n4/8/8/8/3RK3 w - - 0 1", chess.BLACK, {}),                             # defended: the rook would be lost
    ("4k3/8/2p5/3n4/4P3/8/8/4K3 w - - 0 1", chess.BLACK, {"d5": "attacked by a pawn"}),
    ("3rk3/8/8/3r4/8/8/3R4/3RK3 w - - 0 1", chess.BLACK, {"d5": "attacked more often than it's defended"}),
    ("4k3/4r3/8/3bR3/8/8/8/3RK3 w - - 0 1", chess.BLACK, {"d5": "undefended"}),  # the king guards e7
    ("4k3/4n3/8/3b4/8/8/8/3RRK2 w - - 0 1", chess.BLACK, {"d5": "its defender can't take back"}),
])
def test_what_can_simply_be_taken(fen: str, color: chess.Color, expected: dict[str, str]) -> None:
    found = hanging.takeable(chess.Board(fen), color)
    assert {chess.square_name(s): why for s, why in found.items()} == expected


def test_a_pinned_piece_does_not_take() -> None:
    free = chess.Board("4k3/8/8/8/8/2n5/4N3/4K3 w - - 0 1")
    assert hanging.takeable(free, chess.BLACK) == {chess.C3: "undefended"}
    pinned = chess.Board("4k3/8/8/4r3/8/2n5/4N3/4K3 w - - 0 1")
    assert chess.C3 not in hanging.takeable(pinned, chess.BLACK)


def test_tapping_the_pieces_on_the_phone(con: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    nothing = view(mobile_own.own_open("hanging"))
    assert "Analyse a game first" in plain(nothing) and nothing["buttons"] == []
    game = add_game(con, 1, "loss", [0] * 10)
    con.execute("UPDATE moves SET fen_before=? WHERE game_id=? AND ply=8",
                ("4k3/8/8/3n4/8/8/6p1/3RK2R w - - 0 1", game))
    first = view(mobile_own.own_open("hanging"))
    assert first["tap"] and [b["label"] for b in first["buttons"]] == ["Nothing hangs", "Done"]
    assert "legal" not in first or not first["board"]["legal"]
    view(mobile_own.own_square("e1"))   # a king and an empty square don't take a tap
    view(mobile_own.own_square("a5"))
    view(mobile_own.own_square("d5"))
    tapped = view(mobile_own.own_square("h1"))
    assert tapped["buttons"][0]["label"] == "Check"
    done = view(mobile_own.own_button("check"))
    assert done["heading"] == "Right" and plain(done).startswith("All 2 found in ")
    assert [r["title"] for r in done["rows"]] == ["Your rook on h1", "Black's knight on d5"]
    assert not done["tap"] and done["top"] == "1 of 1 right"
    view(mobile_own.own_square("d1"))   # locked
    assert len(own.attempts(con, own.HANGING)) == 1
    left = view(mobile_own.own_button("done"))
    assert left["closed"] and "1 position, 1 right" in left["message"]


def test_missed_and_wrong_taps_are_named() -> None:
    board = chess.Board("4k3/8/8/3n4/8/8/8/3RK3 w - - 0 1")
    r = hanging.check(board, {chess.D1})
    assert r.missed == [chess.D5] and r.wrong == [chess.D1] and not r.right
    assert hanging.check(chess.Board(), set()).right


def test_a_new_position_comes_before_one_you_had(con: sqlite3.Connection) -> None:
    add_game(con, 1, "loss", [0] * 10)
    add_game(con, 2, "loss", [0] * 10)
    own.record(con, own.HANGING, "h1", 8, True)
    for seed in range(5):
        pos = hanging.pick(con, random.Random(seed), "2026-12-23")
        assert pos is not None and pos.game["hash"] == "h2"


# ------------------------------------------------------------------ Where did it go wrong?

def test_flag_compare_and_look(con: sqlite3.Connection) -> None:
    game = add_game(con, 1, "loss", [0, 0, 0, 0, 0, -300, -300, -600, -600, -600, -600], judged={4: "mistake", 6: "blunder"})
    listed = view(mobile_own.own_open("spot"))
    assert listed["rows"][0]["line"] == "Loss · not done yet"
    start = view(mobile_own.own_row(str(game)))
    assert start["nav"] == {"label": "Start position", "back": False, "forward": True}
    assert not start["buttons"][0]["enabled"]
    assert "mistake" not in json.dumps(start["rows"])
    first = view(mobile_own.own_button("nav_forward"))
    assert first["buttons"][0]["label"] == "Flag 1.e4 as a mistake"
    view(mobile_own.own_button("flag"))
    view(mobile_own.own_button("nav_forward"))
    theirs = view(mobile_own.own_button("flag"))  # Black's move: not yours to flag
    assert [r["title"] for r in theirs["rows"]] == ["1.e4"]
    for _ in range(3):
        view(mobile_own.own_button("nav_forward"))
    view(mobile_own.own_button("flag"))

    view(mobile_own.own_open("spot"))  # left halfway: it goes on where you were
    again = view(mobile_own.own_row(str(game)))
    assert again["nav"]["label"] == "3.Bc4 · flagged" and len(again["rows"]) == 2

    out = view(mobile_own.own_button("compare"))
    assert plain(out).startswith("You caught 1 of 2.")
    assert [(r["title"], r["line"]) for r in out["rows"]] == [
        ("1.e4", "flagged, but it's fine"), ("3.Bc4?", "you caught it · Hung a piece"),
        ("4.c3??", "you didn't flag it · Hung a piece")]
    look = view(mobile_own.own_row("6"))
    assert look["heading"] == "4.c3??" and plain(look)
    (row,) = own.attempts(con, own.SPOT)
    assert (row["score"], row["total"], row["success"]) == (1, 2, 0)
    assert view(mobile_own.own_button("game"))["game"] == {"id": game, "ply": 6}


def test_from_the_games_own_screen_back_leaves(con: sqlite3.Connection) -> None:
    game = add_game(con, 1, "loss", [0, 0, 0])
    assert view(mobile_own.own_open("spot", game))["back"] == "Back to the game"
    assert view(mobile_own.own_back())["closed"]
    view(mobile_own.own_open("spot", game))
    out = view(mobile_own.own_button("compare"))
    assert plain(out).startswith("No mistakes to catch.")
    kept = spot.attempt(con, "h1")
    assert kept is not None and kept["success"] == 1


def test_trains_rows_and_an_exercise_that_is_gone(con: sqlite3.Connection) -> None:
    assert [r["kind"] for r in mobile_own.train_rows(con)] == ["playout", "hanging", "spot"]
    mobile_own._open = None  # pyright: ignore[reportPrivateUsage]
    assert json.loads(mobile_own.own_button("next"))["error"] == "error"


def test_the_answers_sync(con: sqlite3.Connection) -> None:
    sync.install(con)
    own.record(con, own.HANGING, "h1", 8, True, 2, 2)
    uid = con.execute("SELECT uid FROM own_attempts").fetchone()[0]
    assert uid
    assert con.execute("SELECT COUNT(*) FROM sync_outbox WHERE tbl='own_attempts'").fetchone()[0] == 1
