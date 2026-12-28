# -*- coding: utf-8 -*-
"""
Dedicated Caisse Recent Bons & Instant Printing Hub.

Provides a crystal-clear, dedicated visual card for each of the 4 Bon types
(BON_C / PC, BON_CREDIT / CR, BON_LIVRAISON / PL, BON_VERSEMENT / Versement),
full-width browsing of all recent pending & validated bons, product previews,
and 1-click direct printing / PDF export per row or from the toolbar.
"""

import logging
import os
import tempfile
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import QDate, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QIcon, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money
from ui.icons import get_duotone_icon
from .bon_pdf_export import export_order_bon_to_pdf

logger = logging.getLogger("StockLam.UI.CaisseRecentBonsHub")

BON_TYPE_ORDER = ("BON_C", "BON_LIVRAISON", "BON_VERSEMENT", "BON_CREDIT")

BON_TYPE_SHORT_CODES: Dict[str, str] = {
    "BON_C": "PC",
    "BON_LIVRAISON": "PL",
    "BON_VERSEMENT": "V",
    "BON_CREDIT": "CR",
    "BON_ENTREE": "BE",
}

BON_TYPE_THEME: Dict[str, Dict[str, str]] = {
    "BON_C": {
        "accent": "#0F766E",
        "bg": "#F0FDFA",
        "border": "#99F6E4",
        "pill_bg": "#DCFCE7",
        "pill_fg": "#15803D",
        "pill_bc": "#BBF7D0",
        "icon": "payment",
        "title_key": "desks.caisse.recent_bons.card_bon_c_title",
    },
    "BON_LIVRAISON": {
        "accent": "#0284C7",
        "bg": "#F0F9FF",
        "border": "#BAE6FD",
        "pill_bg": "#E0F2FE",
        "pill_fg": "#0369A1",
        "pill_bc": "#BAE6FD",
        "icon": "truck_delivery",
        "title_key": "desks.caisse.recent_bons.card_bon_livraison_title",
    },
    "BON_VERSEMENT": {
        "accent": "#4F46E5",
        "bg": "#EEF2FF",
        "border": "#C7D2FE",
        "pill_bg": "#EEF2FF",
        "pill_fg": "#4338CA",
        "pill_bc": "#C7D2FE",
        "icon": "kpi_wallet",
        "title_key": "desks.caisse.recent_bons.card_bon_versement_title",
    },
    "BON_CREDIT": {
        "accent": "#B45309",
        "bg": "#FFFBEB",
        "border": "#FDE68A",
        "pill_bg": "#FEF3C7",
        "pill_fg": "#B45309",
        "pill_bc": "#FDE68A",
        "icon": "shield_admin",
        "title_key": "desks.caisse.recent_bons.card_bon_credit_title",
    },
    "BON_ENTREE": {
        "accent": "#0369A1",
        "bg": "#F0F9FF",
        "border": "#7DD3FC",
        "pill_bg": "#E0F2FE",
        "pill_fg": "#0369A1",
        "pill_bc": "#7DD3FC",
        "icon": "procurement",
        "title_key": "desks.caisse.recent_bons.card_bon_entree_title",
    },
}

_PENDING_STATUSES = {
    "CONFIRMED_PENDING_PAYMENT",
    "DISPATCHED_PENDING_COD",
    "PARTIALLY_DISPATCHED",
}


def _fmt_money_rtl(amount: float, unit: str = "DA") -> str:
    formatted = format_money(amount)
    if is_rtl():
        return f"\u200f\u2066{formatted}\u2069 {unit}"
    return f"{formatted} {unit}"


def print_bon_directly(data_manager: Any, bon: Dict[str, Any], parent_widget: Optional[QWidget] = None) -> Optional[str]:
    """Generate a temporary PDF for `bon` and immediately open it for 1-click printing."""
    order_num = str(bon.get("Order_Number") or f"BON-{bon.get('Order_ID') or 0}")
    safe_num = "".join(c for c in order_num if c.isalnum() or c in ("-", "_")).strip() or "Bon"
    tmp_path = os.path.join(tempfile.gettempdir(), f"StockLam_{safe_num}.pdf")
    return export_order_bon_to_pdf(data_manager, bon, parent_widget=parent_widget, output_path=tmp_path)


class _RecentTextDelegate(QStyledItemDelegate):
    """Draws full-bleed row backgrounds/selection while padding text cells horizontally."""

    _H_PAD = 10

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        style = opt.widget.style() if opt.widget else QApplication.style()

        bg_opt = QStyleOptionViewItem(opt)
        bg_opt.text = ""
        bg_opt.icon = QIcon()
        style.drawControl(QStyle.CE_ItemViewItem, bg_opt, painter, opt.widget)

        if opt.text:
            painter.save()
            text_rect = opt.rect.adjusted(self._H_PAD, 0, -self._H_PAD, 0)
            painter.setFont(opt.font)
            if opt.state & QStyle.State_Selected:
                pen_color = opt.palette.color(QPalette.HighlightedText)
            else:
                fg = index.data(Qt.ForegroundRole)
                if isinstance(fg, QBrush):
                    pen_color = fg.color()
                elif isinstance(fg, QColor):
                    pen_color = fg
                else:
                    pen_color = opt.palette.color(QPalette.Text)
            painter.setPen(pen_color)
            elided = opt.fontMetrics.elidedText(opt.text, opt.textElideMode, max(0, text_rect.width()))
            painter.drawText(text_rect, int(opt.displayAlignment), elided)
            painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        sh = super().sizeHint(option, index)
        return QSize(sh.width() + self._H_PAD * 2, max(sh.height(), 40))


