"""The window's frame: the side rail with the five places, the top bar, the coach panel and the Undo toast."""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import icons, theme

# (key, label, icon, shortcut): the places, in rail order. Coach and Settings sit at the foot of the rail.
PLACES = [
    ("today", "Today", "today", "Ctrl+1"),
    ("train", "Train", "train", "Ctrl+2"),
    ("games", "Games", "games", "Ctrl+3"),
    ("progress", "Progress", "progress", "Ctrl+4"),
    ("plan", "Plan", "plan", "Ctrl+5"),
]
FOOT = [("coach", "Coach", "coach", "Ctrl+J"), ("settings", "Settings", "settings", "Ctrl+,")]


class NavButton(QPushButton):
    """A rail entry: icon, name and an optional badge on the right."""

    def __init__(self, label: str, icon_name: str, shortcut: str, parent=None):
        super().__init__(parent)
        self.setObjectName("nav")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(f"{label} ({shortcut.replace('+', ' ')})")
        self.setAccessibleName(label)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 10, 0)
        lay.setSpacing(12)
        self.icon_label = QLabel()
        self._icon = icon_name
        self.text_label = QLabel(label)
        self.badge = QLabel()
        self.badge.setObjectName("badge")
        self.badge.hide()
        for w in (self.icon_label, self.text_label, self.badge):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        lay.addWidget(self.icon_label)
        lay.addWidget(self.text_label, 1)
        lay.addWidget(self.badge)
        self.toggled.connect(self._paint)
        self._paint(False)

    def _paint(self, on: bool) -> None:
        self.icon_label.setPixmap(icons.pixmap(self._icon, theme.ACCENT_TEXT if on else theme.TEXT_2, 20))
        self.text_label.setStyleSheet(f"color: {theme.TEXT if on else theme.TEXT_2}; font-size: 10.5pt;")

    def set_badge(self, text: str, muted: bool = False) -> None:
        self.badge.setText(text)
        self.badge.setObjectName("badgeMuted" if muted else "badge")
        self.badge.style().unpolish(self.badge)
        self.badge.style().polish(self.badge)
        self.badge.setVisible(bool(text))

    def sizeHint(self) -> QSize:
        return QSize(180, 40)


class Rail(QWidget):
    chosen = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("rail")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(208)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 16, 12, 16)
        lay.setSpacing(4)
        brand = QHBoxLayout()
        brand.setContentsMargins(8, 0, 0, 16)
        logo = QLabel()
        logo.setPixmap(icons.app_icon().pixmap(28, 28))
        name = QLabel("Blunderprint")
        name.setStyleSheet("font-size: 11.5pt; font-weight: 700;")
        brand.addWidget(logo)
        brand.addWidget(name, 1)
        lay.addLayout(brand)
        self.buttons: dict[str, NavButton] = {}
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for key, label, icon_name, keys in PLACES:
            self._add(lay, key, label, icon_name, keys)
        lay.addStretch(1)
        for key, label, icon_name, keys in FOOT:
            self._add(lay, key, label, icon_name, keys, in_group=key != "coach")

    def _add(self, lay, key, label, icon_name, keys, in_group: bool = True) -> None:
        b = NavButton(label, icon_name, keys)
        if in_group:
            self.group.addButton(b)
        b.clicked.connect(lambda _c=False, k=key: self.chosen.emit(k))
        lay.addWidget(b)
        self.buttons[key] = b

    def select(self, key: str) -> None:
        b = self.buttons.get(key)
        if b is not None and not b.isChecked():
            b.setChecked(True)


