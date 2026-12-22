# -*- coding: utf-8 -*-
"""
Treasury & Multi-Method Cashbook Workspace (`Page 19 : Trésorerie`).
Displays live balances across Cash, BaridiMob, TPE, and CCP, the complete unified
financial journal (Bureaux Caisse, Versements, Livraison, POS & Manual Entries),
and provides Entrée (دخول), Sortie (خروج), and Transfert Interne operations.
"""

import csv
import logging
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QDate, QEvent, QObject, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QButtonGroup,
    QComboBox,
    QDateEdit,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money, format_money_ltr
from ui.icons import get_duotone_icon
from ui.navigation_permissions import has_permission
from .treasury_accounts_dialog import TreasuryAccountsDialog
from .treasury_dialogs import (
    PAYMENT_METHOD_TILES,
    TreasuryMovementDetailsDialog,
    TreasuryOperationDialog,
    TreasuryTransferDialog,
    _resolve_treasury_manager,
)
from ui.widgets.flow_layout import FlowLayout
from ui.widgets.payment_account_selector import fetch_treasury_accounts, format_account_label

try:
    import qtawesome as qta
except ImportError:
    qta = None

logger = logging.getLogger("StockLam.UI.TreasuryTab")


class TreasuryDirectionDelegate(QStyledItemDelegate):
    """Pill badge delegate for Entrée / Sortie / Transfert direction column."""

    _STYLES = {
        "IN": (QColor("#DCFCE7"), QColor("#15803D")),
        "OUT": (QColor("#FEE2E2"), QColor("#B91C1C")),
        "TRANSFER": (QColor("#DBEAFE"), QColor("#1D4ED8")),
        "Entrée": (QColor("#DCFCE7"), QColor("#15803D")),
        "Sortie": (QColor("#FEE2E2"), QColor("#B91C1C")),
        "Transfert": (QColor("#DBEAFE"), QColor("#1D4ED8")),
    }

    def paint(self, painter: QPainter, option, index) -> None:
        text = str(index.data(Qt.DisplayRole) or "").strip()
        dir_code = str(index.data(Qt.UserRole) or "").strip().upper()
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
            font.setPointSize(9)
            font.setBold(True)
            painter.setFont(font)
            fm = QFontMetrics(font)

            if dir_code in ("TRANSFER", "IN", "OUT"):
                key = dir_code
            else:
                key = "Transfert" if "Transfert" in text else ("Entrée" if "Entrée" in text else "Sortie")
            fill_col, text_col = self._STYLES.get(key, (QColor("#F1F5F9"), QColor("#475569")))
            pill_w = min(option.rect.width() - 10, fm.horizontalAdvance(text) + 18)
            pill_h = 22
            pill_x = option.rect.x() + (option.rect.width() - pill_w) // 2
            pill_y = option.rect.y() + (option.rect.height() - pill_h) // 2
            pill_rect = QRect(pill_x, pill_y, pill_w, pill_h)

            painter.setPen(Qt.NoPen)
            painter.setBrush(fill_col)
            painter.drawRoundedRect(pill_rect, 11, 11)

            painter.setPen(text_col)
            painter.drawText(pill_rect, Qt.AlignCenter, text)

        painter.restore()


