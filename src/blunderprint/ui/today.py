"""Today: one button to start training, where you stopped, the day's plan with timers, the week goal and the focus."""
from __future__ import annotations

import datetime as dt
import io
import json

import chess
import chess.pgn
import chess.svg
from PySide6.QtCore import QByteArray, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .. import coach, db, endgames, lichess, plan, play, puzzles, scope, stats
from . import icons, theme
from .board import COLORS
from .charts import card, card_head

TRAIN_TITLE = "Train 10 min"
TRAIN_CARDS = 8     # a Train 10 min session: up to this many drill cards…
TRAIN_PUZZLES = 5   # …then this many puzzles on this week's theme
ACTION_W = 150      # the row buttons: wide enough for "Play on Lichess" in bold
NARROW = 980        # below this width the side column moves under the plan
CONTINUE_DAYS = 7   # how long the Continue card offers a game you left


class LogDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Log training")
        form = QFormLayout(self)
        self.area = QComboBox()
        self.area.addItems(plan.AREAS)
        self.minutes = QSpinBox()
        self.minutes.setRange(1, 600)
        self.minutes.setValue(30)
        self.minutes.setSuffix(" min")
        self.note = QLineEdit()
        self.note.setPlaceholderText("e.g. club evening, training game vs Max")
        form.addRow("Area", self.area)
        form.addRow("Time", self.minutes)
        form.addRow("Note", self.note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)


def _icon_label(name: str, color: str = theme.TEXT_2, size: int = 16) -> QLabel:
    lab = QLabel()
    lab.setPixmap(icons.pixmap(name, color, size))
    return lab


def mmss(seconds: int) -> str:
    m, s = divmod(max(0, seconds), 60)
    return f"{m:02d}:{s:02d}"


