"""What you did well (praise.py), and where the phone says it: the good moves and the whole-game facts of analysed games on a
throwaway database, a game's Good tab, the Games list, Today's card, Progress, and the drill's words."""
from __future__ import annotations

import datetime as dt
import io
import json
import sqlite3

import chess
import chess.pgn
import pytest

from blunderprint import analysis, db, mobile, mobile_games, mobile_progress, mobile_puzzles, mobile_train, pgnio, phone, praise

QUEEN = ["e4", "e5", "Qh5", "Nc6", "Qg5", "Qxg5", "Nf3", "Qd8"]  # 3.Qg5 gives the queen away, 3...Qxg5 takes it
MATE = ["f3", "e5", "g4", "Qh4#"]


def _pgn(sans: list[str], opponent: str, date: str, result: str) -> str:
    board, text = chess.Board(), ""
    for san in sans:
        text += (f"{board.fullmove_number}. " if board.turn == chess.WHITE else "") + san + " "
        board.push_san(san)
    return (f'[Event "Live Chess"]\n[Site "Chess.com"]\n[Date "{date.replace("-", ".")}"]\n[White "{opponent}"]\n'
            f'[Black "TestPlayer"]\n[Result "{result}"]\n\n{text}{result}\n')


def _game(con: sqlite3.Connection, sans: list[str], wins: dict[int, tuple[float, float]] | None = None,
          judged: dict[int, str] | None = None, opponent: str = "OpponentOne", date: str = "2026-12-01",
          result: str = "0-1", accuracy: float = 70, reply: dict[int, str] | None = None) -> int:
    """An analysed game of TestPlayer (Black). wins: a move's winning chances before and after, for its mover (50 and 50
    when not given); judged: its judgement."""
    pgn = _pgn(sans, opponent, date, result)
    gid = pgnio.import_text(con, pgn, ["TestPlayer"])[0][0]
    game = chess.pgn.read_game(io.StringIO(pgn))
    assert game is not None
    board = game.board()
    for ply, move in enumerate(game.mainline_moves()):
        before, after = (wins or {}).get(ply, (50.0, 50.0))
        con.execute("""INSERT INTO moves(game_id, ply, color, san, uci, fen_before, eval_before, eval_after, win_before,
                                         win_after, best_uci, best_san, best_line, reply_line, win_drop, judgement, category)
                       VALUES (?,?,?,?,?,?,0,?,?,?,?,?,'',?,?,?,?)""",
                    (gid, ply, "white" if board.turn == chess.WHITE else "black", board.san(move), move.uci(), board.fen(),
                     -900 if ply >= 5 else 0, before, after, move.uci(), board.san(move), (reply or {}).get(ply, ""),
                     max(0.0, before - after), (judged or {}).get(ply, ""), "Hung a piece" if ply in (judged or {}) else None))
        board.push(move)
    con.execute("UPDATE games SET analyzed=1, accuracy=? WHERE id=?", (accuracy, gid))
    con.commit()
    return gid


def _queen(con: sqlite3.Connection, **kw) -> int:
    return _game(con, QUEEN, {4: (50, 3), 5: (97, 97)}, {4: "blunder"}, reply={5: "4. Nf3 Qd8"}, **kw)


def _row(con: sqlite3.Connection, gid: int) -> sqlite3.Row:
    return con.execute("SELECT * FROM games WHERE id=?", (gid,)).fetchone()


def _view(text: str) -> dict:
    return json.loads(text)


