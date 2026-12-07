"""Colours, fonts and the application style sheet."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QApplication

BG = "#1b1e23"
PANEL = "#23272e"
PANEL2 = "#2c313a"
BORDER = "#3a404b"
TEXT = "#e6e8eb"
MUTED = "#8b939e"
ACCENT = "#4fc3f7"
LCD = "#7fe3ff"
GOOD = "#66bb6a"
WARN = "#ffb74d"
BAD = "#ef5350"
DISPLAY_BG = "#13161b"

LOGO_SVG = Path(__file__).with_name("resources") / "benchy.svg"


def app_icon() -> QIcon:
    """Benchy's logo: window, taskbar and dialog icon."""
    return QIcon(str(LOGO_SVG))


def logo_pixmap(size: int) -> QPixmap:
    return app_icon().pixmap(size, size)

STATE_COLORS = {"connected": GOOD, "connecting": WARN, "disconnected": MUTED, "error": BAD}
STATE_TEXT = {"connected": "Connected", "connecting": "Connecting…", "disconnected": "Disconnected", "error": "Error"}

QSS = f"""
QMainWindow, QDialog {{ background: {BG}; }}
QToolTip {{ background: {PANEL2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px; }}
QMenuBar {{ background: {PANEL}; }}
QMenuBar::item:selected, QMenu::item:selected {{ background: {ACCENT}; color: #0b1a22; }}
QMenu {{ background: {PANEL}; border: 1px solid {BORDER}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 8px; }}
QToolBar {{ background: {PANEL}; border: none; border-bottom: 1px solid {BORDER}; spacing: 2px; padding: 3px; }}
QToolBar QToolButton {{ padding: 4px 8px; border-radius: 5px; }}
QToolBar QToolButton:hover {{ background: {PANEL2}; }}
QDockWidget {{ titlebar-close-icon: none; }}
QDockWidget::title {{ background: {PANEL}; padding: 6px; border-bottom: 1px solid {BORDER}; }}
QTreeWidget, QPlainTextEdit, QListWidget {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 6px; }}
QTreeWidget::item {{ padding: 3px 0; }}
QTreeWidget::item:selected {{ background: #2f4f60; color: {TEXT}; }}
QHeaderView::section {{ background: {PANEL}; color: {MUTED}; border: none; padding: 4px; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {PANEL2}; border: 1px solid {BORDER}; border-radius: 5px; padding: 4px 6px; min-height: 18px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ width: 16px; border: none; background: transparent; }}
QAbstractSpinBox::up-arrow {{ image: url(@ARROW_UP@); width: 9px; height: 9px; }}
QAbstractSpinBox::down-arrow, QComboBox::down-arrow {{ image: url(@ARROW_DOWN@); width: 9px; height: 9px; }}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {BORDER}; selection-background-color: {ACCENT}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {ACCENT}; }}
QPushButton {{ background: {PANEL2}; border: 1px solid {BORDER}; border-radius: 6px; padding: 6px 14px; }}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton:disabled {{ color: {MUTED}; }}
QPushButton[primary="true"] {{ background: {ACCENT}; color: #0b1a22; border: none; font-weight: bold; }}
QPushButton[primary="true"]:hover {{ background: #7dd3fa; }}
QToolButton {{ border-radius: 5px; padding: 3px; }}
QToolButton:hover {{ background: {PANEL2}; }}
QToolButton:checked {{ background: #2f4f60; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 8px; margin-top: 14px; padding: 10px 8px 8px 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {ACCENT}; font-weight: bold; }}
QStatusBar {{ background: {PANEL}; border-top: 1px solid {BORDER}; }}
QStatusBar QLabel {{ padding: 0 8px; }}
QTabBar::tab {{ background: {PANEL}; padding: 6px 14px; border-top-left-radius: 6px; border-top-right-radius: 6px; }}
QTabBar::tab:selected {{ background: {PANEL2}; color: {ACCENT}; }}
QMdiArea QTabBar::tab {{ min-width: 120px; }}
QSplitter::handle {{ background: {BORDER}; }}
QScrollBar:vertical {{ background: {PANEL}; width: 10px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 5px; min-height: 20px; }}
QLabel[muted="true"] {{ color: {MUTED}; }}
QLabel[heading="true"] {{ font-size: 15px; font-weight: bold; }}
QFrame#card {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 10px; }}
"""


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    roles = {
        QPalette.Window: BG, QPalette.WindowText: TEXT, QPalette.Base: PANEL2,
        QPalette.AlternateBase: PANEL, QPalette.Text: TEXT, QPalette.Button: PANEL2,
        QPalette.ButtonText: TEXT, QPalette.Highlight: ACCENT, QPalette.HighlightedText: "#0b1a22",
        QPalette.ToolTipBase: PANEL2, QPalette.ToolTipText: TEXT, QPalette.PlaceholderText: MUTED,
        QPalette.Link: ACCENT,
    }
    for role, color in roles.items():
        pal.setColor(role, QColor(color))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor(MUTED))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(MUTED))
    app.setPalette(pal)
    up, down = _arrow_files()
    app.setStyleSheet(QSS.replace("@ARROW_UP@", up).replace("@ARROW_DOWN@", down))


