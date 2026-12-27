# -*- coding: utf-8 -*-
"""
Reusable enterprise workspace for managing Bon payments (Bons de Versement and
Bons de Paiement Livraison) with organized bon listing and direct per-row
add & edit payment actions.
"""

import logging
import time
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QDate, QEvent, QObject, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QStyledItemDelegate,
    QStyle,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money, format_money_ltr
import qtawesome as qta
from ui.icons import get_duotone_icon
from .bon_payments_dialogs import (
    BonPaymentAddDialog,
    BonPaymentsManageDialog,
    _resolve_bonds_manager,
)
from .bon_products_edit_dialog import BonProductsEditDialog

try:
    import qtawesome as qta
except ImportError:
    qta = None

logger = logging.getLogger("StockLam.UI.BonPaymentsWorkspace")

BON_TYPE_CODES: Dict[str, str] = {
    "BON_C": "PC",
    "BON_LIVRAISON": "PL",
    "BON_VERSEMENT": "V",
    "BON_CREDIT": "CR",
}

BON_TYPE_ORDER_ALL = ("BON_C", "BON_LIVRAISON", "BON_VERSEMENT", "BON_CREDIT")

BON_TYPE_PILL_COLORS: Dict[str, tuple] = {
    "BON_C": ("#DCFCE7", "#15803D", "#86EFAC", "#0F766E"),
    "BON_LIVRAISON": ("#E0F2FE", "#0369A1", "#BAE6FD", "#0284C7"),
    "BON_VERSEMENT": ("#EEF2FF", "#4338CA", "#C7D2FE", "#4F46E5"),
    "BON_CREDIT": ("#FEF3C7", "#B45309", "#FDE68A", "#B45309"),
}


class BonNumberBadgeDelegate(QStyledItemDelegate):
    """Draws crisp, perfectly centered N° Bon pills colored by the bon's payment status."""

    _STATUS_COLORS = {
        "PAID": (QColor("#ECFDF5"), QColor("#047857"), QColor("#10B981")),
        "PARTIAL": (QColor("#FFFBEB"), QColor("#B45309"), QColor("#F59E0B")),
        "UNPAID": (QColor("#FEF2F2"), QColor("#B91C1C"), QColor("#EF4444")),
        "SURPLUS": (QColor("#EFF6FF"), QColor("#1D4ED8"), QColor("#3B82F6")),
    }

    def _font(self, option) -> QFont:
        f = QFont("Consolas")
        f.setStyleHint(QFont.Monospace)
        f.setPointSize(10)
        f.setBold(True)
        return f

    def sizeHint(self, option, index) -> QSize:
        text = str(index.data(Qt.DisplayRole) or "").strip()
        fm = QFontMetrics(self._font(option))
        return QSize(max(108, fm.horizontalAdvance(text) + 32), 44)

    def paint(self, painter: QPainter, option, index) -> None:
        text = str(index.data(Qt.DisplayRole) or "").strip()
        state = str(index.data(Qt.UserRole + 2) or "").strip().upper()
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
            fill_c, text_c, border_c = self._STATUS_COLORS.get(
                state, (QColor("#F1F5F9"), QColor("#0F172A"), QColor("#CBD5E1"))
            )
            pill_w = min(option.rect.width() - 8, max(72, fm.horizontalAdvance(text) + 22))
            pill_h = 26
            pill_rect = QRect(
                option.rect.x() + (option.rect.width() - pill_w) // 2,
                option.rect.y() + (option.rect.height() - pill_h) // 2,
                pill_w,
                pill_h,
            )
            painter.setPen(QPen(border_c, 1.2))
            painter.setBrush(fill_c)
            painter.drawRoundedRect(pill_rect, 7, 7)
            painter.setPen(text_c)
            painter.drawText(pill_rect, Qt.AlignCenter, text)
        painter.restore()


class BonTypeBadgeDelegate(QStyledItemDelegate):
    """Draws compact colored PC / PL / V / CR type pills."""

    def paint(self, painter: QPainter, option, index) -> None:
        text = str(index.data(Qt.DisplayRole) or "").strip()
        btype = str(index.data(Qt.UserRole) or "").strip().upper()
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)

        if option.state & QStyle.State_Selected:
            bg = QColor("#E6F4F1")
        elif index.row() % 2 == 1:
            bg = QColor("#F8FAFC")
        else:
            bg = QColor("#FFFFFF")
        painter.fillRect(option.rect, bg)
        painter.setPen(QPen(QColor("#F1F5F9"), 1))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())

        if text:
            font = QFont(option.font)
            font.setPointSize(10)
            font.setBold(True)
            painter.setFont(font)
            fm = QFontMetrics(font)
            fill_hex, fg_hex, bc_hex, _ = BON_TYPE_PILL_COLORS.get(
                btype, ("#F1F5F9", "#475569", "#CBD5E1", "#475569")
            )
            pill_w = min(option.rect.width() - 8, max(44, fm.horizontalAdvance(text) + 22))
            pill_h = 26
            pill_rect = QRect(
                option.rect.x() + (option.rect.width() - pill_w) // 2,
                option.rect.y() + (option.rect.height() - pill_h) // 2,
                pill_w,
                pill_h,
            )
            painter.setPen(QPen(QColor(bc_hex), 1.2))
            painter.setBrush(QColor(fill_hex))
            painter.drawRoundedRect(pill_rect, 13, 13)
            painter.setPen(QColor(fg_hex))
            painter.drawText(pill_rect, Qt.AlignCenter, text)
        painter.restore()


