"""Dark theme. Chart colours are the validated dark-mode steps of the reference palette."""
from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

PAGE = "#0f0f0f"
SURFACE = "#191919"
SURFACE_2 = "#222222"
TEXT = "#efefef"
TEXT_2 = "#9c9c9c"
GRID = "#303030"
AXIS = "#474747"
BORDER = "#2c2c2c"
ACCENT = "#338ced"

SERIES = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]

GOOD = "#0aac23"
GOOD_TEXT = "#53c556"
WARNING = "#fbb315"
SERIOUS = "#f18a59"
CRITICAL = "#dc3c3d"

JUDGEMENT_COLOR = {"inaccuracy": WARNING, "mistake": SERIOUS, "blunder": CRITICAL}
JUDGEMENT_MARK = {"inaccuracy": "?!", "mistake": "?", "blunder": "??"}

TIME_CLASS_COLOR = {  # fixed per entity, never by rank
    "rapid": SERIES[0],
    "blitz": SERIES[1],
    "classical": SERIES[2],
    "daily": SERIES[3],
    "bullet": SERIES[4],
}

QSS = f"""
QWidget {{ color: {TEXT}; font-family: "Segoe UI"; font-size: 10pt; }}
QMainWindow, QDialog {{ background: {PAGE}; }}
QTabWidget::pane {{ border: none; background: {PAGE}; }}
QTabBar {{ background: {PAGE}; }}
QTabBar::tab {{ background: transparent; color: {TEXT_2}; padding: 10px 18px; border: none;
               border-bottom: 2px solid transparent; font-size: 10.5pt; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
QTabBar::tab:hover {{ color: {TEXT}; }}
QFrame#card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px; }}
QLabel {{ background: transparent; }}
QLabel#h1 {{ font-size: 18pt; font-weight: 600; }}
QLabel#h2 {{ font-size: 12pt; font-weight: 600; }}
QLabel#muted {{ color: {TEXT_2}; }}
QLabel#big {{ font-size: 22pt; font-weight: 600; }}
QPushButton {{ background: {SURFACE_2}; border: 1px solid #333; border-radius: 6px; padding: 6px 14px; }}
QPushButton:hover {{ background: #2b2b2b; border-color: #444; }}
QPushButton:pressed {{ background: #333; }}
QPushButton:disabled {{ color: #666; }}
QPushButton#primary {{ background: {ACCENT}; border-color: {ACCENT}; color: white; font-weight: 600; }}
QPushButton#primary:hover {{ background: #4a9af0; }}
QPushButton#flat {{ background: transparent; border: none; color: {ACCENT}; padding: 2px 4px; }}
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {SURFACE_2}; border: 1px solid #333; border-radius: 6px; padding: 5px 8px;
    selection-background-color: {ACCENT}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{ background: {SURFACE_2}; border: 1px solid #333; selection-background-color: {ACCENT}; }}
QTableView, QTableWidget, QListWidget {{ background: {SURFACE}; alternate-background-color: #1d1d1d;
    border: 1px solid {BORDER}; border-radius: 8px; gridline-color: {GRID};
    selection-background-color: #24456b; selection-color: {TEXT}; }}
QHeaderView::section {{ background: {SURFACE}; color: {TEXT_2}; border: none; border-bottom: 1px solid {GRID};
    padding: 6px; font-weight: 600; }}
QTableCornerButton::section {{ background: {SURFACE}; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #3a3a3a; border-radius: 5px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: #3a3a3a; border-radius: 5px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QCheckBox {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 4px; border: 1px solid #555; background: {SURFACE_2}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: none; }}
QProgressBar {{ background: {SURFACE_2}; border: none; border-radius: 4px; height: 8px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}
QToolTip {{ background: #262626; color: {TEXT}; border: 1px solid #3a3a3a; padding: 6px; }}
QSplitter::handle {{ background: {PAGE}; }}
QMenu {{ background: {SURFACE_2}; border: 1px solid #333; }}
QMenu::item:selected {{ background: {ACCENT}; }}
"""


def apply(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(PAGE))
    pal.setColor(QPalette.WindowText, QColor(TEXT))
    pal.setColor(QPalette.Base, QColor(SURFACE_2))
    pal.setColor(QPalette.AlternateBase, QColor(SURFACE))
    pal.setColor(QPalette.Text, QColor(TEXT))
    pal.setColor(QPalette.Button, QColor(SURFACE_2))
    pal.setColor(QPalette.ButtonText, QColor(TEXT))
    pal.setColor(QPalette.Highlight, QColor(ACCENT))
    pal.setColor(QPalette.HighlightedText, QColor("white"))
    pal.setColor(QPalette.ToolTipBase, QColor("#262626"))
    pal.setColor(QPalette.ToolTipText, QColor(TEXT))
    pal.setColor(QPalette.PlaceholderText, QColor("#777"))
    app.setPalette(pal)
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(QSS)
