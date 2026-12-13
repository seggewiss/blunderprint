"""The main window starts on a fresh database, every tab draws, and nothing talks to the network or the coach."""
from __future__ import annotations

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


def test_window_title_and_no_background_work(window):
    assert window.windowTitle() == "Blunderprint"
    assert window.coach.review_worker is None
    assert window.coach.chat_worker is None