class TaskRow(QFrame):
    """One task: tick it off, read what it means (click the title), and either start it in the app or time it.

    The duration is shown on its own ("25 min") and the button says what it does ("Start timer"), so the button is
    never mistaken for a time of day. A running timer counts down as "12:40 left"."""
    toggled = Signal(object, bool)  # the row, ticked
    timerRequested = Signal(object)
    stopRequested = Signal(object)
    puzzlesRequested = Signal(object)  # puzzles.Session
    gameRequested = Signal(object)     # play.PlaySession
    openGame = Signal(int)
    endgamesRequested = Signal()

    def __init__(self, task, done: bool, session: puzzles.Session | None = None,
                 game: play.PlaySession | None = None, game_id: int | None = None, endgame: bool = False,
                 parent=None):
        super().__init__(parent)
        self.task = task
        self.session = session
        self.game = game
        self.game_id = game_id
        self.setObjectName("taskRow")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 8, 10, 8)
        outer.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(12)
        self.check = QCheckBox()
        self.check.setAccessibleName(f"Done: {task['title']}")
        self.check.setChecked(done)
        self.check.toggled.connect(lambda on: self.toggled.emit(self, on))
        self.title = QPushButton(task["title"])
        self.title.setCursor(Qt.CursorShape.PointingHandCursor)
        self.title.setToolTip("Show what this task is about")
        self.title.setStyleSheet("QPushButton { background: transparent; border: none; text-align: left; "
                                 "padding: 4px 0; font-weight: 600; }")
        self.title.clicked.connect(self._toggle_details)
        self.dur_icon = _icon_label("clock")
        self.dur = QLabel(f"{task['minutes']} min")
        self.dur.setObjectName("muted")
        self.dur.setMinimumWidth(78)
        self.dur.setToolTip(f"Planned: {task['minutes']} minutes")
        top.addWidget(self.check)
        top.addWidget(self.title, 1)
        top.addWidget(self.dur_icon)
        top.addWidget(self.dur)

        self.action: QPushButton | None = None  # the in-app way to do the task, if there is one
        info = ""
        if session is not None:
            self.action = self._primary("Start puzzles", "Opens Train › Puzzles with this session. When you finish "
                                        "it, the task is ticked off.")
            self.action.clicked.connect(lambda: self.puzzlesRequested.emit(self.session))
            names = ", ".join(lichess.theme_name(t) for t in session.themes)
            info = f"In the app: {session.count} Lichess puzzles · {names} ({session.why})"
        elif game is not None:
            self.action = self._primary("Play on Lichess", "Opens Train › Play and looks for an opponent with this "
                                        "clock. When the game ends, it's imported for analysis and the task is ticked off.")
            self.action.clicked.connect(lambda: self.gameRequested.emit(self.game))
            info = f"In the app: {game.describe()} ({game.why})"
        elif game_id is not None:
            self.action = self._primary("Open the game", "Today's game with the engine analysis. Tick 'Hide engine' "
                                        "to write your own notes first.")
            self.action.clicked.connect(lambda: self.openGame.emit(self.game_id))
        elif endgame:
            self.action = self._primary("Start endgames", "Opens Train › Endgames at the first topic you haven't "
                                        "mastered. 'Done for today' there ticks this task off.")
            self.action.clicked.connect(self.endgamesRequested.emit)
            con = db.db()
            topic = endgames.TOPIC[endgames.next_topic(con)]
            info = f"In the app: {topic.name} against the Lichess tablebase ({endgames.progress_text(con, topic.id)})"
        self.timer_btn = QPushButton("Start timer")
        self.timer_btn.setObjectName("ghost")
        self.timer_btn.setIcon(icons.icon("play", theme.TEXT, size=12))
        self.timer_btn.setFixedWidth(ACTION_W)
        self.timer_btn.setToolTip(f"Counts down {task['minutes']} minutes and ticks the task off when the time is up.")
        self.timer_btn.clicked.connect(lambda: self.timerRequested.emit(self))
        self.stop_btn = QPushButton()
        self.stop_btn.setObjectName("flat")
        self.stop_btn.setIcon(icons.icon("close", theme.TEXT_2, size=14))
        self.stop_btn.setToolTip("Stop the timer")
        self.stop_btn.setAccessibleName("Stop the timer")
        self.stop_btn.clicked.connect(lambda: self.stopRequested.emit(self))
        self.stop_btn.hide()
        self.done_label = QWidget()
        dl = QHBoxLayout(self.done_label)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(6)
        dl.addStretch(1)
        dl.addWidget(_icon_label("check", theme.GOOD_TEXT, 16))
        done_text = QLabel("Done")
        done_text.setStyleSheet(f"color: {theme.GOOD_TEXT}; font-weight: 600;")
        dl.addWidget(done_text)
        dl.addStretch(1)
        self.done_label.setFixedWidth(ACTION_W)
        top.addWidget(self.stop_btn)
        if self.action is not None:
            top.addWidget(self.action)
        top.addWidget(self.timer_btn)
        top.addWidget(self.done_label)
        outer.addLayout(top)

        self.progress = QProgressBar()
        self.progress.setFixedHeight(4)
        self.progress.setTextVisible(False)
        self.progress.setStyleSheet(f"QProgressBar {{ background: {theme.ACCENT_LINE}; border-radius: 2px; }} "
                                    f"QProgressBar::chunk {{ background: {theme.ACCENT_TEXT}; border-radius: 2px; }}")
        self.progress.hide()
        outer.addWidget(self.progress)
        details = (task["detail"] or "") + (f"\n\n{info}" if info else "")
        self.details = QLabel(details.strip() or "No description. Add one in the Plan tab.")
        self.details.setObjectName("muted")
        self.details.setWordWrap(True)
        self.details.setContentsMargins(32, 0, 0, 4)
        self.details.hide()
        outer.addWidget(self.details)
        self.show_state()

    def _primary(self, text: str, tip: str) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("primary")
        b.setFixedWidth(ACTION_W)
        b.setToolTip(tip)
        return b

    def _toggle_details(self) -> None:
        self.details.setVisible(not self.details.isVisible())

    def show_state(self, remaining: int | None = None, running: bool = False) -> None:
        """Done, timing (remaining seconds; running or paused) or waiting."""
        done = self.check.isChecked()
        timing = remaining is not None and not done
        self.setObjectName("taskRowActive" if timing else "taskRow")
        self.style().unpolish(self)
        self.style().polish(self)
        self.title.setStyleSheet("QPushButton { background: transparent; border: none; text-align: left; "
                                 f"padding: 4px 0; font-weight: 600; color: {theme.TEXT_2 if done else theme.TEXT}; "
                                 f"text-decoration: {'line-through' if done else 'none'}; }}")
        self.done_label.setVisible(done)
        if self.action is not None:
            self.action.setVisible(not done and not timing)
        self.timer_btn.setVisible(not done and (timing or self.action is None))
        self.stop_btn.setVisible(timing)
        self.progress.setVisible(timing)
        self.dur_icon.setVisible(not timing)
        if timing:
            total = self.task["minutes"] * 60
            self.dur.setText(f"<b style='font-size:11.5pt'>{mmss(remaining or 0)}</b> left")
            self.dur.setStyleSheet(f"color: {theme.TEXT};")
            self.progress.setRange(0, total)
            self.progress.setValue(total - (remaining or 0))
            self.timer_btn.setText("Pause" if running else "Resume")
            self.timer_btn.setIcon(icons.icon("pause" if running else "play", theme.TEXT, size=12))
            self.timer_btn.setAccessibleName(f"{'Pause' if running else 'Resume'} the timer for {self.task['title']}")
        else:
            self.dur.setText(f"{self.task['minutes']} min")
            self.dur.setStyleSheet("")
            self.timer_btn.setText("Start timer")
            self.timer_btn.setIcon(icons.icon("play", theme.TEXT, size=12))
            self.timer_btn.setAccessibleName(f"Start a {self.task['minutes']}-minute timer for {self.task['title']}")


