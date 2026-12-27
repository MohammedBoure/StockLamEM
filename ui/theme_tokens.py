# -*- coding: utf-8 -*-
"""Shared StockLam Enterprise UI & UX design tokens and scoped stylesheet helpers.

Single source of truth for surface colors, brand teal accents, status palettes,
reusable control QSS, and `#ObjectName`-scoped containers across all workspaces.
"""

from pathlib import Path

_CHECK_ICON_PATH = (
    Path(__file__).resolve().parent / "assets" / "icons" / "check_white.svg"
).as_posix()

# ---------------------------------------------------------------------------
# Color & Typography Tokens (Modern 2026 SaaS ERP Palette)
# ---------------------------------------------------------------------------
BRAND_TEAL = "#0D9488"
BRAND_TEAL_ALT = "#0F766E"
BRAND_TEAL_HOVER = "#0F766E"
BRAND_TEAL_PRESSED = "#115E59"
BRAND_TEAL_TINT = "#F0FDFA"
BRAND_TEAL_BORDER = "#99F6E4"

CANVAS_BG = "#F3F6FA"
CARD_BG = "#FFFFFF"
SUBTLE_BG = "#F8FAFC"
SURFACE_MUTED = "#EFF4F8"
BORDER_SUBTLE = "#D8E1EC"
BORDER_HAIRLINE = "#E2E8F0"
BORDER_CONTROL = "#CBD5E1"

TEXT_PRIMARY = "#0F172A"
TEXT_BODY = "#334155"
TEXT_MUTED = "#64748B"

STATUS_SUCCESS = "#059669"
STATUS_SUCCESS_BG = "#ECFDF5"
STATUS_SUCCESS_BORDER = "#A7F3D0"

STATUS_INFO = "#2563EB"
STATUS_INFO_BG = "#EFF6FF"
STATUS_INFO_BORDER = "#BFDBFE"

STATUS_WARN = "#D97706"
STATUS_WARN_BG = "#FFFBEB"
STATUS_WARN_BORDER = "#FDE68A"

STATUS_DANGER = "#DC2626"
STATUS_DANGER_BG = "#FEF2F2"
STATUS_DANGER_BORDER = "#FCA5A5"

TONE_PALETTES = {
    "brand": (BRAND_TEAL_ALT, BRAND_TEAL_TINT, BRAND_TEAL_BORDER),
    "info": (STATUS_INFO, STATUS_INFO_BG, STATUS_INFO_BORDER),
    "success": (STATUS_SUCCESS, STATUS_SUCCESS_BG, STATUS_SUCCESS_BORDER),
    "warn": (STATUS_WARN, STATUS_WARN_BG, STATUS_WARN_BORDER),
    "danger": (STATUS_DANGER, STATUS_DANGER_BG, STATUS_DANGER_BORDER),
}

# ---------------------------------------------------------------------------
# Reusable Leaf-Control & Table Stylesheets
# ---------------------------------------------------------------------------
CLEAN_TABLE_QSS = f"""
    QTableWidget {{
        background-color: {CARD_BG};
        alternate-background-color: {SUBTLE_BG};
        border: 1px solid {BORDER_SUBTLE};
        border-radius: 10px;
        gridline-color: #EEF2F7;
        color: {TEXT_PRIMARY};
        font-size: 12.5px;
        selection-background-color: #CCFBF1;
        selection-color: {TEXT_PRIMARY};
        outline: 0;
    }}
    QTableWidget::item {{
        padding: 6px 10px;
        border-bottom: 1px solid #F1F5F9;
    }}
    QTableWidget::item:selected {{
        background-color: #CCFBF1;
        color: {BRAND_TEAL_PRESSED};
    }}
    QTableWidget::item:hover:!selected {{
        background-color: #F0FDFA;
    }}
    QHeaderView::section {{
        background-color: {SUBTLE_BG};
        color: {TEXT_BODY};
        font-weight: 700;
        font-size: 11.5px;
        border: none;
        border-right: 1px solid #E2E8F0;
        border-bottom: 2px solid {BRAND_TEAL};
        padding: 8px 10px;
    }}
    QHeaderView::section:last {{
        border-right: none;
    }}
    QScrollBar:horizontal {{
        border: none;
        background: #F1F5F9;
        height: 7px;
        margin: 0px;
        border-radius: 3px;
    }}
    QScrollBar::handle:horizontal {{
        background: #94A3B8;
        min-width: 36px;
        border-radius: 3px;
    }}
    QScrollBar::handle:horizontal:hover {{ background: {BRAND_TEAL}; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0px; height: 0px; }}
    QScrollBar:vertical {{
        border: none;
        background: #F1F5F9;
        width: 7px;
        margin: 0px;
        border-radius: 3px;
    }}
    QScrollBar::handle:vertical {{
        background: #94A3B8;
        min-height: 36px;
        border-radius: 3px;
    }}
    QScrollBar::handle:vertical:hover {{ background: {BRAND_TEAL}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ width: 0px; height: 0px; }}
"""

