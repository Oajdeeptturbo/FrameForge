"""Obsidian Studio dark theme, color palette, QSS stylesheet, and painted icons."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtSvg import QSvgRenderer

# App Identity & Watermark
APP_NAME = "FrameForge"
APP_VERSION = "1.0.0-beta"
APP_WATERMARK = "Oajdeept || SingedBeet"
APP_GITHUB_URL = "https://github.com/Oajdeeptturbo/FrameForge"
APP_BETA_NOTICE = (
    "This is a solo project currently in BETA, so some bugs may occur. "
    "Please report any issues on the Git page and allow FrameForge in your Antivirus if blocked."
)

# Color Palette — Obsidian Studio Dark
BG_BASE = "#090B10"
BG_SIDEBAR = "#0D1017"
BG_SURFACE = "#121620"
BG_CARD = "#161B26"
BG_ELEVATED = "#1C2230"
BG_INPUT = "#0E121A"
BORDER = "#232B3B"
BORDER_LIGHT = "#2F3A50"

TEXT_PRIMARY = "#F1F5F9"
TEXT_SECONDARY = "#94A3B8"
TEXT_MUTED = "#64748B"

ACCENT_CYAN = "#00D4FF"
ACCENT_CYAN_DARK = "#00A3C4"
ACCENT_VIOLET = "#7C5CFF"
ACCENT_EMERALD = "#10B981"
ACCENT_AMBER = "#F59E0B"
ACCENT_ROSE = "#F43F5E"


STUDIO_QSS = f"""
* {{
    font-family: "Segoe UI", "Inter", system-ui, sans-serif;
    font-size: 13px;
    color: {TEXT_PRIMARY};
    outline: none;
}}

QMainWindow, QWidget#RootCanvas {{
    background-color: {BG_BASE};
}}

/* Top Header Bar */
QFrame#TopBar {{
    background-color: {BG_SIDEBAR};
    border-bottom: 1px solid {BORDER};
}}

/* Sidebar */
QFrame#Sidebar {{
    background-color: {BG_SIDEBAR};
    border-right: 1px solid {BORDER};
}}

QPushButton#NavBtn {{
    background-color: transparent;
    color: {TEXT_SECONDARY};
    border: 1px solid transparent;
    border-radius: 9px;
    padding: 9px 12px;
    text-align: left;
    font-weight: 500;
    font-size: 13px;
}}
QPushButton#NavBtn:hover {{
    background-color: {BG_CARD};
    color: {TEXT_PRIMARY};
}}
QPushButton#NavBtn:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 rgba(0, 212, 255, 0.16), stop:1 rgba(124, 92, 255, 0.12));
    color: {TEXT_PRIMARY};
    border: 1px solid rgba(0, 212, 255, 0.42);
    font-weight: 600;
}}

QLabel#NavSection {{
    color: {TEXT_MUTED};
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1.2px;
    padding: 10px 12px 4px 12px;
}}

/* Cards & Panels */
QFrame#Card {{
    background-color: {BG_CARD};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}
QFrame#SubCard {{
    background-color: {BG_SURFACE};
    border: 1px solid {BORDER};
    border-radius: 10px;
}}
QFrame#DropZone {{
    background-color: {BG_SURFACE};
    border: 1.5px dashed {BORDER_LIGHT};
    border-radius: 14px;
}}
QFrame#DropZone[dragActive="true"] {{
    background-color: rgba(0, 212, 255, 0.08);
    border: 1.5px dashed {ACCENT_CYAN};
}}
QFrame#CommandDock {{
    background-color: {BG_SIDEBAR};
    border-top: 1px solid {BORDER};
}}

