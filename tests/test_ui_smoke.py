"""The main window starts on a fresh database, every screen draws, and nothing talks to the network or the coach.
Also the desktop comforts: the palette, undo, Today's timers, the one-try drill and puzzles with Export PGN, card
feedback, backups."""
from __future__ import annotations

import datetime as dt
import json
import sys

import chess
import pytest

pytest.importorskip("PySide6")

from blunderprint import db

PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.10"]
[White "OpponentOne"]
[Black "TestPlayer"]
[Result "0-1"]

1. Nf3 d5 2. d4 Nf6 3. b3 e6 4. c4 Bb4+ 0-1
"""


@pytest.fixture
def window(qtbot, con, monkeypatch: pytest.MonkeyPatch):
    # --selftest keeps the window from auto-connecting the board, looking for running games or starting the coach
    monkeypatch.setattr(sys, "argv", [*sys.argv, "--selftest"])
    db.put("coach_auto", "0")
    from blunderprint.ui.main_window import MainWindow

    win = MainWindow()
    qtbot.addWidget(win)
    win.show()
    yield win
    win.close()


@pytest.fixture
def card(con, monkeypatch: pytest.MonkeyPatch) -> tuple[int, int]:
    """One due drill card from an analysed-looking game: Black to move after 1. Nf3 d5 2. d4, played 2...Nf6."""
    from blunderprint import human, pgnio

    monkeypatch.setattr(human, "level_for", lambda _con, _setting=None: None)  # no Maia in the tests
    new, _, _ = pgnio.import_text(con, PGN, ["TestPlayer"])
    board = chess.Board()
    for san in ("Nf3", "d5", "d4"):
        board.push_san(san)
    con.execute("""INSERT INTO moves(game_id, ply, color, san, uci, fen_before, eval_before, eval_after, best_uci,
                                     best_san, best_line, reply_line, judgement, category)
                   VALUES (?, 3, 'black', 'Nf6', 'g8f6', ?, 20, 150, 'c8f5', 'Bf5', '2... Bf5 3. c4', '3. c4 e6',
                           'Mistake', 'Hung a piece')""", (new[0], board.fen()))
    con.execute("INSERT INTO drill(game_id, ply, due) VALUES (?, 3, ?)", (new[0], db.today()))
    con.commit()
    return new[0], 3


def test_every_screen_draws(window, qtbot):
    names = [name for name, _w in window.pages()]
    assert names[0] == "today"
    assert {"drill", "puzzles", "endgames", "play", "games", "progress", "coach review", "plan", "settings"} <= set(names)
    for _name, w in window.pages():
        window.go(w)
        qtbot.wait(20)
        assert window.current() is w
        assert not window.grab().isNull()
    assert set(window.rail.buttons) >= {"today", "train", "games", "progress", "plan", "coach", "settings"}


def test_books_and_courses_in_the_plan(window, qtbot):
    from blunderprint import resources

    books = window.plan.books
    window._plan_page(books)
    empty = books.empty
    assert empty is not None
    qtbot.waitUntil(empty.isVisible)  # Qt shows a label added to a visible list on its next pass
    books.add()
    assert books.empty is None
    books.ed_title.setText("Play Winning Chess")
    books._flush()
    books._save_text()
    books.ed_status.setCurrentText("Working on it")
    row = resources.all_rows(db.db())[0]
    assert (row["title"], row["status"]) == ("Play Winning Chess", "Working on it")
    books.delete()
    assert resources.all_rows(db.db()) == []
    window.undo()
    assert [r["title"] for r in resources.all_rows(db.db())] == ["Play Winning Chess"]


def test_week_plan_edits_beside_the_list(window, qtbot):
    con = db.db()
    week = window.plan.week
    window.go(window.plan)
    assert week.ed_empty.isVisible() and not week.ed_form.isVisible()
    first = con.execute("SELECT * FROM plan_tasks ORDER BY weekday, sort, id LIMIT 1").fetchone()
    week.select(first["id"])
    assert week.ed_form.isVisible() and week.ed_title.text() == first["title"]
    week.ed_minutes.setValue(first["minutes"] + 5)
    assert con.execute("SELECT minutes FROM plan_tasks WHERE id=?", (first["id"],)).fetchone()[0] == first["minutes"] + 5
    week.ed_title.setText("Workbook, level 2")
    week._save_text()
    assert con.execute("SELECT title FROM plan_tasks WHERE id=?", (first["id"],)).fetchone()[0] == "Workbook, level 2"
    week.ed_day.setCurrentIndex(6)  # moves to Sunday, at the end
    moved = con.execute("SELECT weekday, sort FROM plan_tasks WHERE id=?", (first["id"],)).fetchone()
    assert moved["weekday"] == 6
    assert moved["sort"] == con.execute("SELECT MAX(sort) FROM plan_tasks WHERE weekday=6").fetchone()[0]
    before = con.execute("SELECT COUNT(*) FROM plan_tasks").fetchone()[0]
    week.delete_task()
    assert con.execute("SELECT COUNT(*) FROM plan_tasks").fetchone()[0] == before - 1
    window.undo()
    assert con.execute("SELECT COUNT(*) FROM plan_tasks").fetchone()[0] == before
    week.add_task(2)
    added = con.execute("SELECT * FROM plan_tasks WHERE id=?", (week.selected,)).fetchone()
    assert (added["weekday"], added["title"]) == (2, "New task")
    week.reset()  # the recommended plan, with Undo instead of a question
    assert con.execute("SELECT COUNT(*) FROM plan_tasks WHERE title='New task'").fetchone()[0] == 0
    window.undo()
    assert con.execute("SELECT COUNT(*) FROM plan_tasks WHERE title='New task'").fetchone()[0] == 1


def test_milestones_show_your_phase_and_tick_off(window):
    ms = window.plan.milestones
    window._plan_page(ms)
    assert ms.viewing == 1 and ms.mine.isVisible()
    row = ms.rows.itemAt(0).widget()
    row.check.setChecked(True)
    assert db.db().execute("SELECT done FROM milestones WHERE id=?", (row.mid,)).fetchone()[0] == 1
    assert ms.count.text().startswith("1 of ")
    ms._view(2)
    assert ms.make_mine.isVisible()
    ms._make_mine()
    assert db.get("phase") == "2"


def test_chat_plan_changes_apply_from_the_transcript(window, monkeypatch):
    from PySide6.QtCore import QUrl

    from blunderprint import coach

    con = db.db()
    task = con.execute("SELECT * FROM plan_tasks ORDER BY id LIMIT 1").fetchone()
    tab = window.coach
    tab.chat_id = coach.new_chat(con)
    tab.messages = [{"role": "user", "content": "Use my workbook"}]
    answer = (f"Sure.\n\n{coach.CHANGES_FENCE}\n" + json.dumps(
        [{"action": "change", "task_id": task["id"], "minutes": task["minutes"] + 5, "reason": "more time"}]) + "\n```")
    tab._chat_done({"content": [{"type": "text", "text": answer}], "text": answer, "cost": 0, "model": "m"})
    assert "[Apply](bp-apply:1/0)" in tab._changes_markdown(1, tab.messages[1])
    assert "plan-changes" not in tab.transcript.toPlainText()
    tab._link_clicked(QUrl("bp-apply:1/0"))
    assert con.execute("SELECT minutes FROM plan_tasks WHERE id=?", (task["id"],)).fetchone()[0] == task["minutes"] + 5
    assert tab.messages[1]["applied"] == [0]
    saved = json.loads(con.execute("SELECT messages FROM coach_chats WHERE id=?", (tab.chat_id,)).fetchone()[0])
    assert saved[1]["applied"] == [0]


def test_fit_button_asks_the_coach_in_a_new_conversation(window, monkeypatch):
    from blunderprint.ui import plan_tab

    asked = []
    monkeypatch.setattr(window.coach, "send", lambda text=None: asked.append(text))
    window.coach.messages = [{"role": "user", "content": "old question"}]
    window.coach.chat_id = 99
    window.go(window.plan)
    window.plan.askCoach.emit(plan_tab.FIT_REQUEST)
    assert window.coach_panel.isVisible()
    assert window.current() is window.plan  # the coach opens beside the screen, not instead of it
    assert asked == [plan_tab.FIT_REQUEST]
    assert window.coach.messages == [] and window.coach.chat_id is None  # fresh data, not the old snapshot
    window.toggle_coach()
    assert not window.coach_panel.isVisible()


def test_coach_opens_beside_today_without_widening_the_window(window, qtbot):
    window.resize(1400, 900)
    window.go(window.today)
    qtbot.wait(50)
    width = window.width()
    window.toggle_coach(True)
    qtbot.wait(50)
    assert window.width() == width  # the Games list's minimum width doesn't count while Today is on screen


def test_window_title_and_no_background_work(window):
    assert window.windowTitle() == "Blunderprint"
    assert window.coach.review_worker is None
    assert window.coach.chat_worker is None


def test_palette_finds_actions_cards_games_and_settings(window, card):
    from blunderprint.ui.palette import CommandPalette, rank

    commands = window.commands("")
    titles = {c.title for c in commands}
    assert {"Train 10 min", "Back up now", "Export games as PGN", "Keyboard shortcuts"} <= titles
    assert "Drill only Hung a piece cards" in titles
    assert any(c.group == "Settings" for c in commands)
    assert "Back up now" in [c.title for c in rank("backup", commands)[:2]]
    assert rank("train", commands)[0].title == "Train 10 min"
    assert [c.title for c in window._game_commands(db.db(), "opponentone")] == ["vs OpponentOne"]
    palette = CommandPalette(window.commands, window)
    palette.show()
    palette.close()


def test_undo_takes_back_the_last_action_once(window):
    done = []
    window.offer_undo("Did something.", lambda: done.append(1))
    assert window.toast.isVisible()
    window.undo()
    assert done == [1]
    window.undo()  # nothing left: says so instead of running it twice
    assert done == [1]


def test_today_rows_show_a_duration_and_a_timer_button(window, qtbot):
    con = db.db()
    wd = dt.date.today().weekday()
    con.execute("DELETE FROM plan_tasks WHERE weekday=?", (wd,))
    con.execute("INSERT INTO plan_tasks(weekday, sort, area, minutes, title) VALUES (?, 0, 'Workbook', 25, 'Read a chapter')",
                (wd,))
    con.commit()
    window.go(window.today)
    row = window.today._rows[0]
    assert row.dur.text() == "25 min"
    assert row.timer_btn.text() == "Start timer"
    row.timer_btn.click()
    assert "25:00" in row.dur.text() and "left" in row.dur.text()
    assert row.timer_btn.text() == "Pause"
    row.timer_btn.click()
    assert row.timer_btn.text() == "Resume"
    row.check.setChecked(True)  # ticking it off stops the timer and logs the minutes
    assert window.today._timer_row is None
    assert con.execute("SELECT minutes FROM training_log WHERE plan_task IS NOT NULL").fetchall()[0][0] == 25
    assert window.today.total_label.text() == "25 of 25 min"
    window.undo()
    assert con.execute("SELECT COUNT(*) FROM training_log").fetchone()[0] == 0


def _visible_text(widget) -> str:
    """Every label and button the player can see in this widget."""
    from PySide6.QtWidgets import QAbstractButton, QLabel

    found = [*widget.findChildren(QLabel), *widget.findChildren(QAbstractButton)]
    return " ".join(w.text() for w in found if w.isVisible())


def test_turn_line_texts():
    from blunderprint.ui.turn_line import NO_MOVES, last_move_text

    board = chess.Board()
    assert last_move_text(board) == NO_MOVES
    board.push_san("e4")
    assert last_move_text(board) == "1.e4"
    board.push_san("e5")
    assert last_move_text(board) == "1...e5"
    assert last_move_text(chess.Board(board.fen())) is None  # a position without its moves: no row


def test_drill_shows_only_whose_turn_and_the_last_move(window, card):
    drill = window.drill
    window.go(drill)
    assert drill.current is not None and drill.current["key"] == ("game", *card)
    text = _visible_text(drill)
    assert "Black to play" in text and "2.d4" in text
    assert drill.board.lastmove == chess.Move.from_uci("d2d4")
    for leak in ("Hung a piece", "OpponentOne", "Nf6", "Mistake", "Hint", "Show solution", "Open the game"):
        assert leak not in text
    assert drill.btn_next.text() == "Skip" and not drill.btn_export.isVisible()


def test_drill_one_wrong_move_locks_the_card(window, card, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication, QFileDialog

    from blunderprint import analysis, srs
    from blunderprint.ui.board import BEST_ARROW, PLAYED_ARROW
    from blunderprint.ui.export_dialog import PositionDialog

    con = db.db()
    drill = window.drill
    window.go(drill)
    tried, reply = chess.Move.from_uci("e7e6"), chess.Move.from_uci("c2c4")
    bf5, e3 = chess.Move.from_uci("c8f5"), chess.Move.from_uci("e2e3")
    checks = []

    def check(*_args, **_kwargs):
        checks.append(1)
        return analysis.Attempt(ok=False, drop=20, verdict="mistake", cp_played=-300, played_pv=[tried, reply],
                                best_pv=[bf5, e3], outcome=analysis.MISTAKE_OUTCOME,
                                move_text="Bf5 develops the bishop.", try_text="In that line you lose a pawn: 3. c4.")
    monkeypatch.setattr(analysis, "check_attempt", check)
    monkeypatch.setattr(drill, "_engine", lambda: None)
    assert [a[0] for a in drill._wrong_actions()] == ["Suspend card"]  # no category before the move
    drill._attempt(tried)
    assert drill.answered and not drill.board.interactive
    assert [r[0] for r in con.execute("SELECT grade FROM drill_reviews")] == [srs.AGAIN]
    shown = drill.result.texts()
    assert "Mistake: 2...e6" in shown and "In that line you lose a pawn: 3. c4." in shown
    assert "The move: 2...Bf5" in shown and "Bf5 develops the bishop." in shown  # the solution, and why
    assert "answers" not in shown and "red arrow" not in shown and "stays hidden" not in shown
    assert [(a.tail, a.head, a.color) for a in drill.board.arrows] == [
        (tried.from_square, tried.to_square, PLAYED_ARROW), (bf5.from_square, bf5.to_square, BEST_ARROW)]
    assert "Hung a piece" in shown and "In the game you played" in shown and "2...Nf6?" in shown
    assert "Again" in shown
    assert drill.btn_next.text() == "Next card (Space)" and drill.btn_export.isVisible()
    assert [a[0] for a in drill._wrong_actions()] == ["Wrong category…", "Suspend card"]
    assert drill.btn_wrong.isVisible() and not drill.turn.isVisible()

    # Its line on the board, and your move's line with the toggle
    box = drill.result.solution
    assert box.toggle.isVisible() and box.position() == 0
    box.step(1)
    assert drill.board.lastmove == bf5 and drill.board.arrows == []
    box.step(5)  # no further than the line
    assert box.position() == 2 and not box.forward.isEnabled()
    box.show_yours.click()  # back to the start, with both arrows
    assert box.position() == 0 and len(drill.board.arrows) == 2
    box.step(1)
    assert drill.board.lastmove == tried
    drill._attempt(bf5)  # locked: no second try
    assert len(checks) == 1 and con.execute("SELECT COUNT(*) FROM drill_reviews").fetchone()[0] == 1

    # Export PGN…: a dialog with the preview, Copy (the default) and Save as file
    target = tmp_path / "card.pgn"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a, **_k: (str(target), ""))
    seen = []

    def run(dlg):
        seen.append(dlg.preview.toPlainText())
        assert dlg.btn_copy.isDefault() and dlg.btn_save.text() == "Save as file…"
        dlg.copy()
        assert dlg.btn_copy.text() == "Copied ✓" and "Paste it into Fritz" in dlg.info.text()
        dlg.save()
        return 1
    monkeypatch.setattr(PositionDialog, "exec", run)
    drill.export_pgn()
    text = target.read_text(encoding="utf-8")
    assert seen == [text] and QApplication.clipboard().text() == text
    assert drill.current is not None and f'[FEN "{drill.current["fen_before"]}"]' in text
    flat = " ".join(text.split())
    assert "2... e6 { Your try: a mistake. In that line you lose a pawn: 3. c4. }" in flat
    assert "( 2... Bf5 { The move. Bf5 develops the bishop. } 3. e3 )" in flat
    assert window.toast.isVisible() and window.toast.action_btn.text() == "Open"
    assert db.get("pgn_export_dir") == str(tmp_path)
    QApplication.clipboard().clear()
    drill.copy_pgn()  # Ctrl C: straight to the clipboard
    assert QApplication.clipboard().text() == text


def test_drill_sound_move_counts_as_hard_with_an_amber_arrow(window, card, monkeypatch):
    from blunderprint import analysis, export, srs
    from blunderprint.ui.board import BEST_ARROW, SOUND_ARROW

    con = db.db()
    gid, ply = card
    # 2.d4 was White's blunder (-0.2 for Black before it, +5 after); the game's 2...Nf6 kept the -0.2
    con.execute("""INSERT INTO moves(game_id, ply, color, san, uci, fen_before, eval_before, eval_after)
                   VALUES (?, 2, 'white', 'd4', 'd2d4', 'x', 20, -500)""", (gid,))
    con.execute("UPDATE moves SET eval_before=-500, eval_after=20, judgement='blunder', category='Missed tactic' "
                "WHERE game_id=? AND ply=?", (gid, ply))
    con.commit()
    drill = window.drill
    window.go(drill)
    tried, reply = chess.Move.from_uci("e7e6"), chess.Move.from_uci("c2c4")
    bf5 = chess.Move.from_uci("c8f5")
    note = "It gives nothing away: afterwards it's about equal (-0.1). But it lets the chance go."
    monkeypatch.setattr(analysis, "check_attempt", lambda *_a, **_k: analysis.Attempt(
        ok=False, drop=40, verdict="mistake", cp_played=-10, played_pv=[tried, reply], best_pv=[bf5],
        outcome=analysis.SOUND, try_text=note))
    monkeypatch.setattr(drill, "_engine", lambda: None)
    drill._attempt(tried)
    shown = drill.result.texts()
    assert "Sound, not the best: 2...e6" in shown and note in shown
    assert [a.color for a in drill.board.arrows] == [SOUND_ARROW, BEST_ARROW]
    assert not drill.result.solution.toggle.isVisible()  # your line only after a mistake
    assert [r[0] for r in con.execute("SELECT grade FROM drill_reviews")] == [srs.HARD]
    assert "<b style='color:" in shown and ">Hard</b> · back" in shown and "until you find the move" in shown
    assert "In the game you played <b>2...Nf6</b>: sound too, but it let the chance go." in shown
    assert export.LET_GO == "sound, but it let the chance go."
    assert "blunder" not in shown and "??" not in shown and "red arrow" not in shown


def test_focus_mode_ends_with_the_session(window, card):
    drill = window.drill
    window.go(drill)
    drill.start_session(3, "Train 10 min")
    drill.focus_btn.click()
    assert window.rail.isHidden() and drill.focus_btn.text() == "Show the menu"
    drill.focus_btn.click()  # the button brings the menu back
    assert not window.rail.isHidden() and drill.focus_btn.text() == "Focus mode"
    drill.focus_btn.click()
    drill.leave_session()  # Leave (Esc)
    assert not window.rail.isHidden() and not window.topbar.isHidden() and drill.focus_btn.text() == "Focus mode"
    window.toggle_focus(True)
    window.go(window.games)  # another place
    assert not window.rail.isHidden()


def test_drill_skip_counts_as_missed_and_suspend_has_undo(window, card):
    from blunderprint import srs

    con = db.db()
    drill = window.drill
    window.go(drill)
    drill._next()  # Skip counts as Again
    assert [r[0] for r in con.execute("SELECT grade FROM drill_reviews")] == [srs.AGAIN]
    assert drill.current is None and "No cards due" in drill.prompt.text()
    con.execute("DELETE FROM drill_reviews")
    con.execute("UPDATE drill SET due=?", (db.today(),))
    con.commit()
    drill.answered = True
    drill.current = None
    drill.refresh()
    assert drill.current is not None and not drill.answered
    drill._take_out("suspended")
    assert con.execute("SELECT suspended FROM drill").fetchone()[0] == "suspended"
    assert drill.current is None
    window.undo()
    assert con.execute("SELECT suspended FROM drill").fetchone()[0] is None


def test_puzzles_one_wrong_move_locks_the_puzzle(window):
    from blunderprint import puzzles

    con = db.db()
    tab = window.puzzles
    window.go(tab)
    first = {"id": "abc12", "fen": "6k1/5ppp/8/8/8/8/5PPP/R2R2K1 w - - 0 1", "moves": "a1a8", "setup": False,
             "rating": 1450, "themes": "backRankMate mateIn1 short", "url": "https://lichess.org/training/abc12"}
    second = {**first, "id": "def34"}
    for p in (first, second):
        puzzles.store(con, p)
    tab.session = puzzles.Session(themes=["backRankMate"], count=2, title="Themed puzzles")
    tab.queue = [(first, "backRankMate"), (second, "backRankMate")]
    tab._next_puzzle()
    theme_name = puzzles.category(first["themes"], "backRankMate")
    text = _visible_text(tab)
    assert "White to play" in text and theme_name not in text and "Show solution" not in text
    assert tab.session_label.text() == "Themed puzzles · puzzle 1 of 2 · 0 solved"
    assert tab.btn_skip.isVisible() and not tab.btn_next.isVisible() and not tab.setup_card.isVisible()

    tab.board.moveMade.emit(chess.Move.from_uci("g1f1"))  # wrong: ends the puzzle at once
    assert tab.answered and not tab.board.interactive
    shown = tab.result.texts()
    assert "Missed: 1.Kf1" in shown and theme_name in shown and "Puzzle rating 1450" in shown
    assert "The solution: 1.Ra8#" in shown and "checkmate" in shown  # shown after the miss, with why
    assert [a.color for a in tab.board.arrows] == ["red", "green"]
    assert tab.btn_next.isVisible() and tab.btn_export.isVisible() and not tab.btn_skip.isVisible()
    pgn = " ".join(tab._pgn()[0].split())
    assert pgn.count("Kf1") == 1 and "( 1. Ra8# { The solution." in pgn
    tab.result.solution.step(1)
    assert tab.board.board.is_checkmate()
    tab.board.moveMade.emit(chess.Move.from_uci("a1a8"))  # locked
    assert con.execute("SELECT COUNT(*) FROM puzzle_attempts").fetchone()[0] == 1

    tab._next_clicked()
    assert not tab.answered and tab.btn_skip.isVisible()
    tab.skip()  # counts as missed, and shows the solution
    assert [r[0] for r in con.execute("SELECT win FROM puzzle_attempts ORDER BY id")] == [0, 0]
    assert tab.answered and "Skipped" in tab.result.texts() and "The solution: 1.Ra8#" in tab.result.texts()
    assert tab.btn_next.text() == "Finish session (Enter)"
    tab._next_clicked()  # it was the last puzzle, so the session ends
    assert tab.session is None and tab.progress.text() == "Session done" and tab.setup_card.isVisible()


def test_toast_offers_open(window):
    opened = []
    window.toast.show_message("Saved card.pgn", action=("Open", lambda: opened.append(1)))
    assert window.toast.action_btn.isVisible() and not window.toast.undo_btn.isVisible()
    window.toast.action_btn.click()
    assert opened == [1] and not window.toast.isVisible()


def test_training_session_ends_when_no_cards_are_due(window):
    ended = []
    window.drill.sessionEnded.connect(ended.append)
    window.go(window.drill)
    window.drill.start_session(3, "Train 10 min")
    assert window.drill.session_bar.isVisible()
    assert "No cards due" in window.drill.prompt.text()
    window.drill._next()
    assert ended == [True]
    assert not window.drill.session_bar.isVisible()


def test_pgn_export_dialog_copies_and_saves(window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication, QFileDialog

    from blunderprint import export, pgnio
    from blunderprint.ui.export_dialog import ExportDialog, all_games_scope

    con = db.db()
    gid = pgnio.import_text(con, PGN, ["TestPlayer"])[0][0]
    con.execute("UPDATE games SET notes='Short of time.' WHERE id=?", (gid,))
    con.commit()
    dlg = ExportDialog([all_games_scope(con)], window)
    assert "Short of time." in dlg.preview.toPlainText()
    assert not dlg.note.isHidden() and "isn't analysed yet" in dlg.note.text()
    dlg.boxes["notes"].setChecked(False)  # the preview follows the boxes
    assert "Short of time." not in dlg.preview.toPlainText()
    assert dlg.btn_copy.text() == "Copy to clipboard" and dlg.btn_save.text() == "Save as file…"
    dlg.copy()
    assert dlg.btn_copy.text() == "Copied ✓" and dlg.btn_cancel.text() == "Close"
    assert QApplication.clipboard().text().startswith('[Event "Live Chess"]')
    assert not export.load_options().notes  # kept for next time and for Copy PGN
    target = tmp_path / "out.pgn"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a, **_k: (str(target), ""))
    dlg.save()
    assert target.read_text(encoding="utf-8").startswith('[Event "Live Chess"]')
    assert dlg.message == "Saved the game to out.pgn."
    assert db.get(export.FOLDER_KEY) == str(tmp_path)


def test_pgn_export_from_a_game_and_the_games_list(window, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from blunderprint import pgnio
    from blunderprint.ui.export_dialog import ExportDialog

    con = db.db()
    first = pgnio.import_text(con, PGN, ["TestPlayer"])[0][0]
    pgnio.import_text(con, PGN.replace("OpponentOne", "OpponentTwo").replace("2026.12.10", "2026.12.11"), ["TestPlayer"])
    games = window.games
    window.go(games)
    view = games.open_game(first)
    view.notes.setPlainText("Typed just now.")  # still waiting for the typing pause
    view.copy_pgn()
    assert "Typed just now." in QApplication.clipboard().text()
    assert view.btn_copy.text() == "Copied ✓" and window.toast.isVisible()
    view.close()

    seen = []
    monkeypatch.setattr(ExportDialog, "exec", lambda self: seen.append([(s.label, s.detail) for s in self.scopes]) or 0)
    games.search.setText("OpponentOne")
    games.table.selectRow(0)
    games.export_pgn()
    assert seen[-1] == [("The selected game", ""), ("The game shown", "search “OpponentOne”"), ("All 2 games", "")]
    games.export_pgn([first])
    assert seen[-1][0][0] == "OpponentOne vs TestPlayer"


def test_settings_training_backup_and_sections(window):
    from blunderprint import backup, stats

    s = window.settings
    window.go(s)
    s.week_goal.setValue(120)
    s.daily_limit.setValue(20)
    s.save()
    assert stats.week_goal(db.db()) == 120
    assert db.get("drill_daily_limit") == "20"
    s.backup_now()
    assert len(backup.backups()) == 1
    names = [name for name, _w in s.sections()]
    assert "Backups and export" in names


def test_screen_lock_held_while_the_app_is_open(window, power):
    assert power.kinds == {0, 1}  # ticked from the start: display and system, until the app closes
    s = window.settings
    window.go(s)
    assert s.keep_awake.isChecked() and s.keep_awake.isEnabled() and s.awake_row.isHidden()
    s.keep_awake.click()  # takes effect at once, without Save settings
    assert db.get("keep_awake") == "0" and power.kinds == set()
    s.keep_awake.click()
    assert db.get("keep_awake") == "1" and power.kinds == {0, 1}
    window.close()
    assert power.kinds == set() and power.open == set()


def test_screen_lock_refused_says_so_once_and_in_settings(window, power, qtbot):
    from blunderprint import awake

    awake.request().release()
    power.refuse = "create"
    window._keep_awake()  # as at the start
    qtbot.waitUntil(window.toast.isVisible, timeout=3000)
    assert window.toast.label.text() == ("Windows didn't let Blunderprint keep the screen on, so the PC may lock while "
                                         "the app is open. Details in Settings › Screen lock.")
    assert window.toast.action_btn.text() == "Open Settings"
    window.toast.action_btn.click()
    s = window.settings
    assert window.current() is s
    assert s.keep_awake.isChecked() and s.awake_badge.text() == "Didn't work"
    assert s.awake_text.text() == ("Windows didn't let Blunderprint keep the screen on, so the PC may lock as usual. "
                                   "Restart the app to try again. (Windows error 5)")
    s.keep_awake.click()  # unticked: nothing wrong any more
    assert s.awake_row.isHidden()


def test_screen_lock_on_other_systems(window, power, monkeypatch):
    from blunderprint import awake

    monkeypatch.setattr(awake, "supported", lambda: False)
    s = window.settings
    window.go(s)
    assert not s.keep_awake.isChecked() and not s.keep_awake.isEnabled()
    assert s.awake_badge.text() == "Windows only"
    assert s.awake_text.text() == "This works on Windows only for now. Here the computer locks after its usual time."


def test_games_that_count_in_games_plan_settings_and_progress(window, qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox, QPushButton
    from tests.test_scope import CHESSCOM, LICHESS_BULLET, LICHESS_RAPID, OTB

    from blunderprint import pgnio, scope

    con = db.db()
    ids = {name: pgnio.import_text(con, pgn, ["TestPlayer"])[0][0]
           for name, pgn in (("chesscom", CHESSCOM), ("bullet", LICHESS_BULLET), ("rapid", LICHESS_RAPID),
                             ("otb", OTB))}
    sc = scope.Scope.load(con)
    sc.clocks = {"15+10"}
    sc.save(con)

    # Games: every game listed, the ones that don't count dimmed with the reason
    games = window.games
    window.go(games)
    status = {games._gid(r): games.table.item(r, len(games.COLS) - 1).text() for r in range(games.table.rowCount())}
    assert status[ids["bullet"]] == "Doesn't count (1+0)"
    assert status[ids["chesscom"]] == "Doesn't count (10+0)"
    assert status[ids["rapid"]] == "Not analysed"
    assert games.table.item(0, games.COLS.index("Clock")).text() == "1+0"
    assert games.count.text().startswith("4 games, 2 count for training, 2 don't (dimmed)")
    games.show_combo.setCurrentIndex(1)
    assert games.table.rowCount() == 2 and games.show_combo.itemText(1) == "Games that count (2)"
    games.show_combo.setCurrentIndex(0)

    games.set_left_out([ids["rapid"]], True)
    assert scope.counting_ids(con, [ids["rapid"]]) == []
    assert "Left out by you" in [games.table.item(r, len(games.COLS) - 1).text() for r in range(4)]
    window.undo()
    assert scope.counting_ids(con, [ids["rapid"]]) == [ids["rapid"]]

    # Plan › Games that count: tick bullet as well
    page = window.plan.scope
    window._plan_page(page)
    assert window.plan.tabs.currentWidget() is page
    assert page.big.text() == "2"
    qtbot.wait(20)  # new chips show once the event loop runs
    chip = next(b for b in page.findChildren(QPushButton) if b.isVisible() and b.text().endswith("1+0   1"))
    chip.click()
    assert scope.Scope.load(con).clocks == {"15+10", "1+0"}
    assert page.big.text() == "3"

    # Settings: switching chess.com off asks first, then hides its games everywhere
    monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: next(
        b for b in self.buttons() if self.buttonRole(b) == QMessageBox.ButtonRole.AcceptRole))
    s = window.settings
    window.go(s)
    s._source_toggled("chess.com", False)
    assert db.get("use_chesscom") == "0"
    row = s.source_rows["chess.com"]
    assert row.status.text() == "Off · 1 game hidden, 0 drill cards paused" and not row.delete.isHidden()
    window.go(games)
    assert games.table.rowCount() == 3
    assert "1 chess.com game hidden" in games.count.text()
    assert window._game_commands(con, "opponentone") == []

    # Progress says what it's counting
    window.go(window.progress_tab)
    assert window.progress_tab.scope_text.text().startswith("<b>3 games count: Lichess 1+0, 15+10 and over the board.")

    titles = {c.title for c in window.commands("")}
    assert {"Sync games", "Games that count"} <= titles and "Sync chess.com games" not in titles


def test_sync_games_fetches_every_source_that_is_on(window, monkeypatch):
    from blunderprint.ui import main_window

    started = []

    class FakeWorker:
        def __init__(self, jobs, _parent):
            started.append(jobs)
            self.status = self.finishedSync = type("S", (), {"connect": lambda *_a: None})()

        def start(self):
            pass

        def isRunning(self):
            return False

    monkeypatch.setattr(main_window, "SyncWorker", FakeWorker)
    db.put("chesscom_user", "me1")
    db.put("lichess_user", "me2")
    db.put("sync_months", "3")
    window.sync()
    assert started[-1] == [("chess.com", "me1", 3), ("lichess", "me2", 180)]
    db.put("use_chesscom", "0")
    window.sync()
    assert started[-1] == [("lichess", "me2", 180)]
    db.put("use_lichess", "0")
    window.sync(quiet=True)  # nothing on: nothing to fetch, and no message box at start-up
    assert len(started) == 2