@pytest.fixture(autouse=True)
def _fresh(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing kept from another test: the games' ids start again with each database."""
    monkeypatch.setattr(praise, "_cache", {})
    monkeypatch.setattr(mobile_games, "_open", None)
    monkeypatch.setattr(mobile_train, "_drill", None)
    monkeypatch.setattr(mobile_train, "_ended", None)


# ------------------------------------------------------------------ the good moves

def test_a_slip_that_is_answered_is_a_good_move(con: sqlite3.Connection) -> None:
    (good,) = praise.good_moves(con, _row(con, _queen(con)))
    assert (good.ply, good.label + good.mark, good.kind) == (5, "3...Qxg5!", praise.SLIP)
    assert good.does == "wins a queen" and good.line == "Wins a queen after 3.Qg5" and good.wins
    assert good.text.startswith("it takes White's queen on g5")
    assert good.text.endswith("Your winning chances went from 50% to 97%.")


def test_checkmate_comes_first_without_a_mark(con: sqlite3.Connection) -> None:
    gid = _game(con, MATE, {2: (45, 0), 3: (100, 100)}, {2: "blunder"})
    (good,) = praise.good_moves(con, _row(con, gid))
    assert (good.label + good.mark, good.kind, good.line) == ("2...Qh4#", praise.MATE, "Ends the game")


def test_taking_back_is_not_praised(con: sqlite3.Connection) -> None:
    sans = ["e4", "d5", "exd5", "Qxd5"]
    gid = _game(con, sans, {2: (60, 40), 3: (60, 60)}, {2: "mistake"})
    assert praise.good_moves(con, _row(con, gid)) == []


def test_the_only_legal_move_and_a_lost_position_are_not_praised(con: sqlite3.Connection) -> None:
    only = ["e4", "f6", "d4", "g5", "Qh5#"]  # White mates: nothing of Black's
    assert praise.good_moves(con, _row(con, _game(con, only, result="1-0"))) == []
    lost = _game(con, QUEEN, {4: (99, 95), 5: (5, 5)}, {4: "mistake"}, opponent="OpponentTwo", reply={5: "4. Nf3 Qd8"})
    con.execute("UPDATE moves SET eval_after=900 WHERE game_id=? AND ply=5", (lost,))
    assert praise.good_moves(con, _row(con, lost)) == []


def test_a_judged_move_is_never_good(con: sqlite3.Connection) -> None:
    gid = _game(con, QUEEN, {4: (50, 3), 5: (97, 90)}, {4: "blunder", 5: "inaccuracy"})
    assert praise.good_moves(con, _row(con, gid)) == []


def test_the_good_moves_follow_a_new_analysis_and_the_side(con: sqlite3.Connection) -> None:
    gid = _queen(con)
    assert praise.good_moves(con, _row(con, gid))
    con.execute("UPDATE moves SET win_drop=20, judgement='mistake' WHERE game_id=? AND ply=5", (gid,))
    assert praise.good_moves(con, _row(con, gid)) == []
    con.execute("UPDATE games SET user_color=NULL WHERE id=?", (gid,))
    assert praise.good_moves(con, _row(con, gid)) == []


# ------------------------------------------------------------------ the whole game

LONG = ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3", "Nf6", "d3", "d6", "O-O", "O-O", "h3", "h6"]


def test_a_clean_stretch_and_a_comeback(con: sqlite3.Connection) -> None:
    gid = _game(con, LONG, {3: (30, 7)})
    assert [(f.title, f.line) for f in praise.facts(con, _row(con, gid), None)] == [
        ("You came back", "From 7% winning chances to a win"), ("Clean stretch", "Moves 1–7 without a mistake")]
    assert praise.highlight(con, _row(con, gid), None) == "You came back from a lost position"


def test_a_mistake_and_a_lost_position_end_the_stretch(con: sqlite3.Connection) -> None:
    broken = _game(con, LONG, judged={5: "mistake"})
    assert praise.facts(con, _row(con, broken), None) == []
    lost = _game(con, LONG, {5: (4, 4)}, opponent="OpponentTwo", result="1-0")
    assert praise.facts(con, _row(con, lost), None) == []


def test_the_most_accurate_game_needs_five(con: sqlite3.Connection) -> None:
    ids = [_game(con, MATE[:3], opponent=f"Opponent{i}", accuracy=60 + i) for i in range(4)]
    assert praise.most_accurate(con) is None
    best = _game(con, MATE[:3], opponent="OpponentBest", accuracy=83.1)
    found = praise.most_accurate(con)
    assert found is not None and found[0] == best and found[1].line == "83%, the best of your games that count"
    assert praise.highlight(con, _row(con, best), found) == "Your most accurate game so far"
    assert praise.highlight(con, _row(con, ids[0]), found) == ""
    for i in range(6):
        _game(con, MATE[:3], opponent=f"Later{i}", accuracy=50, date="2026-12-02")
    later = praise.most_accurate(con)
    assert later is not None and later[1].title == "The most accurate of your last 10 games"


# ------------------------------------------------------------------ the game on the phone

def test_a_game_opens_on_your_best_move(con: sqlite3.Connection) -> None:
    gid = _queen(con)
    con.execute("UPDATE moves SET judgement='mistake' WHERE game_id=? AND ply=3", (gid,))
    con.commit()
    view = _view(mobile_games.game_open(gid))
    assert view["tab"] == "good" and view["label"] == "3...Qxg5!" and view["label_style"] == "good"
    assert view["ply"] == 5 and view["shown"] == 6
    assert [t["label"] for t in view["tabs"]] == ["Moves", "Good (1)", "Mistakes (1)", "Notes"]
    assert view["good"] == [{"ply": 6, "move": "3...Qxg5!", "line": "Wins a queen after 3.Qg5", "kind": "Caught a slip"}]
    assert view["good_empty"] == "" and view["facts"] == [] and view["facts_title"] == ""
    assert phone.plain(view["detail"]).startswith("3...Qxg5! Good move, Caught a slip: it takes White's queen on g5")
    assert view["sub_good"] == "1 good move" and "1 good move, 0 blunders" in view["sub"]
    assert {"ply": 6, "style": "good"} in view["graph"]["marks"]
    assert view["moves"][2]["black"] == {"ply": 6, "san": "Qxg5", "mark": "!", "style": "good"}


def test_a_game_opens_on_the_move_today_or_progress_names(con: sqlite3.Connection) -> None:
    gid = _queen(con)
    con.execute("UPDATE moves SET judgement='mistake' WHERE game_id=? AND ply=3", (gid,))
    con.commit()
    mistake = _view(mobile_games.game_open(gid, 3))
    assert mistake["tab"] == "mistakes" and mistake["label"] == "2...Nc6" and mistake["ply"] == 3
    assert _view(mobile_games.game_open(gid, 5))["tab"] == "good"


def test_hide_engine_hides_the_good_moves(con: sqlite3.Connection) -> None:
    mobile_games.game_open(_queen(con))
    view = _view(mobile_games.game_hide_engine(True))
    assert view["good"] == [] and view["facts"] == [] and view["good_empty"] == mobile_games.HIDDEN
    assert view["tabs"][1]["label"] == "Good" and view["sub_good"] == "" and "good move" not in view["sub"]
    assert view["label"] == "3...Qxg5" and view["label_style"] == "" and view["moves"][2]["black"]["mark"] == ""


def test_the_good_tab_says_when_there_is_nothing(con: sqlite3.Connection) -> None:
    gid = _game(con, MATE[:3])
    assert _view(mobile_games.game_open(gid))["good_empty"] == mobile_games.NO_GOOD
    con.execute("UPDATE games SET analyzed=0 WHERE id=?", (gid,))
    con.commit()
    assert _view(mobile_games.game_view())["good_empty"] == "Analyse the game to see your good moves."
    con.execute("UPDATE games SET analyzed=1, user_color=NULL WHERE id=?", (gid,))
    con.commit()
    assert _view(mobile_games.game_view())["good_empty"] == mobile_games.NO_SIDE


def test_the_list_names_the_best_thing(con: sqlite3.Connection) -> None:
    _queen(con)
    _game(con, MATE[:3], opponent="OpponentTwo")
    rows = {r["opponent"]: r["good"] for r in _view(mobile_games.games_screen())["rows"]}
    assert rows == {"OpponentOne": "3...Qxg5 wins a queen", "OpponentTwo": ""}


# ------------------------------------------------------------------ Today and Progress

def test_today_shows_the_best_move_of_the_last_7_days(con: sqlite3.Connection) -> None:
    today = dt.date.today()
    assert _view(mobile.today())["best_move"] is None
    _queen(con, opponent="OpponentOld", date=(today - dt.timedelta(days=7)).isoformat())
    assert _view(mobile.today())["best_move"] is None
    day = today - dt.timedelta(days=6)
    gid = _queen(con, date=day.isoformat())
    assert _view(mobile.today())["best_move"] == {
        "title": "Your best move this week", "text": "3...Qxg5 against OpponentOne wins a queen",
        "line": f"{day.day} {day:%b} · Show it on the board ›", "game_id": gid, "at": 5}


def test_progress_lists_your_best_moves(con: sqlite3.Connection) -> None:
    first = _queen(con)
    mate = _game(con, MATE, {2: (45, 0), 3: (100, 100)}, {2: "blunder"}, opponent="OpponentTwo", date="2026-12-03")
    screen = _view(mobile_progress.progress_screen())
    assert screen["best"] == {"title": "Your best moves", "text": "Tap one to open it in the game", "rows": [
        {"move": "2...Qh4#", "line": "3 Dec · OpponentTwo · checkmate", "game_id": mate, "ply": 3},
        {"move": "3...Qxg5!", "line": "1 Dec · OpponentOne · wins a queen", "game_id": first, "ply": 5}]}
    assert screen["better"] == {"title": "Getting better", "good": False, "rows": [],
                                "text": "This starts at 20 games that count. You have 2."}


def test_getting_better_compares_ten_games_with_the_ten_before(con: sqlite3.Connection) -> None:
    for i in range(20):
        _game(con, MATE[:2], judged={1: "mistake"} if i < 9 or i in (10, 11) else {}, opponent=f"Opponent{i:02}",
              date=f"2026-11-{i + 1:02}", accuracy=70 if i < 10 else 75)
    better = _view(mobile_progress.progress_screen())["better"]
    assert better["good"] and better["text"] == "Your last 10 games against the 10 before"
    assert better["rows"] == [{"title": "Hung a piece", "text": "2 times, down from 9"},
                              {"title": "Accuracy", "text": "75%, up from 70%"}]
    con.execute("UPDATE games SET accuracy=70")
    con.execute("UPDATE moves SET judgement=''")
    con.commit()
    nothing = _view(mobile_progress.progress_screen())["better"]
    assert nothing["text"] == mobile_progress.NOT_YET and not nothing["good"] and nothing["rows"] == []


# ------------------------------------------------------------------ the drill and the end of a session

@pytest.fixture
def card(con: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> int:
    """A due card at 2...Nc6, whose move is 2...Nf6; the stand-in for Stockfish calls that solved and the rest a miss."""
    gid = _queen(con)
    con.execute("UPDATE moves SET judgement='mistake', category='Opening', best_uci='g8f6', best_san='Nf6' "
                "WHERE game_id=? AND ply=3", (gid,))
    con.execute("INSERT INTO drill(game_id, ply, due) VALUES (?, 3, ?)", (gid, db.today()))
    con.commit()
    nf6 = chess.Move.from_uci("g8f6")

    def check(_engine, _fen, move, _game_uci, **_kw):
        solved = move == nf6
        return analysis.Attempt(ok=solved, drop=0.0 if solved else 20.0, verdict="" if solved else "mistake", cp_played=0,
                                played_pv=[move], best_pv=[nf6],
                                outcome=analysis.SOLVED if solved else analysis.MISTAKE_OUTCOME, move_text="", try_text="")
    monkeypatch.setattr(analysis, "check_attempt", check)
    monkeypatch.setattr(phone, "engine", lambda: None)
    return gid


def test_a_solved_card_says_you_missed_it_in_the_game(card: int) -> None:
    mobile_train.drill_start(False)
    note = _view(mobile_train.drill_move("g8f6"))["result"]["note"]
    assert note == "That's the move you missed against OpponentOne. This time you found it."


def test_a_solved_card_you_missed_before_says_when(con: sqlite3.Connection, card: int) -> None:
    mobile_train.drill_start(False)
    mobile_train.drill_skip()
    con.execute("UPDATE drill_reviews SET at='2026-12-18T10:00:00'")
    con.execute("UPDATE drill SET due=?", (db.today(),))
    con.commit()
    mobile_train.drill_start(False)
    note = _view(mobile_train.drill_move("g8f6"))["result"]["note"]
    assert note == "You missed this card on 18 Dec. This time you found it."


def test_a_session_names_what_it_put_right(card: int) -> None:
    mobile_train.drill_start(True)
    mobile_train.drill_move("g8f6")
    left = _view(mobile_train.drill_leave())
    assert left["praise"] == {"title": "1 of your mistakes put right",
                              "text": "2...Nf6: you missed it against OpponentOne and found it now."}
    assert left["none_solved"] == ""


def test_the_puzzles_after_the_drill_end_with_its_praise(card: int, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mobile_puzzles, "_play", mobile_puzzles._Play())
    monkeypatch.setattr(mobile_puzzles, "_fetch", lambda _sess: False)  # offline
    mobile_train.drill_start(True)
    mobile_train.drill_move("g8f6")
    assert _view(mobile_train.drill_next())["next"] == "puzzles"
    mobile_puzzles.puzzles_start("", "", True)
    done = _view(mobile_puzzles.puzzles_end())
    assert done["praise"]["title"] == "1 of your mistakes put right" and done["none_solved"] == ""
    mobile_puzzles.puzzles_start("fork", "", False)  # a session of its own says nothing of the drill before it
    assert _view(mobile_puzzles.puzzles_end())["praise"] is None


def test_a_session_with_nothing_solved_says_so(card: int) -> None:
    mobile_train.drill_start(True)
    mobile_train.drill_move("b8c6")
    left = _view(mobile_train.drill_leave())
    assert left["praise"] is None and left["none_solved"] == mobile_train.NONE_SOLVED
    assert mobile_train.session_words(None, 5, 0)[1].startswith("None solved this time. The puzzles")
    assert mobile_train.session_words(None, 5, 1) == (None, "") and mobile_train.session_words(None, 0, 0) == (None, "")


def test_the_words_for_several_mistakes_put_right() -> None:
    rival = [("8...Be6", "rival"), ("16...f5", "rival"), ("22...Bc5", "rival")]
    assert praise.put_right(rival) == {
        "title": "3 of your mistakes put right",
        "text": "8...Be6, 16...f5 and 22...Bc5: you missed them against rival and found them now."}
    two = praise.put_right([*rival[:1], ("3.Nxe5", "Other")])
    assert two is not None
    assert two["text"] == "8...Be6 against rival and 3.Nxe5 against Other: you missed them in your games and found them now."
    many = praise.put_right(rival * 2)
    assert many is not None and "22...Bc5 and 3 more: you missed" in many["text"]
    assert praise.put_right([]) is None
