"""The week goal (rest days, freezes), daily backups, and exporting games, statistics and the plan."""
from __future__ import annotations

import datetime as dt
import io
import sqlite3

import chess
import chess.engine
import chess.pgn

from blunderprint import backup, db, export, pgnio, stats

PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.10"]
[White "OpponentOne"]
[Black "TestPlayer"]
[Result "0-1"]

1. Nf3 d5 2. d4 Nf6 3. b3 e6 4. c4 Bb4+ 0-1
"""


# ------------------------------------------------------------------ week goal

def test_weeks_on_goal_counts_a_run():
    assert stats.weeks_on_goal([100, 150, 160], 0, 150) == (2, 1)  # the first week missed: a freeze used
    assert stats.weeks_on_goal([150, 150], 150, 150) == (3, 2)     # this week counts once it's reached
    assert stats.weeks_on_goal([150, 150], 20, 150) == (2, 2)      # and doesn't break the run before that


def test_freezes_run_out_and_come_back():
    assert stats.weeks_on_goal([150, 0, 0, 0], 0, 150) == (0, 0)   # two freezes, then the run ends
    assert stats.weeks_on_goal([0, 0, 150, 150, 150, 150], 0, 150) == (4, 1)  # four weeks on goal earn one back
    assert stats.weeks_on_goal([], 0, 0) == (0, stats.FREEZES)


def test_week_days_and_rest_days(con: sqlite3.Connection):
    con.execute("DELETE FROM plan_tasks WHERE weekday=6")
    wednesday = dt.date(2026, 12, 16)
    con.execute("INSERT INTO training_log(date, area, minutes) VALUES (?, 'Puzzles', 30)",
                ((wednesday - dt.timedelta(days=1)).isoformat(),))
    con.commit()
    days = stats.week_days(con, wednesday)
    assert [d["date"].weekday() for d in days] == list(range(7))
    assert days[1]["minutes"] == 30 and days[2]["today"] and days[3]["future"]
    assert days[6]["rest"] and 6 in stats.rest_days(con)


def test_week_goal_setting_or_the_plan(con: sqlite3.Connection):
    assert stats.week_goal(con) == stats.planned_week(con)
    db.put("week_goal", "120")
    assert stats.week_goal(con) == 120


def test_weekly_minutes_from_the_first_week(con: sqlite3.Connection):
    today = dt.date(2026, 12, 16)
    for day, m in (("2026-11-30", 40), ("2026-12-03", 20), ("2026-12-15", 25)):
        con.execute("INSERT INTO training_log(date, area, minutes) VALUES (?, 'Drill', ?)", (day, m))
    con.commit()
    assert stats.weekly_minutes(con, today) == ([60, 0], 25)


# ------------------------------------------------------------------ backup

def test_daily_backup_and_pruning(con: sqlite3.Connection, tmp_path):
    where = tmp_path / "backups"
    assert backup.due(where)
    for day in range(1, 5):
        backup.make(con, where, keep=3, now=dt.datetime(2026, 12, day, 9, 0, 0))
    names = [p.name for p in backup.backups(where)]
    assert names == ["blunderprint-2026-12-04_090000.db", "blunderprint-2026-12-03_090000.db",
                     "blunderprint-2026-12-02_090000.db"]
    assert not backup.due(where, dt.date(2026, 12, 4)) and backup.due(where, dt.date(2026, 12, 5))
    assert backup.taken(backup.backups(where)[0]) == dt.datetime(2026, 12, 4, 9, 0, 0)
    copy = sqlite3.connect(backup.backups(where)[0])
    assert copy.execute("SELECT COUNT(*) FROM plan_tasks").fetchone()[0] > 0
    copy.close()


def test_restore_brings_back_the_old_state(con: sqlite3.Connection):
    db.put("chesscom_user", "before")
    saved = backup.make(con)
    db.put("chesscom_user", "after")
    safety = backup.restore(con, saved)
    assert db.get("chesscom_user") == "before"
    assert safety.exists() and safety != saved


# ------------------------------------------------------------------ export

def test_pgn_export_has_notes_and_marked_mistakes(con: sqlite3.Connection):
    new, _, _ = pgnio.import_text(con, PGN, ["TestPlayer"])
    gid = new[0]
    con.execute("UPDATE games SET notes='I was short of time.' WHERE id=?", (gid,))
    con.execute("INSERT INTO moves(game_id, ply, color, san, judgement, category, best_san) "
                "VALUES (?, 3, 'black', 'Nf6', 'mistake', 'Missed tactic', 'c5')", (gid,))
    con.commit()
    text = export.games_pgn(con)
    game = chess.pgn.read_game(io.StringIO(text))
    assert game is not None and game.comments == ["I was short of time."]
    node = game.variations[0].variations[0].variations[0].variations[0]  # ply 3: 2...Nf6
    assert chess.pgn.NAG_MISTAKE in node.nags
    assert node.comments == ["Mistake: Missed tactic, better was c5."]


TRAP = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.12"]
[White "TestPlayer"]
[Black "OpponentTwo"]
[Result "0-1"]
[TimeControl "600"]

1. e4 {[%clk 0:09:58]} 1... e5 {[%clk 0:09:57]} 2. Nf3 {[%clk 0:09:55]} 2... Nc6 {[%clk 0:09:54]}
3. Bc4 {[%clk 0:09:50]} 3... Nd4 {[%clk 0:09:41]} 4. Nxe5 {[%clk 0:09:31]} 4... Qg5 {[%clk 0:09:30]}
5. Nxf7 {[%clk 0:09:12]} 5... Qxg2 {[%clk 0:09:21]} 6. Rf1 {[%clk 0:09:05]} 6... Qxe4+ {[%clk 0:09:15]}
7. Be2 {[%clk 0:08:58]} 7... Nf3# {[%clk 0:09:10]} 0-1
"""
# Stockfish 19 at depth 18, White's view; -9999 is Black's mate in 1, -10000 the mate on the board
TRAP_EVALS = [28, 28, 26, 19, 18, 140, -48, -49, -729, -767, -890, -853, -9999, -10000]
TRAP_MARKS = {  # ply: judgement, category, better move, its line
    5: ("mistake", "Opening", "Nf6", "3... Nf6 4. d3 Bc5"),  # the opponent's: never marked
    6: ("blunder", "Allowed a tactic", "Nxd4", "4. Nxd4 exd4 5. O-O Nf6 6. Re1 d6"),
    8: ("blunder", "Hung a piece", "O-O", "5. O-O Qxe5 6. c3 Ne6 7. d4 Qxe4"),
}


