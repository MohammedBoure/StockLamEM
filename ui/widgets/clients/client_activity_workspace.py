# -*- coding: utf-8 -*-
"""
Client 360 Activity Workspace (Bons, Products & Complete Payments History).

Provides a clean, responsive, RTL/LTR-aware master-detail interface inside the Clients tab:
- Searchable client selector synced with the Clients list
- 4 balanced KPI summary cards (Active Bons, Total Billed, Total Paid, Remaining / Wallet)
- Segmented switcher between:
  1. Bons & Products (Master-detail QSplitter: filterable current/past/cancelled bons +
     instant inspector showing the selected bon's products, quantities/serials, and payments)
  2. Complete Payments History (All payments across bons, POS, settlements, and wallet with
     live status badges, filters, and double-click jump to the linked bon & its products)
"""

import logging
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QRect, QSize, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QIcon, QKeySequence, QPainter, QPalette, QPen, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QComboBox,
    QCompleter,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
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

logger = logging.getLogger(__name__)


def _fmt_money_rtl_safe(amount: float, currency: str) -> str:
    """Format currency string keeping sign attached to digits in RTL while preserving Arabic order."""
    formatted = format_money(amount)
    if is_rtl():
        return f"\u200f\u2066{formatted}\u2069 {currency}"
    return f"{formatted} {currency}"


def _fmt_qty(val: float) -> str:
    if abs(val - round(val)) < 1e-6:
        return str(int(round(val)))
    return f"{val:.2f}".rstrip("0").rstrip(".")


class _ActivityTextDelegate(QStyledItemDelegate):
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
                fg_data = index.data(Qt.ForegroundRole)
                if isinstance(fg_data, QBrush):
                    pen_color = fg_data.color()
                elif isinstance(fg_data, QColor):
                    pen_color = fg_data
                else:
                    pen_color = opt.palette.color(QPalette.Text)
            painter.setPen(pen_color)
            elided = opt.fontMetrics.elidedText(opt.text, opt.textElideMode, max(0, text_rect.width()))
            painter.drawText(text_rect, int(opt.displayAlignment), elided)
            painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        sh = super().sizeHint(option, index)
        return QSize(sh.width() + self._H_PAD * 2, max(sh.height(), 36))