INPUT_QSS = f"""
    QLineEdit {{
        background-color: {CARD_BG};
        border: 1px solid {BORDER_CONTROL};
        border-radius: 8px;
        padding: 6px 12px;
        font-size: 12.5px;
        color: {TEXT_PRIMARY};
    }}
    QLineEdit:hover {{
        border-color: #94A3B8;
    }}
    QLineEdit:focus {{
        border: 1.5px solid {BRAND_TEAL};
        background-color: {CARD_BG};
    }}
"""

COMBO_QSS = f"""
    QComboBox {{
        background-color: {CARD_BG};
        border: 1px solid {BORDER_CONTROL};
        border-radius: 8px;
        padding: 6px 12px;
        font-size: 12.5px;
        color: {TEXT_PRIMARY};
    }}
    QComboBox:hover {{
        border-color: #94A3B8;
    }}
    QComboBox:focus {{
        border: 1.5px solid {BRAND_TEAL};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {CARD_BG};
        border: 1px solid {BORDER_CONTROL};
        border-radius: 8px;
        selection-background-color: {BRAND_TEAL_TINT};
        selection-color: {BRAND_TEAL_ALT};
        padding: 4px;
        font-size: 12.5px;
        color: {TEXT_PRIMARY};
    }}
"""

FILTER_CHIP_QSS = f"""
    QPushButton {{
        background-color: {CARD_BG};
        color: {TEXT_BODY};
        border: 1px solid {BORDER_CONTROL};
        border-radius: 8px;
        padding: 5px 13px;
        font-size: 11.5px;
        font-weight: 700;
    }}
    QPushButton:hover {{
        border-color: {BRAND_TEAL};
        color: {BRAND_TEAL_ALT};
        background-color: {BRAND_TEAL_TINT};
    }}
    QPushButton:checked {{
        background-color: {BRAND_TEAL};
        color: #FFFFFF;
        border-color: {BRAND_TEAL};
    }}
"""

PRIMARY_CTA_QSS = f"""
    QPushButton {{
        background-color: {BRAND_TEAL};
        color: #FFFFFF;
        font-weight: 700;
        font-size: 12.5px;
        padding: 0 18px;
        border-radius: 8px;
        border: 1px solid {BRAND_TEAL_HOVER};
    }}
    QPushButton:hover:enabled {{
        background-color: {BRAND_TEAL_HOVER};
        border-color: {BRAND_TEAL_PRESSED};
    }}
    QPushButton:pressed:enabled {{
        background-color: {BRAND_TEAL_PRESSED};
    }}
    QPushButton:disabled {{
        background-color: #F1F5F9;
        color: #64748B;
        border: 1px solid {BORDER_CONTROL};
    }}
"""

SECONDARY_OUTLINE_QSS = f"""
    QPushButton {{
        background-color: {CARD_BG};
        color: {BRAND_TEAL_ALT};
        border: 1.5px solid {BRAND_TEAL};
        font-weight: 700;
        font-size: 12px;
        padding: 0 15px;
        border-radius: 8px;
    }}
    QPushButton:hover:enabled {{
        background-color: {BRAND_TEAL_TINT};
        border-color: {BRAND_TEAL_HOVER};
        color: {BRAND_TEAL_PRESSED};
    }}
    QPushButton:pressed:enabled {{
        background-color: #CCFBF1;
    }}
    QPushButton:disabled {{
        background-color: #F1F5F9;
        color: #64748B;
        border: 1px solid {BORDER_CONTROL};
    }}
"""

SLATE_OUTLINE_QSS = f"""
    QPushButton {{
        background-color: {CARD_BG};
        color: {TEXT_BODY};
        border: 1px solid {BORDER_CONTROL};
        font-weight: 700;
        font-size: 12px;
        padding: 0 13px;
        border-radius: 8px;
    }}
    QPushButton:hover:enabled {{
        background-color: #F1F5F9;
        border-color: #94A3B8;
        color: {TEXT_PRIMARY};
    }}
    QPushButton:pressed:enabled {{
        background-color: #E2E8F0;
    }}
    QPushButton:disabled {{
        background-color: #F1F5F9;
        color: #64748B;
        border: 1px solid {BORDER_CONTROL};
    }}
"""

