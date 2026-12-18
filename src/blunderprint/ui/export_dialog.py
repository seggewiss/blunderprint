"""Export games as PGN: which games, what goes into the file, a preview of the first game, Copy or Save. And one
position, from a locked Drill or Puzzles card: its preview, Copy or Save."""
from __future__ import annotations

import datetime as dt
import html
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFontDatabase, QGuiApplication
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from .. import db, export
from . import theme

# (option, box label, what it writes)
BOXES = [
    ("notes", "My notes", "As a comment before the first move"),
    ("marks", "My mistakes", "?!, ?, ?? on your moves, with the category and the better move"),
    ("lines", "Better line", "Stockfish's line from the better move, as a variation you can click through"),
    ("evals", "Evaluations", "Stockfish's evaluation after every move, as [%eval]"),
    ("clocks", "Clock times", "From the original game, where it had them"),
]


@dataclass
class Scope:
    """A set of games the dialog can export: 'The 3 selected games', 'All 212 games'."""
    label: str
    ids: list[int] = field(default_factory=list)
    detail: str = ""


def games_label(n: int) -> str:
    return "the game" if n == 1 else f"{n} games"


def game_scope(con, game_id: int) -> Scope:
    """One game, the way the game viewer exports it: 'YourName vs Opponent A', '12 Dec 2026 · rapid · Italian · 0-1'."""
    g = con.execute("SELECT * FROM games WHERE id=?", (game_id,)).fetchone()
    try:
        when = dt.date.fromisoformat(g["date"]).strftime("%d %b %Y").lstrip("0")
    except (TypeError, ValueError):
        when = g["date"] or ""
    bits = [when, g["time_class"] or "", g["opening"] or "", g["result"] or ""]
    return Scope(f"{g['white']} vs {g['black']}", [game_id], " · ".join(b for b in bits if b))


def all_games_scope(con) -> Scope:
    ids = [r[0] for r in con.execute("SELECT id FROM games ORDER BY date, end_time, id")]
    return Scope("The one game" if len(ids) == 1 else f"All {len(ids)} games", ids)


def copy_pgn(ids: list[int]) -> str:
    """Put these games on the clipboard with the boxes ticked last time; returns the message for the toast."""
    con = db.db()
    ids = export.chronological(con, ids)
    QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        text = export.games_pgn(con, ids, export.load_options(con))
    finally:
        QGuiApplication.restoreOverrideCursor()
    QGuiApplication.clipboard().setText(text)
    return f"Copied {games_label(len(ids))} as PGN."


def save_position(parent: QWidget, text: str, name: str) -> Path | None:
    """Save one position's PGN (a locked Drill or Puzzles card) where the player says, starting in the folder of the
    last export. The saved file, or None when they cancelled or it couldn't be written (they've been told)."""
    if not text:
        return None
    con = db.db()
    folder = Path(db.get(export.FOLDER_KEY, con) or Path.home())
    if not folder.is_dir():
        folder = Path.home()
    path, _ = QFileDialog.getSaveFileName(parent, "Export the position as PGN", str(folder / name),
                                          "PGN files (*.pgn);;All files (*)")
    if not path:
        return None
    try:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
    except OSError as exc:
        QMessageBox.warning(parent, "Export", f"Couldn't save the PGN: {exc}")
        return None
    db.put(export.FOLDER_KEY, str(Path(path).parent), con)
    return Path(path)


