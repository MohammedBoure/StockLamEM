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

from PySide6.QtCore import QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QIcon, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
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

BON_TYPE_ORDER = ("BON_C", "BON_CREDIT", "BON_LIVRAISON", "BON_VERSEMENT")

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
    "BON_CREDIT": {
        "accent": "#D97706",
        "bg": "#FFFBEB",
        "border": "#FDE68A",
        "pill_bg": "#FEF3C7",
        "pill_fg": "#B45309",
        "pill_bc": "#FDE68A",
        "icon": "shield_admin",
        "title_key": "desks.caisse.recent_bons.card_bon_credit_title",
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
        "CONFIRMED_PENDING_PAYMENT": (QColor("#FEF3C7"), QColor("#B45309"), QColor("#FDE68A")),
        "DISPATCHED_PENDING_COD": (QColor("#FFEDD5"), QColor("#C2410C"), QColor("#FED7AA")),
        "PARTIALLY_DISPATCHED": (QColor("#FEF3C7"), QColor("#B45309"), QColor("#FDE68A")),
        "PAID_PENDING_DISPATCH": (QColor("#E0F2FE"), QColor("#0369A1"), QColor("#BAE6FD")),
        "APPROVED_CREDIT_PENDING_DISPATCH": (QColor("#E0F2FE"), QColor("#0369A1"), QColor("#BAE6FD")),
        "APPROVED_LIVRAISON_PENDING_DISPATCH": (QColor("#CCFBF1"), QColor("#0F766E"), QColor("#99F6E4")),
    }

    def _font(self, option: QStyleOptionViewItem) -> QFont:
        f = QFont(option.font)
        f.setPointSize(9)
        f.setBold(True)
        return f

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        txt = str(index.data(Qt.DisplayRole) or "").strip()
        fm = QFontMetrics(self._font(option))
        return QSize(max(fm.horizontalAdvance(txt) + 32, 92), 42)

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
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self._on_view_articles_cb = on_view_articles
        self._all_bons: List[Dict[str, Any]] = []
        self._filtered_bons: List[Dict[str, Any]] = []
        self._active_type: str = "ALL"
        self._status_filter: str = "ALL"
        self._initialized = False

        self.setObjectName("CaisseRecentBonsHub")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("QWidget#CaisseRecentBonsHub { background-color: #F8FAFC; }")

        self._init_ui()
        self.retranslate_ui()
        self._initialized = True
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 4, 6, 6)
        root.setSpacing(10)

        # 1. Dedicated 4-Card Strip — One Clear Visual Home Per Bon Type
        cards_row = QHBoxLayout()
        cards_row.setSpacing(10)
        self.type_cards: Dict[str, _BonTypeCard] = {}
        for btype in BON_TYPE_ORDER:
            card = _BonTypeCard(btype)
            card.selected.connect(self._on_type_card_clicked)
            self.type_cards[btype] = card
            cards_row.addWidget(card, 1)
        root.addLayout(cards_row)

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

        # 2b. Pane-Scoped Search + Status Pills Toolbar
        tb_row = QHBoxLayout()
        tb_row.setSpacing(8)

        self.txt_search = QLineEdit()
        self.txt_search.setObjectName("RecentBonsSearchInput")
        self.txt_search.setClearButtonEnabled(True)
        self.txt_search.setFixedHeight(36)
        self.txt_search.setMinimumWidth(260)
        self.txt_search.setMaximumWidth(420)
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

        self._status_group = QButtonGroup(self)
        self._status_group.setExclusive(True)
        self._status_btns: Dict[str, QPushButton] = {}
        for idx, st_key in enumerate(("ALL", "PENDING", "DONE")):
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

        # 2c. Full-Width Recent Bons Table + Empty State Stack
        self.table_stack = QStackedWidget()

        self.table = QTableWidget(0, 10)
        self.table.setObjectName("CaisseRecentBonsTable")
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.horizontalHeader().setFixedHeight(38)
        self.table.setShowGrid(False)
        self.table.setItemDelegate(_RecentTextDelegate(self.table))
        badge_del = _RecentBadgeDelegate(self.table)
        self.table.setItemDelegateForColumn(2, badge_del)
        self.table.setItemDelegateForColumn(8, badge_del)
        self.table.setStyleSheet("""
            QTableWidget#CaisseRecentBonsTable {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 7px;
                font-size: 12px;
                color: #1E293B;
                selection-background-color: #E6F4F1;
                selection-color: #0F172A;
                alternate-background-color: #F8FAFC;
            }
            QTableWidget#CaisseRecentBonsTable::item {
                padding: 0px;
                border-bottom: 1px solid #F1F5F9;
            }
            QTableWidget#CaisseRecentBonsTable::item:selected {
                background-color: #E6F4F1;
                color: #0F172A;
            }
            QTableWidget#CaisseRecentBonsTable QHeaderView::section {
                background-color: #F8FAFC;
                color: #334155;
                font-weight: 700;
                font-size: 11.5px;
                border: none;
                border-bottom: 2px solid #0E7471;
                border-right: 1px solid #E2E8F0;
                padding: 7px 10px;
            }
        """)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.Interactive)
        self.table.setColumnWidth(3, 175)
        hh.setSectionResizeMode(4, QHeaderView.Stretch)
        hh.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(7, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(8, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(9, QHeaderView.Fixed)
        self.table.setColumnWidth(9, 112)

        self.table.itemSelectionChanged.connect(self._sync_toolbar_selection_state)
        self.table.cellDoubleClicked.connect(lambda r, _c: self._on_view_selected_items())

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

        self._all_bons = bons
        self.bonsCountChanged.emit(len(bons))
        self._update_type_cards()
        self._apply_filters()

    def select_bon_type(self, bond_type: str) -> None:
        norm = str(bond_type or "ALL").upper()
        self._active_type = norm if norm in BON_TYPE_ORDER else "ALL"
        for btype, card in self.type_cards.items():
            card.set_active(btype == self._active_type)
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

    def _reset_filters(self) -> None:
        self.txt_search.clear()
        self._status_filter = "ALL"
        self._status_btns["ALL"].setChecked(True)
        self.select_bon_type("ALL")

    # ------------------------------------------------------------------
    # Rendering & Filtering
    # ------------------------------------------------------------------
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
            if btype in ("BON_CREDIT", "BON_VERSEMENT", "BON_LIVRAISON") and rem_sum > 0.01:
                card.lbl_sub.setText(tr("desks.caisse.recent_bons.card_sub_remaining", amount=_fmt_money_rtl(rem_sum, "DA")))
            else:
                card.lbl_sub.setText(tr("desks.caisse.recent_bons.card_sub_pending", pending=pending_n, done=done_n))

        self.btn_show_all_types.setText(tr("desks.caisse.recent_bons.btn_show_all", count=len(self._all_bons)))

    def _apply_filters(self) -> None:
        q = self.txt_search.text().strip().lower()
        type_scoped = [
            b
            for b in self._all_bons
            if self._active_type == "ALL" or str(b.get("Bond_Type") or "BON_C").upper() == self._active_type
        ]

        # Update status pill counts within active type
        cnt_all = len(type_scoped)
        cnt_pend = sum(1 for b in type_scoped if self._is_pending(b))
        cnt_done = cnt_all - cnt_pend
        self._status_btns["ALL"].setText(tr("desks.caisse.recent_bons.status_all", count=cnt_all))
        self._status_btns["PENDING"].setText(tr("desks.caisse.recent_bons.status_pending", count=cnt_pend))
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
            is_p = self._is_pending(b)
            if self._status_filter == "PENDING" and not is_p:
                continue
            if self._status_filter == "DONE" and is_p:
                continue
            if q:
                fields = [
                    b.get("Order_Number") or "",
                    b.get("Invoice_No") or "",
                    b.get("Client_Name") or "",
                    b.get("Client_Phone") or "",
                    b.get("Delivery_Address") or "",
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

            # 0. Bon Number
            it_no = QTableWidgetItem(str(bon.get("Order_Number") or ""))
            it_no.setData(Qt.UserRole, bon.get("Order_ID"))
            it_no.setTextAlignment(Qt.AlignCenter)
            it_no.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            it_no.setForeground(QColor("#0E7471"))
            self.table.setItem(row_idx, 0, it_no)

            # 1. Date
            dt_str = str(bon.get("Order_Date") or "")[:16]
            it_dt = QTableWidgetItem(dt_str)
            it_dt.setTextAlignment(Qt.AlignCenter)
            it_dt.setForeground(QColor("#475569"))
            self.table.setItem(row_idx, 1, it_dt)

            # 2. Type pill
            btype = str(bon.get("Bond_Type") or "BON_C").upper()
            it_type = QTableWidgetItem(tr(f"desks.caisse.bond_types.{btype}", default=btype))
            it_type.setData(Qt.UserRole + 1, btype)
            self.table.setItem(row_idx, 2, it_type)

            # 3. Client
            cname = str(bon.get("Client_Name") or "")
            cphone = str(bon.get("Client_Phone") or "").strip()
            clabel = f"{cname} ({cphone})" if cphone else cname
            it_cli = QTableWidgetItem(clabel)
            it_cli.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
            it_cli.setToolTip(clabel)
            self.table.setItem(row_idx, 3, it_cli)

            # 4. Products summary
            lines = bon.get("lines") or []
            if lines:
                first_name = str(lines[0].get("Product_Name") or "").strip()
                if first_name:
                    prod_txt = tr("desks.caisse.recent_bons.products_summary", count=len(lines), first=first_name)
                else:
                    prod_txt = tr("desks.caisse.recent_bons.products_count_only", count=len(lines))
            else:
                prod_txt = tr("desks.caisse.recent_bons.products_none")
            it_prod = QTableWidgetItem(prod_txt)
            it_prod.setForeground(QColor("#334155" if lines else "#94A3B8"))
            it_prod.setToolTip("\n".join(f"• {ln.get('Product_Name', '')} (x{int(float(ln.get('Quantity_Ordered') or 0))})" for ln in lines))
            self.table.setItem(row_idx, 4, it_prod)

            # 5. Total TTC
            tot = float(bon.get("Total_Amount_TTC") or 0.0)
            it_tot = QTableWidgetItem(_fmt_money_rtl(tot, "DA"))
            it_tot.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_tot.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            self.table.setItem(row_idx, 5, it_tot)

            # 6. Paid
            paid = float(bon.get("Amount_Paid_So_Far") or 0.0)
            it_paid = QTableWidgetItem(_fmt_money_rtl(paid, "DA"))
            it_paid.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_paid.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
            it_paid.setForeground(QColor("#16A34A" if paid > 0.01 else "#94A3B8"))
            self.table.setItem(row_idx, 6, it_paid)

            # 7. Remaining
            rem = float(bon.get("Amount_Remaining_Credit") or 0.0)
            it_rem = QTableWidgetItem(_fmt_money_rtl(rem, "DA"))
            it_rem.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_rem.setFont(QFont("Segoe UI", 9, QFont.Bold))
            it_rem.setForeground(QColor("#DC2626" if rem > 0.01 else "#64748B"))
            self.table.setItem(row_idx, 7, it_rem)

            # 8. Status pill
            raw_st = str(bon.get("Status") or "CONFIRMED_PENDING_PAYMENT").upper()
            st_lbl = tr(f"desks.caisse.recent_bons.status_labels.{raw_st}", default=raw_st)
            it_st = QTableWidgetItem(st_lbl)
            it_st.setData(Qt.UserRole + 1, raw_st)
            self.table.setItem(row_idx, 8, it_st)

            # 9. Direct 1-click Print button
            act_box = QWidget()
            act_box.setObjectName("RecentBonPrintCell")
            act_box.setStyleSheet("QWidget#RecentBonPrintCell { background: transparent; }")
            a_lay = QHBoxLayout(act_box)
            a_lay.setContentsMargins(6, 0, 6, 0)
            a_lay.setAlignment(Qt.AlignCenter)

            btn_p = QPushButton(tr("desks.caisse.recent_bons.btn_row_print"))
            btn_p.setObjectName("BtnRecentBonRowPrint")
            btn_p.setIcon(get_duotone_icon("print", 13))
            btn_p.setIconSize(QSize(13, 13))
            btn_p.setCursor(Qt.PointingHandCursor)
            btn_p.setFixedHeight(30)
            btn_p.setMinimumWidth(92)
            btn_p.setStyleSheet("""
                QPushButton#BtnRecentBonRowPrint {
                    background-color: #F0FDFA;
                    color: #0F766E;
                    border: 1.5px solid #0E7471;
                    border-radius: 6px;
                    padding: 0 10px;
                    font-size: 11.5px;
                    font-weight: 700;
                }
                QPushButton#BtnRecentBonRowPrint:hover {
                    background-color: #0E7471;
                    color: #FFFFFF;
                }
                QPushButton#BtnRecentBonRowPrint:pressed {
                    background-color: #0A5C59;
                    color: #FFFFFF;
                }
            """)
            btn_p.clicked.connect(lambda _=False, b=bon: self._print_bon(b))
            a_lay.addWidget(btn_p)
            self.table.setCellWidget(row_idx, 9, act_box)

        shown_tot = sum(float(b.get("Total_Amount_TTC") or 0.0) for b in self._filtered_bons)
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
        for card in self.type_cards.values():
            card.apply_alignment(rtl)

        self.txt_search.setPlaceholderText(tr("desks.caisse.recent_bons.search_placeholder"))
        self.btn_print_selected.setText(tr("desks.caisse.recent_bons.btn_print_selected"))
        self.btn_save_pdf.setText(tr("desks.caisse.recent_bons.btn_save_pdf"))
        self.btn_view_items.setText(tr("desks.caisse.recent_bons.btn_view_items"))
        self.btn_empty_reset.setText(tr("desks.caisse.recent_bons.btn_reset_filters"))

        self.table.setHorizontalHeaderLabels([
            tr("desks.caisse.recent_bons.headers.bon_no"),
            tr("desks.caisse.recent_bons.headers.date"),
            tr("desks.caisse.recent_bons.headers.type"),
            tr("desks.caisse.recent_bons.headers.client"),
            tr("desks.caisse.recent_bons.headers.products"),
            tr("desks.caisse.recent_bons.headers.total"),
            tr("desks.caisse.recent_bons.headers.paid"),
            tr("desks.caisse.recent_bons.headers.remaining"),
            tr("desks.caisse.recent_bons.headers.status"),
            tr("desks.caisse.recent_bons.headers.actions"),
        ])

        if self._initialized:
            self._update_type_cards()
            self._apply_filters()
        else:
            self._update_type_cards()
            self._apply_filters()