DANGER_OUTLINE_QSS = f"""
    QPushButton {{
        background-color: {CARD_BG};
        color: {STATUS_DANGER};
        border: 1px solid {STATUS_DANGER_BORDER};
        font-weight: 700;
        font-size: 12px;
        padding: 0 13px;
        border-radius: 8px;
    }}
    QPushButton:hover:enabled {{
        background-color: {STATUS_DANGER_BG};
        border-color: #EF4444;
        color: #B91C1C;
    }}
    QPushButton:pressed:enabled {{
        background-color: #FEE2E2;
    }}
    QPushButton:disabled {{
        background-color: #F1F5F9;
        color: #64748B;
        border: 1px solid {BORDER_CONTROL};
    }}
"""

AMBER_OUTLINE_QSS = f"""
    QPushButton {{
        background-color: {CARD_BG};
        color: {STATUS_WARN};
        border: 1.5px solid #D97706;
        font-weight: 700;
        font-size: 12px;
        padding: 0 14px;
        border-radius: 8px;
    }}
    QPushButton:hover:enabled {{
        background-color: #FEF3C7;
        border-color: #B45309;
    }}
    QPushButton:pressed:enabled {{
        background-color: #FDE68A;
    }}
    QPushButton:disabled {{
        background-color: #F1F5F9;
        color: #64748B;
        border: 1px solid {BORDER_CONTROL};
    }}
"""

SPLITTER_QSS = f"""
    QSplitter::handle {{
        background-color: {BORDER_HAIRLINE};
        width: 6px;
        margin: 6px 2px;
        border-radius: 3px;
    }}
    QSplitter::handle:hover {{
        background-color: {BRAND_TEAL};
    }}
"""

CHECKBOX_QSS = f"""
    QCheckBox {{
        spacing: 8px;
        color: {TEXT_PRIMARY};
        background: transparent;
    }}
    QCheckBox:disabled {{
        color: {TEXT_MUTED};
    }}
    QCheckBox::indicator {{
        width: 16px;
        height: 16px;
        border-radius: 4px;
        border: 1.5px solid {TEXT_MUTED};
        background-color: {CARD_BG};
    }}
    QCheckBox::indicator:hover:enabled {{
        border-color: {BRAND_TEAL};
        background-color: #F0FDFA;
    }}
    QCheckBox::indicator:checked {{
        background-color: {BRAND_TEAL};
        border: 1.5px solid {BRAND_TEAL};
        image: url({_CHECK_ICON_PATH});
    }}
    QCheckBox::indicator:checked:hover:enabled {{
        background-color: {BRAND_TEAL_HOVER};
        border-color: {BRAND_TEAL_HOVER};
    }}
    QCheckBox::indicator:disabled {{
        background-color: #F1F5F9;
        border: 1.5px solid #94A3B8;
    }}
    QCheckBox::indicator:checked:disabled {{
        background-color: #94A3B8;
        border: 1.5px solid #94A3B8;
        image: url({_CHECK_ICON_PATH});
    }}
"""

FLAT_SUBTABS_QSS = f"""
    QTabWidget::pane {{
        border: none;
        border-top: 1px solid {BORDER_HAIRLINE};
        background: {CANVAS_BG};
    }}
    QTabBar::tab {{
        background: transparent;
        color: {TEXT_MUTED};
        border: none;
        border-bottom: 2.5px solid transparent;
        padding: 9px 16px;
        font-weight: 600;
        font-size: 12.5px;
    }}
    QTabBar::tab:selected {{
        color: {BRAND_TEAL_ALT};
        border-bottom: 2.5px solid {BRAND_TEAL};
        font-weight: 700;
        background: {BRAND_TEAL_TINT};
        border-top-left-radius: 6px;
        border-top-right-radius: 6px;
    }}
    QTabBar::tab:hover:!selected {{
        color: {TEXT_PRIMARY};
        background: {SURFACE_MUTED};
    }}
"""


