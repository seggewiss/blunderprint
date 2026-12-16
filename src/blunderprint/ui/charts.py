"""Small QPainter charts: line, horizontal bar, column, evaluation graph, stat tile.

Mark specs: 2px lines, >=8px end dots with a 2px surface ring, bars <=24px with a 4px
rounded data end and a square baseline, hairline solid gridlines, dashed reference line
in the secondary ink. Every chart has a hover tooltip. Text never wears a series colour.
"""
from __future__ import annotations

import itertools
import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from . import theme

AXIS_FONT = QFont("Segoe UI", 8)
LABEL_FONT = QFont("Segoe UI", 9)


def nice_ticks(lo: float, hi: float, count: int = 4) -> list[float]:
    if hi <= lo:
        hi = lo + 1
    raw = (hi - lo) / count
    mag = 10 ** math.floor(math.log10(raw))
    step = min((m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw), default=raw)
    ticks = [math.floor(lo / step) * step]
    while ticks[-1] < hi - 1e-9:  # the last tick always covers the top value
        ticks.append(round(ticks[-1] + step, 6))
    return ticks


def fmt_num(v: float) -> str:
    if abs(v) >= 10000:
        return f"{v / 1000:.0f}K"
    if abs(v - round(v)) < 1e-6:
        return f"{round(v):,}"
    return f"{v:.1f}"


def draw_tooltip(p: QPainter, widget: QWidget, anchor: QPointF, lines: list[tuple[str, str | None]]) -> None:
    """lines: (text, swatch colour or None). Bold first line."""
    if not lines:
        return
    fm = QFontMetrics(LABEL_FONT)
    w = max(fm.horizontalAdvance(t) + (16 if c else 0) for t, c in lines) + 20
    h = len(lines) * (fm.height() + 2) + 12
    x = anchor.x() + 14
    y = anchor.y() - h / 2
    if x + w > widget.width() - 4:
        x = anchor.x() - 14 - w
    y = max(4, min(y, widget.height() - h - 4))
    rect = QRectF(x, y, w, h)
    p.setPen(QPen(QColor("#3a3a3a"), 1))
    p.setBrush(QColor("#262626"))
    p.drawRoundedRect(rect, 6, 6)
    ty = y + 6
    for i, (text, colour) in enumerate(lines):
        tx = x + 10
        if colour:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(colour))
            p.drawRoundedRect(QRectF(tx, ty + fm.height() / 2 - 4, 8, 8), 2, 2)
            tx += 16
        f = QFont(LABEL_FONT)
        f.setBold(i == 0)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT if i == 0 else theme.TEXT_2 if not colour else theme.TEXT))
        p.drawText(QPointF(tx, ty + fm.ascent()), text)
        ty += fm.height() + 2


def end_dot(p: QPainter, pt: QPointF, colour: str, r: float = 4) -> None:
    p.setPen(QPen(QColor(theme.SURFACE), 2))
    p.setBrush(QColor(colour))
    p.drawEllipse(pt, r + 1, r + 1)


