"""Main window: five places in a side rail, the coach beside any screen, background analysis and sync, and the
keyboard: Ctrl K finds anything, ? shows every shortcut, Ctrl Z undoes the last action."""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time
import traceback
from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QInputDialog,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__, awake, backup, coach, db, lichess, puzzles, scope, srs, stats
from ..sync_words import when
from . import theme
from .coach_tab import CoachTab
from .drill import DrillTab
from .eboard_link import controller as eboard_controller
from .endgames_tab import EndgamesTab
from .games import GamesTab
from .icons import app_icon
from .palette import Command, CommandPalette, ShortcutSheet
from .plan_tab import PlanTab
from .play_tab import PlayTab
from .progress import ProgressTab
from .puzzles_tab import PuzzlesTab
from .settings_tab import SettingsTab
from .shell import PLACES, CoachPanel, PageStack, Rail, Toast, TopBar
from .sync_link import SyncLink, failed_sources
from .today import TRAIN_CARDS, TRAIN_PUZZLES, TRAIN_TITLE, TodayTab
from .workers import AnalysisWorker, SyncWorker

APP_TITLE = "Blunderprint"

__all__ = ["APP_TITLE", "MainWindow", "app_icon", "run"]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.setWindowIcon(app_icon())
        self.resize(1400, 900)
        db.db()

        self.today = TodayTab()
        self.games = GamesTab()
        self.drill = DrillTab()
        self.play = PlayTab()
        self.puzzles = PuzzlesTab()
        self.endgames = EndgamesTab()
        self.progress_tab = ProgressTab()
        self.coach = CoachTab()
        self.plan = PlanTab()
        self.sync_link = SyncLink(self)  # Settings › Sync and devices: rounds with the player's own backend
        self.settings = SettingsTab(link=self.sync_link)

        # Train: the four ways to train under one place
        self.train_tabs = QTabWidget()
        self.train_tabs.setDocumentMode(True)
        for w, name in ((self.drill, "Drill"), (self.puzzles, "Puzzles"), (self.endgames, "Endgames"),
                        (self.play, "Play")):
            self.train_tabs.addTab(w, name)
        # Progress: the charts and the coach's weekly review; the coach's chat is a panel beside any screen
        self.review_page = QWidget()
        rl = QVBoxLayout(self.review_page)
        rl.setContentsMargins(24, 16, 24, 16)
        rl.addWidget(self.coach.review_card)
        self.progress_tabs = QTabWidget()
        self.progress_tabs.setDocumentMode(True)
        self.progress_tabs.addTab(self.progress_tab, "Charts")
        self.progress_tabs.addTab(self.review_page, "Coach review")
        self.coach.setParent(self)
        self.coach.hide()

        self.places: dict[str, QWidget] = {"today": self.today, "train": self.train_tabs, "games": self.games,
                                           "progress": self.progress_tabs, "plan": self.plan,
                                           "settings": self.settings}
        self.stack = PageStack()
        for w in self.places.values():
            self.stack.addWidget(w)
        self.rail = Rail()
        self.rail.chosen.connect(self._rail_chosen)
        self.topbar = TopBar()
        self.topbar.searchRequested.connect(self.open_palette)
        self.topbar.stopRequested.connect(self._cancel)
        self.topbar.demo.setVisible("demo" in str(db.data_dir()).lower())
        self.coach_panel = CoachPanel(self.coach.chat_card)
        self.coach_panel.closed.connect(lambda: self.toggle_coach(False))
        self.coach_panel.hide()
        self.split = QSplitter(Qt.Orientation.Horizontal)
        self.split.setChildrenCollapsible(False)
        self.split.addWidget(self.stack)
        self.split.addWidget(self.coach_panel)
        self.split.setStretchFactor(0, 1)

        central = QWidget()
        h = QHBoxLayout(central)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self.rail)
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        right.addWidget(self.topbar)
        right.addWidget(self.split, 1)
        h.addLayout(right, 1)
        self.setCentralWidget(central)
        self.toast = Toast(central)
        # the old names: the activity area in the top bar took over from the status bar
        self.status, self.bar, self.cancel, self.eboard_label = (self.topbar, self.topbar.bar, self.topbar.stop,
                                                                 self.topbar.eboard)

        self.train_tabs.currentChanged.connect(lambda _i: self._refresh_current())
        self.progress_tabs.currentChanged.connect(lambda _i: self._refresh_current())
        self.today.openDrill.connect(lambda: self.go(self.drill))
        self.today.openSettings.connect(lambda: self.go(self.settings))
        self.today.openCoach.connect(lambda: self.go(self.review_page))
        self.today.startPuzzles.connect(self.start_puzzles)
        self.today.startGame.connect(self.start_game)
        self.today.startEndgames.connect(self.start_endgames)
        self.today.startTraining.connect(self.start_training)
        self.today.drillCategory.connect(self.drill_category)
        self.today.openGameAt.connect(self.games.open_game_at)
        self.today.undoable.connect(self.offer_undo)
        self.endgames.dataChanged.connect(self._soon_refresh)
        self.today.openGame.connect(self.games.open_game)
        self.play.openSettings.connect(lambda: self.go(self.settings))
        self.play.dataChanged.connect(self._soon_refresh)
        self.play.openGame.connect(self.games.open_game)
        self.play.gameImported.connect(self._game_imported)
        self.play.tabText.connect(lambda text: self.train_tabs.setTabText(self.train_tabs.indexOf(self.play), text))
        self.play.notice.connect(self._notice)
        self.puzzles.openSettings.connect(lambda: self.go(self.settings))
        self.puzzles.dataChanged.connect(self._soon_refresh)
        self.puzzles.sessionClosed.connect(self._puzzle_session_closed)
        self.puzzles.notice.connect(self._toast_file)
        self.coach.openSettings.connect(lambda: self.go(self.settings))
        self.coach.dataChanged.connect(self._soon_refresh)
        self.coach.reviewWritten.connect(self._review_written)
        self.games.analyseRequested.connect(self.request_analysis)
        self.games.syncRequested.connect(self.sync)
        self.games.dataChanged.connect(self._soon_refresh)
        self.games.undoable.connect(self.offer_undo)
        self.games.notice.connect(lambda text: self.toast.show_message(text, seconds=6))
        self.drill.dataChanged.connect(self._soon_refresh)
        self.drill.undoable.connect(self.offer_undo)
        self.drill.notice.connect(self._toast_file)
        self.drill.sessionEnded.connect(self._drill_session_ended)
        self.drill.focusRequested.connect(lambda: self.toggle_focus())
        self.puzzles.focusRequested.connect(lambda: self.toggle_focus())
        self.progress_tab.openGame.connect(self.games.open_game)
        self.plan.dataChanged.connect(self._soon_refresh)
        self.plan.askCoach.connect(self._ask_coach)
        self.plan.undoable.connect(self.offer_undo)
        self.settings.changed.connect(self._soon_refresh)
        self.settings.undoable.connect(self.offer_undo)
        self.settings.notice.connect(lambda text: self.toast.show_message(text, seconds=6))
        self.settings.reanalyseAll.connect(
            lambda: self.request_analysis(self._counting([r[0] for r in db.db().execute(
                "SELECT id FROM games ORDER BY date DESC")])))
        self.settings.openScope.connect(lambda: self._plan_page(self.plan.scope))
        self.settings.syncNow.connect(lambda: self.sync_link.round(manual=True))
        self.sync_link.gamesArrived.connect(self._games_arrived)
        self.sync_link.gamesSynced.connect(self._backend_synced)
        self.sync_link.gamesFailed.connect(self._backend_failed)
        self.sync_link.pulled.connect(self._soon_refresh)
        self.sync_link.copySaved.connect(lambda path: self.toast.show_message(
            f"Saved the copy from {self._copy_time(path)} in your backups folder. Restore it with Restore a backup in "
            "Your data.", seconds=10))
        self.sync_link.copyFailed.connect(lambda msg: self.toast.show_message(f"Couldn't download the copy: {msg}",
                                                                              seconds=10))
        self.progress_tab.openScope.connect(lambda: self._plan_page(self.plan.scope))
        self.games.openSettings.connect(lambda: self._open_setting(self.settings.sources_card))
        self.plan.scope.openSettings.connect(lambda: self._open_setting(self.settings.sources_card))
        self.plan.scope.analyseRequested.connect(self.request_analysis)

        keys: list[tuple[str, Callable[[], None]]] = [
            ("Ctrl+K", self.open_palette), ("Ctrl+J", self.toggle_coach), ("Ctrl+Z", self.undo),
            ("?", self.show_keys), ("F1", self.show_keys), ("Ctrl+.", self.toggle_focus),
            ("Ctrl+,", lambda: self.go(self.settings)),
        ]
        keys += [(seq, lambda k=key: self.go(self.places[k])) for key, _l, _i, seq in PLACES]
        for seq, fn in keys:
            QShortcut(QKeySequence(seq), self).activated.connect(fn)

        eb = eboard_controller()
        eb.status.connect(self._eboard_status)
        if "--selftest" not in sys.argv:
            QTimer.singleShot(1000, eb.autostart)

        self.worker: AnalysisWorker | None = None
        self.sync_worker: SyncWorker | None = None
        self._cards_before = 0
        self._undo: Callable[[], None] | None = None
        self._train: dict | None = None
        self._focus = False
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.timeout.connect(self._refresh_current)
        self._day = dt.date.today()
        self._midnight = QTimer(self)
        self._midnight.timeout.connect(self._check_day)
        self._midnight.start(60_000)
        self._keep_awake()
        self.go(self.today)

        pending = self._counting([r[0] for r in db.db().execute(
            "SELECT id FROM games WHERE analyzed=0 ORDER BY date DESC")])
        if pending and db.get("auto_analyze") == "1":
            QTimer.singleShot(800, lambda: self.request_analysis(pending))
        elif "--selftest" not in sys.argv:
            QTimer.singleShot(4000, self._maybe_review)
        if "--selftest" not in sys.argv:
            QTimer.singleShot(3000, self._daily_backup)
            if self.sync_link.connected():  # a round now and every 5 minutes; the backend fetches the games
                QTimer.singleShot(2000, self.sync_link.start)
            elif db.get("sync_on_start") == "1":
                QTimer.singleShot(2000, lambda: self.sync(quiet=True))
            if lichess.can_play():
                QTimer.singleShot(2500, self.play.check_ongoing)  # a game left going on when the app was closed

    # ------------------------------------------------------------------ places
    def _rail_chosen(self, key: str) -> None:
        if key == "coach":
            self.toggle_coach()
            return
        if key == "games":
            db.put("games_seen_at", dt.datetime.now().isoformat(timespec="seconds"))
        self.go(self.places[key])

    def place_of(self, w: QWidget) -> str:
        if self.train_tabs.indexOf(w) >= 0 or w is self.train_tabs:
            return "train"
        if self.progress_tabs.indexOf(w) >= 0 or w is self.progress_tabs:
            return "progress"
        return next((k for k, v in self.places.items() if v is w), "today")

    def go(self, w: QWidget) -> None:
        """Show a screen: a place, or one of the screens inside Train or Progress."""
        if w is self.coach:
            self.toggle_coach(True)
            return
        if self.train_tabs.indexOf(w) >= 0:
            self.train_tabs.setCurrentWidget(w)
        elif self.progress_tabs.indexOf(w) >= 0:
            self.progress_tabs.setCurrentWidget(w)
        key = self.place_of(w)
        if key != "train":
            self.toggle_focus(False)
        self.stack.setCurrentWidget(self.places[key])
        self.rail.select(key)
        self._refresh_current()

    def current(self) -> QWidget:
        """The screen on show (for Train and Progress, the one inside)."""
        w = self.stack.currentWidget()
        if isinstance(w, QTabWidget):
            w = w.currentWidget()
        return w if w is not None else self.today

    def pages(self) -> list[tuple[str, QWidget]]:
        """Every screen, in rail order."""
        return [("today", self.today), ("drill", self.drill), ("puzzles", self.puzzles), ("endgames", self.endgames),
                ("play", self.play), ("games", self.games), ("progress", self.progress_tab),
                ("coach review", self.review_page), ("plan", self.plan), ("settings", self.settings)]

    def toggle_coach(self, show: bool | None = None) -> None:
        show = not self.coach_panel.isVisible() if show is None else show
        self.coach_panel.setVisible(show)
        self.rail.buttons["coach"].setChecked(show)
        if show:
            if self.split.sizes()[1] < 360:
                total = sum(self.split.sizes())
                self.split.setSizes([max(400, total - 460), 460])
            self.coach.refresh()
            self.coach.input.setFocus()

    def toggle_focus(self, on: bool | None = None) -> None:
        """Focus mode: only the screen, without the rail and the top bar. It ends with the training session, when
        you go to another place, or with Ctrl . or the session bar's Show the menu."""
        on = not self._focus if on is None else on
        if on == self._focus:
            return
        self._focus = on
        self.rail.setVisible(not on)
        self.topbar.setVisible(not on)
        self.drill.set_focus(on)
        self.puzzles.set_focus(on)
        if on:
            self.toast.show_message("Focus mode. Ctrl . brings the menu back.", seconds=4)

    def _focus_after_session(self) -> None:
        """Focus mode ends with the session, unless another has just taken its place (Train 10 min: the puzzles
        after the cards)."""
        if self.drill.train is None and self.puzzles.session is None:
            self.toggle_focus(False)

    # ------------------------------------------------------------------ keyboard, palette, undo
    def show_keys(self) -> None:
        cur = self.current()
        name = next((n for n, w in self.pages() if w is cur), "")
        first = {"drill": "In a drill", "puzzles": "Puzzles", "games": "In a game", "plan": "In the plan"}.get(name, "Anywhere")
        ShortcutSheet(first, self).exec()

    def open_palette(self) -> None:
        CommandPalette(self.commands, self).exec()

    def commands(self, query: str) -> list[Command]:
        """What the palette can find: actions, drill cards by mistake type, games, settings and places."""
        con = db.db()
        due = stats.drill_due(con)
        out = [
            Command(TRAIN_TITLE, "Actions", self.start_training, f"{due} due" if due else "",
                    words="start training session drill puzzles"),
            Command("Open the drill", "Actions", lambda: self.go(self.drill), keys="Ctrl 2", words="cards review"),
            Command("Puzzles on this week's theme", "Actions", self._focus_puzzles, words="lichess tactics"),
            Command("Endgames", "Actions", self.start_endgames, words="tablebase practice"),
            Command("Play a game on Lichess", "Actions", lambda: self.go(self.play), words="opponent online"),
            Command("Ask the coach", "Actions", lambda: self.toggle_coach(True), keys="Ctrl J", words="ai claude chat"),
            Command("Sync games", "Actions", self.sync, words="import download chess.com lichess"),
            *([Command("Sync now", "Actions", lambda: self.sync_link.round(manual=True), "Sync and devices",
                       words="backend devices cloudflare upload")] if self.sync_link.connected() else []),
            Command("Games that count", "Actions", lambda: self._plan_page(self.plan.scope),
                    words="scope clocks time control bullet exclude filter"),
            Command("Paste PGN", "Actions", self._paste_pgn, words="import game"),
            Command("Log other training", "Actions", self.today.log_other, words="club minutes time"),
            Command("Add a task to the plan", "Actions", self._add_plan_task, words="week schedule new"),
            Command("Back up now", "Actions", self.settings.backup_now, words="backup copy database save"),
            Command("Export games as PGN", "Actions", self.settings.export_pgn, words="download save notes"),
            Command("Export statistics as CSV", "Actions", self.settings.export_csv, words="spreadsheet excel"),
            Command("Export plan as calendar", "Actions", self.settings.export_ics, words="ics ical google outlook"),
            Command("Keyboard shortcuts", "Actions", self.show_keys, keys="?", words="keys help"),
            Command("Focus mode", "Actions", self.toggle_focus, keys="Ctrl .", words="quiet distraction"),
        ]
        cond, params = scope.where(con)
        for cat, n in con.execute(
                f"""SELECT COALESCE(m.user_category, m.category) AS cat, COUNT(*) FROM drill d
                   JOIN moves m ON m.game_id=d.game_id AND m.ply=d.ply JOIN games g ON g.id=d.game_id
                   WHERE {cond} AND d.suspended IS NULL GROUP BY cat ORDER BY COUNT(*) DESC""", params):
            if cat:
                out.append(Command(f"Drill only {cat} cards", "Cards", lambda c=cat: self.drill_category(c),
                                   f"{n} card{'s' if n != 1 else ''}", words="mistakes practise"))
        out += self._game_commands(con, query)
        for name, section in self.settings.sections():
            out.append(Command(name, "Settings", lambda s=section: self._open_setting(s), "Settings",
                               words="options preferences"))
        for key, label, _i, seq in PLACES:
            out.append(Command(label, "Go to", lambda k=key: self.go(self.places[k]), keys=seq.replace("+", " ")))
        out.append(Command("Coach review", "Go to", lambda: self.go(self.review_page), words="weekly"))
        out.append(Command("Milestones", "Go to", lambda: self._plan_page(self.plan.milestones),
                           words="phase goals plan"))
        out.append(Command("Books and courses", "Go to", lambda: self._plan_page(self.plan.books),
                           words="resources workbook plan"))
        out.append(Command("Settings", "Go to", lambda: self.go(self.settings), keys="Ctrl ,"))
        return out

    def _game_commands(self, con, query: str) -> list[Command]:
        words = [w for w in query.lower().split() if len(w) >= 2 and w not in ("vs", "game", "games")]
        shown, sparams = scope.Scope.load(con).visible("")  # a source that's off is hidden here too
        if not words:
            rows = con.execute(f"SELECT * FROM games WHERE {shown} ORDER BY date DESC, end_time DESC LIMIT 5",
                               sparams).fetchall()
        else:
            cond = " AND ".join(["LOWER(COALESCE(white,'') || ' ' || COALESCE(black,'') || ' ' || COALESCE(opening,'') "
                                 "|| ' ' || COALESCE(date,'') || ' ' || COALESCE(time_class,'')) LIKE ?"] * len(words))
            rows = con.execute(f"SELECT * FROM games WHERE {shown} AND {cond} ORDER BY date DESC LIMIT 12",
                               [*sparams, *(f"%{w}%" for w in words)]).fetchall()
        out = []
        for g in rows:
            opp = g["opponent"] or (g["black"] if g["user_color"] == "white" else g["white"])
            bits = [stats.short_date(g["date"]) if g["date"] else "", g["time_class"] or "", g["opening"] or ""]
            out.append(Command(f"vs {opp}", "Games", lambda gid=g["id"]: self._open_game(gid),
                               " · ".join(b for b in bits if b), words=f"{g['white']} {g['black']} game"))
        return out

    def _plan_page(self, page: QWidget) -> None:
        self.go(self.plan)
        self.plan.show_page(page)

    def _add_plan_task(self) -> None:
        self._plan_page(self.plan.week)
        self.plan.week.add_task()

    def _open_game(self, game_id: int) -> None:
        self.games.open_game(game_id)

    def _open_setting(self, section: QWidget) -> None:
        self.go(self.settings)
        self.settings.show_section(section)

    def _keep_awake(self) -> None:
        """Settings › Screen lock: hold the screen on from the start, until the app closes. Says so once when Windows
        refuses; the card in Settings keeps saying it."""
        if db.get("keep_awake") != "1" or not awake.supported() or awake.request().hold():
            return
        QTimer.singleShot(1500, lambda: self.toast.show_message(
            "Windows didn't let Blunderprint keep the screen on, so the PC may lock while the app is open. Details in "
            "Settings › Screen lock.", seconds=15,
            action=("Open Settings", lambda: self._open_setting(self.settings.awake_card))))

    def _paste_pgn(self) -> None:
        self.go(self.games)
        self.games.paste_pgn()

    def offer_undo(self, text: str, fn: Callable[[], None]) -> None:
        """The last action can be taken back with Ctrl Z, and with the toast's Undo while it shows (empty text: no
        toast)."""
        self._undo = fn
        if text:
            self.toast.show_message(text, self.undo)

    def undo(self) -> None:
        fn, self._undo = self._undo, None
        self.toast.hide()
        if fn is None:
            self.toast.show_message("Nothing to undo.", seconds=3)
            return
        fn()
        self._soon_refresh()

    # ------------------------------------------------------------------ training
    def start_training(self) -> None:
        """Train 10 min: your due drill cards first, then puzzles on this week's theme."""
        con = db.db()
        cards = min(stats.drill_due(con), TRAIN_CARDS)
        self._train = {"started": time.monotonic()}
        if cards:
            self.go(self.drill)
            self.drill.start_session(cards, TRAIN_TITLE)
        else:
            self._train_puzzles()

    def _drill_session_ended(self, finished: bool) -> None:
        if self._train is not None and finished:
            self._train_puzzles()
        else:
            self._train = None
        self._focus_after_session()

    def _train_puzzles(self) -> None:
        themes, why = puzzles.focus_themes(db.db())
        self.go(self.puzzles)
        self.puzzles.start_session(puzzles.Session(themes=themes, count=TRAIN_PUZZLES, why=why, title=TRAIN_TITLE))
        self.toast.show_message(f"Next: {TRAIN_PUZZLES} puzzles on this week's theme.", seconds=5)

    def _puzzle_session_closed(self, session) -> None:
        if self._train is not None and session.title == TRAIN_TITLE:
            minutes = round((time.monotonic() - self._train["started"]) / 60)
            self._train = None
            self.toast.show_message(f"Training done: about {max(1, minutes)} min. See you tomorrow.", seconds=8)
        # later: starting a session closes the one before it first, and the new one is set only after that
        QTimer.singleShot(0, self._focus_after_session)

    def drill_category(self, category: str) -> None:
        self.go(self.drill)
        self.drill.filter_category(category)

    def _focus_puzzles(self) -> None:
        themes, why = puzzles.focus_themes(db.db())
        self.start_puzzles(puzzles.Session(themes=themes, count=10, why=why, title="This week's theme"))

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
        self.toast.show_message("Your coach's weekly review is ready (Progress › Coach review).", seconds=8)
        self._soon_refresh()

    def start_puzzles(self, session) -> None:
        self.go(self.puzzles)
        self.puzzles.start_session(session)

    def start_game(self, session) -> None:
        self.go(self.play)
        self.play.start(session)

    def start_endgames(self) -> None:
        self.go(self.endgames)
        if self.endgames.state in ("idle", "over"):
            self.endgames.start_topic()

    def _game_imported(self, gid: int) -> None:
        self.games.refresh()
        self._soon_refresh()
        if db.get("auto_analyze") == "1":
            self.request_analysis(self._counting([gid]))

    def _eboard_status(self, text: str) -> None:
        self.eboard_label.setText(text)
        self.eboard_label.setVisible(bool(text))

    def _notice(self, text: str) -> None:
        self.status.setText(text)
        if not self.isActiveWindow():
            QApplication.alert(self, 0)

    def _toast_file(self, text: str, path: str = "") -> None:
        """A toast; with a saved file, Open starts the program Windows opens it with (Fritz for a .pgn, say)."""
        if not path:
            self.toast.show_message(text, seconds=6)
            return
        self.toast.show_message(text, action=("Open", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(path))))

    # ------------------------------------------------------------------ refresh
    def _refresh_current(self) -> None:
        w = self.current()
        if w is self.review_page:
            self.coach.refresh()
        elif hasattr(w, "refresh"):
            w.refresh()
        self._badges()

    def _badges(self) -> None:
        con = db.db()
        due = stats.drill_due(con)
        self.rail.buttons["train"].set_badge(str(due) if due else "")
        seen = db.get("games_seen_at") or ""
        shown, sparams = scope.Scope.load(con).visible("")
        new = con.execute(f"SELECT COUNT(*) FROM games WHERE imported_at > ? AND {shown}",
                          (seen, *sparams)).fetchone()[0] if seen else 0
        self.rail.buttons["games"].set_badge(f"{new} new" if new else "", muted=True)

    def _ask_coach(self, question: str) -> None:
        self.toggle_coach(True)
        self.coach.ask_in_new_chat(question)

    def _soon_refresh(self) -> None:
        self._refresh_timer.start(400)

    def _check_day(self) -> None:
        if dt.date.today() != self._day:
            self._day = dt.date.today()
            self._refresh_current()
            self._daily_backup()

    def _daily_backup(self) -> None:
        if not backup.due():
            return
        try:
            backup.make(db.db())
        except Exception as exc:  # a full disk or a locked folder: say so, but never stop the app
            self.status.setText(f"The daily backup failed: {exc}")

    # ------------------------------------------------------------------ analysis
    def _drill_cards(self) -> int:
        return db.db().execute("SELECT COUNT(*) FROM drill").fetchone()[0]

    def request_analysis(self, ids: list) -> None:
        if not ids:
            return
        if self.worker is not None and self.worker.isRunning():
            self.worker.add(ids)
            return
        self._cards_before = self._drill_cards()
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
        new = max(0, self._drill_cards() - self._cards_before)
        if done:
            text = (f"Analysis finished: {done} game{'s' if done != 1 else ''}, "
                    f"{new} new drill card{'s' if new != 1 else ''}.")
            self.status.setText(text)
            self.toast.show_message(text, seconds=8)
        else:
            self.status.setText("Ready")
        self._soon_refresh()
        if "--selftest" not in sys.argv:
            QTimer.singleShot(1500, self._maybe_review)

    def _cancel(self) -> None:
        if self.worker is not None:
            self.worker.cancel()
            self.status.setText("Stopping after the current position…")

    # ------------------------------------------------------------------ sync
    SYNC_SITES = (("chess.com", "chesscom_user"), ("lichess", "lichess_user"))

    def sync(self, site: str = "", quiet: bool = False) -> None:
        """Sync games: every online source that's on in Settings and has a username (or just `site`). With sync on,
        the backend fetches them and a round brings them here; without, or when the backend can't be reached, they're
        fetched directly. quiet: at start-up, without asking for a username or showing a message box."""
        if self.sync_worker is not None and self.sync_worker.isRunning():
            return
        if not site and self.sync_link.connected():
            self.status.setText("Asking your backend for new games…")
            self.sync_link.sync_games()
            return
        self.fetch_directly(site, quiet)

    def _backend_failed(self, why: str) -> None:
        """Sync games couldn't go through the backend: fetch from chess.com and Lichess directly, as without sync."""
        self.status.setText("Can't reach your backend: fetching directly…")
        self.status.setToolTip(why)
        self.fetch_directly()

    def _backend_synced(self, new: list, known: int, error: str) -> None:
        """Sync games went through the backend. A source that turned the backend away (Lichess does when others on the
        Worker's shared address are downloading) is fetched from this PC instead; the next round takes its games to
        the other devices."""
        failed = failed_sources(error)
        if failed and self.fetch_directly("" if len(failed) > 1 else failed[0], earlier=(list(new), known)):
            names = " and ".join(scope.ORIGIN_NAMES[s] for s in failed)
            self.status.setText(f"Fetching from {names} directly…")
            self.status.setToolTip(f"Your backend couldn't fetch from {names} just now ({error}), so this PC does.")
            return
        self._synced(new, known, error)

    def fetch_directly(self, site: str = "", quiet: bool = False, earlier: tuple[list, int] = ([], 0)) -> bool:
        """Fetch from chess.com and Lichess (or just `site`) on this PC. earlier: the games Sync games already brought
        through the backend, counted in the same message. False when nothing was started."""
        if self.sync_worker is not None and self.sync_worker.isRunning():
            return False
        sc = scope.Scope.load()
        sites = [(s, key) for s, key in self.SYNC_SITES if sc.use[s] and (not site or s == site)]
        if not sites:
            if not quiet:
                QMessageBox.information(self, "Sync games", "chess.com and Lichess are both off in Settings › Where "
                                        "your games come from, so there is nothing to sync.")
            return False
        jobs = [(s, db.get(key).strip()) for s, key in sites if db.get(key).strip()]
        if not jobs:
            if quiet:
                return False
            s, key = sites[0]  # the other one's name goes in Settings › Where your games come from
            name = scope.ORIGIN_NAMES[s]
            user, ok = QInputDialog.getText(self, "Sync games", f"Your {name} username (switch {name} off in "
                                            "Settings if you don't play there):")
            user = user.strip()
            if not ok or not user:
                return False
            db.put(key, user)
            jobs = [(s, user)]
        months = int(db.get("sync_months") or 3)
        jobs3 = [(s, user, months if s == "chess.com" else (200 if months == 0 else min(500, 60 * months)))
                 for s, user in jobs]
        before, known = earlier
        self.sync_worker = SyncWorker(jobs3, self)
        self.sync_worker.status.connect(self.status.setText)
        self.sync_worker.finishedSync.connect(
            lambda new, dupes, error: self._synced(before + new, known + dupes, error, quiet))
        self.status.setText(f"Connecting to {' and '.join(scope.ORIGIN_NAMES[s] for s, _u in jobs)}…")
        self.sync_worker.start()
        return True

    def _synced(self, new: list, dupes: int, error: str, quiet: bool = False) -> None:
        if new or dupes:
            self.games.refresh()
            self._soon_refresh()
        if error:
            came = f" {len(new)} new game(s) came in all the same." if new else ""  # from the sources that answered
            self.status.setText(f"Sync failed: {error}{came}")
            if not quiet:
                QMessageBox.warning(self, "Sync", f"Sync failed: {error}{came}")
        else:
            self.status.setText(f"Sync done: {len(new)} new game(s), {dupes} already here.")
        counting = self._counting(new)
        if counting and db.get("auto_analyze") == "1":
            self.request_analysis(counting)  # games that don't count are analysed only when you ask

    def _games_arrived(self, ids: list) -> None:
        """New games a sync round brought by itself: say so for 6 seconds, analyse the ones that count."""
        self.games.refresh()
        self._soon_refresh()
        counting = self._counting(ids)
        analyse = bool(counting) and db.get("auto_analyze") == "1"
        if analyse:
            self.request_analysis(counting)
        self.toast.show_message(new_games_text(db.db(), ids, analyse), seconds=6,
                                action=("Show", lambda: self.go(self.games)))

    @staticmethod
    def _copy_time(path) -> str:
        made = backup.taken(path)
        return when(made) if made else path.name

    def _counting(self, ids: list) -> list:
        return scope.counting_ids(db.db(), list(ids))

    # ------------------------------------------------------------------ close
    def closeEvent(self, e) -> None:
        if self.play.state == "playing" and QMessageBox.question(
                self, APP_TITLE, "A game is going on on Lichess. If you close the app, your clock keeps running; "
                "you can continue the game when you start the app again, or on lichess.org.\n\nClose anyway?"
        ) != QMessageBox.StandardButton.Yes:
            e.ignore()
            return
        self.play.shutdown()
        if self.worker is not None and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(5000)
        if self.sync_worker is not None and self.sync_worker.isRunning():
            self.sync_worker.wait(3000)
        self.sync_link.shutdown()
        self.puzzles.shutdown()
        self.drill.shutdown()
        self.endgames.shutdown()
        self.coach.shutdown()
        self.settings.shutdown()
        eboard_controller().shutdown()
        awake.request().release()  # Windows gets its own screen lock back
        super().closeEvent(e)