def scoped_card_qss(
    obj_name: str,
    *,
    bg: str = CARD_BG,
    border: str = BORDER_HAIRLINE,
    radius: int = 8,
    left_accent: str | None = None,
) -> str:
    """Return `#ObjectName`-scoped card QSS preventing style leakage to child widgets."""
    accent_rule = f"border-left: 3px solid {left_accent};" if left_accent else ""
    return (
        f"QFrame#{obj_name} {{ background-color: {bg}; border: 1px solid {border}; "
        f"border-radius: {radius}px; {accent_rule} }}"
        f"QFrame#{obj_name} QLabel {{ border: none; background: transparent; }}"
    )


def scoped_banner_qss(obj_name: str, tone: str = "info", radius: int = 8) -> str:
    """Return `#ObjectName`-scoped status banner QSS for info/warn/success/danger/brand."""
    fg, bg, border = TONE_PALETTES.get(tone, TONE_PALETTES["info"])
    return (
        f"QFrame#{obj_name} {{ background-color: {bg}; border: 1px solid {border}; "
        f"border-left: 3px solid {fg}; border-radius: {radius}px; }}"
        f"QFrame#{obj_name} QLabel {{ color: {fg}; border: none; background: transparent; }}"
    )


def scoped_dialog_qss(obj_name: str, bg: str = SUBTLE_BG) -> str:
    """Return `#ObjectName`-scoped dialog stylesheet keeping controls consistent and leak-free."""
    return (
        f"QDialog#{obj_name} {{ background-color: {bg}; color: {TEXT_PRIMARY}; }}"
        f"QDialog#{obj_name} QLabel {{ border: none; background: transparent; }}"
        f"QDialog#{obj_name} QGroupBox {{ background-color: {CARD_BG}; "
        f"border: 1px solid {BORDER_HAIRLINE}; border-radius: 8px; "
        f"margin-top: 16px; padding-top: 12px; font-weight: 700; color: {TEXT_PRIMARY}; }}"
        f"QDialog#{obj_name} QGroupBox::title {{ subcontrol-origin: margin; "
        f"subcontrol-position: top left; left: 12px; padding: 0 6px; color: {BRAND_TEAL}; }}"
        f"{CHECKBOX_QSS}"
    )


def set_enabled_with_reason(
    widget,
    enabled: bool,
    disabled_reason: str = "",
    enabled_tooltip: str = "",
) -> None:
    """Enable/disable a control while guaranteeing a clear explanatory tooltip when disabled."""
    widget.setEnabled(enabled)
    if enabled:
        if enabled_tooltip is not None:
            widget.setToolTip(enabled_tooltip)
    elif disabled_reason:
        widget.setToolTip(disabled_reason)


def fit_dialog_to_screen(dialog, margin: int = 24, center: bool = False) -> None:
    """Clamp a QDialog's minimum, maximum, and current size to the active screen geometry."""
    from PySide6.QtGui import QGuiApplication

    if dialog is None:
        return
    screen = None
    try:
        screen = dialog.screen()
    except Exception:
        screen = None
    if screen is None:
        screen = QGuiApplication.primaryScreen()
    if screen is None:
        return

    avail = screen.availableGeometry()
    max_w = max(300, avail.width() - margin)
    max_h = max(220, avail.height() - margin)

    if dialog.minimumWidth() > max_w or dialog.minimumHeight() > max_h:
        dialog.setMinimumSize(
            min(dialog.minimumWidth(), max_w),
            min(dialog.minimumHeight(), max_h),
        )

    cur_max_w = dialog.maximumWidth()
    cur_max_h = dialog.maximumHeight()
    if (cur_max_w < 16777215 and cur_max_w > max_w) or (cur_max_h < 16777215 and cur_max_h > max_h):
        dialog.setMaximumSize(min(cur_max_w, max_w), min(cur_max_h, max_h))

    if dialog.width() > max_w or dialog.height() > max_h:
        dialog.resize(min(dialog.width(), max_w), min(dialog.height(), max_h))

    if center:
        geo = dialog.frameGeometry()
        geo.moveCenter(avail.center())
        x = max(avail.left(), min(geo.left(), avail.right() - geo.width() + 1))
        y = max(avail.top(), min(geo.top(), avail.bottom() - geo.height() + 1))
        dialog.move(x, y)
    elif dialog.isVisible():
        geo = dialog.frameGeometry()
        x = max(avail.left(), min(geo.left(), avail.right() - geo.width() + 1))
        y = max(avail.top(), min(geo.top(), avail.bottom() - geo.height() + 1))
        if x != geo.left() or y != geo.top():
            dialog.move(x, y)


