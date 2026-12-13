"""Today: the day's checklist with timers, this week's focus and the training log."""
from __future__ import annotations

import datetime as dt

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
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
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .. import coach, db, endgames, lichess, plan, play, puzzles, stats
from . import theme
from .charts import ColumnChart, StatTile, card

BUTTON_W = 132  # the task buttons: wide enough for "Open the game" in bold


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
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)


class TaskRow(QFrame):
    toggled = Signal()
    timerRequested = Signal(object)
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
        lay = QGridLayout(self)
        lay.setContentsMargins(0, 8, 0, 8)
        lay.setHorizontalSpacing(10)
        self.check = QCheckBox()
        self.check.setChecked(done)
        self.check.toggled.connect(self._toggle)
        title = QLabel(f"<b>{task['title']}</b>")
        meta = QLabel(f"{task['area']} · {task['minutes']} min")
        meta.setObjectName("muted")
        detail = QLabel(task["detail"] or "")
        detail.setObjectName("muted")
        detail.setWordWrap(True)
        self.timer_btn = QPushButton(f"Start {task['minutes']}:00")
        self.timer_btn.setFixedWidth(BUTTON_W)
        self.timer_btn.clicked.connect(lambda: self.timerRequested.emit(self))
        lay.addWidget(self.check, 0, 0, Qt.AlignTop)
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(title)
        head.addWidget(meta)
        head.addStretch(1)
        lay.addLayout(head, 0, 1)
        lay.addWidget(detail, 1, 1)
        side = QVBoxLayout()
        side.setSpacing(6)
        if session is not None:
            self.puzzle_btn = QPushButton("Start puzzles")
            self.puzzle_btn.setObjectName("primary")
            self.puzzle_btn.setFixedWidth(BUTTON_W)
            self.puzzle_btn.setToolTip("Opens the Puzzles tab with this session. When you finish it, the task is "
                                       "ticked off.")
            self.puzzle_btn.clicked.connect(lambda: self.puzzlesRequested.emit(self.session))
            side.addWidget(self.puzzle_btn)
            names = ", ".join(lichess.theme_name(t) for t in session.themes)
            info = QLabel(f"In the app: {session.count} Lichess puzzles · {names} ({session.why})")
            info.setWordWrap(True)
            info.setStyleSheet(f"color: {theme.ACCENT};")
            lay.addWidget(info, 2, 1)
        if game is not None:
            self.play_btn = QPushButton("Play on Lichess")
            self.play_btn.setObjectName("primary")
            self.play_btn.setFixedWidth(BUTTON_W)
            self.play_btn.setToolTip("Opens the Play tab and looks for an opponent with this clock. When the game "
                                     "ends, it's imported for analysis and the task is ticked off.")
            self.play_btn.clicked.connect(lambda: self.gameRequested.emit(self.game))
            side.addWidget(self.play_btn)
            info = QLabel(f"In the app: {game.describe()} ({game.why})")
            info.setWordWrap(True)
            info.setStyleSheet(f"color: {theme.ACCENT};")
            lay.addWidget(info, 2, 1)
        if game_id is not None:
            self.game_btn = QPushButton("Open the game")
            self.game_btn.setObjectName("primary")
            self.game_btn.setFixedWidth(BUTTON_W)
            self.game_btn.setToolTip("Today's game with the engine analysis. Tick 'Hide engine' to write your own "
                                     "notes first.")
            self.game_btn.clicked.connect(lambda: self.openGame.emit(self.game_id))
            side.addWidget(self.game_btn)
        if endgame:
            self.endgame_btn = QPushButton("Start endgames")
            self.endgame_btn.setObjectName("primary")
            self.endgame_btn.setFixedWidth(BUTTON_W)
            self.endgame_btn.setToolTip("Opens the Endgames tab at the first topic you haven't mastered. "
                                        "'Done for today' there ticks this task off.")
            self.endgame_btn.clicked.connect(self.endgamesRequested.emit)
            side.addWidget(self.endgame_btn)
            con = db.db()
            topic = endgames.TOPIC[endgames.next_topic(con)]
            info = QLabel(f"In the app: {topic.name} against the Lichess tablebase "
                          f"({endgames.progress_text(con, topic.id)})")
            info.setWordWrap(True)
            info.setStyleSheet(f"color: {theme.ACCENT};")
            lay.addWidget(info, 2, 1)
        side.addWidget(self.timer_btn)
        side.addStretch(1)
        lay.addLayout(side, 0, 2, 3, 1)
        lay.setColumnStretch(1, 1)

    def _toggle(self, checked: bool):
        con = db.db()
        today = db.today()
        con.execute("DELETE FROM training_log WHERE date=? AND plan_task=?", (today, self.task["id"]))
        if checked:
            con.execute(
                "INSERT INTO training_log(date, area, minutes, task, plan_task) VALUES (?,?,?,?,?)",
                (today, self.task["area"], self.task["minutes"], self.task["title"], self.task["id"]),
            )
        con.commit()
        self.toggled.emit()