class _RecentBadgeDelegate(QStyledItemDelegate):
    """Content-fitted type & status badge delegate preserving row selection and hairline dividers."""

    _QUIET_DOT = {
        "COMPLETED": (QColor("#16A34A"), QColor("#15803D")),
    }

    _STATUS_PILLS = {
        "CONFIRMED_PENDING_PAYMENT": (QColor("#FEF3C7"), QColor("#92400E"), QColor("#F59E0B")),
        "DISPATCHED_PENDING_COD": (QColor("#EDE9FE"), QColor("#5B21B6"), QColor("#8B5CF6")),
        "PARTIALLY_DISPATCHED": (QColor("#FFEDD5"), QColor("#9A3412"), QColor("#F97316")),
        "PAID_PENDING_DISPATCH": (QColor("#DCFCE7"), QColor("#065F46"), QColor("#10B981")),
        "APPROVED_CREDIT_PENDING_DISPATCH": (QColor("#FEF3C7"), QColor("#92400E"), QColor("#F59E0B")),
        "APPROVED_LIVRAISON_PENDING_DISPATCH": (QColor("#DBEAFE"), QColor("#1E3A8A"), QColor("#3B82F6")),
        "VERSEMENT_PC": (QColor("#DCFCE7"), QColor("#15803D"), QColor("#10B981")),
        "PAY_PAID": (QColor("#ECFDF5"), QColor("#047857"), QColor("#10B981")),
        "PAY_SURPLUS": (QColor("#EFF6FF"), QColor("#1D4ED8"), QColor("#3B82F6")),
        "PAY_PARTIAL": (QColor("#FFFBEB"), QColor("#B45309"), QColor("#F59E0B")),
        "PAY_UNPAID": (QColor("#FEF2F2"), QColor("#B91C1C"), QColor("#EF4444")),
        "STOCK_DELIVERED": (QColor("#ECFDF5"), QColor("#065F46"), QColor("#10B981")),
        "STOCK_IN_DELIVERY": (QColor("#EFF6FF"), QColor("#1D4ED8"), QColor("#3B82F6")),
        "STOCK_DISPATCHED": (QColor("#F0FDFA"), QColor("#0F766E"), QColor("#14B8A6")),
        "STOCK_URGENT": (QColor("#FEF2F2"), QColor("#B91C1C"), QColor("#EF4444")),
        "STOCK_READY_CALLED": (QColor("#ECFDF5"), QColor("#065F46"), QColor("#10B981")),
        "STOCK_WAIT_CALL": (QColor("#FFFBEB"), QColor("#B45309"), QColor("#F59E0B")),
        "STOCK_PARTIAL": (QColor("#FFF7ED"), QColor("#C2410C"), QColor("#F97316")),
        "STOCK_PENDING": (QColor("#EFF6FF"), QColor("#1E40AF"), QColor("#3B82F6")),
    }

    def _font(self, option: QStyleOptionViewItem) -> QFont:
        f = QFont(option.font)
        f.setPointSize(10)
        f.setBold(True)
        return f

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        txt = str(index.data(Qt.DisplayRole) or "").strip()
        fm = QFontMetrics(self._font(option))
        return QSize(max(fm.horizontalAdvance(txt) + 38, 108), 46)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        text = str(index.data(Qt.DisplayRole) or "").strip()
        code = str(index.data(Qt.UserRole + 1) or "").strip().upper()

        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        if option.state & QStyle.State_Selected:
            row_bg = QColor("#E6F4F1")
        elif index.row() % 2 == 1:
            row_bg = QColor("#F8FAFC")
        else:
            row_bg = QColor("#FFFFFF")
        painter.fillRect(option.rect, row_bg)
        painter.setPen(QPen(QColor("#F1F5F9"), 1))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())

        if text:
            font = self._font(option)
            painter.setFont(font)
            fm = QFontMetrics(font)

            if code in self._QUIET_DOT:
                dot_c, txt_c = self._QUIET_DOT[code]
                dot_d, gap = 7, 6
                txt_w = fm.horizontalAdvance(text)
                content_w = dot_d + gap + txt_w
                sx = option.rect.x() + max(6, (option.rect.width() - content_w) // 2)
                cy = option.rect.center().y()
                if is_rtl():
                    painter.setPen(txt_c)
                    painter.drawText(QRect(sx, option.rect.y(), txt_w + 2, option.rect.height()), Qt.AlignCenter, text)
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(dot_c)
                    painter.drawEllipse(sx + txt_w + gap, cy - dot_d // 2, dot_d, dot_d)
                else:
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(dot_c)
                    painter.drawEllipse(sx, cy - dot_d // 2, dot_d, dot_d)
                    painter.setPen(txt_c)
                    painter.drawText(QRect(sx + dot_d + gap, option.rect.y(), txt_w + 4, option.rect.height()), Qt.AlignLeft | Qt.AlignVCenter, text)
            else:
                if code in BON_TYPE_THEME:
                    t = BON_TYPE_THEME[code]
                    bg, fg, bc = QColor(t["pill_bg"]), QColor(t["pill_fg"]), QColor(t["pill_bc"])
                else:
                    bg, fg, bc = self._STATUS_PILLS.get(
                        code,
                        (QColor("#F1F5F9"), QColor("#475569"), QColor("#CBD5E1")),
                    )
                pill_w = min(max(44, option.rect.width() - 12), fm.horizontalAdvance(text) + 20)
                pill_h = 24
                pill_rect = QRect(
                    option.rect.x() + (option.rect.width() - pill_w) // 2,
                    option.rect.y() + (option.rect.height() - pill_h) // 2,
                    pill_w,
                    pill_h,
                )
                painter.setPen(QPen(bc, 1))
                painter.setBrush(bg)
                painter.drawRoundedRect(pill_rect, 11, 11)
                painter.setPen(fg)
                painter.drawText(pill_rect, Qt.AlignCenter, fm.elidedText(text, Qt.ElideRight, max(0, pill_w - 10)))

        painter.restore()


class _BonTypeCard(QFrame):
    """Dedicated clickable visual card representing one Bon Type with live count, total & status."""

    selected = Signal(str)

    def __init__(self, bond_type: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.bond_type = bond_type
        self.theme = BON_TYPE_THEME[bond_type]
        self._active = False
        self.setObjectName(f"CaisseTypeCard_{bond_type}")
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 11, 14, 11)
        lay.setSpacing(4)

        top = QHBoxLayout()
        top.setSpacing(8)

        self.icon_lbl = QLabel()
        self.icon_lbl.setPixmap(get_duotone_icon(self.theme["icon"], 18).pixmap(18, 18))
        top.addWidget(self.icon_lbl)

        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet(f"font-size: 12px; font-weight: 800; color: {self.theme['accent']};")
        top.addWidget(self.lbl_title, 1)

        self.lbl_count = QLabel("0")
        self.lbl_count.setObjectName("type_card_count")
        self.lbl_count.setStyleSheet(f"""
            QLabel#type_card_count {{
                background-color: {self.theme['pill_bg']};
                color: {self.theme['pill_fg']};
                border: 1px solid {self.theme['pill_bc']};
                border-radius: 10px;
                padding: 2px 9px;
                font-size: 11px;
                font-weight: 800;
            }}
        """)
        top.addWidget(self.lbl_count)
        lay.addLayout(top)

        self.lbl_total = QLabel(_fmt_money_rtl(0.0, "DA"))
        self.lbl_total.setStyleSheet("font-size: 17px; font-weight: 800; color: #0F172A;")
        lay.addWidget(self.lbl_total)

        self.lbl_sub = QLabel("")
        self.lbl_sub.setStyleSheet("font-size: 11px; font-weight: 600; color: #64748B;")
        lay.addWidget(self.lbl_sub)

        self.set_active(False)

    def set_active(self, active: bool) -> None:
        self._active = bool(active)
        obj = self.objectName()
        if self._active:
            self.setStyleSheet(f"""
                QFrame#{obj} {{
                    background-color: {self.theme['bg']};
                    border: 2px solid {self.theme['accent']};
                    border-radius: 10px;
                }}
                QFrame#{obj} QLabel {{ border: none; background: transparent; }}
            """)
        else:
            self.setStyleSheet(f"""
                QFrame#{obj} {{
                    background-color: #FFFFFF;
                    border: 1px solid #E2E8F0;
                    border-radius: 10px;
                }}
                QFrame#{obj}:hover {{
                    background-color: {self.theme['bg']};
                    border: 1.5px solid {self.theme['border']};
                }}
                QFrame#{obj} QLabel {{ border: none; background: transparent; }}
            """)

    def apply_alignment(self, rtl: bool) -> None:
        align = (Qt.AlignRight if rtl else Qt.AlignLeft) | Qt.AlignAbsolute | Qt.AlignVCenter
        self.lbl_title.setAlignment(align)
        self.lbl_total.setAlignment(align)
        self.lbl_sub.setAlignment(align)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.selected.emit(self.bond_type)
        super().mousePressEvent(event)


class _CaisseIndicatorCard(QFrame):
    """Summary KPI card for Décharges or La Caisse inside the top card strip."""

    clicked = Signal()

    def __init__(
        self,
        obj_name: str,
        accent: str,
        bg: str,
        border: str,
        pill_bg: str,
        pill_fg: str,
        pill_bc: str,
        icon_name: str,
        clickable: bool = False,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._accent = accent
        self._bg = bg
        self._border = border
        self._clickable = clickable
        self.setObjectName(obj_name)
        if clickable:
            self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 11, 14, 11)
        lay.setSpacing(4)

        top = QHBoxLayout()
        top.setSpacing(8)

        self.icon_lbl = QLabel()
        self.icon_lbl.setPixmap(get_duotone_icon(icon_name, 18).pixmap(18, 18))
        top.addWidget(self.icon_lbl)

        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet(f"font-size: 12px; font-weight: 800; color: {accent};")
        top.addWidget(self.lbl_title, 1)

        self.lbl_badge = QLabel("")
        self.lbl_badge.setObjectName(f"{obj_name}_badge")
        self.set_badge_style(pill_bg, pill_fg, pill_bc)
        top.addWidget(self.lbl_badge)
        lay.addLayout(top)

        self.lbl_total = QLabel(_fmt_money_rtl(0.0, "DA"))
        self.lbl_total.setStyleSheet(f"font-size: 17px; font-weight: 800; color: {accent};")
        lay.addWidget(self.lbl_total)

        self.lbl_sub = QLabel("")
        self.lbl_sub.setStyleSheet("font-size: 11px; font-weight: 600; color: #64748B;")
        lay.addWidget(self.lbl_sub)

        hover_css = (
            f"QFrame#{obj_name}:hover {{ border: 1.5px solid {accent}; }}"
            if clickable
            else ""
        )
        self.setStyleSheet(f"""
            QFrame#{obj_name} {{
                background-color: {bg};
                border: 1px solid {border};
                border-radius: 10px;
            }}
            {hover_css}
            QFrame#{obj_name} QLabel {{ border: none; background: transparent; }}
        """)

    def set_badge_style(self, pill_bg: str, pill_fg: str, pill_bc: str) -> None:
        bname = self.lbl_badge.objectName()
        self.lbl_badge.setStyleSheet(f"""
            QLabel#{bname} {{
                background-color: {pill_bg};
                color: {pill_fg};
                border: 1px solid {pill_bc};
                border-radius: 10px;
                padding: 2px 9px;
                font-size: 11px;
                font-weight: 800;
            }}
        """)

    def apply_alignment(self, rtl: bool) -> None:
        align = (Qt.AlignRight if rtl else Qt.AlignLeft) | Qt.AlignAbsolute | Qt.AlignVCenter
        self.lbl_title.setAlignment(align)
        self.lbl_total.setAlignment(align)
        self.lbl_sub.setAlignment(align)

    def mousePressEvent(self, event) -> None:
        if self._clickable and event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class _OpenCaisseDialog(QDialog):
    """Morning Caisse Opening Dialog (0 DA or initial change float / Fond de caisse)."""

    def __init__(self, suggested_amount: float = 0.0, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._suggested = max(0.0, round(float(suggested_amount or 0.0), 2))
        self.setObjectName("OpenCaisseDialog")
        self.setModal(True)
        self.setMinimumWidth(440)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.caisse.recent_bons.daily_caisse.open_dialog_title"))
        self.setStyleSheet("""
            QDialog#OpenCaisseDialog { background-color: #FFFFFF; color: #0F172A; }
            QDialog#OpenCaisseDialog QLabel { color: #1E293B; }
        """)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)

        lbl_title = QLabel(tr("desks.caisse.recent_bons.daily_caisse.open_dialog_title"))
        lbl_title.setStyleSheet("font-size: 16px; font-weight: 800; color: #0F766E;")
        lay.addWidget(lbl_title)

        lbl_sub = QLabel(tr("desks.caisse.recent_bons.daily_caisse.open_dialog_sub"))
        lbl_sub.setWordWrap(True)
        lbl_sub.setStyleSheet("font-size: 12px; color: #475569;")
        lay.addWidget(lbl_sub)

        # Quick mode buttons: 0 DA vs With Float
        mode_row = QHBoxLayout()
        mode_row.setSpacing(8)
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)

        self.btn_mode_zero = QPushButton(tr("desks.caisse.recent_bons.daily_caisse.open_mode_zero"))
        self.btn_mode_zero.setObjectName("BtnOpenModeZero")
        self.btn_mode_zero.setCheckable(True)
        self.btn_mode_zero.setCursor(Qt.PointingHandCursor)
        self.btn_mode_zero.setFixedHeight(38)

        self.btn_mode_float = QPushButton(tr("desks.caisse.recent_bons.daily_caisse.open_mode_float"))
        self.btn_mode_float.setObjectName("BtnOpenModeFloat")
        self.btn_mode_float.setCheckable(True)
        self.btn_mode_float.setCursor(Qt.PointingHandCursor)
        self.btn_mode_float.setFixedHeight(38)

        pill_css = """
            QPushButton {
                background-color: #F8FAFC;
                color: #334155;
                border: 1.5px solid #CBD5E1;
                border-radius: 8px;
                padding: 0 12px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton:checked {
                background-color: #F0FDFA;
                color: #0F766E;
                border-color: #0F766E;
            }
        """
        self.btn_mode_zero.setStyleSheet(pill_css)
        self.btn_mode_float.setStyleSheet(pill_css)
        self._mode_group.addButton(self.btn_mode_zero, 0)
        self._mode_group.addButton(self.btn_mode_float, 1)
        mode_row.addWidget(self.btn_mode_zero, 1)
        mode_row.addWidget(self.btn_mode_float, 1)
        lay.addLayout(mode_row)

        form = QFormLayout()
        form.setSpacing(10)

        self.spn_opening = QDoubleSpinBox()
        self.spn_opening.setObjectName("SpnOpenCaisseAmount")
        self.spn_opening.setRange(0.0, 999999999.0)
        self.spn_opening.setDecimals(2)
        self.spn_opening.setSingleStep(500.0)
        self.spn_opening.setSuffix(" DA")
        self.spn_opening.setFixedHeight(38)
        self.spn_opening.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.spn_opening.setStyleSheet("""
            QDoubleSpinBox#SpnOpenCaisseAmount {
                background-color: #F8FAFC;
                border: 1.5px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 14px;
                font-weight: 800;
                color: #0F172A;
            }
            QDoubleSpinBox#SpnOpenCaisseAmount:focus {
                background-color: #FFFFFF;
                border-color: #0F766E;
            }
        """)
        form.addRow(tr("desks.caisse.recent_bons.daily_caisse.open_amount_label"), self.spn_opening)

        self.txt_notes = QLineEdit()
        self.txt_notes.setObjectName("TxtOpenCaisseNotes")
        self.txt_notes.setFixedHeight(36)
        self.txt_notes.setPlaceholderText(tr("desks.caisse.recent_bons.daily_caisse.open_notes_placeholder"))
        self.txt_notes.setStyleSheet("""
            QLineEdit#TxtOpenCaisseNotes {
                background-color: #F8FAFC;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 12px;
            }
            QLineEdit#TxtOpenCaisseNotes:focus { background-color: #FFFFFF; border-color: #0F766E; }
        """)
        form.addRow(tr("desks.caisse.recent_bons.daily_caisse.open_notes_label"), self.txt_notes)
        lay.addLayout(form)

        if self._suggested > 0.01:
            lbl_hint = QLabel(
                tr(
                    "desks.caisse.recent_bons.daily_caisse.open_suggested_hint",
                    amount=_fmt_money_rtl(self._suggested, "DA"),
                )
            )
            lbl_hint.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #047857;")
            lay.addWidget(lbl_hint)
            self.btn_mode_float.setChecked(True)
            self.spn_opening.setValue(self._suggested)
        else:
            self.btn_mode_zero.setChecked(True)
            self.spn_opening.setValue(0.0)

        self.btn_mode_zero.clicked.connect(self._on_mode_zero)
        self.btn_mode_float.clicked.connect(self._on_mode_float)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch(1)

        btn_cancel = QPushButton(tr("desks.caisse.recent_bons.daily_caisse.btn_cancel"))
        btn_cancel.setFixedHeight(36)
        btn_cancel.setCursor(Qt.PointingHandCursor)
        btn_cancel.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 16px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton:hover { background-color: #F1F5F9; }
        """)
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)

        self.btn_confirm = QPushButton(tr("desks.caisse.recent_bons.daily_caisse.btn_confirm_open"))
        self.btn_confirm.setObjectName("BtnConfirmOpenCaisse")
        self.btn_confirm.setFixedHeight(36)
        self.btn_confirm.setDefault(True)
        self.btn_confirm.setCursor(Qt.PointingHandCursor)
        self.btn_confirm.setStyleSheet("""
            QPushButton#BtnConfirmOpenCaisse {
                background-color: #0F766E;
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 0 18px;
                font-size: 12px;
                font-weight: 800;
            }
            QPushButton#BtnConfirmOpenCaisse:hover { background-color: #0D5F59; }
        """)
        self.btn_confirm.clicked.connect(self.accept)
        btn_row.addWidget(self.btn_confirm)
        lay.addLayout(btn_row)

    def _on_mode_zero(self) -> None:
        self.spn_opening.setValue(0.0)

    def _on_mode_float(self) -> None:
        if self.spn_opening.value() <= 0.0 and self._suggested > 0.01:
            self.spn_opening.setValue(self._suggested)
        self.spn_opening.setFocus()
        self.spn_opening.selectAll()

    def get_values(self) -> Dict[str, Any]:
        return {
            "opening_amount": round(float(self.spn_opening.value()), 2),
            "notes": self.txt_notes.text().strip(),
        }


class _CloseCaisseDialog(QDialog):
    """Evening Caisse Closing & Hand Transfer (Transfert à main / Solde laissé en caisse) Dialog."""

    def __init__(self, status: Dict[str, Any], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._status = dict(status or {})
        self._available = round(float(self._status.get("current_balance") or 0.0), 2)
        self._manual_left_override = False
        self.setObjectName("CloseCaisseDialog")
        self.setModal(True)
        self.setMinimumWidth(480)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.caisse.recent_bons.daily_caisse.close_dialog_title"))
        self.setStyleSheet("""
            QDialog#CloseCaisseDialog { background-color: #FFFFFF; color: #0F172A; }
            QDialog#CloseCaisseDialog QLabel { color: #1E293B; }
        """)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)

        lbl_title = QLabel(tr("desks.caisse.recent_bons.daily_caisse.close_dialog_title"))
        lbl_title.setStyleSheet("font-size: 16px; font-weight: 800; color: #B45309;")
        lay.addWidget(lbl_title)

        lbl_sub = QLabel(tr("desks.caisse.recent_bons.daily_caisse.close_dialog_sub"))
        lbl_sub.setWordWrap(True)
        lbl_sub.setStyleSheet("font-size: 12px; color: #475569;")
        lay.addWidget(lbl_sub)

        # Daily Breakdown Card
        recap_card = QFrame()
        recap_card.setObjectName("CloseCaisseBreakdownCard")
        recap_card.setStyleSheet("""
            QFrame#CloseCaisseBreakdownCard {
                background-color: #F8FAFC;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
            QFrame#CloseCaisseBreakdownCard QLabel { border: none; background: transparent; }
        """)
        r_lay = QVBoxLayout(recap_card)
        r_lay.setContentsMargins(14, 10, 14, 10)
        r_lay.setSpacing(6)

        opening_amt = float(self._status.get("opening_amount") or 0.0)
        cash_sales = float(self._status.get("cash_sales_in") or 0.0)
        versements = float(self._status.get("versements_in") or 0.0)
        decharges = float(self._status.get("decharges_out") or 0.0)

        for lbl_key, val, color, bold in (
            ("desks.caisse.recent_bons.daily_caisse.close_row_opening", opening_amt, "#334155", False),
            ("desks.caisse.recent_bons.daily_caisse.close_row_cash_sales", cash_sales, "#15803D", False),
            ("desks.caisse.recent_bons.daily_caisse.close_row_versements", versements, "#4338CA", False),
            ("desks.caisse.recent_bons.daily_caisse.close_row_decharges", decharges, "#B91C1C", False),
            ("desks.caisse.recent_bons.daily_caisse.close_row_available", self._available, "#047857", True),
        ):
            row = QHBoxLayout()
            l_name = QLabel(tr(lbl_key))
            l_val = QLabel(_fmt_money_rtl(val, "DA"))
            weight = "800" if bold else "600"
            size = "13.5px" if bold else "12px"
            l_name.setStyleSheet(f"font-size: {size}; font-weight: {weight}; color: {color};")
            l_val.setStyleSheet(f"font-size: {size}; font-weight: {weight}; color: {color};")
            row.addWidget(l_name)
            row.addStretch(1)
            row.addWidget(l_val)
            r_lay.addLayout(row)
        lay.addWidget(recap_card)

        # Closing inputs
        form = QFormLayout()
        form.setSpacing(10)

        ht_wrap = QHBoxLayout()
        ht_wrap.setSpacing(6)
        self.spn_hand_transfer = QDoubleSpinBox()
        self.spn_hand_transfer.setObjectName("SpnCloseHandTransfer")
        self.spn_hand_transfer.setRange(0.0, 999999999.0)
        self.spn_hand_transfer.setDecimals(2)
        self.spn_hand_transfer.setSingleStep(1000.0)
        self.spn_hand_transfer.setSuffix(" DA")
        self.spn_hand_transfer.setFixedHeight(38)
        self.spn_hand_transfer.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.spn_hand_transfer.setStyleSheet("""
            QDoubleSpinBox#SpnCloseHandTransfer {
                background-color: #FFFBEB;
                border: 1.5px solid #F59E0B;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 14px;
                font-weight: 800;
                color: #0F172A;
            }
            QDoubleSpinBox#SpnCloseHandTransfer:focus { background-color: #FFFFFF; border-color: #B45309; }
        """)
        ht_wrap.addWidget(self.spn_hand_transfer, 1)

        self.btn_withdraw_all = QPushButton(tr("desks.caisse.recent_bons.daily_caisse.close_btn_withdraw_all"))
        self.btn_withdraw_all.setObjectName("BtnCloseWithdrawAll")
        self.btn_withdraw_all.setCursor(Qt.PointingHandCursor)
        self.btn_withdraw_all.setFixedHeight(38)
        self.btn_withdraw_all.setStyleSheet("""
            QPushButton#BtnCloseWithdrawAll {
                background-color: #F8FAFC;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 11.5px;
                font-weight: 700;
            }
            QPushButton#BtnCloseWithdrawAll:hover { background-color: #FEF3C7; border-color: #D97706; color: #B45309; }
        """)
        self.btn_withdraw_all.clicked.connect(self._on_withdraw_all)
        ht_wrap.addWidget(self.btn_withdraw_all)
        form.addRow(tr("desks.caisse.recent_bons.daily_caisse.close_hand_transfer_label"), ht_wrap)

        self.spn_left_in_caisse = QDoubleSpinBox()
        self.spn_left_in_caisse.setObjectName("SpnCloseLeftInCaisse")
        self.spn_left_in_caisse.setRange(0.0, 999999999.0)
        self.spn_left_in_caisse.setDecimals(2)
        self.spn_left_in_caisse.setSingleStep(500.0)
        self.spn_left_in_caisse.setSuffix(" DA")
        self.spn_left_in_caisse.setFixedHeight(38)
        self.spn_left_in_caisse.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.spn_left_in_caisse.setValue(max(0.0, self._available))
        self.spn_left_in_caisse.setStyleSheet("""
            QDoubleSpinBox#SpnCloseLeftInCaisse {
                background-color: #ECFDF5;
                border: 1.5px solid #10B981;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 14px;
                font-weight: 800;
                color: #065F46;
            }
            QDoubleSpinBox#SpnCloseLeftInCaisse:focus { background-color: #FFFFFF; border-color: #047857; }
        """)
        form.addRow(tr("desks.caisse.recent_bons.daily_caisse.close_left_label"), self.spn_left_in_caisse)

        self.txt_notes = QLineEdit()
        self.txt_notes.setObjectName("TxtCloseCaisseNotes")
        self.txt_notes.setFixedHeight(36)
        self.txt_notes.setPlaceholderText(tr("desks.caisse.recent_bons.daily_caisse.close_notes_placeholder"))
        self.txt_notes.setStyleSheet("""
            QLineEdit#TxtCloseCaisseNotes {
                background-color: #F8FAFC;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 12px;
            }
            QLineEdit#TxtCloseCaisseNotes:focus { background-color: #FFFFFF; border-color: #0F766E; }
        """)
        form.addRow(tr("desks.caisse.recent_bons.daily_caisse.close_notes_label"), self.txt_notes)
        lay.addLayout(form)

        self.lbl_diff_warning = QLabel("")
        self.lbl_diff_warning.setWordWrap(True)
        self.lbl_diff_warning.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #B45309;")
        self.lbl_diff_warning.setVisible(False)
        lay.addWidget(self.lbl_diff_warning)

        self.spn_hand_transfer.valueChanged.connect(self._on_hand_transfer_changed)
        self.spn_left_in_caisse.valueChanged.connect(self._on_left_changed)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch(1)

        btn_cancel = QPushButton(tr("desks.caisse.recent_bons.daily_caisse.btn_cancel"))
        btn_cancel.setFixedHeight(36)
        btn_cancel.setCursor(Qt.PointingHandCursor)
        btn_cancel.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 16px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton:hover { background-color: #F1F5F9; }
        """)
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)

        self.btn_confirm = QPushButton(tr("desks.caisse.recent_bons.daily_caisse.btn_confirm_close"))
        self.btn_confirm.setObjectName("BtnConfirmCloseCaisse")
        self.btn_confirm.setFixedHeight(36)
        self.btn_confirm.setDefault(True)
        self.btn_confirm.setCursor(Qt.PointingHandCursor)
        self.btn_confirm.setStyleSheet("""
            QPushButton#BtnConfirmCloseCaisse {
                background-color: #B45309;
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 0 18px;
                font-size: 12px;
                font-weight: 800;
            }
            QPushButton#BtnConfirmCloseCaisse:hover { background-color: #92400E; }
        """)
        self.btn_confirm.clicked.connect(self.accept)
        btn_row.addWidget(self.btn_confirm)
        lay.addLayout(btn_row)

    def _on_withdraw_all(self) -> None:
        self._manual_left_override = False
        self.spn_hand_transfer.setValue(max(0.0, self._available))

    def _on_hand_transfer_changed(self, val: float) -> None:
        if not self._manual_left_override:
            self.spn_left_in_caisse.blockSignals(True)
            self.spn_left_in_caisse.setValue(round(self._available - float(val), 2))
            self.spn_left_in_caisse.blockSignals(False)
        self._update_diff_warning()

    def _on_left_changed(self, _val: float) -> None:
        self._manual_left_override = True
        self._update_diff_warning()

    def _update_diff_warning(self) -> None:
        ht = float(self.spn_hand_transfer.value())
        left = float(self.spn_left_in_caisse.value())
        diff = round((ht + left) - self._available, 2)
        if abs(diff) > 0.01:
            sign = "+" if diff > 0 else ""
            self.lbl_diff_warning.setText(
                tr(
                    "desks.caisse.recent_bons.daily_caisse.close_diff_warning",
                    diff=f"{sign}{_fmt_money_rtl(diff, 'DA')}",
                )
            )
            self.lbl_diff_warning.setVisible(True)
        else:
            self.lbl_diff_warning.setVisible(False)

    def get_values(self) -> Dict[str, Any]:
        return {
            "hand_transfer_amount": round(float(self.spn_hand_transfer.value()), 2),
            "left_in_caisse": round(float(self.spn_left_in_caisse.value()), 2),
            "notes": self.txt_notes.text().strip(),
        }


