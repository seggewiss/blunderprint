"""Main window: tabs, background analysis queue, sync, status bar."""
from __future__ import annotations

import datetime as dt
import os
import sys
import traceback

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTabWidget,
    QWidget,
)

from .. import __version__, coach, db, lichess
from . import theme
from .coach_tab import CoachTab
from .drill import DrillTab
from .eboard_link import controller as eboard_controller
from .endgames_tab import EndgamesTab
from .games import GamesTab
from .plan_tab import PlanTab
from .play_tab import PlayTab
from .progress import ProgressTab
from .puzzles_tab import PuzzlesTab
from .settings_tab import SettingsTab
from .today import TodayTab
from .workers import AnalysisWorker, SyncWorker

APP_TITLE = "Blunderprint"


def app_icon() -> QIcon:
    ico = db.asset("icon.ico")
    if ico.exists():
        return QIcon(str(ico))
    icon = QIcon()
    for size in (16, 32, 48, 256):
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(theme.ACCENT))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(0, 0, size, size, size * 0.2, size * 0.2)
        p.setPen(QColor("white"))
        f = QFont("Segoe UI Symbol")
        f.setPixelSize(int(size * 0.78))
        p.setFont(f)
        p.drawText(pm.rect(), Qt.AlignCenter, "♞")
        p.end()
        icon.addPixmap(pm)
    return icon


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.setWindowIcon(app_icon())
        self.resize(1400, 900)
        db.db()

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.today = TodayTab()
        self.games = GamesTab()
        self.drill = DrillTab()
        self.play = PlayTab()
        self.puzzles = PuzzlesTab()
        self.endgames = EndgamesTab()
        self.progress_tab = ProgressTab()
        self.coach = CoachTab()
        self.plan = PlanTab()
        self.settings = SettingsTab()
        for w, name in ((self.today, "Today"), (self.games, "Games"), (self.play, "Play"), (self.puzzles, "Puzzles"),
                        (self.endgames, "Endgames"), (self.drill, "Drill"), (self.progress_tab, "Progress"), (self.coach, "Coach"),
                        (self.plan, "Plan"), (self.settings, "Settings")):
            self.tabs.addTab(w, name)
        self.setCentralWidget(self.tabs)
        self.tabs.currentChanged.connect(self._tab_changed)

        self.today.openDrill.connect(lambda: self.tabs.setCurrentWidget(self.drill))
        self.today.openSettings.connect(lambda: self.tabs.setCurrentWidget(self.settings))
        self.today.openCoach.connect(lambda: self.tabs.setCurrentWidget(self.coach))
        self.today.startPuzzles.connect(self.start_puzzles)
        self.today.startGame.connect(self.start_game)
        self.today.startEndgames.connect(self.start_endgames)
        self.endgames.dataChanged.connect(self._soon_refresh)
        self.today.openGame.connect(self.games.open_game)
        self.play.openSettings.connect(lambda: self.tabs.setCurrentWidget(self.settings))
        self.play.dataChanged.connect(self._soon_refresh)
        self.play.openGame.connect(self.games.open_game)
        self.play.gameImported.connect(self._game_imported)
        self.play.tabText.connect(lambda text: self.tabs.setTabText(self.tabs.indexOf(self.play), text))
        self.play.notice.connect(self._notice)
        self.puzzles.openSettings.connect(lambda: self.tabs.setCurrentWidget(self.settings))
        self.puzzles.dataChanged.connect(self._soon_refresh)
        self.coach.openSettings.connect(lambda: self.tabs.setCurrentWidget(self.settings))
        self.coach.dataChanged.connect(self._soon_refresh)
        self.coach.reviewWritten.connect(self._review_written)
        self.games.analyseRequested.connect(self.request_analysis)
        self.games.syncRequested.connect(self.sync)
        self.games.dataChanged.connect(self._soon_refresh)
        self.drill.openGame.connect(self.games.open_game)
        self.drill.dataChanged.connect(self._soon_refresh)
        self.drill.askCoach.connect(self._ask_coach)
        self.progress_tab.openGame.connect(self.games.open_game)
        self.plan.dataChanged.connect(self._soon_refresh)
        self.plan.askCoach.connect(self._ask_coach)
        self.settings.changed.connect(self._soon_refresh)
        self.settings.reanalyseAll.connect(
            lambda: self.request_analysis([r[0] for r in db.db().execute("SELECT id FROM games ORDER BY date DESC")]))

        bar = self.statusBar()
        bar.setStyleSheet(f"QStatusBar {{ background: {theme.SURFACE}; border-top: 1px solid {theme.BORDER}; }}")
        status = QWidget()
        sl = QHBoxLayout(status)
        sl.setContentsMargins(8, 2, 8, 2)
        self.status = QLabel("Ready")
        self.status.setObjectName("muted")
        self.bar = QProgressBar()
        self.bar.setFixedWidth(220)
        self.bar.setRange(0, 100)
        self.bar.hide()
        self.cancel = QPushButton("Stop")
        self.cancel.hide()
        self.cancel.clicked.connect(self._cancel)
        self.eboard_label = QLabel()
        self.eboard_label.setObjectName("muted")
        self.eboard_label.hide()
        sl.addWidget(self.status, 1)
        sl.addWidget(self.eboard_label)
        sl.addWidget(self.bar)
        sl.addWidget(self.cancel)
        bar.addWidget(status, 1)
        eb = eboard_controller()
        eb.status.connect(self._eboard_status)
        if "--selftest" not in sys.argv:
            QTimer.singleShot(1000, eb.autostart)

        self.worker: AnalysisWorker | None = None
        self.sync_worker: SyncWorker | None = None
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.timeout.connect(self._refresh_current)
        self._day = dt.date.today()
        self._midnight = QTimer(self)
        self._midnight.timeout.connect(self._check_day)
        self._midnight.start(60_000)
        self._refresh_current()

        pending = [r[0] for r in db.db().execute("SELECT id FROM games WHERE analyzed=0 ORDER BY date DESC")]
        if pending and db.get("auto_analyze") == "1":
            QTimer.singleShot(800, lambda: self.request_analysis(pending))
        elif "--selftest" not in sys.argv:
            QTimer.singleShot(4000, self._maybe_review)
        if "--selftest" not in sys.argv and lichess.can_play():
            QTimer.singleShot(2500, self.play.check_ongoing)  # a game left going on when the app was closed

    # ------------------------------------------------------------------ coach
    def _maybe_review(self) -> None:
        """Start the weekly review in the background when it's due and the player allowed it."""
        if (db.get("coach_auto") != "1" or not coach.has_credentials() or self.coach.busy()
                or (self.worker is not None and self.worker.isRunning())):
            return
        reason = coach.review_due(db.db())
        if reason and self.coach.run_review(auto=True):
            self.status.setText(f"{reason} Your coach is writing this week's review…")

    def _review_written(self, headline: str) -> None:
        self.status.setText(f"New coach review: {headline}")
        self._soon_refresh()

    def start_puzzles(self, session) -> None:
        self.tabs.setCurrentWidget(self.puzzles)
        self.puzzles.start_session(session)

    def start_game(self, session) -> None:
        self.tabs.setCurrentWidget(self.play)
        self.play.start(session)

    def start_endgames(self) -> None:
        self.tabs.setCurrentWidget(self.endgames)
        if self.endgames.state in ("idle", "over"):
            self.endgames.start_topic()

    def _game_imported(self, gid: int) -> None:
        self.games.refresh()
        self._soon_refresh()
        if db.get("auto_analyze") == "1":
            self.request_analysis([gid])

    def _eboard_status(self, text: str) -> None:
        self.eboard_label.setText(text)
        self.eboard_label.setVisible(bool(text))

    def _notice(self, text: str) -> None:
        self.status.setText(text)
        if not self.isActiveWindow():
            QApplication.alert(self, 0)

    # ------------------------------------------------------------------ refresh
    def _tab_changed(self, _i) -> None:
        self._refresh_current()

    def _refresh_current(self) -> None:
        w = self.tabs.currentWidget()
        if hasattr(w, "refresh"):
            w.refresh()

    def _ask_coach(self, question: str) -> None:
        self.tabs.setCurrentWidget(self.coach)
        self.coach.ask_in_new_chat(question)

    def _soon_refresh(self) -> None:
        self._refresh_timer.start(400)

    def _check_day(self) -> None:
        if dt.date.today() != self._day:
            self._day = dt.date.today()
            self._refresh_current()

    # ------------------------------------------------------------------ analysis
    def request_analysis(self, ids: list) -> None:
        if not ids:
            return
        if self.worker is not None and self.worker.isRunning():
            self.worker.add(ids)
            return
        self.worker = AnalysisWorker(ids, self)
        self.worker.progress.connect(self._progress)
        self.worker.gameDone.connect(self._game_done)
        self.worker.failed.connect(self._failed)
        self.worker.finished.connect(self._analysis_finished)
        self.bar.show()
        self.cancel.show()
        self.status.setText("Starting the engine…")
        self.worker.start()

    def _progress(self, text: str, pct: int) -> None:
        self.status.setText(text)
        self.bar.setValue(pct)

    def _game_done(self, gid: int) -> None:
        self.games.game_analysed(gid)
        self._soon_refresh()

    def _failed(self, msg: str) -> None:
        self.status.setText(msg)
        if "engine" in msg.lower():
            QMessageBox.warning(self, "Analysis", msg)

    def _analysis_finished(self) -> None:
        done = self.worker.done if self.worker else 0
        self.bar.hide()
        self.cancel.hide()
        self.status.setText(f"Analysis finished: {done} game(s)." if done else "Ready")
        self._soon_refresh()
        if "--selftest" not in sys.argv:
            QTimer.singleShot(1500, self._maybe_review)

    def _cancel(self) -> None:
        if self.worker is not None:
            self.worker.cancel()
            self.status.setText("Stopping after the current position…")

    # ------------------------------------------------------------------ sync
    def sync(self, site: str) -> None:
        if self.sync_worker is not None and self.sync_worker.isRunning():
            return
        key = "chesscom_user" if site == "chess.com" else "lichess_user"
        user = db.get(key).strip()
        if not user:
            user, ok = QInputDialog.getText(self, f"Sync {site}", f"Your {site} username:")
            user = user.strip()
            if not ok or not user:
                return
            db.put(key, user)
        months = int(db.get("sync_months") or 3)
        amount = months if site == "chess.com" else (200 if months == 0 else min(500, 60 * months))
        self.sync_worker = SyncWorker(site, user, amount, self)
        self.sync_worker.status.connect(self.status.setText)
        self.sync_worker.finishedSync.connect(self._synced)
        self.status.setText(f"Connecting to {site}…")
        self.sync_worker.start()

    def _synced(self, new: list, dupes: int, error: str) -> None:
        if error:
            self.status.setText(f"Sync failed: {error}")
            QMessageBox.warning(self, "Sync", f"Sync failed: {error}")
            return
        self.status.setText(f"Sync done: {len(new)} new game(s), {dupes} already here.")
        self.games.refresh()
        self._soon_refresh()
        if new and db.get("auto_analyze") == "1":
            self.request_analysis(new)

    # ------------------------------------------------------------------ close
    def closeEvent(self, e) -> None:
        if self.play.state == "playing" and QMessageBox.question(
                self, APP_TITLE, "A game is going on on Lichess. If you close the app, your clock keeps running; "
                "you can continue the game when you start the app again, or on lichess.org.\n\nClose anyway?"
        ) != QMessageBox.Yes:
            e.ignore()
            return
        self.play.shutdown()
        if self.worker is not None and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(5000)
        if self.sync_worker is not None and self.sync_worker.isRunning():
            self.sync_worker.wait(3000)
        self.puzzles.shutdown()
        self.drill.shutdown()
        self.endgames.shutdown()
        self.coach.shutdown()
        self.settings.shutdown()
        eboard_controller().shutdown()
        super().closeEvent(e)