/* Labels */
QLabel#PageTitle {{
    font-size: 22px;
    font-weight: 700;
    color: {TEXT_PRIMARY};
}}
QLabel#PageSubtitle {{
    font-size: 12.5px;
    color: {TEXT_SECONDARY};
}}
QLabel#CardTitle {{
    font-size: 14px;
    font-weight: 600;
    color: {TEXT_PRIMARY};
}}
QLabel#MutedLabel {{
    color: {TEXT_SECONDARY};
    font-size: 12px;
}}
QLabel#TinyLabel {{
    color: {TEXT_MUTED};
    font-size: 11px;
}}
QLabel#StatValue {{
    font-size: 22px;
    font-weight: 700;
    color: {ACCENT_CYAN};
}}
QLabel#BrandTitle {{
    font-size: 16px;
    font-weight: 800;
    letter-spacing: 0.4px;
    color: {TEXT_PRIMARY};
}}

/* Buttons */
QPushButton {{
    background-color: {BG_ELEVATED};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_LIGHT};
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 500;
}}
QPushButton:hover {{
    background-color: #242C3D;
    border-color: #3B4963;
}}
QPushButton:pressed {{
    background-color: #181E2B;
}}
QPushButton:disabled {{
    background-color: {BG_SURFACE};
    color: {TEXT_MUTED};
    border-color: {BORDER};
}}

QPushButton#PrimaryBtn {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {ACCENT_CYAN}, stop:1 {ACCENT_VIOLET});
    color: #06090F;
    border: none;
    border-radius: 8px;
    padding: 8px 18px;
    font-weight: 700;
}}
QPushButton#PrimaryBtn:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #33DDFF, stop:1 #9175FF);
}}
QPushButton#PrimaryBtn:disabled {{
    background: {BG_ELEVATED};
    color: {TEXT_MUTED};
}}

QPushButton#AccentBtn {{
    background-color: rgba(0, 212, 255, 0.14);
    color: {ACCENT_CYAN};
    border: 1px solid rgba(0, 212, 255, 0.45);
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
}}
QPushButton#AccentBtn:hover {{
    background-color: rgba(0, 212, 255, 0.24);
}}

QPushButton#SuccessBtn {{
    background-color: rgba(16, 185, 129, 0.16);
    color: #34D399;
    border: 1px solid rgba(16, 185, 129, 0.45);
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
}}
QPushButton#SuccessBtn:hover {{
    background-color: rgba(16, 185, 129, 0.26);
}}

QPushButton#DangerBtn {{
    background-color: rgba(244, 63, 94, 0.15);
    color: #FB7185;
    border: 1px solid rgba(244, 63, 94, 0.45);
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
}}
QPushButton#DangerBtn:hover {{
    background-color: rgba(244, 63, 94, 0.26);
}}

QPushButton#PresetChip {{
    background-color: {BG_SURFACE};
    color: {TEXT_SECONDARY};
    border: 1px solid {BORDER};
    border-radius: 16px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 500;
}}
QPushButton#PresetChip:hover {{
    color: {TEXT_PRIMARY};
    border-color: {ACCENT_CYAN};
    background-color: rgba(0, 212, 255, 0.1);
}}
QPushButton#PresetChip:checked {{
    color: {ACCENT_CYAN};
    border-color: {ACCENT_CYAN};
    background-color: rgba(0, 212, 255, 0.16);
    font-weight: 600;
}}

/* Inputs */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background-color: {BG_INPUT};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px 10px;
    selection-background-color: rgba(0, 212, 255, 0.35);
}}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus,
QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border: 1px solid {ACCENT_CYAN};
}}
QComboBox::drop-down {{
    border: none;
    width: 24px;
}}
QComboBox::down-arrow {{
    image: none;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid {TEXT_SECONDARY};
    margin-right: 8px;
}}
QComboBox QAbstractItemView {{
    background-color: {BG_CARD};
    border: 1px solid {BORDER_LIGHT};
    selection-background-color: rgba(0, 212, 255, 0.22);
    selection-color: {TEXT_PRIMARY};
    padding: 4px;
}}

