# -*- coding: utf-8 -*-
"""UI builder mixin for BonPaymentsWorkspaceWidget."""

from typing import Optional

from PySide6.QtCore import QDate, QSize, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QButtonGroup,
    QCheckBox,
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
    QTableWidget,
    QVBoxLayout,
)

from i18n import tr
from ui.icons import get_duotone_icon

try:
    import qtawesome as qta
except ImportError:
    qta = None
from ._delegates import BonNumberBadgeDelegate, BonStatusBadgeDelegate, BonStockDeliveryDelegate, BonTypeBadgeDelegate


class _WorkspaceUIBuilderMixin:
    """Builds header, KPI cards, filter chips, toolbar, table, stage bar, and empty state."""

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
        self.txt_search.addAction(get_duotone_icon("search", 14), QLineEdit.LeadingPosition)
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
            _duotone_map = {
                "fa5s.layer-group": "statement",
                "fa5s.check-circle": "check_circle",
                "fa5s.truck": "truck_delivery",
                "fa5s.file-invoice-dollar": "order_doc",
                "fa5s.wallet": "kpi_wallet",
                "fa5s.ban": "close_slate",
                "fa5s.hourglass-half": "alert_warning",
                "fa5s.plus-circle": "plus",
            }
            duo_name = _duotone_map.get(icon_name)
            try:
                if duo_name:
                    btn.setIcon(get_duotone_icon(duo_name, 16))
                elif qta:
                    btn.setIcon(qta.icon(icon_name, color=accent))
                btn.setIconSize(QSize(16, 16))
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
