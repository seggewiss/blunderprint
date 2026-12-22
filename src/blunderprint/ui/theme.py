"""Dark theme. Chart colours are the validated dark-mode steps of the reference palette."""
from __future__ import annotations

import html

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
BORDER_STRONG = "#3a3a3a"
ACCENT = "#338ced"
ACCENT_STRONG = "#1f6fc9"  # button fills: white text on it passes 4.5:1
ACCENT_TEXT = "#6aabf1"    # accent-coloured text on dark surfaces
ACCENT_SOFT = "#1b2b40"
ACCENT_LINE = "#24456b"
ACCENT_DEEP = "#13202f"
GOOD_SOFT = "#173a22"
CRITICAL_SOFT = "#3d1a1a"   # the panel of a missed card
CRITICAL_TEXT = "#ff8d8d"   # red text on dark surfaces (on CRITICAL_SOFT too)
CRITICAL_LINE = "#6b3a3a"
LAST_MOVE = ("#cdd26a", "#aaa23b")  # the board's last-move squares, light and dark (board.py)

SERIES = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]

GOOD = "#0aac23"
GOOD_TEXT = "#53c556"
WARNING = "#fbb315"
WARNING_SOFT = "#3a2f12"   # the panel of a sound move that isn't the best
WARNING_LINE = "#6b5418"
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
QPushButton#primary {{ background: {ACCENT_STRONG}; border-color: {ACCENT_STRONG}; color: white; font-weight: 600; }}
QPushButton#primary:hover {{ background: #2a7bd6; border-color: #2a7bd6; }}
QPushButton#primary:disabled {{ background: {SURFACE_2}; border-color: #333; color: #666; }}
QPushButton#flat {{ background: transparent; border: none; color: {ACCENT_TEXT}; padding: 2px 4px; }}
QPushButton#flat:hover {{ color: #9cc8f6; }}
QPushButton#ghost {{ background: transparent; border: 1px solid {BORDER_STRONG}; }}
QPushButton#ghost:hover {{ background: #262626; }}
QPushButton#big {{ background: {ACCENT_STRONG}; border-color: {ACCENT_STRONG}; color: white; font-weight: 600;
    font-size: 11.5pt; padding: 10px 26px; border-radius: 8px; }}
QPushButton#big:hover {{ background: #2a7bd6; border-color: #2a7bd6; }}
QWidget#rail {{ background: {PAGE}; border-right: 1px solid {BORDER}; }}
QPushButton#nav {{ background: transparent; border: none; border-radius: 8px; padding: 0 12px; min-height: 40px;
    text-align: left; color: {TEXT_2}; font-size: 10.5pt; }}
QPushButton#nav:hover {{ background: #1a1a1a; color: {TEXT}; }}
QPushButton#nav:checked {{ background: {ACCENT_SOFT}; color: {TEXT}; }}
QPushButton#search {{ background: {SURFACE_2}; border: 1px solid {BORDER_STRONG}; border-radius: 8px; color: {TEXT_2};
    text-align: left; padding: 0 12px; min-height: 34px; }}
QPushButton#search:hover {{ border-color: #4a4a4a; color: {TEXT}; }}
QLabel#keycap {{ color: {TEXT_2}; border: 1px solid {BORDER_STRONG}; border-radius: 4px; padding: 1px 6px;
    font-size: 8.5pt; }}
QLabel#badge {{ background: {ACCENT_SOFT}; color: {ACCENT_TEXT}; border-radius: 9px; padding: 1px 8px;
    font-size: 8.5pt; font-weight: 600; }}
QLabel#badgeMuted {{ background: {SURFACE_2}; color: {TEXT_2}; border-radius: 9px; padding: 1px 8px;
    font-size: 8.5pt; font-weight: 600; }}
QLabel#badgeGood {{ background: {GOOD_SOFT}; color: {GOOD_TEXT}; border-radius: 9px; padding: 1px 8px;
    font-size: 8.5pt; font-weight: 600; }}
QLabel#badgeCritical {{ background: {CRITICAL_SOFT}; color: {CRITICAL_TEXT}; border-radius: 9px; padding: 1px 8px;
    font-size: 8.5pt; font-weight: 600; }}
QLabel#badgeWarning {{ background: {WARNING_SOFT}; color: {WARNING}; border-radius: 9px; padding: 1px 8px;
    font-size: 8.5pt; font-weight: 600; }}
QFrame#syncState {{ background: {SURFACE_2}; border: none; border-radius: 8px; }}
QPushButton#danger {{ background: transparent; border: none; color: {CRITICAL_TEXT}; padding: 6px 10px; }}
QPushButton#danger:hover {{ background: {CRITICAL_SOFT}; }}
QLabel#kicker {{ color: {ACCENT_TEXT}; font-size: 9pt; font-weight: 600; }}
QPushButton#segment {{ background: transparent; border: 1px solid {BORDER_STRONG}; border-radius: 8px;
    padding: 7px 14px; color: {TEXT_2}; }}
QPushButton#segment:hover {{ color: {TEXT}; }}
QPushButton#segment:checked {{ background: {ACCENT_SOFT}; border-color: {ACCENT_LINE}; color: {TEXT}; font-weight: 600; }}
QPushButton#dayTile {{ background: {SURFACE_2}; border: 1px solid {SURFACE_2}; border-radius: 8px; padding: 6px 2px;
    color: {TEXT_2}; font-size: 9pt; }}
QPushButton#dayTile:hover {{ border-color: {BORDER_STRONG}; color: {TEXT}; }}
QPushButton#dayTileToday {{ background: {SURFACE_2}; border: 1px solid {ACCENT_TEXT}; border-radius: 8px;
    padding: 6px 2px; color: {TEXT}; font-size: 9pt; font-weight: 600; }}
QFrame#hero {{ background: {ACCENT_DEEP}; border: 1px solid {ACCENT_LINE}; border-radius: 12px; }}
QFrame#accentCard {{ background: {ACCENT_SOFT}; border: 1px solid {ACCENT_LINE}; border-radius: 12px; }}
QFrame#taskRow {{ background: {SURFACE_2}; border: 1px solid {SURFACE_2}; border-radius: 8px; }}
QFrame#taskRowActive {{ background: {ACCENT_SOFT}; border: 1px solid {ACCENT_LINE}; border-radius: 8px; }}
QFrame#toast {{ background: {SURFACE_2}; border: 1px solid {BORDER_STRONG}; border-radius: 8px; }}
QFrame#panel {{ background: {PAGE}; border-left: 1px solid {BORDER}; }}
QFrame#topbar {{ background: {PAGE}; }}
QListWidget#palette {{ background: {SURFACE}; border: none; }}
QListWidget#palette::item {{ padding: 0; border-radius: 6px; }}
QListWidget#palette::item:selected {{ background: {ACCENT_SOFT}; color: {TEXT}; }}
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


SPAN_COLOR = {"good": GOOD_TEXT, "warning": WARNING, "serious": SERIOUS, "critical": CRITICAL, "muted": TEXT_2,
              "accent": ACCENT}


def spans_html(spans) -> str:
    """Styled text from the core (phone.spans: [style, text] pairs) as rich text, in this theme's colours."""
    out = []
    for style, text in spans:
        words = style.split()
        piece = html.escape(text).replace("\n", "<br>")
        if "b" in words:
            piece = f"<b>{piece}</b>"
        color = next((SPAN_COLOR[w] for w in words if w in SPAN_COLOR), None)
        out.append(f"<span style='color:{color}'>{piece}</span>" if color else piece)
    return "".join(out)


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
