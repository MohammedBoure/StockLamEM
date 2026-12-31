# -*- coding: utf-8 -*-
"""UI construction mixin for TreasuryTab."""

from typing import Dict, Optional

from PySide6.QtCore import QDate, QSize, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QButtonGroup,
    QComboBox,
    QDateEdit,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from ui.icons import get_duotone_icon
from ui.navigation_permissions import has_permission
from ui.widgets.flow_layout import FlowLayout

try:
    import qtawesome as qta
except ImportError:
    qta = None
from ._delegates import TreasuryDirectionDelegate


class _TreasuryUIBuilderMixin:
    """Builds header, live balance KPI cards, journal page, and summary page."""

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
        self.btn_entry.setToolTip("")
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
        self.btn_exit.setToolTip("")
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

        self.btn_transfer = QPushButton("Transfert")
        self.btn_transfer.setObjectName("BtnTreasuryTransfer")
        self.btn_transfer.setFixedHeight(34)
        self.btn_transfer.setCursor(Qt.PointingHandCursor)
        self.btn_transfer.setIcon(get_duotone_icon("transfer_arrows", 15))
        self.btn_transfer.setIconSize(QSize(15, 15))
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
        self.tabs.currentChanged.connect(self._on_treasury_subtab_changed)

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
        self.txt_search.addAction(get_duotone_icon("search", 14), QLineEdit.LeadingPosition)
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
        hdr.setMinimumSectionSize(56)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.Fixed)
        self.table.setColumnWidth(2, 86)
        hdr.setSectionResizeMode(3, QHeaderView.Fixed)
        self.table.setColumnWidth(3, 82)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.Interactive)
        self.table.setColumnWidth(5, 200)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(7, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(8, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(9, QHeaderView.Fixed)
        self.table.setColumnWidth(9, 184)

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