class TodayTab(QWidget):
    openDrill = Signal()
    openSettings = Signal()
    openCoach = Signal()
    startPuzzles = Signal(object)  # puzzles.Session
    startGame = Signal(object)     # play.PlaySession
    openGame = Signal(int)
    startEndgames = Signal()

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
        self.lay.setContentsMargins(24, 20, 24, 24)
        self.lay.setSpacing(16)

        top = QHBoxLayout()
        heads = QVBoxLayout()
        self.title = QLabel()
        self.title.setObjectName("h1")
        self.phase = QLabel()
        self.phase.setObjectName("muted")
        heads.addWidget(self.title)
        heads.addWidget(self.phase)
        top.addLayout(heads)
        top.addStretch(1)
        self.tile_today = StatTile("Today")
        self.tile_streak = StatTile("Streak")
        self.tile_drill = StatTile("Drill cards due")
        for t in (self.tile_today, self.tile_streak, self.tile_drill):
            top.addWidget(t)
        self.lay.addLayout(top)

        self.banner = QLabel()
        self.banner.setWordWrap(True)
        self.banner.setStyleSheet(
            f"background: #1b2b40; border: 1px solid #24456b; border-radius: 8px; padding: 10px 14px; color: {theme.TEXT};")
        self.banner.setTextFormat(Qt.RichText)
        self.banner.linkActivated.connect(lambda link: self.openCoach.emit() if link == "coach"
                                          else self.openSettings.emit())
        self.lay.addWidget(self.banner)

        cols = QHBoxLayout()
        cols.setSpacing(16)
        self.plan_card, self.plan_lay = card("Today's plan")
        self.total_label = QLabel()
        self.total_label.setObjectName("muted")
        self.plan_card.head.addWidget(self.total_label)
        log_btn = QPushButton("Log other training")
        log_btn.clicked.connect(self._log_other)
        self.plan_card.head.addWidget(log_btn)
        self.tasks_box = QVBoxLayout()
        self.tasks_box.setSpacing(0)
        self.plan_lay.addLayout(self.tasks_box)
        self.timer_label = QLabel()
        self.timer_label.setObjectName("h2")
        self.timer_label.hide()
        self.plan_lay.addWidget(self.timer_label)
        self.plan_lay.addStretch(1)
        cols.addWidget(self.plan_card, 3)

        right = QVBoxLayout()
        right.setSpacing(16)
        self.focus_card, focus_lay = card("This week's focus")
        self.focus_title = QLabel()
        self.focus_title.setObjectName("h2")
        self.focus_title.setWordWrap(True)  # the coach's headlines can be long
        self.focus_text = QLabel()
        self.focus_text.setWordWrap(True)
        self.focus_theme = QLabel()
        self.focus_theme.setWordWrap(True)
        self.focus_why = QLabel()
        self.focus_why.setObjectName("muted")
        self.focus_why.setWordWrap(True)
        for w in (self.focus_title, self.focus_text, self.focus_theme, self.focus_why):
            focus_lay.addWidget(w)
        focus_btns = QHBoxLayout()
        drill_btn = QPushButton("Start the drill")
        drill_btn.setObjectName("primary")
        drill_btn.setToolTip("Your own mistakes and the puzzles you missed, on their review schedule.")
        drill_btn.clicked.connect(self.openDrill.emit)
        puzzle_btn = QPushButton("10 puzzles on this theme")
        puzzle_btn.clicked.connect(self._focus_puzzles)
        focus_btns.addWidget(drill_btn)
        focus_btns.addWidget(puzzle_btn)
        focus_btns.addStretch(1)
        focus_lay.addLayout(focus_btns)
        right.addWidget(self.focus_card)

        ritual_card, ritual_lay = card("Before every move")
        ritual = QLabel(plan.RITUAL.replace("\n", "<br>"))
        ritual.setWordWrap(True)
        ritual_lay.addWidget(ritual)
        right.addWidget(ritual_card)

        week_card, week_lay = card("Training time per week", "Minutes logged, dashed line = your plan")
        self.week_chart = ColumnChart(min_height=190)
        self.week_chart.empty_text = "Tick off tasks to log your training"
        week_lay.addWidget(self.week_chart)
        right.addWidget(week_card)
        right.addStretch(1)
        cols.addLayout(right, 2)
        self.lay.addLayout(cols)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer_row: TaskRow | None = None
        self._remaining = 0
        self._rows: list[TaskRow] = []

    # ------------------------------------------------------------------ data
    def refresh(self) -> None:
        con = db.db()
        today = dt.date.today()
        self.title.setText(today.strftime("%A, %d %B").replace(" 0", " "))
        phase_no = int(db.get("phase") or 1)
        name, desc = plan.PHASES.get(phase_no, plan.PHASES[1])
        self.phase.setText(f"Phase {phase_no}: {name}. {desc}")

        tasks = con.execute("SELECT * FROM plan_tasks WHERE weekday=? ORDER BY sort", (today.weekday(),)).fetchall()
        if self._timer_row is None:  # never rebuild the list under a running timer
            self._build_tasks(tasks, today)
        planned = sum(t["minutes"] for t in tasks)
        self.total_label.setText(f"{planned} min planned")
        self._refresh_banner_and_focus(con)
        self._update_numbers()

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
        for i, t in enumerate(tasks):
            if i:
                line = QFrame()
                line.setFixedHeight(1)
                line.setStyleSheet(f"background: {theme.GRID};")
                self.tasks_box.addWidget(line)
            session = puzzles.session_for_task(con, t) if puzzles.is_puzzle_task(t) else None
            game = play.session_for_task(con, t) if play.is_play_task(t) else None
            game_id = todays_game if t["area"] == "Analysis" else None
            row = TaskRow(t, t["id"] in done, session, game, game_id, endgame=endgames.is_endgame_task(t))
            row.endgamesRequested.connect(self.startEndgames.emit)
            row.toggled.connect(self._update_numbers)
            row.timerRequested.connect(self._start_timer)
            row.puzzlesRequested.connect(self.startPuzzles.emit)
            row.gameRequested.connect(self.startGame.emit)
            row.openGame.connect(self.openGame.emit)
            self.tasks_box.addWidget(row)
            self._rows.append(row)
        if not tasks:
            empty = QLabel("Rest day. Nothing planned for today (change it in the Plan tab).")
            empty.setObjectName("muted")
            self.tasks_box.addWidget(empty)

    def _refresh_banner_and_focus(self, con) -> None:
        names = db.usernames()
        n_games = con.execute("SELECT COUNT(*) FROM games").fetchone()[0]
        if not names:
            self.banner.setText("<b>Start here:</b> enter your chess.com username in "
                                "<a href='settings' style='color:#6aabf1'>Settings</a>, then press "
                                "<b>Sync chess.com</b> on the Games tab. Your games get analysed automatically.")
            self.banner.show()
        elif n_games == 0:
            self.banner.setText("<b>Next step:</b> go to the Games tab and press <b>Sync chess.com</b> or "
                                "<b>Paste PGN</b>. Each game is analysed and your mistakes become drill cards.")
            self.banner.show()
        else:
            due = coach.review_due(con) if coach.has_credentials(con) else None
            if due:
                self.banner.setText(f"<b>Coach:</b> {due} <a href='coach' style='color:#6aabf1'>Get this week's "
                                    "review</a>")
                self.banner.show()
            else:
                self.banner.hide()

        row, rv = coach.latest_review(con)
        if rv:
            self.focus_title.setText(rv.get("headline", ""))
            self.focus_text.setText(rv.get("focus_this_week", ""))
            self.focus_theme.setText(f"<b>Puzzle theme:</b> {rv.get('puzzle_theme', '')}")
            self.focus_why.setText(f"From your coach's review of {row['created'][:10]}. Full review in the Coach tab.")
            return
        f = stats.focus(con)
        if f:
            cat, n, total = f
            title, advice, theme_txt = plan.FOCUS[cat]
            self.focus_title.setText(title)
            self.focus_text.setText(advice)
            self.focus_theme.setText(f"<b>Puzzle theme:</b> {theme_txt}")
            self.focus_why.setText(f"Why: '{cat}' is {round(100 * n / total)}% of your mistakes in your last 20 "
                                   f"analysed games (blunders count double).")
        else:
            self.focus_title.setText("Stop hanging pieces")
            self.focus_text.setText(plan.FOCUS["Hung a piece"][1])
            self.focus_theme.setText(f"<b>Puzzle theme:</b> {plan.FOCUS['Hung a piece'][2]}")
            self.focus_why.setText("This is the default until you have analysed games. Then the focus follows "
                                   "your most common mistake.")

    def _update_numbers(self) -> None:
        con = db.db()
        today = dt.date.today()
        planned = con.execute("SELECT COALESCE(SUM(minutes),0) FROM plan_tasks WHERE weekday=?",
                              (today.weekday(),)).fetchone()[0]
        done = stats.minutes_on(con, today.isoformat())
        self.tile_today.set(f"{done} / {planned} min", "done today" if done < planned or not planned else "plan complete",
                            None if done < planned or not planned else True)
        s = stats.streak(con)
        self.tile_streak.set(f"{s} day{'s' if s != 1 else ''}", "in a row with training")
        due = stats.drill_due(con)
        self.tile_drill.set(str(due), "own mistakes, missed puzzles")
        weekly = stats.week_totals(con)
        planned_week = stats.planned_week(con)
        self.week_chart.set_data(weekly if any(w[1] for w in weekly) else [],
                                 (planned_week, f"Plan {planned_week} min") if planned_week else None)

    # ------------------------------------------------------------------ timer
    def _start_timer(self, row: TaskRow) -> None:
        if self._timer_row is row:
            if self._timer.isActive():
                self._timer.stop()
                row.timer_btn.setText("Resume")
            else:
                self._timer.start(1000)
                row.timer_btn.setText("Pause")
            return
        if self._timer_row is not None:
            self._stop_timer()
        self._timer_row = row
        self._remaining = row.task["minutes"] * 60
        row.timer_btn.setText("Pause")
        self.timer_label.show()
        self._tick(advance=False)
        self._timer.start(1000)

    def _stop_timer(self) -> None:
        self._timer.stop()
        if self._timer_row is not None:
            try:
                self._timer_row.timer_btn.setText(f"Start {self._timer_row.task['minutes']}:00")
            except RuntimeError:
                pass
        self._timer_row = None
        self.timer_label.hide()

    def _tick(self, advance: bool = True) -> None:
        if advance:
            self._remaining -= 1
        row = self._timer_row
        if row is None:
            return
        m, s = divmod(max(0, self._remaining), 60)
        self.timer_label.setText(f"{row.task['title']}: {m:02d}:{s:02d} left")
        if self._remaining <= 0:
            self._stop_timer()
            row.check.setChecked(True)
            QApplication.beep()
            self.timer_label.setText(f"Done: {row.task['title']}")
            self.timer_label.show()

    def _focus_puzzles(self) -> None:
        themes, why = puzzles.focus_themes(db.db())
        self.startPuzzles.emit(puzzles.Session(themes=themes, count=10, why=why, title="This week's theme"))

    def _log_other(self) -> None:
        dlg = LogDialog(self)
        if dlg.exec() == QDialog.Accepted:
            con = db.db()
            con.execute("INSERT INTO training_log(date, area, minutes, task, note) VALUES (?,?,?,?,?)",
                        (db.today(), dlg.area.currentText(), dlg.minutes.value(), dlg.area.currentText(),
                         dlg.note.text()))
            con.commit()
            self._update_numbers()