def _excepthook(kind, value, tb) -> None:
    text = "".join(traceback.format_exception(kind, value, tb))
    try:
        with open(db.data_dir() / "error.log", "a", encoding="utf-8") as f:
            f.write(f"--- {dt.datetime.now().isoformat(timespec='seconds')}\n{text}\n")
    except OSError:
        pass
    if QApplication.instance():
        QMessageBox.critical(None, APP_TITLE, f"Something went wrong:\n\n{value}\n\n"
                             f"Details were written to {db.data_dir() / 'error.log'}")


def run() -> int:
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Blunderprint.App")
        except Exception:
            pass
    sys.excepthook = _excepthook
    app = QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    app.setApplicationVersion(__version__)
    theme.apply(app)
    win = MainWindow()
    win.show()
    if "--selftest" in sys.argv:
        i = sys.argv.index("--selftest")
        out = db.Path(sys.argv[i + 1]) if i + 1 < len(sys.argv) else db.data_dir() / "selftest"
        QTimer.singleShot(500, lambda: _selftest(app, win, out))
    else:
        QTimer.singleShot(1500, lambda: _offer_shortcuts(win))
    return app.exec()


def _offer_shortcuts(win: MainWindow) -> None:
    from .. import shortcuts
    if not shortcuts.is_portable() or db.get("shortcut_asked") == "1":
        return
    db.put("shortcut_asked", "1")
    answer = QMessageBox.question(win, APP_TITLE, "Add Blunderprint to your Desktop and Start menu?\n\n"
                                  "(You can do this later in Settings.)")
    if answer == QMessageBox.Yes:
        win.settings.make_shortcuts()


