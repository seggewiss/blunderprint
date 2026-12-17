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
