"""Games that count: sources on and off, clocks, the first day, games left out by hand. The SQL that everything
learning from games uses and the per-game reason the Games list shows must always agree."""
from __future__ import annotations

import itertools

import pytest

from blunderprint import db, human, pgnio, scope, stats

CHESSCOM = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.01"]
[White "OpponentOne"]
[Black "TestPlayer"]
[Result "0-1"]
[WhiteElo "950"]
[BlackElo "900"]
[TimeControl "600"]
[Link "https://www.chess.com/game/live/123456"]

1. e4 e5 2. Nf3 Nc6 0-1
"""

LICHESS_BULLET = """[Event "Rated Bullet game"]
[Site "https://lichess.org/bullet01"]
[Date "2026.12.17"]
[White "TestPlayer"]
[Black "OpponentTwo"]
[Result "1-0"]
[WhiteElo "1500"]
[BlackElo "1480"]
[TimeControl "60+0"]

1. d4 d5 2. c4 e6 1-0
"""

LICHESS_RAPID = """[Event "Rated Rapid game"]
[Site "https://lichess.org/rapid001"]
[Date "2026.12.16"]
[White "TestPlayer"]
[Black "OpponentThree"]
[Result "1/2-1/2"]
[WhiteElo "1600"]
[BlackElo "1590"]
[TimeControl "900+10"]

1. c4 e5 2. Nc3 Nf6 1/2-1/2
"""

OTB = """[Event "Club championship"]
[Site "Berlin"]
[Date "2026.12.10"]
[White "TestPlayer"]
[Black "Club Member"]
[Result "1-0"]