class _CashSessionsHistoryDialog(QDialog):
    """Modal history browser for POS_Cash_Sessions (ouverture, disponible, transfert à main, laissé en caisse)."""

    def __init__(self, data_manager: Any = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.setObjectName("CashSessionsHistoryDialog")
        self.setModal(True)
        self.resize(1040, 540)
        self.setMinimumSize(760, 420)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.caisse.recent_bons.daily_caisse.history_dialog_title"))
        self.setStyleSheet("""
            QDialog#CashSessionsHistoryDialog { background-color: #F8FAFC; color: #0F172A; }
            QDialog#CashSessionsHistoryDialog QLabel { color: #1E293B; }
        """)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        # Header & date filter bar
        top = QHBoxLayout()
        top.setSpacing(8)

        lbl_title = QLabel(tr("desks.caisse.recent_bons.daily_caisse.history_dialog_title"))
        lbl_title.setStyleSheet("font-size: 15px; font-weight: 800; color: #0F172A;")
        top.addWidget(lbl_title)
        top.addStretch(1)

        lbl_from = QLabel(tr("desks.caisse.recent_bons.daily_caisse.history_from"))
        lbl_from.setStyleSheet("font-size: 12px; font-weight: 700; color: #475569;")
        self.date_from = QDateEdit(QDate.currentDate().addDays(-30))
        self.date_from.setCalendarPopup(True)
        self.date_from.setFixedHeight(34)
        self.date_from.setFixedWidth(125)

        lbl_to = QLabel(tr("desks.caisse.recent_bons.daily_caisse.history_to"))
        lbl_to.setStyleSheet("font-size: 12px; font-weight: 700; color: #475569;")
        self.date_to = QDateEdit(QDate.currentDate())
        self.date_to.setCalendarPopup(True)
        self.date_to.setFixedHeight(34)
        self.date_to.setFixedWidth(125)

        self.btn_refresh = QPushButton(tr("desks.caisse.recent_bons.daily_caisse.history_btn_refresh"))
        self.btn_refresh.setObjectName("BtnHistoryRefresh")
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.setFixedHeight(34)
        self.btn_refresh.setStyleSheet("""
            QPushButton#BtnHistoryRefresh {
                background-color: #FFFFFF;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 14px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton#BtnHistoryRefresh:hover {
                background-color: #F1F5F9;
                border-color: #0F766E;
                color: #0F766E;
            }
        """)
        self.btn_refresh.clicked.connect(self.load_sessions)

        top.addWidget(lbl_from)
        top.addWidget(self.date_from)
        top.addWidget(lbl_to)
        top.addWidget(self.date_to)
        top.addWidget(self.btn_refresh)
        lay.addLayout(top)

        self.table = QTableWidget(0, 10)
        self.table.setObjectName("CashSessionsHistoryTable")
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.horizontalHeader().setFixedHeight(36)
        self.table.setShowGrid(False)
        self.table.setItemDelegate(_RecentTextDelegate(self.table))
        self.table.setHorizontalHeaderLabels([
            tr("desks.caisse.recent_bons.daily_caisse.history_headers.session_no"),
            tr("desks.caisse.recent_bons.daily_caisse.history_headers.opened_at"),
            tr("desks.caisse.recent_bons.daily_caisse.history_headers.closed_at"),
            tr("desks.caisse.recent_bons.daily_caisse.history_headers.status"),
            tr("desks.caisse.recent_bons.daily_caisse.history_headers.opening"),
            tr("desks.caisse.recent_bons.daily_caisse.history_headers.expected"),
            tr("desks.caisse.recent_bons.daily_caisse.history_headers.hand_transfer"),
            tr("desks.caisse.recent_bons.daily_caisse.history_headers.left_in_caisse"),
            tr("desks.caisse.recent_bons.daily_caisse.history_headers.diff"),
            tr("desks.caisse.recent_bons.daily_caisse.history_headers.notes"),
        ])
        self.table.setStyleSheet("""
            QTableWidget#CashSessionsHistoryTable {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
                font-size: 12px;
                color: #1E293B;
                alternate-background-color: #F8FAFC;
                selection-background-color: #E6F4F1;
                selection-color: #0F172A;
            }
            QTableWidget#CashSessionsHistoryTable QHeaderView::section {
                background-color: #F8FAFC;
                color: #334155;
                font-weight: 700;
                font-size: 11.5px;
                border: none;
                border-bottom: 2px solid #0E7471;
                border-right: 1px solid #E2E8F0;
                padding: 6px 8px;
            }
        """)
        hh = self.table.horizontalHeader()
        for col in range(9):
            hh.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(9, QHeaderView.Stretch)

        lay.addWidget(self.table, 1)

        self.lbl_empty = QLabel(tr("desks.caisse.recent_bons.daily_caisse.history_empty"))
        self.lbl_empty.setAlignment(Qt.AlignCenter)
        self.lbl_empty.setStyleSheet("font-size: 12.5px; font-weight: 600; color: #64748B; padding: 12px;")
        self.lbl_empty.setVisible(False)
        lay.addWidget(self.lbl_empty)

        self.load_sessions()

    def load_sessions(self) -> None:
        rows: List[Dict[str, Any]] = []
        if (
            self.data_manager is not None
            and hasattr(self.data_manager, "cash_sessions")
            and hasattr(self.data_manager.cash_sessions, "get_cash_sessions_report")
        ):
            try:
                d_from = self.date_from.date().toString("yyyy-MM-dd")
                d_to = self.date_to.date().toString("yyyy-MM-dd")
                res = self.data_manager.cash_sessions.get_cash_sessions_report(
                    start_date=d_from, end_date=d_to
                )
                if isinstance(res, list):
                    rows = res
            except Exception as err:
                logger.error(f"Error loading cash sessions history: {err}")

        self.table.setRowCount(0)
        self.lbl_empty.setVisible(not bool(rows))
        self.table.setVisible(bool(rows))
        if not rows:
            return

        live_status: Dict[str, Any] = {}
        if (
            self.data_manager is not None
            and hasattr(self.data_manager, "cash_sessions")
            and hasattr(self.data_manager.cash_sessions, "get_daily_caisse_status")
        ):
            try:
                ls = self.data_manager.cash_sessions.get_daily_caisse_status()
                if isinstance(ls, dict):
                    live_status = ls
            except Exception:
                live_status = {}

        for r_idx, s in enumerate(rows):
            self.table.insertRow(r_idx)
            raw_st = str(s.get("Status") or "Open").upper()
            st_lbl = (
                tr("desks.caisse.recent_bons.card_la_caisse_status_open")
                if raw_st == "OPEN"
                else tr("desks.caisse.recent_bons.card_la_caisse_status_closed")
            )
            opening = float(s.get("Opening_Amount") or 0.0)
            expected = float(s.get("Expected_Cash") or 0.0)
            if raw_st == "OPEN":
                # Open sessions store net cash delta in Expected_Cash; display full drawer balance
                # matching the Daily Caisse panel (Opening + Net Delta).
                if live_status.get("session_id") and int(live_status["session_id"]) == int(s.get("Cash_Session_ID") or 0):
                    expected = float(live_status.get("current_balance") or (opening + expected))
                else:
                    expected = round(opening + expected, 2)
            ht = float(s.get("Hand_Transfer_Amount") or 0.0)
            left_val = s.get("Closing_Left_In_Caisse")
            left_str = _fmt_money_rtl(float(left_val), "DA") if left_val is not None else "—"
            diff_val = s.get("Cash_Difference")
            diff_str = _fmt_money_rtl(float(diff_val), "DA") if diff_val is not None else "—"

            vals = [
                str(s.get("Session_No") or ""),
                str(s.get("Opened_At") or "")[:16],
                str(s.get("Closed_At") or "—")[:16],
                st_lbl,
                _fmt_money_rtl(opening, "DA"),
                _fmt_money_rtl(expected, "DA"),
                _fmt_money_rtl(ht, "DA"),
                left_str,
                diff_str,
                str(s.get("Notes") or ""),
            ]
            for c_idx, txt in enumerate(vals):
                it = QTableWidgetItem(txt)
                if c_idx in (4, 5, 6, 7, 8):
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                elif c_idx in (0, 1, 2, 3):
                    it.setTextAlignment(Qt.AlignCenter)
                if c_idx == 3:
                    it.setForeground(QColor("#15803D" if raw_st == "OPEN" else "#334155"))
                    it.setFont(QFont("Segoe UI", 9, QFont.Bold))
                elif c_idx == 8 and diff_val is not None and abs(float(diff_val)) > 0.01:
                    it.setForeground(QColor("#DC2626"))
                    it.setFont(QFont("Segoe UI", 9, QFont.Bold))
                self.table.setItem(r_idx, c_idx, it)


class CaisseRecentBonsHub(QWidget):
    """
    Full-width recent bons hub embedded inside CashierDeskWidget.
    Gives every Bon Type its own dedicated, clear interactive section card +
    comprehensive table with direct 1-click printing on every row.
    """

    bonsCountChanged = Signal(int)

    def __init__(
        self,
        data_manager: Any = None,
        on_view_articles: Optional[Callable[[Dict[str, Any]], None]] = None,
        embed_status_panel: bool = True,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self._on_view_articles_cb = on_view_articles
        self._embed_status_panel = bool(embed_status_panel)
        self._all_bons: List[Dict[str, Any]] = []
        self._filtered_bons: List[Dict[str, Any]] = []
        self._active_type: str = "ALL"
        self._dir_filter: str = "ALL"  # ALL | SORTIE | ENTREE
        self._status_filter: str = "ALL"
        self._daily_status: Dict[str, Any] = {
            "status": "NOT_OPENED",
            "session_id": None,
            "opening_amount": 0.0,
            "cash_sales_in": 0.0,
            "versements_in": 0.0,
            "total_in": 0.0,
            "decharges_out": 0.0,
            "decharges_total": 0.0,
            "decharges_count": 0,
            "current_balance": 0.0,
            "hand_transfer_amount": 0.0,
            "left_in_caisse": 0.0,
            "suggested_opening_amount": 0.0,
        }
        self._initialized = False

        self.setObjectName("CaisseRecentBonsHub")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(
            "QWidget#CaisseRecentBonsHub { background-color: #F8FAFC; "
            "font-family: 'Cairo', 'Tajawal', 'Segoe UI Variable', 'Segoe UI', 'Tahoma', sans-serif; }"
            "QWidget#CaisseRecentBonsHub QWidget { "
            "font-family: 'Cairo', 'Tajawal', 'Segoe UI Variable', 'Segoe UI', 'Tahoma', sans-serif; }"
        )

        self._init_ui()
        self.retranslate_ui()
        self._initialized = True
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 4, 6, 6)
        root.setSpacing(10)

        # 1. Caisse Status Panel (Décharges + La Caisse + Open/Close/Hand-transfer strip)
        # Can be embedded above the table or mounted as its own dedicated inner tab.
        self.caisse_status_panel = QWidget(self if self._embed_status_panel else None)
        self.caisse_status_panel.setObjectName("CaisseStatusTabPanel")
        self.caisse_status_panel.setAttribute(Qt.WA_StyledBackground, True)
        self.caisse_status_panel.setStyleSheet("QWidget#CaisseStatusTabPanel { background-color: #F8FAFC; }")
        sp_lay = QVBoxLayout(self.caisse_status_panel)
        sp_lay.setContentsMargins(0 if self._embed_status_panel else 6, 0 if self._embed_status_panel else 4, 0 if self._embed_status_panel else 6, 0 if self._embed_status_panel else 6)
        sp_lay.setSpacing(10)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(10)
        self.type_cards: Dict[str, _BonTypeCard] = {}

        self.decharges_card = _CaisseIndicatorCard(
            obj_name="CaisseIndicatorCard_DECHARGES",
            accent="#DC2626",
            bg="#FEF2F2",
            border="#FECACA",
            pill_bg="#FEE2E2",
            pill_fg="#B91C1C",
            pill_bc="#FECACA",
            icon_name="payment",
            clickable=False,
        )
        cards_row.addWidget(self.decharges_card, 1)

        self.la_caisse_card = _CaisseIndicatorCard(
            obj_name="CaisseIndicatorCard_LA_CAISSE",
            accent="#047857",
            bg="#ECFDF5",
            border="#A7F3D0",
            pill_bg="#FEF3C7",
            pill_fg="#B45309",
            pill_bc="#FDE68A",
            icon_name="kpi_wallet",
            clickable=True,
        )
        self.la_caisse_card.clicked.connect(self._on_caisse_cycle_action_clicked)
        cards_row.addWidget(self.la_caisse_card, 1)
        sp_lay.addLayout(cards_row)

        # 1b. Daily Caisse Cycle Strip (Ouverture matin / Disponible / Transfert à main / Laissé en caisse)
        self.daily_caisse_bar = QFrame()
        self.daily_caisse_bar.setObjectName("DailyCaisseStrip")
        self.daily_caisse_bar.setStyleSheet("""
            QFrame#DailyCaisseStrip {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }
            QFrame#DailyCaisseStrip QLabel { border: none; background: transparent; }
        """)
        dc_lay = QHBoxLayout(self.daily_caisse_bar)
        dc_lay.setContentsMargins(14, 9, 14, 9)
        dc_lay.setSpacing(14)

        self.lbl_daily_status_pill = QLabel()
        self.lbl_daily_status_pill.setObjectName("DailyCaisseStatusPill")
        dc_lay.addWidget(self.lbl_daily_status_pill)

        def _make_daily_metric(val_color: str) -> tuple:
            box = QVBoxLayout()
            box.setSpacing(1)
            l_cap = QLabel()
            l_cap.setStyleSheet("font-size: 10.5px; font-weight: 700; color: #64748B;")
            l_val = QLabel(_fmt_money_rtl(0.0, "DA"))
            l_val.setStyleSheet(f"font-size: 13.5px; font-weight: 800; color: {val_color};")
            box.addWidget(l_cap)
            box.addWidget(l_val)
            return box, l_cap, l_val

        m_open, self.lbl_cap_opening, self.lbl_val_opening = _make_daily_metric("#0F172A")
        m_avail, self.lbl_cap_available, self.lbl_val_available = _make_daily_metric("#047857")
        m_ht, self.lbl_cap_hand_transfer, self.lbl_val_hand_transfer = _make_daily_metric("#B45309")
        m_left, self.lbl_cap_left_in_caisse, self.lbl_val_left_in_caisse = _make_daily_metric("#0F766E")

        for idx_m, m_box in enumerate((m_open, m_avail, m_ht, m_left)):
            if idx_m > 0:
                sep = QFrame()
                sep.setFrameShape(QFrame.VLine)
                sep.setStyleSheet("color: #E2E8F0; background-color: #E2E8F0; max-width: 1px;")
                dc_lay.addWidget(sep)
            dc_lay.addLayout(m_box, 1)

        self.btn_caisse_history = QPushButton()
        self.btn_caisse_history.setObjectName("BtnDailyCaisseHistory")
        self.btn_caisse_history.setIcon(get_duotone_icon("statement", 14))
        self.btn_caisse_history.setIconSize(QSize(14, 14))
        self.btn_caisse_history.setCursor(Qt.PointingHandCursor)
        self.btn_caisse_history.setFixedHeight(36)
        self.btn_caisse_history.setStyleSheet("""
            QPushButton#BtnDailyCaisseHistory {
                background-color: #FFFFFF;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton#BtnDailyCaisseHistory:hover {
                background-color: #F1F5F9;
                border-color: #0F766E;
                color: #0F766E;
            }
        """)
        self.btn_caisse_history.clicked.connect(self._open_caisse_history_dialog)
        dc_lay.addWidget(self.btn_caisse_history)

        self.btn_caisse_cycle_action = QPushButton()
        self.btn_caisse_cycle_action.setObjectName("BtnDailyCaisseCycle")
        self.btn_caisse_cycle_action.setCursor(Qt.PointingHandCursor)
        self.btn_caisse_cycle_action.setFixedHeight(36)
        self.btn_caisse_cycle_action.clicked.connect(self._on_caisse_cycle_action_clicked)
        dc_lay.addWidget(self.btn_caisse_cycle_action)

        sp_lay.addWidget(self.daily_caisse_bar)
        if not self._embed_status_panel:
            sp_lay.addStretch(1)
        else:
            root.addWidget(self.caisse_status_panel)

        # 2. Main Bons Listing Card
        main_card = QFrame()
        main_card.setObjectName("CaisseRecentListCard")
        main_card.setStyleSheet("""
            QFrame#CaisseRecentListCard {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }
            QFrame#CaisseRecentListCard QLabel { border: none; background: transparent; }
        """)
        c_lay = QVBoxLayout(main_card)
        c_lay.setContentsMargins(14, 12, 14, 10)
        c_lay.setSpacing(10)

        # 2a. Active Bon Type Section Banner + Show All Toggle + Primary Print/PDF/Products Actions
        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(8)

        self.lbl_section_banner = QLabel()
        self.lbl_section_banner.setStyleSheet("font-size: 14px; font-weight: 800; color: #0F172A;")
        hdr_row.addWidget(self.lbl_section_banner)

        self.btn_show_all_types = QPushButton()
        self.btn_show_all_types.setObjectName("BtnRecentShowAll")
        self.btn_show_all_types.setCheckable(True)
        self.btn_show_all_types.setChecked(True)
        self.btn_show_all_types.setCursor(Qt.PointingHandCursor)
        self.btn_show_all_types.setFixedHeight(30)
        self.btn_show_all_types.setStyleSheet("""
            QPushButton#BtnRecentShowAll {
                background-color: #F8FAFC;
                color: #475569;
                border: 1px solid #CBD5E1;
                border-radius: 15px;
                padding: 0 12px;
                font-size: 11.5px;
                font-weight: 700;
            }
            QPushButton#BtnRecentShowAll:checked {
                background-color: #0E7471;
                color: #FFFFFF;
                border-color: #0E7471;
            }
            QPushButton#BtnRecentShowAll:hover:!checked {
                background-color: #F1F5F9;
                border-color: #94A3B8;
            }
        """)
        self.btn_show_all_types.clicked.connect(lambda: self.select_bon_type("ALL"))
        self.btn_show_all_types.setVisible(False)
        hdr_row.addWidget(self.btn_show_all_types)

        hdr_row.addStretch(1)

        self.btn_view_items = QPushButton()
        self.btn_view_items.setObjectName("BtnRecentViewItems")
        self.btn_view_items.setIcon(get_duotone_icon("statement", 14))
        self.btn_view_items.setIconSize(QSize(14, 14))
        self.btn_view_items.setCursor(Qt.PointingHandCursor)
        self.btn_view_items.setFixedHeight(34)
        self.btn_view_items.setStyleSheet("""
            QPushButton#BtnRecentViewItems {
                background-color: #FFFFFF;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton#BtnRecentViewItems:hover:enabled {
                background-color: #F1F5F9;
                border-color: #0E7471;
                color: #0E7471;
            }
            QPushButton#BtnRecentViewItems:disabled {
                background-color: #F8FAFC;
                color: #94A3B8;
                border-color: #E2E8F0;
            }
        """)
        self.btn_driver_cash = QPushButton(
            "💰 أموال السائقين PL" if is_rtl() else "💰 Livreurs PL"
        )
        self.btn_driver_cash.setObjectName("BtnCaisseDriverCash")
        self.btn_driver_cash.setCursor(Qt.PointingHandCursor)
        self.btn_driver_cash.setFixedHeight(34)
        self.btn_driver_cash.setToolTip("متابعة المبالغ المعلقة عند السائقين لوصولات الدفع عند الاستلام (PL) واستلامها في الصندوق")
        self.btn_driver_cash.setStyleSheet("""
            QPushButton#BtnCaisseDriverCash {
                background-color: #FFFBEB;
                color: #B45309;
                border: 1.5px solid #FCD34D;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 12px;
                font-weight: 800;
            }
            QPushButton#BtnCaisseDriverCash:hover {
                background-color: #FEF3C7;
                border-color: #D97706;
            }
        """)
        self.btn_driver_cash.clicked.connect(self._open_driver_cash_dialog)
        hdr_row.addWidget(self.btn_driver_cash)

        self.btn_view_items.clicked.connect(self._on_view_selected_items)
        hdr_row.addWidget(self.btn_view_items)

        self.btn_save_pdf = QPushButton()
        self.btn_save_pdf.setObjectName("BtnRecentSavePdf")
        self.btn_save_pdf.setIcon(get_duotone_icon("pdf_doc", 14))
        self.btn_save_pdf.setIconSize(QSize(14, 14))
        self.btn_save_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_save_pdf.setFixedHeight(34)
        self.btn_save_pdf.setStyleSheet("""
            QPushButton#BtnRecentSavePdf {
                background-color: #FFFFFF;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton#BtnRecentSavePdf:hover:enabled {
                background-color: #F1F5F9;
                border-color: #0E7471;
                color: #0E7471;
            }
            QPushButton#BtnRecentSavePdf:disabled {
                background-color: #F8FAFC;
                color: #94A3B8;
                border-color: #E2E8F0;
            }
        """)
        self.btn_save_pdf.clicked.connect(self._on_save_selected_pdf)
        hdr_row.addWidget(self.btn_save_pdf)

        self.btn_print_selected = QPushButton()
        self.btn_print_selected.setObjectName("BtnRecentPrintPrimary")
        self.btn_print_selected.setIcon(get_duotone_icon("print_white", 14))
        self.btn_print_selected.setIconSize(QSize(14, 14))
        self.btn_print_selected.setCursor(Qt.PointingHandCursor)
        self.btn_print_selected.setFixedHeight(34)
        self.btn_print_selected.setStyleSheet("""
            QPushButton#BtnRecentPrintPrimary {
                background-color: #0E7471;
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 0 16px;
                font-size: 12px;
                font-weight: 800;
            }
            QPushButton#BtnRecentPrintPrimary:hover:enabled { background-color: #0A5C59; }
            QPushButton#BtnRecentPrintPrimary:pressed:enabled { background-color: #084846; }
            QPushButton#BtnRecentPrintPrimary:disabled {
                background-color: #E2E8F0;
                color: #94A3B8;
            }
        """)
        self.btn_print_selected.clicked.connect(self._on_print_selected)
        hdr_row.addWidget(self.btn_print_selected)

        c_lay.addLayout(hdr_row)

        # 2b. Pane-Scoped Search + Date Filter + Status Pills Toolbar
        tb_row = QHBoxLayout()
        tb_row.setSpacing(8)

        self.txt_search = QLineEdit()
        self.txt_search.setObjectName("RecentBonsSearchInput")
        self.txt_search.setClearButtonEnabled(True)
        self.txt_search.setFixedHeight(36)
        self.txt_search.setMinimumWidth(220)
        self.txt_search.setMaximumWidth(340)
        self.txt_search.setStyleSheet("""
            QLineEdit#RecentBonsSearchInput {
                background-color: #F8FAFC;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 12px;
                color: #0F172A;
            }
            QLineEdit#RecentBonsSearchInput:focus {
                background-color: #FFFFFF;
                border: 1.5px solid #0E7471;
            }
        """)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(180)
        self._search_timer.timeout.connect(self._apply_filters)
        self.txt_search.textChanged.connect(self._search_timer.start)
        self.txt_search.returnPressed.connect(self._apply_filters)
        tb_row.addWidget(self.txt_search, 1)

        # Date Filter (فلتر التاريخ)
        self.chk_date_filter = QCheckBox()
        self.chk_date_filter.setObjectName("RecentBonsDateFilterChk")
        self.chk_date_filter.setCursor(Qt.PointingHandCursor)
        self.chk_date_filter.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        self.chk_date_filter.toggled.connect(self._on_date_filter_toggled)
        tb_row.addWidget(self.chk_date_filter)

        date_qss = """
            QDateEdit {
                background-color: #F8FAFC;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 8px;
                font-size: 12px;
                color: #0F172A;
                min-width: 112px;
            }
            QDateEdit:focus {
                background-color: #FFFFFF;
                border: 1.5px solid #0E7471;
            }
        """
        self.lbl_date_from = QLabel()
        self.lbl_date_from.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #64748B; border: none;")
        tb_row.addWidget(self.lbl_date_from)

        self.date_from = QDateEdit()
        self.date_from.setObjectName("RecentBonsDateFrom")
        self.date_from.setCalendarPopup(True)
        self.date_from.setDisplayFormat("yyyy-MM-dd")
        self.date_from.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.date_from.setFixedHeight(34)
        self.date_from.setStyleSheet(date_qss)
        self.date_from.setDate(QDate.currentDate())
        self.date_from.dateChanged.connect(self._on_date_range_changed)
        tb_row.addWidget(self.date_from)

        self.lbl_date_to = QLabel()
        self.lbl_date_to.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #64748B; border: none;")
        tb_row.addWidget(self.lbl_date_to)

        self.date_to = QDateEdit()
        self.date_to.setObjectName("RecentBonsDateTo")
        self.date_to.setCalendarPopup(True)
        self.date_to.setDisplayFormat("yyyy-MM-dd")
        self.date_to.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.date_to.setFixedHeight(34)
        self.date_to.setStyleSheet(date_qss)
        self.date_to.setDate(QDate.currentDate())
        self.date_to.dateChanged.connect(self._on_date_range_changed)
        tb_row.addWidget(self.date_to)

        self._status_group = QButtonGroup(self)
        self._status_group.setExclusive(True)
        self._status_btns: Dict[str, QPushButton] = {}
        for idx, st_key in enumerate(("ALL", "PENDING", "SURPLUS", "DONE")):
            btn = QPushButton()
            btn.setObjectName("RecentStatusPill")
            btn.setCheckable(True)
            btn.setChecked(st_key == "ALL")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(32)
            btn.setProperty("status_key", st_key)
            btn.setStyleSheet("""
                QPushButton#RecentStatusPill {
                    background-color: #F8FAFC;
                    color: #475569;
                    border: 1px solid #CBD5E1;
                    border-radius: 16px;
                    padding: 0 12px;
                    font-size: 11.5px;
                    font-weight: 600;
                }
                QPushButton#RecentStatusPill:hover:!checked {
                    background-color: #F1F5F9;
                    color: #0F172A;
                }
                QPushButton#RecentStatusPill:checked {
                    background-color: #0F172A;
                    color: #FFFFFF;
                    border-color: #0F172A;
                }
            """)
            self._status_group.addButton(btn, idx)
            self._status_btns[st_key] = btn
            tb_row.addWidget(btn)
        self._status_group.buttonClicked.connect(self._on_status_pill_clicked)
        tb_row.addStretch(1)

        c_lay.addLayout(tb_row)

        # 2b-bis. Bon Type Filter Pills (ALL / PC / PL / V / CR)
        type_row = QHBoxLayout()
        type_row.setContentsMargins(0, 0, 0, 0)
        type_row.setSpacing(6)
        self.lbl_type_filter = QLabel(tr("desks.caisse.unified.lbl_bon_type"))
        self.lbl_type_filter.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #475569; border: none;")
        type_row.addWidget(self.lbl_type_filter)

        self._type_filter_group = QButtonGroup(self)
        self._type_filter_group.setExclusive(True)
        self._type_filter_btns: Dict[str, QPushButton] = {}
        for idx, t_key in enumerate(("ALL",) + BON_TYPE_ORDER):
            t_btn = QPushButton()
            t_btn.setObjectName(f"RecentTypePill_{t_key}")
            t_btn.setCheckable(True)
            t_btn.setChecked(t_key == "ALL")
            t_btn.setCursor(Qt.PointingHandCursor)
            t_btn.setFixedHeight(28)
            t_btn.setProperty("bond_type_key", t_key)
            if t_key in BON_TYPE_THEME:
                th = BON_TYPE_THEME[t_key]
                t_btn.setToolTip(tr(th["title_key"]))
                t_btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: #FFFFFF;
                        color: {th['pill_fg']};
                        border: 1px solid {th['pill_bc']};
                        border-radius: 14px;
                        padding: 0 12px;
                        font-size: 11.5px;
                        font-weight: 800;
                    }}
                    QPushButton:hover:!checked {{
                        background-color: {th['bg']};
                    }}
                    QPushButton:checked {{
                        background-color: {th['accent']};
                        color: #FFFFFF;
                        border-color: {th['accent']};
                    }}
                """)
            else:
                t_btn.setStyleSheet("""
                    QPushButton {
                        background-color: #F8FAFC;
                        color: #475569;
                        border: 1px solid #CBD5E1;
                        border-radius: 14px;
                        padding: 0 12px;
                        font-size: 11.5px;
                        font-weight: 700;
                    }
                    QPushButton:hover:!checked {
                        background-color: #F1F5F9;
                        color: #0F172A;
                    }
                    QPushButton:checked {
                        background-color: #0E7471;
                        color: #FFFFFF;
                        border-color: #0E7471;
                    }
                """)
            self._type_filter_group.addButton(t_btn, idx)
            self._type_filter_btns[t_key] = t_btn
            type_row.addWidget(t_btn)
        self._type_filter_group.buttonClicked.connect(lambda b: self.select_bon_type(str(b.property("bond_type_key") or "ALL")))

        # Direction separator + simple Sortie / Entrée quick pills
        sep_dir = QFrame()
        sep_dir.setFrameShape(QFrame.VLine)
        sep_dir.setFixedHeight(18)
        sep_dir.setStyleSheet("color: #CBD5E1; background-color: #CBD5E1; margin: 0 4px;")
        type_row.addWidget(sep_dir)

        self.btn_dir_sortie = QPushButton("📤 خروج" if is_rtl() else "📤 Sortie")
        self.btn_dir_sortie.setCheckable(True)
        self.btn_dir_sortie.setCursor(Qt.PointingHandCursor)
        self.btn_dir_sortie.setFixedHeight(28)
        self.btn_dir_sortie.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF; color: #0F766E;
                border: 1.5px solid #5EEAD4; border-radius: 14px;
                padding: 0 12px; font-size: 11.5px; font-weight: 800;
            }
            QPushButton:hover:!checked { background-color: #F0FDFA; }
            QPushButton:checked { background-color: #0F766E; color: #FFFFFF; border-color: #0F766E; }
        """)
        self.btn_dir_sortie.clicked.connect(lambda: self._on_dir_filter_clicked("SORTIE"))
        type_row.addWidget(self.btn_dir_sortie)

        self.btn_dir_entree = QPushButton("📥 دخول" if is_rtl() else "📥 Entrée")
        self.btn_dir_entree.setCheckable(True)
        self.btn_dir_entree.setCursor(Qt.PointingHandCursor)
        self.btn_dir_entree.setFixedHeight(28)
        self.btn_dir_entree.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF; color: #0369A1;
                border: 1.5px solid #7DD3FC; border-radius: 14px;
                padding: 0 12px; font-size: 11.5px; font-weight: 800;
            }
            QPushButton:hover:!checked { background-color: #E0F2FE; }
            QPushButton:checked { background-color: #0284C7; color: #FFFFFF; border-color: #0284C7; }
        """)
        self.btn_dir_entree.clicked.connect(lambda: self._on_dir_filter_clicked("ENTREE"))
        type_row.addWidget(self.btn_dir_entree)

        type_row.addStretch(1)
        c_lay.addLayout(type_row)

        # 2c. Full-Width Recent Bons Table + Empty State Stack
        self.table_stack = QStackedWidget()

        self.table = QTableWidget(0, 10)
        self.table.setObjectName("CaisseRecentBonsTable")
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(48)
        self.table.horizontalHeader().setFixedHeight(40)
        self.table.setShowGrid(False)
        self.table.setItemDelegate(_RecentTextDelegate(self.table))
        badge_del = _RecentBadgeDelegate(self.table)
        self.table.setItemDelegateForColumn(1, badge_del)
        self.table.setItemDelegateForColumn(3, badge_del)
        self.table.setItemDelegateForColumn(8, badge_del)
        self.table.setStyleSheet("""
            QTableWidget#CaisseRecentBonsTable {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
                font-size: 13px;
                color: #0F172A;
                selection-background-color: #F0FDFA;
                selection-color: #0F172A;
                alternate-background-color: #F8FAFC;
            }
            QTableWidget#CaisseRecentBonsTable::item {
                padding: 0px;
                border-bottom: 1px solid #F1F5F9;
            }
            QTableWidget#CaisseRecentBonsTable::item:selected {
                background-color: #F0FDFA;
                color: #0F172A;
            }
            QTableWidget#CaisseRecentBonsTable QHeaderView::section {
                background-color: #F8FAFC;
                color: #475569;
                font-weight: 800;
                font-size: 12.5px;
                border: none;
                border-bottom: 2px solid #0E7471;
                border-right: 1px solid #F1F5F9;
                padding: 8px 10px;
            }
        """)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.Stretch)
        hh.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(7, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(8, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(9, QHeaderView.Fixed)
        self.table.setColumnWidth(9, 148)

        self.table.itemSelectionChanged.connect(self._sync_toolbar_selection_state)
        self.table.cellDoubleClicked.connect(lambda _r, _c: self._open_unified_card_selected())

        # Empty State
        self.empty_box = QFrame()
        self.empty_box.setObjectName("RecentBonsEmptyBox")
        self.empty_box.setStyleSheet("""
            QFrame#RecentBonsEmptyBox {
                background-color: #F8FAFC;
                border: 1px dashed #CBD5E1;
                border-radius: 8px;
            }
            QFrame#RecentBonsEmptyBox QLabel { border: none; background: transparent; }
        """)
        e_lay = QVBoxLayout(self.empty_box)
        e_lay.setAlignment(Qt.AlignCenter)
        e_lay.setSpacing(6)
        self.lbl_empty_title = QLabel()
        self.lbl_empty_title.setAlignment(Qt.AlignCenter)
        self.lbl_empty_title.setStyleSheet("font-size: 14px; font-weight: 700; color: #334155;")
        self.lbl_empty_sub = QLabel()
        self.lbl_empty_sub.setAlignment(Qt.AlignCenter)
        self.lbl_empty_sub.setStyleSheet("font-size: 12px; color: #64748B;")
        self.btn_empty_reset = QPushButton()
        self.btn_empty_reset.setObjectName("BtnRecentEmptyReset")
        self.btn_empty_reset.setCursor(Qt.PointingHandCursor)
        self.btn_empty_reset.setFixedHeight(32)
        self.btn_empty_reset.setStyleSheet("""
            QPushButton#BtnRecentEmptyReset {
                background-color: #FFFFFF;
                color: #0E7471;
                border: 1px solid #0E7471;
                border-radius: 6px;
                padding: 0 14px;
                font-size: 12px;
                font-weight: 700;
                margin-top: 6px;
            }
            QPushButton#BtnRecentEmptyReset:hover { background-color: #F0FDFA; }
        """)
        self.btn_empty_reset.clicked.connect(self._reset_filters)
        e_lay.addWidget(self.lbl_empty_title)
        e_lay.addWidget(self.lbl_empty_sub)
        e_lay.addWidget(self.btn_empty_reset, 0, Qt.AlignCenter)

        self.table_stack.addWidget(self.table)
        self.table_stack.addWidget(self.empty_box)
        c_lay.addWidget(self.table_stack, 1)

        self.lbl_footer = QLabel()
        self.lbl_footer.setStyleSheet("font-size: 11.5px; color: #64748B; font-weight: 600;")
        c_lay.addWidget(self.lbl_footer)

        root.addWidget(main_card, 1)
        self._sync_toolbar_selection_state()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def refresh_bons(self, fallback_orders: Optional[List[Dict[str, Any]]] = None) -> None:
        bons: List[Dict[str, Any]] = []
        if self.data_manager and hasattr(self.data_manager, "bonds") and hasattr(self.data_manager.bonds, "get_caisse_recent_bons"):
            try:
                res = self.data_manager.bonds.get_caisse_recent_bons(limit=200)
                if isinstance(res, list):
                    bons = res
            except Exception as err:
                logger.error(f"Error refreshing recent Caisse bons: {err}")
        if not bons and fallback_orders:
            bons = [dict(o) for o in fallback_orders]

        # Include all 4 Bon types (PC / PL / V / CR) + read-only Bon d'Entrée traces (BE) from Achats & Entrées
        bons = [
            b for b in bons
            if str(b.get("Bond_Type") or "BON_C").upper() in BON_TYPE_ORDER
        ]
        try:
            from database.reception_trace import fetch_recent_reception_traces
            entry_traces = fetch_recent_reception_traces(data_manager=self.data_manager, limit=30)
            bons = list(entry_traces) + list(bons)
            bons.sort(key=lambda x: str(x.get("Order_Date") or ""), reverse=True)
        except Exception as err:
            logger.debug(f"Reception traces skipped in Caisse recent bons: {err}")

        self._all_bons = bons
        sales_only_count = sum(1 for b in bons if not b.get("is_entry_trace"))
        self.bonsCountChanged.emit(sales_only_count)
        self.refresh_caisse_status()
        self._update_type_cards()
        self._apply_filters()

    def refresh_caisse_status(self) -> None:
        """Loads live daily Caisse status (ouverture, entrées, décharges, solde, transfert à main, laissé)."""
        status: Dict[str, Any] = {
            "status": "NOT_OPENED",
            "session_id": None,
            "opening_amount": 0.0,
            "cash_sales_in": 0.0,
            "versements_in": 0.0,
            "total_in": 0.0,
            "decharges_out": 0.0,
            "decharges_total": 0.0,
            "decharges_count": 0,
            "current_balance": 0.0,
            "hand_transfer_amount": 0.0,
            "left_in_caisse": 0.0,
            "suggested_opening_amount": 0.0,
        }
        loaded_from_sessions = False
        if (
            self.data_manager is not None
            and hasattr(self.data_manager, "cash_sessions")
            and hasattr(self.data_manager.cash_sessions, "get_daily_caisse_status")
        ):
            try:
                res = self.data_manager.cash_sessions.get_daily_caisse_status()
                if isinstance(res, dict) and "status" in res:
                    status.update(res)
                    loaded_from_sessions = True
            except Exception as err:
                logger.error(f"Error loading daily caisse status: {err}")

        if (
            not loaded_from_sessions
            and self.data_manager is not None
            and hasattr(self.data_manager, "decharges")
            and hasattr(self.data_manager.decharges, "get_decharges")
        ):
            try:
                d_list = self.data_manager.decharges.get_decharges()
                if isinstance(d_list, list):
                    active_d = [d for d in d_list if str(d.get("Status") or "ACTIVE").upper() == "ACTIVE"]
                    d_sum = round(sum(float(d.get("Amount") or 0.0) for d in active_d), 2)
                    status["decharges_total"] = d_sum
                    status["decharges_out"] = d_sum
                    status["decharges_count"] = len(active_d)
            except Exception as err:
                logger.debug(f"Fallback decharges fetch skipped: {err}")

        self._daily_status = status
        self._render_caisse_indicators()

    def _render_caisse_indicators(self) -> None:
        st = self._daily_status
        state = str(st.get("status") or "NOT_OPENED").upper()
        opening = float(st.get("opening_amount") or 0.0)
        total_in = float(st.get("total_in") or 0.0)
        dch_total = float(st.get("decharges_total") or 0.0)
        dch_count = int(st.get("decharges_count") or 0)
        current_bal = float(st.get("current_balance") or 0.0)
        hand_trf = float(st.get("hand_transfer_amount") or 0.0)
        left_caisse = float(st.get("left_in_caisse") or 0.0)

        # Décharges card
        self.decharges_card.lbl_title.setText(tr("desks.caisse.recent_bons.card_decharges_title"))
        self.decharges_card.lbl_badge.setText(
            tr("desks.caisse.recent_bons.card_decharges_count", count=dch_count)
        )
        self.decharges_card.lbl_total.setText(_fmt_money_rtl(dch_total, "DA"))
        self.decharges_card.lbl_sub.setText(tr("desks.caisse.recent_bons.card_decharges_sub"))

        # La Caisse card + Daily Cycle Strip
        self.la_caisse_card.lbl_title.setText(tr("desks.caisse.recent_bons.card_la_caisse_title"))
        if state == "OPEN":
            st_text = tr("desks.caisse.recent_bons.card_la_caisse_status_open")
            pill_bg, pill_fg, pill_bc = "#DCFCE7", "#15803D", "#BBF7D0"
            self.la_caisse_card.lbl_total.setText(_fmt_money_rtl(current_bal, "DA"))
            self.la_caisse_card.lbl_sub.setText(
                tr(
                    "desks.caisse.recent_bons.card_la_caisse_sub_open",
                    opening=_fmt_money_rtl(opening, "DA"),
                    inflow=_fmt_money_rtl(total_in, "DA"),
                )
            )
            self.btn_caisse_cycle_action.setText(tr("desks.caisse.recent_bons.daily_caisse.btn_close"))
            self.btn_caisse_cycle_action.setStyleSheet("""
                QPushButton#BtnDailyCaisseCycle {
                    background-color: #B45309;
                    color: #FFFFFF;
                    border: none;
                    border-radius: 6px;
                    padding: 0 16px;
                    font-size: 12px;
                    font-weight: 800;
                }
                QPushButton#BtnDailyCaisseCycle:hover { background-color: #92400E; }
                QPushButton#BtnDailyCaisseCycle:pressed { background-color: #78350F; }
            """)
        elif state == "CLOSED":
            st_text = tr("desks.caisse.recent_bons.card_la_caisse_status_closed")
            pill_bg, pill_fg, pill_bc = "#E2E8F0", "#334155", "#CBD5E1"
            self.la_caisse_card.lbl_total.setText(_fmt_money_rtl(left_caisse, "DA"))
            self.la_caisse_card.lbl_sub.setText(
                tr(
                    "desks.caisse.recent_bons.card_la_caisse_sub_closed",
                    withdrawn=_fmt_money_rtl(hand_trf, "DA"),
                    left=_fmt_money_rtl(left_caisse, "DA"),
                )
            )
            self.btn_caisse_cycle_action.setText(tr("desks.caisse.recent_bons.daily_caisse.btn_open"))
            self.btn_caisse_cycle_action.setStyleSheet("""
                QPushButton#BtnDailyCaisseCycle {
                    background-color: #0F766E;
                    color: #FFFFFF;
                    border: none;
                    border-radius: 6px;
                    padding: 0 16px;
                    font-size: 12px;
                    font-weight: 800;
                }
                QPushButton#BtnDailyCaisseCycle:hover { background-color: #0D5F59; }
                QPushButton#BtnDailyCaisseCycle:pressed { background-color: #0A4A45; }
            """)
        else:
            st_text = tr("desks.caisse.recent_bons.card_la_caisse_status_not_opened")
            pill_bg, pill_fg, pill_bc = "#FEF3C7", "#B45309", "#FDE68A"
            self.la_caisse_card.lbl_total.setText(_fmt_money_rtl(current_bal, "DA"))
            self.la_caisse_card.lbl_sub.setText(tr("desks.caisse.recent_bons.card_la_caisse_sub_not_opened"))
            self.btn_caisse_cycle_action.setText(tr("desks.caisse.recent_bons.daily_caisse.btn_open"))
            self.btn_caisse_cycle_action.setStyleSheet("""
                QPushButton#BtnDailyCaisseCycle {
                    background-color: #0F766E;
                    color: #FFFFFF;
                    border: none;
                    border-radius: 6px;
                    padding: 0 16px;
                    font-size: 12px;
                    font-weight: 800;
                }
                QPushButton#BtnDailyCaisseCycle:hover { background-color: #0D5F59; }
                QPushButton#BtnDailyCaisseCycle:pressed { background-color: #0A4A45; }
            """)

        self.la_caisse_card.lbl_badge.setText(st_text)
        self.la_caisse_card.set_badge_style(pill_bg, pill_fg, pill_bc)

        self.lbl_daily_status_pill.setText(st_text)
        self.lbl_daily_status_pill.setStyleSheet(f"""
            QLabel#DailyCaisseStatusPill {{
                background-color: {pill_bg};
                color: {pill_fg};
                border: 1px solid {pill_bc};
                border-radius: 11px;
                padding: 4px 12px;
                font-size: 11.5px;
                font-weight: 800;
            }}
        """)

        self.lbl_cap_opening.setText(tr("desks.caisse.recent_bons.daily_caisse.lbl_opening"))
        self.lbl_cap_available.setText(tr("desks.caisse.recent_bons.daily_caisse.lbl_available"))
        self.lbl_cap_hand_transfer.setText(tr("desks.caisse.recent_bons.daily_caisse.lbl_hand_transfer"))
        self.lbl_cap_left_in_caisse.setText(tr("desks.caisse.recent_bons.daily_caisse.lbl_left_in_caisse"))

        self.lbl_val_opening.setText(_fmt_money_rtl(opening, "DA"))
        self.lbl_val_available.setText(_fmt_money_rtl(current_bal, "DA"))
        self.lbl_val_hand_transfer.setText(_fmt_money_rtl(hand_trf, "DA"))
        self.lbl_val_left_in_caisse.setText(_fmt_money_rtl(left_caisse, "DA"))

        self.btn_caisse_history.setText(tr("desks.caisse.recent_bons.daily_caisse.btn_history"))
        self.btn_caisse_history.setToolTip(tr("desks.caisse.recent_bons.daily_caisse.btn_history_tip"))

    def _open_caisse_history_dialog(self) -> None:
        dlg = _CashSessionsHistoryDialog(data_manager=self.data_manager, parent=self)
        dlg.exec()

    def _on_caisse_cycle_action_clicked(self) -> None:
        if str(self._daily_status.get("status") or "").upper() == "OPEN":
            self._open_close_caisse_dialog()
        else:
            self._open_morning_caisse_dialog()

    def _open_morning_caisse_dialog(self) -> None:
        suggested = float(self._daily_status.get("suggested_opening_amount") or 0.0)
        dlg = _OpenCaisseDialog(suggested_amount=suggested, parent=self)
        if dlg.exec() != QDialog.Accepted:
            return
        vals = dlg.get_values()
        if (
            self.data_manager is not None
            and hasattr(self.data_manager, "cash_sessions")
            and hasattr(self.data_manager.cash_sessions, "open_daily_caisse")
        ):
            ok, res = self.data_manager.cash_sessions.open_daily_caisse(
                opening_amount=vals["opening_amount"],
                notes=vals["notes"],
            )
            if not ok:
                err_msg = res.get("message", "") if isinstance(res, dict) else str(res)
                QMessageBox.warning(
                    self,
                    tr("desks.caisse.recent_bons.daily_caisse.open_dialog_title"),
                    tr("desks.caisse.recent_bons.daily_caisse.err_open_failed", error=err_msg),
                )
                return
        self.refresh_caisse_status()

    def _open_close_caisse_dialog(self) -> None:
        self.refresh_caisse_status()
        session_id = self._daily_status.get("session_id")
        if not session_id:
            return
        dlg = _CloseCaisseDialog(status=self._daily_status, parent=self)
        if dlg.exec() != QDialog.Accepted:
            return
        vals = dlg.get_values()
        if (
            self.data_manager is not None
            and hasattr(self.data_manager, "cash_sessions")
            and hasattr(self.data_manager.cash_sessions, "close_daily_caisse")
        ):
            ok, res = self.data_manager.cash_sessions.close_daily_caisse(
                cash_session_id=int(session_id),
                hand_transfer_amount=vals["hand_transfer_amount"],
                left_in_caisse=vals["left_in_caisse"],
                notes=vals["notes"],
            )
            if not ok:
                err_msg = res.get("message", "") if isinstance(res, dict) else str(res)
                QMessageBox.warning(
                    self,
                    tr("desks.caisse.recent_bons.daily_caisse.close_dialog_title"),
                    tr("desks.caisse.recent_bons.daily_caisse.err_close_failed", error=err_msg),
                )
                return
        self.refresh_caisse_status()

    def select_bon_type(self, bond_type: str) -> None:
        norm = str(bond_type or "ALL").upper()
        self._active_type = norm if norm in BON_TYPE_ORDER else "ALL"
        for btype, card in self.type_cards.items():
            card.set_active(btype == self._active_type)
        if hasattr(self, "_type_filter_btns"):
            for btype, btn in self._type_filter_btns.items():
                btn.blockSignals(True)
                btn.setChecked(btype == self._active_type)
                btn.blockSignals(False)
        self.btn_show_all_types.setChecked(self._active_type == "ALL")
        self._apply_filters()

    def _on_type_card_clicked(self, bond_type: str) -> None:
        if self._active_type == bond_type:
            self.select_bon_type("ALL")
        else:
            self.select_bon_type(bond_type)

    def _on_status_pill_clicked(self, btn: QPushButton) -> None:
        self._status_filter = str(btn.property("status_key") or "ALL")
        self._apply_filters()

    def _on_date_filter_toggled(self, _checked: bool) -> None:
        self._apply_filters()

    def _on_date_range_changed(self, _qdate: QDate) -> None:
        if hasattr(self, "chk_date_filter") and not self.chk_date_filter.isChecked():
            self.chk_date_filter.blockSignals(True)
            self.chk_date_filter.setChecked(True)
            self.chk_date_filter.blockSignals(False)
        self._apply_filters()

    def _reset_filters(self) -> None:
        self.txt_search.clear()
        self._status_filter = "ALL"
        self._status_btns["ALL"].setChecked(True)
        if hasattr(self, "chk_date_filter"):
            self.chk_date_filter.blockSignals(True)
            self.chk_date_filter.setChecked(False)
            self.chk_date_filter.blockSignals(False)
        if hasattr(self, "date_from") and hasattr(self, "date_to"):
            today = QDate.currentDate()
            self.date_from.blockSignals(True)
            self.date_to.blockSignals(True)
            self.date_from.setDate(today)
            self.date_to.setDate(today)
            self.date_from.blockSignals(False)
            self.date_to.blockSignals(False)
        self.select_bon_type("ALL")

    # ------------------------------------------------------------------
    # Rendering & Filtering
    # ------------------------------------------------------------------
    @staticmethod
    def _is_versement_pc_completed(bon: Dict[str, Any]) -> bool:
        btype = str(bon.get("Bond_Type") or "BON_C").upper()
        tot = float(bon.get("Total_Amount_TTC") or 0.0)
        rem = float(bon.get("Amount_Remaining_Credit") or 0.0)
        return btype == "BON_VERSEMENT" and tot > 0.0 and rem <= 0.01

    def _is_pending(self, bon: Dict[str, Any]) -> bool:
        st = str(bon.get("Status") or "").upper()
        rem = float(bon.get("Amount_Remaining_Credit") or 0.0)
        btype = str(bon.get("Bond_Type") or "BON_C").upper()
        if st in _PENDING_STATUSES:
            return True
        if btype == "BON_LIVRAISON" and st != "COMPLETED" and rem > 0.01:
            return True
        return False

    def _update_type_cards(self) -> None:
        for btype, card in self.type_cards.items():
            subset = [b for b in self._all_bons if str(b.get("Bond_Type") or "BON_C").upper() == btype]
            total_ttc = sum(float(b.get("Total_Amount_TTC") or 0.0) for b in subset)
            pending_n = sum(1 for b in subset if self._is_pending(b))
            done_n = len(subset) - pending_n
            rem_sum = sum(float(b.get("Amount_Remaining_Credit") or 0.0) for b in subset)

            card.lbl_title.setText(tr(BON_TYPE_THEME[btype]["title_key"]))
            card.lbl_count.setText(tr("desks.caisse.recent_bons.card_count_label", count=len(subset)))
            card.lbl_total.setText(_fmt_money_rtl(total_ttc, "DA"))
            if btype in ("BON_VERSEMENT", "BON_LIVRAISON") and rem_sum > 0.01:
                card.lbl_sub.setText(tr("desks.caisse.recent_bons.card_sub_remaining", amount=_fmt_money_rtl(rem_sum, "DA")))
            else:
                card.lbl_sub.setText(tr("desks.caisse.recent_bons.card_sub_pending", pending=pending_n, done=done_n))

        self.btn_show_all_types.setText(tr("desks.caisse.recent_bons.btn_show_all", count=len(self._all_bons)))

    def _on_dir_filter_clicked(self, mode: str) -> None:
        if self._dir_filter == mode:
            self._dir_filter = "ALL"
        else:
            self._dir_filter = mode
        if hasattr(self, "btn_dir_sortie"):
            self.btn_dir_sortie.setChecked(self._dir_filter == "SORTIE")
        if hasattr(self, "btn_dir_entree"):
            self.btn_dir_entree.setChecked(self._dir_filter == "ENTREE")
        if self._dir_filter == "ENTREE":
            # Reset specific sales-bon type pill when viewing only Entrées
            self._active_type = "ALL"
            for k, btn in getattr(self, "_type_filter_btns", {}).items():
                btn.setChecked(k == "ALL")
        self._apply_filters()

    def _apply_filters(self) -> None:
        q = self.txt_search.text().strip().lower()
        date_active = hasattr(self, "chk_date_filter") and self.chk_date_filter.isChecked()
        d_from_str = self.date_from.date().toString("yyyy-MM-dd") if date_active else ""
        d_to_str = self.date_to.date().toString("yyyy-MM-dd") if date_active else ""
        if date_active and d_from_str > d_to_str:
            d_from_str, d_to_str = d_to_str, d_from_str

        type_scoped: List[Dict[str, Any]] = []
        date_scoped: List[Dict[str, Any]] = []
        for b in self._all_bons:
            b_type = str(b.get("Bond_Type") or "BON_C").upper()
            if date_active:
                dt_raw = str(b.get("Order_Date") or "").strip()[:10]
                if not dt_raw or dt_raw < d_from_str or dt_raw > d_to_str:
                    continue
            date_scoped.append(b)
            is_ent = bool(b.get("is_entry_trace"))
            if self._dir_filter == "SORTIE" and is_ent:
                continue
            if self._dir_filter == "ENTREE" and not is_ent:
                continue
            if self._active_type != "ALL" and b_type != self._active_type:
                continue
            type_scoped.append(b)

        # Update Sortie / Entrée quick pill counts
        if hasattr(self, "btn_dir_sortie") and hasattr(self, "btn_dir_entree"):
            cnt_ent = sum(1 for x in date_scoped if x.get("is_entry_trace"))
            cnt_srt = len(date_scoped) - cnt_ent
            self.btn_dir_sortie.setText(f"📤 {'خروج' if is_rtl() else 'Sortie'} ({cnt_srt})")
            self.btn_dir_entree.setText(f"📥 {'دخول' if is_rtl() else 'Entrée'} ({cnt_ent})")

        # Update PC / PL / V / CR type filter pill counts
        if hasattr(self, "_type_filter_btns"):
            self._type_filter_btns["ALL"].setText(
                tr("desks.caisse.desk.type_filter_all", count=len(date_scoped))
            )
            for btype in BON_TYPE_ORDER:
                cnt_t = sum(1 for x in date_scoped if str(x.get("Bond_Type") or "BON_C").upper() == btype)
                self._type_filter_btns[btype].setText(
                    tr("desks.caisse.desk.type_chip_fmt", code=BON_TYPE_SHORT_CODES[btype], count=cnt_t)
                )

        # Update status pill counts within active scope
        cnt_all = len(type_scoped)
        cnt_surplus = sum(1 for b in type_scoped if float(b.get("Amount_Surplus") or 0.0) > 0.01)
        cnt_pend = sum(
            1 for b in type_scoped
            if float(b.get("Amount_Remaining_Credit") or 0.0) > 0.01 or self._is_pending(b)
        )
        cnt_done = max(0, cnt_all - cnt_pend - cnt_surplus)
        self._status_btns["ALL"].setText(tr("desks.caisse.recent_bons.status_all", count=cnt_all))
        self._status_btns["PENDING"].setText(tr("desks.caisse.recent_bons.status_pending", count=cnt_pend))
        if "SURPLUS" in self._status_btns:
            self._status_btns["SURPLUS"].setText(tr("desks.caisse.unified.filter_surplus", count=cnt_surplus))
        self._status_btns["DONE"].setText(tr("desks.caisse.recent_bons.status_done", count=cnt_done))

        # Section banner
        if self._active_type == "ALL":
            self.lbl_section_banner.setText(tr("desks.caisse.recent_bons.banner_all", count=cnt_all))
            self.lbl_section_banner.setStyleSheet("font-size: 14px; font-weight: 800; color: #0F172A;")
        else:
            theme = BON_TYPE_THEME[self._active_type]
            t_title = tr(theme["title_key"])
            self.lbl_section_banner.setText(tr("desks.caisse.recent_bons.banner_type", title=t_title, count=cnt_all))
            self.lbl_section_banner.setStyleSheet(f"font-size: 14px; font-weight: 800; color: {theme['accent']};")

        filtered: List[Dict[str, Any]] = []
        for b in type_scoped:
            surplus_val = float(b.get("Amount_Surplus") or 0.0)
            rem_val = float(b.get("Amount_Remaining_Credit") or 0.0)
            is_p = (rem_val > 0.01) or self._is_pending(b)
            if self._status_filter == "PENDING" and not is_p:
                continue
            if self._status_filter == "SURPLUS" and surplus_val <= 0.01:
                continue
            if self._status_filter == "DONE" and (is_p or surplus_val > 0.01):
                continue
            if q:
                fields = [
                    b.get("Order_Number") or "",
                    b.get("Supplier_BL_Ref") or "",
                    b.get("Invoice_No") or "",
                    b.get("Client_Name") or "",
                    b.get("Client_Phone") or "",
                    b.get("Delivery_Address") or "",
                    b.get("Delivery_Phone") or "",
                    b.get("Items_Summary") or "",
                ]
                for ln in b.get("lines") or []:
                    fields.extend([ln.get("Product_Name") or "", ln.get("Brand_Mark") or "", ln.get("Barcode") or ""])
                if q not in " ".join(str(x) for x in fields).lower():
                    continue
            filtered.append(b)

        self._filtered_bons = filtered
        self._render_table()

    def _render_table(self) -> None:
        self.table.setRowCount(0)
        if not self._filtered_bons:
            has_any = bool(self._all_bons)
            self.lbl_empty_title.setText(
                tr("desks.caisse.recent_bons.empty_title") if has_any else tr("desks.caisse.recent_bons.empty_no_bons")
            )
            self.lbl_empty_sub.setText(tr("desks.caisse.recent_bons.empty_sub") if has_any else "")
            self.lbl_empty_sub.setVisible(has_any)
            self.btn_empty_reset.setVisible(has_any)
            self.table_stack.setCurrentWidget(self.empty_box)
            self.lbl_footer.setText(
                tr("desks.caisse.recent_bons.footer", shown=0, total=len(self._all_bons), amount=_fmt_money_rtl(0.0, "DA"))
            )
            self._sync_toolbar_selection_state()
            return

        self.table_stack.setCurrentWidget(self.table)
        for row_idx, bon in enumerate(self._filtered_bons):
            self.table.insertRow(row_idx)

            # 0. Bon Number (modern monospace pill badge, keep Order_ID in item UserRole)
            is_trace = bool(bon.get("is_entry_trace"))
            is_wh_trace = is_trace and str(bon.get("Entry_Source") or "").upper() == "WAREHOUSE"
            bon_num_str = str(bon.get("Order_Number") or "")
            it_no = QTableWidgetItem("")
            it_no.setData(Qt.UserRole, bon.get("Order_ID"))
            self.table.setItem(row_idx, 0, it_no)
            if is_wh_trace:
                no_lbl = QLabel(f"🚚 {bon_num_str}")
                no_lbl.setStyleSheet(
                    "QLabel { background:#DCFCE7; color:#047857; border:1.5px solid #6EE7B7; "
                    "border-radius:7px; padding:3px 9px; font-family:'Consolas','Segoe UI',monospace; "
                    "font-size:12px; font-weight:800; letter-spacing:0.3px; }"
                )
            elif is_trace:
                no_lbl = QLabel(f"🏭 {bon_num_str}")
                no_lbl.setStyleSheet(
                    "QLabel { background:#E0F2FE; color:#0369A1; border:1.5px solid #7DD3FC; "
                    "border-radius:7px; padding:3px 9px; font-family:'Consolas','Segoe UI',monospace; "
                    "font-size:12px; font-weight:800; letter-spacing:0.3px; }"
                )
            else:
                no_lbl = QLabel(bon_num_str)
                no_lbl.setStyleSheet(
                    "QLabel { background:#F0FDFA; color:#0F766E; border:1px solid #99F6E4; "
                    "border-radius:7px; padding:3px 9px; font-family:'Consolas','Segoe UI',monospace; "
                    "font-size:12.5px; font-weight:800; letter-spacing:0.4px; }"
                )
            no_lbl.setAlignment(Qt.AlignCenter)
            no_lbl.setLayoutDirection(Qt.LeftToRight)
            no_wrap = QWidget()
            no_wrap.setStyleSheet("background: transparent;")
            no_lay = QHBoxLayout(no_wrap)
            no_lay.setContentsMargins(6, 4, 6, 4)
            no_lay.setAlignment(Qt.AlignCenter)
            no_lay.addWidget(no_lbl)
            self.table.setCellWidget(row_idx, 0, no_wrap)

            # 1. Bon Type pill (PC / PL / V / CR / BE)
            b_type = str(bon.get("Bond_Type") or "BON_C").upper()
            b_short = BON_TYPE_SHORT_CODES.get(b_type, b_type)
            it_type = QTableWidgetItem(b_short)
            it_type.setData(Qt.UserRole + 1, b_type)
            it_type.setToolTip(
                ("بون دخول سلعة — تتبع فقط" if is_rtl() else "Bon d'Entrée — Trace (lecture seule)")
                if is_trace
                else tr(BON_TYPE_THEME.get(b_type, {}).get("title_key", f"desks.caisse.bond_types.{b_type}"))
            )
            self.table.setItem(row_idx, 1, it_type)

            # 2. Date
            dt_str = str(bon.get("Order_Date") or "")[:16]
            it_dt = QTableWidgetItem(dt_str)
            it_dt.setTextAlignment(Qt.AlignCenter)
            it_dt.setForeground(QColor("#0369A1" if is_trace else "#475569"))
            self.table.setItem(row_idx, 2, it_dt)

            if is_trace:
                # Strictly read-only trace row (no payment/credit/cash impact!)
                it_pay_st = QTableWidgetItem("📥 Trace" if not is_rtl() else "📥 تتبع فقط")
                it_pay_st.setData(Qt.UserRole + 1, "PAY_PAID")
                it_pay_st.setFont(QFont("Segoe UI", 10, QFont.Bold))
                self.table.setItem(row_idx, 3, it_pay_st)

                sup_label = str(bon.get("Supplier_Name") or bon.get("Client_Name") or "")
                it_cli = QTableWidgetItem(f"{sup_label}")
                it_cli.setFont(QFont("Segoe UI", 10, QFont.Bold))
                it_cli.setForeground(QColor("#0C4A6E"))
                it_cli.setToolTip(f"{sup_label}\n{bon.get('Items_Summary') or ''}")
                self.table.setItem(row_idx, 4, it_cli)

                qty_in = int(bon.get("Total_Qty") or 0)
                it_tot = QTableWidgetItem(f"+{qty_in} u." if not is_rtl() else f"+{qty_in} قطعة")
                it_tot.setTextAlignment(Qt.AlignCenter)
                it_tot.setFont(QFont("Segoe UI", 10, QFont.Bold))
                it_tot.setForeground(QColor("#0369A1"))
                self.table.setItem(row_idx, 5, it_tot)

                it_paid = QTableWidgetItem("—")
                it_paid.setTextAlignment(Qt.AlignCenter)
                it_paid.setForeground(QColor("#94A3B8"))
                self.table.setItem(row_idx, 6, it_paid)

                it_rem = QTableWidgetItem("—")
                it_rem.setTextAlignment(Qt.AlignCenter)
                it_rem.setForeground(QColor("#94A3B8"))
                self.table.setItem(row_idx, 7, it_rem)

                st_txt = "📥 دخل للستوك" if is_rtl() else "📥 Entré stock"
                it_st = QTableWidgetItem(st_txt)
                it_st.setData(Qt.UserRole + 1, "STOCK_DELIVERED")
                it_st.setFont(QFont("Segoe UI", 10, QFont.Bold))
                self.table.setItem(row_idx, 8, it_st)

                act_box = QWidget()
                act_box.setStyleSheet("background: transparent;")
                a_lay = QHBoxLayout(act_box)
                a_lay.setContentsMargins(4, 0, 4, 0)
                a_lay.setAlignment(Qt.AlignCenter)
                btn_view_tr = QPushButton("👁 عرض" if is_rtl() else "👁 Détails")
                btn_view_tr.setCursor(Qt.PointingHandCursor)
                btn_view_tr.setFixedHeight(28)
                btn_view_tr.setMinimumWidth(92)
                btn_view_tr.setStyleSheet(
                    "QPushButton { background:#E0F2FE; color:#0369A1; border:1.5px solid #38BDF8; "
                    "border-radius:6px; padding:0 10px; font-size:11px; font-weight:800; }"
                    "QPushButton:hover { background:#0284C7; color:#FFFFFF; }"
                )
                btn_view_tr.clicked.connect(lambda _=False, b=bon: self._open_entry_trace_dialog(b))
                a_lay.addWidget(btn_view_tr)
                self.table.setCellWidget(row_idx, 9, act_box)
                continue

            tot = float(bon.get("Total_Amount_TTC") or 0.0)
            paid = float(
                bon.get("Amount_Paid_So_Far")
                if bon.get("Amount_Paid_So_Far") is not None
                else (bon.get("Total_Paid") or 0.0)
            )
            raw_rem = (
                bon.get("Amount_Remaining_Credit")
                if bon.get("Amount_Remaining_Credit") is not None
                else bon.get("Remaining_Amount")
            )
            rem = max(0.0, float(raw_rem)) if raw_rem is not None else max(0.0, round(tot - paid, 2))
            if paid <= 0.01 and tot > 0.01 and rem <= 0.01:
                rem = round(tot, 2)
            surplus = float(
                bon.get("Amount_Surplus")
                if bon.get("Amount_Surplus") is not None
                else (
                    bon.get("Surplus_Amount")
                    if bon.get("Surplus_Amount") is not None
                    else max(0.0, paid - tot)
                )
            )

            # 3. Financial Status pill (modern short badges — NEVER mark paid==0 as PAID!)
            if surplus > 0.01:
                p_lbl = "↑ فائض"
                p_code = "PAY_SURPLUS"
            elif rem <= 0.01 and tot > 0.0 and paid > 0.01:
                p_lbl = "✅ خالص"
                p_code = "PAY_PAID"
            elif paid > 0.01:
                p_lbl = "◐ جزئي"
                p_code = "PAY_PARTIAL"
            else:
                p_lbl = "⏳ غير خالص"
                p_code = "PAY_UNPAID"
            it_pay_st = QTableWidgetItem(p_lbl)
            it_pay_st.setData(Qt.UserRole + 1, p_code)
            it_pay_st.setFont(QFont("Segoe UI", 10, QFont.Bold))
            self.table.setItem(row_idx, 3, it_pay_st)

            # 4. Client (products summary kept in tooltip)
            lines = bon.get("lines") or []
            cname = str(bon.get("Client_Name") or "")
            cphone = str(bon.get("Client_Phone") or "").strip()
            clabel = f"{cname} ({cphone})" if cphone else cname
            it_cli = QTableWidgetItem(clabel)
            it_cli.setFont(QFont("Segoe UI", 10, QFont.Bold))
            if lines:
                prod_lines_tip = "\n".join(
                    f"• {ln.get('Product_Name', '')} (x{int(float(ln.get('Quantity_Ordered') or 0))})"
                    for ln in lines
                )
                it_cli.setToolTip(f"{clabel}\n{prod_lines_tip}")
            else:
                it_cli.setToolTip(clabel)
            self.table.setItem(row_idx, 4, it_cli)

            # 5. Total TTC
            it_tot = QTableWidgetItem(_fmt_money_rtl(tot, "DA"))
            it_tot.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_tot.setFont(QFont("Segoe UI", 10.5, QFont.Bold))
            self.table.setItem(row_idx, 5, it_tot)

            # 6. Paid
            it_paid = QTableWidgetItem(_fmt_money_rtl(paid, "DA"))
            it_paid.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_paid.setFont(QFont("Segoe UI", 10, QFont.Bold))
            it_paid.setForeground(QColor("#059669" if paid > 0.01 else "#94A3B8"))
            self.table.setItem(row_idx, 6, it_paid)

            # 7. Solde (Reste / Surplus)
            if surplus > 0.01:
                it_rem = QTableWidgetItem(f"+{_fmt_money_rtl(surplus, 'DA')}")
                it_rem.setForeground(QColor("#1D4ED8"))
            else:
                it_rem = QTableWidgetItem(_fmt_money_rtl(rem, "DA"))
                it_rem.setForeground(QColor("#DC2626" if rem > 0.01 else "#64748B"))
            it_rem.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_rem.setFont(QFont("Segoe UI", 10, QFont.Bold))
            self.table.setItem(row_idx, 7, it_rem)

            # 8. Stock Status pill (modern short crisp wording)
            raw_st = str(bon.get("Status") or "CONFIRMED_PENDING_PAYMENT").upper()
            q_ord = int(bon.get("Qty_Ordered_Total") or sum(int(ln.get("Quantity_Ordered") or 0) for ln in lines))
            q_disp = int(bon.get("Qty_Dispatched_Total") or sum(int(ln.get("Quantity_Dispatched") or 0) for ln in lines))
            d_notes_str = str(bon.get("Delivery_Notes") or "")
            d_mode_up = str(bon.get("Delivery_Mode") or "").upper()
            is_delivered_bon = "[DÉLIVRÉ]" in d_notes_str
            if q_ord > 0 and q_disp >= q_ord:
                if is_delivered_bon:
                    st_lbl = "✅ مسلّم"
                    st_code = "STOCK_DELIVERED"
                elif d_mode_up == "WITH_DELIVERY":
                    st_lbl = "🚚 في التوصيل"
                    st_code = "STOCK_IN_DELIVERY"
                else:
                    st_lbl = "✅ خرج"
                    st_code = "STOCK_DISPATCHED"
            elif q_disp > 0 or raw_st == "PARTIALLY_DISPATCHED":
                st_lbl = f"◐ جزئي ({q_disp}/{q_ord})"
                st_code = "STOCK_PARTIAL"
            else:
                d_sched_up = str(bon.get("Delivery_Schedule_Type") or "").upper()
                b_type_up = str(bon.get("Bond_Type") or "").upper()
                is_deliv = (d_mode_up == "WITH_DELIVERY" or b_type_up == "BON_LIVRAISON")
                if is_deliv and "[URGENT]" in d_notes_str:
                    st_lbl = "🚨 مستعجل"
                    st_code = "STOCK_URGENT"
                elif is_deliv and "[CLIENT_APPELÉ]" in d_notes_str:
                    st_lbl = "📞 جاهز"
                    st_code = "STOCK_READY_CALLED"
                elif is_deliv and d_sched_up == "ON_CALL":
                    st_lbl = "⏳ ينتظر اتصال"
                    st_code = "STOCK_WAIT_CALL"
                else:
                    st_lbl = "⏳ في المخزن"
                    st_code = "STOCK_PENDING"
            it_st = QTableWidgetItem(st_lbl)
            it_st.setData(Qt.UserRole + 1, st_code)
            it_st.setFont(QFont("Segoe UI", 10, QFont.Bold))
            self.table.setItem(row_idx, 8, it_st)

            # 9. Single unified Actions button opening all possible operations for this bon
            act_box = QWidget()
            act_box.setObjectName("RecentBonPrintCell")
            act_box.setStyleSheet("QWidget#RecentBonPrintCell { background: transparent; }")
            a_lay = QHBoxLayout(act_box)
            a_lay.setContentsMargins(4, 0, 4, 0)
            a_lay.setSpacing(4)
            a_lay.setAlignment(Qt.AlignCenter)

            btn_act = QPushButton(tr("desks.caisse.recent_bons.btn_row_actions"))
            btn_act.setObjectName("BtnRecentBonRowActions")
            btn_act.setCursor(Qt.PointingHandCursor)
            btn_act.setFixedHeight(30)
            btn_act.setMinimumWidth(104)
            btn_act.setStyleSheet("""
                QPushButton#BtnRecentBonRowActions {
                    background-color: #F0FDFA;
                    color: #0F766E;
                    border: 1.5px solid #0E7471;
                    border-radius: 6px;
                    padding: 0 10px;
                    font-size: 11.5px;
                    font-weight: 700;
                }
                QPushButton#BtnRecentBonRowActions:hover {
                    background-color: #0E7471;
                    color: #FFFFFF;
                }
                QPushButton#BtnRecentBonRowActions:pressed {
                    background-color: #0A5C59;
                    color: #FFFFFF;
                }
            """)
            btn_act.clicked.connect(lambda _=False, b=bon, btn=btn_act: self._open_bon_actions_menu(b, btn))
            a_lay.addWidget(btn_act)

            self.table.setCellWidget(row_idx, 9, act_box)

        shown_tot = sum(
            float(b.get("Total_Amount_TTC") or 0.0)
            for b in self._filtered_bons
            if not b.get("is_entry_trace")
        )
        self.lbl_footer.setText(
            tr(
                "desks.caisse.recent_bons.footer",
                shown=len(self._filtered_bons),
                total=len(self._all_bons),
                amount=_fmt_money_rtl(shown_tot, "DA"),
            )
        )
        self.table.selectRow(0)
        self.table.setCurrentCell(0, 0)
        self._sync_toolbar_selection_state()

    def _selected_bon(self) -> Optional[Dict[str, Any]]:
        row = self.table.currentRow()
        if row < 0:
            sel = self.table.selectionModel()
            rows = sel.selectedRows() if sel else []
            if rows:
                row = rows[0].row()
        if 0 <= row < len(self._filtered_bons):
            return self._filtered_bons[row]
        return None

    def _sync_toolbar_selection_state(self) -> None:
        has_sel = self._selected_bon() is not None
        self.btn_print_selected.setEnabled(has_sel)
        self.btn_save_pdf.setEnabled(has_sel)
        self.btn_view_items.setEnabled(has_sel)
        self.btn_print_selected.setToolTip("" if has_sel else tr("desks.caisse.recent_bons.btn_print_disabled_tip"))
        self.btn_save_pdf.setToolTip("" if has_sel else tr("desks.caisse.recent_bons.btn_print_disabled_tip"))
        self.btn_view_items.setToolTip("" if has_sel else tr("desks.caisse.recent_bons.btn_items_disabled_tip"))

    def _open_unified_card_selected(self, initial_tab: int = 0) -> None:
        bon = self._selected_bon()
        if bon:
            self._open_unified_card_bon(bon, initial_tab=initial_tab)

    def _open_entry_trace_dialog(self, bon: Dict[str, Any]) -> None:
        from .reception_trace_dialog import ReceptionTraceDialog
        dlg = ReceptionTraceDialog(
            data_manager=self.data_manager,
            parent=self,
            single_bon=bon,
        )
        dlg.exec()

    def _open_unified_card_bon(self, bon: Dict[str, Any], initial_tab: int = 0) -> None:
        if bon.get("is_entry_trace"):
            self._open_entry_trace_dialog(bon)
            return
        from ui.widgets.versement.bon_unified_detail_dialog import BonUnifiedDetailDialog

        oid = int(bon.get("Order_ID") or 0)
        dlg = BonUnifiedDetailDialog(
            data_manager=self.data_manager,
            bon_data=bon,
            current_user=getattr(self.data_manager, "current_user", None) or {},
            read_only=False,
            initial_tab=initial_tab,
            parent=self,
        )
        dlg.exec()
        if getattr(dlg, "has_changes", False):
            self._after_bon_mutated()
            if not getattr(dlg, "was_deleted", False) and oid:
                self._select_bon_by_order_id(oid)

    def _cancel_and_refund_bon(self, bon: Dict[str, Any]) -> None:
        """Admin-authorized soft-delete / cancellation with explicit 3-way money decision."""
        order_id = bon.get("Order_ID")
        if not order_id:
            return
        ord_num = str(bon.get("Order_Number") or f"#{order_id}")
        paid_amt = float(bon.get("Amount_Paid_So_Far") or 0.0)
        tot_amt = float(bon.get("Total_Amount_TTC") or paid_amt or 0.0)

        from .cashier_desk_view import AdminAuthModal
        modal = AdminAuthModal(
            data_manager=self.data_manager,
            client_name=str(bon.get("Client_Name") or ""),
            requested_amount=paid_amt if paid_amt > 0.01 else tot_amt,
            credit_limit=0.0,
            prior_debt=0.0,
            parent=self,
            window_title="Autorisation Administrateur — Annulation / Suppression Bon",
            header_title="Validation Administrateur Requise (Annulation / Retour d’argent)",
            amount_label="Montant encaissé :" if paid_amt > 0.01 else "Montant du Bon :",
            confirm_text="Autoriser l’annulation",
            show_credit_limit=False,
        )
        if modal.exec() != QDialog.Accepted:
            return
        authorized_uid = int(getattr(modal, "admin_user_id", None) or 1)

        money_action = "NONE"
        reason_clean = tr("desks.caisse.recent_bons.cancel_reason_default")
        refund_method = "Cash"
        return_condition = "GOOD"

        if paid_amt > 0.01:
            from ui.widgets.versement.bon_money_choice_dialog import BonMoneyChoiceDialog

            choice = BonMoneyChoiceDialog(
                order_number=ord_num,
                amount=paid_amt,
                context_mode="DELETE",
                client_name=str(bon.get("Client_Name") or ""),
                parent=self,
            )
            if choice.exec() != QDialog.Accepted:
                return
            money_action = choice.chosen_action or "NONE"
            refund_method = getattr(choice, "refund_method", "Cash") or "Cash"
            return_condition = getattr(choice, "return_condition", "GOOD") or "GOOD"
            if choice.reason_text:
                reason_clean = choice.reason_text
        else:
            confirm = QMessageBox.question(
                self,
                tr("desks.caisse.recent_bons.act_cancel_refund"),
                tr("desks.caisse.unified.confirm_delete_bon", order_num=ord_num),
                QMessageBox.Yes | QMessageBox.No,
            )
            if confirm != QMessageBox.Yes:
                return

        if not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        try:
            uid = authorized_uid or int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
            res = self.data_manager.bonds.cancel_or_delete_bon_unified(
                order_id=int(order_id),
                user_id=uid,
                money_action=money_action,
                reason=reason_clean,
                return_condition=return_condition,
                refund_method=refund_method,
            )
            handled_val = float((res or {}).get("handled_amount") or 0.0)
            QMessageBox.information(
                self,
                tr("desks.caisse.recent_bons.cancel_ok_title"),
                tr("desks.caisse.recent_bons.cancel_ok_body", order_num=ord_num, refund=_fmt_money_rtl(handled_val, "DA")),
            )
            self._after_bon_mutated()
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))

    def _normalize_bon_payload(self, bon: Dict[str, Any]) -> Dict[str, Any]:
        payload = dict(bon or {})
        paid = float(payload.get("Amount_Paid_So_Far") if payload.get("Amount_Paid_So_Far") is not None else (payload.get("Total_Paid") or 0.0))
        tot = float(payload.get("Total_Amount_TTC") or 0.0)
        rem = float(
            payload.get("Amount_Remaining_Credit")
            if payload.get("Amount_Remaining_Credit") is not None
            else (payload.get("Remaining_Amount") if payload.get("Remaining_Amount") is not None else max(0.0, tot - paid))
        )
        payload["Amount_Paid_So_Far"] = paid
        payload["Total_Paid"] = paid
        payload["Amount_Remaining_Credit"] = rem
        payload["Remaining_Amount"] = rem
        payload["Amount_Surplus"] = float(payload.get("Amount_Surplus") if payload.get("Amount_Surplus") is not None else max(0.0, paid - tot))
        return payload

    def _after_bon_mutated(self) -> None:
        self.refresh_bons()
        self.refresh_caisse_status()
        p = self.parent()
        if p is not None and hasattr(p, "refresh_queue"):
            p.refresh_queue()

    def _open_bon_actions_menu(self, bon: Dict[str, Any], anchor_btn: QPushButton) -> None:
        """Opens a unified contextual menu listing all possible operations for the selected bon."""
        if bon.get("is_entry_trace"):
            self._open_entry_trace_dialog(bon)
            return
        b_norm = self._normalize_bon_payload(bon)
        raw_st = str(b_norm.get("Status") or "").upper()
        rem = float(b_norm.get("Amount_Remaining_Credit") or 0.0)
        surplus = float(b_norm.get("Amount_Surplus") or 0.0)
        has_oid = bool(b_norm.get("Order_ID"))
        not_cancelled = (raw_st != "CANCELLED") and has_oid

        menu = QMenu(self)
        menu.setWindowFlags(menu.windowFlags() | Qt.NoDropShadowWindowHint)
        menu.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        menu.setStyleSheet("""
            QMenu {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                padding: 4px;
                font-size: 12px;
                color: #0F172A;
            }
            QMenu::item {
                padding: 7px 14px;
                border-radius: 4px;
                font-weight: 600;
            }
            QMenu::item:selected {
                background-color: #E6F4F1;
                color: #0F766E;
            }
            QMenu::separator {
                height: 1px;
                background: #E2E8F0;
                margin: 4px 8px;
            }
        """)

        if has_oid:
            act_hist = menu.addAction(get_duotone_icon("clock", 14), tr("desks.caisse.unified.act_view_history"))
            act_hist.setData(lambda b=b_norm: self._open_unified_card_bon(b, initial_tab=2))
            menu.addSeparator()

        # Print & PDF actions
        act_print = menu.addAction(get_duotone_icon("print", 14), tr("desks.caisse.recent_bons.act_print"))
        act_print.setData(lambda b=b_norm: self._print_bon(b))

        act_pdf = menu.addAction(get_duotone_icon("print", 14), tr("desks.caisse.recent_bons.act_pdf"))
        act_pdf.setData(lambda b=b_norm: export_order_bon_to_pdf(self.data_manager, b, parent_widget=self))

        if callable(self._on_view_articles_cb):
            act_items = menu.addAction(get_duotone_icon("box_product", 14), tr("desks.caisse.recent_bons.act_view_items"))
            act_items.setData(lambda b=b_norm: self._on_view_articles_cb(b))

        # Write / Money / Product Edit actions (enabled in ALL non-cancelled states)
        if not_cancelled:
            b_type_up = str(b_norm.get("Bond_Type") or "").upper()
            lines_chk = b_norm.get("lines") or []
            q_ord_chk = int(b_norm.get("Qty_Ordered_Total") or sum(int(ln.get("Quantity_Ordered") or 0) for ln in lines_chk))
            q_disp_chk = int(b_norm.get("Qty_Dispatched_Total") or sum(int(ln.get("Quantity_Dispatched") or 0) for ln in lines_chk))
            not_fully_dispatched = (q_ord_chk == 0) or (q_disp_chk < q_ord_chk)
            is_delivered_bon = "[DÉLIVRÉ]" in str(b_norm.get("Delivery_Notes") or "")
            can_call_dispatch = not_fully_dispatched and not is_delivered_bon
            if can_call_dispatch:
                menu.addSeparator()
                lbl_called = (
                    "📞 تحويل إلى PL وإرسال للخروج (اتصل الزبون)"
                    if b_type_up == "BON_VERSEMENT"
                    else "📞 إرسال للخروج (اتصل الزبون)"
                )
                act_called = menu.addAction(lbl_called)
                act_called.setData(lambda b=b_norm: self._mark_bon_client_called(b, is_urgent=False))
                lbl_urg = (
                    "🚨 تحويل إلى PL مستعجل (Urgent)"
                    if b_type_up == "BON_VERSEMENT"
                    else "🚨 تحويل إلى مستعجل (Urgent)"
                )
                act_urgent = menu.addAction(lbl_urg)
                act_urgent.setData(lambda b=b_norm: self._mark_bon_client_called(b, is_urgent=True))
                d_notes_cur = str(b_norm.get("Delivery_Notes") or "")
                if "[QR_REVOKED]" not in d_notes_cur:
                    act_revoke_qr = menu.addAction("🔒 إيقاف رابط QR (بون ضائع)")
                    act_revoke_qr.setData(lambda b=b_norm: self._revoke_bon_qr_link(b))

            menu.addSeparator()
            act_hub = menu.addAction(
                get_duotone_icon("settings", 14),
                "⚙️ مركز الإجراءات (دفع • تعديل • إرجاع • حذف)"
                if is_rtl()
                else "⚙️ Centre d'actions (Tout en 1)",
            )
            act_hub.setData(lambda b=b_norm: self._open_unified_card_bon(b, initial_tab=0))

            # Post-payment "Monter au magasin" toggle (sends immediate sound/visual alert to downstairs warehouse)
            st_cur = str(b_norm.get("Status") or "").upper()
            if st_cur not in ("CANCELLED", "REJECTED", "COMPLETED", "DISPATCHED"):
                already_monter = "[MONTER_MAGASIN]" in str(b_norm.get("Delivery_Notes") or "")
                menu.addSeparator()
                act_monter = menu.addAction(
                    get_duotone_icon("arrow_up", 14),
                    "✖ إلغاء إشعار الرفع للمحل" if already_monter else "⬆ يُطلع للمحل (إشعار المخزن السفلي)",
                )
                act_monter.setData(lambda b=b_norm, en=(not already_monter): self._toggle_bring_up_to_shop(b, en))

        pos = anchor_btn.mapToGlobal(anchor_btn.rect().bottomLeft())
        chosen = menu.exec(pos)
        if chosen is not None:
            fn = chosen.data()
            if callable(fn):
                QTimer.singleShot(20, fn)

    def _toggle_bring_up_to_shop(self, bon: Dict[str, Any], enabled: bool) -> None:
        order_id = bon.get("Order_ID")
        if not order_id or not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        uid = int(getattr(self.data_manager, "current_user_id", None) or 1)
        try:
            self.data_manager.bonds.set_bring_up_to_shop(int(order_id), enabled=bool(enabled), user_id=uid)
            order_no = str(bon.get("Order_Number") or f"#{order_id}")
            msg = (
                f"⬆ تم إرسال إشعار فوري للمخزن السفلي لرفع البون {order_no} إلى المحل."
                if enabled
                else f"تم إلغاء إشعار الرفع للمحل للبون {order_no}."
            )
            QMessageBox.information(self, "إشعار المخزن (Monter au magasin)", msg)
            self.refresh_bons()
        except Exception as exc:
            QMessageBox.warning(self, "خطأ", str(exc))

    def _cancel_and_transfer_to_wallet(self, bon: Dict[str, Any]) -> None:
        """One-click Admin-approved flow: cancel old bon (CANCELLED) and move paid funds straight to Client_Wallets."""
        order_id = bon.get("Order_ID")
        if not order_id:
            return
        ord_num = str(bon.get("Order_Number") or f"#{order_id}")
        client_name = str(bon.get("Client_Name") or "").strip()
        client_id = int(bon.get("Client_ID") or 0)
        # Safety guard: NEVER park money in the shared walk-in "Client Comptoir" wallet!
        c_low = client_name.lower()
        if (
            client_id in (0, 1, 19)
            or "comptoir" in c_low
            or "عابر" in c_low
            or "passager" in c_low
        ):
            QMessageBox.warning(
                self,
                "🔒 حماية الرصيد — زبون عابر",
                "لا يمكن تحويل المبلغ إلى محفظة «زبون عابر (Client Comptoir)» لأنه حساب مشترك.\n\n"
                "اختر أحد الحلّين الآمنَين:\n"
                "1) سجّل اسم ورقم هاتف الزبون أولاً في بطاقة البون ثم حوّل الرصيد لحسابه الخاص.\n"
                "2) أو استعمل «إلغاء البون» واختر «إرجاع كاش من الصندوق» لإعطاء الزبون مبلغه نقداً.",
            )
            return
        paid_amt = float(
            bon.get("Amount_Paid_So_Far")
            if bon.get("Amount_Paid_So_Far") is not None
            else (bon.get("Total_Paid") or 0.0)
        )
        if paid_amt <= 0.01:
            self._cancel_and_refund_bon(bon)
            return

        from .cashier_desk_view import AdminAuthModal

        modal = AdminAuthModal(
            data_manager=self.data_manager,
            client_name=client_name,
            requested_amount=paid_amt,
            credit_limit=0.0,
            prior_debt=0.0,
            parent=self,
            window_title="موافقة Admin — إلغاء وتحويل لرصيد الزبون",
            header_title=f"إلغاء البون {ord_num} وتحويل { _fmt_money_rtl(paid_amt, 'DA') } إلى رصيد الزبون",
            amount_label="المبلغ المحوّل للرصيد :",
            confirm_text="تأكيد الإلغاء والتحويل",
            show_credit_limit=False,
        )
        if modal.exec() != QDialog.Accepted:
            return
        authorized_uid = int(getattr(modal, "admin_user_id", None) or 1)

        if not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        try:
            res = self.data_manager.bonds.cancel_or_delete_bon_unified(
                order_id=int(order_id),
                user_id=authorized_uid,
                money_action="CLIENT_AVOIR",
                reason=f"إلغاء لاستبداله ببون جديد — تحويل {paid_amt:.2f} DA لرصيد الزبون",
            )
            handled_val = float((res or {}).get("handled_amount") or paid_amt)
            QMessageBox.information(
                self,
                "✅ تم الإلغاء والتحويل للرصيد",
                f"تم إلغاء البون {ord_num} وإرجاع المخزون/الحجوزات تلقائياً.\n"
                f"وتم تحويل {_fmt_money_rtl(handled_val, 'DA')} إلى رصيد الزبون ({client_name}).\n\n"
                "يمكنك الآن إنشاء بون جديد فقط بالقطع التي أخذها الزبون فعلاً واستعمال الرصيد عند الدفع.",
            )
            self._after_bon_mutated()
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))

    def _open_driver_cash_dialog(self) -> None:
        from ui.widgets.appliance_desks.driver_cash_dialog import DriverCashTrackingDialog
        dlg = DriverCashTrackingDialog(data_manager=self.data_manager, parent=self)
        dlg.exec()
        if getattr(dlg, "settled_any", False):
            self.refresh()

    def _revoke_bon_qr_link(self, b_norm: Dict[str, Any]) -> None:
        """Disable the customer QR link immediately when a paper bon is reported lost."""
        oid = int(b_norm.get("Order_ID") or 0)
        ord_no = str(b_norm.get("Order_Number") or "").strip()
        if not oid or not self.data_manager or not hasattr(self.data_manager, "db"):
            return
        reply = QMessageBox.question(
            self,
            "🔒 إيقاف رابط QR",
            f"هل أنت متأكد من إيقاف رابط QR للبون {ord_no}؟\n\n"
            "لن يستطيع أي شخص يجد الورقة الضائعة استخدامها بعد الآن، "
            "وسيتم تسجيل تنبيه للتحقق بالاتصال بالرقم الأصلي + CNI.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        rev_note = "\n[QR_REVOKED] — ⚠️ البون الورقي ضائع — لا تسليم إلا بالاتصال بالرقم الأصلي + CNI"
        try:
            with self.data_manager.db.get_db_connection() as conn:
                cur = conn.cursor()
                try:
                    cur.execute(
                        "UPDATE Sales_Orders_Theoretical "
                        "SET Delivery_Notes = CONCAT(COALESCE(Delivery_Notes, ''), %s) "
                        "WHERE Order_ID = %s",
                        (rev_note, oid),
                    )
                    conn.commit()
                finally:
                    cur.close()
            QMessageBox.information(
                self,
                "تم الإيقاف",
                f"🔒 تم إيقاف رابط QR للبون {ord_no} بنجاح.\nلا تسليم إلا بالاتصال بالرقم الأصلي + CNI.",
            )
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, tr("common.error"), f"تعذر إيقاف الرابط: {exc}")

    def _mark_bon_client_called(self, b_norm: Dict[str, Any], is_urgent: bool = False) -> None:
        oid = int(b_norm.get("Order_ID") or 0)
        if not oid or not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        d_mode_up = str(b_norm.get("Delivery_Mode") or "").upper()
        b_type_up = str(b_norm.get("Bond_Type") or "").upper()
        ord_num = str(b_norm.get("Order_Number") or f"#{oid}")
        delivery_address = None
        delivery_phone = None
        delivery_cost_payer = None
        scheduled_datetime = None

        # When converting a 'Sans livraison' bon into delivery, ask for the 3 essential fields + optional exit hour
        if d_mode_up != "WITH_DELIVERY":
            from datetime import datetime as _dt
            from PySide6.QtWidgets import QDialog, QDialogButtonBox, QButtonGroup
            from ui.widgets.appliance_desks.jijel_locations import JijelLocationPicker
            from ui.widgets.appliance_desks.order_desk_view import DeliveryHourPickerDialog

            client_name = str(b_norm.get("Client_Name") or "Client").strip()
            default_addr = str(b_norm.get("Delivery_Address") or b_norm.get("Client_Address") or "").strip()
            default_phone = str(b_norm.get("Delivery_Phone") or b_norm.get("Client_Phone") or "").strip()
            cid = int(b_norm.get("Client_ID") or 0)
            if (not default_addr or not default_phone) and cid and hasattr(self.data_manager, "db"):
                try:
                    with self.data_manager.db.get_db_connection() as conn:
                        cur = conn.cursor(dictionary=True)
                        cur.execute(
                            "SELECT Phone, Address, City FROM Clients WHERE Client_ID = %s LIMIT 1",
                            (cid,),
                        )
                        c_info = cur.fetchone() or {}
                        cur.close()
                    if not default_phone:
                        default_phone = str(c_info.get("Phone") or "").strip()
                    if not default_addr:
                        default_addr = str(c_info.get("Address") or c_info.get("City") or "").strip()
                except Exception:
                    pass

            dlg = QDialog(self)
            dlg.setWindowTitle(f"تفعيل التوصيل — {ord_num}")
            dlg.setMinimumWidth(560)
            dlg.setStyleSheet(
                "QDialog { background:#FFFFFF; }"
                "QLabel#QuickDelivLbl { font-size:12.5px; color:#334155; font-weight:800; }"
                "QLineEdit { min-height:40px; border:1.5px solid #CBD5E1; border-radius:7px; "
                "padding:0 12px; font-size:13.5px; background:#FFFFFF; color:#0F172A; font-weight:700; }"
                "QLineEdit:focus { border-color:#0E7471; }"
            )
            lay = QVBoxLayout(dlg)
            lay.setContentsMargins(20, 18, 20, 16)
            lay.setSpacing(12)

            badge_txt = "🚨 مستعجل — Urgent" if is_urgent else "📞 اتصل الزبون — جاهز للخروج"
            if b_type_up == "BON_VERSEMENT":
                badge_txt += "  (V → PL)"
            lbl_hdr = QLabel(f"{ord_num}  •  {badge_txt}")
            lbl_hdr.setAlignment(Qt.AlignCenter)
            lbl_hdr.setStyleSheet(
                f"background:{'#FEF2F2' if is_urgent else '#ECFDF5'}; "
                f"color:{'#B91C1C' if is_urgent else '#047857'}; "
                f"border:1.5px solid {'#FCA5A5' if is_urgent else '#6EE7B7'}; "
                "border-radius:8px; padding:10px 14px; font-size:13.5px; font-weight:800;"
            )
            lay.addWidget(lbl_hdr)

            # Client summary card
            client_card = QFrame()
            client_card.setStyleSheet(
                "QFrame { background:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px; }"
                "QLabel { border:none; background:transparent; color:#0F172A; font-size:13px; font-weight:700; }"
            )
            cc_lay = QHBoxLayout(client_card)
            cc_lay.setContentsMargins(14, 10, 14, 10)
            cc_lay.setSpacing(10)
            lbl_cli = QLabel(f"الزبون : {client_name}")
            lbl_cli_tel = QLabel(f"☎ {default_phone}" if default_phone else "☎ غير مسجل")
            lbl_cli_tel.setStyleSheet(
                "color:#0F766E; font-weight:800;" if default_phone else "color:#B45309; font-weight:700;"
            )
            cc_lay.addWidget(lbl_cli, 1)
            cc_lay.addWidget(lbl_cli_tel)
            lay.addWidget(client_card)

            # Phone field (ALWAYS editable & pre-filled with client's saved phone)
            lbl_phone = QLabel("رقم الهاتف للتوصيل :")
            lbl_phone.setObjectName("QuickDelivLbl")
            lay.addWidget(lbl_phone)
            txt_phone = QLineEdit(default_phone)
            txt_phone.setPlaceholderText("أدخل رقم الهاتف (05 / 06 / 07)...")
            txt_phone.setMinimumHeight(40)
            lay.addWidget(txt_phone)

            # Destination address toggle + full-width picker
            addr_hdr = QHBoxLayout()
            lbl_addr = QLabel("جهة الإرسال / العنوان :")
            lbl_addr.setObjectName("QuickDelivLbl")
            btn_change_dest = QPushButton("تغيير جهة الإرسال")
            btn_change_dest.setCheckable(True)
            btn_change_dest.setChecked(not bool(default_addr))
            btn_change_dest.setCursor(Qt.PointingHandCursor)
            btn_change_dest.setFixedHeight(30)
            btn_change_dest.setStyleSheet(
                "QPushButton { background:#EFF6FF; color:#1D4ED8; border:1px solid #93C5FD; "
                "border-radius:6px; padding:0 12px; font-size:12px; font-weight:700; }"
                "QPushButton:checked { background:#1D4ED8; color:#FFFFFF; border-color:#1E40AF; }"
            )
            addr_hdr.addWidget(lbl_addr, 1)
            addr_hdr.addWidget(btn_change_dest)
            lay.addLayout(addr_hdr)

            addr_picker = JijelLocationPicker(dlg, commune_only=False)
            addr_picker.setMinimumHeight(40)
            addr_picker.cbo_commune.setMinimumHeight(36)
            addr_picker.setText(default_addr)
            lay.addWidget(addr_picker)

            # Clear 2-button toggle for Transport Payer (replaces cramped QComboBox)
            lbl_payer = QLabel("مصاريف النقل (التوصيل) :")
            lbl_payer.setObjectName("QuickDelivLbl")
            lay.addWidget(lbl_payer)
            payer_row = QHBoxLayout()
            payer_row.setSpacing(10)
            btn_pay_client = QPushButton("على الزبون (Client)")
            btn_pay_magasin = QPushButton("على المحل (Magasin)")
            grp_payer = QButtonGroup(dlg)
            grp_payer.setExclusive(True)
            for b in (btn_pay_client, btn_pay_magasin):
                b.setCheckable(True)
                b.setAutoExclusive(False)
                grp_payer.addButton(b)
                b.setCursor(Qt.PointingHandCursor)
                b.setFixedHeight(42)
                b.setStyleSheet(
                    "QPushButton { background:#F8FAFC; color:#334155; border:1.5px solid #CBD5E1; "
                    "border-radius:8px; font-size:13px; font-weight:800; }"
                    "QPushButton:hover:!checked { background:#F0FDFA; border-color:#0E7471; color:#0E7471; }"
                    "QPushButton:checked { background:#0E7471; color:#FFFFFF; border-color:#0A5C59; }"
                )
            cur_payer = str(b_norm.get("Delivery_Cost_Payer") or "CLIENT").upper()
            if cur_payer == "MAGASIN":
                btn_pay_magasin.setChecked(True)
            else:
                btn_pay_client.setChecked(True)
            payer_row.addWidget(btn_pay_client, 1)
            payer_row.addWidget(btn_pay_magasin, 1)
            lay.addLayout(payer_row)

            # Clear 2-button toggle for Exit Timing (ONLY for non-urgent; Urgent is always immediate)
            chosen_hour = [None]
            if not is_urgent:
                lbl_hr = QLabel("وقت الخروج :")
                lbl_hr.setObjectName("QuickDelivLbl")
                lay.addWidget(lbl_hr)
                hr_row = QHBoxLayout()
                hr_row.setSpacing(10)

                btn_exit_now = QPushButton("خروج الآن (فوري)")
                btn_exit_sched = QPushButton("وقت خروج مبرمج")
                grp_exit = QButtonGroup(dlg)
                grp_exit.setExclusive(True)
                for b in (btn_exit_now, btn_exit_sched):
                    b.setCheckable(True)
                    b.setAutoExclusive(False)
                    grp_exit.addButton(b)
                    b.setCursor(Qt.PointingHandCursor)
                    b.setFixedHeight(42)
                    b.setStyleSheet(
                        "QPushButton { background:#F8FAFC; color:#334155; border:1.5px solid #CBD5E1; "
                        "border-radius:8px; font-size:13px; font-weight:800; }"
                        "QPushButton:hover:!checked { background:#F0FDFA; border-color:#0E7471; color:#0E7471; }"
                        "QPushButton:checked { background:#0E7471; color:#FFFFFF; border-color:#0A5C59; }"
                    )
                btn_exit_now.setChecked(True)

                def _select_exit_now() -> None:
                    chosen_hour[0] = None
                    btn_exit_sched.setText("وقت خروج مبرمج")

                def _pick_exit_hour() -> None:
                    cur_h = chosen_hour[0] if chosen_hour[0] is not None else max(7, min(21, _dt.now().hour))
                    h_dlg = DeliveryHourPickerDialog(selected_hour=cur_h, parent=dlg)
                    h_dlg.setWindowTitle(f"وقت الخروج المبرمج — {ord_num}")
                    if h_dlg.exec() == QDialog.Accepted:
                        chosen_hour[0] = int(h_dlg.selected_hour)
                        btn_exit_sched.setText(f"مبرمج : {chosen_hour[0]:02d}:00")
                        btn_exit_sched.setChecked(True)
                    elif chosen_hour[0] is None:
                        btn_exit_now.setChecked(True)

                btn_exit_now.clicked.connect(_select_exit_now)
                btn_exit_sched.clicked.connect(_pick_exit_hour)
                hr_row.addWidget(btn_exit_now, 1)
                hr_row.addWidget(btn_exit_sched, 1)
                lay.addLayout(hr_row)
            else:
                lbl_urg_now = QLabel("⚡ وقت الخروج : فوري الآن (مستعجل — لا يمكن برمجة وقت لاحق)")
                lbl_urg_now.setAlignment(Qt.AlignCenter)
                lbl_urg_now.setStyleSheet(
                    "background:#FEF2F2; color:#B91C1C; border:1px solid #FCA5A5; "
                    "border-radius:7px; padding:8px 12px; font-size:12px; font-weight:800;"
                )
                lay.addWidget(lbl_urg_now)

            def _sync_dest_enabled(editable: bool) -> None:
                addr_picker.setEnabled(editable)
                if editable and not addr_picker.text().strip():
                    addr_picker.cbo_commune.setFocus()
                btn_change_dest.setText(
                    "رجوع للعنوان الأصلي" if (editable and bool(default_addr)) else "تغيير جهة الإرسال"
                )
                if not editable:
                    addr_picker.setText(default_addr)

            btn_change_dest.toggled.connect(_sync_dest_enabled)
            _sync_dest_enabled(not bool(default_addr))

            btn_box = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
            btn_box.button(QDialogButtonBox.Save).setText("حفظ وإرسال للمخزن")
            btn_box.button(QDialogButtonBox.Cancel).setText("إلغاء")
            btn_box.button(QDialogButtonBox.Save).setFixedHeight(40)
            btn_box.button(QDialogButtonBox.Cancel).setFixedHeight(40)
            btn_box.button(QDialogButtonBox.Save).setStyleSheet(
                "QPushButton { background:#0E7471; color:#FFFFFF; border:none; border-radius:7px; "
                "padding:0 20px; font-size:13px; font-weight:800; }"
                "QPushButton:hover { background:#0A5C59; }"
            )
            btn_box.button(QDialogButtonBox.Cancel).setStyleSheet(
                "QPushButton { background:#F1F5F9; color:#334155; border:1px solid #CBD5E1; border-radius:7px; "
                "padding:0 16px; font-size:12.5px; font-weight:700; }"
                "QPushButton:hover { background:#E2E8F0; }"
            )
            btn_box.accepted.connect(dlg.accept)
            btn_box.rejected.connect(dlg.reject)
            lay.addSpacing(4)
            lay.addWidget(btn_box)

            if dlg.exec() != QDialog.Accepted:
                return
            delivery_address = addr_picker.text().strip()
            delivery_phone = txt_phone.text().strip()
            delivery_cost_payer = "MAGASIN" if btn_pay_magasin.isChecked() else "CLIENT"
            if chosen_hour[0] is not None:
                scheduled_datetime = f"{_dt.now().strftime('%Y-%m-%d')} {chosen_hour[0]:02d}:00:00"
        elif not is_urgent:
            # For orders already WITH_DELIVERY, let user pick the scheduled exit hour (07:00 → 21:00)
            from datetime import datetime as _dt
            from PySide6.QtWidgets import QDialog
            from ui.widgets.appliance_desks.order_desk_view import DeliveryHourPickerDialog

            cur_h = max(7, min(21, _dt.now().hour))
            h_dlg = DeliveryHourPickerDialog(selected_hour=cur_h, parent=self)
            h_dlg.setWindowTitle(f"وقت الخروج المبرمج — {ord_num}")
            if h_dlg.exec() == QDialog.Accepted:
                scheduled_datetime = f"{_dt.now().strftime('%Y-%m-%d')} {int(h_dlg.selected_hour):02d}:00:00"
            else:
                return

        uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
        try:
            self.data_manager.bonds.mark_delivery_client_called(
                order_id=oid,
                is_urgent=is_urgent,
                user_id=uid,
                delivery_address=delivery_address,
                delivery_phone=delivery_phone,
                delivery_cost_payer=delivery_cost_payer,
                scheduled_datetime=scheduled_datetime,
            )
            self._after_bon_mutated()
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))

    def _select_bon_by_order_id(self, order_id: int) -> None:
        if not order_id:
            return
        for row_idx, bon in enumerate(self._filtered_bons):
            if int(bon.get("Order_ID") or 0) == order_id:
                self.table.selectRow(row_idx)
                self.table.setCurrentCell(row_idx, 0)
                item = self.table.item(row_idx, 0)
                if item is not None:
                    self.table.scrollToItem(item)
                self._sync_toolbar_selection_state()
                break

    def _add_payment_to_bon(self, bon: Dict[str, Any]) -> None:
        from ui.widgets.versement.bon_payments_dialogs import BonPaymentAddDialog

        order_id = int(bon.get("Order_ID") or 0)
        btype = str(bon.get("Bond_Type") or "BON_VERSEMENT").upper()
        title_map = {
            "BON_VERSEMENT": tr("versement.add_dialog_title"),
            "BON_LIVRAISON": tr("paiement_livraison.add_dialog_title"),
            "BON_CREDIT": tr("credit.add_dialog_title"),
        }
        dlg = BonPaymentAddDialog(
            data_manager=self.data_manager,
            bon_data=bon,
            current_user=getattr(self.data_manager, "current_user", None) or {},
            dialog_title=title_map.get(btype, tr("versement.add_dialog_title")),
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted:
            self._after_bon_mutated()
            self._select_bon_by_order_id(order_id)
            res = getattr(dlg, "result_data", None) or {}
            if (
                btype == "BON_VERSEMENT"
                and float(res.get("remaining_amount") if res.get("remaining_amount") is not None else 1.0) <= 0.01
            ):
                reply = QMessageBox.question(
                    self,
                    tr("versement.workspace.msg_pc_title"),
                    tr("versement.workspace.msg_pc_body", order_ref=bon.get("Order_Number") or bon.get("Order_ID")),
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.Yes,
                )
                if reply == QMessageBox.Yes:
                    self._export_bon_pc_pdf(bon)

    def _manage_bon_payments(self, bon: Dict[str, Any]) -> None:
        from ui.widgets.versement.bon_payments_dialogs import BonPaymentsManageDialog

        order_id = int(bon.get("Order_ID") or 0)
        if not order_id:
            return
        btype = str(bon.get("Bond_Type") or "BON_VERSEMENT").upper()
        title_map = {
            "BON_VERSEMENT": tr("versement.manage_dialog_title"),
            "BON_LIVRAISON": tr("paiement_livraison.manage_dialog_title"),
            "BON_CREDIT": tr("credit.manage_dialog_title"),
        }
        dlg = BonPaymentsManageDialog(
            data_manager=self.data_manager,
            order_id=order_id,
            current_user=getattr(self.data_manager, "current_user", None) or {},
            dialog_title=title_map.get(btype, tr("versement.manage_dialog_title")),
            parent=self,
        )
        dlg.exec()
        if getattr(dlg, "has_changes", False):
            self._after_bon_mutated()

    def _edit_bon_products(self, bon: Dict[str, Any]) -> None:
        from ui.widgets.versement.bon_products_edit_dialog import BonProductsEditDialog

        dlg = BonProductsEditDialog(
            data_manager=self.data_manager,
            bon_data=bon,
            current_user=getattr(self.data_manager, "current_user", None) or {},
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted:
            self._after_bon_mutated()

    def _export_bon_pc_pdf(self, bon: Dict[str, Any]) -> None:
        pc_payload = dict(bon or {})
        pc_payload["Bond_Type"] = "BON_C"
        export_order_bon_to_pdf(self.data_manager, pc_payload, parent_widget=self)

    def _print_bon(self, bon: Dict[str, Any]) -> None:
        print_bon_directly(self.data_manager, bon, parent_widget=self)

    def _on_print_selected(self) -> None:
        bon = self._selected_bon()
        if bon:
            self._print_bon(bon)

    def _on_save_selected_pdf(self) -> None:
        bon = self._selected_bon()
        if bon:
            export_order_bon_to_pdf(self.data_manager, bon, parent_widget=self)

    def _on_view_selected_items(self) -> None:
        bon = self._selected_bon()
        if bon and callable(self._on_view_articles_cb):
            self._on_view_articles_cb(bon)

    def retranslate_ui(self) -> None:
        rtl = is_rtl()
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
        if hasattr(self, "caisse_status_panel") and self.caisse_status_panel is not None:
            self.caisse_status_panel.setLayoutDirection(
                Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight
            )
        for card in self.type_cards.values():
            card.apply_alignment(rtl)
        self.decharges_card.apply_alignment(rtl)
        self.la_caisse_card.apply_alignment(rtl)
        align = (Qt.AlignRight if rtl else Qt.AlignLeft) | Qt.AlignAbsolute | Qt.AlignVCenter
        for lbl in (
            self.lbl_cap_opening,
            self.lbl_val_opening,
            self.lbl_cap_available,
            self.lbl_val_available,
            self.lbl_cap_hand_transfer,
            self.lbl_val_hand_transfer,
            self.lbl_cap_left_in_caisse,
            self.lbl_val_left_in_caisse,
        ):
            lbl.setAlignment(align)

        self.txt_search.setPlaceholderText(tr("desks.caisse.recent_bons.search_placeholder"))
        self.chk_date_filter.setText(tr("desks.caisse.recent_bons.filter_date_chk"))
        self.lbl_date_from.setText(tr("desks.caisse.recent_bons.filter_date_from"))
        self.lbl_date_to.setText(tr("desks.caisse.recent_bons.filter_date_to"))
        self.btn_print_selected.setText(tr("desks.caisse.recent_bons.btn_print_selected"))
        self.btn_save_pdf.setText(tr("desks.caisse.recent_bons.btn_save_pdf"))
        self.btn_view_items.setText(tr("desks.caisse.recent_bons.btn_view_items"))
        self.btn_empty_reset.setText(tr("desks.caisse.recent_bons.btn_reset_filters"))

        if hasattr(self, "lbl_type_filter"):
            self.lbl_type_filter.setText(tr("desks.caisse.unified.lbl_bon_type"))
        if hasattr(self, "_type_filter_btns"):
            for btype in BON_TYPE_ORDER:
                self._type_filter_btns[btype].setToolTip(tr(BON_TYPE_THEME[btype]["title_key"]))

        self.table.setHorizontalHeaderLabels([
            tr("desks.caisse.recent_bons.headers.bon_no"),
            tr("desks.caisse.recent_bons.headers.type"),
            tr("desks.caisse.recent_bons.headers.date"),
            tr("desks.caisse.unified.col_pay_status"),
            tr("desks.caisse.recent_bons.headers.client"),
            tr("desks.caisse.recent_bons.headers.total"),
            tr("desks.caisse.recent_bons.headers.paid"),
            tr("desks.caisse.unified.col_balance"),
            tr("desks.caisse.unified.col_stock_status"),
            tr("desks.caisse.recent_bons.headers.actions"),
        ])

        if self._initialized:
            self._render_caisse_indicators()
            self._update_type_cards()
            self._apply_filters()
        else:
            self._render_caisse_indicators()
            self._update_type_cards()
            self._apply_filters()
