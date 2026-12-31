# -*- coding: utf-8 -*-
"""Dialog shell and 3-tab UI builder mixin for BonUnifiedDetailDialog."""

from PySide6.QtCore import QDateTime, QSize, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from i18n import tr
from ui.icons import get_duotone_icon
from ui.widgets.flow_layout import FlowLayout
from ._constants import _UNIFIED_BON_TYPES


class _UnifiedBonUIBuilderMixin:
    """Builds header card, action hub, footer, and Products/Money/History tabs."""

    def _init_ui(self) -> None:
        self.setObjectName("BonUnifiedDetailDialog")
        self.setStyleSheet(
            """
            QDialog#BonUnifiedDetailDialog { background-color: #F8FAFC; color: #0F172A; }
            QFrame#UnifiedCard { background-color: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 10px; }
            QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
                background-color: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 6px;
                padding: 4px 8px; color: #0F172A; font-size: 12px; font-weight: 600;
            }
            QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
                border: 1.5px solid #0E7471;
            }
            QTabWidget::pane { border: 1px solid #CBD5E1; border-radius: 8px; background: #FFFFFF; top: -1px; }
            QTabBar::tab {
                background: #E2E8F0; color: #475569; padding: 9px 18px; margin-right: 4px;
                border-top-left-radius: 8px; border-top-right-radius: 8px;
                font-size: 12.5px; font-weight: 700;
            }
            QTabBar::tab:selected { background: #FFFFFF; color: #0E7471; border-bottom: 2px solid #0E7471; }
            QTableWidget {
                background: #FFFFFF; alternate-background-color: #F8FAFC;
                border: 1px solid #E2E8F0; border-radius: 6px; gridline-color: #F1F5F9;
            }
            QTableWidget::item {
                padding: 4px 6px;
            }
            QTableWidget#UnifiedLinesTable::item {
                padding: 0px 3px;
            }
            QTableWidget QHeaderView::section {
                background: #F8FAFC; color: #334155; font-weight: 700; font-size: 11px;
                border: none; border-bottom: 2px solid #0E7471; padding: 6px 5px;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # Header Card
        hdr = QFrame()
        hdr.setObjectName("UnifiedCard")
        hdr_lay = FlowLayout(margin=12, h_spacing=14, v_spacing=8)

        self.lbl_bon_title = QLabel()
        self.lbl_bon_title.setStyleSheet("font-size: 16px; font-weight: 900; color: #0E7471;")
        hdr_lay.addWidget(self.lbl_bon_title)

        self.lbl_client_hdr = QLabel()
        self.lbl_client_hdr.setStyleSheet("font-size: 13px; font-weight: 700; color: #1E293B;")
        hdr_lay.addWidget(self.lbl_client_hdr)

        self.cmb_bon_type = QComboBox()
        self.cmb_bon_type.setObjectName("CmbUnifiedBonType")
        self.cmb_bon_type.setFixedHeight(30)
        self.cmb_bon_type.setMinimumWidth(148)
        for b_code, b_short in _UNIFIED_BON_TYPES:
            self.cmb_bon_type.addItem(f"{b_short} — {tr(f'desks.caisse.bond_types.{b_code}', default=b_short)}", b_code)
        self.cmb_bon_type.currentIndexChanged.connect(self._on_bon_type_changed)
        hdr_lay.addWidget(self.cmb_bon_type)

        self.lbl_pay_badge = QLabel()
        self.lbl_pay_badge.setStyleSheet("padding: 4px 10px; border-radius: 10px; font-size: 11.5px; font-weight: 800;")
        hdr_lay.addWidget(self.lbl_pay_badge)

        self.lbl_stock_badge = QLabel()
        self.lbl_stock_badge.setStyleSheet("padding: 4px 10px; border-radius: 10px; font-size: 11.5px; font-weight: 800;")
        hdr_lay.addWidget(self.lbl_stock_badge)

        self.lbl_rev_code_badge = QLabel()
        self.lbl_rev_code_badge.setObjectName("LblCurrentRevisionBadge")
        self.lbl_rev_code_badge.setVisible(False)
        hdr_lay.addWidget(self.lbl_rev_code_badge)

        hdr.setLayout(hdr_lay)
        root.addWidget(hdr)

        # 3-Tab Body
        self.tabs = QTabWidget()
        self.tab_products = self._build_products_tab()
        self.tab_money = self._build_money_tab()
        self.tab_history = self._build_history_tab()
        self.tabs.addTab(self.tab_products, "")
        self.tabs.addTab(self.tab_money, "")
        self.tabs.addTab(self.tab_history, "")

        # Unified Action Hub (delivery edit when open; Bon de Retour when delivered/exited)
        action_hub = QFrame()
        action_hub.setObjectName("UnifiedActionHub")
        action_hub.setStyleSheet(
            "QFrame#UnifiedActionHub { background:#F8FAFC; border:1px solid #E2E8F0; border-radius:10px; }"
        )
        self._action_hub = action_hub
        ah_lay = QHBoxLayout(action_hub)
        ah_lay.setContentsMargins(8, 6, 8, 6)
        ah_lay.setSpacing(8)

        def _hub_btn(label: str, bg: str, fg: str, br: str, hover: str, enabled: bool = True) -> QPushButton:
            b = QPushButton(label)
            b.setFixedHeight(36)
            b.setCursor(Qt.PointingHandCursor)
            b.setEnabled(enabled)
            b.setStyleSheet(
                f"QPushButton {{ background:{bg}; color:{fg}; border:1.5px solid {br}; border-radius:8px; "
                "padding:0 12px; font-size:12px; font-weight:800; }"
                f"QPushButton:hover {{ background:{hover}; }}"
                "QPushButton:disabled { background:#F1F5F9; color:#94A3B8; border-color:#CBD5E1; }"
            )
            return b

        self.btn_hub_retour = _hub_btn(
            tr("versement.unified.btn_hub_retour"),
            "#B45309", "#FFFFFF", "#92400E", "#92400E",
            enabled=True,
        )
        self.btn_hub_retour.setIcon(get_duotone_icon("return_arrow_white", 15))
        self.btn_hub_retour.setIconSize(QSize(15, 15))
        self.btn_hub_retour.setVisible(False)
        self.btn_hub_retour.clicked.connect(self._open_retour_from_hub)

        self.btn_hub_delivery = _hub_btn(
            tr("versement.unified.btn_hub_delivery").replace("🚚", "").strip(),
            "#F0FDFA", "#0F766E", "#5EEAD4", "#CCFBF1",
            enabled=(not self.read_only),
        )
        self.btn_hub_delivery.setIcon(get_duotone_icon("truck_delivery", 15))
        self.btn_hub_delivery.setIconSize(QSize(15, 15))
        if self.read_only:
            self.btn_hub_delivery.setToolTip(tr("desks.caisse.unified.btn_unlock_edit"))
        self.btn_hub_delivery.clicked.connect(self._open_delivery_edit_from_hub)

        for hb in (self.btn_hub_delivery, self.btn_hub_retour):
            ah_lay.addWidget(hb, 1)
        root.addWidget(action_hub)

        # Clear Return / Closed-Bon banner shown directly on the bon when locked or returned
        self.lbl_retour_banner = QLabel("")
        self.lbl_retour_banner.setObjectName("LblUnifiedRetourBanner")
        self.lbl_retour_banner.setWordWrap(True)
        self.lbl_retour_banner.setVisible(False)
        self.lbl_retour_banner.setStyleSheet(
            "background:#FFFBEB; color:#92400E; border:1.5px solid #F59E0B; "
            "border-radius:8px; padding:7px 12px; font-size:12px; font-weight:800;"
        )
        root.addWidget(self.lbl_retour_banner)

        root.addWidget(self.tabs, 1)

        # Footer Bar
        foot = QHBoxLayout()
        foot.setSpacing(8)

        _footer_slate_qss = (
            "QPushButton { background:#FFFFFF; color:#0F766E; border:1px solid #99F6E4; "
            "border-radius:7px; padding:0 14px; font-weight:700; font-size:12.5px; }"
            "QPushButton:hover { background:#F0FDFA; border-color:#0D9488; }"
        )

        self.btn_print = QPushButton()
        self.btn_print.setIcon(get_duotone_icon("print", 15))
        self.btn_print.setIconSize(QSize(15, 15))
        self.btn_print.setFixedHeight(36)
        self.btn_print.setCursor(Qt.PointingHandCursor)
        self.btn_print.setStyleSheet(_footer_slate_qss)
        self.btn_print.clicked.connect(self._print_bon)
        foot.addWidget(self.btn_print)

        self.btn_pdf = QPushButton()
        self.btn_pdf.setIcon(get_duotone_icon("pdf_doc", 15))
        self.btn_pdf.setIconSize(QSize(15, 15))
        self.btn_pdf.setFixedHeight(36)
        self.btn_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_pdf.setStyleSheet(_footer_slate_qss)
        self.btn_pdf.clicked.connect(self._export_pdf)
        foot.addWidget(self.btn_pdf)

        self.btn_unlock_edit = QPushButton()
        self.btn_unlock_edit.setIcon(get_duotone_icon("edit", 15))
        self.btn_unlock_edit.setFixedHeight(36)
        self.btn_unlock_edit.setCursor(Qt.PointingHandCursor)
        self.btn_unlock_edit.setStyleSheet(
            "QPushButton { background:#F0FDFA; color:#0E7471; border:1px solid #99F6E4; border-radius:7px; padding:0 14px; font-weight:700; }"
            "QPushButton:hover { background:#CCFBF1; border-color:#0E7471; }"
        )
        self.btn_unlock_edit.clicked.connect(self._enable_editing_mode)
        self.btn_unlock_edit.setVisible(self.read_only and self._bonds_mgr is not None)
        foot.addWidget(self.btn_unlock_edit)

        self.btn_delete_bon = QPushButton()
        self.btn_delete_bon.setIcon(get_duotone_icon("trash", 15))
        self.btn_delete_bon.setFixedHeight(36)
        self.btn_delete_bon.setCursor(Qt.PointingHandCursor)
        self.btn_delete_bon.setStyleSheet(
            "QPushButton { background:#FEF2F2; color:#DC2626; border:1px solid #FCA5A5; border-radius:7px; padding:0 14px; font-weight:700; }"
            "QPushButton:hover { background:#FEE2E2; border-color:#DC2626; }"
        )
        self.btn_delete_bon.clicked.connect(self._delete_bon)
        foot.addWidget(self.btn_delete_bon)
        if self.read_only:
            self.btn_delete_bon.hide()

        foot.addStretch()

        self.btn_close = QPushButton()
        self.btn_close.setFixedHeight(36)
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setStyleSheet(
            "QPushButton { background:#FFFFFF; color:#334155; border:1px solid #CBD5E1; border-radius:7px; padding:0 18px; font-weight:700; }"
            "QPushButton:hover { background:#F1F5F9; }"
        )
        self.btn_close.clicked.connect(self.accept)
        foot.addWidget(self.btn_close)
        root.addLayout(foot)

    def _build_products_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)

        # Top Bar: Client + Delivery Meta (clean 2-row layout, zero clipping)
        meta_frame = QFrame()
        meta_frame.setStyleSheet(
            "QFrame { background:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px; }"
            "QLabel { border:none; background:transparent; }"
            "QCheckBox { border:none; background:transparent; font-weight:700; color:#0F172A; }"
        )
        m_lay = QVBoxLayout(meta_frame)
        m_lay.setContentsMargins(12, 10, 12, 10)
        m_lay.setSpacing(8)

        row_top = QHBoxLayout()
        row_top.setSpacing(10)

        self.lbl_client_sel = QLabel()
        self.lbl_client_sel.setStyleSheet("font-weight:700; color:#334155;")
        row_top.addWidget(self.lbl_client_sel)

        self.cmb_client = QComboBox()
        self.cmb_client.setEditable(True)
        self.cmb_client.setInsertPolicy(QComboBox.NoInsert)
        self.cmb_client.setMinimumWidth(260)
        self.cmb_client.setFixedHeight(36)
        has_client_1 = any(int(cl.get("Client_ID") or 0) == 1 for cl in self._clients_list)
        self._has_fallback_client_1 = not has_client_1
        if not has_client_1:
            self.cmb_client.addItem(f"{tr('versement.workspace.client_walkin')} (0)", 1)
        for cl in self._clients_list:
            cid = int(cl.get("Client_ID") or 0)
            if cid <= 0:
                continue
            cname = str(cl.get("Client_Name") or "")
            cph = str(cl.get("Phone") or "").strip()
            lbl = f"{cname} ({cph})" if cph else cname
            self.cmb_client.addItem(f"{lbl} [#{cid}]", cid)
        self.cmb_client.setEnabled(not self.read_only)
        row_top.addWidget(self.cmb_client, 2)

        self.chk_delivery = QCheckBox()
        self.chk_delivery.setEnabled(not self.read_only)
        row_top.addWidget(self.chk_delivery)

        self.txt_deliv_phone = QLineEdit()
        self.txt_deliv_phone.setFixedHeight(36)
        self.txt_deliv_phone.setMinimumWidth(145)
        self.txt_deliv_phone.setMaximumWidth(190)
        self.txt_deliv_phone.setReadOnly(self.read_only)
        row_top.addWidget(self.txt_deliv_phone)
        m_lay.addLayout(row_top)

        row_bot = QHBoxLayout()
        row_bot.setSpacing(10)

        self.txt_deliv_addr = QLineEdit()
        self.txt_deliv_addr.setFixedHeight(36)
        self.txt_deliv_addr.setMinimumWidth(240)
        self.txt_deliv_addr.setReadOnly(self.read_only)
        row_bot.addWidget(self.txt_deliv_addr, 2)

        self.txt_deliv_notes = QLineEdit()
        self.txt_deliv_notes.setFixedHeight(36)
        self.txt_deliv_notes.setMinimumWidth(200)
        self.txt_deliv_notes.setReadOnly(self.read_only)
        row_bot.addWidget(self.txt_deliv_notes, 2)

        self.cmb_sched_type = QComboBox()
        self.cmb_sched_type.setFixedHeight(36)
        self.cmb_sched_type.setMinimumWidth(145)
        self.cmb_sched_type.addItem(tr("versement.delivery_edit.sched_on_call"), "ON_CALL")
        self.cmb_sched_type.addItem(tr("versement.delivery_edit.sched_scheduled"), "SCHEDULED")
        self.cmb_sched_type.addItem(tr("versement.delivery_edit.sched_store_call"), "ON_STORE_CALL")
        self.cmb_sched_type.setEnabled(not self.read_only)
        row_bot.addWidget(self.cmb_sched_type)

        self.dt_sched_at = QDateTimeEdit(QDateTime.currentDateTime().addSecs(3600))
        self.dt_sched_at.setCalendarPopup(True)
        self.dt_sched_at.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.dt_sched_at.setFixedHeight(36)
        self.dt_sched_at.setMinimumWidth(145)
        self.dt_sched_at.setEnabled(False)
        row_bot.addWidget(self.dt_sched_at)

        def _sync_sched_controls() -> None:
            on_deliv = self.chk_delivery.isChecked() and not self.read_only
            self.cmb_sched_type.setEnabled(on_deliv)
            self.dt_sched_at.setEnabled(on_deliv and str(self.cmb_sched_type.currentData() or "") == "SCHEDULED")
        self._sync_sched_controls = _sync_sched_controls
        self.chk_delivery.toggled.connect(lambda _c: _sync_sched_controls())
        self.cmb_sched_type.currentIndexChanged.connect(lambda _i: _sync_sched_controls())

        m_lay.addLayout(row_bot)

        # Single clean read-only summary strip in tab_products (all delivery editing lives in BonDeliveryEditDialog!)
        self.lbl_deliv_summary = QLabel("")
        self.lbl_deliv_summary.setWordWrap(True)
        self.lbl_deliv_summary.setStyleSheet(
            "background:#F0FDFA; color:#0F766E; border:1px solid #99F6E4; "
            "border-radius:7px; padding:6px 10px; font-size:12px; font-weight:700;"
        )
        m_lay.addWidget(self.lbl_deliv_summary)

        # Keep hidden backing controls so existing save/reload logic remains 100% compatible
        self.chk_delivery.hide()
        self.txt_deliv_phone.hide()
        self.txt_deliv_addr.hide()
        self.txt_deliv_notes.hide()
        self.cmb_sched_type.hide()
        self.dt_sched_at.hide()

        lay.addWidget(meta_frame)

        # Splitter: Left Catalog (hidden in read_only), Right Lines
        splitter = QSplitter(Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        self._products_splitter = splitter

        self.left_cat_panel = QFrame()
        l_lay = QVBoxLayout(self.left_cat_panel)
        l_lay.setContentsMargins(0, 0, 6, 0)
        l_lay.setSpacing(6)

        self.txt_cat_search = QLineEdit()
        self.txt_cat_search.setFixedHeight(36)
        self.txt_cat_search.setClearButtonEnabled(True)
        self.txt_cat_search.textChanged.connect(self._filter_catalog)
        l_lay.addWidget(self.txt_cat_search)

        self.cat_table = QTableWidget(0, 4)
        self.cat_table.verticalHeader().setVisible(False)
        self.cat_table.verticalHeader().setDefaultSectionSize(40)
        self.cat_table.setAlternatingRowColors(True)
        self.cat_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.cat_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.cat_table.setWordWrap(False)
        self.cat_table.setTextElideMode(Qt.ElideRight)
        self.cat_table.doubleClicked.connect(self._on_catalog_double_click)
        self.cat_table.cellClicked.connect(self._on_catalog_cell_click)
        ch = self.cat_table.horizontalHeader()
        ch.setMinimumSectionSize(36)
        ch.setSectionResizeMode(0, QHeaderView.Stretch)
        ch.setSectionResizeMode(1, QHeaderView.Interactive)
        self.cat_table.setColumnWidth(1, 88)
        ch.setSectionResizeMode(2, QHeaderView.Interactive)
        self.cat_table.setColumnWidth(2, 56)
        ch.setSectionResizeMode(3, QHeaderView.Fixed)
        self.cat_table.setColumnWidth(3, 42)
        l_lay.addWidget(self.cat_table, 1)
        splitter.addWidget(self.left_cat_panel)
        self.left_cat_panel.setVisible(not self.read_only)

        right_panel = QFrame()
        r_lay = QVBoxLayout(right_panel)
        r_lay.setContentsMargins(6 if not self.read_only else 0, 0, 0, 0)
        r_lay.setSpacing(8)

        self.lines_table = QTableWidget(0, 6 if not self.read_only else 5)
        self.lines_table.setObjectName("UnifiedLinesTable")
        self.lines_table.verticalHeader().setVisible(False)
        self.lines_table.verticalHeader().setDefaultSectionSize(48)
        self.lines_table.setAlternatingRowColors(True)
        self.lines_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.lines_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.lines_table.setWordWrap(False)
        self.lines_table.setTextElideMode(Qt.ElideRight)
        lh = self.lines_table.horizontalHeader()
        lh.setMinimumSectionSize(38)
        lh.setSectionResizeMode(0, QHeaderView.Stretch)
        lh.setSectionResizeMode(1, QHeaderView.Fixed)
        self.lines_table.setColumnWidth(1, 94)
        lh.setSectionResizeMode(2, QHeaderView.Interactive)
        self.lines_table.setColumnWidth(2, 54)
        lh.setSectionResizeMode(3, QHeaderView.Fixed)
        self.lines_table.setColumnWidth(3, 92)
        lh.setSectionResizeMode(4, QHeaderView.Interactive)
        self.lines_table.setColumnWidth(4, 92)
        if not self.read_only:
            lh.setSectionResizeMode(5, QHeaderView.Fixed)
            self.lines_table.setColumnWidth(5, 42)
        r_lay.addWidget(self.lines_table, 1)

        save_bar = QHBoxLayout()
        self.lbl_edit_totals = QLabel()
        self.lbl_edit_totals.setStyleSheet("font-size: 13px; font-weight: 800; color: #0F172A;")
        save_bar.addWidget(self.lbl_edit_totals)
        save_bar.addStretch()

        self.btn_save_products = QPushButton()
        self.btn_save_products.setIcon(get_duotone_icon("check_white", 15))
        self.btn_save_products.setIconSize(QSize(15, 15))
        self.btn_save_products.setFixedHeight(38)
        self.btn_save_products.setCursor(Qt.PointingHandCursor)
        self.btn_save_products.setStyleSheet(
            "QPushButton { background:#0E7471; color:#FFFFFF; border:none; border-radius:7px; padding:0 18px; font-weight:700; }"
            "QPushButton:hover { background:#0A5C59; }"
            "QPushButton:disabled { background:#CBD5E1; color:#64748B; }"
        )
        self.btn_save_products.clicked.connect(self._save_products_changes)
        save_bar.addWidget(self.btn_save_products)
        if self.read_only:
            self.btn_save_products.hide()
        r_lay.addLayout(save_bar)

        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 6)
        splitter.setSizes([420, 680])
        lay.addWidget(splitter, 1)
        return w

    def _build_money_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        # KPI Strip
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)

        self.lbl_m_total = QLabel()
        self.lbl_m_paid = QLabel()
        self.lbl_m_balance = QLabel()
        for lbl, bg, fg in (
            (self.lbl_m_total, "#F1F5F9", "#0F172A"),
            (self.lbl_m_paid, "#ECFDF5", "#15803D"),
            (self.lbl_m_balance, "#FEF3C7", "#B45309"),
        ):
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet(
                f"background:{bg}; color:{fg}; border:1px solid #E2E8F0; border-radius:8px; padding:10px; font-size:13.5px; font-weight:800;"
            )
            kpi_row.addWidget(lbl, 1)
        lay.addLayout(kpi_row)

        # Explicit Manual Financial Actions
        act_row = FlowLayout(margin=0, h_spacing=8, v_spacing=8)
        self.btn_add_cash = QPushButton()
        self.btn_add_cash.setIcon(get_duotone_icon("payment_white", 15))
        self.btn_add_cash.setIconSize(QSize(15, 15))
        self.btn_add_cash.setFixedHeight(36)
        self.btn_add_cash.setCursor(Qt.PointingHandCursor)
        self.btn_add_cash.setStyleSheet(
            "QPushButton { background:#0E7471; color:#FFFFFF; border:none; border-radius:7px; padding:0 14px; font-weight:700; }"
            "QPushButton:hover { background:#0A5C59; }"
        )
        self.btn_add_cash.clicked.connect(self._on_add_payment)
        act_row.addWidget(self.btn_add_cash)

        self.btn_refund_or_avoir = QPushButton()
        self.btn_refund_or_avoir.setIcon(get_duotone_icon("return_arrow", 15))
        self.btn_refund_or_avoir.setIconSize(QSize(15, 15))
        self.btn_refund_or_avoir.setFixedHeight(36)
        self.btn_refund_or_avoir.setCursor(Qt.PointingHandCursor)
        self.btn_refund_or_avoir.setStyleSheet(
            "QPushButton { background:#FEF2F2; color:#B91C1C; border:1px solid #FCA5A5; border-radius:7px; padding:0 14px; font-weight:700; }"
            "QPushButton:hover { background:#FEE2E2; }"
            "QPushButton:disabled { background:#F1F5F9; color:#94A3B8; border-color:#CBD5E1; }"
        )
        self.btn_refund_or_avoir.clicked.connect(self._on_refund_or_avoir)
        act_row.addWidget(self.btn_refund_or_avoir)

        act_wrap = QWidget()
        act_wrap.setLayout(act_row)
        self._money_act_wrap = act_wrap
        lay.addWidget(act_wrap)
        act_wrap.setVisible(not self.read_only)

        self.money_table = QTableWidget(0, 5)
        self.money_table.verticalHeader().setVisible(False)
        self.money_table.verticalHeader().setDefaultSectionSize(40)
        self.money_table.setAlternatingRowColors(True)
        self.money_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        mh = self.money_table.horizontalHeader()
        mh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        mh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        mh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        mh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        mh.setSectionResizeMode(4, QHeaderView.Stretch)
        lay.addWidget(self.money_table, 1)
        return w

    def _build_history_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        top = QHBoxLayout()
        self.lbl_hist_sub = QLabel()
        self.lbl_hist_sub.setStyleSheet("font-size: 12.5px; font-weight: 700; color: #475569;")
        top.addWidget(self.lbl_hist_sub)
        top.addStretch()
        self.btn_hist_refresh = QPushButton()
        self.btn_hist_refresh.setIcon(get_duotone_icon("refresh", 14))
        self.btn_hist_refresh.setFixedHeight(32)
        self.btn_hist_refresh.clicked.connect(self._reload_bon_state)
        top.addWidget(self.btn_hist_refresh)
        lay.addLayout(top)

        self.hist_table = QTableWidget(0, 8)
        self.hist_table.verticalHeader().setVisible(False)
        self.hist_table.verticalHeader().setDefaultSectionSize(42)
        self.hist_table.setAlternatingRowColors(True)
        self.hist_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.hist_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.hist_table.setWordWrap(True)
        self.hist_table.cellDoubleClicked.connect(lambda r, _c: self._open_history_snapshot(r))
        hh = self.hist_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(6, QHeaderView.Stretch)
        hh.setSectionResizeMode(7, QHeaderView.Fixed)
        self.hist_table.setColumnWidth(7, 118)
        lay.addWidget(self.hist_table, 1)
        return w