class TreasuryTab(QWidget):
    """Main Trésorerie page for live multi-method balances, full journal, and Entrée/Sortie."""

    movementRecorded = Signal()
    accountsUpdated = Signal()

    def __init__(
        self,
        data_manager: Any = None,
        current_user: Optional[Dict[str, Any]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.current_user = current_user or (getattr(data_manager, "current_user", None) or {})
        self._treasury_mgr = _resolve_treasury_manager(data_manager)

        self._snapshot: Dict[str, Any] = {
            "total_balance": 0.0,
            "balances_by_method": {m: 0.0 for m, _, _ in PAYMENT_METHOD_TILES},
            "balances_by_account": {m: 0.0 for m, _, _ in PAYMENT_METHOD_TILES},
            "accounts": [],
            "method_summaries": [],
            "account_summaries": [],
            "movements": [],
            "total_count": 0,
            "filtered_count": 0,
            "period_in": 0.0,
            "period_out": 0.0,
            "period_net": 0.0,
        }
        self._account_pills_group = QButtonGroup(self)
        self._account_pills_group.setExclusive(True)
        self._account_pill_buttons: Dict[str, QPushButton] = {}
        self._active_direction = "ALL"
        self._active_method = "ALL"

        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.refresh_data()

    def _init_ui(self) -> None:
        self.setObjectName("TreasuryWorkspace")
        self.setStyleSheet(
            """
            QWidget#TreasuryWorkspace {
                background-color: #F8FAFC;
                color: #0F172A;
            }
            QWidget#TreasuryWorkspace QLabel {
                border: none;
                background: transparent;
            }
            QFrame#TreasuryHeaderCard, QFrame#TreasuryStatCard, QFrame#TreasuryTableCard, QFrame#TreasurySummaryCard {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }
            QFrame#TreasuryToolbar {
                background-color: #FFFFFF;
                border: none;
                border-bottom: 1px solid #E2E8F0;
                border-top-left-radius: 10px;
                border-top-right-radius: 10px;
            }
            QFrame#TreasuryPeriodStrip {
                background-color: #F8FAFC;
                border: none;
                border-bottom: 1px solid #E2E8F0;
            }
            QFrame#TreasuryFooter {
                background-color: #F8FAFC;
                border: none;
                border-top: 1px solid #E2E8F0;
                border-bottom-left-radius: 10px;
                border-bottom-right-radius: 10px;
            }
            QLineEdit#TreasurySearchInput, QComboBox#TreasuryPeriodCombo,
            QComboBox#TreasuryAccountFilterCombo, QDateEdit#TreasuryDateInput {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 5px 10px;
                min-height: 22px;
                font-size: 12.5px;
                color: #0F172A;
            }
            QComboBox#TreasuryPeriodCombo, QComboBox#TreasuryAccountFilterCombo, QDateEdit#TreasuryDateInput {
                padding: 5px 28px 5px 10px;
            }
            QWidget[rtl="true"] QComboBox#TreasuryPeriodCombo,
            QWidget[rtl="true"] QComboBox#TreasuryAccountFilterCombo,
            QWidget[rtl="true"] QDateEdit#TreasuryDateInput {
                padding: 5px 10px 5px 28px;
            }
            QComboBox#TreasuryPeriodCombo::drop-down,
            QComboBox#TreasuryAccountFilterCombo::drop-down,
            QDateEdit#TreasuryDateInput::drop-down {
                subcontrol-origin: border;
                subcontrol-position: center right;
                width: 26px;
                border: none;
                background: transparent;
            }
            QWidget[rtl="true"] QComboBox#TreasuryPeriodCombo::drop-down,
            QWidget[rtl="true"] QComboBox#TreasuryAccountFilterCombo::drop-down,
            QWidget[rtl="true"] QDateEdit#TreasuryDateInput::drop-down {
                subcontrol-position: center left;
            }
            QLineEdit#TreasurySearchInput:focus, QComboBox#TreasuryPeriodCombo:focus,
            QComboBox#TreasuryAccountFilterCombo:focus, QDateEdit#TreasuryDateInput:focus {
                border: 1.5px solid #0E7471;
            }
            QTableWidget#TreasuryTable {
                background-color: #FFFFFF;
                border: none;
                gridline-color: transparent;
                alternate-background-color: #F8FAFC;
                selection-background-color: #E6F4F1;
                selection-color: #0F172A;
            }
            QTableWidget#TreasuryTable::item {
                padding: 4px 8px;
                border-bottom: 1px solid #F1F5F9;
                color: #0F172A;
            }
            QTableWidget#TreasuryTable QHeaderView::section {
                background-color: #F8FAFC;
                color: #475569;
                font-weight: 700;
                font-size: 11px;
                padding: 6px 8px;
                border: none;
                border-bottom: 2px solid #0E7471;
                border-right: 1px solid #F1F5F9;
            }
            QTabWidget#TreasurySubTabs::pane {
                border: none;
                background: transparent;
            }
            QTabWidget#TreasurySubTabs QTabBar::tab {
                background: transparent;
                color: #64748B;
                font-size: 13px;
                font-weight: 700;
                padding: 8px 16px;
                border: none;
                border-bottom: 2px solid transparent;
            }
            QTabWidget#TreasurySubTabs QTabBar::tab:selected {
                color: #0E7471;
                border-bottom: 2.5px solid #0E7471;
            }
            QTabWidget#TreasurySubTabs QTabBar::tab:hover:!selected {
                color: #0F172A;
            }
            """
        )

        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(16, 14, 16, 14)
        self._root_layout.setSpacing(10)

        # 1. Header Card with Canonical Action Buttons
        self.header_card = QFrame()
        self.header_card.setObjectName("TreasuryHeaderCard")
        self._hdr_lay = QHBoxLayout(self.header_card)
        self._hdr_lay.setContentsMargins(14, 10, 14, 10)
        self._hdr_lay.setSpacing(8)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(get_duotone_icon("treasury", 26).pixmap(26, 26))
        self._hdr_lay.addWidget(icon_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.lbl_title = QLabel("Trésorerie & Journal de Caisse")
        self.lbl_title.setStyleSheet("font-size: 17px; font-weight: 700; color: #0F172A;")
        self.lbl_title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.lbl_subtitle = QLabel(
            "Solde actuel par mode de paiement, historique complet des flux Caisse et opérations Entrée / Sortie"
        )
        self.lbl_subtitle.setStyleSheet("font-size: 12px; color: #64748B;")
        self.lbl_subtitle.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        title_col.addWidget(self.lbl_title)
        title_col.addWidget(self.lbl_subtitle)
        self._hdr_lay.addLayout(title_col, 1)

        self.btn_entry = QPushButton("+ Entrée")
        self.btn_entry.setObjectName("BtnTreasuryEntry")
        self.btn_entry.setFixedHeight(34)
        self.btn_entry.setCursor(Qt.PointingHandCursor)
        self.btn_entry.setIcon(get_duotone_icon("payment_white", 16))
        self.btn_entry.setIconSize(QSize(15, 15))
        self.btn_entry.setToolTip("Enregistrer une Entrée d'argent (دخول / Alimentation)")
        self.btn_entry.setStyleSheet(
            """
            QPushButton#BtnTreasuryEntry {
                background-color: #0E7471; border: none; border-radius: 6px;
                color: #FFFFFF; font-size: 12.5px; font-weight: 700; padding: 0 14px;
            }
            QPushButton#BtnTreasuryEntry:hover { background-color: #0A5C59; }
            """
        )
        self.btn_entry.clicked.connect(lambda: self.open_operation_dialog("IN"))
        self._hdr_lay.addWidget(self.btn_entry)

        self.btn_exit = QPushButton("- Sortie")
        self.btn_exit.setObjectName("BtnTreasuryExit")
        self.btn_exit.setFixedHeight(34)
        self.btn_exit.setCursor(Qt.PointingHandCursor)
        self.btn_exit.setToolTip("Enregistrer une Sortie d'argent (خروج / Dépense / Retrait)")
        self.btn_exit.setStyleSheet(
            """
            QPushButton#BtnTreasuryExit {
                background-color: #FFFFFF; border: 1.5px solid #DC2626; border-radius: 6px;
                color: #DC2626; font-size: 12.5px; font-weight: 700; padding: 0 14px;
            }
            QPushButton#BtnTreasuryExit:hover { background-color: #FEF2F2; border-color: #B91C1C; }
            """
        )
        self.btn_exit.clicked.connect(lambda: self.open_operation_dialog("OUT"))
        self._hdr_lay.addWidget(self.btn_exit)

        self.btn_transfer = QPushButton("⇄ Transfert")
        self.btn_transfer.setObjectName("BtnTreasuryTransfer")
        self.btn_transfer.setFixedHeight(34)
        self.btn_transfer.setCursor(Qt.PointingHandCursor)
        self.btn_transfer.setToolTip("Transfert interne entre modes de paiement (ex : Cash → CCP)")
        self.btn_transfer.setStyleSheet(
            """
            QPushButton#BtnTreasuryTransfer {
                background-color: #FFFFFF; border: 1.5px solid #0E7471; border-radius: 6px;
                color: #0E7471; font-size: 12.5px; font-weight: 700; padding: 0 12px;
            }
            QPushButton#BtnTreasuryTransfer:hover { background-color: #E6F4F1; }
            """
        )
        self.btn_transfer.clicked.connect(self.open_transfer_dialog)
        self._hdr_lay.addWidget(self.btn_transfer)

        self.btn_accounts = QPushButton("CCP / TPE")
        self.btn_accounts.setObjectName("BtnTreasuryAccounts")
        self.btn_accounts.setFixedHeight(34)
        self.btn_accounts.setCursor(Qt.PointingHandCursor)
        self.btn_accounts.setIcon(get_duotone_icon("pay_ccp", 15))
        self.btn_accounts.setIconSize(QSize(15, 15))
        self.btn_accounts.setStyleSheet(
            """
            QPushButton#BtnTreasuryAccounts {
                background-color: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 6px;
                color: #334155; font-size: 12px; font-weight: 700; padding: 0 12px;
            }
            QPushButton#BtnTreasuryAccounts:hover { background-color: #F8FAFC; border-color: #0E7471; color: #0E7471; }
            """
        )
        self.btn_accounts.clicked.connect(self.open_accounts_dialog)
        self._hdr_lay.addWidget(self.btn_accounts)

        self.btn_export = QPushButton("Exporter CSV")
        self.btn_export.setObjectName("BtnTreasuryExport")
        self.btn_export.setFixedHeight(34)
        self.btn_export.setCursor(Qt.PointingHandCursor)
        self.btn_export.setIcon(get_duotone_icon("export", 15))
        self.btn_export.setIconSize(QSize(15, 15))
        self.btn_export.setToolTip("Exporter les mouvements affichés au format CSV")
        self.btn_export.setStyleSheet(
            """
            QPushButton#BtnTreasuryExport {
                background-color: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 6px;
                color: #334155; font-size: 12px; font-weight: 600; padding: 0 12px;
            }
            QPushButton#BtnTreasuryExport:hover { background-color: #F8FAFC; border-color: #94A3B8; }
            """
        )
        self.btn_export.clicked.connect(self.export_csv)
        self._hdr_lay.addWidget(self.btn_export)

        self.btn_refresh = QPushButton("Actualiser")
        self.btn_refresh.setObjectName("BtnTreasuryRefresh")
        self.btn_refresh.setFixedHeight(34)
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.setIcon(get_duotone_icon("refresh", 15))
        self.btn_refresh.setIconSize(QSize(15, 15))
        self.btn_refresh.setToolTip("Actualiser les soldes et mouvements (F5 / Ctrl+R)")
        self.btn_refresh.setStyleSheet(
            """
            QPushButton#BtnTreasuryRefresh {
                background-color: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 6px;
                color: #334155; font-size: 12px; font-weight: 600; padding: 0 12px;
            }
            QPushButton#BtnTreasuryRefresh:hover { background-color: #F8FAFC; border-color: #94A3B8; }
            """
        )
        self.btn_refresh.clicked.connect(self.refresh_data)
        self._hdr_lay.addWidget(self.btn_refresh)
        self._root_layout.addWidget(self.header_card)

        # 2. Live Balances Grid (Total + Cash + BaridiMob + TPE + CCP)
        self.kpi_grid = QGridLayout()
        self.kpi_grid.setSpacing(10)
        self.lbl_bal_total, self.card_total, self.lbl_bal_total_title = self._build_balance_card(
            "Solde Total Actuel", "0,00 DA", "#0E7471", "treasury", is_hero=True
        )
        self.lbl_bal_cash, self.card_cash, self.lbl_bal_cash_title = self._build_balance_card(
            "Caisse / Cash (Espèces)", "0,00 DA", "#0F172A", "pay_cash"
        )
        self.lbl_bal_baridimob, self.card_baridimob, self.lbl_bal_baridimob_title = self._build_balance_card(
            "BaridiMob", "0,00 DA", "#0F172A", "pay_baridimob"
        )
        self.lbl_bal_tpe, self.card_tpe, self.lbl_bal_tpe_title = self._build_balance_card(
            "TPE (Carte)", "0,00 DA", "#0F172A", "pay_tpe"
        )
        self.lbl_bal_ccp, self.card_ccp, self.lbl_bal_ccp_title = self._build_balance_card(
            "CCP", "0,00 DA", "#0F172A", "pay_ccp"
        )
        self._balance_labels = {
            "Cash": self.lbl_bal_cash,
            "BaridiMob": self.lbl_bal_baridimob,
            "TPE": self.lbl_bal_tpe,
            "CCP": self.lbl_bal_ccp,
        }
        self._kpi_cards = [
            self.card_total,
            self.card_cash,
            self.card_baridimob,
            self.card_tpe,
            self.card_ccp,
        ]
        self._kpi_compact_grid: Optional[bool] = None
        self._apply_kpi_grid(compact=False)
        self._root_layout.addLayout(self.kpi_grid)

        # 2b. Compact Multi-CCP / Multi-TPE Per-Account Pill Strip (hidden when <= 1 CCP and <= 1 TPE = ZERO noise)
        self.account_pills_bar = QFrame()
        self.account_pills_bar.setObjectName("TreasuryAccountPillsBar")
        self.account_pills_bar.setStyleSheet(
            """
            QFrame#TreasuryAccountPillsBar {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
            """
        )
        self._account_pills_layout = FlowLayout(self.account_pills_bar, margin=8, h_spacing=8, v_spacing=6)
        self.account_pills_bar.setVisible(False)
        self._root_layout.addWidget(self.account_pills_bar)

        # 3. Sub-tabs (Journal & Opérations | Synthèse par Mode de Paiement)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("TreasurySubTabs")
        self.tabs.setDocumentMode(True)

        self.page_journal = self._build_journal_page()
        self.page_summary = self._build_summary_page()

        show_journal = not self.current_user or has_permission(self.current_user, "tab_treasury_journal")
        show_summary = not self.current_user or has_permission(self.current_user, "tab_treasury_balances")
        if show_journal or not show_summary:
            self.tabs.addTab(self.page_journal, "1. Journal & Opérations")
        if show_summary:
            self.tabs.addTab(self.page_summary, "2. Synthèse par Mode de Paiement")

        self._root_layout.addWidget(self.tabs, 1)

        # Shortcuts
        self._shortcut_f5 = QShortcut(QKeySequence(Qt.Key_F5), self)
        self._shortcut_f5.setContext(Qt.WidgetWithChildrenShortcut)
        self._shortcut_f5.activated.connect(self.refresh_data)

        self._shortcut_ctrl_r = QShortcut(QKeySequence("Ctrl+R"), self)
        self._shortcut_ctrl_r.setContext(Qt.WidgetWithChildrenShortcut)
        self._shortcut_ctrl_r.activated.connect(self.refresh_data)

        self._shortcut_esc = QShortcut(QKeySequence(Qt.Key_Escape), self)
        self._shortcut_esc.setContext(Qt.WidgetWithChildrenShortcut)
        self._shortcut_esc.activated.connect(self._reset_filters)

    def _build_balance_card(
        self,
        title: str,
        value_text: str,
        value_color: str,
        icon_name: str,
        is_hero: bool = False,
    ) -> tuple[QLabel, QFrame]:
        card = QFrame()
        card.setObjectName("TreasuryStatCard")
        card.setMinimumWidth(130)
        card.setFixedHeight(74)
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        if is_hero:
            card.setStyleSheet(
                """
                QFrame#TreasuryStatCard {
                    background-color: #F0FDFA;
                    border: 1.5px solid #0E7471;
                    border-radius: 10px;
                }
                """
            )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(3)

        top = QHBoxLayout()
        top.setSpacing(6)
        ic = QLabel()
        ic.setPixmap(get_duotone_icon(icon_name, 16).pixmap(16, 16))
        lbl_name = QLabel(title)
        lbl_name.setAlignment(Qt.AlignLeading | Qt.AlignVCenter)
        lbl_name.setStyleSheet(
            f"font-size: 11px; font-weight: 700; color: {'#0E7471' if is_hero else '#64748B'};"
        )
        top.addWidget(ic)
        top.addWidget(lbl_name)
        top.addStretch(1)
        lay.addLayout(top)

        lbl_val = QLabel(value_text)
        lbl_val.setAlignment(Qt.AlignLeading | Qt.AlignVCenter)
        lbl_val.setStyleSheet(f"font-size: 17px; font-weight: 800; color: {value_color};")
        lay.addWidget(lbl_val)
        return lbl_val, card, lbl_name

    def _create_chip(self, label: str, code: str, group: QButtonGroup, callback, checked: bool = False) -> QPushButton:
        btn = QPushButton(label)
        btn.setObjectName("TreasuryFilterChip")
        btn.setCheckable(True)
        btn.setChecked(checked)
        btn.setMinimumHeight(36)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setStyleSheet(
            """
            QPushButton#TreasuryFilterChip {
                background-color: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 6px;
                color: #334155; font-size: 11.5px; font-weight: 600; padding: 5px 12px;
            }
            QPushButton#TreasuryFilterChip:checked {
                background-color: #CCFBF1; border: 1.5px solid #0E7471;
                color: #0E7471; font-weight: 700;
            }
            QPushButton#TreasuryFilterChip:hover:!checked {
                background-color: #F8FAFC; border-color: #94A3B8;
            }
            """
        )
        btn.clicked.connect(lambda _=False, c=code: callback(c))
        group.addButton(btn)
        return btn

    def _build_journal_page(self) -> QWidget:
        page = QWidget()
        p_lay = QVBoxLayout(page)
        p_lay.setContentsMargins(0, 4, 0, 0)
        p_lay.setSpacing(0)

        card = QFrame()
        card.setObjectName("TreasuryTableCard")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(0, 0, 0, 0)
        c_lay.setSpacing(0)

        # Toolbar (Search + Direction Chips + Method Chips + Period)
        toolbar = QFrame()
        toolbar.setObjectName("TreasuryToolbar")
        tb_root = QVBoxLayout(toolbar)
        tb_root.setContentsMargins(12, 8, 12, 8)
        tb_root.setSpacing(8)

        row1 = QBoxLayout(QBoxLayout.LeftToRight)
        row1.setSpacing(8)
        self._tb_row1 = row1

        self.txt_search = QLineEdit()
        self.txt_search.setObjectName("TreasurySearchInput")
        self.txt_search.setMinimumHeight(36)
        self.txt_search.setClearButtonEnabled(True)
        self.txt_search.setPlaceholderText("Rechercher par réf., motif, tiers, client, opérateur...")
        if qta:
            self.txt_search.addAction(qta.icon("fa5s.search", color="#94A3B8"), QLineEdit.LeadingPosition)
        self.txt_search.textChanged.connect(self._on_filter_changed)
        row1.addWidget(self.txt_search, 1)

        self.cbo_period = QComboBox()
        self.cbo_period.setObjectName("TreasuryPeriodCombo")
        self.cbo_period.setMinimumHeight(36)
        self.cbo_period.addItem("Tout l'historique", "ALL")
        self.cbo_period.addItem("Aujourd'hui", "TODAY")
        self.cbo_period.addItem("7 derniers jours", "WEEK")
        self.cbo_period.addItem("Ce mois", "MONTH")
        self.cbo_period.addItem("Période personnalisée", "CUSTOM")
        self.cbo_period.currentIndexChanged.connect(self._on_period_changed)
        row1.addWidget(self.cbo_period)

        self.custom_dates_box = QWidget()
        cd_lay = QHBoxLayout(self.custom_dates_box)
        cd_lay.setContentsMargins(0, 0, 0, 0)
        cd_lay.setSpacing(4)
        self.dt_from = QDateEdit(QDate.currentDate().addDays(-30))
        self.dt_from.setObjectName("TreasuryDateInput")
        self.dt_from.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.dt_from.setMinimumWidth(148)
        self.dt_from.setCalendarPopup(True)
        self.dt_from.setDisplayFormat("yyyy-MM-dd")
        self.dt_from.dateChanged.connect(self._on_filter_changed)
        self.dt_to = QDateEdit(QDate.currentDate())
        self.dt_to.setObjectName("TreasuryDateInput")
        self.dt_to.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.dt_to.setMinimumWidth(148)
        self.dt_to.setCalendarPopup(True)
        self.dt_to.setDisplayFormat("yyyy-MM-dd")
        self.dt_to.dateChanged.connect(self._on_filter_changed)
        self.lbl_from = QLabel("Du")
        cd_lay.addWidget(self.lbl_from)
        cd_lay.addWidget(self.dt_from)
        self.lbl_to = QLabel("Au")
        cd_lay.addWidget(self.lbl_to)
        cd_lay.addWidget(self.dt_to)
        self.custom_dates_box.setVisible(False)
        row1.addWidget(self.custom_dates_box)
        tb_root.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(6)
        self.dir_group = QButtonGroup(self)
        self.dir_group.setExclusive(True)
        self.btn_dir_all = self._create_chip("Tous", "ALL", self.dir_group, self._set_direction_filter, checked=True)
        self.btn_dir_in = self._create_chip("Entrées (+)", "IN", self.dir_group, self._set_direction_filter)
        self.btn_dir_out = self._create_chip("Sorties (-)", "OUT", self.dir_group, self._set_direction_filter)
        self.btn_dir_trf = self._create_chip("Transferts", "TRANSFER", self.dir_group, self._set_direction_filter)
        for b in (self.btn_dir_all, self.btn_dir_in, self.btn_dir_out, self.btn_dir_trf):
            row2.addWidget(b)

        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        sep.setStyleSheet("color: #E2E8F0;")
        row2.addWidget(sep)

        self.method_filter_group = QButtonGroup(self)
        self.method_filter_group.setExclusive(True)
        self.method_filter_buttons: Dict[str, QPushButton] = {}
        for code, label in (("ALL", "Tous modes"), ("Cash", "Caisse / Cash"), ("BaridiMob", "BaridiMob"), ("TPE", "TPE"), ("CCP", "CCP")):
            btn = self._create_chip(label, code, self.method_filter_group, self._set_method_filter, checked=(code == "ALL"))
            self.method_filter_buttons[code] = btn
            row2.addWidget(btn)

        self.cbo_account_filter = QComboBox()
        self.cbo_account_filter.setObjectName("TreasuryAccountFilterCombo")
        self.cbo_account_filter.setMinimumHeight(36)
        self.cbo_account_filter.setMinimumWidth(160)
        self.cbo_account_filter.setVisible(False)
        self.cbo_account_filter.currentIndexChanged.connect(self._on_account_combo_changed)
        row2.addWidget(self.cbo_account_filter)
        row2.addStretch(1)
        tb_root.addLayout(row2)
        c_lay.addWidget(toolbar)

        # Period summary strip
        period_strip = QFrame()
        period_strip.setObjectName("TreasuryPeriodStrip")
        ps_lay = QHBoxLayout(period_strip)
        ps_lay.setContentsMargins(14, 6, 14, 6)
        ps_lay.setSpacing(18)

        self.lbl_period_in = QLabel("Entrées : +0,00 DA")
        self.lbl_period_in.setStyleSheet("font-size: 12px; font-weight: 700; color: #16A34A;")
        self.lbl_period_out = QLabel("Sorties : -0,00 DA")
        self.lbl_period_out.setStyleSheet("font-size: 12px; font-weight: 700; color: #DC2626;")
        self.lbl_period_net = QLabel("Flux net : 0,00 DA")
        self.lbl_period_net.setStyleSheet("font-size: 12px; font-weight: 800; color: #0F172A;")
        ps_lay.addWidget(self.lbl_period_in)
        ps_lay.addWidget(self.lbl_period_out)
        ps_lay.addWidget(self.lbl_period_net)
        ps_lay.addStretch(1)
        c_lay.addWidget(period_strip)

        # Movements Table
        self.table = QTableWidget(0, 10)
        self.table.setObjectName("TreasuryTable")
        self.table.setHorizontalHeaderLabels(
            [
                "Date / Heure",
                "Référence",
                "Sens",
                "Mode",
                "Origine / Catégorie",
                "Motif / Tiers",
                "Montant",
                "Solde",
                "Opérateur",
                "Actions",
            ]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.horizontalHeader().setFixedHeight(36)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setItemDelegateForColumn(2, TreasuryDirectionDelegate(self.table))
        self.table.installEventFilter(self)

        aligns = {
            0: Qt.AlignCenter,
            1: Qt.AlignLeft | Qt.AlignVCenter,
            2: Qt.AlignCenter,
            3: Qt.AlignCenter,
            4: Qt.AlignLeft | Qt.AlignVCenter,
            5: Qt.AlignLeft | Qt.AlignVCenter,
            6: Qt.AlignRight | Qt.AlignVCenter,
            7: Qt.AlignRight | Qt.AlignVCenter,
            8: Qt.AlignLeft | Qt.AlignVCenter,
            9: Qt.AlignCenter,
        }
        for col, al in aligns.items():
            if self.table.horizontalHeaderItem(col):
                self.table.horizontalHeaderItem(col).setTextAlignment(al)

        hdr = self.table.horizontalHeader()
        hdr.setMinimumSectionSize(60)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.Fixed)
        self.table.setColumnWidth(2, 92)
        hdr.setSectionResizeMode(3, QHeaderView.Fixed)
        self.table.setColumnWidth(3, 88)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.Interactive)
        self.table.setColumnWidth(5, 220)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(7, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(8, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(9, QHeaderView.Fixed)
        self.table.setColumnWidth(9, 170)

        self.table.cellDoubleClicked.connect(self._on_row_double_clicked)
        c_lay.addWidget(self.table, 1)

        # Empty State
        self.empty_state = QFrame()
        self.empty_state.setObjectName("TreasuryEmptyState")
        self.empty_state.setStyleSheet("QFrame#TreasuryEmptyState { background: #FFFFFF; border: none; }")
        es_lay = QVBoxLayout(self.empty_state)
        es_lay.setAlignment(Qt.AlignCenter)
        es_lay.setSpacing(10)

        es_icon = QLabel()
        es_icon.setAlignment(Qt.AlignCenter)
        es_icon.setPixmap(get_duotone_icon("treasury", 40).pixmap(40, 40))
        es_lay.addWidget(es_icon)

        self.es_title = QLabel("Aucun mouvement financier trouvé")
        self.es_title.setAlignment(Qt.AlignCenter)
        self.es_title.setStyleSheet("font-size: 14px; font-weight: 800; color: #0F172A;")
        es_lay.addWidget(self.es_title)

        self.es_desc = QLabel("Les règlements Caisse et vos opérations Entrée / Sortie apparaîtront ici.")
        self.es_desc.setAlignment(Qt.AlignCenter)
        self.es_desc.setStyleSheet("font-size: 12px; color: #64748B;")
        es_lay.addWidget(self.es_desc)

        self.btn_empty_reset = QPushButton("Réinitialiser les filtres")
        self.btn_empty_reset.setFixedHeight(32)
        self.btn_empty_reset.setCursor(Qt.PointingHandCursor)
        self.btn_empty_reset.setIcon(get_duotone_icon("refresh", 14))
        self.btn_empty_reset.setStyleSheet(
            "QPushButton { background: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 6px; padding: 0 12px; font-weight: 600; }"
        )
        self.btn_empty_reset.clicked.connect(self._reset_filters)
        es_lay.addWidget(self.btn_empty_reset, alignment=Qt.AlignCenter)
        self.empty_state.setVisible(False)
        c_lay.addWidget(self.empty_state, 1)

        # Footer
        footer = QFrame()
        footer.setObjectName("TreasuryFooter")
        f_lay = QHBoxLayout(footer)
        f_lay.setContentsMargins(14, 6, 14, 6)
        self.lbl_footer_info = QLabel("0 mouvement(s) affiché(s)")
        self.lbl_footer_info.setStyleSheet("font-size: 12px; font-weight: 600; color: #475569;")
        self.lbl_hints = QLabel("Double-clic : détails  •  F5 : actualiser  •  Échap : réinitialiser")
        self.lbl_hints.setStyleSheet("font-size: 11px; color: #94A3B8;")
        f_lay.addWidget(self.lbl_footer_info)
        f_lay.addStretch(1)
        f_lay.addWidget(self.lbl_hints)
        c_lay.addWidget(footer)

        p_lay.addWidget(card, 1)
        return page

    def _build_summary_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(10)

        card = QFrame()
        card.setObjectName("TreasurySummaryCard")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(0, 0, 0, 0)
        c_lay.setSpacing(0)

        self.summary_table = QTableWidget(0, 8)
        self.summary_table.setObjectName("TreasuryTable")
        self.summary_table.setHorizontalHeaderLabels(
            [
                "Mode de Paiement",
                "Solde Actuel",
                "Entrées Aujourd'hui",
                "Sorties Aujourd'hui",
                "Entrées Ce Mois",
                "Sorties Ce Mois",
                "Nb Mouvements",
                "Opérations Rapides",
            ]
        )
        self.summary_table.verticalHeader().setVisible(False)
        self.summary_table.verticalHeader().setDefaultSectionSize(52)
        self.summary_table.horizontalHeader().setFixedHeight(38)
        self.summary_table.setAlternatingRowColors(True)
        self.summary_table.setShowGrid(False)
        self.summary_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.summary_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        shdr = self.summary_table.horizontalHeader()
        shdr.setSectionResizeMode(0, QHeaderView.Stretch)
        for col in range(1, 7):
            shdr.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        shdr.setSectionResizeMode(7, QHeaderView.Fixed)
        self.summary_table.setColumnWidth(7, 210)

        self.summary_table.cellDoubleClicked.connect(self._on_summary_row_double_clicked)
        c_lay.addWidget(self.summary_table, 1)
        lay.addWidget(card, 1)
        return page

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.lbl_title.setText(tr("treasury.title"))
        self.lbl_subtitle.setText(tr("treasury.subtitle"))

        self.btn_entry.setText(tr("treasury.btn_entry"))
        self.btn_entry.setToolTip(tr("treasury.btn_entry_tip"))
        self.btn_exit.setText(tr("treasury.btn_exit"))
        self.btn_exit.setToolTip(tr("treasury.btn_exit_tip"))
        self.btn_transfer.setText(tr("treasury.btn_transfer"))
        self.btn_transfer.setToolTip(tr("treasury.btn_transfer_tip"))
        self.btn_accounts.setText(tr("treasury.btn_accounts"))
        self.btn_accounts.setToolTip(tr("treasury.btn_accounts_tip"))
        self.btn_export.setText(tr("treasury.btn_export"))
        self.btn_export.setToolTip(tr("treasury.btn_export_tip"))
        self.btn_refresh.setText(tr("treasury.btn_refresh"))
        self.btn_refresh.setToolTip(tr("treasury.btn_refresh_tip"))

        self.lbl_bal_total_title.setText(tr("treasury.card_total"))
        self.lbl_bal_cash_title.setText(tr("treasury.card_cash"))
        self.lbl_bal_baridimob_title.setText(tr("treasury.card_baridimob"))
        self.lbl_bal_tpe_title.setText(tr("treasury.card_tpe"))
        self.lbl_bal_ccp_title.setText(tr("treasury.card_ccp"))

        j_idx = self.tabs.indexOf(self.page_journal)
        if j_idx >= 0:
            self.tabs.setTabText(j_idx, tr("treasury.tab_journal"))
        s_idx = self.tabs.indexOf(self.page_summary)
        if s_idx >= 0:
            self.tabs.setTabText(s_idx, tr("treasury.tab_summary"))

        self.txt_search.setPlaceholderText(tr("treasury.search_placeholder"))
        period_keys = [
            "treasury.period_all",
            "treasury.period_today",
            "treasury.period_week",
            "treasury.period_month",
            "treasury.period_custom",
        ]
        for i, k in enumerate(period_keys):
            if i < self.cbo_period.count():
                self.cbo_period.setItemText(i, tr(k))
        self.lbl_from.setText(tr("treasury.lbl_from"))
        self.lbl_to.setText(tr("treasury.lbl_to"))

        self.btn_dir_all.setText(tr("treasury.dir_all"))
        self.btn_dir_in.setText(tr("treasury.dir_in"))
        self.btn_dir_out.setText(tr("treasury.dir_out"))
        self.btn_dir_trf.setText(tr("treasury.dir_trf"))

        for code, key in (
            ("ALL", "treasury.method_all"),
            ("Cash", "treasury.method_Cash"),
            ("BaridiMob", "treasury.method_BaridiMob"),
            ("TPE", "treasury.method_TPE"),
            ("CCP", "treasury.method_CCP"),
        ):
            if code in self.method_filter_buttons:
                self.method_filter_buttons[code].setText(tr(key))

        self.table.setHorizontalHeaderLabels(
            [
                tr("treasury.col_dt"),
                tr("treasury.col_ref"),
                tr("treasury.col_dir"),
                tr("treasury.col_mode"),
                tr("treasury.col_cat"),
                tr("treasury.col_motif"),
                tr("treasury.col_amount"),
                tr("treasury.col_balance"),
                tr("treasury.col_operator"),
                tr("treasury.col_actions"),
            ]
        )
        self.es_title.setText(tr("treasury.empty_title"))
        self.es_desc.setText(tr("treasury.empty_desc"))
        self.btn_empty_reset.setText(tr("treasury.btn_empty_reset"))
        self.lbl_hints.setText(tr("treasury.footer_hints"))

        self.summary_table.setHorizontalHeaderLabels(
            [
                tr("treasury.sum_col_mode"),
                tr("treasury.sum_col_balance"),
                tr("treasury.sum_col_today_in"),
                tr("treasury.sum_col_today_out"),
                tr("treasury.sum_col_month_in"),
                tr("treasury.sum_col_month_out"),
                tr("treasury.sum_col_count"),
                tr("treasury.sum_col_ops"),
            ]
        )

        self._render_kpis()
        self._render_journal_table()
        self._render_summary_table()

    def _apply_kpi_grid(self, compact: bool) -> None:
        if self._kpi_compact_grid is compact:
            return
        self._kpi_compact_grid = compact
        for card in self._kpi_cards:
            self.kpi_grid.removeWidget(card)
        for col in range(5):
            self.kpi_grid.setColumnStretch(col, 0)
        if compact:
            positions = [(0, 0), (0, 1), (0, 2), (1, 0), (1, 1)]
            for idx, (r, c) in enumerate(positions):
                self.kpi_grid.addWidget(self._kpi_cards[idx], r, c)
            for col in range(3):
                self.kpi_grid.setColumnStretch(col, 1)
        else:
            for idx, card in enumerate(self._kpi_cards):
                self.kpi_grid.addWidget(card, 0, idx)
                self.kpi_grid.setColumnStretch(idx, 1)

    def _apply_responsive_layout(self) -> None:
        w = self.width()
        h = self.height()
        if w <= 0 or h <= 0:
            return
        compact_h = h < 680
        narrow_w = w < 1020
        self._apply_kpi_grid(compact=narrow_w)
        self.lbl_subtitle.setVisible(not (compact_h or narrow_w))
        self.lbl_hints.setVisible(w >= 1100)
        for card in self._kpi_cards:
            card.setFixedHeight(62 if compact_h else 74)
        self._adjust_table_columns()

    def _adjust_table_columns(self) -> None:
        if not hasattr(self, "table") or self.table is None:
            return
        vp_w = self.table.viewport().width()
        if vp_w <= 0:
            return
        self.table.setColumnHidden(8, vp_w < 1180)  # Opérateur
        self.table.setColumnHidden(4, vp_w < 1020)  # Origine / Catégorie
        self.table.setColumnHidden(1, vp_w < 860)   # Référence
        other_w = sum(
            self.table.columnWidth(c)
            for c in range(self.table.columnCount())
            if c != 5 and not self.table.isColumnHidden(c)
        )
        target_reason_w = max(160, vp_w - other_w)
        if self.table.columnWidth(5) != target_reason_w:
            self.table.setColumnWidth(5, target_reason_w)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is getattr(self, "table", None) and event.type() == QEvent.Resize:
            self._adjust_table_columns()
        return super().eventFilter(watched, event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._apply_responsive_layout()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_responsive_layout()

    def _active_date_range(self) -> tuple[Optional[str], Optional[str]]:
        mode = str(self.cbo_period.currentData() or "ALL")
        today = QDate.currentDate()
        if mode == "TODAY":
            d = today.toString("yyyy-MM-dd")
            return d, d
        if mode == "WEEK":
            return today.addDays(-6).toString("yyyy-MM-dd"), today.toString("yyyy-MM-dd")
        if mode == "MONTH":
            return today.toString("yyyy-MM-01"), today.toString("yyyy-MM-dd")
        if mode == "CUSTOM":
            return self.dt_from.date().toString("yyyy-MM-dd"), self.dt_to.date().toString("yyyy-MM-dd")
        return None, None

    def _on_period_changed(self) -> None:
        is_custom = str(self.cbo_period.currentData() or "ALL") == "CUSTOM"
        self.custom_dates_box.setVisible(is_custom)
        self.refresh_data()

    def _set_direction_filter(self, code: str) -> None:
        self._active_direction = code
        self.refresh_data()

    def _sync_method_chip_modes(self, accounts: List[Dict[str, Any]]) -> None:
        ccp_accts = [a for a in accounts if a.get("Account_Type") == "CCP"]
        tpe_accts = [a for a in accounts if a.get("Account_Type") == "TPE"]
        has_multi = len(ccp_accts) > 1 or len(tpe_accts) > 1

        # Rewire TPE / CCP chips cleanly so clicking 'CCP' when >1 CCPs exist shows all CCPs (TYPE:CCP),
        # while individual CCP pills / combo allow isolating each CCP strictly separately.
        tpe_target = "TYPE:TPE" if len(tpe_accts) > 1 else "TPE"
        ccp_target = "TYPE:CCP" if len(ccp_accts) > 1 else "CCP"
        for code, target in (("TPE", tpe_target), ("CCP", ccp_target)):
            btn = self.method_filter_buttons.get(code)
            if btn is not None:
                try:
                    btn.clicked.disconnect()
                except Exception:
                    pass
                btn.clicked.connect(lambda _=False, t=target: self._set_method_filter(t))

        # Populate compact per-account selector + clickable pill bar ONLY when >1 CCP or >1 TPE exists
        self.cbo_account_filter.blockSignals(True)
        self.cbo_account_filter.clear()
        self.cbo_account_filter.addItem(tr("treasury.account_filter_all"), "ALL")
        for acc in accounts:
            acode = str(acc.get("Account_Code") or "")
            bal = float((self._snapshot.get("balances_by_account") or {}).get(acode, 0.0) or 0.0)
            self.cbo_account_filter.addItem(format_account_label(acc, show_number=False, balance=bal), acode)
        idx = self.cbo_account_filter.findData(self._active_method)
        if idx >= 0:
            self.cbo_account_filter.setCurrentIndex(idx)
        else:
            self.cbo_account_filter.setCurrentIndex(0)
        self.cbo_account_filter.blockSignals(False)
        self.cbo_account_filter.setVisible(has_multi)

        while self._account_pills_layout.count():
            item = self._account_pills_layout.takeAt(0)
            w = item.widget() if item else None
            if w is not None:
                if w in self._account_pills_group.buttons():
                    self._account_pills_group.removeButton(w)
                w.deleteLater()
        self._account_pill_buttons.clear()

        if has_multi:
            multi_accounts = [a for a in accounts if a.get("Account_Type") in ("CCP", "TPE")]
            balances_acc = self._snapshot.get("balances_by_account") or {}
            icon_by_type = {"CCP": "pay_ccp", "TPE": "pay_tpe"}
            for acc in multi_accounts:
                acode = str(acc.get("Account_Code") or "")
                atype = str(acc.get("Account_Type") or "CCP")
                bal = float(balances_acc.get(acode, 0.0) or 0.0)
                pill = self._create_chip(
                    f" {acc.get('Account_Name') or acode}  •  {format_money_ltr(bal, 'DA')}",
                    acode,
                    self._account_pills_group,
                    self._set_method_filter,
                    checked=(self._active_method == acode),
                )
                pill.setIcon(get_duotone_icon(icon_by_type.get(atype, "pay_ccp"), 14))
                pill.setIconSize(QSize(14, 14))
                self._account_pill_buttons[acode] = pill
                self._account_pills_layout.addWidget(pill)
        self.account_pills_bar.setVisible(has_multi)

    def _on_account_combo_changed(self) -> None:
        code = str(self.cbo_account_filter.currentData() or "ALL")
        self._set_method_filter(code)

    def _on_summary_row_double_clicked(self, row: int, _col: int) -> None:
        it = self.summary_table.item(row, 0)
        code = it.data(Qt.UserRole) if it else None
        if code:
            self._set_method_filter(str(code))
            self.tabs.setCurrentWidget(self.page_journal)

    def _set_method_filter(self, code: str) -> None:
        self._active_method = code
        if code in self.method_filter_buttons:
            self.method_filter_buttons[code].setChecked(True)
        elif code == "TYPE:TPE" and "TPE" in self.method_filter_buttons:
            self.method_filter_buttons["TPE"].setChecked(True)
        elif code == "TYPE:CCP" and "CCP" in self.method_filter_buttons:
            self.method_filter_buttons["CCP"].setChecked(True)
        if code in self._account_pill_buttons:
            self._account_pill_buttons[code].setChecked(True)
        else:
            checked = self._account_pills_group.checkedButton()
            if checked is not None:
                self._account_pills_group.setExclusive(False)
                checked.setChecked(False)
                self._account_pills_group.setExclusive(True)
        self.refresh_data()

    def _on_filter_changed(self) -> None:
        self.refresh_data()

    def _reset_filters(self) -> None:
        self._active_direction = "ALL"
        self._active_method = "ALL"
        self.btn_dir_all.setChecked(True)
        self.method_filter_buttons["ALL"].setChecked(True)
        checked_pill = self._account_pills_group.checkedButton()
        if checked_pill is not None:
            self._account_pills_group.setExclusive(False)
            checked_pill.setChecked(False)
            self._account_pills_group.setExclusive(True)
        self.cbo_period.blockSignals(True)
        self.cbo_period.setCurrentIndex(0)
        self.cbo_period.blockSignals(False)
        self.custom_dates_box.setVisible(False)
        self.cbo_account_filter.blockSignals(True)
        self.cbo_account_filter.setCurrentIndex(0)
        self.cbo_account_filter.blockSignals(False)
        self.txt_search.blockSignals(True)
        self.txt_search.clear()
        self.txt_search.blockSignals(False)
        self.refresh_data()
        self.txt_search.setFocus()

    def refresh_data(self) -> None:
        if self._treasury_mgr is None:
            self._treasury_mgr = _resolve_treasury_manager(self.data_manager)

        start_d, end_d = self._active_date_range()
        search_q = (self.txt_search.text() or "").strip()

        snap: Any = None
        if self._treasury_mgr is not None and hasattr(self._treasury_mgr, "get_treasury_snapshot"):
            try:
                snap = self._treasury_mgr.get_treasury_snapshot(
                    start_date=start_d,
                    end_date=end_d,
                    payment_method=self._active_method,
                    direction=self._active_direction,
                    search=search_q,
                )
            except Exception as exc:
                logger.error(f"Failed loading treasury snapshot: {exc}")
                snap = None

        if isinstance(snap, dict):
            self._snapshot = snap
        else:
            self._snapshot = {
                "total_balance": 0.0,
                "balances_by_method": {m: 0.0 for m, _, _ in PAYMENT_METHOD_TILES},
                "balances_by_account": {m: 0.0 for m, _, _ in PAYMENT_METHOD_TILES},
                "accounts": [],
                "method_summaries": [],
                "account_summaries": [],
                "movements": [],
                "total_count": 0,
                "filtered_count": 0,
                "period_in": 0.0,
                "period_out": 0.0,
                "period_net": 0.0,
            }

        accounts = list(self._snapshot.get("accounts") or [])
        if not accounts:
            accounts = fetch_treasury_accounts(self.data_manager, active_only=True)
        self._sync_method_chip_modes(accounts)
        self._render_kpis()
        self._render_journal_table()
        self._render_summary_table()

    @staticmethod
    def _nz(val: Any) -> float:
        """Normalizes negative zero / sub-cent values so -0,00 DA never renders."""
        v = float(val or 0.0)
        return 0.0 if abs(v) < 0.005 else v

    def _render_kpis(self) -> None:
        tot = self._nz(self._snapshot.get("total_balance"))
        self.lbl_bal_total.setText(f"{format_money(tot)} DA")
        self.lbl_bal_total.setStyleSheet(
            f"font-size: 17px; font-weight: 800; color: {'#DC2626' if tot < -0.01 else '#0E7471'};"
        )
        by_m = self._snapshot.get("balances_by_method") or {}
        for code, lbl in self._balance_labels.items():
            val = self._nz(by_m.get(code, 0.0))
            lbl.setText(f"{format_money(val)} DA")
            lbl.setStyleSheet(
                f"font-size: 17px; font-weight: 800; color: {'#DC2626' if val < -0.01 else '#0F172A'};"
            )

        pin = self._nz(self._snapshot.get("period_in"))
        pout = self._nz(self._snapshot.get("period_out"))
        pnet = self._nz(self._snapshot.get("period_net"))
        self.lbl_period_in.setText(tr("treasury.period_in_fmt", amount=format_money(pin)))
        self.lbl_period_out.setText(tr("treasury.period_out_fmt", amount=format_money(pout)))
        net_sign = "+" if pnet > 0.01 else ""
        net_col = "#0E7471" if pnet >= -0.01 else "#DC2626"
        self.lbl_period_net.setText(tr("treasury.period_net_fmt", sign=net_sign, amount=format_money(pnet)))
        self.lbl_period_net.setStyleSheet(f"font-size: 12px; font-weight: 800; color: {net_col};")

        fcount = len(self._snapshot.get("movements") or [])
        tcount = int(self._snapshot.get("total_count") or fcount)
        self.lbl_footer_info.setText(tr("treasury.footer_count", fcount=fcount, tcount=tcount))

    def _render_journal_table(self) -> None:
        movs: List[Dict[str, Any]] = list(self._snapshot.get("movements") or [])
        self.table.setRowCount(0)
        has_rows = len(movs) > 0
        self.table.setVisible(has_rows)
        self.empty_state.setVisible(not has_rows)

        bold = QFont()
        bold.setBold(True)

        for r_idx, mov in enumerate(movs):
            self.table.insertRow(r_idx)
            self.table.setRowHeight(r_idx, 44)

            ts = str(mov.get("timestamp") or "")[:16]
            ref = str(mov.get("reference") or mov.get("movement_code") or "—")
            direction = str(mov.get("direction") or "IN").upper()
            is_trf = bool(mov.get("is_transfer"))
            dir_code = "TRANSFER" if is_trf else ("IN" if direction == "IN" else "OUT")
            dir_text = tr(f"treasury.dir_badge_{dir_code}")
            pm = str(mov.get("payment_method") or "Cash")
            pm_display = str(mov.get("payment_account_name") or pm)
            cat = str(mov.get("category") or "—")
            reason = str(mov.get("reason") or "")
            cp = str(mov.get("counterparty") or "").strip()
            motif_txt = f"{reason}  •  {cp}" if cp and cp != "—" else reason
            amt = float(mov.get("amount") or 0.0)
            bal = float(mov.get("display_balance_after") or 0.0)
            op = str(mov.get("operator") or tr("treasury.default_operator"))

            it_dt = QTableWidgetItem(ts)
            it_dt.setTextAlignment(Qt.AlignCenter)
            it_dt.setForeground(QColor("#475569"))

            it_ref = QTableWidgetItem(ref)
            it_ref.setFont(bold)

            it_dir = QTableWidgetItem(dir_text)
            it_dir.setData(Qt.UserRole, dir_code)
            it_dir.setTextAlignment(Qt.AlignCenter)

            it_pm = QTableWidgetItem(pm_display)
            it_pm.setTextAlignment(Qt.AlignCenter)
            it_pm.setFont(bold)

            it_cat = QTableWidgetItem(cat)
            it_motif = QTableWidgetItem(motif_txt)

            amt_clean = self._nz(amt)
            bal_clean = self._nz(bal)
            sign = ("+" if direction == "IN" else "-") if amt_clean > 0.0 else ""
            it_amt = QTableWidgetItem(format_money_ltr(amt_clean, "DA", prefix=sign))
            it_amt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_amt.setFont(bold)
            it_amt.setForeground(QColor("#16A34A" if direction == "IN" else "#DC2626"))

            it_bal = QTableWidgetItem(format_money_ltr(bal_clean, "DA"))
            it_bal.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_bal.setFont(bold)
            it_bal.setForeground(QColor("#DC2626" if bal < -0.01 else "#0F172A"))

            it_op = QTableWidgetItem(op)
            it_op.setForeground(QColor("#475569"))

            row_tip = tr(
                "treasury.row_tooltip",
                ts=ts,
                pm=pm_display,
                cat=cat,
                motif=motif_txt,
                sign=sign,
                amount=format_money(amt),
            )
            for c_idx, item in enumerate((it_dt, it_ref, it_dir, it_pm, it_cat, it_motif, it_amt, it_bal, it_op)):
                item.setToolTip(row_tip)
                self.table.setItem(r_idx, c_idx, item)

            # Action cell
            act_w = QWidget()
            act_w.setStyleSheet("background: transparent;")
            a_lay = QHBoxLayout(act_w)
            a_lay.setContentsMargins(4, 4, 4, 4)
            a_lay.setSpacing(6)

            btn_det = QPushButton(tr("treasury.btn_details"))
            btn_det.setFixedHeight(26)
            btn_det.setCursor(Qt.PointingHandCursor)
            btn_det.setStyleSheet(
                """
                QPushButton {
                    background: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 5px;
                    color: #334155; font-size: 11px; font-weight: 600; padding: 0 8px;
                }
                QPushButton:hover { background: #F8FAFC; border-color: #94A3B8; }
                """
            )
            btn_det.clicked.connect(lambda _=False, m=mov: self._open_details(m))

            btn_void = QPushButton(tr("treasury.btn_void"))
            btn_void.setFixedHeight(26)
            btn_void.setCursor(Qt.PointingHandCursor)
            is_manual = bool(mov.get("is_manual")) and mov.get("movement_id") is not None
            btn_void.setEnabled(is_manual)
            btn_void.setToolTip(
                tr("treasury.btn_void_manual_tip", code=mov.get("movement_code"))
                if is_manual
                else tr("treasury.btn_void_locked_tip")
            )
            btn_void.setStyleSheet(
                """
                QPushButton {
                    background: #FFFFFF; border: 1px solid #FECACA; border-radius: 5px;
                    color: #DC2626; font-size: 11px; font-weight: 600; padding: 0 8px;
                }
                QPushButton:hover:enabled { background: #FEF2F2; border-color: #DC2626; }
                QPushButton:disabled {
                    background: #F1F5F9; color: #475569; border: 1px solid #CBD5E1;
                }
                """
            )
            btn_void.clicked.connect(lambda _=False, m=mov: self._cancel_manual_movement(m))

            a_lay.addWidget(btn_det)
            a_lay.addWidget(btn_void)
            self.table.setCellWidget(r_idx, 9, act_w)

        self._adjust_table_columns()

    def _render_summary_table(self) -> None:
        summaries: List[Dict[str, Any]] = list(
            self._snapshot.get("account_summaries")
            or self._snapshot.get("method_summaries")
            or []
        )
        if not summaries:
            summaries = [
                {
                    "payment_method": code,
                    "account_code": code,
                    "account_name": code,
                    "balance": 0.0,
                    "today_in": 0.0,
                    "today_out": 0.0,
                    "month_in": 0.0,
                    "month_out": 0.0,
                    "count": 0,
                }
                for code, _, _ in PAYMENT_METHOD_TILES
            ]

        self.summary_table.setRowCount(0)
        bold = QFont()
        bold.setBold(True)
        icon_map = {code: ic for code, _, ic in PAYMENT_METHOD_TILES}

        tot_bal = tot_tin = tot_tout = tot_min = tot_mout = 0.0
        tot_cnt = 0

        for idx, ms in enumerate(summaries):
            self.summary_table.insertRow(idx)
            self.summary_table.setRowHeight(idx, 52)
            ptype = str(ms.get("payment_method") or ms.get("account_type") or "Cash")
            code = str(ms.get("account_code") or ptype)
            disp_name = str(ms.get("account_name") or code)
            num_hint = str(ms.get("account_number") or "").strip()
            if num_hint:
                disp_name = f"{disp_name} ({num_hint})"
            bal = float(ms.get("balance") or 0.0)
            tin = float(ms.get("today_in") or 0.0)
            tout = float(ms.get("today_out") or 0.0)
            min_v = float(ms.get("month_in") or 0.0)
            mout_v = float(ms.get("month_out") or 0.0)
            cnt = int(ms.get("count") or 0)

            tot_bal += bal
            tot_tin += tin
            tot_tout += tout
            tot_min += min_v
            tot_mout += mout_v
            tot_cnt += cnt

            it_m = QTableWidgetItem(disp_name)
            it_m.setData(Qt.UserRole, code)
            it_m.setIcon(get_duotone_icon(icon_map.get(ptype, "pay_cash"), 18))
            it_m.setFont(bold)

            bal_c = self._nz(bal)
            tin_c = self._nz(tin)
            tout_c = self._nz(tout)
            min_c = self._nz(min_v)
            mout_c = self._nz(mout_v)

            it_bal = QTableWidgetItem(format_money_ltr(bal_c, "DA"))
            it_bal.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_bal.setFont(bold)
            it_bal.setForeground(QColor("#DC2626" if bal_c < -0.01 else "#0E7471"))

            it_tin = QTableWidgetItem(format_money_ltr(tin_c, "DA", prefix="+" if tin_c > 0 else ""))
            it_tin.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_tin.setForeground(QColor("#16A34A"))

            it_tout = QTableWidgetItem(format_money_ltr(tout_c, "DA", prefix="-" if tout_c > 0 else ""))
            it_tout.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_tout.setForeground(QColor("#DC2626"))

            it_min = QTableWidgetItem(format_money_ltr(min_c, "DA", prefix="+" if min_c > 0 else ""))
            it_min.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)

            it_mout = QTableWidgetItem(format_money_ltr(mout_c, "DA", prefix="-" if mout_c > 0 else ""))
            it_mout.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)

            it_cnt = QTableWidgetItem(str(cnt))
            it_cnt.setTextAlignment(Qt.AlignCenter)

            for c_idx, item in enumerate((it_m, it_bal, it_tin, it_tout, it_min, it_mout, it_cnt)):
                self.summary_table.setItem(idx, c_idx, item)

            op_w = QWidget()
            op_w.setStyleSheet("background: transparent;")
            op_lay = QHBoxLayout(op_w)
            op_lay.setContentsMargins(4, 4, 4, 4)
            op_lay.setSpacing(6)

            b_in = QPushButton(tr("treasury.btn_entry"))
            b_in.setFixedHeight(28)
            b_in.setCursor(Qt.PointingHandCursor)
            b_in.setStyleSheet(
                "QPushButton { background: #0E7471; color: #FFFFFF; border: none; border-radius: 5px; font-size: 11px; font-weight: 700; padding: 0 10px; }"
            )
            b_in.clicked.connect(lambda _=False, m=code: self.open_operation_dialog("IN", default_method=m))

            b_out = QPushButton(tr("treasury.btn_exit"))
            b_out.setFixedHeight(28)
            b_out.setCursor(Qt.PointingHandCursor)
            b_out.setStyleSheet(
                "QPushButton { background: #FFFFFF; color: #DC2626; border: 1px solid #DC2626; border-radius: 5px; font-size: 11px; font-weight: 700; padding: 0 10px; }"
            )
            b_out.clicked.connect(lambda _=False, m=code: self.open_operation_dialog("OUT", default_method=m))

            op_lay.addWidget(b_in)
            op_lay.addWidget(b_out)
            self.summary_table.setCellWidget(idx, 7, op_w)

        # Total row
        tot_idx = self.summary_table.rowCount()
        self.summary_table.insertRow(tot_idx)
        self.summary_table.setRowHeight(tot_idx, 46)
        tb_c = self._nz(tot_bal)
        tti_c = self._nz(tot_tin)
        tto_c = self._nz(tot_tout)
        tmi_c = self._nz(tot_min)
        tmo_c = self._nz(tot_mout)
        total_cells = [
            (tr("treasury.sum_total_row"), Qt.AlignLeft | Qt.AlignVCenter, "#0F172A"),
            (format_money_ltr(tb_c, "DA"), Qt.AlignRight | Qt.AlignVCenter, "#0E7471"),
            (format_money_ltr(tti_c, "DA", prefix="+" if tti_c > 0 else ""), Qt.AlignRight | Qt.AlignVCenter, "#16A34A"),
            (format_money_ltr(tto_c, "DA", prefix="-" if tto_c > 0 else ""), Qt.AlignRight | Qt.AlignVCenter, "#DC2626"),
            (format_money_ltr(tmi_c, "DA", prefix="+" if tmi_c > 0 else ""), Qt.AlignRight | Qt.AlignVCenter, "#0F172A"),
            (format_money_ltr(tmo_c, "DA", prefix="-" if tmo_c > 0 else ""), Qt.AlignRight | Qt.AlignVCenter, "#0F172A"),
            (str(tot_cnt), Qt.AlignCenter, "#0F172A"),
            ("—", Qt.AlignCenter, "#64748B"),
        ]
        for c_idx, (txt, al, col_hex) in enumerate(total_cells):
            it = QTableWidgetItem(txt)
            it.setTextAlignment(al)
            it.setFont(bold)
            it.setForeground(QColor(col_hex))
            it.setBackground(QColor("#F1F5F9"))
            self.summary_table.setItem(tot_idx, c_idx, it)

    def _on_row_double_clicked(self, row: int, _col: int) -> None:
        movs = self._snapshot.get("movements") or []
        if 0 <= row < len(movs):
            self._open_details(movs[row])

    def _open_details(self, movement: Dict[str, Any]) -> None:
        dlg = TreasuryMovementDetailsDialog(movement, parent=self)
        dlg.exec()

    def _cancel_manual_movement(self, movement: Dict[str, Any]) -> None:
        mov_id = movement.get("movement_id")
        if mov_id is None or self._treasury_mgr is None:
            return
        code = str(movement.get("movement_code") or f"#{mov_id}")
        amt = float(movement.get("amount") or 0.0)

        from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal
        modal = AdminAuthModal(
            data_manager=self.data_manager,
            client_name=str(movement.get("label") or movement.get("category") or code),
            requested_amount=amt,
            credit_limit=0.0,
            prior_debt=0.0,
            parent=self,
            window_title="Autorisation Administrateur — Annulation Trésorerie",
            header_title="Validation Administrateur Requise (Annulation mouvement caisse)",
            amount_label="Montant mouvement :",
            confirm_text="Autoriser l’annulation",
            show_credit_limit=False,
        )
        if modal.exec() != QDialog.Accepted:
            return
        authorized_uid = int(getattr(modal, "admin_user_id", None) or 0)

        reply = QMessageBox.question(
            self,
            tr("treasury.msg_cancel_title"),
            tr("treasury.msg_cancel_body", code=code, amount=format_money(amt)),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        try:
            uid = authorized_uid or (int(self.current_user.get("User_ID") or 1) if isinstance(self.current_user, dict) else 1)
            self._treasury_mgr.cancel_manual_movement(int(mov_id), user_id=uid)
            self.refresh_data()
            self.movementRecorded.emit()
        except Exception as exc:
            QMessageBox.critical(self, tr("treasury.msg_cancel_err_title"), str(exc))

    def _balances_lookup(self) -> Dict[str, float]:
        merged = dict(self._snapshot.get("balances_by_method") or {})
        merged.update(self._snapshot.get("balances_by_account") or {})
        return merged

    def open_operation_dialog(self, direction: str = "IN", default_method: str = "Cash") -> bool:
        dlg = TreasuryOperationDialog(
            data_manager=self.data_manager,
            direction=direction,
            balances_by_method=self._balances_lookup(),
            current_user=self.current_user,
            default_method=default_method,
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted:
            self.refresh_data()
            self.movementRecorded.emit()
            return True
        return False

    def open_transfer_dialog(self) -> bool:
        dlg = TreasuryTransferDialog(
            data_manager=self.data_manager,
            balances_by_method=self._balances_lookup(),
            current_user=self.current_user,
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted:
            self.refresh_data()
            self.movementRecorded.emit()
            return True
        return False

    def open_accounts_dialog(self) -> bool:
        if self._treasury_mgr is None:
            self._treasury_mgr = _resolve_treasury_manager(self.data_manager)
        if self._treasury_mgr is None:
            return False
        dlg = TreasuryAccountsDialog(
            treasury_mgr=self._treasury_mgr,
            balances_by_account=self._snapshot.get("balances_by_account"),
            parent=self,
        )
        dlg.exec()
        if dlg.changed:
            self.refresh_data()
            self.accountsUpdated.emit()
            return True
        return False

    def export_csv(self) -> None:
        movs = list(self._snapshot.get("movements") or [])
        if not movs:
            QMessageBox.information(self, tr("treasury.export_title"), tr("treasury.export_empty"))
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("treasury.export_save_title"),
            f"tresorerie_{QDate.currentDate().toString('yyyyMMdd')}.csv",
            tr("treasury.export_filter"),
        )
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as fh:
                writer = csv.writer(fh, delimiter=";")
                writer.writerow([
                    tr("treasury.col_dt"),
                    tr("treasury.col_ref"),
                    tr("treasury.col_dir"),
                    tr("treasury.col_mode"),
                    tr("treasury.col_cat"),
                    tr("treasury.col_motif"),
                    tr("treasury.col_amount"),
                    tr("treasury.col_balance"),
                    tr("treasury.col_operator"),
                ])
                for m in movs:
                    amt = float(m.get("amount") or 0.0)
                    signed = amt if m.get("direction") == "IN" else -amt
                    writer.writerow(
                        [
                            m.get("timestamp", ""),
                            m.get("reference") or m.get("movement_code") or "",
                            m.get("direction", ""),
                            m.get("payment_account_name") or m.get("payment_method", ""),
                            m.get("category", ""),
                            m.get("reason", ""),
                            m.get("counterparty", ""),
                            f"{signed:.2f}",
                            f"{float(m.get('display_balance_after') or 0.0):.2f}",
                            m.get("operator", ""),
                        ]
                    )
            QMessageBox.information(self, tr("treasury.export_title"), tr("treasury.export_ok", path=path))
        except Exception as exc:
            QMessageBox.critical(self, tr("treasury.export_err_title"), str(exc))
