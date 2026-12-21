"""Games: import, list, and the game viewer (board, eval graph, mistakes, own notes)."""
from __future__ import annotations

import datetime as dt
import io
import json
from typing import cast

import chess
import chess.pgn
import chess.svg
from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import analysis, db, pgnio, plan, scope, sync
from . import theme
from .board import BEST_ARROW, INFO_ARROW, PLAYED_ARROW, Arrow, BoardWidget
from .charts import EvalGraph
from .export_dialog import ExportDialog, Scope, all_games_scope, game_scope
from .export_dialog import copy_pgn as copy_games_pgn

RESULT_TEXT = {"win": "Win", "loss": "Loss", "draw": "Draw"}
RESULT_COLOR = {"win": theme.GOOD_TEXT, "loss": theme.SERIOUS, "draw": theme.TEXT_2}


def num_item(value, text: str | None = None) -> QTableWidgetItem:
    item = QTableWidgetItem()
    if value is None:
        item.setData(Qt.DisplayRole, "")
    else:
        item.setData(Qt.DisplayRole, value if text is None else text)
        item.setData(Qt.UserRole + 1, value)
    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
    return item


def move_label(ply: int, san: str, mark: str = "") -> str:
    return f"{ply // 2 + 1}{'.' if ply % 2 == 0 else '...'}{san}{mark}"


class PasteDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Paste PGN")
        self.resize(640, 480)
        lay = QVBoxLayout(self)
        hint = QLabel("Paste one or more games in PGN format (chess.com: Share > PGN; Lichess: Share & export; "
                      "Fritz: copy the game). Over-the-board games you typed in work too.")
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        lay.addWidget(hint)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText('[Event "..."]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 ...')
        lay.addWidget(self.text, 1)
        row = QHBoxLayout()
        row.addWidget(QLabel("Your side:"))
        self.side = QComboBox()
        self.side.addItems(["Detect from my usernames", "I was White", "I was Black"])
        row.addWidget(self.side)
        row.addStretch(1)
        lay.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Import")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def forced_color(self) -> str | None:
        return [None, "white", "black"][self.side.currentIndex()]


