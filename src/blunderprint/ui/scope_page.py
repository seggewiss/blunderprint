"""Plan › Games that count: which of your games Progress, the focus, the drill and the coach learn from.

Sources (of the ones on in Settings), clocks (online games; over-the-board games count with any clock) and the first
day that counts. Changes apply at once; the panel on the right shows what counts now and what doesn't, and why.
"""
from __future__ import annotations

import datetime as dt
from collections import Counter

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDateEdit,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import db, scope
from . import theme
from .charts import card

GROUPS = (("bullet", "Bullet"), ("blitz", "Blitz"), ("rapid", "Rapid"), ("classical", "Classical"),
          ("daily", "Daily"), ("", "Other"))


def _clear(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item is None:
            break
        w, sub = item.widget(), item.layout()
        if w is not None:
            w.hide()
            w.deleteLater()
        elif sub is not None:
            _clear(sub)


def _muted(text: str = "", wrap: bool = True) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("muted")
    lab.setWordWrap(wrap)
    return lab


def _heading(text: str, extra: str = "") -> QLabel:
    lab = QLabel(f"{text}<span style='font-weight:400; font-size:13px; color:{theme.TEXT_2}'>{extra}</span>")
    lab.setStyleSheet("font-size: 15px; font-weight: 650;")
    return lab


class SourceBox(QFrame):
    """A source in 'From': ticked or not, how many games; dashed and off when it's off in Settings."""
    toggled = Signal(str, bool)
    openSettings = Signal()

    def __init__(self, origin: str, parent=None):
        super().__init__(parent)
        self.origin = origin
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)
        self.check = QCheckBox()
        self.check.clicked.connect(lambda on: self.toggled.emit(self.origin, on))
        lay.addWidget(self.check, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(2)
        self.title = QLabel(scope.ORIGIN_NAMES[origin])
        self.sub = _muted()
        self.sub.setTextFormat(Qt.TextFormat.RichText)
        self.sub.linkActivated.connect(lambda _h: self.openSettings.emit())
        col.addWidget(self.title)
        col.addWidget(self.sub)
        lay.addLayout(col, 1)

    def show_state(self, used: bool, ticked: bool, games: int) -> None:
        self.check.setEnabled(used)
        self.check.setChecked(used and ticked)
        self.check.setAccessibleName(scope.ORIGIN_NAMES[self.origin])
        plural = "s" if games != 1 else ""
        if used:
            self.sub.setText(f"{games} game{plural}" + (" · any clock" if self.origin == "otb" else ""))
        else:
            self.sub.setText(f"Off in <a href='settings' style='color:{theme.ACCENT_TEXT}'>Settings</a>"
                             + (f" · {games} game{plural} hidden" if games else ""))
        self.title.setStyleSheet("font-size: 15px; font-weight: 600;" + ("" if used else f" color: {theme.TEXT_2};"))
        self.setStyleSheet(
            f"SourceBox {{ background: {theme.SURFACE_2}; border: 1px solid {theme.BORDER}; border-radius: 8px; }}"
            if used else
            f"SourceBox {{ background: {theme.SURFACE}; border: 1px dashed {theme.BORDER_STRONG}; border-radius: 8px; }}")


class ScopePage(QWidget):
    changed = Signal()
    openSettings = Signal()
    analyseRequested = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._loading = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        row = QHBoxLayout(body)
        row.setContentsMargins(24, 16, 24, 16)
        row.setSpacing(20)

        # ------------------------------------------------ the choice
        c, l = card("Games that count", "Progress, this week's focus, the drill, milestones and the coach look only "
                                        "at these games. The others stay in the Games list, dimmed.")
        l.setSpacing(10)
        l.addSpacing(8)
        l.addWidget(_heading("From"))
        self.boxes = {o: SourceBox(o) for o in scope.ORIGINS}
        self.box_row = QHBoxLayout()
        self.box_row.setSpacing(10)
        for b in self.boxes.values():
            b.toggled.connect(self._origin_toggled)
            b.openSettings.connect(self.openSettings.emit)
        l.addLayout(self.box_row)

        l.addSpacing(12)
        l.addWidget(_heading("Clock", " · online games"))
        radios = QHBoxLayout()
        radios.setSpacing(24)
        self.any_clock = QRadioButton("Any clock")
        self.only_clocks = QRadioButton("Only the clocks I tick")
        self._clock_group = QButtonGroup(self)
        for b in (self.any_clock, self.only_clocks):
            self._clock_group.addButton(b)
            radios.addWidget(b)
        radios.addStretch(1)
        self.any_clock.toggled.connect(self._clock_mode)
        l.addLayout(radios)
        self.chips = QGridLayout()
        self.chips.setHorizontalSpacing(8)
        self.chips.setVerticalSpacing(8)
        self.chips.setColumnMinimumWidth(0, 96)
        l.addLayout(self.chips)
        l.addWidget(_muted("These are the clocks you've played, with the number of games. A clock you play for the "
                           "first time counts once you tick it here."))

        l.addSpacing(12)
        l.addWidget(_heading("Played"))
        dates = QHBoxLayout()
        dates.setSpacing(24)
        self.any_date = QRadioButton("Any date")
        self.from_date = QRadioButton("From")
        self._date_group = QButtonGroup(self)
        for b in (self.any_date, self.from_date):
            self._date_group.addButton(b)
            dates.addWidget(b)
        self.since = QDateEdit()
        self.since.setCalendarPopup(True)
        self.since.setDisplayFormat("d MMM yyyy")
        self.since.setFixedWidth(140)
        self.since.setAccessibleName("First day that counts")
        dates.addWidget(self.since)
        dates.addStretch(1)
        self.from_date.toggled.connect(self._date_mode)
        self.since.dateChanged.connect(self._date_changed)
        l.addLayout(dates)
        l.addStretch(1)
        row.addWidget(c, 1)

        # ------------------------------------------------ what counts now
        c, l = card()
        c.setFixedWidth(400)
        l.setSpacing(14)
        top = QHBoxLayout()
        self.big = QLabel()
        self.big.setStyleSheet("font-size: 44px; font-weight: 700;")
        self.big_word = QLabel()
        self.big_word.setStyleSheet("font-size: 16px;")
        self.of = _muted(wrap=False)
        top.addWidget(self.big, 0, Qt.AlignmentFlag.AlignBaseline)
        top.addWidget(self.big_word, 0, Qt.AlignmentFlag.AlignBaseline)
        top.addStretch(1)
        top.addWidget(self.of, 0, Qt.AlignmentFlag.AlignBaseline)
        l.addLayout(top)
        self.none_warning = QLabel("No game counts. Progress and the focus would be empty, and every drill card "
                                   "would pause.")
        self.none_warning.setWordWrap(True)
        self.none_warning.setStyleSheet(f"color: {theme.WARNING};")
        l.addWidget(self.none_warning)
        self.counting = QVBoxLayout()
        self.counting.setSpacing(0)
        l.addLayout(self.counting)
        self.others = QVBoxLayout()
        self.others.setSpacing(0)
        l.addLayout(self.others)
        drill = QFrame()
        drill.setStyleSheet(f"QFrame {{ background: {theme.SURFACE_2}; border-radius: 8px; }}")
        dl = QVBoxLayout(drill)
        dl.setContentsMargins(14, 12, 14, 12)
        dl.setSpacing(6)
        self.drill_line = QLabel()
        self.drill_line.setWordWrap(True)
        self.paused_line = _muted()
        dl.addWidget(self.drill_line)
        dl.addWidget(self.paused_line)
        l.addWidget(drill)
        pending = QHBoxLayout()
        self.pending = _muted()
        self.analyse = QPushButton("Analyse them")
        self.analyse.setObjectName("flat")
        self.analyse.clicked.connect(self._analyse_pending)
        pending.addWidget(self.pending, 1)
        pending.addWidget(self.analyse, 0, Qt.AlignmentFlag.AlignTop)
        l.addLayout(pending)
        l.addWidget(_muted("Changes apply as you make them. New games that count are analysed after a sync; others "
                           "only when you ask."))
        l.addStretch(1)
        row.addWidget(c, 0)

    # ------------------------------------------------------------------ show
    def refresh(self) -> None:
        con = db.db()
        sc = scope.Scope.load(con)
        self._loading = True
        try:
            self._show_sources(con, sc)
            self._show_clocks(con, sc)
            self.any_date.setChecked(sc.since is None)
            self.from_date.setChecked(sc.since is not None)
            first = dt.date.fromisoformat(sc.since) if sc.since else dt.date.today().replace(day=1)
            self.since.setDate(QDate(first.year, first.month, first.day))
            self.since.setEnabled(sc.since is not None)
        finally:
            self._loading = False
        self._show_counts(con, sc)

    def _show_sources(self, con, sc: scope.Scope) -> None:
        while self.box_row.count():
            self.box_row.takeAt(0)
        for origin in sorted(scope.ORIGINS, key=lambda o: (not sc.use[o], scope.ORIGINS.index(o))):
            games = scope.origin_numbers(con, origin)[0]
            self.boxes[origin].show_state(sc.use[origin], origin in sc.origins, games)
            self.box_row.addWidget(self.boxes[origin], 1)

    def _show_clocks(self, con, sc: scope.Scope) -> None:
        any_clock = sc.clocks is None
        self.any_clock.setChecked(any_clock)
        self.only_clocks.setChecked(not any_clock)
        _clear(self.chips)
        clocks = scope.played_clocks(con, sc)
        ticked = sc.clocks if sc.clocks is not None else set()
        r = 0
        for key, label in GROUPS:
            mine = [c for c in clocks if (c[1] or "") == key]
            if not mine:
                continue
            name = _muted(label, wrap=False)
            self.chips.addWidget(name, r, 0)
            line = QHBoxLayout()
            line.setSpacing(8)
            for clock, _cls, n in mine:
                on = any_clock or clock in ticked
                chip = QPushButton(f"{'✓ ' if on else ''}{clock}   {n}")
                chip.setObjectName("segment")
                chip.setCheckable(True)
                chip.setChecked(on)
                chip.setEnabled(not any_clock)
                chip.setToolTip(f"{n} game{'s' if n != 1 else ''} at {clock}")
                chip.setAccessibleName(f"{clock}, {n} games")
                chip.clicked.connect(lambda checked, c=clock: self._clock_toggled(c, checked))
                line.addWidget(chip)
            line.addStretch(1)
            self.chips.addLayout(line, r, 1)
            r += 1
        if not clocks:
            self.chips.addWidget(_muted("No online games yet."), 0, 0, 1, 2)
        self.chips.setColumnStretch(1, 1)

    def _row(self, layout: QVBoxLayout, label: str, n, muted: bool) -> None:
        w = QFrame()
        w.setStyleSheet(f"QFrame {{ border-top: 1px solid {theme.BORDER}; }} QLabel {{ border: none; }}")
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 6, 0, 6)
        a, b = QLabel(label), QLabel(str(n))
        if muted:
            a.setObjectName("muted")
            b.setObjectName("muted")
        h.addWidget(a, 1)
        h.addWidget(b)
        layout.addWidget(w)

    def _show_counts(self, con, sc: scope.Scope) -> None:
        rows = con.execute("SELECT id, origin, clock, date, excluded, user_color, analyzed FROM games").fetchall()
        counting: Counter = Counter()
        others: Counter = Counter()
        pending = 0
        for g in rows:
            kind = sc.kind(g)
            origin = g["origin"] or "otb"
            if kind is None:
                label = scope.ORIGIN_NAMES[origin]
                if origin != "otb" and sc.clocks is None:
                    label += " · any clock"
                elif origin != "otb":
                    label += f" {g['clock']}"
                counting[label] += 1
                pending += not g["analyzed"]
            else:
                others[sc.not_counting_label(kind, origin)] += 1
        total = sum(counting.values())
        self.big.setText(str(total))
        self.big_word.setText(f"game{'s' if total != 1 else ''} count")
        self.of.setText(f"of {len(rows)}")
        self.none_warning.setVisible(total == 0)
        _clear(self.counting)
        _clear(self.others)
        head = QLabel("Counting")
        head.setStyleSheet(f"font-size: 13px; font-weight: 650; color: {theme.GOOD_TEXT}; padding-bottom: 2px;")
        self.counting.addWidget(head)
        for label, n in sorted(counting.items(), key=lambda kv: -kv[1]) or [("Nothing", 0)]:
            self._row(self.counting, label, n, False)
        if others:
            head = QLabel("Not counting")
            head.setStyleSheet(f"font-size: 13px; font-weight: 650; color: {theme.TEXT_2}; padding-bottom: 2px;")
            self.others.addWidget(head)
            for label, n in sorted(others.items(), key=lambda kv: -kv[1]):
                self._row(self.others, label, n, True)
        cards, paused = scope.drill_split(con)
        self.drill_line.setText(f"<b>Drill:</b> {cards} card{'s' if cards != 1 else ''} from games that count.")
        self.paused_line.setText(f"{paused} card{'s' if paused != 1 else ''} from other games "
                                 f"{'are' if paused != 1 else 'is'} paused, not deleted. They come back if their game "
                                 "counts again." if paused else "No card is paused.")
        self.pending.setText(f"{pending} game{'s' if pending != 1 else ''} that count{'s' if pending == 1 else ''} "
                             f"{'aren' if pending != 1 else 'isn'}'t analysed yet." if pending else "")
        self.pending.setVisible(bool(pending))
        self.analyse.setVisible(bool(pending))

    # ------------------------------------------------------------------ change
    def _apply(self, change) -> None:
        if self._loading:
            return
        con = db.db()
        sc = scope.Scope.load(con)
        change(sc)
        sc.save(con)
        self.refresh()
        self.changed.emit()

    def _origin_toggled(self, origin: str, on: bool) -> None:
        def change(sc: scope.Scope) -> None:
            if on:
                sc.origins.add(origin)
            else:
                sc.origins.discard(origin)
        self._apply(change)

    def _clock_mode(self, any_clock: bool) -> None:
        if self._loading:
            return

        def change(sc: scope.Scope) -> None:
            if any_clock:
                if sc.clocks is not None:
                    sc.picked = set(sc.clocks)
                sc.clocks = None
            else:  # the clocks ticked last time; the first time, all of them, so nothing changes until you untick
                sc.clocks = set(sc.picked) or {c for c, _cls, n in scope.played_clocks(db.db(), sc) if n}
        self._apply(change)

    def _clock_toggled(self, clock: str, on: bool) -> None:
        def change(sc: scope.Scope) -> None:
            clocks = set(sc.clocks or ())
            if on:
                clocks.add(clock)
            else:
                clocks.discard(clock)
            sc.clocks = clocks
        self._apply(change)

    def _date_mode(self, from_date: bool) -> None:
        if self._loading:
            return
        self.since.setEnabled(from_date)
        day = self.since.date().toString("yyyy-MM-dd")
        self._apply(lambda sc: setattr(sc, "since", day if from_date else None))

    def _date_changed(self, d: QDate) -> None:
        if self._loading or not self.from_date.isChecked():
            return
        self._apply(lambda sc: setattr(sc, "since", d.toString("yyyy-MM-dd")))

    def _analyse_pending(self) -> None:
        con = db.db()
        cond, params = scope.where(con)
        ids = [r[0] for r in con.execute(f"SELECT g.id FROM games g WHERE g.analyzed=0 AND {cond} "
                                         "ORDER BY g.date DESC", params)]
        if ids:
            self.analyseRequested.emit(ids)