def install_dialog_screen_fit_filter(app=None):
    """Install a global QApplication event filter keeping every QDialog inside small screens."""
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QApplication, QColorDialog, QDialog, QFileDialog, QFontDialog

    target_app = app or QApplication.instance()
    if target_app is None:
        return None
    if getattr(target_app, "_stocklam_dialog_fit_filter", None) is not None:
        return target_app._stocklam_dialog_fit_filter

    class _DialogScreenFitFilter(QObject):
        def eventFilter(self, obj, event):
            try:
                if obj is not None and event.type() == QEvent.Show and isinstance(obj, QDialog):
                    if not isinstance(obj, (QFileDialog, QColorDialog, QFontDialog)):
                        fit_dialog_to_screen(obj)
            except RuntimeError:
                return False
            return False

    flt = _DialogScreenFitFilter(target_app)
    target_app.installEventFilter(flt)
    target_app._stocklam_dialog_fit_filter = flt
    return flt


def install_clean_tooltip_filter(app=None):
    """
    Permanently replace Qt's Windows QTipLabel (which can render solid black boxes under Fusion/DWM)
    with a single reusable, opaque pure-white QLabel tooltip without border-radius or translucency.
    """
    from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QTimer
    from PySide6.QtWidgets import QAbstractItemView, QApplication, QLabel, QWidget

    target_app = app or QApplication.instance()
    if target_app is None:
        return None
    if getattr(target_app, "_stocklam_clean_tooltip_filter", None) is not None:
        return target_app._stocklam_clean_tooltip_filter

    class _CleanWhiteTooltipFilter(QObject):
        def __init__(self, parent_app):
            super().__init__(parent_app)
            self._tip = QLabel(None, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus)
            self._tip.setAttribute(Qt.WA_ShowWithoutActivating, True)
            self._tip.setWordWrap(True)
            self._tip.setMaximumWidth(380)
            self._tip.setStyleSheet(
                "QLabel { background-color: #FFFFFF; color: #0F172A; "
                "border: 1px solid #94A3B8; padding: 6px 10px; "
                "font-size: 12px; font-weight: 600; border-radius: 0px; }"
            )
            self._hide_timer = QTimer(self)
            self._hide_timer.setSingleShot(True)
            self._hide_timer.timeout.connect(self._hide)

        def _hide(self) -> None:
            if self._tip.isVisible():
                self._tip.hide()

        def _extract_tooltip_text(self, obj, event) -> str:
            if isinstance(obj, QWidget):
                # Support item-view cell tooltips when hovering a QTableWidget/QTreeView viewport
                parent_view = obj.parent()
                if isinstance(parent_view, QAbstractItemView):
                    try:
                        idx = parent_view.indexAt(event.pos())
                        if idx.isValid():
                            val = idx.data(Qt.ToolTipRole)
                            if val:
                                return str(val).strip()
                    except Exception:
                        pass
                t = obj.toolTip()
                if t:
                    return str(t).strip()
            return ""

        def eventFilter(self, obj, event):
            try:
                et = event.type()
                if et == QEvent.ToolTip:
                    text = self._extract_tooltip_text(obj, event)
                    if not text:
                        self._hide()
                        return True  # Always block native Qt empty/black tooltip box
                    self._tip.setText(text)
                    self._tip.adjustSize()
                    gp = event.globalPos() + QPoint(14, 18)
                    screen = target_app.screenAt(event.globalPos()) or target_app.primaryScreen()
                    if screen is not None:
                        geo = screen.availableGeometry()
                        if gp.x() + self._tip.width() > geo.right() - 4:
                            gp.setX(max(geo.left() + 4, geo.right() - self._tip.width() - 4))
                        if gp.y() + self._tip.height() > geo.bottom() - 4:
                            gp.setY(max(geo.top() + 4, event.globalPos().y() - self._tip.height() - 10))
                    self._tip.move(gp)
                    self._tip.show()
                    self._hide_timer.start(4500)
                    return True  # NEVER let native Qt QTipLabel run
                elif et in (
                    QEvent.Leave,
                    QEvent.MouseButtonPress,
                    QEvent.KeyPress,
                    QEvent.FocusOut,
                    QEvent.Wheel,
                    QEvent.WindowDeactivate,
                    QEvent.Hide,
                ):
                    if obj is not self._tip:
                        self._hide()
            except RuntimeError:
                return False
            return False

    flt = _CleanWhiteTooltipFilter(target_app)
    target_app.installEventFilter(flt)
    target_app._stocklam_clean_tooltip_filter = flt
    return flt
