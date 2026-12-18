"""Plan: the week (each day's tasks, edited beside the list), the milestones of each phase, and the books and courses
the coach builds the plan on."""
from __future__ import annotations

import datetime as dt
import sqlite3

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import db, plan, resources
from . import icons, theme
from .charts import card, card_head
from .scope_page import ScopePage

FIT_REQUEST = ("Fit my weekly plan to my books and courses list. Use them where they fit, starting from where I "
               "am in each, leave out anything marked 'not for now', and replace tasks that still point to books I "
               "don't have or don't want. Propose the plan changes.")
AREA_COLOR = dict(zip(plan.AREAS, [*theme.SERIES, theme.TEXT_2, theme.TEXT_2, theme.TEXT_2], strict=True))
STATUS_BADGE = {"Working on it": "badge", "Finished": "badgeGood"}  # the rest: badgeMuted
EDITOR_W = 340


def _clear(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item is None:
            break
        w, sub = item.widget(), item.layout()
        if w is not None:
            w.hide()  # gone from the screen now, not when Qt gets round to deleting it
            w.deleteLater()
        elif sub is not None:
            _clear(sub)


def summary(text: str | None, limit: int = 110) -> str:
    """The first sentence of a task's description, for the list."""
    text = " ".join((text or "").split())
    first = text.split(". ")[0]
    if first != text:
        first = first.rstrip(".") + "."
    if len(first) > limit:
        first = first[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return first


def _repolish(w: QWidget, name: str) -> None:
    if w.objectName() != name:
        w.setObjectName(name)
        w.style().unpolish(w)
        w.style().polish(w)


def _muted(text: str = "", wrap: bool = True) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("muted")
    lab.setWordWrap(wrap)
    return lab


class Row(QFrame):
    """A row in a list that opens in the editor beside it: click, or the arrow keys and Enter."""
    chosen = Signal(int)
    step = Signal(int, int)  # row id, -1 or +1

    def __init__(self, row_id: int, selected: bool, parent=None):
        super().__init__(parent)
        self.row_id = row_id
        self.setObjectName("taskRowActive" if selected else "taskRow")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def set_selected(self, on: bool) -> None:
        _repolish(self, "taskRowActive" if on else "taskRow")

    def finish(self) -> None:
        for lab in self.findChildren(QLabel):
            lab.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def mousePressEvent(self, e) -> None:
        self.chosen.emit(self.row_id)
        self.setFocus()
        super().mousePressEvent(e)

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.step.emit(self.row_id, -1 if e.key() == Qt.Key.Key_Up else 1)
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.chosen.emit(self.row_id)
        else:
            super().keyPressEvent(e)


class TaskItem(Row):
    def __init__(self, r: sqlite3.Row, selected: bool, parent=None):
        super().__init__(r["id"], selected, parent)
        self.setAccessibleName(f"{r['title']}, {r['minutes']} minutes, {r['area']}")
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 8, 12, 8)
        h.setSpacing(10)
        dot_box = QVBoxLayout()
        dot_box.setContentsMargins(0, 6, 0, 0)
        dot = QLabel()
        dot.setFixedSize(8, 8)
        dot.setStyleSheet(f"background: {AREA_COLOR.get(r['area'], theme.TEXT_2)}; border-radius: 4px;")
        dot_box.addWidget(dot)
        dot_box.addStretch(1)
        h.addLayout(dot_box)
        v = QVBoxLayout()
        v.setSpacing(2)
        title = QLabel(r["title"])
        title.setWordWrap(True)
        title.setStyleSheet("font-weight: 600;")
        v.addWidget(title)
        about = summary(r["detail"])
        v.addWidget(_muted(f"{r['area']} · {about}" if about else r["area"]))
        h.addLayout(v, 1)
        clock = QLabel()
        clock.setPixmap(icons.pixmap("clock", theme.TEXT_2, 16))
        h.addWidget(clock, 0, Qt.AlignmentFlag.AlignTop)
        length = _muted(f"{r['minutes']} min", wrap=False)
        length.setMinimumWidth(52)
        h.addWidget(length, 0, Qt.AlignmentFlag.AlignTop)
        self.finish()


# ---------------------------------------------------------------------------------------------- week
class WeekPage(QWidget):
    changed = Signal()
    undoable = Signal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.selected: int | None = None
        self._items: dict[int, TaskItem] = {}
        self._heads: dict[int, QWidget] = {}
        self._loading = False
        root = QHBoxLayout(self)
        root.setContentsMargins(24, 16, 24, 16)
        root.setSpacing(20)

        c, lay = card("Your week")
        lay.setSpacing(12)
        self.total = _muted(wrap=False)
        head = card_head(c)
        head.addWidget(self.total)
        add = QPushButton("Add task")
        add.setObjectName("primary")
        add.setToolTip("A new task on the day of the task you have open, else today (Ctrl N).")
        add.clicked.connect(lambda: self.add_task())
        head.addWidget(add)
        strip = QGridLayout()
        strip.setSpacing(6)
        self.tiles: list[QPushButton] = []
        for d in range(7):
            t = QPushButton()
            t.setObjectName("dayTile")
            t.setCursor(Qt.CursorShape.PointingHandCursor)
            t.clicked.connect(lambda _c=False, day=d: self._scroll_to(day))
            strip.addWidget(t, 0, d)
            self.tiles.append(t)
        lay.addLayout(strip)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        self.days = QVBoxLayout(body)
        self.days.setContentsMargins(0, 0, 8, 0)
        self.days.setSpacing(6)
        self._scroll.setWidget(body)
        lay.addWidget(self._scroll, 1)
        foot = QHBoxLayout()
        foot.addWidget(_muted("Today shows each day's tasks with a timer. Puzzles, Play, Endgame and Analysis "
                              "tasks also get a button that starts them in the app."), 1)
        reset = QPushButton("Reset to the recommended plan")
        reset.setObjectName("flat")
        reset.clicked.connect(self.reset)
        foot.addWidget(reset, 0, Qt.AlignmentFlag.AlignBottom)
        lay.addLayout(foot)
        root.addWidget(c, 1)

        ec, el = card("Task")
        ec.setFixedWidth(EDITOR_W)
        el.setSpacing(10)
        self.ed_empty = _muted("Choose a task to change it, or add one.")
        el.addWidget(self.ed_empty)
        self.ed_form = QWidget()
        f = QFormLayout(self.ed_form)
        f.setContentsMargins(0, 0, 0, 0)
        f.setVerticalSpacing(10)
        f.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)  # labels above: the fields get the full width
        self.ed_title = QLineEdit()
        self.ed_title.setPlaceholderText("What it's called on Today")
        self.ed_day = QComboBox()
        self.ed_day.addItems(plan.WEEKDAYS)
        self.ed_area = QComboBox()
        self.ed_area.addItems(plan.AREAS)
        self.ed_area.setToolTip("Puzzles, Play, Endgame and Analysis tasks get a button on Today that starts them.")
        self.ed_minutes = QSpinBox()
        self.ed_minutes.setRange(1, 600)
        self.ed_minutes.setSingleStep(5)
        self.ed_minutes.setSuffix(" min")
        when = QHBoxLayout()
        when.setSpacing(8)
        when.addWidget(self.ed_day, 1)
        when.addWidget(self.ed_minutes)
        self.ed_detail = QPlainTextEdit()
        self.ed_detail.setPlaceholderText("Exactly what to do. Today shows it when you click the task.")
        self.ed_detail.setMinimumHeight(150)
        f.addRow("Title", self.ed_title)
        f.addRow("Day and length", when)
        f.addRow("Area", self.ed_area)
        f.addRow("What exactly", self.ed_detail)
        el.addWidget(self.ed_form)
        moves = QHBoxLayout()
        self.ed_up = QPushButton("Move up")
        self.ed_up.setObjectName("ghost")
        self.ed_up.clicked.connect(lambda: self.move_task(-1))
        self.ed_down = QPushButton("Move down")
        self.ed_down.setObjectName("ghost")
        self.ed_down.clicked.connect(lambda: self.move_task(1))
        self.ed_delete = QPushButton("Delete")
        self.ed_delete.setObjectName("ghost")
        self.ed_delete.setToolTip("Delete this task (Del). Undo brings it back.")
        self.ed_delete.clicked.connect(self.delete_task)
        moves.addWidget(self.ed_up)
        moves.addWidget(self.ed_down)
        moves.addStretch(1)
        moves.addWidget(self.ed_delete)
        self.ed_buttons = QWidget()
        self.ed_buttons.setLayout(moves)
        moves.setContentsMargins(0, 4, 0, 0)
        el.addWidget(self.ed_buttons)
        el.addStretch(1)
        root.addWidget(ec)

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self._save_text)
        self.ed_title.textEdited.connect(lambda _t: self._save_timer.start())
        self.ed_detail.textChanged.connect(lambda: None if self._loading else self._save_timer.start())
        self.ed_title.editingFinished.connect(self._flush)
        self.ed_day.currentIndexChanged.connect(lambda i: self._set("weekday", i))
        self.ed_area.currentTextChanged.connect(lambda v: self._set("area", v))
        self.ed_minutes.valueChanged.connect(lambda v: self._set("minutes", v))
        delete = QShortcut(QKeySequence(QKeySequence.StandardKey.Delete), self._scroll,
                           context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        delete.activated.connect(self.delete_task)
        new = QShortcut(QKeySequence("Ctrl+N"), self, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        new.activated.connect(lambda: self.add_task())
        self._fill_editor()

    # ---------------------------------------------------------------- data
    def _rows(self) -> list[sqlite3.Row]:
        return db.db().execute("SELECT * FROM plan_tasks ORDER BY weekday, sort, id").fetchall()

    def _row(self, task_id: int | None) -> sqlite3.Row | None:
        if task_id is None:
            return None
        return db.db().execute("SELECT * FROM plan_tasks WHERE id=?", (task_id,)).fetchone()

    def refresh(self) -> None:
        if self._row(self.selected) is None:
            self.selected = None
        self._fill_list()
        focus = QApplication.focusWidget()
        if focus is None or not self.ed_form.isAncestorOf(focus):  # never overwrite what's being typed
            self._fill_editor()

    def _fill_list(self) -> None:
        had_focus = any(item.hasFocus() for item in self._items.values())
        _clear(self.days)
        self._items, self._heads = {}, {}
        rows = self._rows()
        today = dt.date.today().weekday()
        per_day: dict[int, list[sqlite3.Row]] = {d: [] for d in range(7)}
        for r in rows:
            per_day[r["weekday"]].append(r)
        for d in range(7):
            tasks = per_day[d]
            minutes = sum(r["minutes"] for r in tasks)
            head = QWidget()
            hl = QHBoxLayout(head)
            hl.setContentsMargins(2, 14 if d else 2, 2, 2)
            hl.setSpacing(8)
            name = QLabel(plan.WEEKDAYS[d])
            name.setStyleSheet("font-weight: 600; font-size: 11pt;")
            hl.addWidget(name)
            if d == today:
                badge = QLabel("Today")
                badge.setObjectName("badge")
                hl.addWidget(badge)
            hl.addStretch(1)
            hl.addWidget(_muted(f"{minutes} min" if minutes else "Rest day", wrap=False))
            plus = QPushButton("+ Add")
            plus.setObjectName("flat")
            plus.setToolTip(f"Add a task on {plan.WEEKDAYS[d]}")
            plus.setAccessibleName(f"Add a task on {plan.WEEKDAYS[d]}")
            plus.clicked.connect(lambda _c=False, day=d: self.add_task(day))
            hl.addWidget(plus)
            self.days.addWidget(head)
            self._heads[d] = head
            for r in tasks:
                item = TaskItem(r, r["id"] == self.selected)
                item.chosen.connect(self.select)
                item.step.connect(self._step)
                self.days.addWidget(item)
                self._items[r["id"]] = item
            tile = self.tiles[d]
            tile.setText(f"{plan.WEEKDAYS[d][:2]}\n{minutes} min" if minutes else f"{plan.WEEKDAYS[d][:2]}\nRest")
            tile.setToolTip(f"{plan.WEEKDAYS[d]}: {len(tasks)} task{'s' if len(tasks) != 1 else ''}, {minutes} min")
            _repolish(tile, "dayTileToday" if d == today else "dayTile")
        self.days.addStretch(1)
        total = sum(r["minutes"] for r in rows)
        hours = f"{total / 60:.1f}".rstrip("0").rstrip(".")
        self.total.setText(f"{total} min a week · {hours} h")
        if had_focus and self.selected in self._items:
            self._items[self.selected].setFocus()

    def _fill_editor(self) -> None:
        r = self._row(self.selected)
        self.ed_empty.setVisible(r is None)
        self.ed_form.setVisible(r is not None)
        self.ed_buttons.setVisible(r is not None)
        if r is None:
            return
        self._loading = True
        self.ed_title.setText(r["title"])
        self.ed_day.setCurrentIndex(r["weekday"])
        self.ed_area.setCurrentText(r["area"])
        self.ed_minutes.setValue(r["minutes"])
        self.ed_detail.setPlainText(r["detail"] or "")
        self._loading = False
        same_day = [x["id"] for x in self._rows() if x["weekday"] == r["weekday"]]
        self.ed_up.setEnabled(same_day.index(r["id"]) > 0)
        self.ed_down.setEnabled(same_day.index(r["id"]) < len(same_day) - 1)

    def select(self, task_id: int, focus: bool = False) -> None:
        self._flush()
        self.selected = task_id
        for tid, item in self._items.items():
            item.set_selected(tid == task_id)
        self._fill_editor()
        item = self._items.get(task_id)
        if item is not None:
            self._scroll.ensureWidgetVisible(item, 0, 24)
            if focus:
                item.setFocus()

    def _step(self, task_id: int, delta: int) -> None:
        ids = list(self._items)
        i = ids.index(task_id) + delta
        if 0 <= i < len(ids):
            self.select(ids[i], focus=True)

    def _scroll_to(self, day: int) -> None:
        head = self._heads.get(day)
        if head is not None:
            self._scroll.verticalScrollBar().setValue(head.y())

    # ---------------------------------------------------------------- changes
    def _set(self, column: str, value) -> None:
        if self._loading or self.selected is None:
            return
        con = db.db()
        if column == "weekday":
            sort = con.execute("SELECT COALESCE(MAX(sort), -1) + 1 FROM plan_tasks WHERE weekday=?",
                               (value,)).fetchone()[0]
            con.execute("UPDATE plan_tasks SET weekday=?, sort=? WHERE id=?", (value, sort, self.selected))
        else:
            con.execute(f"UPDATE plan_tasks SET {column}=? WHERE id=?", (value, self.selected))
        con.commit()
        self._fill_list()
        self._fill_editor()
        self.changed.emit()

    def _flush(self) -> None:
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._save_text()

    def _save_text(self) -> None:
        r = self._row(self.selected)
        if r is None:
            return
        title = " ".join(self.ed_title.text().split()) or r["title"]  # an emptied title keeps the old one
        detail = self.ed_detail.toPlainText().strip()
        if (title, detail) == (r["title"], r["detail"] or ""):
            return
        con = db.db()
        con.execute("UPDATE plan_tasks SET title=?, detail=? WHERE id=?", (title, detail, r["id"]))
        con.commit()
        self._fill_list()
        self.changed.emit()

    def add_task(self, weekday: int | None = None) -> None:
        self._flush()
        if weekday is None:
            r = self._row(self.selected)
            weekday = r["weekday"] if r is not None else dt.date.today().weekday()
        con = db.db()
        sort = con.execute("SELECT COALESCE(MAX(sort), -1) + 1 FROM plan_tasks WHERE weekday=?",
                           (weekday,)).fetchone()[0]
        cur = con.execute("INSERT INTO plan_tasks(weekday, sort, area, minutes, title, detail) VALUES (?,?,?,?,?,?)",
                          (weekday, sort, "Other", 15, "New task", ""))
        con.commit()
        new_id = int(cur.lastrowid or 0)
        self.selected = new_id
        self._fill_list()
        self.select(new_id)
        self.ed_title.setFocus()
        self.ed_title.selectAll()
        self.changed.emit()

    def move_task(self, delta: int) -> None:
        r = self._row(self.selected)
        if r is None:
            return
        con = db.db()
        ids = [x[0] for x in con.execute("SELECT id FROM plan_tasks WHERE weekday=? ORDER BY sort, id",
                                         (r["weekday"],))]
        i = ids.index(r["id"])
        j = i + delta
        if not 0 <= j < len(ids):
            return
        ids[i], ids[j] = ids[j], ids[i]
        con.executemany("UPDATE plan_tasks SET sort=? WHERE id=?", list(enumerate(ids)))
        con.commit()
        self._fill_list()
        self._fill_editor()
        self.changed.emit()

    def delete_task(self) -> None:
        self._save_timer.stop()
        if self.selected is None:
            return
        con = db.db()
        saved = db.take_rows(con, "plan_tasks", "id=?", (self.selected,))
        if not saved:
            return
        ids = list(self._items)
        i = ids.index(self.selected) if self.selected in ids else -1
        con.execute("DELETE FROM plan_tasks WHERE id=?", (self.selected,))
        con.commit()
        rest = [x for x in ids if x != self.selected]
        self.selected = rest[min(i, len(rest) - 1)] if rest and i >= 0 else None
        self._fill_list()
        self._fill_editor()
        self.changed.emit()

        def undo() -> None:
            db.put_rows(db.db(), "plan_tasks", saved)
            self.selected = saved[0]["id"]
            self.refresh()
            self.changed.emit()
        self.undoable.emit(f"Deleted '{saved[0]['title']}'.", undo)

    def reset(self) -> None:
        self._save_timer.stop()
        con = db.db()
        saved = db.take_rows(con, "plan_tasks", "1=1", ())
        db.reset_plan(con)
        self.selected = None
        self.refresh()
        self.changed.emit()

        def undo() -> None:
            c = db.db()
            c.execute("DELETE FROM plan_tasks")
            c.commit()
            db.put_rows(c, "plan_tasks", saved)
            self.selected = None
            self.refresh()
            self.changed.emit()
        self.undoable.emit("Your week is the recommended plan again.", undo)


# ---------------------------------------------------------------------------------------------- milestones
class MilestoneRow(QFrame):
    toggled = Signal(int, bool)

    def __init__(self, r: sqlite3.Row, parent=None):
        super().__init__(parent)
        self.mid = r["id"]
        self.setObjectName("taskRow")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 8, 12, 8)
        h.setSpacing(12)
        self.check = QCheckBox()
        self.check.setAccessibleName(r["title"])
        self.check.setChecked(bool(r["done"]))
        self.check.toggled.connect(lambda on: self.toggled.emit(self.mid, on))
        self.title = QLabel(r["title"])
        self.title.setWordWrap(True)
        self.title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.when = _muted(f"Done {r['done_date']}" if r["done"] and r["done_date"] else "", wrap=False)
        self.when.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        h.addWidget(self.check, 0, Qt.AlignmentFlag.AlignTop)
        h.addWidget(self.title, 1)
        h.addWidget(self.when, 0, Qt.AlignmentFlag.AlignTop)
        self._style()

    def _style(self) -> None:
        done = self.check.isChecked()
        self.title.setStyleSheet(f"color: {theme.TEXT_2 if done else theme.TEXT}; "
                                 f"text-decoration: {'line-through' if done else 'none'};")

    def mousePressEvent(self, e) -> None:
        self.check.toggle()
        super().mousePressEvent(e)


class MilestonesPage(QWidget):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.viewing: int = 0  # the phase on show; 0 until the first refresh shows your own
        root = QHBoxLayout(self)
        root.setContentsMargins(24, 16, 24, 16)
        root.setSpacing(20)

        c, lay = card("Milestones")
        lay.setSpacing(12)
        self.count = _muted(wrap=False)
        card_head(c).addWidget(self.count)
        seg = QHBoxLayout()
        seg.setSpacing(8)
        self.phase_buttons = QButtonGroup(self)
        self.phase_buttons.setExclusive(True)
        for n, (name, _desc) in plan.PHASES.items():
            b = QPushButton(f"{n}  {name}")
            b.setObjectName("segment")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            self.phase_buttons.addButton(b, n)
            seg.addWidget(b)
        seg.addStretch(1)
        self.phase_buttons.idClicked.connect(self._view)
        lay.addLayout(seg)
        about = QHBoxLayout()
        about.setSpacing(12)
        self.phase_desc = _muted()
        about.addWidget(self.phase_desc, 1)
        self.mine = QLabel("Your phase")
        self.mine.setObjectName("badge")
        self.make_mine = QPushButton("Make this my phase")
        self.make_mine.setObjectName("ghost")
        self.make_mine.setToolTip("The coach and your plan follow your phase.")
        self.make_mine.clicked.connect(self._make_mine)
        about.addWidget(self.mine, 0, Qt.AlignmentFlag.AlignTop)
        about.addWidget(self.make_mine, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(about)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(8)
        self.bar.setTextVisible(False)
        lay.addWidget(self.bar)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        self.rows = QVBoxLayout(body)
        self.rows.setContentsMargins(0, 0, 8, 0)
        self.rows.setSpacing(6)
        scroll.setWidget(body)
        lay.addWidget(scroll, 1)
        root.addWidget(c, 3)

        rc, rl = card("Rules for every game")
        rc.setFixedWidth(EDITOR_W)
        rules = QLabel(
            "<p style='margin:0 0 8px 0'>Slow games only for training: 15+10 or longer. Blitz is for fun after the "
            "plan is done.</p>"
            "<p style='margin:0 0 8px 0'>Analyse every slow game: your own notes first, then the engine.</p>"
            "<p style='margin:0 0 4px 0'>" + plan.RITUAL.split("\n")[0] + "</p>"
            + "".join(f"<p style='margin:0 0 4px 12px'>{line}</p>" for line in plan.RITUAL.split("\n")[1:])
            + "<p style='margin:8px 0 0 0'>An over-the-board rating only comes from rated club and tournament games: "
              "join a club and play in a team.</p>")
        rules.setWordWrap(True)
        rl.addWidget(rules)
        rl.addStretch(1)
        root.addWidget(rc)

    def refresh(self) -> None:
        self.viewing = self.viewing if self.viewing in plan.PHASES else self._mine()
        self._fill()

    def _mine(self) -> int:
        try:
            return int(db.get("phase") or 1)
        except ValueError:
            return 1

    def _view(self, n: int) -> None:
        self.viewing = n
        self._fill()

    def _make_mine(self) -> None:
        db.put("phase", str(self.viewing))
        self._fill()
        self.changed.emit()

    def show_mine(self) -> None:
        self.viewing = self._mine()
        self._fill()

    def _fill(self) -> None:
        n = self.viewing
        button = self.phase_buttons.button(n)
        if button is not None:
            button.setChecked(True)
        self.phase_desc.setText(plan.PHASES[n][1])
        mine = n == self._mine()
        self.mine.setVisible(mine)
        self.make_mine.setVisible(not mine)
        _clear(self.rows)
        rows = db.db().execute("SELECT * FROM milestones WHERE phase=? ORDER BY sort", (n,)).fetchall()
        for r in rows:
            row = MilestoneRow(r)
            row.toggled.connect(self._toggle)
            self.rows.addWidget(row)
        self.rows.addStretch(1)
        self._count()

    def _count(self) -> None:
        con = db.db()
        done, total = con.execute("SELECT COALESCE(SUM(done), 0), COUNT(*) FROM milestones WHERE phase=?",
                                  (self.viewing,)).fetchone()
        self.count.setText(f"{done} of {total} done")
        self.bar.setRange(0, max(1, total))
        self.bar.setValue(done)

    def _toggle(self, mid: int, on: bool) -> None:
        con = db.db()
        con.execute("UPDATE milestones SET done=?, done_date=? WHERE id=?",
                    (1 if on else 0, db.today() if on else None, mid))
        con.commit()
        for i in range(self.rows.count()):
            item = self.rows.itemAt(i)
            w = item.widget() if item is not None else None
            if isinstance(w, MilestoneRow) and w.mid == mid:
                w.when.setText(f"Done {db.today()}" if on else "")
                w._style()
        self._count()
        self.changed.emit()


# ---------------------------------------------------------------------------------------------- books
class ResourceItem(Row):
    def __init__(self, r: sqlite3.Row, selected: bool, parent=None):
        super().__init__(r["id"], selected, parent)
        self.setAccessibleName(f"{r['title']}, {r['status']}")
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 8, 12, 8)
        h.setSpacing(10)
        v = QVBoxLayout()
        v.setSpacing(2)
        title = QLabel(r["title"])
        title.setWordWrap(True)
        aside = r["status"] == resources.NOT_FOR_NOW
        title.setStyleSheet(f"font-weight: 600; color: {theme.TEXT_2 if aside else theme.TEXT};")
        v.addWidget(title)
        v.addWidget(_muted(" · ".join(x for x in (r["author"] or "", r["kind"] or "") if x)))
        if r["progress"]:
            v.addWidget(_muted(summary(r["progress"], 140)))
        h.addLayout(v, 1)
        badge = QLabel(r["status"])
        badge.setObjectName(STATUS_BADGE.get(r["status"], "badgeMuted"))
        h.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
        self.finish()


class BooksPage(QWidget):
    changed = Signal()
    undoable = Signal(str, object)
    askCoach = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.selected: int | None = None
        self._items: dict[int, ResourceItem] = {}
        self._loading = False
        root = QHBoxLayout(self)
        root.setContentsMargins(24, 16, 24, 16)
        root.setSpacing(20)

        c, lay = card("Books and courses", "What you own and how far you are. The coach builds your plan on these "
                                           "and leaves out anything set to 'Not for now'.")
        lay.setSpacing(12)
        add = QPushButton("Add")
        add.setObjectName("primary")
        add.clicked.connect(self.add)
        card_head(c).addWidget(add)
        self.empty: QLabel | None = None  # the message in the list while it's empty
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        self.list = QVBoxLayout(body)
        self.list.setContentsMargins(0, 0, 8, 0)
        self.list.setSpacing(6)
        scroll.setWidget(body)
        self._scroll = scroll
        lay.addWidget(scroll, 1)
        foot = QHBoxLayout()
        foot.addStretch(1)
        fit = QPushButton("Ask the coach to fit my plan to these")
        fit.setObjectName("ghost")
        fit.setIcon(icons.icon("coach", theme.TEXT, size=14))
        fit.setToolTip("Opens the coach beside this screen. It proposes plan changes; nothing changes until you "
                       "press Apply.")
        fit.clicked.connect(lambda: self.askCoach.emit(FIT_REQUEST))
        foot.addWidget(fit)
        lay.addLayout(foot)
        root.addWidget(c, 1)

        ec, el = card("Book or course")
        ec.setFixedWidth(EDITOR_W)
        el.setSpacing(10)
        self.ed_empty = _muted("Choose one to change it.")
        el.addWidget(self.ed_empty)
        self.ed_form = QWidget()
        f = QFormLayout(self.ed_form)
        f.setContentsMargins(0, 0, 0, 0)
        f.setVerticalSpacing(10)
        f.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.ed_title = QLineEdit()
        self.ed_author = QLineEdit()
        self.ed_kind = QComboBox()
        self.ed_kind.addItems(resources.KINDS)
        self.ed_status = QComboBox()
        self.ed_status.addItems(resources.STATUSES)
        self.ed_status.setToolTip("'Not for now' keeps it out of your plan.")
        kind_status = QHBoxLayout()
        kind_status.setSpacing(8)
        kind_status.addWidget(self.ed_kind, 1)
        kind_status.addWidget(self.ed_status, 1)
        self.ed_progress = QPlainTextEdit()
        self.ed_progress.setPlaceholderText("e.g. chapter 4, page 87; or what you think of it")
        self.ed_progress.setMinimumHeight(90)
        f.addRow("Title", self.ed_title)
        f.addRow("Author", self.ed_author)
        f.addRow("Kind and status", kind_status)
        f.addRow("Where I am / notes", self.ed_progress)
        el.addWidget(self.ed_form)
        self.ed_delete = QPushButton("Delete")
        self.ed_delete.setObjectName("ghost")
        self.ed_delete.clicked.connect(self.delete)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.ed_delete)
        self.ed_buttons = QWidget()
        self.ed_buttons.setLayout(row)
        row.setContentsMargins(0, 4, 0, 0)
        el.addWidget(self.ed_buttons)
        el.addStretch(1)
        root.addWidget(ec)

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self._save_text)
        for edit in (self.ed_title, self.ed_author):
            edit.textEdited.connect(lambda _t: self._save_timer.start())
            edit.editingFinished.connect(self._flush)
        self.ed_progress.textChanged.connect(lambda: None if self._loading else self._save_timer.start())
        self.ed_kind.currentTextChanged.connect(lambda v: self._set("kind", v))
        self.ed_status.currentTextChanged.connect(lambda v: self._set("status", v))
        self._fill_editor()

    def _row(self, rid: int | None) -> sqlite3.Row | None:
        if rid is None:
            return None
        return db.db().execute("SELECT * FROM resources WHERE id=?", (rid,)).fetchone()

    def refresh(self) -> None:
        if self._row(self.selected) is None:
            self.selected = None
        self._fill_list()
        focus = QApplication.focusWidget()
        if focus is None or not self.ed_form.isAncestorOf(focus):
            self._fill_editor()

    def _fill_list(self) -> None:
        _clear(self.list)
        self._items = {}
        rows = resources.all_rows(db.db())
        for r in rows:
            item = ResourceItem(r, r["id"] == self.selected)
            item.chosen.connect(self.select)
            item.step.connect(self._step)
            self.list.addWidget(item)
            self._items[r["id"]] = item
        self.empty = None
        if not rows:
            self.empty = _muted("Nothing here yet. Add the books, workbooks, courses and software you own.")
            self.list.addWidget(self.empty)
        self.list.addStretch(1)

    def _fill_editor(self) -> None:
        r = self._row(self.selected)
        self.ed_empty.setVisible(r is None)
        self.ed_form.setVisible(r is not None)
        self.ed_buttons.setVisible(r is not None)
        if r is None:
            return
        self._loading = True
        self.ed_title.setText(r["title"])
        self.ed_author.setText(r["author"] or "")
        self.ed_kind.setCurrentText(r["kind"])
        self.ed_status.setCurrentText(r["status"])
        self.ed_progress.setPlainText(r["progress"] or "")
        self._loading = False

    def select(self, rid: int, focus: bool = False) -> None:
        self._flush()
        self.selected = rid
        for i, item in self._items.items():
            item.set_selected(i == rid)
        self._fill_editor()
        item = self._items.get(rid)
        if item is not None:
            self._scroll.ensureWidgetVisible(item, 0, 24)
            if focus:
                item.setFocus()

    def _step(self, rid: int, delta: int) -> None:
        ids = list(self._items)
        i = ids.index(rid) + delta
        if 0 <= i < len(ids):
            self.select(ids[i], focus=True)

    def _update(self, field: str, value: str) -> bool:
        if self.selected is None:
            return False
        try:
            resources.update(db.db(), self.selected, field, value)
        except ValueError as exc:
            QMessageBox.warning(self, "Books and courses", str(exc))
            self._fill_editor()
            return False
        return True

    def _set(self, field: str, value: str) -> None:
        if self._loading or self.selected is None:
            return
        if self._update(field, value):
            self._fill_list()
            self.changed.emit()

    def _flush(self) -> None:
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._save_text()

    def _save_text(self) -> None:
        r = self._row(self.selected)
        if r is None:
            return
        title = " ".join(self.ed_title.text().split()) or r["title"]
        new = {"title": title, "author": self.ed_author.text().strip(), "progress": self.ed_progress.toPlainText().strip()}
        changed = False
        for field, value in new.items():
            if value != (r[field] or ""):
                changed = self._update(field, value) or changed
        if changed:
            self._fill_list()
            self.changed.emit()

    def add(self) -> None:
        self._flush()
        rid = resources.add(db.db(), "New book or course")
        self.selected = rid
        self._fill_list()
        self.select(rid)
        self.ed_title.setFocus()
        self.ed_title.selectAll()
        self.changed.emit()

    def delete(self) -> None:
        self._save_timer.stop()
        if self.selected is None:
            return
        con = db.db()
        saved = db.take_rows(con, "resources", "id=?", (self.selected,))
        resources.delete(con, [self.selected])
        self.selected = None
        self.refresh()
        self.changed.emit()

        def undo() -> None:
            db.put_rows(db.db(), "resources", saved)
            self.selected = saved[0]["id"]
            self.refresh()
            self.changed.emit()
        self.undoable.emit(f"Deleted '{saved[0]['title']}'.", undo)


# ---------------------------------------------------------------------------------------------- the place
class PlanTab(QWidget):
    dataChanged = Signal()
    askCoach = Signal(str)
    undoable = Signal(str, object)  # toast text, a function that takes the action back

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.week = WeekPage()
        self.milestones = MilestonesPage()
        self.books = BooksPage()
        self.scope = ScopePage()
        for page, name in ((self.week, "Week"), (self.milestones, "Milestones"), (self.books, "Books and courses"),
                           (self.scope, "Games that count")):
            self.tabs.addTab(page, name)
            page.changed.connect(self.dataChanged.emit)
        self.week.undoable.connect(self.undoable.emit)
        self.books.undoable.connect(self.undoable.emit)
        self.books.askCoach.connect(self.askCoach.emit)
        self.tabs.currentChanged.connect(lambda _i: self.refresh())
        lay.addWidget(self.tabs)

    def refresh(self) -> None:
        page = self.tabs.currentWidget()
        if isinstance(page, WeekPage | MilestonesPage | BooksPage | ScopePage):
            page.refresh()

    def show_page(self, page: QWidget) -> None:
        self.tabs.setCurrentWidget(page)
        if page is self.milestones:
            self.milestones.show_mine()
