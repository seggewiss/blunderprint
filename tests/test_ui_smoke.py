"""The main window starts on a fresh database, every tab draws, and nothing talks to the network or the coach."""
from __future__ import annotations

import json
import sys

import pytest

pytest.importorskip("PySide6")

from blunderprint import db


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


def test_every_tab_draws(window, qtbot):
    names = [window.tabs.tabText(i) for i in range(window.tabs.count())]
    assert names[0] == "Today"
    assert {"Games", "Play", "Puzzles", "Endgames", "Drill", "Progress", "Coach", "Plan", "Settings"} <= set(names)
    for i in range(window.tabs.count()):
        window.tabs.setCurrentIndex(i)
        qtbot.wait(20)
        assert not window.grab().isNull()


def test_resource_list_in_the_plan_tab(window, qtbot):
    from blunderprint import resources

    window.plan._res_add()
    item = window.plan.res_table.item(0, 0)
    item.setText("Play Winning Chess")
    window.plan.res_table.cellWidget(0, 3).setCurrentText("Working on it")
    row = resources.all_rows(db.db())[0]
    assert (row["title"], row["status"]) == ("Play Winning Chess", "Working on it")
    window.plan.res_table.selectRow(0)
    window.plan._res_delete()
    assert resources.all_rows(db.db()) == []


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
    window.plan.askCoach.emit(plan_tab.FIT_REQUEST)
    assert window.tabs.currentWidget() is window.coach
    assert asked == [plan_tab.FIT_REQUEST]
    assert window.coach.messages == [] and window.coach.chat_id is None  # fresh data, not the old snapshot


def test_window_title_and_no_background_work(window):
    assert window.windowTitle() == "Blunderprint"
    assert window.coach.review_worker is None
    assert window.coach.chat_worker is None