class _Base(QWidget):
    def __init__(self, parent=None, min_height: int = 200):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumHeight(min_height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._mouse: QPointF | None = None
        self.empty_text = "No data yet"

    def mouseMoveEvent(self, e):
        self._mouse = e.position()
        self.update()

    def leaveEvent(self, _e):
        self._mouse = None
        self.update()

    def _empty(self, p: QPainter) -> None:
        p.setPen(QColor(theme.TEXT_2))
        p.setFont(LABEL_FONT)
        p.drawText(self.rect(), Qt.AlignCenter, self.empty_text)


# ---------------------------------------------------------------------- line chart

class LineChart(_Base):
    """series: [{"name", "color", "points": [(x, y, x_label)]}]"""

    def __init__(self, parent=None, y_min=None, y_max=None, y_fmt=fmt_num, min_height=220, y_suffix=""):
        super().__init__(parent, min_height)
        self.series: list[dict] = []
        self.y_min, self.y_max, self.y_fmt, self.y_suffix = y_min, y_max, y_fmt, y_suffix
        self.reference: tuple[float, str] | None = None

    def set_data(self, series: list[dict], reference: tuple[float, str] | None = None) -> None:
        self.series = [s for s in series if s["points"]]
        self.reference = reference
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.series:
            self._empty(p)
            return
        xs = [pt[0] for s in self.series for pt in s["points"]]
        ys = [pt[1] for s in self.series for pt in s["points"]]
        if self.reference:
            ys.append(self.reference[0])
        lo = self.y_min if self.y_min is not None else min(ys)
        hi = self.y_max if self.y_max is not None else max(ys)
        if self.y_min is None:
            pad = (hi - lo) * 0.1 or 1
            lo -= pad
            hi += pad
        ticks = nice_ticks(lo, hi)
        lo, hi = min(ticks[0], lo), max(ticks[-1], hi)
        if self.y_min is not None:
            lo = self.y_min
        if self.y_max is not None:
            hi = self.y_max
            ticks = [t for t in ticks if t <= hi]
        fm = QFontMetrics(AXIS_FONT)
        left = max(fm.horizontalAdvance(self.y_fmt(t) + self.y_suffix) for t in ticks) + 12
        legend_h = 24 if len(self.series) >= 2 else 6
        lf = QFontMetrics(LABEL_FONT)
        right = 16
        if len(self.series) <= 4:  # room for the direct value labels after the line ends
            right = max(lf.horizontalAdvance(self.y_fmt(s["points"][-1][1]) + self.y_suffix) for s in self.series) + 18
        plot = QRectF(left, legend_h + 6, self.width() - left - right, self.height() - legend_h - 6 - 26)
        x_lo, x_hi = min(xs), max(xs)
        if x_hi == x_lo:
            x_lo, x_hi = x_lo - 1, x_hi + 1

        def X(x):
            return plot.left() + (x - x_lo) / (x_hi - x_lo) * plot.width()

        def Y(y):
            return plot.bottom() - (y - lo) / (hi - lo) * plot.height()

        # grid + y ticks
        p.setFont(AXIS_FONT)
        for t in ticks:
            if t < lo - 1e-9 or t > hi + 1e-9:
                continue
            y = Y(t)
            p.setPen(QPen(QColor(theme.GRID), 1))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor(theme.TEXT_2))
            p.drawText(QRectF(0, y - 8, left - 8, 16), Qt.AlignRight | Qt.AlignVCenter, self.y_fmt(t) + self.y_suffix)
        p.setPen(QPen(QColor(theme.AXIS), 1))
        p.drawLine(QPointF(plot.left(), plot.bottom()), QPointF(plot.right(), plot.bottom()))

        # x labels: first, last and up to 3 between, from the first series that has labels
        all_pts = sorted({(pt[0], pt[2]) for s in self.series for pt in s["points"]})
        if all_pts:
            n = min(5, len(all_pts))
            idx = sorted({round(i * (len(all_pts) - 1) / max(1, n - 1)) for i in range(n)})
            p.setPen(QColor(theme.TEXT_2))
            last_right = -1e9
            for i in idx:
                x, label = all_pts[i]
                w = fm.horizontalAdvance(label)
                lx = min(max(X(x) - w / 2, plot.left() - 4), plot.right() - w + 8)
                if lx < last_right + 8:
                    continue
                p.drawText(QPointF(lx, plot.bottom() + 16), label)
                last_right = lx + w

        # reference line
        if self.reference:
            y = Y(self.reference[0])
            pen = QPen(QColor(theme.TEXT_2), 1.5, Qt.CustomDashLine)
            pen.setDashPattern([4, 2.7])
            p.setPen(pen)
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor(theme.TEXT_2))
            p.drawText(QRectF(plot.left(), y - 18, plot.width(), 16), Qt.AlignRight | Qt.AlignVCenter, self.reference[1])

        # lines
        for s in self.series:
            pts = [QPointF(X(x), Y(y)) for x, y, _ in s["points"]]
            pen = QPen(QColor(s["color"]), 2)
            pen.setJoinStyle(Qt.RoundJoin)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            if len(pts) > 1:
                path = QPainterPath(pts[0])
                for pt in pts[1:]:
                    path.lineTo(pt)
                p.drawPath(path)
            end_dot(p, pts[-1], s["color"])

        # direct end labels when ends are well apart (legend carries identity otherwise)
        ends = sorted(((Y(s["points"][-1][1]), s) for s in self.series), key=lambda t: t[0])
        apart = all(b[0] - a[0] > 16 for a, b in itertools.pairwise(ends))
        if apart and len(self.series) <= 4:
            p.setFont(LABEL_FONT)
            for y, s in ends:
                text = self.y_fmt(s["points"][-1][1]) + self.y_suffix
                x = X(s["points"][-1][0])
                w = lf.horizontalAdvance(text)
                p.setPen(QColor(theme.TEXT))
                tx = x - w - 10 if x + w + 12 > self.width() else x + 9
                p.drawText(QPointF(tx, y + lf.ascent() / 2 - 1), text)

        # legend
        if len(self.series) >= 2:
            p.setFont(LABEL_FONT)
            lx = plot.left()
            for s in self.series:
                key = QPen(QColor(s["color"]), 2)
                key.setCapStyle(Qt.RoundCap)
                p.setPen(key)
                p.drawLine(QPointF(lx, 12), QPointF(lx + 14, 12))
                p.setPen(QColor(theme.TEXT_2))
                p.drawText(QPointF(lx + 20, 16), s["name"])
                lx += 20 + QFontMetrics(LABEL_FONT).horizontalAdvance(s["name"]) + 18

        # hover: crosshair + tooltip with the nearest point of every series
        if self._mouse and plot.adjusted(-8, -8, 8, 8).contains(self._mouse):
            mx = self._mouse.x()
            hits = []
            for s in self.series:
                best = min(s["points"], key=lambda pt: abs(X(pt[0]) - mx))
                if abs(X(best[0]) - mx) < 40:
                    hits.append((s, best))
            if hits:
                cx = X(min(hits, key=lambda h: abs(X(h[1][0]) - mx))[1][0])
                p.setPen(QPen(QColor("#5a5a5a"), 1))
                p.drawLine(QPointF(cx, plot.top()), QPointF(cx, plot.bottom()))
                for s, pt in hits:
                    end_dot(p, QPointF(X(pt[0]), Y(pt[1])), s["color"])
                lines = [(hits[0][1][2], None)]
                for s, pt in hits:
                    label = pt[3] if len(pt) > 3 else self.y_fmt(pt[1]) + self.y_suffix
                    lines.append((f"{s['name']}: {label}", s["color"]))
                draw_tooltip(p, self, QPointF(cx, self._mouse.y()), lines)