def board_thumbnail(fen_board: chess.Board, lastmove: chess.Move | None, size: int = 64,
                    orientation: chess.Color = chess.WHITE) -> QPixmap:
    svg = chess.svg.board(fen_board, size=size, coordinates=False, lastmove=lastmove, colors=COLORS,
                          orientation=orientation, borders=False)
    ratio = 2.0
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, pm.width(), pm.height()))
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


class TodayTab(QWidget):
    openDrill = Signal()
    openSettings = Signal()
    openCoach = Signal()
    startPuzzles = Signal(object)  # puzzles.Session
    startGame = Signal(object)     # play.PlaySession
    openGame = Signal(int)
    openGameAt = Signal(int, int)  # game id, moves played
    startEndgames = Signal()
    startTraining = Signal()
    drillCategory = Signal(str)
    undoable = Signal(str, object)  # toast text, a function that takes the action back

    def __init__(self, parent=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(24, 12, 24, 24)
        self.lay.setSpacing(20)

        self.title = QLabel()
        self.title.setObjectName("h1")
        self.lay.addWidget(self.title)

        self.banner = QLabel()
        self.banner.setWordWrap(True)
        self.banner.setStyleSheet(f"background: {theme.ACCENT_SOFT}; border: 1px solid {theme.ACCENT_LINE}; "
                                  f"border-radius: 8px; padding: 10px 14px; color: {theme.TEXT};")
        self.banner.setTextFormat(Qt.TextFormat.RichText)
        self.banner.linkActivated.connect(lambda link: self.openCoach.emit() if link == "coach"
                                          else self.openSettings.emit())
        self.lay.addWidget(self.banner)

        self.cols = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.cols.setSpacing(20)
        left = QVBoxLayout()
        left.setSpacing(20)
        left.addWidget(self._hero())
        left.addWidget(self._continue())
        left.addWidget(self._plan())
        left.addStretch(1)
        right = QVBoxLayout()
        right.setSpacing(20)
        right.addWidget(self._week())
        right.addWidget(self._focus())
        right.addStretch(1)
        self.cols.addLayout(left, 2)
        self.cols.addLayout(right, 1)
        self.lay.addLayout(self.cols)
        self.lay.addStretch(1)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer_row: TaskRow | None = None
        self._remaining = 0
        self._rows: list[TaskRow] = []
        self._focus_category: str | None = None

    # ------------------------------------------------------------------ building
    def _hero(self) -> QFrame:
        f = QFrame()
        f.setObjectName("hero")
        h = QHBoxLayout(f)
        h.setContentsMargins(24, 20, 24, 20)
        h.setSpacing(20)
        v = QVBoxLayout()
        v.setSpacing(4)
        self.hero_title = QLabel("Ready to train")
        self.hero_title.setStyleSheet("font-size: 16pt; font-weight: 700;")
        self.hero_line = QLabel()
        self.hero_line.setObjectName("muted")
        self.hero_line.setWordWrap(True)
        v.addWidget(self.hero_title)
        v.addWidget(self.hero_line)
        h.addLayout(v, 1)
        self.train_btn = QPushButton("Start training")
        self.train_btn.setObjectName("big")
        self.train_btn.setIcon(icons.icon("play", "#ffffff", size=14))
        self.train_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.train_btn.setToolTip(f"{TRAIN_TITLE}: your due drill cards first, then {TRAIN_PUZZLES} puzzles on this "
                                  "week's theme. Esc leaves the session.")
        self.train_btn.clicked.connect(self.startTraining.emit)
        h.addWidget(self.train_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        return f

    def _continue(self) -> QFrame:
        f = QFrame()
        f.setObjectName("card")
        h = QHBoxLayout(f)
        h.setContentsMargins(14, 12, 12, 12)
        h.setSpacing(14)
        self.cont_board = QLabel()
        self.cont_board.setFixedSize(64, 64)
        h.addWidget(self.cont_board)
        v = QVBoxLayout()
        v.setSpacing(2)
        self.cont_title = QLabel()
        self.cont_title.setStyleSheet("font-weight: 600;")
        self.cont_sub = QLabel()
        self.cont_sub.setObjectName("muted")
        v.addWidget(self.cont_title)
        v.addWidget(self.cont_sub)
        h.addLayout(v, 1)
        self.cont_btn = QPushButton("Continue")
        self.cont_btn.setObjectName("ghost")
        self.cont_btn.clicked.connect(self._continue_clicked)
        h.addWidget(self.cont_btn)
        close = QPushButton()
        close.setObjectName("flat")
        close.setIcon(icons.icon("close", theme.TEXT_2, size=14))
        close.setToolTip("Not now")
        close.setAccessibleName("Hide this until you leave another game")
        close.clicked.connect(self._continue_dismissed)
        h.addWidget(close)
        self.cont_card = f
        self._continue_target: tuple[int, int] | None = None
        f.hide()
        return f

    def _plan(self) -> QFrame:
        self.plan_card, self.plan_lay = card("Today's plan")
        self.plan_lay.setSpacing(8)
        self.total_label = QLabel()
        self.total_label.setObjectName("muted")
        card_head(self.plan_card).addWidget(self.total_label)
        log_btn = QPushButton("Log other training")
        log_btn.setObjectName("flat")
        log_btn.clicked.connect(self.log_other)
        card_head(self.plan_card).addWidget(log_btn)
        self.tasks_box = QVBoxLayout()
        self.tasks_box.setSpacing(8)
        self.plan_lay.addLayout(self.tasks_box)
        return self.plan_card

    def _week(self) -> QFrame:
        c, lay = card("This week")
        lay.setSpacing(10)
        self.week_run = QLabel()
        self.week_run.setObjectName("muted")
        card_head(c).addWidget(self.week_run)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.week_done = QLabel()
        self.week_done.setStyleSheet("font-size: 20pt; font-weight: 700;")
        self.week_of = QLabel()
        self.week_of.setObjectName("muted")
        row.addWidget(self.week_done, 0, Qt.AlignmentFlag.AlignBaseline)
        row.addWidget(self.week_of, 1, Qt.AlignmentFlag.AlignBaseline)
        lay.addLayout(row)
        self.week_bar = QProgressBar()
        self.week_bar.setFixedHeight(8)
        self.week_bar.setTextVisible(False)
        lay.addWidget(self.week_bar)
        grid = QGridLayout()
        grid.setSpacing(6)
        self.day_tiles: list[QLabel] = []
        for i in range(7):
            t = QLabel()
            t.setAlignment(Qt.AlignmentFlag.AlignCenter)
            t.setFixedHeight(30)
            self.day_tiles.append(t)
            grid.addWidget(t, 0, i)
        lay.addLayout(grid)
        return c

    def _focus(self) -> QFrame:
        f = QFrame()
        f.setObjectName("accentCard")
        v = QVBoxLayout(f)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(8)
        kicker = QLabel("This week's focus")
        kicker.setObjectName("kicker")
        self.focus_title = QLabel()
        self.focus_title.setObjectName("h2")
        self.focus_title.setWordWrap(True)  # the coach's headlines can be long
        self.focus_text = QLabel()
        self.focus_text.setWordWrap(True)
        self.focus_btn = QPushButton()
        self.focus_btn.setObjectName("ghost")
        self.focus_btn.clicked.connect(self._focus_clicked)
        for w in (kicker, self.focus_title, self.focus_text):
            v.addWidget(w)
        v.addWidget(self.focus_btn, 0, Qt.AlignmentFlag.AlignLeft)
        return f

    # ------------------------------------------------------------------ data
    def refresh(self) -> None:
        con = db.db()
        today = dt.date.today()
        self.title.setText(today.strftime("%A, %d %B").replace(" 0", " "))
        tasks = con.execute("SELECT * FROM plan_tasks WHERE weekday=? ORDER BY sort", (today.weekday(),)).fetchall()
        if self._timer_row is None:  # never rebuild the list under a running timer
            self._build_tasks(tasks, today)
        self._refresh_banner_and_focus(con)
        self._refresh_continue(con)
        self._update_numbers()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        narrow = self.width() < NARROW
        self.cols.setDirection(QBoxLayout.Direction.TopToBottom if narrow else QBoxLayout.Direction.LeftToRight)

    def _build_tasks(self, tasks, today) -> None:
        con = db.db()
        done = {r[0] for r in con.execute("SELECT plan_task FROM training_log WHERE date=? AND plan_task IS NOT NULL",
                                          (today.isoformat(),))}
        while self.tasks_box.count():
            item = self.tasks_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._rows = []
        todays_game = play.todays_game(con)
        for t in tasks:
            session = puzzles.session_for_task(con, t) if puzzles.is_puzzle_task(t) else None
            game = play.session_for_task(con, t) if play.is_play_task(t) else None
            game_id = todays_game if t["area"] == "Analysis" else None
            row = TaskRow(t, t["id"] in done, session, game, game_id, endgame=endgames.is_endgame_task(t))
            row.endgamesRequested.connect(self.startEndgames.emit)
            row.toggled.connect(self._toggled)
            row.timerRequested.connect(self._start_timer)
            row.stopRequested.connect(lambda _r: self._stop_timer())
            row.puzzlesRequested.connect(self.startPuzzles.emit)
            row.gameRequested.connect(self.startGame.emit)
            row.openGame.connect(self.openGame.emit)
            self.tasks_box.addWidget(row)
            self._rows.append(row)
        if not tasks:
            empty = QLabel("Rest day. Nothing planned for today (change it in the Plan tab).")
            empty.setObjectName("muted")
            self.tasks_box.addWidget(empty)

    def _toggled(self, row: TaskRow, checked: bool) -> None:
        con = db.db()
        today = db.today()
        task = row.task
        before = db.take_rows(con, "training_log", "date=? AND plan_task=?", (today, task["id"]))
        con.execute("DELETE FROM training_log WHERE date=? AND plan_task=?", (today, task["id"]))
        if checked:
            con.execute("INSERT INTO training_log(date, area, minutes, task, plan_task) VALUES (?,?,?,?,?)",
                        (today, task["area"], task["minutes"], task["title"], task["id"]))
        con.commit()
        if self._timer_row is row and checked:
            self._stop_timer()
        row.show_state()
        self._update_numbers()

        def undo() -> None:
            c = db.db()
            c.execute("DELETE FROM training_log WHERE date=? AND plan_task=?", (today, task["id"]))
            c.commit()
            db.put_rows(c, "training_log", before)
            if self._timer_row is None:
                self._build_tasks(c.execute("SELECT * FROM plan_tasks WHERE weekday=? ORDER BY sort",
                                            (dt.date.today().weekday(),)).fetchall(), dt.date.today())
            self._update_numbers()
        self.undoable.emit(f"{'Ticked off' if checked else 'Not done'}: {task['title']}", undo)

    def _refresh_banner_and_focus(self, con) -> None:
        names = db.usernames()
        n_games = con.execute("SELECT COUNT(*) FROM games").fetchone()[0]
        if not names:
            self.banner.setText("<b>Start here:</b> enter your chess.com or Lichess username in "
                                f"<a href='settings' style='color:{theme.ACCENT_TEXT}'>Settings</a>, then press "
                                "<b>Sync games</b> in Games. Your games get analysed automatically.")
            self.banner.show()
        elif n_games == 0:
            self.banner.setText("<b>Next step:</b> in Games, press <b>Sync games</b> or <b>Paste PGN</b>. "
                                "Each game is analysed and your mistakes become drill cards.")
            self.banner.show()
        else:
            due = coach.review_due(con) if coach.has_credentials(con) else None
            if due:
                self.banner.setText(f"<b>Coach:</b> {due} <a href='coach' style='color:{theme.ACCENT_TEXT}'>Get this "
                                    "week's review</a>")
                self.banner.show()
            else:
                self.banner.hide()

        self._focus_category = None
        row, rv = coach.latest_review(con)
        if rv and row is not None:
            self.focus_title.setText(rv.get("headline", ""))
            self.focus_title.setToolTip(f"From your coach's review of {row['created'][:10]}. The full review is in "
                                        "Progress › Coach review.")
            self._set_focus_text(rv.get("focus_this_week", ""))
        else:
            f = stats.focus(con)
            cat = f[0] if f else "Hung a piece"
            title, advice, _theme = plan.FOCUS[cat]
            self.focus_title.setText(title)
            self.focus_title.setToolTip(
                f"Why: '{cat}' is {round(100 * f[1] / f[2])}% of your mistakes in your last 20 analysed games that "
                "count (Plan › Games that count; blunders count double)." if f else
                "The starting focus. Once you have analysed games, it follows your most common mistake.")
            self._set_focus_text(advice)
            self._focus_category = cat if f else None
        n = 0
        if self._focus_category:
            cond, params = scope.where(con)
            n = con.execute(f"""SELECT COUNT(*) FROM drill d JOIN moves m ON m.game_id=d.game_id AND m.ply=d.ply
                               JOIN games g ON g.id=d.game_id
                               WHERE d.suspended IS NULL AND COALESCE(m.user_category, m.category)=? AND {cond}""",
                            (self._focus_category, *params)).fetchone()[0]
        if n:
            self.focus_btn.setText(f"Practise · {n} card{'s' if n != 1 else ''}")
            self.focus_btn.setToolTip(f"Drill only your '{self._focus_category}' cards.")
        else:
            self._focus_category = None
            self.focus_btn.setText("10 puzzles on this theme")
            self.focus_btn.setToolTip("Lichess puzzles on this week's theme.")

    def _set_focus_text(self, text: str) -> None:
        """One sentence on the card; the rest on hover."""
        text = (text or "").strip()
        first = text.split(". ")[0].rstrip(".") + "." if text else ""
        self.focus_text.setText(first)
        self.focus_text.setToolTip(text if text != first else "")

    def _refresh_continue(self, con) -> None:
        self._continue_target = None
        try:
            c = json.loads(db.get("continue") or "{}")
        except ValueError:
            c = {}
        g = None
        if c.get("kind") == "game" and c.get("at", "") >= (dt.datetime.now() - dt.timedelta(days=CONTINUE_DAYS)).isoformat():
            g = con.execute("SELECT * FROM games WHERE id=?", (c.get("id"),)).fetchone()
        if g is None:
            self.cont_card.hide()
            return
        game = chess.pgn.read_game(io.StringIO(g["pgn"]))
        board = game.board() if game is not None else chess.Board()
        moves = list(game.mainline_moves()) if game is not None else []
        pos = max(0, min(int(c.get("pos", 0)), len(moves)))
        for mv in moves[:pos]:
            board.push(mv)
        last = moves[pos - 1] if pos else None
        orientation = chess.BLACK if g["user_color"] == "black" else chess.WHITE
        self.cont_board.setPixmap(board_thumbnail(board, last, 64, orientation))
        opp = g["opponent"] or (g["black"] if g["user_color"] == "white" else g["white"])
        self.cont_title.setText(f"Continue: game vs {opp}")
        sub = f"Move {pos // 2 + 1}" if pos else "Start of the game"
        if (g["notes"] or "").strip():
            sub += ", your notes"
        self.cont_sub.setText(sub)
        self._continue_target = (g["id"], pos)
        self.cont_card.show()

    def _continue_clicked(self) -> None:
        if self._continue_target is not None:
            self.openGameAt.emit(*self._continue_target)

    def _continue_dismissed(self) -> None:
        saved = db.get("continue")
        db.put("continue", "")
        self.cont_card.hide()

        def undo() -> None:
            db.put("continue", saved)
            self._refresh_continue(db.db())
        self.undoable.emit("Hidden until you leave another game.", undo)

    def _update_numbers(self) -> None:
        con = db.db()
        today = dt.date.today()
        planned = con.execute("SELECT COALESCE(SUM(minutes),0) FROM plan_tasks WHERE weekday=?",
                              (today.weekday(),)).fetchone()[0]
        done_today = con.execute("""SELECT COALESCE(SUM(t.minutes),0) FROM plan_tasks t JOIN training_log l
                                    ON l.plan_task=t.id AND l.date=? WHERE t.weekday=?""",
                                 (today.isoformat(), today.weekday())).fetchone()[0]
        self.total_label.setText(f"{done_today} of {planned} min" if planned else "")

        due = stats.drill_due(con)
        cards = min(due, TRAIN_CARDS)
        minutes = round(cards * 0.75 + TRAIN_PUZZLES)
        if cards:
            self.hero_title.setText("Ready to train")
            self.hero_line.setText(f"{cards} drill card{'s' if cards != 1 else ''} and {TRAIN_PUZZLES} puzzles · "
                                   f"about {minutes} min")
        else:
            self.hero_title.setText("No cards due")
            self.hero_line.setText(f"{TRAIN_PUZZLES} puzzles on this week's theme · about {minutes} min")

        goal = stats.week_goal(con)
        days = stats.week_days(con, today)
        week = sum(d["minutes"] for d in days)
        self.week_done.setText(str(week))
        self.week_of.setText(f"of {goal} min" if goal else "min")
        self.week_bar.setRange(0, max(1, goal))
        self.week_bar.setValue(min(week, max(1, goal)))
        finished, current = stats.weekly_minutes(con, today)
        run, freezes = stats.weeks_on_goal(finished, current, goal)
        self.week_run.setText(f"{run} week{'s' if run != 1 else ''} in a row" if run else "")
        self.week_run.setToolTip(
            f"Weeks you reached your goal of {goal} min. A missed week uses a freeze instead of ending the run: "
            f"{freezes} of {stats.FREEZES} left. Every {stats.FREEZE_EVERY} weeks on goal earn a used one back. "
            "Change the goal in Settings › Training.")
        for tile, d in zip(self.day_tiles, days, strict=True):
            name = d["date"].strftime("%a")[:2]
            full = d["date"].strftime("%A")
            if d["minutes"]:
                style, tip = f"background: {theme.GOOD_SOFT}; color: {theme.GOOD_TEXT};", f"{full}: {d['minutes']} min"
            elif d["rest"] and not d["today"]:
                style, tip, name = f"background: {theme.SURFACE_2}; color: {theme.TEXT_2};", f"{full}: rest day", "Rest"
            else:
                style, tip = f"background: {theme.SURFACE_2}; color: {theme.TEXT_2};", f"{full}: no training yet"
            if d["today"]:
                style += f" border: 1px solid {theme.ACCENT_TEXT}; color: {theme.TEXT};"
            tile.setText(name)
            tile.setToolTip(tip)
            tile.setStyleSheet(f"QLabel {{ {style} border-radius: 6px; font-size: 8.5pt; font-weight: 600; }}")

    # ------------------------------------------------------------------ timer
    def _start_timer(self, row: TaskRow) -> None:
        if self._timer_row is row:
            if self._timer.isActive():
                self._timer.stop()
            else:
                self._timer.start(1000)
            row.show_state(self._remaining, self._timer.isActive())
            return
        if self._timer_row is not None:
            self._stop_timer()
        self._timer_row = row
        self._remaining = row.task["minutes"] * 60
        self._timer.start(1000)
        row.show_state(self._remaining, True)

    def _stop_timer(self) -> None:
        self._timer.stop()
        row, self._timer_row = self._timer_row, None
        if row is not None:
            try:
                row.show_state()
            except RuntimeError:  # the row was rebuilt
                pass

    def _tick(self) -> None:
        self._remaining -= 1
        row = self._timer_row
        if row is None:
            return
        if self._remaining <= 0:
            self._stop_timer()
            row.check.setChecked(True)
            QApplication.beep()
            return
        row.show_state(self._remaining, True)

    def _focus_clicked(self) -> None:
        if self._focus_category:
            self.drillCategory.emit(self._focus_category)
            return
        themes, why = puzzles.focus_themes(db.db())
        self.startPuzzles.emit(puzzles.Session(themes=themes, count=10, why=why, title="This week's theme"))

    def log_other(self) -> None:
        dlg = LogDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            con = db.db()
            cur = con.execute("INSERT INTO training_log(date, area, minutes, task, note) VALUES (?,?,?,?,?)",
                              (db.today(), dlg.area.currentText(), dlg.minutes.value(), dlg.area.currentText(),
                               dlg.note.text()))
            con.commit()
            self._update_numbers()
            log_id = cur.lastrowid

            def undo() -> None:
                c = db.db()
                c.execute("DELETE FROM training_log WHERE id=?", (log_id,))
                c.commit()
                self._update_numbers()
            self.undoable.emit(f"Logged {dlg.minutes.value()} min of {dlg.area.currentText()}.", undo)