class GamesTab(QWidget):
    analyseRequested = Signal(list)
    syncRequested = Signal()
    openSettings = Signal()         # Settings › Where your games come from
    dataChanged = Signal()
    undoable = Signal(str, object)  # toast text, a function that takes the action back
    notice = Signal(str)            # a short message for the toast

    COLS = ["Date", "Side", "Opponent", "Opp. Elo", "My Elo", "Result", "From", "Clock", "Type", "Opening",
            "Accuracy", "?!", "?", "??", "Status"]
    OPENING, BLUNDERS = 9, 13
    SHOW = ("All games", "Games that count", "Games that don't")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.views: list[GameView] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 16, 24, 16)
        bar = QHBoxLayout()
        self.b_sync = QPushButton("Sync games")
        self.b_sync.setObjectName("primary")
        self.b_sync.clicked.connect(self.syncRequested.emit)
        b_paste = QPushButton("Paste PGN")
        b_paste.clicked.connect(self._paste)
        b_file = QPushButton("Open PGN file")
        b_file.clicked.connect(self._open_file)
        b_export = QPushButton("Export PGN…")
        b_export.setToolTip("Export the selected games, the games shown or all of them as PGN")
        b_export.clicked.connect(lambda: self.export_pgn())
        for b in (self.b_sync, b_paste, b_file, b_export):
            bar.addWidget(b)
        bar.addStretch(1)
        self.show_combo = QComboBox()
        self.show_combo.addItems(self.SHOW)
        self.show_combo.setMinimumWidth(170)
        self.show_combo.setToolTip("Games that count for training: Plan › Games that count, and the games you "
                                   "didn't leave out")
        self.show_combo.currentIndexChanged.connect(self.refresh)
        self.filter = QComboBox()
        self.filter.addItems(["All types", "rapid", "blitz", "bullet", "classical", "daily"])
        self.filter.currentIndexChanged.connect(self.refresh)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search opponent or opening")
        self.search.setFixedWidth(200)
        self.search.textChanged.connect(self.refresh)
        b_an = QPushButton("Analyse new games")
        b_an.setToolTip("Analyse the games that count that aren't analysed yet")
        b_an.clicked.connect(self._analyse_new)
        bar.addWidget(self.show_combo)
        bar.addWidget(self.filter)
        bar.addWidget(self.search)
        bar.addWidget(b_an)
        lay.addLayout(bar)
        self.count = QLabel()
        self.count.setObjectName("muted")
        self.count.setTextFormat(Qt.TextFormat.RichText)
        self.count.linkActivated.connect(lambda _h: self.openSettings.emit())
        lay.addWidget(self.count)

        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setSortingEnabled(True)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        self.table.doubleClicked.connect(lambda idx: self.open_game(self._gid(idx.row())))
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(self.OPENING, QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.table, 1)
        tip = QLabel("Double-click a game to open it. Right-click to leave it out of training, set your side, copy, "
                     "export or delete.")
        tip.setObjectName("muted")
        lay.addWidget(tip)

    # ------------------------------------------------------------------ list
    def _gid(self, row: int) -> int:
        return self.table.item(row, 0).data(Qt.UserRole)

    def refresh(self) -> None:
        con = db.db()
        sc = scope.Scope.load(con)
        shown, params = sc.visible("")  # a source that's off: its games are hidden
        where = [shown]
        if self.filter.currentIndex() > 0:
            where.append("time_class=?")
            params.append(self.filter.currentText())
        s = self.search.text().strip()
        if s:
            where.append("(opponent LIKE ? OR opening LIKE ? OR white LIKE ? OR black LIKE ?)")
            params += [f"%{s}%"] * 4
        rows = con.execute(f"SELECT * FROM games WHERE {' AND '.join(where)} "
                           "ORDER BY date DESC, end_time DESC, id DESC", params).fetchall()
        reasons = {g["id"]: sc.reason(g) for g in rows}
        show = self.show_combo.currentIndex()
        if show:
            rows = [g for g in rows if (reasons[g["id"]] is None) == (show == 1)]
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for r, g in enumerate(rows):
            date = QTableWidgetItem(g["date"])
            date.setData(Qt.UserRole, g["id"])
            side = {"white": "White", "black": "Black"}.get(g["user_color"], "?")
            opp = g["opponent"] or f"{g['white']} – {g['black']}"
            why = reasons[g["id"]]
            result = QTableWidgetItem(RESULT_TEXT.get(g["user_result"], g["result"]))
            acc = num_item(g["accuracy"], f"{g['accuracy']:.0f}%" if g["accuracy"] is not None else None)
            if g["user_color"] is None:
                status = ("Analysed" if g["analyzed"] else "Not analysed") + " · set your side"
            elif why is not None:
                status = why
            else:
                status = "Analysed" if g["analyzed"] else "Not analysed"
            items = [date, QTableWidgetItem(side), QTableWidgetItem(opp), num_item(g["opp_elo"]),
                     num_item(g["user_elo"]), result,
                     QTableWidgetItem(scope.ORIGIN_NAMES.get(g["origin"] or "otb", "")),
                     QTableWidgetItem(g["clock"] or "–"), QTableWidgetItem(g["time_class"] or ""),
                     QTableWidgetItem(g["opening"] or ""), acc,
                     num_item(g["n_inacc"]), num_item(g["n_mistakes"]), num_item(g["n_blunders"]),
                     QTableWidgetItem(status)]
            if why is not None:  # dimmed: it doesn't count for training
                for it in items:
                    it.setForeground(QColor(theme.TEXT_2))
                items[-1].setToolTip("Doesn't count for training. Plan › Games that count sets which games do; "
                                     "right-click to leave a game out or count it again.")
            else:
                result.setForeground(QColor(RESULT_COLOR.get(g["user_result"], theme.TEXT_2)))
                if g["n_blunders"]:
                    items[self.BLUNDERS].setForeground(QColor(theme.CRITICAL))
            for c, it in enumerate(items):
                self.table.setItem(r, c, it)
        self.table.setSortingEnabled(True)
        self._count_text(con, sc)
        self._sync_tip(sc)

    def _count_text(self, con, sc: scope.Scope) -> None:
        shown, params = sc.visible("")
        total = con.execute(f"SELECT COUNT(*) FROM games WHERE {shown}", params).fetchone()[0]
        cond, cparams = sc.where("")
        counting = con.execute(f"SELECT COUNT(*) FROM games WHERE {cond}", cparams).fetchone()[0]
        text = f"{total} game{'s' if total != 1 else ''}"
        if counting == total:
            text += ", all count for training"
        else:
            text += f", {counting} count for training, {total - counting} don't (dimmed)"
        for origin in scope.ORIGINS:
            if not sc.use[origin]:
                n = con.execute("SELECT COUNT(*) FROM games WHERE COALESCE(origin, 'otb')=?", (origin,)).fetchone()[0]
                if n:
                    name = scope.ORIGIN_NAMES[origin]
                    what = f"{n} {name} game{'s' if n != 1 else ''}" if origin != "otb" else \
                        f"{n} over-the-board game{'s' if n != 1 else ''}"
                    text += (f" · {what} hidden: {name if origin != 'otb' else 'Over the board'} is off in "
                             f"<a href='settings' style='color:{theme.ACCENT_TEXT}'>Settings</a>")
        self.count.setText(text)
        for i, label in enumerate(self.SHOW):
            n = {0: total, 1: counting, 2: total - counting}[i]
            self.show_combo.setItemText(i, label if i == 0 else f"{label} ({n})")

    def _sync_tip(self, sc: scope.Scope) -> None:
        if sync.connected(db.db()):  # Settings › Sync and devices: the backend fetches
            self.b_sync.setToolTip("Asks your backend for new games now.")
            return
        online = [scope.ORIGIN_NAMES[o] for o in ("chess.com", "lichess") if sc.use[o]]
        off = [scope.ORIGIN_NAMES[o] for o in ("chess.com", "lichess") if not sc.use[o]]
        tip = f"Fetches your new games from {' and '.join(online)}." if online else \
            "chess.com and Lichess are both off in Settings."
        if online and off:
            tip += f" {' and '.join(off)} is off in Settings."
        self.b_sync.setToolTip(tip)

    # ------------------------------------------------------------------ import
    def _import(self, text: str, forced: str | None, source: str) -> None:
        con = db.db()
        new, dupes, unmatched = pgnio.import_text(con, text, db.usernames(), source, forced)
        msg = f"Imported {len(new)} new game(s)."
        if dupes:
            msg += f" {dupes} were already in the database."
        if unmatched and forced is None:
            msg += (f"\n\n{unmatched} game(s) didn't contain one of your usernames. Set your usernames in Settings, "
                    "or right-click the game and choose which side you played.")
        if not new and not dupes:
            msg = "No games found in that text. Check that it's PGN."
        counting = scope.counting_ids(con, new)
        if len(counting) < len(new):
            n = len(new) - len(counting)
            msg += (f"\n\n{n} of them don't count for training (Plan › Games that count), so they aren't analysed "
                    "automatically. Right-click one and choose Analyse again to analyse it anyway.")
        QMessageBox.information(self, "Import", msg)
        self.refresh()
        self.dataChanged.emit()
        if counting and db.get("auto_analyze") == "1":
            self.analyseRequested.emit(counting)

    def _paste(self) -> None:
        dlg = PasteDialog(self)
        if dlg.exec() == QDialog.Accepted and dlg.text.toPlainText().strip():
            self._import(dlg.text.toPlainText(), dlg.forced_color(), "pgn")

    def _open_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open PGN", "", "PGN files (*.pgn);;All files (*)")
        if path:
            with open(path, encoding="utf-8", errors="replace") as f:
                self._import(f.read(), None, "file")

    def _analyse_new(self) -> None:
        con = db.db()
        cond, params = scope.where(con)
        ids = [r[0] for r in con.execute(f"SELECT g.id FROM games g WHERE g.analyzed=0 AND {cond} "
                                         "ORDER BY g.date DESC", params)]
        if ids:
            self.analyseRequested.emit(ids)
            return
        shown, sparams = scope.Scope.load(con).visible("")
        other = con.execute(f"SELECT COUNT(*) FROM games WHERE analyzed=0 AND {shown}", sparams).fetchone()[0]
        QMessageBox.information(self, "Analyse", "All games that count are analysed already." + (
            f" {other} game{'s' if other != 1 else ''} that don't count aren't: right-click one and choose Analyse "
            "again to analyse it anyway." if other else ""))

    # ------------------------------------------------------------------ menu
    def _menu(self, pos) -> None:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        if not rows:
            return
        ids = [self._gid(r) for r in rows]
        con = db.db()
        marks = ",".join("?" * len(ids))
        left_out = {r[0] for r in con.execute(f"SELECT id FROM games WHERE id IN ({marks}) AND excluded=1", ids)}
        m = QMenu(self)
        a_open = m.addAction("Open")
        a_an = m.addAction("Analyse again")
        m.addSeparator()
        a_out = m.addAction("Leave out of training") if len(left_out) < len(ids) else None
        a_in = m.addAction("Count it again" if len(ids) == 1 else "Count them again") if left_out else None
        m.addSeparator()
        a_w = m.addAction("I was White")
        a_b = m.addAction("I was Black")
        a_n = m.addAction("Not my game")
        m.addSeparator()
        a_copy = m.addAction("Copy PGN")
        a_export = m.addAction("Export the game as PGN…" if len(ids) == 1 else f"Export {len(ids)} games as PGN…")
        m.addSeparator()
        a_web = m.addAction("Open on website")
        a_del = m.addAction(f"Delete {len(ids)} game(s)")
        act = m.exec(self.table.viewport().mapToGlobal(pos))
        if act is None:
            return
        if act in (a_out, a_in):
            self.set_left_out(ids, act is a_out)
        elif act == a_open:
            self.open_game(ids[0])
        elif act == a_copy:
            self._flush_notes()
            self.notice.emit(copy_games_pgn(ids))
        elif act == a_export:
            self.export_pgn(ids)
        elif act == a_an:
            self.analyseRequested.emit(ids)
        elif act in (a_w, a_b, a_n):
            color = {a_w: "white", a_b: "black", a_n: None}[act]
            for gid in ids:
                pgnio.update_color(con, gid, color)  # also recomputes accuracy and drill cards
            self.refresh()
            self.dataChanged.emit()
        elif act == a_web:
            url = con.execute("SELECT url FROM games WHERE id=?", (ids[0],)).fetchone()[0]
            if url:
                QDesktopServices.openUrl(QUrl(url))
        elif act == a_del:
            saved = db.delete_games(con, ids)
            self.refresh()
            self.dataChanged.emit()
            n = len(ids)

            def restore() -> None:
                db.restore_games(db.db(), saved)
                self.refresh()
                self.dataChanged.emit()
            self.undoable.emit(f"Deleted {n} game{'s' if n != 1 else ''} and {'their' if n != 1 else 'its'} "
                               "drill cards.", restore)

    def set_left_out(self, ids: list[int], out: bool) -> None:
        """Leave games out of training (or count them again). Their drill cards pause; nothing is deleted."""
        con = db.db()
        marks = ",".join("?" * len(ids))
        before = {r[0]: r[1] for r in con.execute(f"SELECT id, excluded FROM games WHERE id IN ({marks})", ids)}
        con.execute(f"UPDATE games SET excluded=? WHERE id IN ({marks})", [1 if out else None, *ids])
        con.commit()
        self.refresh()
        self.dataChanged.emit()
        n = len(ids)
        games = "the game" if n == 1 else f"{n} games"

        def undo() -> None:
            c = db.db()
            for gid, value in before.items():
                c.execute("UPDATE games SET excluded=? WHERE id=?", (value, gid))
            c.commit()
            self.refresh()
            self.dataChanged.emit()
        self.undoable.emit(f"Left {games} out of training. {'Its' if n == 1 else 'Their'} drill cards are paused."
                           if out else f"{games[0].upper()}{games[1:]} count{'s' if n == 1 else ''} again.", undo)

    def paste_pgn(self) -> None:
        self._paste()

    # ------------------------------------------------------------------ export
    def _selected_ids(self) -> list[int]:
        return [self._gid(r) for r in sorted({i.row() for i in self.table.selectedIndexes()})]

    def _shown_ids(self) -> list[int]:
        return [self._gid(r) for r in range(self.table.rowCount())]

    def _filter_text(self) -> str:
        bits = [self.SHOW[self.show_combo.currentIndex()].lower()] if self.show_combo.currentIndex() > 0 else []
        bits += [self.filter.currentText()] if self.filter.currentIndex() > 0 else []
        if self.search.text().strip():
            bits.append(f"search “{self.search.text().strip()}”")
        return " · ".join(bits)

    def _flush_notes(self) -> None:
        """Notes typed in an open game reach the database before it's exported."""
        for v in self.views:
            v.flush_notes()

    def export_pgn(self, ids: list[int] | None = None) -> None:
        """The export dialog for these games, or a choice of the selected games, the games shown and all games."""
        self._flush_notes()
        con = db.db()
        if ids is not None:
            n = len(ids)
            scopes = [game_scope(con, ids[0]) if n == 1 else Scope(f"The {n} selected games", ids)]
        else:
            scopes = []
            selected, shown = self._selected_ids(), self._shown_ids()
            if selected:
                scopes.append(Scope("The selected game" if len(selected) == 1 else
                                    f"The {len(selected)} selected games", selected))
            if self._filter_text() and shown:
                scopes.append(Scope("The game shown" if len(shown) == 1 else f"The {len(shown)} games shown", shown,
                                    self._filter_text()))
            scopes.append(all_games_scope(con))
        dlg = ExportDialog(scopes, self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.message:
            self.notice.emit(dlg.message)

    # ------------------------------------------------------------------ viewer
    def open_game(self, game_id: int, ply: int | None = None) -> GameView:
        view = GameView(game_id, self, ply)
        view.analyseRequested.connect(self.analyseRequested)
        view.changed.connect(self.dataChanged)
        view.notice.connect(self.notice)
        view.destroyed.connect(lambda *_: self.views.remove(view) if view in self.views else None)
        self.views.append(view)
        view.show()
        return view

    def open_game_at(self, game_id: int, pos: int) -> None:
        """Open a game at a position (the Continue card): pos is the number of moves played."""
        if db.db().execute("SELECT 1 FROM games WHERE id=?", (game_id,)).fetchone() is None:
            return
        view = self.open_game(game_id)
        view.go(pos)
        if view.notes.toPlainText().strip():
            view.tabs.setCurrentIndex(2)

    def game_analysed(self, game_id: int) -> None:
        for v in list(self.views):
            if v.game_id == game_id:
                v.load()


class GameView(QDialog):
    analyseRequested = Signal(list)
    changed = Signal()
    notice = Signal(str)  # a short message for the main window's toast

    def __init__(self, game_id: int, parent=None, start_ply: int | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        self.game_id = game_id
        self.resize(1240, 820)
        self.pos = 0
        self.focus_ply: int | None = None

        root = QHBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        split = QSplitter(Qt.Horizontal)
        root.addWidget(split)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 8, 0)
        self.board = BoardWidget()
        ll.addWidget(self.board, 1)
        nav = QHBoxLayout()
        for text, fn in (("⏮", lambda: self.go(0)), ("◀", lambda: self.go(self.pos - 1)),
                         ("▶", lambda: self.go(self.pos + 1)), ("⏭", lambda: self.go(len(self.boards) - 1)),
                         ("Flip", self._flip)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            nav.addWidget(b)
        ll.addLayout(nav)
        self.graph = EvalGraph()
        self.graph.setFixedHeight(130)
        self.graph.positionClicked.connect(self.go)
        ll.addWidget(self.graph)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(8, 0, 0, 0)
        self.header = QLabel()
        self.header.setObjectName("h2")
        self.header.setWordWrap(True)
        self.sub = QLabel()
        self.sub.setObjectName("muted")
        self.sub.setWordWrap(True)
        rl.addWidget(self.header)
        rl.addWidget(self.sub)
        row = QHBoxLayout()
        self.btn_copy = QPushButton("Copy PGN")
        self.btn_copy.setToolTip("Copy this game as PGN, with the boxes you ticked last time in Export (Ctrl Shift C)")
        self.btn_copy.clicked.connect(self.copy_pgn)
        row.addWidget(self.btn_copy)
        self.btn_export = QPushButton("Export PGN…")
        self.btn_export.setToolTip("Choose what goes into the PGN, then copy or save it (Ctrl S)")
        self.btn_export.clicked.connect(self.export_pgn)
        row.addWidget(self.btn_export)
        rule = QFrame()
        rule.setFrameShape(QFrame.Shape.VLine)
        rule.setStyleSheet(f"color: {theme.BORDER_STRONG};")
        row.addWidget(rule)
        self.btn_analyse = QPushButton("Analyse again")
        self.btn_analyse.clicked.connect(lambda: (self.analyseRequested.emit([self.game_id]),
                                                  self.detail.setText("Analysing… this view updates when it's done.")))
        row.addWidget(self.btn_analyse)
        self.btn_web = QPushButton("Open on website")
        self.btn_web.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.game["url"])))
        row.addWidget(self.btn_web)
        row.addStretch(1)
        rl.addLayout(row)
        self.hide_engine = QCheckBox("Hide engine (analyse it yourself first)")
        self.hide_engine.toggled.connect(self._render)
        rl.addWidget(self.hide_engine)
        self._done_timer = QTimer(self)  # puts "Copy PGN" and "Export PGN…" back after "Copied ✓" / "Saved ✓"
        self._done_timer.setSingleShot(True)
        self._done_timer.timeout.connect(lambda: (self.btn_copy.setText("Copy PGN"),
                                                  self.btn_export.setText("Export PGN…")))
        self.detail = QLabel()
        self.detail.setWordWrap(True)
        self.detail.setTextFormat(Qt.RichText)
        self.detail.setMinimumHeight(86)
        self.detail.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.detail.setStyleSheet(f"background: {theme.SURFACE}; border: 1px solid {theme.BORDER}; "
                                  "border-radius: 8px; padding: 10px;")
        rl.addWidget(self.detail)

        self.tabs = QTabWidget()
        self.moves_table = QTableWidget(0, 3)
        self.moves_table.setHorizontalHeaderLabels(["#", "White", "Black"])
        self.moves_table.verticalHeader().hide()
        self.moves_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.moves_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.moves_table.setShowGrid(False)
        self.moves_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.moves_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.moves_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.moves_table.cellClicked.connect(self._move_clicked)
        self.tabs.addTab(self.moves_table, "Moves")

        self.mist_table = QTableWidget(0, 4)
        self.mist_table.setHorizontalHeaderLabels(["Move", "", "Category (change it if wrong)", "Better was"])
        self.mist_table.verticalHeader().hide()
        self.mist_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.mist_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.mist_table.setShowGrid(False)
        self.mist_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.mist_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.mist_table.cellClicked.connect(self._mistake_clicked)
        self.tabs.addTab(self.mist_table, "My mistakes")

        notes_w = QWidget()
        nl = QVBoxLayout(notes_w)
        nl.setContentsMargins(0, 8, 0, 0)
        nh = QLabel("Write down what you thought during the game, where you were unsure and what you'd "
                    "play differently, before you look at the engine.")
        nh.setObjectName("muted")
        nh.setWordWrap(True)
        nl.addWidget(nh)
        self.notes = QPlainTextEdit()
        nl.addWidget(self.notes, 1)
        self.tabs.addTab(notes_w, "My notes")
        rl.addWidget(self.tabs, 1)
        split.addWidget(right)
        split.setSizes([700, 520])

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self._save_notes)
        self.notes.textChanged.connect(lambda: self._save_timer.start(700))

        for key, fn in ((Qt.Key_Left, lambda: self.go(self.pos - 1)), (Qt.Key_Right, lambda: self.go(self.pos + 1)),
                        (Qt.Key_Home, lambda: self.go(0)), (Qt.Key_End, lambda: self.go(len(self.boards) - 1))):
            QShortcut(QKeySequence(key), self, activated=fn)
        QShortcut(QKeySequence("Ctrl+Shift+C"), self).activated.connect(self.copy_pgn)
        QShortcut(QKeySequence("Ctrl+S"), self).activated.connect(self.export_pgn)

        self.load()
        if start_ply is not None:
            self.show_mistake(start_ply)

    # ------------------------------------------------------------------ data
    def load(self) -> None:
        con = db.db()
        self.game = con.execute("SELECT * FROM games WHERE id=?", (self.game_id,)).fetchone()
        g = chess.pgn.read_game(io.StringIO(self.game["pgn"]))
        board = g.board()
        self.boards = [board.copy()]
        self.moves: list[chess.Move] = []
        for mv in g.mainline_moves():
            self.moves.append(mv)
            board.push(mv)
            self.boards.append(board.copy())
        self.rows = {r["ply"]: r for r in con.execute("SELECT * FROM moves WHERE game_id=? ORDER BY ply",
                                                      (self.game_id,))}
        self.user = self.game["user_color"]
        gm = self.game
        welo = f" ({gm['user_elo' if self.user == 'white' else 'opp_elo']})" if gm["user_elo"] or gm["opp_elo"] else ""
        belo = f" ({gm['user_elo' if self.user == 'black' else 'opp_elo']})" if gm["user_elo"] or gm["opp_elo"] else ""
        self.setWindowTitle(f"{gm['white']} vs {gm['black']} · {gm['date']}")
        self.header.setText(f"{gm['white']}{welo} vs {gm['black']}{belo} · {gm['result']}")
        bits = [gm["date"], gm["time_class"] or "", gm["opening"] or ""]
        if gm["analyzed"] and self.user:
            bits.append(f"your accuracy {gm['accuracy']:.0f}%" if gm["accuracy"] is not None else "")
            bits.append(f"{gm['n_blunders']} blunders, {gm['n_mistakes']} mistakes, {gm['n_inacc']} inaccuracies")
        elif not gm["analyzed"]:
            bits.append("not analysed yet")
        self.sub.setText(" · ".join(b for b in bits if b))
        self.btn_web.setVisible(bool(gm["url"]))
        self.notes.blockSignals(True)
        self.notes.setPlainText(gm["notes"] or "")
        self.notes.blockSignals(False)
        if self.user == "black":
            self.board.orientation = chess.BLACK
        self._fill_moves()
        self._fill_mistakes()
        self._fill_graph()
        self.go(min(self.pos, len(self.boards) - 1) if self.pos else len(self.boards) - 1)

    def _mark(self, ply: int) -> str:
        r = self.rows.get(ply)
        return theme.JUDGEMENT_MARK.get(r["judgement"], "") if r is not None and r["judgement"] else ""

    def _fill_moves(self) -> None:
        t = self.moves_table
        t.setRowCount((len(self.moves) + 1) // 2)
        for ply, _mv in enumerate(self.moves):
            r, c = ply // 2, 1 + ply % 2
            if c == 1:
                t.setItem(r, 0, QTableWidgetItem(f"{r + 1}."))
            san = self.boards[ply].san(self.moves[ply])
            item = QTableWidgetItem(san + self._mark(ply))
            row = self.rows.get(ply)
            if row is not None and row["judgement"]:
                item.setForeground(QColor(theme.JUDGEMENT_COLOR[row["judgement"]]))
            t.setItem(r, c, item)

    def _fill_mistakes(self) -> None:
        t = self.mist_table
        items = [r for r in self.rows.values() if r["judgement"] in ("mistake", "blunder")
                 and (self.user is None or r["color"] == self.user)]
        t.setRowCount(len(items))
        self._mistake_plies = [r["ply"] for r in items]
        for i, r in enumerate(items):
            mv = QTableWidgetItem(move_label(r["ply"], r["san"], theme.JUDGEMENT_MARK[r["judgement"]]))
            mv.setForeground(QColor(theme.JUDGEMENT_COLOR[r["judgement"]]))
            t.setItem(i, 0, mv)
            t.setItem(i, 1, QTableWidgetItem(r["judgement"].capitalize()))
            combo = QComboBox()
            combo.addItems(plan.CATEGORIES)
            current = r["user_category"] or r["category"]
            if current in plan.CATEGORIES:
                combo.setCurrentText(current)
            combo.setToolTip(plan.CATEGORY_HELP.get(current, ""))
            combo.currentTextChanged.connect(lambda text, ply=r["ply"]: self._set_category(ply, text))
            t.setCellWidget(i, 2, combo)
            t.setItem(i, 3, QTableWidgetItem(r["best_san"] or ""))
        self.tabs.setTabText(1, f"My mistakes ({len(items)})")

    def _fill_graph(self) -> None:
        if not self.rows:
            self.graph.set_data([], [], {})
            return
        values = [analysis.win_pct(self.rows[0]["eval_before"])]
        labels = ["Start"]
        marks = {}
        for ply in range(len(self.moves)):
            r = self.rows.get(ply)
            if r is None:
                break
            values.append(analysis.win_pct(r["eval_after"]))
            labels.append(move_label(ply, r["san"], self._mark(ply)))
            if r["judgement"] and (self.user is None or r["color"] == self.user):
                marks[ply + 1] = r["judgement"]
        self.graph.set_data(values, labels, marks, self.pos)

    def _set_category(self, ply: int, text: str) -> None:
        con = db.db()
        auto = self.rows[ply]["category"]
        con.execute("UPDATE moves SET user_category=? WHERE game_id=? AND ply=?",
                    (None if text == auto else text, self.game_id, ply))
        con.commit()
        self.rows = {r["ply"]: r for r in con.execute("SELECT * FROM moves WHERE game_id=?", (self.game_id,))}
        self.changed.emit()

    def _save_notes(self) -> None:
        con = db.db()
        con.execute("UPDATE games SET notes=? WHERE id=?", (self.notes.toPlainText(), self.game_id))
        con.commit()

    def flush_notes(self) -> None:
        """Save notes still waiting for the typing pause, before an export reads them."""
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._save_notes()

    # ------------------------------------------------------------------ export
    def copy_pgn(self) -> None:
        self.flush_notes()
        self.notice.emit(copy_games_pgn([self.game_id]))
        self.btn_copy.setText("Copied ✓")
        self._done_timer.start(2000)

    def export_pgn(self) -> None:
        self.flush_notes()
        dlg = ExportDialog([game_scope(db.db(), self.game_id)], self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.message:
            self.notice.emit(dlg.message)
            self.btn_export.setText("Saved ✓")
            self._done_timer.start(2000)

    def closeEvent(self, e) -> None:
        self.flush_notes()
        pos = cast(int, self.pos)  # the move shown (this class's own pos, not QWidget.pos)
        if 0 < pos < len(self.boards) - 1 or self.notes.toPlainText().strip():  # Today offers to continue here
            db.put("continue", json.dumps({"kind": "game", "id": self.game_id, "pos": pos,
                                           "at": dt.datetime.now().isoformat(timespec="seconds")}))
        super().closeEvent(e)

    # ------------------------------------------------------------------ navigation
    def _flip(self) -> None:
        self.board.flip()

    def go(self, pos: int) -> None:
        self.pos = max(0, min(len(self.boards) - 1, pos))
        self.focus_ply = None
        self._render()

    def show_mistake(self, ply: int) -> None:
        self.pos = ply
        self.focus_ply = ply
        self._render()

    def _move_clicked(self, r: int, c: int) -> None:
        if c == 0:
            return
        ply = r * 2 + (c - 1)
        if ply < len(self.moves):
            self.go(ply + 1)

    def _mistake_clicked(self, r: int, _c: int) -> None:
        self.show_mistake(self._mistake_plies[r])

    def _render(self, *_args) -> None:
        hidden = self.hide_engine.isChecked()
        self.graph.hidden = hidden
        self.graph.set_current(self.pos)
        self.tabs.setTabEnabled(1, not hidden)
        arrows = []
        board = self.boards[self.pos]
        last = self.moves[self.pos - 1] if self.pos > 0 else None
        if self.focus_ply is not None:
            row = self.rows.get(self.focus_ply)
            mv = self.moves[self.focus_ply]
            last = self.moves[self.focus_ply - 1] if self.focus_ply > 0 else None
            if not hidden and row is not None:
                arrows.append(Arrow(mv.from_square, mv.to_square, PLAYED_ARROW))
                if row["best_uci"]:
                    best = chess.Move.from_uci(row["best_uci"])
                    arrows.append(Arrow(best.from_square, best.to_square, BEST_ARROW))
        elif not hidden and self.pos < len(self.moves):
            row = self.rows.get(self.pos)
            if row is not None and row["best_uci"]:
                best = chess.Move.from_uci(row["best_uci"])
                arrows.append(Arrow(best.from_square, best.to_square, INFO_ARROW))
        self.board.set_position(board, last, arrows)
        self._select_move_cell()
        self.detail.setText(self._describe(hidden))

    def _select_move_cell(self) -> None:
        ply = (self.focus_ply if self.focus_ply is not None else self.pos - 1)
        self.moves_table.blockSignals(True)
        if ply is None or ply < 0:
            self.moves_table.clearSelection()
        else:
            self.moves_table.setCurrentCell(ply // 2, 1 + ply % 2)
        self.moves_table.blockSignals(False)

    def _describe(self, hidden: bool) -> str:
        if not self.game["analyzed"]:
            return "This game isn't analysed yet. Press <b>Analyse again</b> to run the engine."
        if self.focus_ply is not None:
            r = self.rows[self.focus_ply]
            who = "White" if r["color"] == "white" else "Black"
            cat = r["user_category"] or r["category"]
            if hidden:
                return f"Position before {move_label(r['ply'], r['san'])}. What would you play here?"
            return (f"<b>{move_label(r['ply'], r['san'], theme.JUDGEMENT_MARK.get(r['judgement'], ''))}</b> "
                    f"{r['judgement']}, <b>{cat}</b>: {plan.CATEGORY_HELP.get(cat, '')}<br>"
                    f"<span style='color:{theme.GOOD_TEXT}'>Green arrow</span> = better for {who}: "
                    f"<b>{r['best_san']}</b>. Engine line: {r['best_line']}<br>"
                    f"<span style='color:{theme.SERIOUS}'>Red arrow</span> = what was played. "
                    f"Opponent's best answer: {r['reply_line'] or '–'}")
        if self.pos == 0:
            return "Start position. Use ◀ ▶ or the arrow keys, or click a move or the graph."
        ply = self.pos - 1
        r = self.rows.get(ply)
        if r is None:
            return ""
        label = move_label(ply, r["san"], self._mark(ply))
        if hidden:
            return f"<b>{label}</b>"
        ev = r["eval_after"]
        if abs(ev) >= analysis.MATE - 1000:
            ev_txt = "mate"
        else:
            ev_txt = f"{ev / 100:+.1f}"
        text = f"<b>{label}</b> · eval {ev_txt} (White's view)<br>"
        if r["uci"] == r["best_uci"]:
            text += "The engine's top choice."
        elif r["judgement"]:
            cat = r["user_category"] or r["category"]
            text += (f"<span style='color:{theme.JUDGEMENT_COLOR[r['judgement']]}'>{r['judgement'].capitalize()}"
                     f"</span>, <b>{cat}</b>. Better was <b>{r['best_san']}</b> ({r['best_line']}). "
                     f"Click it in 'My mistakes' to see the arrows.")
        else:
            text += f"Fine. Engine preferred {r['best_san']} (cost {r['win_drop']:.0f}% winning chances)."
        if self.pos < len(self.moves) and self.rows.get(self.pos) is not None and self.rows[self.pos]["best_san"]:
            text += f"<br><span style='color:{theme.TEXT_2}'>Blue arrow: engine's move in this position.</span>"
        return text
