# -*- coding: utf-8 -*-
"""Shared palette, QSS styles, optional qtawesome handle, and formatting helpers for Order Desk."""

import logging
from i18n import is_rtl
from ui.formatting import format_money

try:
    import qtawesome as qta
except ImportError:
    qta = None

logger = logging.getLogger("StockLamPlus.OrderDesk")


COLOR_PALETTE = {
    "inox": "#8A9EA7",
    "acier": "#8A9EA7",
    "blanc": "#FFFFFF",
    "white": "#FFFFFF",
    "noir": "#1E293B",
    "black": "#1E293B",
    "silver": "#CBD5E1",
    "argent": "#CBD5E1",
    "gris": "#64748B",
    "grey": "#64748B",
    "gray": "#64748B",
    "gris anthracite": "#475569",
    "anthracite": "#475569",
    "beige": "#F5F5DC",
    "crème": "#FDFBF7",
    "creme": "#FDFBF7",
    "rouge": "#DC2626",
    "red": "#DC2626",
    "marron": "#78350F",
    "brown": "#78350F",
    "bleu": "#2563EB",
    "blue": "#2563EB",
    "vert": "#16A34A",
    "green": "#16A34A",
    "doré": "#D97706",
    "dore": "#D97706",
    "gold": "#D97706",
}


def get_color_hex(color_name: str) -> str:
    """Returns the hex color code for a color name, with fallback to neutral slate."""
    if not color_name:
        return "#94A3B8"
    c_clean = str(color_name).strip()
    if c_clean.startswith("#") and len(c_clean) in (4, 7):
        return c_clean
    return COLOR_PALETTE.get(c_clean.lower(), "#94A3B8")


TABLE_STYLE = """
    QTableWidget {
        background-color: #FFFFFF;
        border: 1px solid #DCDFE6;
        border-radius: 4px;
        gridline-color: #F1F5F9;
        selection-background-color: #E6F4F1;
        selection-color: #007572;
        alternate-background-color: #F8FAFC;
        font-size: 12px;
        color: #2C3E50;
    }
    QHeaderView::section {
        background-color: #F8FAFC;
        color: #2C3E50;
        font-weight: bold;
        font-size: 12px;
        padding: 5px 6px;
        border: none;
        border-bottom: 2px solid #007572;
        border-right: 1px solid #E2E8F0;
    }
    QScrollBar:horizontal {
        border: none;
        background: #F1F5F9;
        height: 7px;
        margin: 0px;
        border-radius: 3px;
    }
    QScrollBar::handle:horizontal {
        background: #007572;
        min-width: 35px;
        border-radius: 3px;
    }
    QScrollBar::handle:horizontal:hover {
        background: #005A57;
    }
    QScrollBar::handle:horizontal:pressed {
        background: #003D3A;
    }
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
        width: 0px;
        height: 0px;
        background: none;
        border: none;
    }
    QScrollBar:vertical {
        border: none;
        background: #F1F5F9;
        width: 7px;
        margin: 0px;
        border-radius: 3px;
    }
    QScrollBar::handle:vertical {
        background: #007572;
        min-height: 35px;
        border-radius: 3px;
    }
    QScrollBar::handle:vertical:hover {
        background: #005A57;
    }
    QScrollBar::handle:vertical:pressed {
        background: #003D3A;
    }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
        width: 0px;
        height: 0px;
        background: none;
        border: none;
    }
"""


PRIMARY_BTN_STYLE = """
    QPushButton {
        background-color: #007572;
        color: #FFFFFF;
        font-weight: bold;
        min-height: 28px;
        padding: 4px 10px;
        border-radius: 4px;
        border: none;
        font-size: 12px;
    }
    QPushButton:hover { background-color: #005A57; }
    QPushButton:pressed { background-color: #003D3A; }
    QPushButton:disabled { background-color: #F1F5F9; color: #94A3B8; border: 1px solid #E2E8F0; }
"""


OUTLINE_BTN_STYLE = """
    QPushButton {
        background-color: #FFFFFF;
        color: #007572;
        border: 1px solid #007572;
        font-weight: bold;
        min-height: 28px;
        padding: 4px 12px;
        border-radius: 4px;
        font-size: 12px;
    }
    QPushButton:hover { background-color: #E8F8F5; border-color: #005A57; color: #005A57; }
    QPushButton:pressed { background-color: #CCEBE5; }
    QPushButton:disabled { background-color: #F8FAFC; color: #94A3B8; border-color: #CED4DA; }
"""


DANGER_BTN_STYLE = """
    QPushButton {
        background-color: #FFFFFF;
        color: #C0392B;
        border: 1px solid #CED4DA;
        border-radius: 4px;
        padding: 2px 10px;
        font-size: 11px;
        font-weight: bold;
        min-height: 28px;
    }
    QPushButton:hover {
        background-color: #FDF2F2;
        border-color: #C0392B;
        color: #962D22;
    }
    QPushButton:pressed {
        background-color: #FCE8E6;
    }
"""


SLATE_OUTLINE_BTN_STYLE = """
    QPushButton {
        background-color: #FFFFFF;
        color: #495057;
        border: 1px solid #CED4DA;
        font-weight: bold;
        min-height: 28px;
        padding: 4px 10px;
        border-radius: 4px;
        font-size: 12px;
    }
    QPushButton:hover { background-color: #F8FAFC; border-color: #ADB5BD; color: #212529; }
    QPushButton:pressed { background-color: #E9ECEF; }
    QPushButton:disabled { background-color: #F8FAFC; color: #94A3B8; border-color: #CED4DA; }
"""


def _fmt_order_money(amount: float, suffix: str = "DA") -> str:
    """Format currency string keeping sign, digits, and suffix in exact LTR reading order even in RTL."""
    formatted = format_money(amount)
    if is_rtl():
        return f"\u2066{formatted} {suffix}\u2069"
    return f"{formatted} {suffix}"