# ---------------------------------------------------------------------- horizontal bars

class HBarChart(_Base):
    """rows: [(label, value, tooltip_text)] - one series, so one colour and no legend."""

    ROW = 30
    BAR = 18

    def __init__(self, parent=None, color=theme.SERIES[0], value_fmt=fmt_num):
        super().__init__(parent, 60)
        self.rows: list[tuple] = []
        self.color, self.value_fmt = color, value_fmt

    def set_data(self, rows: list[tuple]) -> None:
        self.rows = rows
        self.setMinimumHeight(max(60, len(rows) * self.ROW + 10))
        self.updateGeometry()
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.rows or max(r[1] for r in self.rows) <= 0:
            self._empty(p)
            return
        fm = QFontMetrics(LABEL_FONT)
        label_w = min(190, max(fm.horizontalAdvance(r[0]) for r in self.rows) + 16)
        value_w = max(fm.horizontalAdvance(self.value_fmt(r[1])) for r in self.rows) + 14
        x0 = label_w
        span = self.width() - x0 - value_w - 8
        vmax = max(r[1] for r in self.rows)
        hover = None
        if self._mouse:
            i = int((self._mouse.y() - 4) // self.ROW)
            if 0 <= i < len(self.rows):
                hover = i
        p.setFont(LABEL_FONT)
        for i, (label, value, *_rest) in enumerate(self.rows):
            top = 4 + i * self.ROW
            if hover == i:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(theme.SURFACE_2))
                p.drawRoundedRect(QRectF(0, top, self.width(), self.ROW), 4, 4)
            p.setPen(QColor(theme.TEXT_2))
            p.drawText(QRectF(0, top, label_w - 10, self.ROW), Qt.AlignRight | Qt.AlignVCenter,
                       fm.elidedText(label, Qt.ElideRight, label_w - 12))
            w = span * value / vmax if vmax else 0
            if w > 0:
                y = top + (self.ROW - self.BAR) / 2
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(self.color))
                p.drawRoundedRect(QRectF(x0, y, max(w, 4), self.BAR), 4, 4)
                p.drawRect(QRectF(x0, y, min(4, w), self.BAR))  # square at the baseline
            p.setPen(QColor(theme.TEXT))
            p.drawText(QRectF(x0 + w + 6, top, value_w + 20, self.ROW), Qt.AlignLeft | Qt.AlignVCenter,
                       self.value_fmt(value))
        p.setPen(QPen(QColor(theme.AXIS), 1))
        p.drawLine(QPointF(x0, 4), QPointF(x0, 4 + len(self.rows) * self.ROW))
        if hover is not None and len(self.rows[hover]) > 2 and self.rows[hover][2]:
            draw_tooltip(p, self, self._mouse, [(self.rows[hover][0], None), (self.rows[hover][2], self.color)])


# ---------------------------------------------------------------------- columns

