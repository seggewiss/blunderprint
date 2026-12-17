"""The main window starts on a fresh database, every screen draws, and nothing talks to the network or the coach.
Also the desktop comforts: the palette, undo, Today's timers, the drill's hints and card feedback, backups."""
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


def test_drill_hints_skip_undo_and_suspend(window, card):
    from blunderprint import srs

    con = db.db()
    drill = window.drill
    window.go(drill)
    assert drill.current is not None and drill.current["key"] == ("game", *card)
    for _ in range(3):
        drill.hint()
    assert "Hint 3 of 3" in drill.feedback.text()
    assert set(drill.board.marks) == {chess.C8, chess.F5}
    assert not drill.btn_hint.isEnabled()
    drill._next()  # a skip counts as Again
    assert [r[0] for r in con.execute("SELECT grade FROM drill_reviews")] == [srs.AGAIN]
    assert drill.current is None
    window.undo()
    assert con.execute("SELECT COUNT(*) FROM drill_reviews").fetchone()[0] == 0
    assert drill.current is not None and not drill.answered
    assert con.execute("SELECT due FROM drill").fetchone()[0] == db.today()
    drill._take_out("suspended")
    assert con.execute("SELECT suspended FROM drill").fetchone()[0] == "suspended"
    assert drill.current is None
    window.undo()
    assert con.execute("SELECT suspended FROM drill").fetchone()[0] is None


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