class BonStockDeliveryDelegate(QStyledItemDelegate):
    """Draws modern colored Stock / Livraison pill badges (+ optional transporter name)."""

    _STYLES = {
        "DISPATCHED": (QColor("#ECFDF5"), QColor("#047857"), QColor("#10B981")),
        "PARTIAL": (QColor("#FFFBEB"), QColor("#B45309"), QColor("#F59E0B")),
        "PENDING": (QColor("#EFF6FF"), QColor("#0369A1"), QColor("#38BDF8")),
    }

    def _pill_font(self, option) -> QFont:
        f = QFont(option.font)
        f.setPointSize(9)
        f.setBold(True)
        return f

    def _driver_font(self, option) -> QFont:
        f = QFont(option.font)
        f.setPointSize(9)
        f.setBold(True)
        return f

    def sizeHint(self, option, index) -> QSize:
        sk_lbl = str(index.data(Qt.UserRole + 1) or index.data(Qt.DisplayRole) or "").strip()
        t_name = str(index.data(Qt.UserRole + 2) or "").strip()
        fm_pill = QFontMetrics(self._pill_font(option))
        fm_drv = QFontMetrics(self._driver_font(option))
        pill_w = max(108, fm_pill.horizontalAdvance(sk_lbl) + 34) if sk_lbl else 108
        drv_w = (fm_drv.horizontalAdvance(t_name) + 28) if t_name else 0
        return QSize(max(138, max(pill_w, drv_w) + 18), 50)

    def paint(self, painter: QPainter, option, index) -> None:
        sk = str(index.data(Qt.UserRole) or "").strip().upper()
        sk_lbl = str(index.data(Qt.UserRole + 1) or index.data(Qt.DisplayRole) or "").strip()
        t_name = str(index.data(Qt.UserRole + 2) or "").strip()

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

        if sk_lbl:
            font = self._pill_font(option)
            painter.setFont(font)
            fm = QFontMetrics(font)
            fill_c, text_c, border_c = self._STYLES.get(
                sk, (QColor("#F1F5F9"), QColor("#475569"), QColor("#CBD5E1"))
            )
            dot_d = 6
            dot_gap = 6
            pill_w = min(
                option.rect.width() - 16,
                max(108, fm.horizontalAdvance(sk_lbl) + dot_d + dot_gap + 22),
            )
            pill_h = 22 if t_name else 24
            pill_x = option.rect.x() + (option.rect.width() - pill_w) // 2
            if t_name:
                pill_y = option.rect.y() + max(4, (option.rect.height() - (pill_h + 18)) // 2)
            else:
                pill_y = option.rect.y() + (option.rect.height() - pill_h) // 2
            pill_rect = QRect(pill_x, pill_y, pill_w, pill_h)

            painter.setPen(QPen(border_c, 1.2))
            painter.setBrush(fill_c)
            painter.drawRoundedRect(pill_rect, pill_h // 2, pill_h // 2)

            content_w = dot_d + dot_gap + fm.horizontalAdvance(sk_lbl)
            dot_x = pill_rect.x() + max(8, (pill_rect.width() - content_w) // 2)
            dot_y = pill_rect.center().y() - dot_d // 2
            painter.setPen(Qt.NoPen)
            painter.setBrush(border_c)
            painter.drawEllipse(dot_x, dot_y, dot_d, dot_d)

            painter.setPen(text_c)
            lbl_rect = QRect(
                dot_x + dot_d + dot_gap,
                pill_rect.y(),
                max(20, pill_rect.right() - (dot_x + dot_d + dot_gap) - 6),
                pill_rect.height(),
            )
            painter.drawText(lbl_rect, Qt.AlignLeft | Qt.AlignVCenter, sk_lbl)

            if t_name:
                t_font = self._driver_font(option)
                painter.setFont(t_font)
                t_fm = QFontMetrics(t_font)
                avail_w = max(40, option.rect.width() - 16)
                elided_name = t_fm.elidedText(t_name, Qt.ElideRight, avail_w)
                painter.setPen(QColor("#334155"))
                t_rect = QRect(
                    option.rect.x() + 8,
                    pill_rect.bottom() + 2,
                    avail_w,
                    max(16, option.rect.bottom() - pill_rect.bottom() - 4),
                )
                painter.drawText(t_rect, Qt.AlignCenter, elided_name)
        painter.restore()


class BonStatusBadgeDelegate(QStyledItemDelegate):
    """Content-fitted status indicator preserving row selection and hairline dividers."""

    _PILL_STYLES = {
        "PAID": (QColor("#ECFDF5"), QColor("#047857"), QColor("#10B981")),
        "PARTIAL": (QColor("#FFFBEB"), QColor("#B45309"), QColor("#F59E0B")),
        "UNPAID": (QColor("#FEF2F2"), QColor("#B91C1C"), QColor("#EF4444")),
        "SURPLUS": (QColor("#EFF6FF"), QColor("#1D4ED8"), QColor("#3B82F6")),
        "CANCELLED": (QColor("#F1F5F9"), QColor("#475569"), QColor("#CBD5E1")),
        "Soldé": (QColor("#ECFDF5"), QColor("#047857"), QColor("#10B981")),
        "Partiel": (QColor("#FFFBEB"), QColor("#B45309"), QColor("#F59E0B")),
        "Non payé": (QColor("#FEF2F2"), QColor("#B91C1C"), QColor("#EF4444")),
    }

    def sizeHint(self, option, index) -> QSize:
        text = str(index.data(Qt.DisplayRole) or "").strip()
        font = QFont(option.font)
        font.setPointSize(10)
        font.setBold(True)
        fm = QFontMetrics(font)
        return QSize(max(96, fm.horizontalAdvance(text) + 32), 44)

    def paint(self, painter: QPainter, option, index) -> None:
        text = str(index.data(Qt.DisplayRole) or "").strip()
        state = str(index.data(Qt.UserRole) or "").strip().upper()
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)

        if option.state & QStyle.State_Selected:
            bg = QColor("#E6F4F1")
        elif index.row() % 2 == 1:
            bg = QColor("#F8FAFC")
        else:
            bg = QColor("#FFFFFF")
        painter.fillRect(option.rect, bg)

        # Preserve row bottom hairline divider
        painter.setPen(QPen(QColor("#F1F5F9"), 1))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())

        if text:
            font = QFont(option.font)
            font.setPointSize(10)
            font.setBold(True)
            painter.setFont(font)
            fm = QFontMetrics(font)

            fill_col, text_col, border_col = self._PILL_STYLES.get(
                state,
                self._PILL_STYLES.get(text, (QColor("#F1F5F9"), QColor("#475569"), QColor("#CBD5E1"))),
            )
            pill_w = min(option.rect.width() - 8, max(72, fm.horizontalAdvance(text) + 24))
            pill_h = 26
            pill_x = option.rect.x() + (option.rect.width() - pill_w) // 2
            pill_y = option.rect.y() + (option.rect.height() - pill_h) // 2
            pill_rect = QRect(pill_x, pill_y, pill_w, pill_h)

            painter.setPen(QPen(border_col, 1.2))
            painter.setBrush(fill_col)
            painter.drawRoundedRect(pill_rect, 13, 13)

            painter.setPen(text_col)
            painter.drawText(pill_rect, Qt.AlignCenter, text)

        painter.restore()


class BonPaymentsWorkspaceWidget(QWidget):
    """
    Organized Bon payment management workspace:
    - Summary metrics strip (Bons count, Total TTC, Total Paid, Remaining Due)
    - Fast live search + status chips (Tous / Reste à payer / Soldés)
    - Structured QTableWidget listing all bons with direct '+ Versement' & 'Modifier'
      buttons on every row.
    """

    paymentUpdated = Signal(int)

    def __init__(
        self,
        data_manager: Any = None,
        current_user: Optional[Dict[str, Any]] = None,
        bond_type: str = "BON_VERSEMENT",
        title: str = "Gestion des Bons de Versement",
        subtitle: str = "Suivi des bons de versement, ajout et modification directe des paiements",
        icon_name: str = "kpi_wallet",
        add_button_text: str = "Versement",
        add_dialog_title: str = "Ajouter un Versement",
        manage_dialog_title: str = "Gérer les Versements du Bon",
        title_key: Optional[str] = None,
        subtitle_key: Optional[str] = None,
        add_button_key: Optional[str] = None,
        add_dialog_title_key: Optional[str] = None,
        manage_dialog_title_key: Optional[str] = None,
        read_only: bool = False,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.current_user = current_user or {}
        self.bond_type = (bond_type or "BON_VERSEMENT").strip().upper()
        self.read_only = bool(read_only)
        self._title_text = title
        self._subtitle_text = subtitle
        self._icon_name = icon_name
        self._add_button_text = add_button_text
        self._add_dialog_title = add_dialog_title
        self._manage_dialog_title = manage_dialog_title
        self._title_key = title_key
        self._subtitle_key = subtitle_key
        self._add_button_key = add_button_key
        self._add_dialog_title_key = add_dialog_title_key
        self._manage_dialog_title_key = manage_dialog_title_key

        self._bonds_mgr = _resolve_bonds_manager(data_manager)
        self._all_bons: List[Dict[str, Any]] = []
        self._filtered_bons: List[Dict[str, Any]] = []
        self._active_status_filter = "ALL"
        self._active_type_filter = "ALL"
        self._last_refresh_monotonic = 0.0
        self._last_sync_sig: Optional[str] = None

        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.refresh_bons()

        self._sync_timer = QTimer(self)
        self._sync_timer.setInterval(4_000)
        self._sync_timer.timeout.connect(self._poll_sync_updates)
        self._sync_timer.start()

    def _poll_sync_updates(self) -> None:
        """Refresh Bons list automatically when another PC mutates orders while this view is visible."""
        from PySide6.QtWidgets import QApplication
        if not self.isVisible() or not self._bonds_mgr:
            return
        if QApplication.activeModalWidget() is not None:
            return
        if hasattr(self, "txt_search") and self.txt_search.hasFocus():
            return
        get_sig = getattr(self._bonds_mgr, "get_sync_signature", None)
        if not callable(get_sig):
            return
        sig = get_sig()
        if not isinstance(sig, str) or not sig:
            return
        if self._last_sync_sig is None:
            self._last_sync_sig = sig
            return
        if sig == self._last_sync_sig:
            return
        self._last_sync_sig = sig
        self.refresh_bons()

    def _init_ui(self) -> None:
        self.setObjectName("BonPaymentsWorkspace")
        self.setStyleSheet(
            """
            QWidget#BonPaymentsWorkspace {
                background-color: #F8FAFC;
                color: #0F172A;
                font-family: 'Cairo', 'Tajawal', 'Segoe UI Variable', 'Segoe UI', 'Tahoma', sans-serif;
            }
            QWidget#BonPaymentsWorkspace QWidget {
                font-family: 'Cairo', 'Tajawal', 'Segoe UI Variable', 'Segoe UI', 'Tahoma', sans-serif;
            }
            QWidget#BonPaymentsWorkspace QLabel {
                border: none;
                background: transparent;
            }
            QFrame#WorkspaceHeaderCard, QFrame#SummaryStatCard, QFrame#BonsTableCard {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }
            QFrame#ToolbarCard {
                background-color: #FFFFFF;
                border: none;
                border-bottom: 1px solid #E2E8F0;
                border-top-left-radius: 10px;
                border-top-right-radius: 10px;
            }
            QFrame#BonsTableFooter {
                background-color: #F8FAFC;
                border: none;
                border-top: 1px solid #E2E8F0;
                border-bottom-left-radius: 10px;
                border-bottom-right-radius: 10px;
            }
            QLineEdit#SearchBonsInput {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 4px 12px;
                min-height: 28px;
                font-size: 13px;
                color: #0F172A;
            }
            QLineEdit#SearchBonsInput:focus {
                border: 1.5px solid #0E7471;
            }
            QTableWidget#BonsPaymentsTable {
                background-color: #FFFFFF;
                border: none;
                gridline-color: transparent;
                alternate-background-color: #F8FAFC;
                selection-background-color: #E6F4F1;
                selection-color: #0F172A;
            }
            QTableWidget#BonsPaymentsTable::item {
                padding: 4px 10px;
                border-bottom: 1px solid #F1F5F9;
                color: #0F172A;
            }
            QTableWidget#BonsPaymentsTable QHeaderView::section {
                background-color: #F8FAFC;
                color: #475569;
                font-weight: 700;
                font-size: 11px;
                padding: 6px 10px;
                border: none;
                border-bottom: 2px solid #0E7471;
                border-right: 1px solid #F1F5F9;
            }
            """
        )

        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(16, 14, 16, 14)
        self._root_layout.setSpacing(10)

        # 1. Header Card
        self.header_card = QFrame()
        self.header_card.setObjectName("WorkspaceHeaderCard")
        self._hdr_lay = QHBoxLayout(self.header_card)
        self._hdr_lay.setContentsMargins(14, 10, 14, 10)
        self._hdr_lay.setSpacing(10)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(get_duotone_icon(self._icon_name, 26).pixmap(26, 26))
        self._hdr_lay.addWidget(icon_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.lbl_title = QLabel(self._title_text)
        self.lbl_title.setStyleSheet("font-size: 17px; font-weight: 700; color: #0F172A;")
        self.lbl_title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.lbl_subtitle = QLabel(self._subtitle_text)
        self.lbl_subtitle.setStyleSheet("font-size: 12px; color: #64748B;")
        self.lbl_subtitle.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        title_col.addWidget(self.lbl_title)
        title_col.addWidget(self.lbl_subtitle)
        self._hdr_lay.addLayout(title_col, 1)

        self.btn_refresh = QPushButton("Actualiser")
        self.btn_refresh.setObjectName("BtnBonsRefresh")
        self.btn_refresh.setFixedHeight(34)
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.setIcon(get_duotone_icon("refresh", 16))
        self.btn_refresh.setIconSize(QSize(16, 16))
        self.btn_refresh.setToolTip("Actualiser la liste des bons (F5 / Ctrl+R)")
        self.btn_refresh.setStyleSheet(
            """
            QPushButton#BtnBonsRefresh {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                color: #334155;
                font-size: 12px;
                font-weight: 600;
                padding: 0 12px;
            }
            QPushButton#BtnBonsRefresh:hover {
                background-color: #F8FAFC;
                border-color: #94A3B8;
                color: #0F172A;
            }
            QPushButton#BtnBonsRefresh:pressed { background-color: #F1F5F9; }
            """
        )
        self.btn_refresh.clicked.connect(self.refresh_bons)
        self._hdr_lay.addWidget(self.btn_refresh)
        self._root_layout.addWidget(self.header_card)

        # 2. Responsive KPI Summary Grid (4x1 on wide screens, 2x2 on narrow screens)
        self.kpi_grid = QGridLayout()
        self.kpi_grid.setSpacing(10)
        self.lbl_kpi_count, self.card_count, self.lbl_kpi_count_title = self._build_stat_card("Nombre de Bons", "0", "#0F172A")
        self.lbl_kpi_total, self.card_total, self.lbl_kpi_total_title = self._build_stat_card("Total TTC", "0,00 DA", "#0F172A")
        self.lbl_kpi_paid, self.card_paid, self.lbl_kpi_paid_title = self._build_stat_card("Total Versé", "0,00 DA", "#0E7471")
        self.lbl_kpi_rem, self.card_rem, self.lbl_kpi_rem_title = self._build_stat_card("Reste à Payer", "0,00 DA", "#D97706")
        self._kpi_cards = [self.card_count, self.card_total, self.card_paid, self.card_rem]
        self._kpi_is_grid_2x2: Optional[bool] = None
        self._apply_kpi_grid_layout(two_by_two=False)
        self._root_layout.addLayout(self.kpi_grid)

        # 3. Unified Table Card (Toolbar + Table/EmptyState + Footer)
        table_card = QFrame()
        table_card.setObjectName("BonsTableCard")
        tc_lay = QVBoxLayout(table_card)
        tc_lay.setContentsMargins(0, 0, 0, 0)
        tc_lay.setSpacing(0)

        toolbar = QFrame()
        toolbar.setObjectName("ToolbarCard")
        tb_outer = QVBoxLayout(toolbar)
        tb_outer.setContentsMargins(12, 8, 12, 8)
        tb_outer.setSpacing(6)

        self._tb_lay = QBoxLayout(QBoxLayout.LeftToRight)
        self._tb_lay.setContentsMargins(0, 0, 0, 0)
        self._tb_lay.setSpacing(8)

        self.txt_search = QLineEdit()
        self.txt_search.setObjectName("SearchBonsInput")
        self.txt_search.setFixedHeight(36)
        self.txt_search.setMinimumWidth(160)
        self.txt_search.setClearButtonEnabled(True)
        self.txt_search.setPlaceholderText("Rechercher par N° Bon, client, téléphone, facture...")
        if qta:
            self.txt_search.addAction(qta.icon("fa5s.search", color="#94A3B8"), QLineEdit.LeadingPosition)
        self.txt_search.textChanged.connect(self._apply_filters)
        self._tb_lay.addWidget(self.txt_search, 1)

        if self.bond_type in ("BON_LIVRAISON", "ALL"):
            self.cbo_transporter_filter = QComboBox()
            self.cbo_transporter_filter.setObjectName("FilterTransporterCombo")
            self.cbo_transporter_filter.setFixedHeight(36)
            self.cbo_transporter_filter.setMinimumWidth(195)
            self.cbo_transporter_filter.addItem(tr("versement.workspace.filter_all_transporters"), "__ALL__")
            self.cbo_transporter_filter.addItem(tr("versement.workspace.filter_no_transporter"), "__NONE__")
            self.cbo_transporter_filter.currentIndexChanged.connect(self._apply_filters)
            self._tb_lay.addWidget(self.cbo_transporter_filter)

        if self.bond_type == "ALL":
            self.cbo_stock_filter = QComboBox()
            self.cbo_stock_filter.setObjectName("FilterStockStateCombo")
            self.cbo_stock_filter.setFixedHeight(36)
            self.cbo_stock_filter.setMinimumWidth(175)
            self.cbo_stock_filter.addItem(tr("desks.caisse.unified.filter_stock_all"), "__ALL__")
            self.cbo_stock_filter.addItem(tr("desks.caisse.unified.stock_pending"), "PENDING")
            self.cbo_stock_filter.addItem(tr("desks.caisse.unified.stock_partial_short"), "PARTIAL")
            self.cbo_stock_filter.addItem(tr("desks.caisse.unified.stock_dispatched"), "DISPATCHED")
            self.cbo_stock_filter.currentIndexChanged.connect(self._apply_filters)
            self._tb_lay.addWidget(self.cbo_stock_filter)

        chips_row = QHBoxLayout()
        chips_row.setContentsMargins(0, 0, 0, 0)
        chips_row.setSpacing(8)
        self.filter_group = QButtonGroup(self)
        self.filter_group.setExclusive(True)

        if self.bond_type == "ALL":
            self.btn_filter_all = self._create_filter_chip("Tous", "ALL", checked=True, icon_name="fa5s.layer-group", accent="#0E7471", tint="#E6F4F1")
            self.btn_filter_pc = self._create_filter_chip("PC", "BON_C", icon_name="fa5s.check-circle", accent="#047857", tint="#ECFDF5")
            self.btn_filter_pl = self._create_filter_chip("PL", "BON_LIVRAISON", icon_name="fa5s.truck", accent="#B45309", tint="#FFFBEB")
            self.btn_filter_cr = self._create_filter_chip("CR", "BON_CREDIT", icon_name="fa5s.file-invoice-dollar", accent="#1D4ED8", tint="#EFF6FF")
            self.btn_filter_vrs = self._create_filter_chip("Versement", "BON_VERSEMENT", icon_name="fa5s.wallet", accent="#6D28D9", tint="#F5F3FF")
            self.btn_filter_cancelled = self._create_filter_chip("Annulés", "CANCELLED", icon_name="fa5s.ban", accent="#DC2626", tint="#FEF2F2")

            chips_row.addWidget(self.btn_filter_all)
            chips_row.addWidget(self.btn_filter_pc)
            chips_row.addWidget(self.btn_filter_pl)
            chips_row.addWidget(self.btn_filter_cr)
            chips_row.addWidget(self.btn_filter_vrs)
            chips_row.addWidget(self.btn_filter_cancelled)
        else:
            self.btn_filter_all = self._create_filter_chip("Tous", "ALL", checked=True, icon_name="fa5s.layer-group", accent="#0E7471", tint="#E6F4F1")
            self.btn_filter_pending = self._create_filter_chip("Reste à payer", "UNPAID_PARTIAL", icon_name="fa5s.hourglass-half", accent="#B45309", tint="#FFFBEB")
            self.btn_filter_surplus = self._create_filter_chip("Surplus", "SURPLUS", icon_name="fa5s.plus-circle", accent="#1D4ED8", tint="#EFF6FF")
            self.btn_filter_paid = self._create_filter_chip("Soldés", "PAID", icon_name="fa5s.check-circle", accent="#047857", tint="#ECFDF5")
            self.btn_filter_cancelled = self._create_filter_chip("Annulés", "CANCELLED", icon_name="fa5s.ban", accent="#DC2626", tint="#FEF2F2")

            chips_row.addWidget(self.btn_filter_all)
            chips_row.addWidget(self.btn_filter_pending)
            chips_row.addWidget(self.btn_filter_surplus)
            chips_row.addWidget(self.btn_filter_paid)
            chips_row.addWidget(self.btn_filter_cancelled)
        chips_row.addStretch(1)
        tb_outer.addLayout(self._tb_lay)
        tb_outer.addLayout(chips_row)

        date_row = QHBoxLayout()
        date_row.setContentsMargins(0, 0, 0, 0)
        date_row.setSpacing(6)

        self.chk_date_filter = QCheckBox(tr("desks.caisse.recent_bons.filter_date_chk"))
        self.chk_date_filter.setChecked(False)
        self.chk_date_filter.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        self.chk_date_filter.toggled.connect(self._on_date_filter_toggled)
        date_row.addWidget(self.chk_date_filter)

        self.lbl_date_from = QLabel(tr("desks.caisse.recent_bons.filter_date_from"))
        self.lbl_date_from.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #64748B;")
        date_row.addWidget(self.lbl_date_from)

        self.date_from = QDateEdit(QDate.currentDate().addDays(-30))
        self.date_from.setCalendarPopup(True)
        self.date_from.setDisplayFormat("yyyy-MM-dd")
        self.date_from.setFixedHeight(32)
        self.date_from.setEnabled(False)
        self.date_from.dateChanged.connect(self._apply_filters)
        date_row.addWidget(self.date_from)

        self.lbl_date_to = QLabel(tr("desks.caisse.recent_bons.filter_date_to"))
        self.lbl_date_to.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #64748B;")
        date_row.addWidget(self.lbl_date_to)

        self.date_to = QDateEdit(QDate.currentDate())
        self.date_to.setCalendarPopup(True)
        self.date_to.setDisplayFormat("yyyy-MM-dd")
        self.date_to.setFixedHeight(32)
        self.date_to.setEnabled(False)
        self.date_to.dateChanged.connect(self._apply_filters)
        date_row.addWidget(self.date_to)

        date_row.addStretch(1)

        self.btn_reset_filters = QPushButton(tr("versement.workspace.btn_empty_reset"))
        self.btn_reset_filters.setFixedHeight(32)
        self.btn_reset_filters.setCursor(Qt.PointingHandCursor)
        self.btn_reset_filters.setStyleSheet(
            "QPushButton { background: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 6px; padding: 0 10px; font-size: 11.5px; font-weight: 600; color: #475569; }"
            "QPushButton:hover { background: #F1F5F9; color: #0F172A; }"
        )
        self.btn_reset_filters.clicked.connect(self._reset_filters)
        date_row.addWidget(self.btn_reset_filters)
        tb_outer.addLayout(date_row)

        tc_lay.addWidget(toolbar)

        # 4. Bons Table (11 columns including Type PC / PL / V / CR)
        self.bons_table = QTableWidget(0, 11)
        self.bons_table.setObjectName("BonsPaymentsTable")
        self.bons_table.setHorizontalHeaderLabels(
            [
                "N° Bon",
                "Type",
                "Date",
                "Client",
                "Facture",
                "Total TTC",
                "Payé",
                "Reste",
                "Statut",
                "Paiements",
                "Actions",
            ]
        )
        self.bons_table.verticalHeader().setVisible(False)
        self.bons_table.verticalHeader().setDefaultSectionSize(50)
        self.bons_table.horizontalHeader().setFixedHeight(38)
        self.bons_table.setAlternatingRowColors(True)
        self.bons_table.setShowGrid(False)
        self.bons_table.setWordWrap(False)
        self.bons_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.bons_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.bons_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.bons_table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.bons_table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.bons_table.setItemDelegateForColumn(0, BonNumberBadgeDelegate(self.bons_table))
        self.bons_table.setItemDelegateForColumn(1, BonTypeBadgeDelegate(self.bons_table))
        if self.bond_type == "ALL":
            self.bons_table.setItemDelegateForColumn(4, BonStockDeliveryDelegate(self.bons_table))
        self.bons_table.setItemDelegateForColumn(8, BonStatusBadgeDelegate(self.bons_table))
        self.bons_table.installEventFilter(self)

        header_alignments = {
            0: Qt.AlignLeft | Qt.AlignVCenter,
            1: Qt.AlignCenter,
            2: Qt.AlignCenter,
            3: Qt.AlignLeft | Qt.AlignVCenter,
            4: Qt.AlignCenter,
            5: Qt.AlignRight | Qt.AlignVCenter,
            6: Qt.AlignRight | Qt.AlignVCenter,
            7: Qt.AlignRight | Qt.AlignVCenter,
            8: Qt.AlignCenter,
            9: Qt.AlignCenter,
            10: Qt.AlignCenter,
        }
        for col_idx, align in header_alignments.items():
            if self.bons_table.horizontalHeaderItem(col_idx) is not None:
                self.bons_table.horizontalHeaderItem(col_idx).setTextAlignment(align)

        hdr = self.bons_table.horizontalHeader()
        hdr.setMinimumSectionSize(56)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.Fixed)
        self.bons_table.setColumnWidth(1, 64)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.Interactive)
        self.bons_table.setColumnWidth(3, 180)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(7, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(8, QHeaderView.Fixed)
        self.bons_table.setColumnWidth(8, 102)
        hdr.setSectionResizeMode(9, QHeaderView.Fixed)
        self.bons_table.setColumnWidth(9, 84)
        hdr.setSectionResizeMode(10, QHeaderView.Fixed)
        self.bons_table.setColumnWidth(10, 340)
        if self.bond_type != "ALL":
            self.bons_table.setColumnHidden(1, True)

        self.bons_table.cellDoubleClicked.connect(self._on_row_double_clicked)
        self.bons_table.itemSelectionChanged.connect(self._on_bon_selection_changed)

        # Odoo-style visual stage progress bar for the currently selected Bon
        from ui.widgets.bons.bon_stage_bar import BonStageBarWidget
        self.stage_bar = BonStageBarWidget(self)
        tc_lay.addWidget(self.stage_bar)
        tc_lay.addWidget(self.bons_table, 1)

        # Empty State when search/filters return 0 bons
        self.bons_empty_state = QFrame()
        self.bons_empty_state.setObjectName("BonsEmptyState")
        self.bons_empty_state.setStyleSheet(
            """
            QFrame#BonsEmptyState {
                background-color: #FFFFFF;
                border: none;
            }
            QFrame#BonsEmptyState QLabel { border: none; background: transparent; }
            """
        )
        es_lay = QVBoxLayout(self.bons_empty_state)
        es_lay.setAlignment(Qt.AlignCenter)
        es_lay.setSpacing(10)

        es_icon = QLabel()
        es_icon.setAlignment(Qt.AlignCenter)
        es_icon.setPixmap(get_duotone_icon(self._icon_name, 40).pixmap(40, 40))
        es_lay.addWidget(es_icon)

        self.es_title = QLabel(tr("versement.workspace.empty_title"))
        self.es_title.setAlignment(Qt.AlignCenter)
        self.es_title.setStyleSheet("font-size: 14px; font-weight: 800; color: #0F172A;")
        es_lay.addWidget(self.es_title)

        self.es_desc = QLabel(tr("versement.workspace.empty_desc"))
        self.es_desc.setAlignment(Qt.AlignCenter)
        self.es_desc.setStyleSheet("font-size: 12px; color: #64748B;")
        es_lay.addWidget(self.es_desc)

        self.btn_empty_reset = QPushButton("Réinitialiser les filtres")
        self.btn_empty_reset.setObjectName("BtnBonsEmptyReset")
        self.btn_empty_reset.setIcon(get_duotone_icon("refresh", 16))
        self.btn_empty_reset.setIconSize(QSize(16, 16))
        self.btn_empty_reset.setFixedHeight(34)
        self.btn_empty_reset.setCursor(Qt.PointingHandCursor)
        self.btn_empty_reset.setStyleSheet(
            """
            QPushButton#BtnBonsEmptyReset {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                color: #334155;
                font-size: 12px;
                font-weight: 700;
                padding: 0 14px;
            }
            QPushButton#BtnBonsEmptyReset:hover { background-color: #F8FAFC; border-color: #94A3B8; }
            """
        )
        self.btn_empty_reset.clicked.connect(self._reset_filters)
        es_lay.addWidget(self.btn_empty_reset, alignment=Qt.AlignCenter)
        self.bons_empty_state.setVisible(False)
        tc_lay.addWidget(self.bons_empty_state, 1)

        footer_bar = QFrame()
        footer_bar.setObjectName("BonsTableFooter")
        f_lay = QHBoxLayout(footer_bar)
        f_lay.setContentsMargins(14, 6, 14, 6)
        f_lay.setSpacing(10)

        self.lbl_footer_info = QLabel("0 bon(s) affiché(s)")
        self.lbl_footer_info.setStyleSheet("font-size: 12px; font-weight: 600; color: #475569;")
        f_lay.addWidget(self.lbl_footer_info)
        f_lay.addStretch(1)

        self.lbl_hints = QLabel("Double-clic : détails  •  F5 : actualiser  •  Échap : réinitialiser")
        self.lbl_hints.setStyleSheet("font-size: 11px; color: #94A3B8;")
        self.lbl_hints.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        f_lay.addWidget(self.lbl_hints, 1, Qt.AlignRight)
        tc_lay.addWidget(footer_bar)

        self._root_layout.addWidget(table_card, 1)

        self._shortcut_f5 = QShortcut(QKeySequence(Qt.Key_F5), self)
        self._shortcut_f5.setContext(Qt.WidgetWithChildrenShortcut)
        self._shortcut_f5.activated.connect(self.refresh_bons)

        self._shortcut_ctrl_r = QShortcut(QKeySequence("Ctrl+R"), self)
        self._shortcut_ctrl_r.setContext(Qt.WidgetWithChildrenShortcut)
        self._shortcut_ctrl_r.activated.connect(self.refresh_bons)

        self._shortcut_esc = QShortcut(QKeySequence(Qt.Key_Escape), self)
        self._shortcut_esc.setContext(Qt.WidgetWithChildrenShortcut)
        self._shortcut_esc.activated.connect(self._reset_filters)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        title_txt = tr(self._title_key) if self._title_key else self._title_text
        subtitle_txt = tr(self._subtitle_key) if self._subtitle_key else self._subtitle_text
        self.lbl_title.setText(title_txt)
        self.lbl_subtitle.setText(subtitle_txt)

        self.btn_refresh.setText(tr("versement.workspace.btn_refresh"))
        self.btn_refresh.setToolTip(tr("versement.workspace.btn_refresh_tip"))

        self.lbl_kpi_count_title.setText(tr("versement.workspace.kpi_count"))
        self.lbl_kpi_total_title.setText(tr("versement.workspace.kpi_total"))
        self.lbl_kpi_paid_title.setText(tr("versement.workspace.kpi_paid"))
        self.lbl_kpi_rem_title.setText(tr("versement.workspace.kpi_rem"))

        self.txt_search.setPlaceholderText(tr("versement.workspace.search_placeholder"))
        if hasattr(self, "cbo_transporter_filter"):
            self.cbo_transporter_filter.blockSignals(True)
            for idx_t in range(self.cbo_transporter_filter.count()):
                val = self.cbo_transporter_filter.itemData(idx_t)
                if val == "__ALL__":
                    self.cbo_transporter_filter.setItemText(idx_t, tr("versement.workspace.filter_all_transporters"))
                elif val == "__NONE__":
                    self.cbo_transporter_filter.setItemText(idx_t, tr("versement.workspace.filter_no_transporter"))
            self.cbo_transporter_filter.blockSignals(False)
        if hasattr(self, "cbo_stock_filter"):
            self.cbo_stock_filter.blockSignals(True)
            _stock_keys = {
                "__ALL__": "desks.caisse.unified.filter_stock_all",
                "PENDING": "desks.caisse.unified.stock_pending",
                "PARTIAL": "desks.caisse.unified.stock_partial_short",
                "DISPATCHED": "desks.caisse.unified.stock_dispatched",
            }
            for idx_s in range(self.cbo_stock_filter.count()):
                val = self.cbo_stock_filter.itemData(idx_s)
                if val in _stock_keys:
                    self.cbo_stock_filter.setItemText(idx_s, tr(_stock_keys[val]))
            self.cbo_stock_filter.blockSignals(False)
        if hasattr(self, "chk_date_filter"):
            self.chk_date_filter.setText(tr("desks.caisse.recent_bons.filter_date_chk"))
            self.lbl_date_from.setText(tr("desks.caisse.recent_bons.filter_date_from"))
            self.lbl_date_to.setText(tr("desks.caisse.recent_bons.filter_date_to"))
            self.btn_reset_filters.setText(tr("versement.workspace.btn_empty_reset"))
        col3_header = (
            tr("versement.workspace.col_transporter")
            if self.bond_type == "BON_LIVRAISON"
            else (tr("desks.caisse.unified.col_stock_delivery") if self.bond_type == "ALL" else tr("versement.workspace.col_invoice"))
        )
        if hasattr(self, "lbl_bon_type_filter"):
            self.lbl_bon_type_filter.setText(tr("desks.caisse.unified.lbl_bon_type"))
        if hasattr(self, "_type_filter_btns"):
            for t_key in BON_TYPE_ORDER_ALL:
                self._type_filter_btns[t_key].setToolTip(tr(f"desks.caisse.bond_types.{t_key}", default=BON_TYPE_CODES[t_key]))

        self.bons_table.setHorizontalHeaderLabels(
            [
                tr("versement.workspace.col_bon_num"),
                tr("desks.caisse.unified.col_type"),
                tr("versement.workspace.col_date"),
                tr("versement.workspace.col_client"),
                col3_header,
                tr("versement.workspace.col_total_ttc"),
                tr("versement.workspace.col_paid"),
                tr("versement.workspace.col_rem"),
                tr("versement.workspace.col_status"),
                tr("versement.workspace.col_payments"),
                tr("versement.workspace.col_actions"),
            ]
        )
        for col_idx, align in (
            (5, Qt.AlignRight | Qt.AlignVCenter),
            (6, Qt.AlignRight | Qt.AlignVCenter),
            (7, Qt.AlignRight | Qt.AlignVCenter),
            (8, Qt.AlignCenter),
            (9, Qt.AlignCenter),
            (10, Qt.AlignCenter),
        ):
            hdr_it = self.bons_table.horizontalHeaderItem(col_idx)
            if hdr_it is not None:
                hdr_it.setTextAlignment(align)
        if self.bond_type != "ALL":
            self.bons_table.setColumnHidden(1, True)
        if self.read_only:
            self.bons_table.setColumnHidden(10, True)
        self._refresh_transporter_filter_options()
        self.es_title.setText(tr("versement.workspace.empty_title"))
        self.es_desc.setText(tr("versement.workspace.empty_desc"))
        self.btn_empty_reset.setText(tr("versement.workspace.btn_empty_reset"))
        self.lbl_hints.setText("" if self.read_only else tr("versement.workspace.footer_hints"))
        if self.read_only:
            self.lbl_hints.setVisible(False)

        self._update_kpis()
        self._populate_table()

    def _apply_kpi_grid_layout(self, two_by_two: bool) -> None:
        if self._kpi_is_grid_2x2 is two_by_two:
            return
        self._kpi_is_grid_2x2 = two_by_two
        for card in self._kpi_cards:
            self.kpi_grid.removeWidget(card)
        for col in range(4):
            self.kpi_grid.setColumnStretch(col, 0)
        if two_by_two:
            positions = [(0, 0), (0, 1), (1, 0), (1, 1)]
            for idx, (r, c) in enumerate(positions):
                self.kpi_grid.addWidget(self._kpi_cards[idx], r, c)
            self.kpi_grid.setColumnStretch(0, 1)
            self.kpi_grid.setColumnStretch(1, 1)
        else:
            for idx, card in enumerate(self._kpi_cards):
                self.kpi_grid.addWidget(card, 0, idx)
                self.kpi_grid.setColumnStretch(idx, 1)

    def _apply_responsive_layout(self) -> None:
        """Adapts KPI grid, toolbar wrapping, chrome density, and visible table columns to viewport size."""
        w = self.width()
        h = self.height()
        if w <= 0 or h <= 0:
            return

        compact_h = h < 680
        narrow_w = w < 880

        self._root_layout.setContentsMargins(
            10 if narrow_w else 16,
            8 if compact_h else 14,
            10 if narrow_w else 16,
            8 if compact_h else 14,
        )
        self._root_layout.setSpacing(8 if (compact_h or narrow_w) else 10)
        self._hdr_lay.setContentsMargins(
            12 if narrow_w else 14,
            7 if compact_h else 10,
            12 if narrow_w else 14,
            7 if compact_h else 10,
        )
        self.lbl_subtitle.setVisible(not (compact_h or narrow_w))
        self.lbl_hints.setVisible(w >= 1120)

        card_h = 58 if compact_h else 72
        for card in self._kpi_cards:
            card.setFixedHeight(card_h)

        self._apply_kpi_grid_layout(two_by_two=(w < 860))
        self._tb_lay.setDirection(QBoxLayout.TopToBottom if w < 900 else QBoxLayout.LeftToRight)

        self._adjust_table_columns()

    def _adjust_table_columns(self) -> None:
        """Prioritizes full visibility of Client Name (col 2) by hiding secondary columns when space is tight."""
        if not hasattr(self, "bons_table") or self.bons_table is None:
            return
        vp_w = self.bons_table.viewport().width()
        if vp_w <= 0:
            return

        # Progressive disclosure of secondary columns so Client Name (col 3) always has generous width
        hide_order = [9, 2, 6, 5] if self.bond_type in ("BON_LIVRAISON", "ALL") else [4, 9, 2, 6, 5]
        if self.bond_type == "BON_LIVRAISON":
            self.bons_table.setColumnHidden(4, False)
        elif self.bond_type == "ALL":
            self.bons_table.setColumnHidden(4, vp_w < 1180)  # Stock / Livraison
        else:
            self.bons_table.setColumnHidden(4, vp_w < 1380)  # Facture
        self.bons_table.setColumnHidden(9, vp_w < 1300)  # Paiements
        self.bons_table.setColumnHidden(2, vp_w < 1200)  # Date
        self.bons_table.setColumnHidden(6, vp_w < 1120)  # Payé
        self.bons_table.setColumnHidden(5, vp_w < 940)   # Total TTC (Reste remains visible)

        min_client_w = 220 if vp_w < 1080 else 260
        for sec_col in hide_order:
            other_w = sum(
                self.bons_table.columnWidth(c)
                for c in range(self.bons_table.columnCount())
                if c != 3 and not self.bons_table.isColumnHidden(c)
            )
            if vp_w - other_w >= min_client_w:
                break
            self.bons_table.setColumnHidden(sec_col, True)

        other_w = sum(
            self.bons_table.columnWidth(c)
            for c in range(self.bons_table.columnCount())
            if c != 3 and not self.bons_table.isColumnHidden(c)
        )
        # Ensure Client column is at least as wide as its content or min_client_w
        content_w = max(min_client_w, self.bons_table.sizeHintForColumn(3) + 16)
        target_client_w = max(content_w, vp_w - other_w)
        if self.bons_table.columnWidth(3) != target_client_w:
            self.bons_table.setColumnWidth(3, target_client_w)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is getattr(self, "bons_table", None) and event.type() == QEvent.Resize:
            self._adjust_table_columns()
        return super().eventFilter(watched, event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._apply_responsive_layout()
        if (time.monotonic() - getattr(self, "_last_refresh_monotonic", 0.0)) >= 1.5:
            self.refresh_bons()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_responsive_layout()

    def _build_stat_card(self, label_text: str, value_text: str, color_hex: str):
        card = QFrame()
        card.setObjectName("SummaryStatCard")
        card.setMinimumWidth(120)
        card.setFixedHeight(72)
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.setSpacing(2)

        lbl_name = QLabel(label_text)
        lbl_name.setStyleSheet(
            "font-size: 11px; font-weight: 700; color: #64748B; letter-spacing: 0.3px;"
        )
        lbl_val = QLabel(value_text)
        lbl_val.setStyleSheet(f"font-size: 18px; font-weight: 800; color: {color_hex};")

        lay.addWidget(lbl_name)
        lay.addWidget(lbl_val)
        return lbl_val, card, lbl_name

    def _create_filter_chip(
        self,
        label: str,
        code: str,
        checked: bool = False,
        *,
        icon_name: str = "",
        accent: str = "#0E7471",
        tint: str = "#E6F4F1",
    ) -> QPushButton:
        btn = QPushButton(label)
        btn.setObjectName("BonsFilterChip")
        btn.setCheckable(True)
        btn.setChecked(checked)
        btn.setFixedHeight(44)
        btn.setCursor(Qt.PointingHandCursor)
        if icon_name:
            try:
                btn.setIcon(qta.icon(icon_name, color=accent))
                btn.setIconSize(QSize(18, 18))
            except Exception:
                pass
        btn.setStyleSheet(
            f"""
            QPushButton#BonsFilterChip {{
                background-color: #FFFFFF;
                border: 1.5px solid #CBD5E1;
                border-radius: 22px;
                color: #1E293B;
                font-size: 14px;
                font-weight: 700;
                padding: 0px 18px;
                min-height: 44px;
                max-height: 44px;
            }}
            QPushButton#BonsFilterChip:checked {{
                background-color: {tint};
                border: 2px solid {accent};
                color: {accent};
                font-weight: 800;
            }}
            QPushButton#BonsFilterChip:hover:!checked {{
                background-color: #F8FAFC;
                border-color: {accent};
                color: {accent};
            }}
            """
        )
        btn.clicked.connect(lambda _=False, c=code: self._set_status_filter(c))
        self.filter_group.addButton(btn)
        return btn

    def _set_status_filter(self, code: str) -> None:
        self._active_status_filter = code
        self._apply_filters()

    def _refresh_transporter_filter_options(self) -> None:
        combo = getattr(self, "cbo_transporter_filter", None)
        if combo is None:
            return
        cur_val = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(tr("versement.workspace.filter_all_transporters"), "__ALL__")
        combo.addItem(tr("versement.workspace.filter_no_transporter"), "__NONE__")
        seen = set()
        for bon in getattr(self, "_all_bons", []):
            t_name = str(bon.get("Transporter_Name") or "").strip()
            if t_name and t_name.lower() not in seen:
                seen.add(t_name.lower())
                combo.addItem(t_name, t_name)
        idx = combo.findData(cur_val) if cur_val else 0
        combo.setCurrentIndex(idx if idx >= 0 else 0)
        combo.blockSignals(False)

    def _on_date_filter_toggled(self, checked: bool) -> None:
        if hasattr(self, "date_from"):
            self.date_from.setEnabled(bool(checked))
        if hasattr(self, "date_to"):
            self.date_to.setEnabled(bool(checked))
        self._apply_filters()

    def _on_type_filter_clicked(self, btn: QPushButton) -> None:
        self._active_type_filter = str(btn.property("bond_type_key") or "ALL").upper()
        self._apply_filters()

    def _reset_filters(self) -> None:
        self._active_status_filter = "ALL"
        self._active_type_filter = "ALL"
        if hasattr(self, "btn_filter_all"):
            self.btn_filter_all.setChecked(True)
        if hasattr(self, "_type_filter_btns") and "ALL" in self._type_filter_btns:
            self._type_filter_btns["ALL"].setChecked(True)
        if hasattr(self, "txt_search"):
            self.txt_search.clear()
        if hasattr(self, "cbo_transporter_filter"):
            self.cbo_transporter_filter.setCurrentIndex(0)
        if hasattr(self, "cbo_stock_filter"):
            self.cbo_stock_filter.setCurrentIndex(0)
        if hasattr(self, "chk_date_filter"):
            self.chk_date_filter.setChecked(False)
        self._apply_filters()
        if hasattr(self, "txt_search"):
            self.txt_search.setFocus()

    def refresh_bons(self) -> None:
        """Reloads bons of the configured Bond_Type (or ALL) from BondLifecycleManager."""
        self._last_refresh_monotonic = time.monotonic()
        if self._bonds_mgr is None:
            self._bonds_mgr = _resolve_bonds_manager(self.data_manager)

        raw_rows: Any = []
        if self._bonds_mgr is not None and hasattr(self._bonds_mgr, "get_bons_with_payments"):
            try:
                try:
                    raw_rows = self._bonds_mgr.get_bons_with_payments(bond_type=self.bond_type, include_cancelled=True)
                except TypeError:
                    raw_rows = self._bonds_mgr.get_bons_with_payments(bond_type=self.bond_type)
            except Exception as err:
                logger.error(f"Failed loading bons for {self.bond_type}: {err}")
                raw_rows = []

        if isinstance(raw_rows, (list, tuple)):
            self._all_bons = [dict(r) for r in raw_rows]
        else:
            self._all_bons = []

        self._refresh_transporter_filter_options()
        self._apply_filters()

    def _apply_filters(self) -> None:
        q = (self.txt_search.text() or "").strip().lower()
        sf = self._active_status_filter
        tf = self.cbo_transporter_filter.currentData() if hasattr(self, "cbo_transporter_filter") else "__ALL__"
        skf = self.cbo_stock_filter.currentData() if hasattr(self, "cbo_stock_filter") else "__ALL__"
        use_date = bool(getattr(self, "chk_date_filter", None) and self.chk_date_filter.isChecked())
        d_from = self.date_from.date().toString("yyyy-MM-dd") if use_date and hasattr(self, "date_from") else ""
        d_to = self.date_to.date().toString("yyyy-MM-dd") if use_date and hasattr(self, "date_to") else ""

        filtered: List[Dict[str, Any]] = []
        for bon in self._all_bons:
            state = str(bon.get("Payment_State") or "").upper()
            if not state:
                if str(bon.get("Status") or "").upper() == "CANCELLED":
                    state = "CANCELLED"
                else:
                    rem = float(bon.get("Remaining_Amount") or 0.0)
                    paid = float(bon.get("Total_Paid") or 0.0)
                    tot = float(bon.get("Total_Amount_TTC") or 0.0)
                    state = "SURPLUS" if (paid - tot) > 0.01 else ("PAID" if rem <= 0.01 else ("PARTIAL" if paid > 0.01 else "UNPAID"))

            btype = str(bon.get("Bond_Type") or "").strip().upper()
            if sf == "CANCELLED":
                if state != "CANCELLED":
                    continue
            elif state == "CANCELLED":
                continue
            elif sf in ("BON_C", "BON_LIVRAISON", "BON_CREDIT", "BON_VERSEMENT"):
                if btype != sf:
                    continue
            elif sf == "UNPAID_PARTIAL" and state in ("PAID", "SURPLUS"):
                continue
            elif sf == "PAID" and state != "PAID":
                continue
            elif sf == "SURPLUS" and state != "SURPLUS":
                continue

            if use_date:
                bon_dt = str(bon.get("Order_Date") or bon.get("Invoice_Date") or "")[:10]
                if not bon_dt or (d_from and bon_dt < d_from) or (d_to and bon_dt > d_to):
                    continue

            if self.bond_type in ("BON_LIVRAISON", "ALL") and tf and tf != "__ALL__":
                t_name = str(bon.get("Transporter_Name") or "").strip()
                if tf == "__NONE__":
                    if t_name:
                        continue
                elif t_name.lower() != str(tf).strip().lower():
                    continue

            if self.bond_type == "ALL" and skf and skf != "__ALL__":
                if str(bon.get("Stock_State") or "PENDING").upper() != str(skf).upper():
                    continue

            if q:
                haystack = " ".join(
                    str(bon.get(k) or "")
                    for k in (
                        "Order_Number",
                        "Invoice_No",
                        "Client_Name",
                        "Client_Phone",
                        "Delivery_Address",
                        "Delivery_Phone",
                        "Delivery_Notes",
                        "Transporter_Name",
                        "Transporter_Phone",
                    )
                ).lower()
                if q not in haystack:
                    continue

            filtered.append(bon)

        self._filtered_bons = filtered
        self._update_kpis()
        self._populate_table()

    def _update_kpis(self) -> None:
        count = len(self._filtered_bons)
        sum_total = sum(float(b.get("Total_Amount_TTC") or 0.0) for b in self._filtered_bons)
        sum_paid = sum(float(b.get("Total_Paid") or 0.0) for b in self._filtered_bons)
        sum_rem = sum(float(b.get("Remaining_Amount") or 0.0) for b in self._filtered_bons)

        self.lbl_kpi_count.setText(str(count))
        self.lbl_kpi_total.setText(format_money_ltr(sum_total, currency="DA"))
        self.lbl_kpi_paid.setText(format_money_ltr(sum_paid, currency="DA"))
        self.lbl_kpi_rem.setText(format_money_ltr(sum_rem, currency="DA"))
        self.lbl_footer_info.setText(tr("versement.workspace.footer_count", count=count))

        # Update segmented filter chip counts across all loaded bons
        total_all = 0
        pending_count = 0
        surplus_count = 0
        paid_count = 0
        cancelled_count = 0
        type_counts = {"BON_C": 0, "BON_LIVRAISON": 0, "BON_CREDIT": 0, "BON_VERSEMENT": 0}
        for bon in self._all_bons:
            state = str(bon.get("Payment_State") or "").upper()
            if not state:
                if str(bon.get("Status") or "").upper() == "CANCELLED":
                    state = "CANCELLED"
                else:
                    rem = float(bon.get("Remaining_Amount") or 0.0)
                    paid = float(bon.get("Total_Paid") or 0.0)
                    tot = float(bon.get("Total_Amount_TTC") or 0.0)
                    state = "SURPLUS" if (paid - tot) > 0.01 else ("PAID" if rem <= 0.01 else ("PARTIAL" if paid > 0.01 else "UNPAID"))
            if state == "CANCELLED":
                cancelled_count += 1
                continue
            total_all += 1
            bt = str(bon.get("Bond_Type") or "").strip().upper()
            if bt in type_counts:
                type_counts[bt] += 1
            if state == "SURPLUS":
                surplus_count += 1
            elif state == "PAID":
                paid_count += 1
            else:
                pending_count += 1
        if hasattr(self, "_type_filter_btns"):
            self._type_filter_btns["ALL"].setText(
                tr("desks.caisse.desk.type_filter_all", count=len(self._all_bons))
            )
            for t_key in BON_TYPE_ORDER_ALL:
                cnt_t = sum(1 for x in self._all_bons if str(x.get("Bond_Type") or "BON_C").upper() == t_key)
                self._type_filter_btns[t_key].setText(
                    tr("desks.caisse.desk.type_chip_fmt", code=BON_TYPE_CODES[t_key], count=cnt_t)
                )

        self.btn_filter_all.setText(tr("versement.workspace.filter_all_count", count=total_all))
        if self.bond_type == "ALL":
            self.btn_filter_pc.setText(f"PC ({type_counts['BON_C']})")
            self.btn_filter_pl.setText(f"PL ({type_counts['BON_LIVRAISON']})")
            self.btn_filter_cr.setText(f"CR ({type_counts['BON_CREDIT']})")
            self.btn_filter_vrs.setText(f"Versement ({type_counts['BON_VERSEMENT']})")
        else:
            self.btn_filter_pending.setText(tr("versement.workspace.filter_pending_count", count=pending_count))
            if hasattr(self, "btn_filter_surplus"):
                self.btn_filter_surplus.setText(tr("desks.caisse.unified.filter_surplus", count=surplus_count))
            self.btn_filter_paid.setText(tr("versement.workspace.filter_paid_count", count=paid_count))
        if hasattr(self, "btn_filter_cancelled"):
            self.btn_filter_cancelled.setText(tr("versement.workspace.filter_cancelled_count", count=cancelled_count))

    def _populate_table(self) -> None:
        self.bons_table.setRowCount(0)
        has_rows = len(self._filtered_bons) > 0
        if hasattr(self, "bons_empty_state"):
            self.bons_table.setVisible(has_rows)
            self.bons_empty_state.setVisible(not has_rows)
        bold_font = QFont()
        bold_font.setBold(True)

        for row_idx, bon in enumerate(self._filtered_bons):
            self.bons_table.insertRow(row_idx)
            self.bons_table.setRowHeight(row_idx, 50)

            ord_num = str(bon.get("Order_Number") or f"#{bon.get('Order_ID', '')}")
            date_str = str(bon.get("Order_Date") or "")[:10]
            client_name = str(bon.get("Client_Name") or tr("versement.workspace.client_walkin"))
            phone = str(bon.get("Client_Phone") or "").strip()
            client_display = f"{client_name} ({phone})" if phone else client_name
            inv_raw = bon.get("Invoice_No")
            inv_no = str(inv_raw) if inv_raw else tr("versement.workspace.invoice_pending")

            total_ttc = float(bon.get("Total_Amount_TTC") or 0.0)
            total_paid = float(bon.get("Total_Paid") or 0.0)
            remaining = max(0.0, float(bon.get("Remaining_Amount") if bon.get("Remaining_Amount") is not None else max(0.0, total_ttc - total_paid)))
            surplus = max(0.0, float(bon.get("Surplus_Amount") if bon.get("Surplus_Amount") is not None else max(0.0, total_paid - total_ttc)))
            pay_count = int(bon.get("Payments_Count") or 0)

            if str(bon.get("Payment_State") or "").upper() == "CANCELLED" or str(bon.get("Status") or "").upper() == "CANCELLED":
                status_code = "CANCELLED"
                status_text = tr("versement.workspace.status_cancelled")
            elif surplus > 0.01:
                status_code = "SURPLUS"
                status_text = tr("desks.caisse.unified.badge_surplus_short")
            elif remaining <= 0.01:
                status_code = "PAID"
                if self.bond_type == "BON_VERSEMENT" and total_ttc > 0.0:
                    status_text = tr("versement.workspace.status_paid_pc")
                else:
                    status_text = tr("versement.workspace.status_paid")
            elif total_paid > 0.01:
                status_code = "PARTIAL"
                status_text = tr("versement.workspace.status_partial")
            else:
                status_code = "UNPAID"
                status_text = tr("versement.workspace.status_unpaid")

            it_num = QTableWidgetItem(ord_num)
            it_num.setTextAlignment(Qt.AlignCenter)
            it_num.setData(Qt.UserRole + 2, status_code)

            it_date = QTableWidgetItem(date_str)
            it_date.setTextAlignment(Qt.AlignCenter)
            it_date.setForeground(QColor("#475569"))

            it_client = QTableWidgetItem(client_display)
            it_client.setFont(bold_font)
            it_client.setToolTip(client_display)
            it_client.setTextAlignment((Qt.AlignRight if is_rtl() else Qt.AlignLeft) | Qt.AlignVCenter)

            if self.bond_type == "ALL":
                sk = str(bon.get("Stock_State") or "PENDING").upper()
                sk_lbl = (
                    tr("desks.caisse.unified.stock_dispatched")
                    if sk == "DISPATCHED"
                    else (tr("desks.caisse.unified.stock_partial_short") if sk == "PARTIAL" else tr("desks.caisse.unified.stock_pending"))
                )
                t_name = str(bon.get("Transporter_Name") or "").strip()
                col3_disp = f"{sk_lbl} • {t_name}" if t_name else sk_lbl
                it_inv = QTableWidgetItem(col3_disp)
                it_inv.setTextAlignment(Qt.AlignCenter)
                it_inv.setData(Qt.UserRole, sk)
                it_inv.setData(Qt.UserRole + 1, sk_lbl)
                it_inv.setData(Qt.UserRole + 2, t_name)
                if t_name:
                    it_inv.setToolTip(f"{sk_lbl} — {t_name}")
            elif self.bond_type == "BON_LIVRAISON":
                t_name = str(bon.get("Transporter_Name") or "").strip()
                t_phone = str(bon.get("Transporter_Phone") or "").strip()
                d_mode = str(bon.get("Delivery_Mode") or "").upper()
                d_addr = str(bon.get("Delivery_Address") or "").strip()
                d_phone = str(bon.get("Delivery_Phone") or "").strip()
                d_sched = str(bon.get("Delivery_Schedule_Type") or "").upper()
                d_req = str(bon.get("Delivery_Requested_At") or "").strip()[:16]
                d_notes = str(bon.get("Delivery_Notes") or "").strip()
                if t_name:
                    col3_disp = f"{t_name} ({t_phone})" if t_phone else t_name
                    col3_color = "#0E7471"
                elif d_mode == "WITH_DELIVERY":
                    sched_lbl = (
                        "Sur appel client"
                        if d_sched == "ON_CALL"
                        else ("Appel magasin" if d_sched == "ON_STORE_CALL" else d_req)
                    )
                    extra = " • ".join(p for p in (d_addr, sched_lbl, d_phone) if p)
                    col3_disp = extra or tr("desks.dispatch.transporter_unassigned")
                    col3_color = "#0E7471" if extra else "#94A3B8"
                else:
                    col3_disp = tr("desks.dispatch.sans_livraison")
                    col3_color = "#64748B"
                it_inv = QTableWidgetItem(col3_disp)
                it_inv.setTextAlignment(Qt.AlignCenter)
                it_inv.setForeground(QColor(col3_color))
                sched_tip_lbl = (
                    "Sur appel client"
                    if d_sched == "ON_CALL"
                    else ("Appel magasin" if d_sched == "ON_STORE_CALL" else d_req)
                )
                tip_lines = [p for p in (
                    f"Transporteur: {t_name} ({t_phone})" if t_name else "",
                    f"Adresse: {d_addr}" if d_addr else "",
                    f"Tél: {d_phone}" if d_phone else "",
                    f"Horaire: {sched_tip_lbl}" if sched_tip_lbl else "",
                    f"Notes: {d_notes}" if d_notes else "",
                ) if p]
                if tip_lines:
                    it_inv.setToolTip("\n".join(tip_lines))
                if t_name:
                    f_tr = QFont()
                    f_tr.setBold(True)
                    it_inv.setFont(f_tr)
            else:
                it_inv = QTableWidgetItem(inv_no)
                it_inv.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                if not inv_raw:
                    it_inv.setForeground(QColor("#64748B"))

            it_tot = QTableWidgetItem(format_money_ltr(total_ttc, currency="DA"))
            it_tot.setTextAlignment((Qt.AlignLeft if is_rtl() else Qt.AlignRight) | Qt.AlignVCenter)
            it_tot.setFont(bold_font)

            it_paid = QTableWidgetItem(format_money_ltr(total_paid, currency="DA"))
            it_paid.setTextAlignment((Qt.AlignLeft if is_rtl() else Qt.AlignRight) | Qt.AlignVCenter)
            it_paid.setFont(bold_font)
            it_paid.setForeground(QColor("#0E7471"))

            if surplus > 0.01:
                it_rem = QTableWidgetItem(f"+{format_money_ltr(surplus, currency='DA')}")
                it_rem.setForeground(QColor("#1D4ED8"))
            else:
                it_rem = QTableWidgetItem(format_money_ltr(remaining, currency="DA"))
                it_rem.setForeground(QColor("#D97706") if remaining > 0.01 else QColor("#16A34A"))
            it_rem.setTextAlignment((Qt.AlignLeft if is_rtl() else Qt.AlignRight) | Qt.AlignVCenter)
            it_rem.setFont(bold_font)

            it_status = QTableWidgetItem(status_text)
            it_status.setData(Qt.UserRole, status_code)
            it_status.setTextAlignment(Qt.AlignCenter)

            it_count = QTableWidgetItem(f"{pay_count}")
            it_count.setTextAlignment(Qt.AlignCenter)

            b_type_val = str(bon.get("Bond_Type") or self.bond_type or "BON_C").upper()
            it_type = QTableWidgetItem(BON_TYPE_CODES.get(b_type_val, b_type_val))
            it_type.setData(Qt.UserRole, b_type_val)
            it_type.setTextAlignment(Qt.AlignCenter)
            it_type.setToolTip(tr(f"desks.caisse.bond_types.{b_type_val}", default=b_type_val))

            self.bons_table.setItem(row_idx, 0, it_num)
            self.bons_table.setItem(row_idx, 1, it_type)
            self.bons_table.setItem(row_idx, 2, it_date)
            self.bons_table.setItem(row_idx, 3, it_client)
            self.bons_table.setItem(row_idx, 4, it_inv)
            self.bons_table.setItem(row_idx, 5, it_tot)
            self.bons_table.setItem(row_idx, 6, it_paid)
            self.bons_table.setItem(row_idx, 7, it_rem)
            self.bons_table.setItem(row_idx, 8, it_status)
            self.bons_table.setItem(row_idx, 9, it_count)

            # Rich tooltip exposes full details even when secondary columns hide on small screens
            row_tooltip = tr(
                "versement.workspace.row_tooltip",
                ord_num=ord_num,
                date=date_str,
                client=client_display,
                invoice=inv_no,
                count=pay_count,
                total=format_money(total_ttc),
                paid=format_money(total_paid),
                rem=format_money(remaining),
            )
            for item in (it_num, it_date, it_client, it_inv, it_tot, it_paid, it_rem, it_status, it_count):
                item.setToolTip(row_tooltip)

            # Direct per-row action buttons: '+ <Versement>' and 'Modifier'
            if not self.read_only:
                action_cell = QWidget()
                action_cell.setStyleSheet("background: transparent;")
                a_lay = QHBoxLayout(action_cell)
                a_lay.setContentsMargins(4, 4, 4, 4)
                a_lay.setSpacing(6)
                a_lay.setAlignment(Qt.AlignVCenter)

                add_btn_lbl = tr(self._add_button_key) if self._add_button_key else self._add_button_text
                btn_add = QPushButton(tr("versement.workspace.btn_row_add_fmt", label=add_btn_lbl))
                btn_add.setObjectName("btn_row_add")
                btn_add.setFixedHeight(28)
                btn_add.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                btn_add.setCursor(Qt.PointingHandCursor)
                btn_add.setIcon(get_duotone_icon("payment_white", 16))
                btn_add.setIconSize(QSize(14, 14))
                btn_add.setEnabled(remaining > 0.01)
                if remaining > 0.01:
                    btn_add.setToolTip(tr("versement.workspace.btn_row_add_tip_open"))
                elif total_ttc > 0.0:
                    btn_add.setToolTip(tr("versement.workspace.btn_row_add_tip_paid"))
                else:
                    btn_add.setToolTip(tr("versement.workspace.btn_row_add_tip_zero"))
                btn_add.setStyleSheet(
                    """
                    QPushButton#btn_row_add {
                        background-color: #0E7471;
                        border: 1px solid #0E7471;
                        border-radius: 5px;
                        color: #FFFFFF;
                        font-size: 11px;
                        font-weight: 700;
                        padding: 0px 10px;
                        min-height: 26px;
                        max-height: 26px;
                    }
                    QPushButton#btn_row_add:hover:enabled { background-color: #0A5C59; border-color: #0A5C59; }
                    QPushButton#btn_row_add:disabled {
                        background-color: #F1F5F9;
                        color: #475569;
                        border: 1px solid #CBD5E1;
                    }
                    """
                )
                btn_add.clicked.connect(lambda _=False, b=bon: self.open_add_payment_for_bon(b))

                btn_edit = QPushButton(tr("versement.workspace.btn_row_edit"))
                btn_edit.setObjectName("btn_row_edit")
                btn_edit.setFixedHeight(28)
                btn_edit.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
                btn_edit.setCursor(Qt.PointingHandCursor)
                btn_edit.setIcon(get_duotone_icon("edit", 14))
                btn_edit.setIconSize(QSize(14, 14))
                btn_edit.setToolTip(tr("versement.workspace.btn_row_edit_tip"))
                btn_edit.setStyleSheet(
                    """
                    QPushButton#btn_row_edit {
                        background-color: #FFFFFF;
                        border: 1px solid #CBD5E1;
                        border-radius: 5px;
                        color: #334155;
                        font-size: 11px;
                        font-weight: 600;
                        padding: 0px 10px;
                        min-height: 26px;
                        max-height: 26px;
                    }
                    QPushButton#btn_row_edit:hover {
                        border-color: #94A3B8;
                        color: #0F172A;
                        background-color: #F8FAFC;
                    }
                    """
                )
                btn_edit.clicked.connect(lambda _=False, b=bon: self.open_manage_payments_for_bon(b))

                btn_edit_products = QPushButton(tr("versement.workspace.btn_row_products"))
                btn_edit_products.setObjectName("btn_row_edit_products")
                btn_edit_products.setIcon(get_duotone_icon("box_product", 14))
                btn_edit_products.setIconSize(QSize(14, 14))
                btn_edit_products.setFixedHeight(28)
                btn_edit_products.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
                btn_edit_products.setCursor(Qt.PointingHandCursor)
                btn_edit_products.setToolTip(tr("versement.workspace.btn_row_products_tip"))
                btn_edit_products.setStyleSheet(
                    """
                    QPushButton#btn_row_edit_products {
                        background-color: #FFFFFF;
                        border: 1px solid #0E7471;
                        border-radius: 5px;
                        color: #0E7471;
                        font-size: 11px;
                        font-weight: 700;
                        padding: 0px 8px;
                        min-height: 26px;
                        max-height: 26px;
                    }
                    QPushButton#btn_row_edit_products:hover {
                        background-color: #CCFBF1;
                    }
                    """
                )
                btn_edit_products.clicked.connect(lambda _=False, b=bon: self.open_edit_products_for_bon(b))

                if self.bond_type == "BON_VERSEMENT" and total_ttc > 0.0 and remaining <= 0.01:
                    btn_pc_pdf = QPushButton(tr("versement.workspace.btn_row_pc_pdf"))
                    btn_pc_pdf.setObjectName("btn_row_pc_pdf")
                    btn_pc_pdf.setFixedHeight(28)
                    btn_pc_pdf.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                    btn_pc_pdf.setCursor(Qt.PointingHandCursor)
                    btn_pc_pdf.setIcon(get_duotone_icon("print_white", 14))
                    btn_pc_pdf.setIconSize(QSize(14, 14))
                    btn_pc_pdf.setToolTip(tr("versement.workspace.btn_row_pc_pdf_tip"))
                    btn_pc_pdf.setStyleSheet(
                        """
                        QPushButton#btn_row_pc_pdf {
                            background-color: #15803D;
                            border: 1px solid #15803D;
                            border-radius: 5px;
                            color: #FFFFFF;
                            font-size: 11px;
                            font-weight: 700;
                            padding: 0px 10px;
                            min-height: 26px;
                            max-height: 26px;
                        }
                        QPushButton#btn_row_pc_pdf:hover { background-color: #166534; border-color: #166534; }
                        """
                    )
                    btn_pc_pdf.clicked.connect(lambda _=False, b=bon: self.export_pc_pdf_for_bon(b))
                    a_lay.addWidget(btn_pc_pdf)
                else:
                    a_lay.addWidget(btn_add)
                a_lay.addWidget(btn_edit)
                a_lay.addWidget(btn_edit_products)
                self.bons_table.setCellWidget(row_idx, 10, action_cell)

        if self.read_only:
            self.bons_table.setColumnHidden(10, True)
        self._adjust_table_columns()

    def _on_bon_selection_changed(self) -> None:
        if not hasattr(self, "stage_bar"):
            return
        row = self.bons_table.currentRow()
        if 0 <= row < len(self._filtered_bons):
            self.stage_bar.update_from_bon(self._filtered_bons[row])
        else:
            self.stage_bar.clear()

    def _on_row_double_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._filtered_bons):
            bon = self._filtered_bons[row]
            if self.read_only:
                from ui.widgets.versement.bon_unified_detail_dialog import BonUnifiedDetailDialog

                dlg = BonUnifiedDetailDialog(
                    data_manager=self.data_manager,
                    bon_data=bon,
                    current_user=self.current_user,
                    read_only=True,
                    initial_tab=0,
                    parent=self,
                )
                dlg.exec()
                if getattr(dlg, "has_changes", False):
                    self.refresh_bons()
                    self.paymentUpdated.emit(int(bon.get("Order_ID") or 0))
                return
            self.open_manage_payments_for_bon(bon)

    def open_add_payment_for_bon(self, bon_data: Dict[str, Any]) -> bool:
        add_title = tr(self._add_dialog_title_key) if self._add_dialog_title_key else self._add_dialog_title
        dlg = BonPaymentAddDialog(
            data_manager=self.data_manager,
            bon_data=bon_data,
            current_user=self.current_user,
            dialog_title=add_title,
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted:
            order_id = int(bon_data.get("Order_ID") or 0)
            self.refresh_bons()
            self.paymentUpdated.emit(order_id)
            res = getattr(dlg, "result_data", None) or {}
            if (
                self.bond_type == "BON_VERSEMENT"
                and float(res.get("remaining_amount") if res.get("remaining_amount") is not None else 1.0) <= 0.01
            ):
                from PySide6.QtWidgets import QMessageBox
                reply = QMessageBox.question(
                    self,
                    tr("versement.workspace.msg_pc_title"),
                    tr(
                        "versement.workspace.msg_pc_body",
                        order_ref=bon_data.get("Order_Number") or order_id,
                    ),
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.Yes,
                )
                if reply == QMessageBox.Yes:
                    self.export_pc_pdf_for_bon(bon_data)
            return True
        return False

    def export_pc_pdf_for_bon(self, bon_data: Dict[str, Any]) -> None:
        """Exports a completed Versement bon directly as a Paiement Complet (PC) PDF."""
        from ui.widgets.appliance_desks.bon_pdf_export import export_order_bon_to_pdf
        pc_payload = dict(bon_data or {})
        pc_payload["Bond_Type"] = "BON_C"
        export_order_bon_to_pdf(self.data_manager, pc_payload, parent_widget=self)

    def open_manage_payments_for_bon(self, bon_data: Dict[str, Any]) -> bool:
        order_id = int(bon_data.get("Order_ID") or 0)
        manage_title = tr(self._manage_dialog_title_key) if self._manage_dialog_title_key else self._manage_dialog_title
        dlg = BonPaymentsManageDialog(
            data_manager=self.data_manager,
            order_id=order_id,
            current_user=self.current_user,
            dialog_title=manage_title,
            parent=self,
        )
        dlg.exec()
        if dlg.has_changes:
            self.refresh_bons()
            self.paymentUpdated.emit(order_id)
            return True
        return False

    def open_edit_products_for_bon(self, bon_data: Dict[str, Any]) -> bool:
        order_id = int(bon_data.get("Order_ID") or 0)
        dlg = BonProductsEditDialog(
            data_manager=self.data_manager,
            bon_data=bon_data,
            current_user=self.current_user,
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted and dlg.has_changes:
            self.refresh_bons()
            self.paymentUpdated.emit(order_id)
            return True
        return False