def _arrow_files() -> tuple[str, str]:
    """Render the small arrow images used by the style sheet."""
    import tempfile
    from pathlib import Path

    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPolygonF

    folder = Path(tempfile.gettempdir()) / "benchy-theme"
    folder.mkdir(exist_ok=True)
    paths = []
    for name, pts in (("up", [(1, 7), (5, 2), (9, 7)]), ("down", [(1, 3), (5, 8), (9, 3)])):
        pix = QPixmap(20, 20)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(MUTED))
        p.drawPolygon(QPolygonF([QPointF(x * 2, y * 2) for x, y in pts]))
        p.end()
        path = folder / f"arrow_{name}.png"
        pix.save(str(path))
        paths.append(path.as_posix())
    return paths[0], paths[1]


def mono_font(point_size: float = 10, bold: bool = False) -> QFont:
    font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
    font.setPointSizeF(point_size)
    font.setBold(bold)
    return font


def glyph_icon(glyph: str, color: str = TEXT, size: int = 64) -> QIcon:
    """Icon drawn from a unicode symbol (consistent on every OS)."""
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    font = QFont()
    font.setPixelSize(int(size * 0.78))
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor(color))
    p.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, glyph)
    p.end()
    return QIcon(pix)


def dot_icon(color: str, size: int = 14) -> QIcon:
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(QRectF(2, 2, size - 4, size - 4))
    p.end()
    return QIcon(pix)


def qbrush(color: str):
    from PySide6.QtGui import QBrush

    return QBrush(QColor(color))


def shape_icon(kind: str, color: str = TEXT, size: int = 64) -> QIcon:
    """Simple vector icons (no emoji fonts involved)."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPen, QPolygonF

    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(color)
    s = size
    if kind in ("play", "play_all"):
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        tris = [(0.22, 0.8)] if kind == "play" else [(0.08, 0.52), (0.42, 0.86)]
        for x0, x1 in tris:
            p.drawPolygon(QPolygonF([QPointF(s * x0, s * 0.18), QPointF(s * x1, s * 0.5), QPointF(s * x0, s * 0.82)]))
    elif kind == "stop":
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(s * 0.22, s * 0.22, s * 0.56, s * 0.56), s * 0.06, s * 0.06)
    elif kind == "plus":
        p.setPen(QPen(c, s * 0.12, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(s * 0.5, s * 0.18), QPointF(s * 0.5, s * 0.82))
        p.drawLine(QPointF(s * 0.18, s * 0.5), QPointF(s * 0.82, s * 0.5))
    elif kind == "gauge":
        p.setPen(QPen(c, s * 0.09, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(QRectF(s * 0.12, s * 0.16, s * 0.76, s * 0.76), 200 * 16, -220 * 16)
        p.drawLine(QPointF(s * 0.5, s * 0.56), QPointF(s * 0.72, s * 0.32))
        p.setBrush(c)
        p.drawEllipse(QPointF(s * 0.5, s * 0.56), s * 0.07, s * 0.07)
    elif kind == "power":
        p.setPen(QPen(c, s * 0.1, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(QRectF(s * 0.18, s * 0.2, s * 0.64, s * 0.64), 60 * 16, -300 * 16)
        p.drawLine(QPointF(s * 0.5, s * 0.12), QPointF(s * 0.5, s * 0.48))
    p.end()
    return QIcon(pix)