class ColumnChart(_Base):
    """cols: [(label, value, tooltip)]; one series plus an optional dashed reference line."""

    def __init__(self, parent=None, color=theme.SERIES[0], value_fmt=fmt_num, min_height=200):
        super().__init__(parent, min_height)
        self.cols: list[tuple] = []
        self.reference: tuple[float, str] | None = None
        self.color, self.value_fmt = color, value_fmt

    def set_data(self, cols: list[tuple], reference: tuple[float, str] | None = None) -> None:
        self.cols, self.reference = cols, reference
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.cols:
            self._empty(p)
            return
        vmax = max([c[1] for c in self.cols] + [self.reference[0] if self.reference else 0, 1])
        ticks = nice_ticks(0, vmax * 1.1)
        top_v = ticks[-1]
        fm = QFontMetrics(AXIS_FONT)
        left = max(fm.horizontalAdvance(self.value_fmt(t)) for t in ticks) + 12
        plot = QRectF(left, 22, self.width() - left - 12, self.height() - 22 - 26)

        def Y(v):
            return plot.bottom() - v / top_v * plot.height()

        p.setFont(AXIS_FONT)
        for t in ticks:
            y = Y(t)
            p.setPen(QPen(QColor(theme.GRID), 1))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor(theme.TEXT_2))
            p.drawText(QRectF(0, y - 8, left - 8, 16), Qt.AlignRight | Qt.AlignVCenter, self.value_fmt(t))
        band = plot.width() / len(self.cols)
        bw = min(24, band * 0.6)
        hover = None
        if self._mouse and plot.adjusted(0, -20, 0, 26).contains(self._mouse):
            hover = min(len(self.cols) - 1, max(0, int((self._mouse.x() - plot.left()) // band)))
        for i, (label, value, *_r) in enumerate(self.cols):
            cx = plot.left() + band * (i + 0.5)
            if hover == i:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(theme.SURFACE_2))
                p.drawRect(QRectF(plot.left() + band * i, plot.top(), band, plot.height()))
            if value > 0:
                y = Y(value)
                h = plot.bottom() - y
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(self.color))
                p.drawRoundedRect(QRectF(cx - bw / 2, y, bw, max(h, 4)), 4, 4)
                p.drawRect(QRectF(cx - bw / 2, plot.bottom() - min(4, h), bw, min(4, h)))
            p.setPen(QColor(theme.TEXT_2))
            p.drawText(QRectF(cx - band / 2, plot.bottom() + 4, band, 18), Qt.AlignHCenter | Qt.AlignTop, label)
        # one direct label: the latest column
        last_value = self.cols[-1][1]
        p.setPen(QColor(theme.TEXT))
        p.setFont(LABEL_FONT)
        cx = plot.left() + band * (len(self.cols) - 0.5)
        p.drawText(QRectF(cx - band / 2 - 10, Y(last_value) - 20, band + 20, 18), Qt.AlignHCenter | Qt.AlignBottom,
                   self.value_fmt(last_value))
        p.setPen(QPen(QColor(theme.AXIS), 1))
        p.drawLine(QPointF(plot.left(), plot.bottom()), QPointF(plot.right(), plot.bottom()))
        if self.reference:
            y = Y(self.reference[0])
            pen = QPen(QColor(theme.TEXT_2), 1.5, Qt.CustomDashLine)
            pen.setDashPattern([4, 2.7])
            p.setPen(pen)
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor(theme.TEXT_2))
            p.setFont(AXIS_FONT)
            p.drawText(QRectF(plot.left(), y - 17, plot.width(), 15), Qt.AlignRight | Qt.AlignVCenter, self.reference[1])
        if hover is not None:
            c = self.cols[hover]
            lines = [(c[0], None), (c[2] if len(c) > 2 and c[2] else self.value_fmt(c[1]), self.color)]
            if self.reference:
                lines.append((self.reference[1], None))
            draw_tooltip(p, self, self._mouse, lines)


# ---------------------------------------------------------------------- evaluation graph

