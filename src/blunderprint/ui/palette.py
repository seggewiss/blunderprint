"""The command palette (Ctrl K: find any game, card, setting or action) and the keyboard map (?)."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import theme

GROUPS = ["Actions", "Cards", "Games", "Go to", "Settings"]
FILTERS = [None, "Games", "Cards", "Settings", "Actions"]  # Tab cycles through these


@dataclass
class Command:
    title: str
    group: str
    run: Callable[[], None]
    detail: str = ""   # muted, on the right: a count, a date, where a setting lives
    keys: str = ""     # its shortcut, if any
    words: str = ""    # more words it can be found by


def score(query: str, text: str) -> float | None:
    """How well every word of the query matches the text (None: a word doesn't). A word at the start of a word in
    the text scores best, anywhere in it less, its letters in order least."""
    text = text.lower()
    words = text.replace("·", " ").replace(",", " ").split()
    total = 0.0
    for q in query.lower().split():
        if any(w.startswith(q) for w in words):
            total += 3
        elif q in text:
            total += 2
        else:
            pos = 0
            for ch in q:
                pos = text.find(ch, pos) + 1
                if pos == 0:
                    return None
            total += 0.5
    return total


def rank(query: str, commands: list[Command], group: str | None = None, limit: int = 40) -> list[Command]:
    pool = [c for c in commands if group is None or c.group == group]
    if not query.strip():
        return pool[:limit]
    scored = []
    for i, c in enumerate(pool):
        s = score(query, f"{c.title} {c.words} {c.detail}")
        if s is not None:
            scored.append((-s, i, c))
    return [c for _s, _i, c in sorted(scored, key=lambda t: (t[0], t[1]))][:limit]


class CommandPalette(QDialog):
    def __init__(self, provider: Callable[[str], list[Command]], parent: QWidget | None = None):
        super().__init__(parent, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.provider = provider
        self.group: str | None = None
        self.setModal(True)
        self.setObjectName("card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"QDialog#card {{ background: {theme.SURFACE}; border: 1px solid {theme.BORDER_STRONG}; "
                           "border-radius: 12px; }")
        self.resize(660, 480)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 10)
        lay.setSpacing(8)
        row = QHBoxLayout()
        self.chip = QLabel()
        self.chip.setObjectName("badge")
        self.chip.hide()
        self.input = QLineEdit()
        self.input.setPlaceholderText("Find a game, card, setting or action")
        self.input.setAccessibleName("Search")
        self.input.setStyleSheet("font-size: 12pt; padding: 8px 10px;")
        self.input.textChanged.connect(self._fill)
        self.input.installEventFilter(self)
        row.addWidget(self.chip)
        row.addWidget(self.input, 1)
        lay.addLayout(row)
        self.list = QListWidget()
        self.list.setObjectName("palette")
        self.list.itemActivated.connect(self._run)
        self.list.itemClicked.connect(self._run)
        lay.addWidget(self.list, 1)
        foot = QLabel("↑ ↓ move  ·  Enter open  ·  Tab only games, cards or settings  ·  Esc close")
        foot.setObjectName("muted")
        lay.addWidget(foot)
        self._fill()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        p = self.parentWidget()
        if p is not None:
            top = p.window()
            g = top.geometry()
            self.move(g.x() + (g.width() - self.width()) // 2, g.y() + max(60, g.height() // 8))
        self.input.setFocus()

    def _fill(self, *_args) -> None:
        self.list.clear()
        found = rank(self.input.text(), self.provider(self.input.text()), self.group)
        last_group = None
        query = self.input.text().strip()
        for c in found:
            if not query and c.group != last_group:  # headings only while browsing; results are ranked
                head = QListWidgetItem()
                head.setFlags(Qt.ItemFlag.NoItemFlags)
                label = QLabel(c.group.upper())
                label.setObjectName("muted")
                label.setContentsMargins(10, 10, 10, 2)
                head.setSizeHint(label.sizeHint())
                self.list.addItem(head)
                self.list.setItemWidget(head, label)
                last_group = c.group
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, c)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, f"{c.title} {c.detail}")
            row = self._row(c, query != "")
            item.setSizeHint(row.sizeHint())
            self.list.addItem(item)
            self.list.setItemWidget(item, row)
        for i in range(self.list.count()):
            if self.list.item(i).flags() & Qt.ItemFlag.ItemIsEnabled:
                self.list.setCurrentRow(i)
                break

    @staticmethod
    def _row(c: Command, show_group: bool) -> QWidget:
        w = QWidget()
        l = QHBoxLayout(w)
        l.setContentsMargins(10, 6, 10, 6)
        l.setSpacing(10)
        t = QLabel(c.title)
        l.addWidget(t, 1)
        if c.detail or show_group:
            d = QLabel(c.detail or c.group)
            d.setObjectName("muted")
            l.addWidget(d)
        if c.keys:
            k = QLabel(c.keys)
            k.setObjectName("keycap")
            l.addWidget(k)
        for x in w.findChildren(QLabel):
            x.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        return w

    def _move(self, step: int) -> None:
        n = self.list.count()
        i = self.list.currentRow()
        for _ in range(n):
            i = (i + step) % n
            if self.list.item(i).flags() & Qt.ItemFlag.ItemIsEnabled:
                self.list.setCurrentRow(i)
                return

    def _cycle_filter(self) -> None:
        self.group = FILTERS[(FILTERS.index(self.group) + 1) % len(FILTERS)]
        self.chip.setText(self.group or "")
        self.chip.setVisible(self.group is not None)
        self._fill()

    def eventFilter(self, obj, event) -> bool:
        if obj is self.input and event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            key = event.key()
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                self._move(1 if key == Qt.Key.Key_Down else -1)
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                item = self.list.currentItem()
                if item is not None:
                    self._run(item)
                return True
            if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                self._cycle_filter()
                return True
        return super().eventFilter(obj, event)

    def _run(self, item: QListWidgetItem) -> None:
        c = item.data(Qt.ItemDataRole.UserRole)
        if c is None:
            return
        self.accept()
        c.run()


# ---------------------------------------------------------------------- keyboard map

KEYMAP: list[tuple[str, list[tuple[str, str]]]] = [
    ("Anywhere", [
        ("Find anything", "Ctrl K"),
        ("Coach beside the screen", "Ctrl J"),
        ("Go to Today … Plan", "Ctrl 1–5"),
        ("Settings", "Ctrl ,"),
        ("Undo the last action", "Ctrl Z"),
        ("Focus mode on or off", "Ctrl ."),
        ("This keyboard map", "? or F1"),
    ]),
    ("In a drill", [
        ("Next card, once the card is locked", "Space"),
        ("Play the move's line through, once locked", "← →"),
        ("Flip the board", "F"),
        ("Copy the locked position as PGN", "Ctrl C"),
        ("Leave the training session", "Esc"),
    ]),
    ("In a game", [
        ("Previous or next move", "← →"),
        ("First or last move", "Home End"),
        ("Copy the game as PGN", "Ctrl Shift C"),
        ("Export the game as PGN", "Ctrl S"),
    ]),
    ("Puzzles", [
        ("Next puzzle, once the puzzle is locked", "Enter"),
        ("Play the solution through, after a miss", "← →"),
        ("Copy the locked position as PGN", "Ctrl C"),
    ]),
    ("In the plan", [
        ("Add a task", "Ctrl N"),
        ("Go through the tasks", "↑ ↓"),
        ("Delete the task", "Del"),
    ]),
]


class ShortcutSheet(QDialog):
    """Every shortcut, the screen you're on first. Each one is also a button somewhere."""

    def __init__(self, first: str | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Keyboard shortcuts")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        head = QLabel("Keyboard map")
        head.setObjectName("h1")
        lay.addWidget(head)
        sub = QLabel("Every shortcut is also a button, and none needs the mouse.")
        sub.setObjectName("muted")
        lay.addWidget(sub)
        groups = sorted(KEYMAP, key=lambda g: g[0] != first)
        grid = QGridLayout()
        grid.setSpacing(12)
        for i, (name, rows) in enumerate(groups):
            box = QFrame()
            box.setObjectName("card")
            bl = QGridLayout(box)
            bl.setContentsMargins(16, 12, 16, 12)
            bl.setHorizontalSpacing(24)
            title = QLabel(name)
            title.setObjectName("h2")
            bl.addWidget(title, 0, 0, 1, 2)
            for r, (what, keys) in enumerate(rows, start=1):
                bl.addWidget(QLabel(what), r, 0)
                k = QLabel(keys)
                k.setObjectName("keycap")
                bl.addWidget(k, r, 1, Qt.AlignmentFlag.AlignRight)
            bl.setRowStretch(len(rows) + 1, 1)
            last_alone = i == len(groups) - 1 and i % 2 == 0
            grid.addWidget(box, i // 2, i % 2, 1, 2 if last_alone else 1)
        lay.addLayout(grid)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)