def _selftest(app: QApplication, win: MainWindow, out) -> None:
    """Diagnostics: wait for pending analysis, screenshot every tab and one game, write a report."""
    import time

    from .. import analysis

    out.mkdir(parents=True, exist_ok=True)
    report = [f"engine: {analysis.find_engine(db.get('engine_path'))}", f"database: {db.db_path()}"]
    pending = [r[0] for r in db.db().execute("SELECT id FROM games WHERE analyzed=0")]
    win.request_analysis(pending)
    deadline = time.time() + 120
    while win.worker is not None and win.worker.isRunning() and time.time() < deadline:
        app.processEvents()
        time.sleep(0.05)
    con = db.db()
    total, analysed = con.execute("SELECT COUNT(*), COALESCE(SUM(analyzed), 0) FROM games").fetchone()
    report.append(f"games: {total}, analysed: {analysed}")
    for g in con.execute("SELECT id, white, black, accuracy, n_blunders FROM games"):
        report.append(f"  game {g['id']}: {g['white']} vs {g['black']} accuracy={g['accuracy']} blunders={g['n_blunders']}")

    def pump():
        for _ in range(15):
            app.processEvents()
            time.sleep(0.03)

    for t in range(win.tabs.count()):
        win.tabs.setCurrentIndex(t)
        pump()
        win.grab().save(str(out / f"tab_{t}_{win.tabs.tabText(t).lower()}.png"))
    first = con.execute("SELECT id FROM games ORDER BY id LIMIT 1").fetchone()
    if first:
        win.games.open_game(first[0])
        pump()
        win.games.views[-1].grab().save(str(out / "game.png"))
        win.games.views[-1].close()
    if "--coachtest" in sys.argv:
        report += _coach_selftest(app, win, out, pump)
    (out / "selftest.txt").write_text("\n".join(report) + "\nOK\n", encoding="utf-8")
    app.quit()


