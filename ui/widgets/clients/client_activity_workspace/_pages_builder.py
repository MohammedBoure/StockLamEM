# -*- coding: utf-8 -*-
"""Bons & Products page, Complete Payments page, shortcuts, and localization for ClientActivityWorkspace."""

from typing import Dict

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from i18n import is_rtl, tr
from ._delegates import _ActivityBadgeDelegate


class _ActivityPagesBuilderMixin:
    """Constructs Bons/Products master-detail page, Payments page, shortcuts, and i18n."""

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