QPlainTextEdit#CodeBox, QLineEdit#CodeLine {{
    font-family: "Cascadia Code", "Consolas", "Courier New", monospace;
    font-size: 12px;
    background-color: #07090D;
    color: #7DD3FC;
    border: 1px solid {BORDER};
}}

/* CheckBox & RadioButton */
QCheckBox, QRadioButton {{
    spacing: 8px;
    color: {TEXT_PRIMARY};
}}
QCheckBox::indicator {{
    width: 17px;
    height: 17px;
    border-radius: 4px;
    border: 1px solid {BORDER_LIGHT};
    background-color: {BG_INPUT};
}}
QCheckBox::indicator:checked {{
    background-color: {ACCENT_CYAN};
    border-color: {ACCENT_CYAN};
}}
QRadioButton::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 8px;
    border: 1px solid {BORDER_LIGHT};
    background-color: {BG_INPUT};
}}
QRadioButton::indicator:checked {{
    background-color: {ACCENT_CYAN};
    border: 4px solid {BG_INPUT};
}}

/* Sliders */
QSlider::groove:horizontal {{
    height: 6px;
    border-radius: 3px;
    background: {BG_ELEVATED};
}}
QSlider::sub-page:horizontal {{
    border-radius: 3px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {ACCENT_CYAN}, stop:1 {ACCENT_VIOLET});
}}
QSlider::handle:horizontal {{
    width: 16px;
    height: 16px;
    margin: -5px 0;
    border-radius: 8px;
    background: {TEXT_PRIMARY};
    border: 2px solid {ACCENT_CYAN};
}}

/* Tabs */
QTabWidget::pane {{
    border: 1px solid {BORDER};
    border-radius: 10px;
    background-color: {BG_SURFACE};
    top: -1px;
}}
QTabBar::tab {{
    background-color: transparent;
    color: {TEXT_SECONDARY};
    border: 1px solid transparent;
    padding: 8px 14px;
    margin-right: 4px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    font-weight: 500;
}}
QTabBar::tab:hover {{
    color: {TEXT_PRIMARY};
    background-color: {BG_CARD};
}}
QTabBar::tab:selected {{
    color: {ACCENT_CYAN};
    background-color: {BG_SURFACE};
    border: 1px solid {BORDER};
    border-bottom-color: {BG_SURFACE};
    font-weight: 600;
}}

/* Tables & Lists */
QTableWidget, QListWidget, QTreeWidget {{
    background-color: {BG_INPUT};
    border: 1px solid {BORDER};
    border-radius: 8px;
    gridline-color: {BORDER};
    alternate-background-color: {BG_SURFACE};
}}
QTableWidget::item, QListWidget::item {{
    padding: 6px 8px;
    border: none;
}}
QTableWidget::item:selected, QListWidget::item:selected {{
    background-color: rgba(0, 212, 255, 0.18);
    color: {TEXT_PRIMARY};
}}
QHeaderView::section {{
    background-color: {BG_ELEVATED};
    color: {TEXT_SECONDARY};
    font-weight: 600;
    font-size: 11.5px;
    border: none;
    border-bottom: 1px solid {BORDER};
    border-right: 1px solid {BORDER};
    padding: 7px 8px;
}}
QTableCornerButton::section {{
    background-color: {BG_ELEVATED};
    border: none;
    border-bottom: 1px solid {BORDER};
    border-right: 1px solid {BORDER};
}}

/* Progress Bars */
QProgressBar {{
    background-color: {BG_ELEVATED};
    border: none;
    border-radius: 6px;
    height: 10px;
    text-align: center;
    font-size: 10px;
    color: {TEXT_PRIMARY};
}}
QProgressBar::chunk {{
    border-radius: 6px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {ACCENT_CYAN}, stop:1 {ACCENT_VIOLET});
}}