def new_games_text(con, ids: list, analysing: bool) -> str:
    """'2 new games from Lichess. Analysing them now.'"""
    found = [r[0] for r in con.execute(
        f"SELECT DISTINCT COALESCE(origin, 'otb') FROM games WHERE id IN ({','.join('?' * len(ids))}) ORDER BY 1",
        list(ids))]
    names = [scope.ORIGIN_NAMES.get(str(o)) or str(o) for o in found]
    n = len(ids)
    text = f"{n} new game{'s' if n != 1 else ''}" + (f" from {' and '.join(names)}" if names else "") + "."
    if analysing:
        text += f" Analysing {'them' if n != 1 else 'it'} now."
    return text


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
    if answer == QMessageBox.StandardButton.Yes:
        win.settings.make_shortcuts()


def _selftest(app: QApplication, win: MainWindow, out) -> None:
    """Diagnostics: wait for pending analysis, screenshot every screen and one game, write a report."""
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
    report.append(f"drill: {stats.drill_due(con)} due, retention {srs.retention(con)}, "
                  f"limit {srs.daily_limit(con)}")

    def pump():
        for _ in range(15):
            app.processEvents()
            time.sleep(0.03)

    for t, (name, w) in enumerate(win.pages()):
        win.go(w)
        pump()
        win.grab().save(str(out / f"tab_{t}_{name.replace(' ', '_')}.png"))
    win.go(win.today)
    win.toggle_coach(True)
    pump()
    win.grab().save(str(out / "coach_panel.png"))
    win.toggle_coach(False)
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

    def wait(worker, seconds: int = 120) -> None:
        deadline = time.time() + seconds
        while worker is not None and worker.isRunning() and time.time() < deadline:
            app.processEvents()
            time.sleep(0.05)
        pump()

    con = db.db()
    lines = [f"coach: credentials={coach.has_credentials()}"]
    win.go(win.review_page)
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
    win.toggle_coach(True)
    for q in ("What should I focus on this week?", "And is it worth buying anything?"):
        win.coach.send(q)
        wait(win.coach.chat_worker)
        lines.append(f"chat after '{q}': {len(win.coach.messages)} messages, status: {win.coach.chat_status.text()}")
    pump()
    win.grab().save(str(out / "coach.png"))
    win.go(win.today)
    pump()
    win.grab().save(str(out / "today_after_review.png"))
    win.go(win.settings)
    pump()
    win.grab().save(str(out / "settings_after.png"))
    total, month = coach.spent(con)
    lines.append(f"spent: total {total:.4f}, month {month:.4f}")
    return lines
