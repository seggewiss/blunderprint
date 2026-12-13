"""Lichess puzzles without the network: theme names in free text, session sizes, solving, the OAuth handshake."""
from __future__ import annotations

import threading
import urllib.error
import urllib.parse
import urllib.request

import chess
import pytest

from blunderprint import lichess, plan, puzzles


@pytest.mark.parametrize(("text", "themes"), [
    (plan.FOCUS["Hung a piece"][2], ["hangingPiece", "trappedPiece"]),
    (plan.FOCUS["Allowed a tactic"][2], ["fork", "pin", "skewer", "discoveredAttack"]),
    (plan.FOCUS["Allowed mate"][2], ["mateIn1", "mateIn2", "backRankMate"]),
    (plan.FOCUS["Missed tactic"][2], ["fork", "hangingPiece", "discoveredAttack", "attackingF2F7"]),
    (plan.FOCUS["Opening"][2], ["opening"]),
    (plan.FOCUS["Endgame technique"][2], ["endgame"]),
    (plan.FOCUS["Positional"][2], ["advantage"]),
    ("Forks and pins, then a few mate in two puzzles", ["fork", "pin", "mateIn2"]),
    ("Back-rank mates and hanging pieces", ["backRankMate", "hangingPiece"]),
    ("Lichess: 'Hanging piece' (don't rush), \"Mate in 1\"", ["hangingPiece", "mateIn1"]),
    ("Try 'Anastasia's mate' and 'Smothered mate'", ["anastasiaMate", "smotheredMate"]),
    (plan._PUZZLES, []),
    ("Woodpecker-style repetition of workbook exercises", []),
])
def test_themes_in(text, themes):
    assert lichess.themes_in(text) == themes


def test_every_focus_names_a_known_theme():
    for category, (_title, _what, theme_text) in plan.FOCUS.items():
        assert lichess.themes_in(theme_text), category


@pytest.mark.parametrize(("text", "minutes", "count"), [
    (plan._PUZZLES, 10, 10),
    ("Solve 15 puzzles", 10, 15),
    ("Themed puzzles", 12, 12),
])
def test_count_in(text, minutes, count):
    assert puzzles.count_in(text, minutes) == count


# ------------------------------------------------------------------------------------------- solving

def test_setup_move_then_solution():
    s = puzzles.Solver("7k/5ppp/8/8/8/8/5PPP/R5K1 b - - 0 1", ["f7f6", "a1a8"], True)
    s.setup_move()
    assert s.board.turn == chess.WHITE
    assert s.try_move(chess.Move.from_uci("a1a8")) == "solved"
    assert s.done and not s.missed


def test_another_mating_move_is_accepted():
    s = puzzles.Solver("6k1/5ppp/8/8/8/8/5PPP/R2R2K1 w - - 0 1", ["a1a8"], False)
    assert s.try_move(chess.Move.from_uci("d1d8")) == "solved"


def test_a_wrong_move_counts_as_missed():
    s = puzzles.Solver("6k1/5ppp/8/8/8/8/5PPP/R2R2K1 w - - 0 1", ["a1a8"], False)
    assert s.try_move(chess.Move.from_uci("g1f1")) == "wrong"
    assert s.missed


# ------------------------------------------------------------------------------------------- OAuth

def test_login_url():
    login = lichess.Login()
    try:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(login.url).query)
        assert q["client_id"] == [lichess.CLIENT_ID]
        assert q["scope"] == [" ".join(lichess.SCOPES)]
        assert q["code_challenge_method"] == ["S256"]
        assert q["redirect_uri"][0].startswith("http://127.0.0.1:")
        assert "+" not in login.url.split("?", 1)[1]  # spaces as %20: Lichess rejects '+'
    finally:
        login.server.server_close()


def _redirect(login: lichess.Login, **params) -> None:
    t = threading.Thread(target=login.wait, kwargs={"timeout": 10})
    t.start()
    try:
        urllib.request.urlopen(login.redirect + "?" + urllib.parse.urlencode(params), timeout=10).read()
    finally:
        t.join(10)


def test_login_receives_the_code():
    login = lichess.Login()
    _redirect(login, code="abc", state=login.state)
    assert login.code == "abc" and login.error is None


def test_login_rejects_a_foreign_state():
    login = lichess.Login()
    _redirect(login, code="abc", state="someone-else")
    assert login.code is None and login.error


def test_login_reports_a_refusal():
    login = lichess.Login()
    _redirect(login, error="access_denied", state=login.state)
    assert login.error == "You didn't allow the connection on Lichess."
    with pytest.raises(lichess.LichessError):
        login.finish()