/* Scroll Areas & Bars */
QScrollArea {{
    border: none;
    background-color: transparent;
}}
QScrollArea > QWidget > QWidget {{
    background-color: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {BORDER_LIGHT};
    border-radius: 4px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: #3F4E6B;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {BORDER_LIGHT};
    border-radius: 4px;
    min-width: 28px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0;
}}

/* GroupBox */
QGroupBox {{
    border: 1px solid {BORDER};
    border-radius: 10px;
    margin-top: 12px;
    padding: 12px 10px 10px 10px;
    font-weight: 600;
    color: {TEXT_PRIMARY};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: {ACCENT_CYAN};
}}

/* Splitter */
QSplitter::handle {{
    background-color: {BORDER};
}}
QSplitter::handle:horizontal {{
    width: 2px;
}}
QSplitter::handle:vertical {{
    height: 2px;
}}

/* ToolTip */
QToolTip {{
    background-color: {BG_ELEVATED};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_LIGHT};
    border-radius: 6px;
    padding: 5px 8px;
}}
"""


_SVG_ICONS: dict[str, str] = {
    "home": '<path d="M3 10.5L12 3l9 7.5V20a1 1 0 0 1-1 1h-5.5v-6h-5v6H4a1 1 0 0 1-1-1z"/>',
    "export": '<path d="M12 3v12m0 0l-4-4m4 4l4-4M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/>',
    "trim": '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4L8.12 15.88M14.47 14.48L20 20M8.12 8.12L12 12"/>',
    "crop": '<path d="M6 2v14a2 2 0 0 0 2 2h14"/><path d="M18 22V8a2 2 0 0 0-2-2H2"/>',
    "color": '<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 1 0 18z" fill="{color}" opacity="0.35"/>',
    "audio": '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
    "layers": '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>',
    "capture": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4" fill="{color}"/>',
    "explorer": '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.35-4.35"/><path d="M11 8v6M8 11h6"/>',
    "queue": '<line x1="8" y1="6" x2="21" y2="6"/><line x1="8" y1="12" x2="21" y2="12"/><line x1="8" y1="18" x2="21" y2="18"/><circle cx="4" cy="6" r="1"/><circle cx="4" cy="12" r="1"/><circle cx="4" cy="18" r="1"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
    "play": '<polygon points="6 4 20 12 6 20 6 4" fill="{color}"/>',
    "bolt": '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2" fill="{color}" opacity="0.25"/>',
    "cpu": '<rect x="5" y="5" width="14" height="14" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 1v4M15 1v4M9 19v4M15 19v4M1 9h4M1 15h4M19 9h4M19 15h4"/>',
}


def make_icon(name: str, color: str = TEXT_SECONDARY, size: int = 18) -> QIcon:
    body = _SVG_ICONS.get(name, _SVG_ICONS["bolt"]).format(color=color)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        f'width="{size}" height="{size}" fill="none" stroke="{color}" '
        f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    renderer.render(painter)
    painter.end()
    pm.setDevicePixelRatio(2.0)
    return QIcon(pm)


def make_brand_pixmap(size: int = 34) -> QPixmap:
    """Create a crisp cyan-violet gradient studio prism logo."""
    scale = 2
    s = size * scale
    pm = QPixmap(s, s)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    grad = QLinearGradient(0, 0, s, s)
    grad.setColorAt(0.0, QColor(ACCENT_CYAN))
    grad.setColorAt(1.0, QColor(ACCENT_VIOLET))
    p.setBrush(grad)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(QRectF(0, 0, s, s), s * 0.24, s * 0.24)

    # Inner dark play-prism + equalizer bars
    p.setBrush(QColor("#070A10"))
    tri = QPainterPath()
    tri.moveTo(QPointF(s * 0.34, s * 0.26))
    tri.lineTo(QPointF(s * 0.74, s * 0.50))
    tri.lineTo(QPointF(s * 0.34, s * 0.74))
    tri.closeSubpath()
    p.drawPath(tri)

    p.end()
    pm.setDevicePixelRatio(float(scale))
    return pm