class PositionDialog(QDialog):
    """Export PGN on a locked Drill or Puzzles card: the PGN exactly as it goes out, then Copy (the default: paste it
    into Fritz) or Save as file. After Save, `saved` is the file."""

    def __init__(self, text: str, name: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Export the position as PGN")
        self.resize(760, 520)
        self.text, self.name = text, name
        self.saved: Path | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 16)
        root.setSpacing(8)
        head = QLabel(html.escape(name.removesuffix(".pgn")))
        head.setStyleSheet("font-weight: 600; font-size: 12pt;")
        root.addWidget(head)
        about = QLabel("It starts at the card's position, with your try and where the card is from. The solution "
                       "isn't in it, so it stays a fresh try.")
        about.setObjectName("muted")
        about.setWordWrap(True)
        root.addWidget(about)
        root.addSpacing(6)
        top = QHBoxLayout()
        top.addWidget(QLabel("<b>Preview</b>"))
        top.addStretch(1)
        exact = QLabel("exactly as copied or saved")
        exact.setObjectName("muted")
        top.addWidget(exact)
        root.addLayout(top)
        self.preview = QPlainTextEdit(text)
        self.preview.setReadOnly(True)
        self.preview.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.preview.setStyleSheet(f"font-family: '{_mono()}'; font-size: 9pt; background: {theme.SURFACE};")
        root.addWidget(self.preview, 1)

        foot = QHBoxLayout()
        foot.setSpacing(10)
        self.info = QLabel(f"Saves as <b style='color:{theme.TEXT}'>{html.escape(name)}</b>")
        self.info.setObjectName("muted")
        self.info.setWordWrap(True)
        foot.addWidget(self.info, 1)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_save = QPushButton("Save as file…")
        self.btn_save.clicked.connect(self.save)
        self.btn_copy = QPushButton("Copy to clipboard")
        self.btn_copy.setObjectName("primary")
        self.btn_copy.setDefault(True)
        self.btn_copy.clicked.connect(self.copy)
        for b in (self.btn_cancel, self.btn_save, self.btn_copy):
            foot.addWidget(b)
        root.addSpacing(8)
        root.addLayout(foot)

        self._copied = QTimer(self)
        self._copied.setSingleShot(True)
        self._copied.timeout.connect(lambda: self.btn_copy.setText("Copy to clipboard"))

    def copy(self) -> None:
        QGuiApplication.clipboard().setText(self.text)
        self.btn_copy.setText("Copied ✓")
        self.btn_cancel.setText("Close")
        self.info.setText("Copied. Paste it into Fritz with Ctrl V.")
        self._copied.start(2000)

    def save(self) -> None:
        path = save_position(self, self.text, self.name)
        if path is not None:
            self.saved = path
            self.accept()


def export_position(parent: QWidget, text: str, name: str) -> Path | None:
    """Export PGN on a locked card: the dialog. The saved file, or None (copied, cancelled)."""
    dlg = PositionDialog(text, name, parent)
    dlg.exec()
    return dlg.saved


def _mono() -> str:
    families = QFontDatabase.families()
    for name in ("Consolas", "Cascadia Mono", "Menlo", "DejaVu Sans Mono"):
        if name in families:
            return name
    return QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()


