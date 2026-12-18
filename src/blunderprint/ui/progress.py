"""Progress: rating, accuracy and blunder trends, recurring mistake types, openings."""
from __future__ import annotations

from html import escape

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import db, plan, scope, stats
from . import theme
from .charts import HBarChart, LineChart, StatTile, card
from .games import move_label, num_item

RANGES = [("Last 20 games", 20), ("Last 50 games", 50), ("Last 100 games", 100), ("All games", None)]


class ProgressTab(QWidget):
    openGame = Signal(int, int)
    openScope = Signal()  # Plan › Games that count

    def __init__(self, parent=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(24, 16, 24, 24)
        lay.setSpacing(16)

        line = QFrame()
        line.setObjectName("accentCard")
        ll = QHBoxLayout(line)
        ll.setContentsMargins(16, 10, 16, 10)
        ll.setSpacing(12)
        self.scope_text = QLabel()
        self.scope_text.setWordWrap(True)
        self.scope_text.setTextFormat(Qt.TextFormat.RichText)
        self.scope_text.setStyleSheet("background: transparent;")
        change = QPushButton("Change in Plan")
        change.setObjectName("flat")
        change.setStyleSheet("font-weight: 600;")
        change.clicked.connect(self.openScope.emit)
        ll.addWidget(self.scope_text, 1)
        ll.addWidget(change)
        lay.addWidget(line)

        filters = QHBoxLayout()
        self.tc = QComboBox()
        self.tc.addItems(["All types", "rapid", "blitz", "bullet", "classical", "daily"])
        self.range = QComboBox()
        self.range.addItems([r[0] for r in RANGES])
        for w in (self.tc, self.range):
            w.currentIndexChanged.connect(self.refresh)
            filters.addWidget(w)
        filters.addStretch(1)
        lay.addLayout(filters)

        tiles = QHBoxLayout()
        self.t_games = StatTile("Games analysed")
        self.t_acc = StatTile("Accuracy")
        self.t_blunders = StatTile("Blunders per game")
        self.t_score = StatTile("Score")
        self.t_rating = StatTile("Current rating")
        for t in (self.t_games, self.t_acc, self.t_blunders, self.t_score, self.t_rating):
            tiles.addWidget(t)
        lay.addLayout(tiles)

        grid = QGridLayout()
        grid.setSpacing(16)
        c, l = card("Rating over time", "Your rating after each game that counts, per time control")
        self.rating = LineChart(min_height=230)
        l.addWidget(self.rating)
        grid.addWidget(c, 0, 0)
        c, l = card("Errors per game", "Rolling average over 10 games. Down is good.")
        self.errors = LineChart(min_height=230, y_min=0)
        l.addWidget(self.errors)
        grid.addWidget(c, 0, 1)
        c, l = card("Accuracy", "Rolling average over 10 games (Lichess-style accuracy)")
        self.accuracy = LineChart(min_height=230, y_suffix="%")
        l.addWidget(self.accuracy)
        grid.addWidget(c, 1, 0)
        c, l = card("Your mistake types", "Mistakes and blunders in the games that count. Your training focus comes "
                                          "from this.")
        self.cats = HBarChart()
        l.addWidget(self.cats)
        l.addStretch(1)
        grid.addWidget(c, 1, 1)
        c, l = card("When it goes wrong", "Mistakes and blunders by game phase")
        self.phases = HBarChart()
        l.addWidget(self.phases)
        l.addStretch(1)
        grid.addWidget(c, 2, 0)
        c, l = card("Pieces you hang", "Pieces lost to 'Hung a piece' errors")
        self.pieces = HBarChart()
        self.pieces.empty_text = "No hung pieces in these games"
        l.addWidget(self.pieces)
        l.addStretch(1)
        grid.addWidget(c, 2, 1)
        c, l = card("Training time, last 28 days", "Minutes per area from the Today tab")
        self.areas = HBarChart()
        self.areas.empty_text = "Nothing logged yet"
        l.addWidget(self.areas)
        l.addStretch(1)
        grid.addWidget(c, 3, 0)
        c, l = card("Openings", "Score and errors per opening, most played first")
        self.openings = QTableWidget(0, 6)
        self.openings.setHorizontalHeaderLabels(["Side", "Opening", "Games", "Score", "Accuracy", "Blunders/game"])
        self._table_style(self.openings, stretch=1)
        self.openings.setMinimumHeight(240)
        l.addWidget(self.openings)
        grid.addWidget(c, 3, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)

        c, l = card("Recent mistakes and blunders", "Double-click one to open it in the game")
        self.recent = QTableWidget(0, 6)
        self.recent.setHorizontalHeaderLabels(["Date", "Opponent", "Move", "Category", "Better was", "Phase"])
        self._table_style(self.recent, stretch=3)
        self.recent.setMinimumHeight(300)
        self.recent.doubleClicked.connect(self._open_recent)
        l.addWidget(self.recent)
        lay.addWidget(c)

    @staticmethod
    def _table_style(t: QTableWidget, stretch: int) -> None:
        t.verticalHeader().hide()
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setShowGrid(False)
        t.setAlternatingRowColors(True)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        t.horizontalHeader().setSectionResizeMode(stretch, QHeaderView.Stretch)

    # ------------------------------------------------------------------ data
    def refresh(self) -> None:
        con = db.db()
        head, rest = scope.summary(con)
        self.scope_text.setText(f"<b>{escape(head)}</b> <span style='color:{theme.TEXT_2}'>{escape(rest)}</span>")
        tc = "all" if self.tc.currentIndex() == 0 else self.tc.currentText()
        last = RANGES[self.range.currentIndex()][1]
        games = stats.user_games(con, tc, last)
        analysed = [g for g in games if g["analyzed"]]
        all_analysed = stats.user_games(con, tc, None, analyzed_only=True)

        # tiles: this window vs the same-sized window before it
        n = len(analysed)
        prev = all_analysed[-2 * n:-n] if n and len(all_analysed) >= 2 * n else []
        self.t_games.set(str(n), f"of {len(games)} games in range")

        def avg(rows, key):
            vals = [r[key] for r in rows if r[key] is not None]
            return sum(vals) / len(vals) if vals else None

        acc, acc_prev = avg(analysed, "accuracy"), avg(prev, "accuracy")
        if acc is None:
            self.t_acc.set("–")
        elif acc_prev is None:
            self.t_acc.set(f"{acc:.0f}%", "average")
        else:
            d = acc - acc_prev
            self.t_acc.set(f"{acc:.0f}%", f"{'▲' if d >= 0 else '▼'} {abs(d):.1f} vs previous {n}", d >= 0)
        bl, bl_prev = avg(analysed, "n_blunders"), avg(prev, "n_blunders")
        if bl is None:
            self.t_blunders.set("–")
        elif bl_prev is None:
            self.t_blunders.set(f"{bl:.1f}", "average")
        else:
            d = bl - bl_prev
            self.t_blunders.set(f"{bl:.1f}", f"{'▼' if d <= 0 else '▲'} {abs(d):.1f} vs previous {n}", d <= 0)
        decided = [g for g in games if g["user_result"]]
        if decided:
            score = sum(1 if g["user_result"] == "win" else 0.5 if g["user_result"] == "draw" else 0 for g in decided)
            wins = sum(1 for g in decided if g["user_result"] == "win")
            self.t_score.set(f"{100 * score / len(decided):.0f}%", f"{wins} wins in {len(decided)} games")
        else:
            self.t_score.set("–")
        rated = [g for g in games if g["user_elo"]]
        if rated:
            lastg = rated[-1]
            first = rated[0]
            d = lastg["user_elo"] - first["user_elo"]
            self.t_rating.set(str(lastg["user_elo"]), f"{lastg['time_class']} · {'+' if d >= 0 else ''}{d} in range",
                              d >= 0 if len(rated) > 1 else None)
        else:
            self.t_rating.set("–")

        # rating series: colour fixed per time class
        series = []
        for cls, pts in sorted(stats.rating_series(con, tc, last).items(),
                               key=lambda kv: list(theme.TIME_CLASS_COLOR).index(kv[0])
                               if kv[0] in theme.TIME_CLASS_COLOR else 99):
            series.append({"name": cls.capitalize(), "color": theme.TIME_CLASS_COLOR.get(cls, theme.SERIES[6]),
                           "points": pts})
        self.rating.set_data(series)

        # rolling errors and accuracy, x = game number
        b = stats.rolling([g["n_blunders"] or 0 for g in analysed])
        m = stats.rolling([g["n_mistakes"] or 0 for g in analysed])
        labels = [f"Game {i + 1} · {stats.short_date(g['date'])}" for i, g in enumerate(analysed)]
        self.errors.set_data([
            {"name": "Blunders", "color": theme.SERIES[0], "points": [(i, v, labels[i]) for i, v in enumerate(b)]},
            {"name": "Mistakes", "color": theme.SERIES[1], "points": [(i, v, labels[i]) for i, v in enumerate(m)]},
        ] if analysed else [])
        accs = [(i, g["accuracy"]) for i, g in enumerate(analysed) if g["accuracy"] is not None]
        acc_roll = stats.rolling([a for _, a in accs])
        self.accuracy.set_data([{"name": "Accuracy", "color": theme.SERIES[0],
                                 "points": [(accs[k][0], v, labels[accs[k][0]]) for k, v in enumerate(acc_roll)]}]
                               if accs else [])

        rows = stats.mistake_rows(con, [g["id"] for g in analysed])
        total = len(rows) or 1
        cats = stats.category_counts(rows)
        self.cats.set_data([(c, k, f"{k} of {len(rows)} errors ({100 * k / total:.0f}%). {plan.CATEGORY_HELP.get(c, '')}")
                            for c, k in cats.most_common()])
        ph = stats.phase_counts(rows)
        self.phases.set_data([(p.capitalize(), ph.get(p, 0), f"{ph.get(p, 0)} errors")
                              for p in ("opening", "middlegame", "endgame") if rows])
        hp = stats.hung_pieces(rows)
        self.pieces.set_data([(p.capitalize(), k, f"{k} times") for p, k in hp.most_common()])
        am = stats.area_minutes(con)
        self.areas.set_data([(a, k, f"{k} min ({k / 60:.1f} h)") for a, k in am.most_common()])

        ops = stats.opening_stats(games)
        self.openings.setSortingEnabled(False)
        self.openings.setRowCount(len(ops))
        for i, o in enumerate(ops):
            self.openings.setItem(i, 0, QTableWidgetItem(o["color"].capitalize()))
            self.openings.setItem(i, 1, QTableWidgetItem(o["opening"]))
            self.openings.setItem(i, 2, num_item(o["games"]))
            self.openings.setItem(i, 3, num_item(o["score"], f"{o['score']:.0f}%" if o["score"] is not None else None))
            self.openings.setItem(i, 4, num_item(o["accuracy"], f"{o['accuracy']:.0f}%" if o["accuracy"] is not None else None))
            self.openings.setItem(i, 5, num_item(o["blunders"], f"{o['blunders']:.1f}" if o["blunders"] is not None else None))
        self.openings.setSortingEnabled(True)

        recent = list(reversed(rows))[:40]
        self.recent.setRowCount(len(recent))
        for i, r in enumerate(recent):
            d = QTableWidgetItem(r["date"])
            d.setData(Qt.UserRole, (r["game_id"], r["ply"]))
            self.recent.setItem(i, 0, d)
            self.recent.setItem(i, 1, QTableWidgetItem(r["opponent"] or ""))
            mv = QTableWidgetItem(move_label(r["ply"], r["san"], theme.JUDGEMENT_MARK.get(r["judgement"], "")))
            mv.setForeground(QColor(theme.JUDGEMENT_COLOR.get(r["judgement"], theme.TEXT)))
            self.recent.setItem(i, 2, mv)
            self.recent.setItem(i, 3, QTableWidgetItem(r["cat"] or ""))
            self.recent.setItem(i, 4, QTableWidgetItem(r["best_san"] or ""))
            self.recent.setItem(i, 5, QTableWidgetItem((r["phase"] or "").capitalize()))

    def _open_recent(self, idx) -> None:
        gid, ply = self.recent.item(idx.row(), 0).data(Qt.UserRole)
        self.openGame.emit(gid, ply)
