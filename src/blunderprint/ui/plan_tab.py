"""Plan: the editable weekly schedule plus phase milestones."""
from __future__ import annotations

import datetime as dt

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import db, plan
from .charts import card


class PlanTab(QWidget):
    dataChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QHBoxLayout(self)
        root.setContentsMargins(24, 16, 24, 16)
        root.setSpacing(16)

        c, l = card("Weekly plan", "What you do each day and for how long. Edit any cell; changes save immediately.")
        self.total = QLabel()
        self.total.setObjectName("muted")
        c.head.addWidget(self.total)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Day", "Area", "Minutes", "Task", "What exactly"])
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setWordWrap(True)
        self.table.setAlternatingRowColors(True)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.itemChanged.connect(self._item_changed)
        l.addWidget(self.table, 1)
        buttons = QHBoxLayout()
        add = QPushButton("Add task")
        add.clicked.connect(self._add)
        rem = QPushButton("Delete selected")
        rem.clicked.connect(self._delete)
        reset = QPushButton("Reset to recommended plan")
        reset.clicked.connect(self._reset)
        for b in (add, rem):
            buttons.addWidget(b)
        buttons.addStretch(1)
        buttons.addWidget(reset)
        l.addLayout(buttons)
        root.addWidget(c, 3)

        right = QVBoxLayout()
        right.setSpacing(16)
        pc, pl = card("Phase and milestones")
        self.phase = QComboBox()
        for n, (name, _d) in plan.PHASES.items():
            self.phase.addItem(f"Phase {n}: {name}", n)
        self.phase.currentIndexChanged.connect(self._phase_changed)
        pl.addWidget(self.phase)
        self.phase_desc = QLabel()
        self.phase_desc.setObjectName("muted")
        self.phase_desc.setWordWrap(True)
        pl.addWidget(self.phase_desc)
        self.milestones = QVBoxLayout()
        self.milestones.setSpacing(6)
        pl.addLayout(self.milestones)
        self.ms_count = QLabel()
        self.ms_count.setObjectName("muted")
        pl.addWidget(self.ms_count)
        right.addWidget(pc)

        rc, rl = card("Rules for every game")
        rules = QLabel(
            "• Slow games only for training: 15+10 or longer. Blitz is for fun after the plan is done.<br>"
            "• Analyse every slow game, your own notes first, then the engine.<br>"
            "• " + plan.RITUAL.replace("\n", "<br>&nbsp;&nbsp;") + "<br>"
            "• An over-the-board rating only comes from rated club and tournament games: join a club and play in a team.")
        rules.setWordWrap(True)
        rl.addWidget(rules)
        right.addWidget(rc)
        right.addStretch(1)
        root.addLayout(right, 2)
        self._loading = False

    # ------------------------------------------------------------------ weekly plan
    def refresh(self) -> None:
        con = db.db()
        self._loading = True
        rows = con.execute("SELECT * FROM plan_tasks ORDER BY weekday, sort, id").fetchall()
        self.table.setRowCount(len(rows))
        today = dt.date.today().weekday()
        for i, r in enumerate(rows):
            day = QComboBox()
            day.addItems(plan.WEEKDAYS)
            day.setCurrentIndex(r["weekday"])
            day.currentIndexChanged.connect(lambda v, tid=r["id"]: self._update(tid, "weekday", v))
            self.table.setCellWidget(i, 0, day)
            area = QComboBox()
            area.addItems(plan.AREAS)
            area.setCurrentText(r["area"])
            area.currentTextChanged.connect(lambda v, tid=r["id"]: self._update(tid, "area", v))
            self.table.setCellWidget(i, 1, area)
            mins = QSpinBox()
            mins.setRange(1, 600)
            mins.setValue(r["minutes"])
            mins.setSuffix(" min")
            mins.valueChanged.connect(lambda v, tid=r["id"]: self._update(tid, "minutes", v))
            self.table.setCellWidget(i, 2, mins)
            title = QTableWidgetItem(r["title"])
            title.setData(Qt.UserRole, (r["id"], "title"))
            detail = QTableWidgetItem(r["detail"] or "")
            detail.setData(Qt.UserRole, (r["id"], "detail"))
            detail.setToolTip(r["detail"] or "")
            if r["weekday"] == today:
                f = title.font()
                f.setBold(True)
                title.setFont(f)
            self.table.setItem(i, 3, title)
            self.table.setItem(i, 4, detail)
        self.table.resizeRowsToContents()
        self._loading = False
        self._update_total()

        phase_no = int(db.get("phase") or 1)
        self.phase.blockSignals(True)
        self.phase.setCurrentIndex(max(0, self.phase.findData(phase_no)))
        self.phase.blockSignals(False)
        self._fill_milestones()

    def _update_total(self) -> None:
        con = db.db()
        total = con.execute("SELECT COALESCE(SUM(minutes),0) FROM plan_tasks").fetchone()[0]
        per_day = {r[0]: r[1] for r in con.execute("SELECT weekday, SUM(minutes) FROM plan_tasks GROUP BY weekday")}
        days = " · ".join(f"{plan.WEEKDAYS[d][:2]} {per_day.get(d, 0)}" for d in range(7))
        self.total.setText(f"{total} min/week ({total / 60:.1f} h): {days}")

    def _update(self, task_id: int, column: str, value) -> None:
        if self._loading:
            return
        con = db.db()
        con.execute(f"UPDATE plan_tasks SET {column}=? WHERE id=?", (value, task_id))
        con.commit()
        self._update_total()
        self.dataChanged.emit()

    def _item_changed(self, item: QTableWidgetItem) -> None:
        if self._loading:
            return
        data = item.data(Qt.UserRole)
        if data:
            self._update(data[0], data[1], item.text())

    def _add(self) -> None:
        con = db.db()
        day = dt.date.today().weekday()
        sort = con.execute("SELECT COALESCE(MAX(sort),0)+1 FROM plan_tasks WHERE weekday=?", (day,)).fetchone()[0]
        con.execute("INSERT INTO plan_tasks(weekday, sort, area, minutes, title, detail) VALUES (?,?,?,?,?,?)",
                    (day, sort, "Puzzles", 15, "New task", "Describe exactly what to do"))
        con.commit()
        self.refresh()
        self.table.scrollToBottom()
        self.dataChanged.emit()

    def _delete(self) -> None:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        ids = [self.table.item(r, 3).data(Qt.UserRole)[0] for r in rows if self.table.item(r, 3)]
        if not ids:
            return
        con = db.db()
        con.executemany("DELETE FROM plan_tasks WHERE id=?", [(i,) for i in ids])
        con.commit()
        self.refresh()
        self.dataChanged.emit()

    def _reset(self) -> None:
        if QMessageBox.question(self, "Reset plan", "Replace your weekly plan with the recommended one? "
                                "Your training log stays.") == QMessageBox.Yes:
            db.reset_plan(db.db())
            self.refresh()
            self.dataChanged.emit()

    # ------------------------------------------------------------------ milestones
    def _phase_changed(self) -> None:
        db.put("phase", str(self.phase.currentData()))
        self._fill_milestones()
        self.dataChanged.emit()

    def _fill_milestones(self) -> None:
        n = self.phase.currentData() or 1
        self.phase_desc.setText(plan.PHASES[n][1])
        while self.milestones.count():
            item = self.milestones.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        rows = db.db().execute("SELECT * FROM milestones WHERE phase=? ORDER BY sort", (n,)).fetchall()
        for r in rows:
            cb = QCheckBox(r["title"] + (f"  ({r['done_date']})" if r["done"] and r["done_date"] else ""))
            cb.setChecked(bool(r["done"]))
            cb.toggled.connect(lambda checked, mid=r["id"]: self._toggle_ms(mid, checked))
            self.milestones.addWidget(cb)
        done = sum(1 for r in rows if r["done"])
        self.ms_count.setText(f"{done} of {len(rows)} done")

    def _toggle_ms(self, mid: int, checked: bool) -> None:
        con = db.db()
        con.execute("UPDATE milestones SET done=?, done_date=? WHERE id=?",
                    (1 if checked else 0, db.today() if checked else None, mid))
        con.commit()
        self._fill_milestones()