1. e4 c5 2. Nf3 d6 1-0
"""


@pytest.fixture
def games(con) -> dict[str, int]:
    out = {}
    for name, pgn in (("chesscom", CHESSCOM), ("bullet", LICHESS_BULLET), ("rapid", LICHESS_RAPID), ("otb", OTB)):
        out[name] = pgnio.import_text(con, pgn, ["TestPlayer"])[0][0]
    return out


def set_scope(con, **kw) -> scope.Scope:
    sc = scope.Scope.load(con)
    for k, v in kw.items():
        setattr(sc, k, v)
    sc.save(con)
    return sc


@pytest.mark.parametrize(("tc", "label"), [
    ("900+10", "15+10"), ("600", "10+0"), ("60+0", "1+0"), ("180+2", "3+2"), ("30+0", "½+0"), ("90+0", "1½+0"),
    ("1/86400", "1 day"), ("1/259200", "3 days"), ("40/5400:1800+30", "90+30"), (None, ""), ("-", ""), ("?", ""),
])
def test_clock_labels(tc, label):
    assert scope.clock_label(tc) == label


def test_clocks_sort_shortest_first():
    labels = ["15+10", "1 day", "1+0", "3+2", "10+0", "90+30", "½+0"]
    assert sorted(labels, key=scope.clock_sort_key) == ["½+0", "1+0", "3+2", "10+0", "15+10", "90+30", "1 day"]


def test_origin_of():
    assert scope.origin_of("chess.com") == "chess.com"
    assert scope.origin_of("lichess") == "lichess"
    assert scope.origin_of("pgn", "https://lichess.org/abc") == "lichess"
    assert scope.origin_of("pgn", None, "Chess.com") == "chess.com"
    assert scope.origin_of("file", None, "Berlin") == "otb"
    assert scope.origin_of("pgn") == "otb"


def test_imported_games_get_origin_and_clock(con, games):
    rows = {r["id"]: r for r in con.execute("SELECT id, origin, clock FROM games")}
    assert (rows[games["chesscom"]]["origin"], rows[games["chesscom"]]["clock"]) == ("chess.com", "10+0")
    assert (rows[games["bullet"]]["origin"], rows[games["bullet"]]["clock"]) == ("lichess", "1+0")
    assert (rows[games["rapid"]]["origin"], rows[games["rapid"]]["clock"]) == ("lichess", "15+10")
    assert (rows[games["otb"]]["origin"], rows[games["otb"]]["clock"]) == ("otb", "")


def test_games_from_before_get_their_origin_when_the_app_opens(con, games):
    con.execute("UPDATE games SET origin=NULL, clock=NULL")
    con.commit()
    assert scope.backfill(con) == 4
    assert dict(con.execute("SELECT id, origin FROM games").fetchall())[games["rapid"]] == "lichess"
    assert con.execute("SELECT clock FROM games WHERE id=?", (games["chesscom"],)).fetchone()[0] == "10+0"
    assert scope.backfill(con) == 0


def test_by_default_every_game_counts(con, games):
    sc = scope.Scope.load(con)
    assert sc.everything()
    assert len(stats.user_games(con)) == 4
    assert scope.summary(con) == ("All 4 games count.",
                                  "To leave out bullet or other clocks, choose the games that count in Plan.")


def test_sql_and_reasons_agree(con, games):
    """Every combination of sources, ticks, clocks and dates: where() picks exactly the games reason() passes."""
    con.execute("UPDATE games SET excluded=1 WHERE id=?", (games["otb"],))
    extra = pgnio.import_text(con, LICHESS_RAPID.replace("rapid001", "rapid002").replace("TestPlayer", "Someone"),
                              ["TestPlayer"])[0][0]  # not my game: side not set
    con.commit()
    rows = con.execute("SELECT * FROM games").fetchall()
    assert any(r["id"] == extra and r["user_color"] is None for r in rows)
    origins = scope.ORIGINS
    subsets = [set(c) for n in range(len(origins) + 1) for c in itertools.combinations(origins, n)]
    for used, ticked, clocks, since in itertools.product(subsets, subsets, (None, set(), {"15+10"}, {"1+0", "10+0"}),
                                                         (None, "2026-12-15")):
        sc = scope.Scope({o: o in used for o in origins}, set(ticked), clocks, since)
        cond, params = sc.where()
        by_sql = {r[0] for r in con.execute(f"SELECT g.id FROM games g WHERE {cond}", params)}
        by_python = {r["id"] for r in rows if sc.counts(r)}
        assert by_sql == by_python, (used, ticked, clocks, since)
        shown, sparams = sc.visible("")
        assert {r[0] for r in con.execute(f"SELECT id FROM games WHERE {shown}", sparams)} == \
               {r["id"] for r in rows if not sc.hidden(r)}


def test_reasons_read_well(con, games):
    sc = set_scope(con, clocks={"15+10"}, since="2026-12-05")
    rows = {r["id"]: r for r in con.execute("SELECT * FROM games")}
    assert sc.reason(rows[games["bullet"]]) == "Doesn't count (1+0)"
    assert sc.reason(rows[games["rapid"]]) is None
    assert sc.reason(rows[games["otb"]]) is None  # over the board: any clock
    assert sc.reason(rows[games["chesscom"]]) == "Doesn't count (10+0)"
    sc = set_scope(con, clocks=None)
    assert sc.reason(rows[games["chesscom"]]) == "Doesn't count (before 5 Dec)"
    sc.use["chess.com"] = False
    assert sc.reason(rows[games["chesscom"]]) == "Hidden (chess.com is off)"


def test_learning_follows_the_games_that_count(con, games, monkeypatch):
    monkeypatch.setattr(human, "level_for", lambda _con, _setting=None: None)
    con.execute("INSERT INTO drill(game_id, ply, due) VALUES (?, 2, ?)", (games["bullet"], db.today()))
    con.execute("INSERT INTO drill(game_id, ply, due) VALUES (?, 2, ?)", (games["rapid"], db.today()))
    con.commit()
    assert stats.drill_due(con) == 2
    assert human.player_rating(con) in (900, 1500, 1600)
    set_scope(con, clocks={"15+10"}, origins={"lichess", "otb"})
    assert [g["id"] for g in stats.user_games(con)] == [games["otb"], games["rapid"]]
    assert stats.drill_due(con) == 1  # the bullet game's card is paused, not deleted
    assert con.execute("SELECT COUNT(*) FROM drill").fetchone()[0] == 2
    assert scope.drill_split(con) == (1, 1)
    assert human.player_rating(con) == 1600  # the drill's level follows the games that count
    assert scope.counting_ids(con, [games["bullet"], games["rapid"], games["otb"]]) == [games["rapid"], games["otb"]]
    con.execute("UPDATE games SET excluded=1 WHERE id=?", (games["rapid"],))
    con.commit()
    assert stats.drill_due(con) == 0
    assert scope.drill_split(con) == (0, 2)


def test_summary_and_description(con, games):
    set_scope(con, clocks={"15+10"}, origins={"lichess", "otb"}, use={"chess.com": False, "lichess": True,
                                                                         "otb": True})
    head, rest = scope.summary(con)
    assert head == "2 games count: Lichess 15+10 and over the board."
    assert rest == "1 other and 1 chess.com game aren't in these numbers."
    sc = set_scope(con, clocks=None, origins=set(scope.ORIGINS), use=dict.fromkeys(scope.ORIGINS, True),
                   since="2026-12-05")
    assert sc.describe() == "chess.com, Lichess and over the board, from 5 Dec"
    sc = scope.Scope(origins={"chess.com", "lichess"}, clocks={"15+10", "3+2"})
    assert sc.describe() == "chess.com and Lichess at 3+2, 15+10"
    assert scope.Scope(origins=set()).describe() == "no source ticked"


def test_the_clock_choice_is_remembered(con, games):
    sc = set_scope(con, clocks={"15+10"})
    assert sc.picked == {"15+10"}
    sc = set_scope(con, clocks=None)
    assert scope.Scope.load(con).picked == {"15+10"}
    clocks = scope.played_clocks(con, scope.Scope.load(con))
    assert [(c, cls) for c, cls, _n in clocks] == [("1+0", "bullet"), ("10+0", "rapid"), ("15+10", "rapid")]
    set_scope(con, clocks={"15+10", "5+3"})  # ticked but never played: still listed, so it can be unticked
    assert ("5+3", "blitz", 0) in scope.played_clocks(con)