def analysed_trap(con: sqlite3.Connection) -> int:
    """The Blackburne Shilling trap, lost as White, with moves rows the way analysis.save writes them."""
    new, _, _ = pgnio.import_text(con, TRAP, ["TestPlayer"])
    gid = new[0]
    game = chess.pgn.read_game(io.StringIO(TRAP))
    assert game is not None
    board = game.board()
    for ply, move in enumerate(game.mainline_moves()):
        judgement, category, best_san, line = TRAP_MARKS.get(ply, (None, None, None, ""))
        best_uci = board.parse_san(best_san).uci() if best_san else None
        con.execute("""INSERT INTO moves(game_id, ply, color, san, uci, fen_before, eval_after, best_uci, best_san,
                                         best_line, judgement, category) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (gid, ply, "white" if board.turn == chess.WHITE else "black", board.san(move), move.uci(), board.fen(),
                     TRAP_EVALS[ply], best_uci, best_san, line, judgement, category))
        board.push(move)
    con.execute("UPDATE games SET analyzed=1, notes='Check what Nd4 attacks before Nxe5.' WHERE id=?", (gid,))
    con.commit()
    return gid


def nodes(text: str) -> list[chess.pgn.ChildNode]:
    game = chess.pgn.read_game(io.StringIO(text))
    assert game is not None
    return list(game.mainline())


def test_pgn_export_with_everything(con: sqlite3.Connection):
    gid = analysed_trap(con)
    text = export.game_pgn(con, gid, export.PgnOptions(notes=True, marks=True, lines=True, evals=True, clocks=True))
    assert '[Annotator "Blunderprint"]' in text
    assert "} {" not in text  # one comment per move
    game = chess.pgn.read_game(io.StringIO(text))
    assert game is not None and game.comments == ["Check what Nd4 attacks before Nxe5."]
    moves = nodes(text)
    nxe5 = moves[6]
    assert nxe5.nags == {chess.pgn.NAG_BLUNDER}
    assert nxe5.comments == ["[%eval -0.48] [%clk 0:09:31] Blunder: Allowed a tactic, better was Nxd4."]
    assert nxe5.parent is not None
    better = nxe5.parent.variations[1]  # the better line, after the move played
    line = [better.san()]
    while better.variations:
        better = better.variations[0]
        line.append(better.san())
    assert line == ["Nxd4", "exd4", "O-O", "Nf6", "Re1", "d6"]
    assert moves[8].comments[0].endswith("Blunder: Hung a piece, better was O-O.")
    assert not moves[5].nags and len(moves[5].parent.variations) == 1  # the opponent's mistake isn't marked
    assert moves[12].eval() == chess.engine.PovScore(chess.engine.Mate(-1), chess.WHITE)
    assert moves[13].eval() is None and moves[13].clock() == 9 * 60 + 10  # the mate on the board has no evaluation
    assert [m.san() for m in moves] == [m.san() for m in nodes(TRAP)]


def test_clean_pgn_export_is_headers_and_moves(con: sqlite3.Connection):
    gid = analysed_trap(con)
    text = export.game_pgn(con, gid, export.PgnOptions(notes=False, marks=False, lines=False, evals=False, clocks=False))
    assert "{" not in text and "$" not in text and "(" not in text and "Annotator" not in text
    assert '[White "TestPlayer"]' in text and text.rstrip().endswith("Nf3# 0-1")
    assert [m.san() for m in nodes(text)] == [m.san() for m in nodes(TRAP)]


def test_pgn_export_defaults_stay_as_they_were(con: sqlite3.Connection):
    gid = analysed_trap(con)
    moves = nodes(export.game_pgn(con, gid))
    assert moves[6].comments == ["[%clk 0:09:31] Blunder: Allowed a tactic, better was Nxd4."]
    assert moves[6].eval() is None and len(moves[6].parent.variations) == 1


def test_unanalysed_games_export_without_analysis(con: sqlite3.Connection):
    new, _, _ = pgnio.import_text(con, TRAP, ["TestPlayer"])
    text = export.game_pgn(con, new[0], export.PgnOptions(lines=True, evals=True))
    assert "Annotator" not in text and "%eval" not in text and "%clk" in text
    assert export.unanalysed(con, new) == 1


def test_comments_that_came_with_the_game_stay(con: sqlite3.Connection):
    club = PGN.replace("4. c4 Bb4+", "4. c4 { Here I wasn't sure. } Bb4+").replace('[Event "Live Chess"]', '[Annotator "Coach"]')
    new, _, _ = pgnio.import_text(con, club, ["TestPlayer"])
    con.execute("INSERT INTO moves(game_id, ply, color, san, judgement, category, best_san) "
                "VALUES (?, 3, 'black', 'Nf6', 'mistake', 'Missed tactic', 'c5')", (new[0],))
    con.commit()
    text = export.game_pgn(con, new[0])
    assert "Here I wasn't sure." in text and '[Annotator "Coach"]' in text and "Blunderprint" not in text


def test_export_file_names_and_order(con: sqlite3.Connection):
    first = pgnio.import_text(con, PGN, ["TestPlayer"])[0][0]
    trap = analysed_trap(con)
    assert export.file_name(con, [trap]) == "2026-12-12 TestPlayer vs OpponentTwo.pgn"
    con.execute("UPDATE games SET white='a/b:c?' WHERE id=?", (trap,))
    assert export.file_name(con, [trap]) == "2026-12-12 abc vs OpponentTwo.pgn"
    assert export.file_name(con, [trap, first], dt.date(2026, 12, 17)) == "Blunderprint 2 games 2026-12-17.pgn"
    assert export.chronological(con, [trap, first]) == [first, trap]  # 10 Dec before 12 Dec
    assert export.unanalysed(con, [trap, first]) == 1


def _card(con: sqlite3.Connection) -> tuple[int, chess.Board]:
    """A drill card: Black to move after 1. Nf3 d5 2. d4, where the game went 2...Nf6 (a mistake) and 2...Bf5 was
    better."""
    gid = pgnio.import_text(con, PGN, ["TestPlayer"])[0][0]
    board = chess.Board()
    for san in ("Nf3", "d5", "d4"):
        board.push_san(san)
    con.execute("""INSERT INTO moves(game_id, ply, color, san, uci, fen_before, best_uci, best_san, best_line,
                                     judgement, category)
                   VALUES (?, 3, 'black', 'Nf6', 'g8f6', ?, 'c8f5', 'Bf5', '2... Bf5 3. c4', 'mistake', 'Hung a piece')""",
                (gid, board.fen()))
    con.commit()
    return gid, board


def test_a_locked_drill_card_as_pgn_opens_at_its_position(con: sqlite3.Connection):
    gid, board = _card(con)
    bf5 = [board.parse_san("Bf5"), chess.Move.from_uci("c2c4")]
    text = export.game_card_pgn(con, gid, 3, [chess.Move.from_uci("e7e6")], "mistake",
                                "In that line you lose a pawn (-1.0): 3. c4.", bf5, "Bf5 develops the bishop.")
    game = chess.pgn.read_game(io.StringIO(text))
    assert game is not None and not game.errors
    assert game.headers["FEN"] == board.fen() and game.headers["SetUp"] == "1"
    assert game.headers["White"] == "OpponentOne" and game.headers["Date"] == "2026.12.10"
    assert game.board().turn == chess.BLACK
    assert [m.uci() for m in game.mainline_moves()] == ["e7e6"]
    assert game.comments == ["Hung a piece. In the game you played 2...Nf6? (mistake)."]
    assert game.end().comments == ["Your try: a mistake. In that line you lose a pawn (-1.0): 3. c4."]
    # The card's move as a variation, with its reason, since the locked card shows it
    move = game.variations[1]
    assert move.move == bf5[0] and move.comments == ["The move. Bf5 develops the bishop."]
    assert [move.move, *(n.move for n in move.mainline())] == bf5
    assert export.game_card_file_name(con, gid, 3) == "2026-12-10 OpponentOne vs TestPlayer, move 2.pgn"


def test_a_drill_card_solved_with_the_move_goes_on_with_its_line(con: sqlite3.Connection):
    gid, board = _card(con)
    bf5 = [board.parse_san("Bf5"), chess.Move.from_uci("c2c4"), chess.Move.from_uci("e7e6")]
    game = chess.pgn.read_game(io.StringIO(export.game_card_pgn(con, gid, 3, bf5[:1], "solved", "", bf5, "Why.")))
    assert game is not None
    assert list(game.mainline_moves()) == bf5 and len(game.variations) == 1
    assert game.variations[0].comments == ["Your try: solved. Why."]


def test_a_game_move_that_only_let_the_chance_go_is_no_blunder_in_the_pgn(con: sqlite3.Connection):
    gid, _board = _card(con)
    # 2.d4 was White's blunder (-0.2 for Black before it, +5 after it); 2...Nf6 kept the -0.2: it only let it go
    con.execute("""INSERT INTO moves(game_id, ply, color, san, uci, fen_before, eval_before, eval_after)
                   VALUES (?, 2, 'white', 'd4', 'd2d4', 'x', 20, -500)""", (gid,))
    con.execute("UPDATE moves SET eval_before=-500, eval_after=20, judgement='blunder', category='Missed tactic' "
                "WHERE game_id=? AND ply=3", (gid,))
    con.commit()
    game = chess.pgn.read_game(io.StringIO(export.game_card_pgn(con, gid, 3, [chess.Move.from_uci("e7e6")], "sound")))
    assert game is not None
    assert game.comments == [f"Missed tactic. In the game you played 2...Nf6: {export.LET_GO}"]
    assert game.end().comments == ["Your try: sound, not the best."]


def test_a_puzzle_as_pgn_has_your_line_and_its_theme():
    start = chess.Board("6k1/5ppp/8/8/8/8/5PPP/R2R2K1 w - - 0 1")
    text = export.puzzle_pgn(start, [chess.Move.from_uci("d1d8")], "solved", "abc12",
                             "https://lichess.org/training/abc12", 1450, "Back rank mate", today=dt.date(2026, 12, 18))
    game = chess.pgn.read_game(io.StringIO(text))
    assert game is not None
    assert game.headers["FEN"] == start.fen() and game.headers["Event"] == "Lichess puzzle abc12"
    assert game.headers["Site"] == "https://lichess.org/training/abc12" and game.headers["Date"] == "2026.12.18"
    assert game.comments == ["Back rank mate. Puzzle rating 1450."]
    assert [m.uci() for m in game.mainline_moves()] == ["d1d8"]
    assert export.puzzle_file_name("abc/12") == "Lichess puzzle abc12.pgn"
    assert export.move_label(start, chess.Move.from_uci("d1d8")) == "1.Rd8#"


def test_a_missed_puzzle_as_pgn_has_the_solution_where_you_went_wrong():
    start = chess.Board("6k1/5ppp/8/8/8/8/5PPP/R2R2K1 w - - 0 1")
    kf1, rd8 = chess.Move.from_uci("g1f1"), chess.Move.from_uci("d1d8")
    game = chess.pgn.read_game(io.StringIO(export.puzzle_pgn(start, [kf1], "missed", "abc12", solution=[rd8],
                                                             solution_at=0, solution_text="Rd8 is checkmate.")))
    assert game is not None
    assert list(game.mainline_moves()) == [kf1] and game.end().comments == ["Your try: missed."]
    assert game.variations[1].move == rd8 and game.variations[1].comments == ["The solution. Rd8 is checkmate."]
    # Skipped before a move: the solution is the main line
    game = chess.pgn.read_game(io.StringIO(export.puzzle_pgn(start, [], "skipped", "abc12", solution=[rd8])))
    assert game is not None and list(game.mainline_moves()) == [rd8] and "Skipped." in game.comments[0]


def test_export_choices_are_remembered(con: sqlite3.Connection):
    assert export.load_options() == export.PgnOptions()
    export.save_options(export.PgnOptions(evals=True, clocks=False))
    assert export.load_options() == export.PgnOptions(evals=True, clocks=False)
    db.put(export.OPTIONS_KEY, "not json")
    assert export.load_options() == export.PgnOptions()


def test_csv_and_calendar(con: sqlite3.Connection):
    pgnio.import_text(con, PGN, ["TestPlayer"])
    lines = export.games_csv(con).splitlines()
    assert lines[0].startswith("date,white,black") and "OpponentOne" in lines[1]
    ics = export.plan_ics(con, dt.date(2026, 12, 16))
    assert ics.startswith("BEGIN:VCALENDAR\r\n") and ics.rstrip().endswith("END:VCALENDAR")
    assert ics.count("BEGIN:VEVENT") == con.execute("SELECT COUNT(*) FROM plan_tasks").fetchone()[0]
    assert "RRULE:FREQ=WEEKLY;BYDAY=" in ics
    assert all(len(line.encode()) <= 75 for line in ics.split("\r\n"))