class _ActivityBadgeDelegate(QStyledItemDelegate):
    """Content-fitted status & type indicator delegate preserving selection and dividers.

    Healthy/completed states render calmly with a 7px semantic dot + crisp text;
    active, partial, warning, cancelled, and type tags render as soft tinted pills.
    """

    _QUIET_DOT_STATES = {
        "PAID": (QColor("#16A34A"), QColor("#15803D")),
        "COMPLETED": (QColor("#16A34A"), QColor("#15803D")),
    }

    _PILL_STYLES = {
        # Payment statuses
        "PARTIAL": (QColor("#FEF3C7"), QColor("#B45309"), QColor("#FDE68A")),
        "UNPAID": (QColor("#FEE2E2"), QColor("#B91C1C"), QColor("#FECACA")),
        "CANCELLED": (QColor("#F1F5F9"), QColor("#64748B"), QColor("#CBD5E1")),
        "WALLET_CREDIT": (QColor("#CCFBF1"), QColor("#0F766E"), QColor("#99F6E4")),
        "REFUND": (QColor("#F3E8FF"), QColor("#7E22CE"), QColor("#E9D5FF")),
        # Workflow statuses (active / current)
        "CONFIRMED_PENDING_PAYMENT": (QColor("#FEF3C7"), QColor("#B45309"), QColor("#FDE68A")),
        "PAID_PENDING_DISPATCH": (QColor("#E0F2FE"), QColor("#0369A1"), QColor("#BAE6FD")),
        "APPROVED_CREDIT_PENDING_DISPATCH": (QColor("#E0F2FE"), QColor("#0369A1"), QColor("#BAE6FD")),
        "APPROVED_LIVRAISON_PENDING_DISPATCH": (QColor("#E0F2FE"), QColor("#0369A1"), QColor("#BAE6FD")),
        "PARTIALLY_DISPATCHED": (QColor("#FEF3C7"), QColor("#B45309"), QColor("#FDE68A")),
        "DISPATCHED_PENDING_COD": (QColor("#FFEDD5"), QColor("#C2410C"), QColor("#FED7AA")),
        "PARTIAL_PAYMENT": (QColor("#FEF3C7"), QColor("#B45309"), QColor("#FDE68A")),
        "COMPLETED_OPEN": (QColor("#FEF3C7"), QColor("#B45309"), QColor("#FDE68A")),
        # Bon types
        "BON_C": (QColor("#DCFCE7"), QColor("#15803D"), QColor("#BBF7D0")),
        "BON_CREDIT": (QColor("#FEF3C7"), QColor("#B45309"), QColor("#FDE68A")),
        "BON_LIVRAISON": (QColor("#CCFBF1"), QColor("#0F766E"), QColor("#99F6E4")),
        "BON_VERSEMENT": (QColor("#E0F2FE"), QColor("#0369A1"), QColor("#BAE6FD")),
        "INVOICE_WHOLESALE": (QColor("#EDE9FE"), QColor("#6D28D9"), QColor("#DDD6FE")),
        "INVOICE_POS": (QColor("#F1F5F9"), QColor("#334155"), QColor("#CBD5E1")),
    }

    def _badge_font(self, option: QStyleOptionViewItem) -> QFont:
        font = QFont(option.font)
        font.setPointSize(9)
        font.setBold(True)
        return font

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        text = str(index.data(Qt.DisplayRole) or "").strip()
        fm = QFontMetrics(self._badge_font(option))
        width = fm.horizontalAdvance(text) + 34
        return QSize(max(width, 84), 40)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        text = str(index.data(Qt.DisplayRole) or "").strip()
        code = str(index.data(Qt.UserRole + 1) or "").strip().upper()

        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)

        if option.state & QStyle.State_Selected:
            bg = QColor("#E6F4F1")
        elif index.row() % 2 == 1:
            bg = QColor("#F8FAFC")
        else:
            bg = QColor("#FFFFFF")
        painter.fillRect(option.rect, bg)

        # Preserve row hairline divider
        painter.setPen(QPen(QColor("#F1F5F9"), 1))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())

        if text:
            font = self._badge_font(option)
            painter.setFont(font)
            fm = QFontMetrics(font)

            if code in self._QUIET_DOT_STATES:
                dot_col, txt_col = self._QUIET_DOT_STATES[code]
                dot_d = 7
                gap = 6
                txt_w = fm.horizontalAdvance(text)
                content_w = dot_d + gap + txt_w
                start_x = option.rect.x() + max(6, (option.rect.width() - content_w) // 2)
                cy = option.rect.center().y()

                if is_rtl():
                    # Text on left, dot on right in RTL reading flow
                    text_rect = QRect(start_x, option.rect.y(), txt_w + 2, option.rect.height())
                    painter.setPen(txt_col)
                    painter.drawText(text_rect, Qt.AlignCenter, text)
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(dot_col)
                    painter.drawEllipse(start_x + txt_w + gap, cy - dot_d // 2, dot_d, dot_d)
                else:
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(dot_col)
                    painter.drawEllipse(start_x, cy - dot_d // 2, dot_d, dot_d)
                    painter.setPen(txt_col)
                    text_rect = QRect(start_x + dot_d + gap, option.rect.y(), txt_w + 4, option.rect.height())
                    painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, text)
            else:
                fill_col, txt_col, border_col = self._PILL_STYLES.get(
                    code,
                    (QColor("#F1F5F9"), QColor("#475569"), QColor("#CBD5E1")),
                )
                pill_w = min(max(44, option.rect.width() - 12), fm.horizontalAdvance(text) + 20)
                pill_h = 24
                pill_x = option.rect.x() + (option.rect.width() - pill_w) // 2
                pill_y = option.rect.y() + (option.rect.height() - pill_h) // 2
                pill_rect = QRect(pill_x, pill_y, pill_w, pill_h)

                painter.setPen(QPen(border_col, 1))
                painter.setBrush(fill_col)
                painter.drawRoundedRect(pill_rect, 11, 11)

                painter.setPen(txt_col)
                elided = fm.elidedText(text, Qt.ElideRight, max(0, pill_w - 10))
                painter.drawText(pill_rect, Qt.AlignCenter, elided)

        painter.restore()


class ClientActivityWorkspace(QWidget):
    """
    Professional 360-degree client view inside ClientsTab showing:
    - All Bons (Current/Active, Past/Completed, Cancelled)
    - Products inside each Bon (with ordered/dispatched quantities, prices, refs, serials)
    - Complete Payments History & Payment Statuses across all sources
    """

    def __init__(self, data_manager: Any, client_id: Optional[int] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.client_manager = getattr(data_manager, "clients", None)
        self.client_id: Optional[int] = int(client_id) if client_id is not None else None

        self._payload: Dict[str, Any] = {}
        self._all_bons: List[Dict[str, Any]] = []
        self._filtered_bons: List[Dict[str, Any]] = []
        self._all_payments: List[Dict[str, Any]] = []
        self._filtered_payments: List[Dict[str, Any]] = []
        self._selected_bon_key: Optional[str] = None

        self._bon_scope_filter = "ALL"
        self._pay_status_filter = "ALL"
        self._initialized = False

        self.setObjectName("ClientActivityWorkspace")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("""
            QWidget#ClientActivityWorkspace {
                background-color: #F8FAFC;
            }
            QWidget#ClientActivityWorkspace QSplitter::handle {
                background-color: transparent;
            }
            QWidget#ClientActivityWorkspace QSplitter::handle:hover {
                background-color: #CBD5E1;
                border-radius: 2px;
            }
        """)
        self._init_ui()
        self._setup_shortcuts()
        self.retranslate_ui()
        self._initialized = True
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self._load_clients_combo()
        if self.client_id is not None:
            self.set_client(self.client_id)

    # ------------------------------------------------------------------
    # Public API (used by ClientsTab)
    # ------------------------------------------------------------------
    def set_client(self, client_id: Optional[int]) -> None:
        if client_id is None:
            self.client_id = None
            self._clear_view()
            return
        self.client_id = int(client_id)
        idx = self.cbo_client.findData(self.client_id)
        if idx < 0:
            self._load_clients_combo()
            idx = self.cbo_client.findData(self.client_id)
        if idx >= 0:
            self.cbo_client.blockSignals(True)
            self.cbo_client.setCurrentIndex(idx)
            if self.cbo_client.lineEdit():
                self.cbo_client.lineEdit().setCursorPosition(0)
            self.cbo_client.blockSignals(False)
        self.refresh_data()

    def refresh_data(self) -> None:
        if self.client_id is None or not self.client_manager:
            self._clear_view()
            return

        if hasattr(self.client_manager, "get_client_bons_and_payments"):
            self._payload = self.client_manager.get_client_bons_and_payments(self.client_id) or {}
        else:
            self._payload = {}

        self._all_bons = list(self._payload.get("bons") or [])
        self._all_payments = list(self._payload.get("payments") or [])

        self._update_client_meta()
        self._update_kpi_cards()
        self._update_section_and_filter_counts()
        self._populate_method_filter()
        self._apply_bons_filter()
        self._apply_payments_filter()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # 1. Top Client Context Header Card
        self.header_card = QFrame()
        self.header_card.setObjectName("ClientActivityHeader")
        self.header_card.setStyleSheet("""
            QFrame#ClientActivityHeader {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
            QFrame#ClientActivityHeader QLabel {
                border: none;
                background: transparent;
            }
        """)
        h_lay = QHBoxLayout(self.header_card)
        h_lay.setContentsMargins(14, 10, 14, 10)
        h_lay.setSpacing(10)

        self.cbo_client = QComboBox()
        self.cbo_client.setObjectName("ActivityClientCombo")
        self.cbo_client.setEditable(True)
        self.cbo_client.setFixedHeight(36)
        self.cbo_client.setMinimumWidth(260)
        self.cbo_client.setMaximumWidth(360)
        self.cbo_client.setStyleSheet("""
            QComboBox#ActivityClientCombo {
                background-color: #F8FAFC;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 12.5px;
                font-weight: 700;
                color: #0F172A;
            }
            QComboBox#ActivityClientCombo:hover { border-color: #0E7471; }
            QComboBox#ActivityClientCombo:focus { border: 1.5px solid #0E7471; background-color: #FFFFFF; }
        """)
        self.cbo_client.currentIndexChanged.connect(self._on_client_combo_changed)
        h_lay.addWidget(self.cbo_client)

        self.lbl_client_meta = QLabel()
        self.lbl_client_meta.setStyleSheet("font-size: 12px; color: #475569; font-weight: 600;")
        self.lbl_client_meta.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        h_lay.addWidget(self.lbl_client_meta, 1)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setObjectName("BtnActivityRefresh")
        self.btn_refresh.setIcon(get_duotone_icon("refresh", 14))
        self.btn_refresh.setIconSize(QSize(14, 14))
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.setFixedHeight(36)
        self.btn_refresh.setStyleSheet("""
            QPushButton#BtnActivityRefresh {
                background-color: #FFFFFF;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 14px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton#BtnActivityRefresh:hover {
                background-color: #F1F5F9;
                border-color: #0E7471;
                color: #0E7471;
            }
            QPushButton#BtnActivityRefresh:pressed { background-color: #E2E8F0; }
        """)
        self.btn_refresh.clicked.connect(self.refresh_data)
        h_lay.addWidget(self.btn_refresh)

        root.addWidget(self.header_card)

        # 2. KPI Summary Cards Row (4 balanced cards)
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.card_active = self._make_kpi_card("#0F766E")
        self.card_billed = self._make_kpi_card("#0284C7")
        self.card_paid = self._make_kpi_card("#16A34A")
        self.card_remaining = self._make_kpi_card("#DC2626")
        for c in (self.card_active, self.card_billed, self.card_paid, self.card_remaining):
            kpi_row.addWidget(c, 1)
        root.addLayout(kpi_row)

        # 3. Clean Segmented Section Switcher (Bons & Products | Complete Payments)
        seg_row = QHBoxLayout()
        seg_row.setSpacing(8)
        seg_track = QFrame()
        seg_track.setObjectName("ActivitySegTrack")
        seg_track.setStyleSheet("""
            QFrame#ActivitySegTrack {
                background-color: #F1F5F9;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
        """)
        seg_lay = QHBoxLayout(seg_track)
        seg_lay.setContentsMargins(4, 4, 4, 4)
        seg_lay.setSpacing(4)

        self._seg_group = QButtonGroup(self)
        self._seg_group.setExclusive(True)

        self.btn_seg_bons = self._make_seg_button("ActivitySegBtn", True)
        self.btn_seg_bons.setIcon(get_duotone_icon("statement", 14))
        self.btn_seg_bons.setIconSize(QSize(14, 14))
        self.btn_seg_payments = self._make_seg_button("ActivitySegBtn", False)
        self.btn_seg_payments.setIcon(get_duotone_icon("kpi_wallet", 14))
        self.btn_seg_payments.setIconSize(QSize(14, 14))

        self._seg_group.addButton(self.btn_seg_bons, 0)
        self._seg_group.addButton(self.btn_seg_payments, 1)
        self._seg_group.idClicked.connect(self._on_section_switched)

        seg_lay.addWidget(self.btn_seg_bons)
        seg_lay.addWidget(self.btn_seg_payments)

        seg_row.addWidget(seg_track)
        seg_row.addStretch(1)
        root.addLayout(seg_row)

        # 4. Main Content Stack (0 = Bons & Products Master-Detail, 1 = Complete Payments)
        self.section_stack = QStackedWidget()
        self.bons_page = self._build_bons_page()
        self.payments_page = self._build_payments_page()
        self.section_stack.addWidget(self.bons_page)
        self.section_stack.addWidget(self.payments_page)
        root.addWidget(self.section_stack, 1)

    def _make_kpi_card(self, accent_color: str) -> QFrame:
        card = QFrame()
        card.setObjectName("ClientActivityKpi")
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        card.setStyleSheet("""
            QFrame#ClientActivityKpi {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
            QFrame#ClientActivityKpi QLabel {
                border: none;
                background: transparent;
            }
        """)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(2)

        lbl_title = QLabel()
        lbl_title.setObjectName("kpi_title")
        lbl_title.setStyleSheet("font-size: 11px; font-weight: 700; color: #64748B;")

        lbl_val = QLabel("0")
        lbl_val.setObjectName("kpi_val")
        lbl_val.setStyleSheet(f"font-size: 17px; font-weight: 800; color: {accent_color};")

        lbl_sub = QLabel("")
        lbl_sub.setObjectName("kpi_sub")
        lbl_sub.setStyleSheet("font-size: 11px; font-weight: 500; color: #64748B;")

        lay.addWidget(lbl_title)
        lay.addWidget(lbl_val)
        lay.addWidget(lbl_sub)
        return card

    def _make_seg_button(self, obj_name: str, checked: bool) -> QPushButton:
        btn = QPushButton()
        btn.setObjectName(obj_name)
        btn.setCheckable(True)
        btn.setChecked(checked)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFixedHeight(34)
        btn.setStyleSheet(f"""
            QPushButton#{obj_name} {{
                background-color: transparent;
                color: #475569;
                border: 1px solid transparent;
                border-radius: 6px;
                padding: 0 16px;
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton#{obj_name}:hover:!checked {{
                background-color: #E2E8F0;
                color: #1E293B;
            }}
            QPushButton#{obj_name}:checked {{
                background-color: #FFFFFF;
                color: #0E7471;
                border: 1px solid #CBD5E1;
            }}
        """)
        return btn

    def _make_filter_pill(self, obj_name: str, checked: bool = False) -> QPushButton:
        btn = QPushButton()
        btn.setObjectName(obj_name)
        btn.setCheckable(True)
        btn.setChecked(checked)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFixedHeight(32)
        btn.setStyleSheet(f"""
            QPushButton#{obj_name} {{
                background-color: #F8FAFC;
                color: #475569;
                border: 1px solid #CBD5E1;
                border-radius: 16px;
                padding: 0 12px;
                font-size: 11.5px;
                font-weight: 600;
            }}
            QPushButton#{obj_name}:hover:!checked {{
                background-color: #F1F5F9;
                border-color: #94A3B8;
                color: #0F172A;
            }}
            QPushButton#{obj_name}:checked {{
                background-color: #0E7471;
                color: #FFFFFF;
                border-color: #0E7471;
            }}
        """)
        return btn

    def _style_data_table(self, table: QTableWidget, obj_name: str, row_height: int = 42) -> None:
        table.setObjectName(obj_name)
        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.SingleSelection)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(row_height)
        table.setShowGrid(False)
        table.setItemDelegate(_ActivityTextDelegate(table))
        table.setStyleSheet(f"""
            QTableWidget#{obj_name} {{
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
                font-size: 12px;
                color: #1E293B;
                selection-background-color: #E6F4F1;
                selection-color: #0F172A;
                alternate-background-color: #F8FAFC;
            }}
            QTableWidget#{obj_name}::item {{
                padding: 0px;
                border-bottom: 1px solid #F1F5F9;
            }}
            QTableWidget#{obj_name}::item:selected {{
                background-color: #E6F4F1;
                color: #0F172A;
            }}
            QTableWidget#{obj_name} QHeaderView::section {{
                background-color: #F8FAFC;
                color: #334155;
                font-weight: 700;
                font-size: 11.5px;
                border: none;
                border-bottom: 2px solid #0E7471;
                border-right: 1px solid #E2E8F0;
                padding: 7px 10px;
            }}
        """)

    def _make_empty_state(self, btn_reset_slot=None) -> QFrame:
        box = QFrame()
        box.setObjectName("ActivityEmptyBox")
        box.setStyleSheet("""
            QFrame#ActivityEmptyBox {
                background-color: #FFFFFF;
                border: 1px dashed #CBD5E1;
                border-radius: 8px;
            }
            QFrame#ActivityEmptyBox QLabel {
                border: none;
                background: transparent;
            }
        """)
        lay = QVBoxLayout(box)
        lay.setAlignment(Qt.AlignCenter)
        lay.setSpacing(6)
        lay.setContentsMargins(24, 24, 24, 24)

        lbl_title = QLabel()
        lbl_title.setObjectName("empty_title")
        lbl_title.setAlignment(Qt.AlignCenter)
        lbl_title.setStyleSheet("font-size: 14px; font-weight: 700; color: #334155;")

        lbl_sub = QLabel()
        lbl_sub.setObjectName("empty_sub")
        lbl_sub.setAlignment(Qt.AlignCenter)
        lbl_sub.setWordWrap(True)
        lbl_sub.setStyleSheet("font-size: 12px; color: #64748B;")

        lay.addWidget(lbl_title)
        lay.addWidget(lbl_sub)

        if btn_reset_slot is not None:
            btn_reset = QPushButton()
            btn_reset.setObjectName("empty_reset_btn")
            btn_reset.setCursor(Qt.PointingHandCursor)
            btn_reset.setFixedHeight(32)
            btn_reset.setStyleSheet("""
                QPushButton#empty_reset_btn {
                    background-color: #FFFFFF;
                    color: #0E7471;
                    border: 1px solid #0E7471;
                    border-radius: 6px;
                    padding: 0 14px;
                    font-size: 12px;
                    font-weight: 700;
                    margin-top: 6px;
                }
                QPushButton#empty_reset_btn:hover { background-color: #F0FDFA; }
            """)
            btn_reset.clicked.connect(btn_reset_slot)
            lay.addWidget(btn_reset, 0, Qt.AlignCenter)

        return box

    # ------------------------------------------------------------------
    # Page 1: Bons & Products Master-Detail
    # ------------------------------------------------------------------
    def _build_bons_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        self.bons_splitter = QSplitter(Qt.Vertical)
        self.bons_splitter.setChildrenCollapsible(False)
        self.bons_splitter.setHandleWidth(6)

        # --- TOP PANE: Master Bons Card ---
        master_card = QFrame()
        master_card.setObjectName("ClientBonsCard")
        master_card.setStyleSheet("""
            QFrame#ClientBonsCard {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
            QFrame#ClientBonsCard QLabel { border: none; background: transparent; }
        """)
        m_lay = QVBoxLayout(master_card)
        m_lay.setContentsMargins(12, 10, 12, 10)
        m_lay.setSpacing(8)

        # Pane-scoped search + filter pills + type combo
        tb = QHBoxLayout()
        tb.setSpacing(8)

        self.bons_search = QLineEdit()
        self.bons_search.setObjectName("BonsSearchInput")
        self.bons_search.setClearButtonEnabled(True)
        self.bons_search.setFixedHeight(34)
        self.bons_search.setMinimumWidth(250)
        self.bons_search.setMaximumWidth(360)
        self.bons_search.setStyleSheet("""
            QLineEdit#BonsSearchInput {
                background-color: #F8FAFC;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 12px;
                color: #0F172A;
            }
            QLineEdit#BonsSearchInput:focus {
                background-color: #FFFFFF;
                border: 1.5px solid #0E7471;
            }
        """)
        self._bons_search_timer = QTimer(self)
        self._bons_search_timer.setSingleShot(True)
        self._bons_search_timer.setInterval(200)
        self._bons_search_timer.timeout.connect(self._apply_bons_filter)
        self.bons_search.textChanged.connect(self._bons_search_timer.start)
        self.bons_search.returnPressed.connect(self._apply_bons_filter)
        tb.addWidget(self.bons_search, 1)

        self._bon_filter_group = QButtonGroup(self)
        self._bon_filter_group.setExclusive(True)
        self._bon_filter_btns: Dict[str, QPushButton] = {}
        for idx, scope in enumerate(("ALL", "CURRENT", "PAST", "UNPAID", "CANCELLED")):
            btn = self._make_filter_pill("BonScopePill", checked=(scope == "ALL"))
            btn.setProperty("scope_key", scope)
            self._bon_filter_group.addButton(btn, idx)
            self._bon_filter_btns[scope] = btn
            tb.addWidget(btn)
        self._bon_filter_group.buttonClicked.connect(self._on_bon_scope_clicked)

        self.cbo_bon_type = QComboBox()
        self.cbo_bon_type.setObjectName("BonsTypeFilter")
        self.cbo_bon_type.setFixedHeight(32)
        self.cbo_bon_type.setMinimumWidth(135)
        self.cbo_bon_type.setStyleSheet("""
            QComboBox#BonsTypeFilter {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 2px 10px;
                font-size: 11.5px;
                font-weight: 600;
                color: #334155;
            }
            QComboBox#BonsTypeFilter:focus { border: 1.5px solid #0E7471; }
        """)
        for code in ("ALL", "BON_C", "BON_CREDIT", "BON_LIVRAISON", "BON_VERSEMENT", "INVOICE_WHOLESALE", "INVOICE_POS"):
            self.cbo_bon_type.addItem("", code)
        self.cbo_bon_type.currentIndexChanged.connect(self._apply_bons_filter)
        tb.addWidget(self.cbo_bon_type)

        m_lay.addLayout(tb)

        # Master table / empty stack
        self.bons_stack = QStackedWidget()
        self.bons_table = QTableWidget(0, 9)
        self._style_data_table(self.bons_table, "ClientBonsTable", row_height=42)
        badge_del = _ActivityBadgeDelegate(self.bons_table)
        self.bons_table.setItemDelegateForColumn(2, badge_del)
        self.bons_table.setItemDelegateForColumn(7, badge_del)
        self.bons_table.setItemDelegateForColumn(8, badge_del)

        bh = self.bons_table.horizontalHeader()
        bh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        bh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        bh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        bh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        bh.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        bh.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        bh.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        bh.setSectionResizeMode(7, QHeaderView.Stretch)
        bh.setSectionResizeMode(8, QHeaderView.ResizeToContents)
        self.bons_table.itemSelectionChanged.connect(self._on_bon_selected)
        self.bons_table.cellDoubleClicked.connect(self._on_bon_double_clicked)

        self.bons_empty = self._make_empty_state(self._reset_bons_filters)
        self.bons_stack.addWidget(self.bons_table)
        self.bons_stack.addWidget(self.bons_empty)
        m_lay.addWidget(self.bons_stack, 1)

        self.lbl_bons_footer = QLabel()
        self.lbl_bons_footer.setStyleSheet("font-size: 11.5px; color: #64748B; font-weight: 600;")
        m_lay.addWidget(self.lbl_bons_footer)

        # --- BOTTOM PANE: Selected Bon Inspector Card (Products + Bon Payments) ---
        self.detail_card = QFrame()
        self.detail_card.setObjectName("ClientBonDetailCard")
        self.detail_card.setStyleSheet("""
            QFrame#ClientBonDetailCard {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
            QFrame#ClientBonDetailCard QLabel { border: none; background: transparent; }
        """)
        d_lay = QVBoxLayout(self.detail_card)
        d_lay.setContentsMargins(12, 10, 12, 10)
        d_lay.setSpacing(8)

        # Inspector Header Strip
        det_top = QHBoxLayout()
        det_top.setSpacing(10)

        self.lbl_det_title = QLabel()
        self.lbl_det_title.setStyleSheet("font-size: 13.5px; font-weight: 800; color: #0F172A;")
        det_top.addWidget(self.lbl_det_title)

        self.lbl_det_meta = QLabel()
        self.lbl_det_meta.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #64748B;")
        det_top.addWidget(self.lbl_det_meta, 1)

        self.lbl_det_progress = QLabel()
        self.lbl_det_progress.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #0E7471;")
        det_top.addWidget(self.lbl_det_progress)

        self.bar_det_progress = QProgressBar()
        self.bar_det_progress.setObjectName("BonPayProgressBar")
        self.bar_det_progress.setRange(0, 100)
        self.bar_det_progress.setTextVisible(False)
        self.bar_det_progress.setFixedSize(110, 8)
        self.bar_det_progress.setStyleSheet("""
            QProgressBar#BonPayProgressBar {
                background-color: #E2E8F0;
                border: none;
                border-radius: 4px;
            }
            QProgressBar#BonPayProgressBar::chunk {
                background-color: #0E7471;
                border-radius: 4px;
            }
        """)
        det_top.addWidget(self.bar_det_progress)
        d_lay.addLayout(det_top)

        # Horizontal splitter inside inspector: Products (64%) | Bon Payments (36%)
        self.detail_splitter = QSplitter(Qt.Horizontal)
        self.detail_splitter.setChildrenCollapsible(False)
        self.detail_splitter.setHandleWidth(6)

        # Left/Start: Products inside the selected Bon
        prod_wrap = QWidget()
        p_lay = QVBoxLayout(prod_wrap)
        p_lay.setContentsMargins(0, 0, 0, 0)
        p_lay.setSpacing(4)

        self.lbl_det_products = QLabel()
        self.lbl_det_products.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        p_lay.addWidget(self.lbl_det_products)

        self.products_stack = QStackedWidget()
        self.products_table = QTableWidget(0, 5)
        self._style_data_table(self.products_table, "ClientBonProductsTable", row_height=38)
        ph = self.products_table.horizontalHeader()
        ph.setSectionResizeMode(0, QHeaderView.Stretch)
        ph.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        ph.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        ph.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        ph.setSectionResizeMode(4, QHeaderView.ResizeToContents)

        self.lbl_products_empty = QLabel()
        self.lbl_products_empty.setAlignment(Qt.AlignCenter)
        self.lbl_products_empty.setStyleSheet(
            "font-size: 12px; color: #94A3B8; background-color: #F8FAFC; border: 1px dashed #CBD5E1; border-radius: 6px; padding: 16px;"
        )
        self.products_stack.addWidget(self.products_table)
        self.products_stack.addWidget(self.lbl_products_empty)
        p_lay.addWidget(self.products_stack, 1)

        # Right/End: Payments linked to the selected Bon
        bpay_wrap = QWidget()
        bp_lay = QVBoxLayout(bpay_wrap)
        bp_lay.setContentsMargins(0, 0, 0, 0)
        bp_lay.setSpacing(4)

        self.lbl_det_payments = QLabel()
        self.lbl_det_payments.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        bp_lay.addWidget(self.lbl_det_payments)

        self.bon_pay_stack = QStackedWidget()
        self.bon_pay_table = QTableWidget(0, 4)
        self._style_data_table(self.bon_pay_table, "ClientBonPaymentsTable", row_height=38)
        self.bon_pay_table.setItemDelegateForColumn(3, _ActivityBadgeDelegate(self.bon_pay_table))
        bph = self.bon_pay_table.horizontalHeader()
        bph.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        bph.setSectionResizeMode(1, QHeaderView.Stretch)
        bph.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        bph.setSectionResizeMode(3, QHeaderView.ResizeToContents)

        self.lbl_bon_pay_empty = QLabel()
        self.lbl_bon_pay_empty.setAlignment(Qt.AlignCenter)
        self.lbl_bon_pay_empty.setStyleSheet(
            "font-size: 12px; color: #94A3B8; background-color: #F8FAFC; border: 1px dashed #CBD5E1; border-radius: 6px; padding: 16px;"
        )
        self.bon_pay_stack.addWidget(self.bon_pay_table)
        self.bon_pay_stack.addWidget(self.lbl_bon_pay_empty)
        bp_lay.addWidget(self.bon_pay_stack, 1)

        self.detail_splitter.addWidget(prod_wrap)
        self.detail_splitter.addWidget(bpay_wrap)
        self.detail_splitter.setStretchFactor(0, 64)
        self.detail_splitter.setStretchFactor(1, 36)
        self.detail_splitter.setSizes([760, 420])
        d_lay.addWidget(self.detail_splitter, 1)

        self.bons_splitter.addWidget(master_card)
        self.bons_splitter.addWidget(self.detail_card)
        self.bons_splitter.setStretchFactor(0, 56)
        self.bons_splitter.setStretchFactor(1, 44)
        self.bons_splitter.setSizes([340, 260])

        lay.addWidget(self.bons_splitter, 1)
        return page

    # ------------------------------------------------------------------
    # Page 2: Complete Payments History & Statuses
    # ------------------------------------------------------------------
    def _build_payments_page(self) -> QWidget:
        card = QFrame()
        card.setObjectName("ClientAllPaymentsCard")
        card.setStyleSheet("""
            QFrame#ClientAllPaymentsCard {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
            QFrame#ClientAllPaymentsCard QLabel { border: none; background: transparent; }
        """)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)

        tb = QHBoxLayout()
        tb.setSpacing(8)

        self.pay_search = QLineEdit()
        self.pay_search.setObjectName("PaymentsSearchInput")
        self.pay_search.setClearButtonEnabled(True)
        self.pay_search.setFixedHeight(34)
        self.pay_search.setMinimumWidth(250)
        self.pay_search.setMaximumWidth(360)
        self.pay_search.setStyleSheet("""
            QLineEdit#PaymentsSearchInput {
                background-color: #F8FAFC;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 12px;
                color: #0F172A;
            }
            QLineEdit#PaymentsSearchInput:focus {
                background-color: #FFFFFF;
                border: 1.5px solid #0E7471;
            }
        """)
        self._pay_search_timer = QTimer(self)
        self._pay_search_timer.setSingleShot(True)
        self._pay_search_timer.setInterval(200)
        self._pay_search_timer.timeout.connect(self._apply_payments_filter)
        self.pay_search.textChanged.connect(self._pay_search_timer.start)
        self.pay_search.returnPressed.connect(self._apply_payments_filter)
        tb.addWidget(self.pay_search, 1)

        self._pay_filter_group = QButtonGroup(self)
        self._pay_filter_group.setExclusive(True)
        self._pay_filter_btns: Dict[str, QPushButton] = {}
        for idx, status in enumerate(("ALL", "PAID", "PARTIAL", "WALLET", "CANCELLED")):
            btn = self._make_filter_pill("PayStatusPill", checked=(status == "ALL"))
            btn.setProperty("status_key", status)
            self._pay_filter_group.addButton(btn, idx)
            self._pay_filter_btns[status] = btn
            tb.addWidget(btn)
        self._pay_filter_group.buttonClicked.connect(self._on_pay_status_clicked)

        self.cbo_pay_method = QComboBox()
        self.cbo_pay_method.setObjectName("PaymentsMethodFilter")
        self.cbo_pay_method.setFixedHeight(32)
        self.cbo_pay_method.setMinimumWidth(135)
        self.cbo_pay_method.setStyleSheet("""
            QComboBox#PaymentsMethodFilter {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 2px 10px;
                font-size: 11.5px;
                font-weight: 600;
                color: #334155;
            }
            QComboBox#PaymentsMethodFilter:focus { border: 1.5px solid #0E7471; }
        """)
        self.cbo_pay_method.addItem("", "ALL")
        self.cbo_pay_method.currentIndexChanged.connect(self._apply_payments_filter)
        tb.addWidget(self.cbo_pay_method)

        lay.addLayout(tb)

        self.payments_stack = QStackedWidget()
        self.payments_table = QTableWidget(0, 7)
        self._style_data_table(self.payments_table, "ClientAllPaymentsTable", row_height=42)
        self.payments_table.setItemDelegateForColumn(5, _ActivityBadgeDelegate(self.payments_table))
        pah = self.payments_table.horizontalHeader()
        pah.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        pah.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        pah.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        pah.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        pah.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        pah.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        pah.setSectionResizeMode(6, QHeaderView.Stretch)
        self.payments_table.cellDoubleClicked.connect(self._on_payment_double_clicked)

        self.payments_empty = self._make_empty_state(self._reset_payments_filters)
        self.payments_stack.addWidget(self.payments_table)
        self.payments_stack.addWidget(self.payments_empty)
        lay.addWidget(self.payments_stack, 1)

        self.lbl_payments_footer = QLabel()
        self.lbl_payments_footer.setStyleSheet("font-size: 11.5px; color: #64748B; font-weight: 600;")
        lay.addWidget(self.lbl_payments_footer)

        return card

    # ------------------------------------------------------------------
    # Shortcuts & Localization
    # ------------------------------------------------------------------
    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._focus_active_search)
        QShortcut(QKeySequence("F5"), self, activated=self.refresh_data)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self.refresh_data)
        QShortcut(QKeySequence("Escape"), self, activated=self._clear_active_search)

    def _focus_active_search(self) -> None:
        if self.section_stack.currentIndex() == 0:
            self.bons_search.setFocus()
            self.bons_search.selectAll()
        else:
            self.pay_search.setFocus()
            self.pay_search.selectAll()

    def _clear_active_search(self) -> None:
        if self.bons_search.hasFocus() and self.bons_search.text():
            self.bons_search.clear()
        elif self.pay_search.hasFocus() and self.pay_search.text():
            self.pay_search.clear()

    def retranslate_ui(self) -> None:
        rtl = is_rtl()
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
        start_align = (Qt.AlignRight if rtl else Qt.AlignLeft) | Qt.AlignAbsolute | Qt.AlignVCenter

        if self.cbo_client.lineEdit():
            self.cbo_client.lineEdit().setPlaceholderText(tr("clients.activity.client_placeholder"))
        self.lbl_client_meta.setAlignment(start_align)
        self.btn_refresh.setText(tr("clients.activity.btn_refresh"))

        # KPI card titles & alignment
        kpi_titles = (
            (self.card_active, tr("clients.activity.kpi_active_bons")),
            (self.card_billed, tr("clients.activity.kpi_total_billed")),
            (self.card_paid, tr("clients.activity.kpi_total_paid")),
            (self.card_remaining, tr("clients.activity.kpi_remaining")),
        )
        for card, title in kpi_titles:
            t_lbl = card.findChild(QLabel, "kpi_title")
            v_lbl = card.findChild(QLabel, "kpi_val")
            s_lbl = card.findChild(QLabel, "kpi_sub")
            if t_lbl:
                t_lbl.setText(title)
                t_lbl.setAlignment(start_align)
            if v_lbl:
                v_lbl.setAlignment(start_align)
            if s_lbl:
                s_lbl.setAlignment(start_align)

        # Search placeholders
        self.bons_search.setPlaceholderText(tr("clients.activity.search_bons_placeholder"))
        self.pay_search.setPlaceholderText(tr("clients.activity.search_payments_placeholder"))

        # Type filter dropdown labels
        self.cbo_bon_type.blockSignals(True)
        for i in range(self.cbo_bon_type.count()):
            code = self.cbo_bon_type.itemData(i)
            if code == "ALL":
                self.cbo_bon_type.setItemText(i, tr("clients.activity.type_all"))
            else:
                self.cbo_bon_type.setItemText(i, tr(f"clients.activity.bon_types.{code}"))
        self.cbo_bon_type.blockSignals(False)

        # Table headers
        self.bons_table.setHorizontalHeaderLabels([
            tr("clients.activity.bons_headers.bon_no"),
            tr("clients.activity.bons_headers.date"),
            tr("clients.activity.bons_headers.type"),
            tr("clients.activity.bons_headers.items"),
            tr("clients.activity.bons_headers.total"),
            tr("clients.activity.bons_headers.paid"),
            tr("clients.activity.bons_headers.remaining"),
            tr("clients.activity.bons_headers.bon_status"),
            tr("clients.activity.bons_headers.pay_status"),
        ])
        self.products_table.setHorizontalHeaderLabels([
            tr("clients.activity.products_headers.product"),
            tr("clients.activity.products_headers.ref_color"),
            tr("clients.activity.products_headers.qty"),
            tr("clients.activity.products_headers.unit_price"),
            tr("clients.activity.products_headers.line_total"),
        ])
        self.bon_pay_table.setHorizontalHeaderLabels([
            tr("clients.activity.bon_pay_headers.date"),
            tr("clients.activity.bon_pay_headers.method"),
            tr("clients.activity.bon_pay_headers.amount"),
            tr("clients.activity.bon_pay_headers.status"),
        ])
        self.payments_table.setHorizontalHeaderLabels([
            tr("clients.activity.all_pay_headers.date"),
            tr("clients.activity.all_pay_headers.bon_ref"),
            tr("clients.activity.all_pay_headers.source"),
            tr("clients.activity.all_pay_headers.method"),
            tr("clients.activity.all_pay_headers.amount"),
            tr("clients.activity.all_pay_headers.status"),
            tr("clients.activity.all_pay_headers.notes"),
        ])

        for box in (self.bons_empty, self.payments_empty):
            btn = box.findChild(QPushButton, "empty_reset_btn")
            if btn:
                btn.setText(tr("clients.activity.btn_reset_filters"))

        self.lbl_products_empty.setText(tr("clients.activity.empty_bon_products"))
        self.lbl_bon_pay_empty.setText(tr("clients.activity.empty_bon_payments"))

        if self._initialized:
            self._update_client_meta()
            self._update_kpi_cards()
            self._update_section_and_filter_counts()
            self._populate_method_filter()
            self._apply_bons_filter()
            self._apply_payments_filter()
        else:
            self._update_section_and_filter_counts()
            self._clear_view()

    # ------------------------------------------------------------------
    # Data Loading & Client Sync
    # ------------------------------------------------------------------
    def _load_clients_combo(self) -> None:
        self.cbo_client.blockSignals(True)
        self.cbo_client.clear()
        clients: List[Dict[str, Any]] = []
        if self.client_manager and hasattr(self.client_manager, "get_all_clients"):
            try:
                clients = self.client_manager.get_all_clients() or []
            except Exception as err:
                logger.debug(f"Could not load clients combo in ClientActivityWorkspace: {err}")

        sel_idx = -1
        for idx, c in enumerate(clients):
            cid = int(c.get("Client_ID") or 0)
            cname = str(c.get("Client_Name") or f"#{cid}").strip()
            phone = str(c.get("Phone") or "").strip()
            code = str(c.get("Client_Code") or "").strip()
            suffix = " • ".join(p for p in (code, phone) if p)
            label = f"{cname} ({suffix})" if suffix else cname
            self.cbo_client.addItem(label, cid)
            if self.client_id is not None and cid == self.client_id:
                sel_idx = idx

        completer = QCompleter(self.cbo_client.model(), self.cbo_client)
        completer.setFilterMode(Qt.MatchContains)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.cbo_client.setCompleter(completer)

        if sel_idx >= 0:
            self.cbo_client.setCurrentIndex(sel_idx)
            if self.cbo_client.lineEdit():
                self.cbo_client.lineEdit().setCursorPosition(0)
        else:
            self.cbo_client.setCurrentIndex(-1)
        self.cbo_client.blockSignals(False)

    def _on_client_combo_changed(self, idx: int) -> None:
        cid = self.cbo_client.itemData(idx)
        if cid is None:
            return
        self.client_id = int(cid)
        self._selected_bon_key = None
        self.refresh_data()

    def _clear_view(self) -> None:
        self._payload = {}
        self._all_bons = []
        self._filtered_bons = []
        self._all_payments = []
        self._filtered_payments = []
        self._selected_bon_key = None

        self.lbl_client_meta.setText(tr("clients.activity.meta_empty"))
        cur = tr("clients.tab.currency")
        self._set_kpi(self.card_active, "0", "")
        self._set_kpi(self.card_billed, _fmt_money_rtl_safe(0.0, cur), "")
        self._set_kpi(self.card_paid, _fmt_money_rtl_safe(0.0, cur), "")
        self._set_kpi(self.card_remaining, _fmt_money_rtl_safe(0.0, cur), "")
        self._update_section_and_filter_counts()

        self.bons_table.setRowCount(0)
        self._show_empty(self.bons_empty, tr("clients.activity.empty_no_client_title"), tr("clients.activity.empty_no_client_sub"), show_reset=False)
        self.bons_stack.setCurrentWidget(self.bons_empty)
        self.lbl_bons_footer.setText("")

        self.payments_table.setRowCount(0)
        self._show_empty(self.payments_empty, tr("clients.activity.empty_no_client_title"), tr("clients.activity.empty_no_client_sub"), show_reset=False)
        self.payments_stack.setCurrentWidget(self.payments_empty)
        self.lbl_payments_footer.setText("")

        self._render_bon_detail(None)

    def _set_kpi(self, card: QFrame, val: str, sub: str, val_color: Optional[str] = None) -> None:
        v_lbl = card.findChild(QLabel, "kpi_val")
        s_lbl = card.findChild(QLabel, "kpi_sub")
        if v_lbl:
            v_lbl.setText(val)
            if val_color:
                v_lbl.setStyleSheet(f"font-size: 17px; font-weight: 800; color: {val_color};")
        if s_lbl:
            s_lbl.setText(sub)

    def _update_client_meta(self) -> None:
        c = self._payload.get("client") or {}
        if not c:
            self.lbl_client_meta.setText(tr("clients.activity.meta_empty"))
            return
        cur = tr("clients.tab.currency")
        parts = []
        if c.get("Phone"):
            parts.append(tr("clients.activity.meta_phone", val=c["Phone"]))
        if c.get("City"):
            parts.append(tr("clients.activity.meta_city", val=c["City"]))
        tier = c.get("Price_Tier") or "Prix_1"
        parts.append(tr("clients.activity.meta_tier", val=tier))
        limit_val = float(c.get("Credit_Limit") or 0.0)
        limit_str = _fmt_money_rtl_safe(limit_val, cur) if limit_val > 0 else tr("clients.tab.unlimited")
        parts.append(tr("clients.activity.meta_limit", val=limit_str))
        self.lbl_client_meta.setText("  |  ".join(parts))

    def _update_kpi_cards(self) -> None:
        s = self._payload.get("summary") or {}
        cur = tr("clients.tab.currency")

        active_n = int(s.get("active_bons_count") or 0)
        past_n = int(s.get("past_bons_count") or 0)
        total_n = int(s.get("total_bons") or 0)
        self._set_kpi(
            self.card_active,
            str(active_n),
            tr("clients.activity.kpi_active_sub", total=total_n, past=past_n),
            "#0F766E" if active_n > 0 else "#475569",
        )

        billed = float(s.get("total_billed") or 0.0)
        lines_n = int(s.get("total_products_lines") or 0)
        units_n = _fmt_qty(float(s.get("total_units") or 0.0))
        self._set_kpi(
            self.card_billed,
            _fmt_money_rtl_safe(billed, cur),
            tr("clients.activity.kpi_billed_sub", lines=lines_n, units=units_n),
        )

        paid = float(s.get("total_paid") or 0.0)
        pay_cnt = int(s.get("payments_count") or 0)
        self._set_kpi(
            self.card_paid,
            _fmt_money_rtl_safe(paid, cur),
            tr("clients.activity.kpi_paid_sub", count=pay_cnt),
        )

        rem = float(s.get("total_remaining") or 0.0)
        wallet_bal = float(s.get("wallet_balance") or 0.0)
        unpaid_n = int(s.get("unpaid_bons_count") or 0)
        if wallet_bal > 0.01:
            rem_sub = tr("clients.activity.kpi_remaining_sub_wallet", wallet=_fmt_money_rtl_safe(wallet_bal, cur))
        elif unpaid_n > 0:
            rem_sub = tr("clients.activity.kpi_remaining_sub_unpaid", count=unpaid_n)
        else:
            rem_sub = tr("clients.activity.kpi_remaining_sub_settled")
        rem_color = "#DC2626" if rem > 0.01 else "#16A34A"
        self._set_kpi(self.card_remaining, _fmt_money_rtl_safe(rem, cur), rem_sub, rem_color)

    def _update_section_and_filter_counts(self) -> None:
        self.btn_seg_bons.setText(tr("clients.activity.seg_bons", count=len(self._all_bons)).replace("&", "&&"))
        self.btn_seg_payments.setText(tr("clients.activity.seg_payments", count=len(self._all_payments)).replace("&", "&&"))

        cnt_all = len(self._all_bons)
        cnt_cur = sum(1 for b in self._all_bons if b.get("is_current"))
        cnt_past = sum(1 for b in self._all_bons if not b.get("is_current") and not b.get("is_cancelled"))
        cnt_unpaid = sum(1 for b in self._all_bons if not b.get("is_cancelled") and float(b.get("remaining_amount") or 0) > 0.01)
        cnt_canc = sum(1 for b in self._all_bons if b.get("is_cancelled"))

        self._bon_filter_btns["ALL"].setText(tr("clients.activity.filter_all", count=cnt_all))
        self._bon_filter_btns["CURRENT"].setText(tr("clients.activity.filter_current", count=cnt_cur))
        self._bon_filter_btns["PAST"].setText(tr("clients.activity.filter_past", count=cnt_past))
        self._bon_filter_btns["UNPAID"].setText(tr("clients.activity.filter_unpaid", count=cnt_unpaid))
        self._bon_filter_btns["CANCELLED"].setText(tr("clients.activity.filter_cancelled", count=cnt_canc))

        p_all = len(self._all_payments)
        p_paid = sum(1 for p in self._all_payments if p.get("status") == "PAID")
        p_part = sum(1 for p in self._all_payments if p.get("status") == "PARTIAL")
        p_wlt = sum(1 for p in self._all_payments if p.get("status") == "WALLET_CREDIT")
        p_canc = sum(1 for p in self._all_payments if p.get("status") in ("CANCELLED", "REFUND"))

        self._pay_filter_btns["ALL"].setText(tr("clients.activity.pay_filter_all", count=p_all))
        self._pay_filter_btns["PAID"].setText(tr("clients.activity.pay_filter_paid", count=p_paid))
        self._pay_filter_btns["PARTIAL"].setText(tr("clients.activity.pay_filter_partial", count=p_part))
        self._pay_filter_btns["WALLET"].setText(tr("clients.activity.pay_filter_wallet", count=p_wlt))
        self._pay_filter_btns["CANCELLED"].setText(tr("clients.activity.pay_filter_cancelled", count=p_canc))

    def _populate_method_filter(self) -> None:
        current = self.cbo_pay_method.currentData() or "ALL"
        methods = sorted({str(p.get("payment_method") or "").strip() for p in self._all_payments if p.get("payment_method")})
        self.cbo_pay_method.blockSignals(True)
        self.cbo_pay_method.clear()
        self.cbo_pay_method.addItem(tr("clients.activity.method_all"), "ALL")
        for m in methods:
            self.cbo_pay_method.addItem(m, m)
        idx = self.cbo_pay_method.findData(current)
        self.cbo_pay_method.setCurrentIndex(idx if idx >= 0 else 0)
        self.cbo_pay_method.blockSignals(False)

    # ------------------------------------------------------------------
    # Filtering & Rendering: Bons & Products
    # ------------------------------------------------------------------
    def _on_section_switched(self, idx: int) -> None:
        self.section_stack.setCurrentIndex(idx)

    def _on_bon_scope_clicked(self, btn: QPushButton) -> None:
        self._bon_scope_filter = str(btn.property("scope_key") or "ALL")
        self._apply_bons_filter()

    def _reset_bons_filters(self) -> None:
        self.bons_search.clear()
        self._bon_scope_filter = "ALL"
        self._bon_filter_btns["ALL"].setChecked(True)
        self.cbo_bon_type.setCurrentIndex(0)
        self._apply_bons_filter()

    def _bon_status_code_and_label(self, b: Dict[str, Any]) -> tuple:
        if b.get("is_cancelled"):
            return "CANCELLED", tr("clients.activity.wf_status.CANCELLED")
        wf = str(b.get("workflow_status") or "COMPLETED").upper()
        if wf == "COMPLETED" and float(b.get("remaining_amount") or 0.0) > 0.01:
            return "COMPLETED_OPEN", tr("clients.activity.wf_status.COMPLETED_OPEN")
        known = {
            "CONFIRMED_PENDING_PAYMENT",
            "PAID_PENDING_DISPATCH",
            "APPROVED_CREDIT_PENDING_DISPATCH",
            "APPROVED_LIVRAISON_PENDING_DISPATCH",
            "PARTIALLY_DISPATCHED",
            "DISPATCHED_PENDING_COD",
            "PARTIAL_PAYMENT",
            "COMPLETED",
        }
        code = wf if wf in known else ("COMPLETED" if not b.get("is_current") else "CONFIRMED_PENDING_PAYMENT")
        return code, tr(f"clients.activity.wf_status.{code}")

    def _apply_bons_filter(self) -> None:
        if self.client_id is None:
            return
        q = self.bons_search.text().strip().lower()
        scope = self._bon_scope_filter
        sel_type = self.cbo_bon_type.currentData() or "ALL"

        filtered: List[Dict[str, Any]] = []
        for b in self._all_bons:
            if scope == "CURRENT" and not b.get("is_current"):
                continue
            if scope == "PAST" and (b.get("is_current") or b.get("is_cancelled")):
                continue
            if scope == "UNPAID" and (b.get("is_cancelled") or float(b.get("remaining_amount") or 0.0) <= 0.01):
                continue
            if scope == "CANCELLED" and not b.get("is_cancelled"):
                continue
            if sel_type != "ALL" and b.get("bond_type") != sel_type:
                continue

            if q:
                # Search across bon number, invoice number, delivery address, AND every product inside the bon
                fields = [
                    b.get("bon_number") or "",
                    b.get("invoice_no") or "",
                    b.get("delivery_address") or "",
                    b.get("bond_type") or "",
                ]
                for p in b.get("products") or []:
                    fields.extend([
                        p.get("product_name") or "",
                        p.get("brand_mark") or "",
                        p.get("color_finish") or "",
                        p.get("barcode") or "",
                        p.get("primary_ref") or "",
                        p.get("serials") or "",
                    ])
                if q not in " ".join(str(x) for x in fields).lower():
                    continue

            filtered.append(b)

        self._filtered_bons = filtered
        self._render_bons_table()

    def _render_bons_table(self) -> None:
        cur = tr("clients.tab.currency")
        self.bons_table.setRowCount(0)

        if not self._filtered_bons:
            has_any = bool(self._all_bons)
            self._show_empty(
                self.bons_empty,
                tr("clients.activity.empty_bons_title") if has_any else tr("clients.activity.empty_no_bons_yet"),
                tr("clients.activity.empty_bons_sub") if has_any else "",
                show_reset=has_any,
            )
            self.bons_stack.setCurrentWidget(self.bons_empty)
            self.lbl_bons_footer.setText(
                tr("clients.activity.footer_bons", shown=0, total=len(self._all_bons), amount=_fmt_money_rtl_safe(0.0, cur))
            )
            self._render_bon_detail(None)
            return

        self.bons_stack.setCurrentWidget(self.bons_table)
        select_row = 0

        for row_idx, b in enumerate(self._filtered_bons):
            self.bons_table.insertRow(row_idx)
            if self._selected_bon_key and b["bon_key"] == self._selected_bon_key:
                select_row = row_idx

            # 0. Bon Number
            it_no = QTableWidgetItem(b["bon_number"])
            it_no.setData(Qt.UserRole, b["bon_key"])
            it_no.setTextAlignment(Qt.AlignCenter)
            it_no.setFont(QFont("Segoe UI", 9, QFont.Bold))
            it_no.setForeground(QColor("#64748B" if b["is_cancelled"] else "#0E7471"))
            self.bons_table.setItem(row_idx, 0, it_no)

            # 1. Date
            it_dt = QTableWidgetItem(b.get("bon_date") or "-")
            it_dt.setTextAlignment(Qt.AlignCenter)
            self.bons_table.setItem(row_idx, 1, it_dt)

            # 2. Type badge
            btype = b.get("bond_type") or "INVOICE_POS"
            type_label = tr(f"clients.activity.bon_types.{btype}")
            it_type = QTableWidgetItem(type_label)
            it_type.setData(Qt.UserRole + 1, btype)
            self.bons_table.setItem(row_idx, 2, it_type)

            # 3. Products summary
            prods = b.get("products") or []
            if prods:
                tot_q = sum(float(p.get("qty_ordered") or 0.0) for p in prods)
                prod_txt = tr("clients.activity.items_count", lines=len(prods), qty=_fmt_qty(tot_q))
            else:
                prod_txt = tr("clients.activity.items_none")
            it_prod = QTableWidgetItem(prod_txt)
            it_prod.setTextAlignment(Qt.AlignCenter)
            it_prod.setForeground(QColor("#334155" if prods else "#94A3B8"))
            self.bons_table.setItem(row_idx, 3, it_prod)

            # 4. Total TTC
            it_tot = QTableWidgetItem(_fmt_money_rtl_safe(b["total_ttc"], cur))
            it_tot.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_tot.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.bons_table.setItem(row_idx, 4, it_tot)

            # 5. Paid
            it_paid = QTableWidgetItem(_fmt_money_rtl_safe(b["total_paid"], cur))
            it_paid.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_paid.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
            it_paid.setForeground(QColor("#16A34A" if b["total_paid"] > 0.01 else "#94A3B8"))
            self.bons_table.setItem(row_idx, 5, it_paid)

            # 6. Remaining
            rem = float(b["remaining_amount"] or 0.0)
            it_rem = QTableWidgetItem(_fmt_money_rtl_safe(rem, cur))
            it_rem.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_rem.setFont(QFont("Segoe UI", 9, QFont.Bold))
            it_rem.setForeground(QColor("#DC2626" if rem > 0.01 else "#64748B"))
            self.bons_table.setItem(row_idx, 6, it_rem)

            # 7. Bon workflow status (Current vs Past vs Cancelled)
            wf_code, wf_label = self._bon_status_code_and_label(b)
            it_wf = QTableWidgetItem(wf_label)
            it_wf.setData(Qt.UserRole + 1, wf_code)
            self.bons_table.setItem(row_idx, 7, it_wf)

            # 8. Payment status
            pst = b.get("payment_state") or "UNPAID"
            it_pst = QTableWidgetItem(tr(f"clients.activity.pay_status.{pst}"))
            it_pst.setData(Qt.UserRole + 1, pst)
            self.bons_table.setItem(row_idx, 8, it_pst)

        shown_total = sum(b["total_ttc"] for b in self._filtered_bons if not b["is_cancelled"])
        self.lbl_bons_footer.setText(
            tr(
                "clients.activity.footer_bons",
                shown=len(self._filtered_bons),
                total=len(self._all_bons),
                amount=_fmt_money_rtl_safe(shown_total, cur),
            )
        )

        self.bons_table.selectRow(select_row)
        self._render_bon_detail(self._filtered_bons[select_row])

    def _on_bon_selected(self) -> None:
        row = self.bons_table.currentRow()
        if 0 <= row < len(self._filtered_bons):
            bon = self._filtered_bons[row]
            self._selected_bon_key = bon["bon_key"]
            self._render_bon_detail(bon)
        else:
            self._render_bon_detail(None)

    def _on_bon_double_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._filtered_bons):
            bon = self._filtered_bons[row]
            oid = int(bon.get("order_id") or bon.get("Order_ID") or 0)
            if oid <= 0:
                return
            from ui.widgets.versement.bon_unified_detail_dialog import BonUnifiedDetailDialog

            payload = {
                "Order_ID": oid,
                "Order_Number": bon.get("bon_number") or bon.get("Order_Number"),
                "Client_ID": bon.get("client_id") or bon.get("Client_ID") or self._active_client_id,
                "Client_Name": (self._client_info or {}).get("Client_Name") or "",
                "Total_Amount_TTC": bon.get("total_ttc") or 0.0,
                "Amount_Paid_So_Far": bon.get("total_paid") or 0.0,
            }
            dlg = BonUnifiedDetailDialog(
                data_manager=self.data_manager,
                bon_data=payload,
                current_user=getattr(self.data_manager, "current_user", None) or {},
                read_only=True,
                initial_tab=2,
                parent=self,
            )
            dlg.exec()

    def _render_bon_detail(self, bon: Optional[Dict[str, Any]]) -> None:
        cur = tr("clients.tab.currency")
        if not bon:
            self.lbl_det_title.setText(tr("clients.activity.detail_title_none"))
            self.lbl_det_meta.setText("")
            self.lbl_det_progress.setText("")
            self.bar_det_progress.setValue(0)
            self.bar_det_progress.setVisible(False)
            self.lbl_det_products.setText(tr("clients.activity.detail_products_title", count=0))
            self.lbl_det_payments.setText(tr("clients.activity.detail_payments_title", count=0))
            self.products_table.setRowCount(0)
            self.products_stack.setCurrentWidget(self.lbl_products_empty)
            self.bon_pay_table.setRowCount(0)
            self.bon_pay_stack.setCurrentWidget(self.lbl_bon_pay_empty)
            return

        self.lbl_det_title.setText(tr("clients.activity.detail_bon_header", bon_no=bon["bon_number"]))
        meta_parts = []
        btype = bon.get("bond_type") or "INVOICE_POS"
        meta_parts.append(tr(f"clients.activity.bon_types.{btype}"))
        if bon.get("invoice_no") and bon["invoice_no"] != bon["bon_number"]:
            meta_parts.append(tr("clients.activity.detail_invoice_ref", inv=bon["invoice_no"]))
        if bon.get("delivery_address"):
            meta_parts.append(tr("clients.activity.detail_delivery", addr=bon["delivery_address"]))
        if bon.get("is_cancelled") and bon.get("cancellation_reason"):
            meta_parts.append(tr("clients.activity.detail_cancel_reason", reason=bon["cancellation_reason"]))
        self.lbl_det_meta.setText("  •  ".join(meta_parts))

        tot = float(bon.get("total_ttc") or 0.0)
        paid = float(bon.get("total_paid") or 0.0)
        pct = 0 if tot <= 0.01 else min(100, int(round((paid / tot) * 100)))
        self.bar_det_progress.setVisible(not bon.get("is_cancelled"))
        self.bar_det_progress.setValue(pct)
        self.lbl_det_progress.setText(
            tr(
                "clients.activity.detail_progress",
                pct=pct,
                paid=_fmt_money_rtl_safe(paid, cur),
                total=_fmt_money_rtl_safe(tot, cur),
            )
            if not bon.get("is_cancelled")
            else tr("clients.activity.wf_status.CANCELLED")
        )

        # Render Products Table
        prods = bon.get("products") or []
        self.lbl_det_products.setText(tr("clients.activity.detail_products_title", count=len(prods)))
        self.products_table.setRowCount(0)
        if not prods:
            self.products_stack.setCurrentWidget(self.lbl_products_empty)
        else:
            self.products_stack.setCurrentWidget(self.products_table)
            for idx, p in enumerate(prods):
                self.products_table.insertRow(idx)
                name = str(p.get("product_name") or "")
                brand = str(p.get("brand_mark") or "").strip()
                if brand and brand.lower() not in name.lower():
                    name = f"{brand} — {name}"
                it_name = QTableWidgetItem(name)
                it_name.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
                self.products_table.setItem(idx, 0, it_name)

                ref_bits = [
                    x
                    for x in (
                        p.get("primary_ref") or p.get("barcode"),
                        p.get("color_finish") if str(p.get("color_finish") or "").lower() not in ("", "standard", "-") else "",
                        f"S/N: {p['serials']}" if p.get("serials") else "",
                    )
                    if x
                ]
                it_ref = QTableWidgetItem(" • ".join(ref_bits) if ref_bits else "-")
                it_ref.setForeground(QColor("#475569"))
                self.products_table.setItem(idx, 1, it_ref)

                q_ord = float(p.get("qty_ordered") or 0.0)
                q_disp = float(p.get("qty_dispatched") or 0.0)
                it_qty = QTableWidgetItem(f"{_fmt_qty(q_disp)} / {_fmt_qty(q_ord)}")
                it_qty.setTextAlignment(Qt.AlignCenter)
                it_qty.setFont(QFont("Segoe UI", 9, QFont.Bold))
                it_qty.setForeground(QColor("#16A34A" if q_disp >= q_ord and q_ord > 0 else "#D97706"))
                self.products_table.setItem(idx, 2, it_qty)

                it_pu = QTableWidgetItem(_fmt_money_rtl_safe(float(p.get("unit_price_ttc") or 0.0), cur))
                it_pu.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.products_table.setItem(idx, 3, it_pu)

                it_lt = QTableWidgetItem(_fmt_money_rtl_safe(float(p.get("line_total_ttc") or 0.0), cur))
                it_lt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                it_lt.setFont(QFont("Segoe UI", 9, QFont.Bold))
                it_lt.setForeground(QColor("#0E7471"))
                self.products_table.setItem(idx, 4, it_lt)

        # Render Bon-Specific Payments Table
        bpays = bon.get("payments") or []
        self.lbl_det_payments.setText(tr("clients.activity.detail_payments_title", count=len(bpays)))
        self.bon_pay_table.setRowCount(0)
        if not bpays:
            self.bon_pay_stack.setCurrentWidget(self.lbl_bon_pay_empty)
        else:
            self.bon_pay_stack.setCurrentWidget(self.bon_pay_table)
            for idx, bp in enumerate(bpays):
                self.bon_pay_table.insertRow(idx)
                it_d = QTableWidgetItem(bp.get("payment_date") or "-")
                it_d.setTextAlignment(Qt.AlignCenter)
                self.bon_pay_table.setItem(idx, 0, it_d)

                it_m = QTableWidgetItem(str(bp.get("payment_method") or "-"))
                self.bon_pay_table.setItem(idx, 1, it_m)

                it_a = QTableWidgetItem(_fmt_money_rtl_safe(float(bp.get("amount") or 0.0), cur))
                it_a.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                it_a.setFont(QFont("Segoe UI", 9, QFont.Bold))
                it_a.setForeground(QColor("#16A34A" if bp.get("status") != "CANCELLED" else "#94A3B8"))
                self.bon_pay_table.setItem(idx, 2, it_a)

                st = str(bp.get("status") or "PAID")
                it_s = QTableWidgetItem(tr(f"clients.activity.pay_status.{st}"))
                it_s.setData(Qt.UserRole + 1, st)
                self.bon_pay_table.setItem(idx, 3, it_s)

    # ------------------------------------------------------------------
    # Filtering & Rendering: Complete Payments History
    # ------------------------------------------------------------------
    def _on_pay_status_clicked(self, btn: QPushButton) -> None:
        self._pay_status_filter = str(btn.property("status_key") or "ALL")
        self._apply_payments_filter()

    def _reset_payments_filters(self) -> None:
        self.pay_search.clear()
        self._pay_status_filter = "ALL"
        self._pay_filter_btns["ALL"].setChecked(True)
        self.cbo_pay_method.setCurrentIndex(0)
        self._apply_payments_filter()

    def _apply_payments_filter(self) -> None:
        if self.client_id is None:
            return
        q = self.pay_search.text().strip().lower()
        st_filter = self._pay_status_filter
        method_filter = self.cbo_pay_method.currentData() or "ALL"

        filtered: List[Dict[str, Any]] = []
        for p in self._all_payments:
            st = str(p.get("status") or "PAID")
            if st_filter == "PAID" and st != "PAID":
                continue
            if st_filter == "PARTIAL" and st != "PARTIAL":
                continue
            if st_filter == "WALLET" and st != "WALLET_CREDIT":
                continue
            if st_filter == "CANCELLED" and st not in ("CANCELLED", "REFUND"):
                continue
            if method_filter != "ALL" and str(p.get("payment_method") or "").strip() != method_filter:
                continue
            if q:
                hay = " ".join(
                    str(p.get(k) or "")
                    for k in ("bon_number", "invoice_no", "reference", "payment_method", "notes", "payment_date")
                ).lower()
                if q not in hay:
                    continue
            filtered.append(p)

        self._filtered_payments = filtered
        self._render_payments_table()

    def _render_payments_table(self) -> None:
        cur = tr("clients.tab.currency")
        self.payments_table.setRowCount(0)

        if not self._filtered_payments:
            has_any = bool(self._all_payments)
            self._show_empty(
                self.payments_empty,
                tr("clients.activity.empty_payments_title") if has_any else tr("clients.activity.empty_no_payments_yet"),
                tr("clients.activity.empty_payments_sub") if has_any else "",
                show_reset=has_any,
            )
            self.payments_stack.setCurrentWidget(self.payments_empty)
            self.lbl_payments_footer.setText(
                tr("clients.activity.footer_payments", shown=0, total=len(self._all_payments), amount=_fmt_money_rtl_safe(0.0, cur))
            )
            return

        self.payments_stack.setCurrentWidget(self.payments_table)
        for row_idx, p in enumerate(self._filtered_payments):
            self.payments_table.insertRow(row_idx)
            st = str(p.get("status") or "PAID")

            # 0. Date
            it_dt = QTableWidgetItem(p.get("payment_date") or "-")
            it_dt.setTextAlignment(Qt.AlignCenter)
            self.payments_table.setItem(row_idx, 0, it_dt)

            # 1. Bon / Reference
            ref_txt = p.get("bon_number") or p.get("reference") or "-"
            it_ref = QTableWidgetItem(ref_txt)
            it_ref.setData(Qt.UserRole, p.get("bon_key"))
            it_ref.setTextAlignment(Qt.AlignCenter)
            it_ref.setFont(QFont("Segoe UI", 9, QFont.Bold))
            it_ref.setForeground(QColor("#0E7471" if p.get("bon_key") else "#475569"))
            self.payments_table.setItem(row_idx, 1, it_ref)

            # 2. Source / Operation Type
            src = str(p.get("source_type") or "CLIENT_PAYMENT")
            it_src = QTableWidgetItem(tr(f"clients.activity.pay_sources.{src}"))
            self.payments_table.setItem(row_idx, 2, it_src)

            # 3. Method
            it_meth = QTableWidgetItem(str(p.get("payment_method") or "-"))
            it_meth.setTextAlignment(Qt.AlignCenter)
            self.payments_table.setItem(row_idx, 3, it_meth)

            # 4. Amount
            amt = float(p.get("amount") or 0.0)
            it_amt = QTableWidgetItem(_fmt_money_rtl_safe(amt, cur))
            it_amt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            font_a = QFont("Segoe UI", 9, QFont.Bold)
            if st == "CANCELLED":
                font_a.setStrikeOut(True)
                it_amt.setForeground(QColor("#94A3B8"))
            elif st == "REFUND":
                it_amt.setForeground(QColor("#7E22CE"))
            else:
                it_amt.setForeground(QColor("#16A34A"))
            it_amt.setFont(font_a)
            self.payments_table.setItem(row_idx, 4, it_amt)

            # 5. Status badge
            it_st = QTableWidgetItem(tr(f"clients.activity.pay_status.{st}"))
            it_st.setData(Qt.UserRole + 1, st)
            self.payments_table.setItem(row_idx, 5, it_st)

            # 6. Notes
            notes = str(p.get("notes") or "")
            if not notes and p.get("invoice_no") and p.get("invoice_no") != ref_txt:
                notes = p["invoice_no"]
            it_notes = QTableWidgetItem(notes)
            it_notes.setForeground(QColor("#475569"))
            self.payments_table.setItem(row_idx, 6, it_notes)

        shown_total = sum(
            float(p.get("amount") or 0.0)
            for p in self._filtered_payments
            if p.get("status") not in ("CANCELLED", "REFUND")
        )
        self.lbl_payments_footer.setText(
            tr(
                "clients.activity.footer_payments",
                shown=len(self._filtered_payments),
                total=len(self._all_payments),
                amount=_fmt_money_rtl_safe(shown_total, cur),
            )
        )

    def _on_payment_double_clicked(self, row: int, _col: int) -> None:
        if not (0 <= row < len(self._filtered_payments)):
            return
        bon_key = self._filtered_payments[row].get("bon_key")
        if not bon_key:
            return
        # Jump directly to the linked Bon in Section 0 so user sees its products immediately
        self._selected_bon_key = bon_key
        self._bon_scope_filter = "ALL"
        self._bon_filter_btns["ALL"].setChecked(True)
        self.bons_search.clear()
        self.cbo_bon_type.setCurrentIndex(0)
        self._apply_bons_filter()
        self.btn_seg_bons.setChecked(True)
        self.section_stack.setCurrentIndex(0)

    def _show_empty(self, box: QFrame, title: str, subtitle: str, show_reset: bool) -> None:
        t_lbl = box.findChild(QLabel, "empty_title")
        s_lbl = box.findChild(QLabel, "empty_sub")
        btn = box.findChild(QPushButton, "empty_reset_btn")
        if t_lbl:
            t_lbl.setText(title)
        if s_lbl:
            s_lbl.setText(subtitle)
            s_lbl.setVisible(bool(subtitle))
        if btn:
            btn.setVisible(show_reset)