def _coach_selftest(app: QApplication, win: MainWindow, out, pump) -> list[str]:
    """Run a review, apply its plan changes and hold a two-question chat (point ANTHROPIC_BASE_URL at a test server)."""
    import json
    import time

    def wait(worker, seconds: int = 120) -> None:
        deadline = time.time() + seconds
        while worker is not None and worker.isRunning() and time.time() < deadline:
            app.processEvents()
            time.sleep(0.05)
        pump()

    con = db.db()
    lines = [f"coach: credentials={coach.has_credentials()}"]
    win.tabs.setCurrentWidget(win.coach)
    pump()
    tasks_before = con.execute("SELECT COUNT(*) FROM plan_tasks").fetchone()[0]
    t0, marks = time.time(), {}
    lines.append(f"review started: {win.coach.run_review()}")
    worker = win.coach.review_worker
    worker.thinking.connect(lambda _d: marks.setdefault("first thinking", round(time.time() - t0, 1)))
    worker.text.connect(lambda _d: marks.setdefault("first text", round(time.time() - t0, 1)))
    wait(worker)
    marks["done"] = round(time.time() - t0, 1)
    lines.append(f"review status: {win.coach.review_status.text()} timings (s): {marks}")
    row, rv = coach.latest_review(con)
    lines.append(f"review saved: {row is not None}, headline: {rv.get('headline') if rv else None}")
    if rv:
        for i in range(len(rv.get("plan_changes", []))):
            lines.append(f"apply change {i}: {win.coach._apply(i, quiet=True)}")
        win.coach.refresh()
        row, _rv = coach.latest_review(con)
        tasks_after = con.execute("SELECT COUNT(*) FROM plan_tasks").fetchone()[0]
        lines.append(f"plan tasks {tasks_before} -> {tasks_after}, applied {json.loads(row['applied'])}")
    for q in ("What should I focus on this week?", "And is it worth buying anything?"):
        win.coach.send(q)
        wait(win.coach.chat_worker)
        lines.append(f"chat after '{q}': {len(win.coach.messages)} messages, status: {win.coach.chat_status.text()}")
    pump()
    win.grab().save(str(out / "coach.png"))
    win.tabs.setCurrentWidget(win.today)
    pump()
    win.grab().save(str(out / "today_after_review.png"))
    win.tabs.setCurrentWidget(win.settings)
    pump()
    win.grab().save(str(out / "settings_after.png"))
    total, month = coach.spent(con)
    lines.append(f"spent: total {total:.4f}, month {month:.4f}")
    return lines
