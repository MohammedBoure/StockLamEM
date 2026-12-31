# -*- coding: utf-8 -*-
"""UI layout and localization mixin for ClientStatementDialog."""

from PySide6.QtWidgets import (
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QHeaderView,
    QDateEdit,
    QComboBox,
    QFrame,
    QSizePolicy,
)
from PySide6.QtCore import Qt, QDate, QSize
from i18n import is_rtl, tr
from ui.async_loader import attach_loading_bar
from ui.icons import get_duotone_icon
from ._helpers import _StatementCellDelegate


class _ClientStatementUIMixin:
    """Builds statement header, toolbar, KPI cards, ledger table, and handles i18n."""

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        # 1. Flat Header Bar
        self.header_frame = QFrame()
        self.header_frame.setObjectName("ClientLedgerHeader")
        self.header_frame.setStyleSheet("""
            QFrame#ClientLedgerHeader {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
            QFrame#ClientLedgerHeader QLabel {
                border: none;
                background: transparent;
            }
        """)
        header_layout = QHBoxLayout(self.header_frame)
        header_layout.setContentsMargins(16, 10, 16, 10)
        header_layout.setSpacing(12)

        self.lbl_client_title = QLabel()
        self.lbl_client_title.setStyleSheet("font-size: 16px; font-weight: 800; color: #0E7471;")
        self.lbl_client_title.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        header_layout.addWidget(self.lbl_client_title)

        header_layout.addStretch(1)

        self.lbl_client_meta = QLabel("")
        self.lbl_client_meta.setStyleSheet("font-size: 12px; color: #475569; font-weight: 600;")
        self.lbl_client_meta.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        header_layout.addWidget(self.lbl_client_meta)

        layout.addWidget(self.header_frame)

        # 2. Controls Toolbar (Dedicated Top Utility Bar with clean <label> texts)
        filter_layout = QHBoxLayout()
        filter_layout.setSpacing(8)

        self.lbl_p = QLabel()
        self.lbl_p.setStyleSheet("font-weight: 600; font-size: 12px; color: #475569; border: none; background: transparent;")
        filter_layout.addWidget(self.lbl_p)

        self.preset_combo = QComboBox()
        self.preset_combo.setObjectName("StatementPresetCombo")
        for preset_key in ("this_month", "last_month", "last_quarter", "last_30_days", "this_year", "all", "custom"):
            self.preset_combo.addItem("", preset_key)
        self.preset_combo.setFixedHeight(36)
        self.preset_combo.setMinimumWidth(122)
        self.preset_combo.setStyleSheet("""
            QComboBox#StatementPresetCombo {
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 12px;
                font-weight: 600;
                color: #1F2937;
                background-color: #FFFFFF;
            }
            QComboBox#StatementPresetCombo:hover { border-color: #0E7471; }
            QComboBox#StatementPresetCombo:focus { border: 1.5px solid #0E7471; }
        """)
        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        filter_layout.addWidget(self.preset_combo)

        self.lbl_du = QLabel()
        self.lbl_du.setStyleSheet("font-weight: 600; font-size: 12px; color: #475569; border: none; background: transparent;")
        filter_layout.addWidget(self.lbl_du)

        self.date_start = QDateEdit()
        self.date_start.setCalendarPopup(True)
        self.date_start.setDisplayFormat("yyyy-MM-dd")
        self.date_start.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.date_start.setDate(QDate.currentDate().addMonths(-1))
        self.date_start.setFixedHeight(36)
        self.date_start.setMinimumWidth(132)
        self.date_start.setStyleSheet("""
            QDateEdit {
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 12px;
                font-weight: 600;
                color: #1F2937;
                background-color: #FFFFFF;
            }
            QDateEdit:hover { border-color: #0E7471; }
            QDateEdit:focus { border: 1.5px solid #0E7471; }
        """)
        self.date_start.dateChanged.connect(self._on_date_changed)
        filter_layout.addWidget(self.date_start)

        self.lbl_au = QLabel()
        self.lbl_au.setStyleSheet("font-weight: 600; font-size: 12px; color: #475569; border: none; background: transparent;")
        filter_layout.addWidget(self.lbl_au)

        self.date_end = QDateEdit()
        self.date_end.setCalendarPopup(True)
        self.date_end.setDisplayFormat("yyyy-MM-dd")
        self.date_end.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.date_end.setDate(QDate.currentDate())
        self.date_end.setFixedHeight(36)
        self.date_end.setMinimumWidth(132)
        self.date_end.setStyleSheet("""
            QDateEdit {
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 12px;
                font-weight: 600;
                color: #1F2937;
                background-color: #FFFFFF;
            }
            QDateEdit:hover { border-color: #0E7471; }
            QDateEdit:focus { border: 1.5px solid #0E7471; }
        """)
        self.date_end.dateChanged.connect(self._on_date_changed)
        filter_layout.addWidget(self.date_end)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setObjectName("BtnStatementRefresh")
        self.btn_refresh.setIcon(get_duotone_icon("refresh", 14))
        self.btn_refresh.setIconSize(QSize(14, 14))
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.setFixedHeight(36)
        self.btn_refresh.setStyleSheet("""
            QPushButton#BtnStatementRefresh {
                background-color: #FFFFFF;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 14px;
                font-weight: 700;
                font-size: 12px;
            }
            QPushButton#BtnStatementRefresh:hover {
                background-color: #F1F5F9;
                border-color: #0E7471;
                color: #0E7471;
            }
            QPushButton#BtnStatementRefresh:pressed { background-color: #E2E8F0; }
        """)
        self.btn_refresh.clicked.connect(self.load_ledger)
        filter_layout.addWidget(self.btn_refresh)

        filter_layout.addStretch(1)

        self.btn_print = QPushButton()
        self.btn_print.setObjectName("BtnStatementPrint")
        self.btn_print.setIcon(get_duotone_icon("print", 14))
        self.btn_print.setIconSize(QSize(14, 14))
        self.btn_print.setCursor(Qt.PointingHandCursor)
        self.btn_print.setFixedHeight(36)
        self.btn_print.setStyleSheet("""
            QPushButton#BtnStatementPrint {
                background-color: #FFFFFF;
                color: #0E7471;
                border: 1.5px solid #0E7471;
                border-radius: 6px;
                padding: 0 16px;
                font-weight: 700;
                font-size: 12px;
            }
            QPushButton#BtnStatementPrint:hover { background-color: #E6F4F1; }
            QPushButton#BtnStatementPrint:pressed { background-color: #CCEBE5; }
        """)
        self.btn_print.clicked.connect(self.print_statement)
        filter_layout.addWidget(self.btn_print)

        self.btn_export_pdf = QPushButton()
        self.btn_export_pdf.setObjectName("BtnStatementExportPdf")
        self.btn_export_pdf.setIcon(get_duotone_icon("pdf_white", 14))
        self.btn_export_pdf.setIconSize(QSize(14, 14))
        self.btn_export_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_export_pdf.setFixedHeight(36)
        self.btn_export_pdf.setStyleSheet("""
            QPushButton#BtnStatementExportPdf {
                background-color: #0E7471;
                color: #FFFFFF;
                font-weight: 700;
                padding: 0 18px;
                border: none;
                border-radius: 6px;
                font-size: 12px;
            }
            QPushButton#BtnStatementExportPdf:hover { background-color: #0A5C59; }
            QPushButton#BtnStatementExportPdf:pressed { background-color: #084846; }
        """)
        self.btn_export_pdf.clicked.connect(self.export_pdf)
        filter_layout.addWidget(self.btn_export_pdf)

        self.btn_top_close = QPushButton()
        self.btn_top_close.setCursor(Qt.PointingHandCursor)
        self.btn_top_close.setFixedHeight(36)
        self.btn_top_close.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #475569;
                border: 1px solid #DDE3EA;
                border-radius: 6px;
                padding: 0 16px;
                font-weight: 600;
                font-size: 12px;
            }
            QPushButton:hover { background-color: #F8FAFC; border-color: #CBD5E1; color: #1E293B; }
            QPushButton:pressed { background-color: #F1F5F9; }
        """)
        self.btn_top_close.clicked.connect(self.accept)
        filter_layout.addWidget(self.btn_top_close)

        layout.addLayout(filter_layout)

        # 3. KPI Summary Cards (Flat, clean with strong contrast and smooth borders)
        kpi_layout = QHBoxLayout()
        kpi_layout.setSpacing(10)

        cur = tr("clients.statement.currency")
        self.card_initial = self._create_kpi_card("", f"0.00 {cur}", "#1E293B")
        self.card_debit = self._create_kpi_card("", f"0.00 {cur}", "#0284C7")
        self.card_credit = self._create_kpi_card("", f"0.00 {cur}", "#16A34A")
        self.card_final = self._create_kpi_card("", f"0.00 {cur}", "#DC2626")

        kpi_layout.addWidget(self.card_initial, 1)
        kpi_layout.addWidget(self.card_debit, 1)
        kpi_layout.addWidget(self.card_credit, 1)
        kpi_layout.addWidget(self.card_final, 1)
        layout.addLayout(kpi_layout)

        # 4. Table du Grand Livre (Dense Data Table Spreadsheet)
        self.table = QTableWidget()
        self.table.setObjectName("ClientStatementTable")
        self.table.setColumnCount(8)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.setShowGrid(True)
        self.table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.table.setItemDelegate(_StatementCellDelegate(self.table))

        self.table.setStyleSheet("""
            QTableWidget#ClientStatementTable {
                background-color: #FFFFFF;
                border: 1px solid #DDE3EA;
                border-radius: 6px;
                gridline-color: #E2E8F0;
                font-size: 12px;
                color: #1F2937;
                selection-background-color: #E6F4F1;
                selection-color: #1F2937;
                alternate-background-color: #F8FAFC;
            }
            QTableWidget#ClientStatementTable::item {
                padding: 0px;
                border-bottom: 1px solid #F1F5F9;
            }
            QTableWidget#ClientStatementTable::item:selected {
                background-color: #E6F4F1;
                color: #1F2937;
            }
            QTableWidget#ClientStatementTable QHeaderView::section {
                background-color: #F8FAFC;
                color: #1F2937;
                font-weight: 700;
                font-size: 12px;
                border: none;
                border-bottom: 2px solid #0E7471;
                border-right: 1px solid #E2E8F0;
                padding: 7px 10px;
            }
        """)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.Stretch)
        header.setSectionResizeMode(7, QHeaderView.Fixed)
        self.table.setColumnWidth(1, 180)
        self.table.setColumnWidth(7, 130)

        # Interactive double click row preview
        self.table.cellDoubleClicked.connect(lambda row, col: self.open_transaction_details(row))

        layout.addWidget(self.table, 1)

        # 5. Bottom Status and Legend (Single Unified Bar, duplicate bottom close button removed)
        bottom_layout = QHBoxLayout()
        self.lbl_legend = QLabel()
        self.lbl_legend.setStyleSheet("font-size: 11px; color: #64748B; font-style: italic; border: none; background: transparent;")
        bottom_layout.addWidget(self.lbl_legend)
        bottom_layout.addStretch(1)
        layout.addLayout(bottom_layout)
        self._loading_bar = attach_loading_bar(self)

    def retranslate_ui(self):
        rtl = is_rtl()
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
        for d_edit in (self.date_start, self.date_end):
            d_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            d_edit.setDisplayFormat("yyyy-MM-dd")
            if d_edit.lineEdit() is not None:
                d_edit.lineEdit().setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        start_align = (Qt.AlignRight if rtl else Qt.AlignLeft) | Qt.AlignAbsolute | Qt.AlignVCenter
        end_align = (Qt.AlignLeft if rtl else Qt.AlignRight) | Qt.AlignAbsolute | Qt.AlignVCenter
        self.lbl_client_title.setAlignment(start_align)
        self.lbl_client_meta.setAlignment(end_align)
        for card in (self.card_initial, self.card_debit, self.card_credit, self.card_final):
            for child_name in ("title", "val"):
                lbl = card.findChild(QLabel, child_name)
                if lbl:
                    lbl.setAlignment(start_align)
        self.setWindowTitle(tr("clients.statement.title"))
        self.lbl_p.setText(tr("clients.statement.lbl_period"))
        self.preset_combo.blockSignals(True)
        for i in range(self.preset_combo.count()):
            pkey = self.preset_combo.itemData(i)
            if pkey:
                self.preset_combo.setItemText(i, tr(f"clients.statement.presets.{pkey}"))
        self.preset_combo.blockSignals(False)
        self.lbl_du.setText(tr("clients.statement.lbl_from"))
        self.lbl_au.setText(tr("clients.statement.lbl_to"))
        self.btn_refresh.setText(tr("clients.statement.btn_refresh"))
        self.btn_print.setText(tr("clients.statement.btn_print"))
        self.btn_export_pdf.setText(tr("clients.statement.btn_export_pdf"))
        self.btn_top_close.setText(tr("clients.statement.btn_close"))
        self._update_card_title(self.card_initial, tr("clients.statement.kpi_initial").upper())
        self._update_card_title(self.card_debit, tr("clients.statement.kpi_debit").upper())
        self._update_card_title(self.card_credit, tr("clients.statement.kpi_credit").upper())
        self._update_card_title(self.card_final, tr("clients.statement.kpi_final").upper())
        self.table.setHorizontalHeaderLabels([
            tr("clients.statement.headers.date"),
            tr("clients.statement.headers.type"),
            tr("clients.statement.headers.ref"),
            tr("clients.statement.headers.debit"),
            tr("clients.statement.headers.credit"),
            tr("clients.statement.headers.balance"),
            tr("clients.statement.headers.notes"),
            tr("clients.statement.headers.actions"),
        ])
        self.table.horizontalHeaderItem(0).setTextAlignment(Qt.AlignCenter)
        self.table.horizontalHeaderItem(1).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.horizontalHeaderItem(2).setTextAlignment(Qt.AlignCenter)
        self.table.horizontalHeaderItem(3).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.table.horizontalHeaderItem(4).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.table.horizontalHeaderItem(5).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.table.horizontalHeaderItem(6).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.horizontalHeaderItem(7).setTextAlignment(Qt.AlignCenter)
        self.lbl_legend.setText(tr("clients.statement.legend"))
        if self._initialized:
            if self.ledger_data:
                self._render_ledger()
            elif self.client_id is None:
                self.lbl_client_title.setText(tr("clients.tab.msg_select_statement"))
        else:
            self.lbl_client_title.setText(tr("clients.statement.loading_client"))

    def _create_kpi_card(self, title, default_val, text_color):
        frame = QFrame()
        frame.setObjectName("ClientKpiStrip")
        frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        frame.setStyleSheet("""
            QFrame#ClientKpiStrip {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
            QFrame#ClientKpiStrip QLabel {
                border: none;
                background: transparent;
            }
        """)
        l = QVBoxLayout(frame)
        l.setContentsMargins(14, 10, 14, 10)
        l.setSpacing(4)

        lbl_t = QLabel(title.upper())
        lbl_t.setObjectName("title")
        lbl_t.setStyleSheet("font-size: 11px; font-weight: 700; color: #64748B;")
        lbl_v = QLabel(default_val)
        lbl_v.setStyleSheet(f"font-size: 16px; font-weight: 800; color: {text_color};")
        lbl_v.setObjectName("val")

        l.addWidget(lbl_t)
        l.addWidget(lbl_v)
        return frame

    def _update_card_title(self, frame, text):
        title_lbl = frame.findChild(QLabel, "title")
        if title_lbl:
            title_lbl.setText(text)

    def _update_card_val(self, frame, text):
        val_lbl = frame.findChild(QLabel, "val")
        if val_lbl:
            val_lbl.setText(text)