class ExportDialog(QDialog):
    """One dialog for every PGN export. After Save, `message` holds the text for the toast."""

    def __init__(self, scopes: list[Scope], parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Export games as PGN")
        self.resize(1060, 700)
        self.scopes = scopes
        self.message = ""
        self._ordered: dict[int, list[int]] = {}
        con = db.db()
        opts = export.load_options(con)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 16)
        root.setSpacing(16)
        body = QHBoxLayout()
        body.setSpacing(28)
        root.addLayout(body, 1)

        left = QVBoxLayout()
        left.setSpacing(4)
        self.radios: list[QRadioButton] = []
        self.group = QButtonGroup(self)
        left.addWidget(self._head("Games" if len(scopes) > 1 or len(scopes[0].ids) != 1 else "Game"))
        if len(scopes) > 1:
            for i, s in enumerate(scopes):
                rb = QRadioButton(s.label)
                self.group.addButton(rb, i)
                self.radios.append(rb)
                left.addWidget(rb)
                if s.detail:
                    left.addWidget(self._muted(s.detail, indent=26))
            self.radios[0].setChecked(True)
            self.group.idToggled.connect(lambda _i, on: on and self._update())
        else:
            left.addWidget(QLabel(scopes[0].label))
            if scopes[0].detail:
                left.addWidget(self._muted(scopes[0].detail))
        left.addSpacing(18)
        left.addWidget(self._head("Include"))
        self.boxes: dict[str, QCheckBox] = {}
        for name, title, desc in BOXES:
            box = QCheckBox(title)
            box.setChecked(getattr(opts, name))
            box.toggled.connect(self._update)
            self.boxes[name] = box
            left.addWidget(box)
            left.addWidget(self._muted(desc, indent=26))
            left.addSpacing(4)
        left.addSpacing(10)
        left.addWidget(self._muted("All boxes off: headers and moves only, as played. Your choice is kept for next "
                                   "time and for Copy PGN."))
        left.addStretch(1)
        left_w = QWidget()
        left_w.setLayout(left)
        left_w.setFixedWidth(340)
        body.addWidget(left_w)

        right = QVBoxLayout()
        right.setSpacing(8)
        top = QHBoxLayout()
        self.preview_label = QLabel()
        top.addWidget(self.preview_label)
        top.addStretch(1)
        exact = self._muted("exactly as written to the file")
        exact.setWordWrap(False)
        top.addWidget(exact)
        right.addLayout(top)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.preview.setStyleSheet(f"font-family: '{_mono()}'; font-size: 9pt; background: {theme.SURFACE};")
        self.preview.setMinimumWidth(600)
        right.addWidget(self.preview, 1)
        body.addLayout(right, 1)

        foot = QHBoxLayout()
        foot.setSpacing(10)
        info = QVBoxLayout()
        info.setSpacing(2)
        self.note = QLabel()
        self.note.setStyleSheet(f"color: {theme.WARNING};")
        self.note.setWordWrap(True)
        info.addWidget(self.note)
        self.saves_as = self._muted("")
        self.saves_as.setTextFormat(Qt.TextFormat.RichText)
        info.addWidget(self.saves_as)
        foot.addLayout(info, 1)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_copy = QPushButton()
        self.btn_copy.clicked.connect(self.copy)
        self.btn_save = QPushButton()
        self.btn_save.setObjectName("primary")
        self.btn_save.setDefault(True)
        self.btn_save.clicked.connect(self.save)
        for b in (self.btn_cancel, self.btn_copy, self.btn_save):
            foot.addWidget(b)
        root.addLayout(foot)

        self._copied = QTimer(self)
        self._copied.setSingleShot(True)
        self._copied.timeout.connect(self._update)
        self._update()

    # ------------------------------------------------------------------ parts
    @staticmethod
    def _head(text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet("font-weight: 600; font-size: 10.5pt; margin-bottom: 4px;")
        return label

    @staticmethod
    def _muted(text: str, indent: int = 0) -> QLabel:
        label = QLabel(text)
        label.setObjectName("muted")
        label.setWordWrap(True)
        if indent:
            label.setContentsMargins(indent, 0, 0, 0)
        return label

    # ------------------------------------------------------------------ state
    def options(self) -> export.PgnOptions:
        return export.PgnOptions(**{name: box.isChecked() for name, box in self.boxes.items()})

    def scope(self) -> Scope:
        return self.scopes[max(0, self.group.checkedId())] if self.radios else self.scopes[0]

    def ids(self) -> list[int]:
        """The chosen games in the order they were played."""
        i = self.scopes.index(self.scope())
        if i not in self._ordered:
            self._ordered[i] = export.chronological(db.db(), self.scope().ids)
        return self._ordered[i]

    def _update(self, *_args) -> None:
        con = db.db()
        ids, opts = self.ids(), self.options()
        n = len(ids)
        if ids:
            self.preview.setPlainText(export.game_pgn(con, ids[0], opts))
        else:
            self.preview.setPlainText("No games to export.")
        self.preview_label.setText("<b>Preview</b> · " + ("this game" if n == 1 else f"first of {n} games"))
        waiting = export.unanalysed(con, ids)
        if waiting and (opts.marks or opts.lines or opts.evals):
            without = "without marks, lines and evaluations."
            if n == 1:
                self.note.setText(f"This game isn't analysed yet: it goes out {without}")
            elif waiting == 1:
                self.note.setText(f"1 of the {n} isn't analysed yet: it goes out {without}")
            else:
                self.note.setText(f"{waiting} of the {n} aren't analysed yet: they go out {without}")
            self.note.show()
        else:
            self.note.hide()
        name = html.escape(export.file_name(con, ids))
        self.saves_as.setText(f"Saves as <b style='color:{theme.TEXT}'>{name}</b>" if ids else "")
        if not self._copied.isActive():
            self.btn_copy.setText("Copy to clipboard" if n == 1 else f"Copy {n} games")
        self.btn_save.setText("Save as file…" if n == 1 else f"Save {n} games…")
        self.btn_copy.setEnabled(bool(ids))
        self.btn_save.setEnabled(bool(ids))

    # ------------------------------------------------------------------ actions
    def _text(self) -> str:
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            return export.games_pgn(db.db(), self.ids(), self.options())
        finally:
            QGuiApplication.restoreOverrideCursor()

    def copy(self) -> None:
        if not self.ids():
            return
        QGuiApplication.clipboard().setText(self._text())
        export.save_options(self.options())
        self.btn_copy.setText("Copied ✓")
        self.btn_cancel.setText("Close")
        self._copied.start(2000)

    def save(self) -> None:
        ids = self.ids()
        if not ids:
            return
        con = db.db()
        folder = Path(db.get(export.FOLDER_KEY, con) or Path.home())
        if not folder.is_dir():
            folder = Path.home()
        path, _ = QFileDialog.getSaveFileName(self, "Export games as PGN", str(folder / export.file_name(con, ids)),
                                              "PGN files (*.pgn);;All files (*)")
        if not path:
            return
        try:
            text = self._text()
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(text)
        except Exception as exc:
            QMessageBox.warning(self, "Export", f"Couldn't export: {exc}")
            return
        export.save_options(self.options(), con)
        db.put(export.FOLDER_KEY, str(Path(path).parent), con)
        self.message = f"Saved {games_label(len(ids))} to {Path(path).name}."
        self.accept()