class EvalGraph(_Base):
    """White's winning chances (0-100) per position; status dots on the user's mistakes."""

    positionClicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent, 110)
        self.values: list[float] = []
        self.labels: list[str] = []
        self.marks: dict[int, str] = {}
        self.current = 0
        self.hidden = False
        self.setCursor(Qt.PointingHandCursor)

    def set_data(self, values, labels, marks, current=0):
        self.values, self.labels, self.marks, self.current = values, labels, marks, current
        self.update()

    def set_current(self, i):
        self.current = i
        self.update()

    def _plot(self) -> QRectF:
        return QRectF(8, 8, self.width() - 16, self.height() - 16)

    def _x(self, i):
        r = self._plot()
        return r.left() + i / max(1, len(self.values) - 1) * r.width()

    def mousePressEvent(self, e):
        if self.values and not self.hidden:
            r = self._plot()
            i = round((e.position().x() - r.left()) / max(1, r.width()) * (len(self.values) - 1))
            self.positionClicked.emit(max(0, min(len(self.values) - 1, i)))

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self._plot()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.SURFACE))
        p.drawRoundedRect(QRectF(self.rect()), 8, 8)
        if self.hidden:
            p.setPen(QColor(theme.TEXT_2))
            p.setFont(LABEL_FONT)
            p.drawText(self.rect(), Qt.AlignCenter, "Engine hidden. Write your own notes first.")
            return
        if len(self.values) < 2:
            self._empty(p)
            return

        def Y(v):
            return r.bottom() - v / 100 * r.height()

        mid = Y(50)
        pts = [QPointF(self._x(i), Y(v)) for i, v in enumerate(self.values)]
        area = QPainterPath(QPointF(pts[0].x(), mid))
        for pt in pts:
            area.lineTo(pt)
        area.lineTo(QPointF(pts[-1].x(), mid))
        area.closeSubpath()
        wash = QColor(theme.ACCENT)
        wash.setAlphaF(0.12)
        p.setBrush(wash)
        p.drawPath(area)
        p.setPen(QPen(QColor(theme.AXIS), 1))
        p.drawLine(QPointF(r.left(), mid), QPointF(r.right(), mid))
        p.setPen(QColor(theme.TEXT_2))
        p.setFont(AXIS_FONT)
        p.drawText(QPointF(r.left() + 2, r.top() + 10), "White winning")
        p.drawText(QPointF(r.left() + 2, r.bottom() - 2), "Black winning")
        line = QPainterPath(pts[0])
        for pt in pts[1:]:
            line.lineTo(pt)
        pen = QPen(QColor(theme.ACCENT), 2)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(line)
        cx = self._x(self.current)
        p.setPen(QPen(QColor(theme.TEXT_2), 1))
        p.drawLine(QPointF(cx, r.top()), QPointF(cx, r.bottom()))
        for i, judgement in self.marks.items():
            if 0 <= i < len(pts):
                end_dot(p, pts[i], theme.JUDGEMENT_COLOR.get(judgement, theme.TEXT_2))
        if self._mouse and r.adjusted(-8, -8, 8, 8).contains(self._mouse):
            i = round((self._mouse.x() - r.left()) / max(1, r.width()) * (len(self.values) - 1))
            i = max(0, min(len(self.values) - 1, i))
            p.setPen(QPen(QColor("#5a5a5a"), 1))
            p.drawLine(QPointF(self._x(i), r.top()), QPointF(self._x(i), r.bottom()))
            end_dot(p, pts[i], theme.ACCENT)
            lines = [(self.labels[i] if i < len(self.labels) else "", None),
                     (f"White {self.values[i]:.0f}% · Black {100 - self.values[i]:.0f}%", None)]
            if i in self.marks:
                lines.append((self.marks[i].capitalize(), theme.JUDGEMENT_COLOR.get(self.marks[i])))
            draw_tooltip(p, self, QPointF(self._x(i), self._mouse.y()), lines)


# ---------------------------------------------------------------------- stat tile

class StatTile(QFrame):
    def __init__(self, label: str, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(2)
        self.label = QLabel(label)
        self.label.setObjectName("muted")
        self.value = QLabel("–")
        self.value.setObjectName("big")
        self.delta = QLabel("")
        self.delta.setObjectName("muted")
        lay.addWidget(self.label)
        lay.addWidget(self.value)
        lay.addWidget(self.delta)
        self.setMinimumWidth(150)

    def set(self, value: str, delta: str = "", good: bool | None = None) -> None:
        self.value.setText(value)
        if good is None:
            self.delta.setStyleSheet(f"color: {theme.TEXT_2};")
        else:
            self.delta.setStyleSheet(f"color: {theme.GOOD_TEXT if good else theme.SERIOUS};")
        self.delta.setText(delta)


def card(title: str | None = None, subtitle: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("card")
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(16, 14, 16, 14)
    lay.setSpacing(8)
    if title:
        head = QHBoxLayout()
        t = QLabel(title)
        t.setObjectName("h2")
        head.addWidget(t)
        head.addStretch(1)
        lay.addLayout(head)
        frame.head = head  # type: ignore[attr-defined]
    if subtitle:
        s = QLabel(subtitle)
        s.setObjectName("muted")
        s.setWordWrap(True)
        lay.addWidget(s)
    return frame, lay


def card_head(frame: QFrame) -> QHBoxLayout:
    """The title row of a card made with a title: room for a number or a button beside it."""
    return frame.head  # type: ignore[attr-defined]