class TopBar(QFrame):
    """Search on the left; on the right, what runs in the background (analysis, the electronic board)."""
    searchRequested = Signal()
    stopRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("topbar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(24, 12, 24, 4)
        lay.setSpacing(12)
        self.search = QPushButton()
        self.search.setObjectName("search")
        self.search.setCursor(Qt.CursorShape.IBeamCursor)
        self.search.setAccessibleName("Search: find a game, card, setting or action (Ctrl K)")
        self.search.setToolTip("Find a game, card, setting or action")
        self.search.setFixedWidth(260)
        sl = QHBoxLayout(self.search)
        sl.setContentsMargins(12, 0, 8, 0)
        sl.setSpacing(8)
        ic = QLabel()
        ic.setPixmap(icons.pixmap("search", theme.TEXT_2, 16))
        st = QLabel("Search")
        st.setStyleSheet(f"color: {theme.TEXT_2};")
        key = QLabel("Ctrl K")
        key.setObjectName("keycap")
        for w in (ic, st, key):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        sl.addWidget(ic)
        sl.addWidget(st, 1)
        sl.addWidget(key)
        self.search.clicked.connect(self.searchRequested.emit)
        lay.addWidget(self.search)
        self.demo = QLabel("Demo data")
        self.demo.setStyleSheet(f"background: #3a2f12; color: {theme.WARNING}; border-radius: 10px; padding: 2px 10px; "
                                "font-size: 8.5pt; font-weight: 600;")
        self.demo.hide()
        lay.addWidget(self.demo)
        lay.addStretch(1)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.status.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(self.status, 3)
        self.eboard = QLabel()
        self.eboard.setObjectName("muted")
        self.eboard.hide()
        lay.addWidget(self.eboard)
        self.bar = QProgressBar()
        self.bar.setFixedWidth(160)
        self.bar.setRange(0, 100)
        self.bar.hide()
        lay.addWidget(self.bar)
        self.stop = QPushButton("Stop")
        self.stop.hide()
        self.stop.clicked.connect(self.stopRequested.emit)
        lay.addWidget(self.stop)
        self._clear = QTimer(self)
        self._clear.setSingleShot(True)
        self._clear.timeout.connect(lambda: self.status.setText(""))

    def setText(self, text: str) -> None:  # stands in for the old status-bar label
        """Show what's going on. Messages fade after a minute unless analysis is running."""
        self.status.setText("" if text == "Ready" else text)
        self.status.setToolTip(text)
        if not self.bar.isVisible():
            self._clear.start(60_000)

    def text(self) -> str:
        return self.status.text()


class Toast(QFrame):
    """A short message at the bottom right, with Undo or another action (such as Open) for ten seconds."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("toast")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 6, 6, 6)
        lay.setSpacing(12)
        self.label = QLabel()
        self.undo_btn = QPushButton("Undo")
        self.undo_btn.setObjectName("flat")
        self.undo_btn.setToolTip("Ctrl Z")
        self.undo_btn.clicked.connect(self._undo)
        self.action_btn = QPushButton()
        self.action_btn.setObjectName("flat")
        self.action_btn.clicked.connect(self._action)
        close = QPushButton()
        close.setObjectName("flat")
        close.setIcon(icons.icon("close", theme.TEXT_2, size=14))
        close.setAccessibleName("Close")
        close.clicked.connect(self.hide)
        lay.addWidget(self.label)
        lay.addWidget(self.undo_btn)
        lay.addWidget(self.action_btn)
        lay.addWidget(close)
        self._fn: Callable[[], None] | None = None
        self._act: Callable[[], object] | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        parent.installEventFilter(self)
        self.hide()

    def show_message(self, text: str, undo: Callable[[], None] | None = None, seconds: int = 10,
                     action: tuple[str, Callable[[], object]] | None = None) -> None:
        """`action`: a button's text and what it does, such as ('Open', open the saved file)."""
        self.label.setText(text)
        self._fn = undo
        self.undo_btn.setVisible(undo is not None)
        self._act = action[1] if action else None
        self.action_btn.setText(action[0] if action else "")
        self.action_btn.setVisible(action is not None)
        self.adjustSize()
        self._place()
        self.show()
        self.raise_()
        self._timer.start(seconds * 1000)

    def _undo(self) -> None:
        fn, self._fn = self._fn, None
        self.hide()
        if fn is not None:
            fn()

    def _action(self) -> None:
        fn, self._act = self._act, None
        self.hide()
        if fn is not None:
            fn()

    def _place(self) -> None:
        p = self.parentWidget()
        if p is not None:
            self.move(p.width() - self.width() - 24, p.height() - self.height() - 24)

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Type.Resize and self.isVisible():
            self._place()
        return False


class PageStack(QStackedWidget):
    """The places, one at a time. A plain QStackedWidget is as wide as its widest page even while a narrow one is on
    screen, so opening the coach beside Today would widen the window for the Games list's sake."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.currentChanged.connect(lambda _i: self.updateGeometry())

    def minimumSizeHint(self) -> QSize:
        w = self.currentWidget()
        return w.minimumSizeHint().expandedTo(w.minimumSize()) if w is not None else super().minimumSizeHint()

    def sizeHint(self) -> QSize:
        w = self.currentWidget()
        return w.sizeHint() if w is not None else super().sizeHint()


class CoachPanel(QFrame):
    """The coach beside the screen you're on (Ctrl J)."""
    closed = Signal()

    def __init__(self, chat: QWidget, parent=None):
        super().__init__(parent)
        self.setObjectName("panel")
        self.setMinimumWidth(360)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 16, 16)
        lay.setSpacing(8)
        head = QHBoxLayout()
        title = QLabel("Coach")
        title.setObjectName("h2")
        hint = QLabel("Ctrl J")
        hint.setObjectName("keycap")
        close = QPushButton()
        close.setObjectName("flat")
        close.setIcon(icons.icon("close", theme.TEXT_2, size=16))
        close.setAccessibleName("Close the coach panel")
        close.setToolTip("Close (Ctrl J)")
        close.clicked.connect(self.closed.emit)
        head.addWidget(title)
        head.addWidget(hint)
        head.addStretch(1)
        head.addWidget(close)
        lay.addLayout(head)
        lay.addWidget(chat, 1)
