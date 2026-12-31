# -*- coding: utf-8 -*-

"""UI construction and retranslation mixin for DispatchDeskWidget."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)
from i18n import is_rtl, tr
from ui.icons import get_duotone_icon
from ui.widgets.appliance_desks._theme import (
    BORDER_SUBTLE,
    BRAND_TEAL,
    BRAND_TEAL_TINT,
    BUREAUX_TABLE_QSS,
    CARD_BG,
    FILTER_CHIP_QSS,
    INPUT_QSS,
    SLATE_OUTLINE_QSS,
    TEXT_PRIMARY,
)

class _DispatchDeskUiMixin:
    """UI layout construction and i18n retranslation for DispatchDeskWidget."""

    def _init_ui(self) -> None:
        self.setObjectName("DispatchDeskRoot")
        self.setStyleSheet(f"QWidget#DispatchDeskRoot {{ background-color: {CARD_BG}; }}")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 10)
        layout.setSpacing(10)

        # 0. Live Pending Voice/Task Notification Banner (from Admin upstairs)
        self.btn_warehouse_tasks_banner = QPushButton("")
        self.btn_warehouse_tasks_banner.setVisible(False)
        self.btn_warehouse_tasks_banner.setFixedHeight(38)
        self.btn_warehouse_tasks_banner.setCursor(Qt.PointingHandCursor)
        self.btn_warehouse_tasks_banner.setStyleSheet(
            "QPushButton { background:#FEF3C7; color:#92400E; border:2px solid #F59E0B; "
            "border-radius:9px; font-size:13px; font-weight:900; padding:0 14px; }"
            "QPushButton:hover { background:#FDE68A; }"
        )
        self.btn_warehouse_tasks_banner.clicked.connect(self._open_warehouse_tasks_from_banner)
        layout.addWidget(self.btn_warehouse_tasks_banner)

        # 1. Flat Top Header + Filters Section
        header = QFrame()
        header.setObjectName("DispatchHeaderCard")
        header.setStyleSheet(f"""
            QFrame#DispatchHeaderCard {{
                background-color: {CARD_BG};
                border: none;
                border-bottom: 1px solid {BORDER_SUBTLE};
            }}
            QFrame#DispatchHeaderCard QLabel {{
                border: none;
                background: transparent;
            }}
        """)
        header_v = QVBoxLayout(header)
        header_v.setContentsMargins(4, 4, 4, 10)
        header_v.setSpacing(8)

        # Row 1: Title + Status Filter Chips + Refresh
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(8)

        title_wrap = QWidget()
        title_wrap.setStyleSheet("background: transparent;")
        tw_lay = QHBoxLayout(title_wrap)
        tw_lay.setContentsMargins(0, 0, 0, 0)
        tw_lay.setSpacing(8)
        ic = QLabel()
        ic.setPixmap(get_duotone_icon("barcode_scan", 18).pixmap(18, 18))
        tw_lay.addWidget(ic)
        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet(f"font-size: 13.5px; font-weight: 800; color: {TEXT_PRIMARY};")
        tw_lay.addWidget(self.lbl_title)
        top_row.addWidget(title_wrap)

        # Status Filter Group: Tous / Non complétés (En attente) / Complétés
        self._status_filter_group = QButtonGroup(self)
        self._status_filter_group.setExclusive(True)

        self.btn_status_pending = QPushButton()
        self.btn_status_completed = QPushButton()
        self.btn_status_all = QPushButton()

        for btn, code in [
            (self.btn_status_pending, "PENDING"),
            (self.btn_status_completed, "COMPLETED"),
            (self.btn_status_all, "ALL"),
        ]:
            btn.setCheckable(True)
            btn.setFixedHeight(32)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(FILTER_CHIP_QSS)
            btn.setProperty("status_code", code)
            self._status_filter_group.addButton(btn)
            top_row.addWidget(btn)

        self.btn_status_pending.setChecked(True)
        self._status_filter_group.buttonClicked.connect(lambda _b: self._apply_order_filters())

        # Quick date filter (الكل / اليوم / أمس / تاريخ محدد) matching Entrée Magasin
        from PySide6.QtCore import QDate
        from PySide6.QtWidgets import QDateEdit
        self.cmb_date_filter = QComboBox()
        self.cmb_date_filter.addItem(get_duotone_icon("calendar", 14), tr("desks.dispatch.date_all").replace("📅", "").strip(), "ALL")
        self.cmb_date_filter.addItem(tr("desks.dispatch.date_today"), "TODAY")
        self.cmb_date_filter.addItem(tr("desks.dispatch.date_yesterday"), "YESTERDAY")
        self.cmb_date_filter.addItem(tr("desks.dispatch.date_custom"), "CUSTOM")
        self.cmb_date_filter.setIconSize(QSize(14, 14))
        self.cmb_date_filter.setFixedHeight(32)
        self.cmb_date_filter.setStyleSheet(
            "QComboBox { background:#FFFFFF; border:1.5px solid #CBD5E1; border-radius:6px; "
            "padding:0 8px; font-weight:700; font-size:11.5px; color:#0F172A; }"
        )
        self.cmb_date_filter.currentIndexChanged.connect(self._on_dispatch_date_filter_changed)
        top_row.addWidget(self.cmb_date_filter)

        self.date_dispatch_filter = QDateEdit(QDate.currentDate())
        self.date_dispatch_filter.setCalendarPopup(True)
        self.date_dispatch_filter.setDisplayFormat("yyyy-MM-dd")
        self.date_dispatch_filter.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.date_dispatch_filter.setFixedHeight(32)
        self.date_dispatch_filter.setVisible(False)
        self.date_dispatch_filter.setStyleSheet(
            "QDateEdit { background:#FFFFFF; border:1.5px solid #0F766E; border-radius:6px; "
            "padding:0 6px; font-weight:700; font-size:11.5px; color:#0F172A; }"
        )
        self.date_dispatch_filter.dateChanged.connect(lambda _d: self._apply_order_filters())
        top_row.addWidget(self.date_dispatch_filter)

        top_row.addStretch(1)

        self.lbl_status = QLabel()
        self.lbl_status.setMinimumHeight(30)
        self.lbl_status.setAlignment(Qt.AlignCenter)
        self.lbl_status.setStyleSheet(
            f"font-size: 11px; font-weight: 700; color: {BRAND_TEAL}; background-color: {BRAND_TEAL_TINT}; "
            f"border: none; border-radius: 6px; padding: 4px 9px;"
        )
        top_row.addWidget(self.lbl_status)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setIcon(get_duotone_icon("refresh", 16))
        self.btn_refresh.setIconSize(QSize(16, 16))
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.setFixedHeight(34)
        self.btn_refresh.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_refresh.clicked.connect(self.refresh_dispatch_queue)
        self.btn_refresh.setVisible(False)  # Avoid duplicate refresh CTA alongside tab-corner refresh
        top_row.addWidget(self.btn_refresh)
        header_v.addLayout(top_row)

        # Row 1b: Dispatch action tools (unclipped on 1280px in both FR & AR)
        tools_row = QHBoxLayout()
        tools_row.setContentsMargins(0, 0, 0, 0)
        tools_row.setSpacing(8)

        from PySide6.QtCore import QSettings
        self._sound_settings = QSettings("StockLam", "DispatchDesk")
        # Default False (opt-in) so non-target Sortie PCs never ring accidentally
        sound_enabled = self._sound_settings.value("bring_up_sound_enabled", False, type=bool)
        self.btn_route_planner = QPushButton()
        self.btn_route_planner.setObjectName("BtnDispatchRoutePlanner")
        self.btn_route_planner.setIcon(get_duotone_icon("truck_delivery", 15))
        self.btn_route_planner.setIconSize(QSize(15, 15))
        self.btn_route_planner.setCursor(Qt.PointingHandCursor)
        self.btn_route_planner.setFixedHeight(30)
        self.btn_route_planner.setStyleSheet(
            "QPushButton#BtnDispatchRoutePlanner { background:#F0FDFA; color:#0F766E; "
            "border:1.5px solid #5EEAD4; border-radius:6px; padding:0 10px; font-size:11.5px; font-weight:800; }"
            "QPushButton#BtnDispatchRoutePlanner:hover { background:#CCFBF1; border-color:#0F766E; }"
        )
        self.btn_route_planner.clicked.connect(self._open_route_planner)
        tools_row.addWidget(self.btn_route_planner)

        self.btn_entree_magasin = QPushButton()
        self.btn_entree_magasin.setObjectName("BtnDispatchEntreeMagasin")
        self.btn_entree_magasin.setIcon(get_duotone_icon("receipt_in", 15))
        self.btn_entree_magasin.setIconSize(QSize(15, 15))
        self.btn_entree_magasin.setCursor(Qt.PointingHandCursor)
        self.btn_entree_magasin.setFixedHeight(30)
        self.btn_entree_magasin.setStyleSheet(
            "QPushButton#BtnDispatchEntreeMagasin { background:#ECFDF5; color:#065F46; border:1.5px solid #6EE7B7; "
            "border-radius:6px; padding:0 10px; font-size:11.5px; font-weight:800; }"
            "QPushButton#BtnDispatchEntreeMagasin:hover { background:#D1FAE5; border-color:#10B981; }"
        )
        self.btn_entree_magasin.clicked.connect(self._open_entree_magasin)
        tools_row.addWidget(self.btn_entree_magasin)

        self.btn_request_slip_dispatch = QPushButton()
        self.btn_request_slip_dispatch.setObjectName("BtnDispatchRequestSlip")
        self.btn_request_slip_dispatch.setIcon(get_duotone_icon("order_doc", 15))
        self.btn_request_slip_dispatch.setIconSize(QSize(15, 15))
        self.btn_request_slip_dispatch.setCursor(Qt.PointingHandCursor)
        self.btn_request_slip_dispatch.setFixedHeight(30)
        self.btn_request_slip_dispatch.setStyleSheet(
            "QPushButton#BtnDispatchRequestSlip { background:#FFF7ED; color:#C2410C; border:1.5px solid #FDBA74; "
            "border-radius:6px; padding:0 10px; font-size:11.5px; font-weight:800; }"
            "QPushButton#BtnDispatchRequestSlip:hover { background:#FFEDD5; border-color:#F97316; }"
        )
        self.btn_request_slip_dispatch.clicked.connect(self._open_warehouse_slip_request)
        tools_row.addWidget(self.btn_request_slip_dispatch)

        self.btn_today_exit_bons = QPushButton()
        self.btn_today_exit_bons.setObjectName("BtnDispatchTodayExitBons")
        self.btn_today_exit_bons.setIcon(get_duotone_icon("stock_out", 15))
        self.btn_today_exit_bons.setIconSize(QSize(15, 15))
        self.btn_today_exit_bons.setCursor(Qt.PointingHandCursor)
        self.btn_today_exit_bons.setFixedHeight(30)
        self.btn_today_exit_bons.setStyleSheet(
            "QPushButton#BtnDispatchTodayExitBons { background:#EFF6FF; color:#1D4ED8; "
            "border:1.5px solid #93C5FD; border-radius:6px; padding:0 10px; font-size:11.5px; font-weight:800; }"
            "QPushButton#BtnDispatchTodayExitBons:hover { background:#DBEAFE; border-color:#2563EB; }"
        )
        self.btn_today_exit_bons.clicked.connect(self._open_today_exit_bons)
        tools_row.addWidget(self.btn_today_exit_bons)

        self.btn_entry_traces_dispatch = QPushButton()
        self.btn_entry_traces_dispatch.setObjectName("BtnDispatchEntryTraces")
        self.btn_entry_traces_dispatch.setIcon(get_duotone_icon("procurement", 15))
        self.btn_entry_traces_dispatch.setIconSize(QSize(15, 15))
        self.btn_entry_traces_dispatch.setCursor(Qt.PointingHandCursor)
        self.btn_entry_traces_dispatch.setFixedHeight(30)
        self.btn_entry_traces_dispatch.setStyleSheet(
            "QPushButton#BtnDispatchEntryTraces { background:#E0F2FE; color:#0369A1; "
            "border:1.5px solid #38BDF8; border-radius:6px; padding:0 10px; font-size:11.5px; font-weight:800; }"
            "QPushButton#BtnDispatchEntryTraces:hover { background:#BAE6FD; border-color:#0284C7; }"
        )
        self.btn_entry_traces_dispatch.clicked.connect(self._open_entry_traces_dialog)
        tools_row.addWidget(self.btn_entry_traces_dispatch)

        self.btn_target_pc = QPushButton()
        self.btn_target_pc.setObjectName("BtnDispatchTargetPC")
        self.btn_target_pc.setIcon(get_duotone_icon("cpu_automate", 14))
        self.btn_target_pc.setIconSize(QSize(14, 14))
        self.btn_target_pc.setCursor(Qt.PointingHandCursor)
        self.btn_target_pc.setFixedHeight(30)
        self.btn_target_pc.setStyleSheet(
            "QPushButton#BtnDispatchTargetPC { background:#FFFFFF; color:#475569; "
            "border:1px solid #CBD5E1; border-radius:6px; padding:0 10px; font-size:11.5px; font-weight:700; }"
            "QPushButton#BtnDispatchTargetPC:hover { background:#F1F5F9; border-color:#94A3B8; }"
        )
        self.btn_target_pc.clicked.connect(self._on_toggle_target_pc)
        tools_row.addWidget(self.btn_target_pc)
        tools_row.addStretch(1)
        self._update_target_pc_ui()
        header_v.addLayout(tools_row)

        # Row 2: Type Filter Chips (Tous / PC / PL / CR) + Search Input
        f_layout = QHBoxLayout()
        f_layout.setContentsMargins(0, 0, 0, 0)
        f_layout.setSpacing(8)

        self._type_filter_group = QButtonGroup(self)
        self._type_filter_group.setExclusive(True)

        self.btn_filter_all = QPushButton()
        self.btn_filter_pc = QPushButton()
        self.btn_filter_pl = QPushButton()
        self.btn_filter_cr = QPushButton()
        self.btn_filter_bring_up = QPushButton()
        self.btn_filter_urgent = QPushButton()

        for btn, code in [
            (self.btn_filter_all, "ALL"),
            (self.btn_filter_pc, "PC"),
            (self.btn_filter_pl, "PL"),
            (self.btn_filter_cr, "CR"),
            (self.btn_filter_bring_up, "BRING_UP"),
            (self.btn_filter_urgent, "URGENT"),
        ]:
            btn.setCheckable(True)
            btn.setFixedHeight(32)
            btn.setCursor(Qt.PointingHandCursor)
            if code == "BRING_UP":
                btn.setObjectName("BtnDispatchFilterBringUp")
                btn.setIcon(get_duotone_icon("arrow_up", 14))
                btn.setIconSize(QSize(14, 14))
                btn.setStyleSheet(
                    "QPushButton#BtnDispatchFilterBringUp { background:#F5F3FF; color:#6D28D9; border:1.5px solid #C4B5FD; "
                    "border-radius:16px; padding:0 10px; font-size:12px; font-weight:800; }"
                    "QPushButton#BtnDispatchFilterBringUp:checked { background:#6D28D9; color:#FFFFFF; border-color:#5B21B6; }"
                    "QPushButton#BtnDispatchFilterBringUp:hover:!checked { background:#EDE9FE; }"
                )
            elif code == "URGENT":
                btn.setObjectName("BtnDispatchFilterUrgent")
                btn.setIcon(get_duotone_icon("alert_warning", 14))
                btn.setIconSize(QSize(14, 14))
                btn.setStyleSheet(
                    "QPushButton#BtnDispatchFilterUrgent { background:#FEF2F2; color:#DC2626; border:1.5px solid #FCA5A5; "
                    "border-radius:16px; padding:0 10px; font-size:12px; font-weight:800; }"
                    "QPushButton#BtnDispatchFilterUrgent:checked { background:#DC2626; color:#FFFFFF; border-color:#B91C1C; }"
                    "QPushButton#BtnDispatchFilterUrgent:hover:!checked { background:#FEE2E2; }"
                )
            else:
                btn.setStyleSheet(FILTER_CHIP_QSS)
            btn.setProperty("filter_code", code)
            self._type_filter_group.addButton(btn)
            f_layout.addWidget(btn)

        self.btn_filter_all.setChecked(True)
        self._type_filter_group.buttonClicked.connect(lambda _b: self._apply_order_filters())

        self.txt_order_search = QLineEdit()
        self.txt_order_search.setFixedHeight(34)
        self.txt_order_search.setMinimumWidth(260)
        self.txt_order_search.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.txt_order_search.setClearButtonEnabled(True)
        self.txt_order_search.setStyleSheet(INPUT_QSS)
        self.txt_order_search.setPlaceholderText(tr("desks.dispatch.search_placeholder"))
        self.txt_order_search.textChanged.connect(self._apply_order_filters)
        self.txt_order_search.returnPressed.connect(self._on_search_enter)
        f_layout.addWidget(self.txt_order_search, 1)
        header_v.addLayout(f_layout)
        layout.addWidget(header)

        # 2. Bons Table (Pending & Completed)
        self.table = QTableWidget(0, 10)
        class _DispatchRowBgDelegate(QStyledItemDelegate):
            """Ensures custom row colors (BE green/red/blue/amber) ALWAYS show through QSS."""
            def paint(self, painter: QPainter, option, index) -> None:
                bg_val = index.data(Qt.BackgroundRole)
                bg_c = bg_val.color() if hasattr(bg_val, "color") else (bg_val if isinstance(bg_val, QColor) else None)
                if bg_c is None or not bg_c.isValid():
                    super().paint(painter, option, index)
                    return
                fg_val = index.data(Qt.ForegroundRole)
                fg_c = fg_val.color() if hasattr(fg_val, "color") else (fg_val if isinstance(fg_val, QColor) else QColor("#0F172A"))
                painter.save()
                r = option.rect
                painter.fillRect(r, bg_c)
                painter.setPen(QPen(QColor("#CBD5E1"), 1))
                painter.drawLine(r.left(), r.bottom(), r.right(), r.bottom())
                if option.state & QStyle.State_Selected:
                    painter.setPen(QPen(QColor("#0F766E"), 2))
                    painter.drawLine(r.left(), r.top() + 1, r.right(), r.top() + 1)
                    painter.drawLine(r.left(), r.bottom() - 1, r.right(), r.bottom() - 1)
                f_val = index.data(Qt.FontRole)
                painter.setFont(f_val if isinstance(f_val, QFont) else option.font)
                painter.setPen(fg_c)
                al_val = index.data(Qt.TextAlignmentRole)
                al = int(al_val) if al_val else int(Qt.AlignVCenter | Qt.AlignCenter)
                painter.drawText(r.adjusted(6, 2, -6, -2), al, str(index.data(Qt.DisplayRole) or ""))
                painter.restore()
        self.table.setItemDelegate(_DispatchRowBgDelegate(self.table))
        self.table.setHorizontalHeaderLabels([
            tr("desks.dispatch.col_bon_num"),
            tr("desks.dispatch.col_type"),
            tr("desks.dispatch.col_client"),
            tr("desks.dispatch.col_date"),
            tr("desks.dispatch.col_items"),
            tr("desks.dispatch.col_total_ttc"),
            tr("desks.dispatch.col_delivery"),
            tr("desks.dispatch.col_transporter"),
            tr("desks.dispatch.col_status"),
            tr("desks.dispatch.col_action"),
        ])
        self.table.setObjectName("DispatchBonsTable")
        self.table.setStyleSheet(
            BUREAUX_TABLE_QSS
            + "\nQTableWidget#DispatchBonsTable::item { padding: 2px 2px; font-size: 12px; }\n"
            + "QHeaderView::section { padding: 6px 4px; font-size: 11px; }\n"
        )
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(62)
        self.table.horizontalHeader().setFixedHeight(36)
        self.table.setShowGrid(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.doubleClicked.connect(self._on_table_double_clicked)

        hdr = self.table.horizontalHeader()
        hdr.setMinimumSectionSize(36)
        hdr.setSectionResizeMode(0, QHeaderView.Interactive)
        self.table.setColumnWidth(0, 70)
        hdr.setSectionResizeMode(1, QHeaderView.Interactive)
        self.table.setColumnWidth(1, 38)
        hdr.setSectionResizeMode(2, QHeaderView.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.Interactive)
        self.table.setColumnWidth(3, 74)
        hdr.setSectionResizeMode(4, QHeaderView.Interactive)
        self.table.setColumnWidth(4, 96)
        hdr.setSectionResizeMode(5, QHeaderView.Interactive)
        self.table.setColumnWidth(5, 80)
        hdr.setSectionResizeMode(6, QHeaderView.Interactive)
        self.table.setColumnWidth(6, 158)
        hdr.setSectionResizeMode(7, QHeaderView.Interactive)
        self.table.setColumnWidth(7, 95)
        hdr.setSectionResizeMode(8, QHeaderView.Interactive)
        self.table.setColumnWidth(8, 88)
        hdr.setSectionResizeMode(9, QHeaderView.Fixed)
        self.table.setColumnWidth(9, 178)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.ElideRight)
        layout.addWidget(self.table, 1)

        # Empty State
        self.dispatch_empty_state = QFrame()
        self.dispatch_empty_state.setObjectName("DispatchEmptyState")
        self.dispatch_empty_state.setStyleSheet(
            f"QFrame#DispatchEmptyState {{ background-color: {CARD_BG}; border: 1px solid {BORDER_SUBTLE}; border-radius: 6px; }}"
            "QFrame#DispatchEmptyState QLabel { border: none; background: transparent; }"
        )
        de_lay = QVBoxLayout(self.dispatch_empty_state)
        de_lay.setAlignment(Qt.AlignCenter)
        de_lay.setSpacing(10)

        de_icon = QLabel()
        de_icon.setAlignment(Qt.AlignCenter)
        de_icon.setPixmap(get_duotone_icon("truck_delivery", 40).pixmap(40, 40))
        de_lay.addWidget(de_icon)

        self.lbl_dispatch_empty_title = QLabel()
        self.lbl_dispatch_empty_title.setAlignment(Qt.AlignCenter)
        self.lbl_dispatch_empty_title.setStyleSheet(f"font-size: 14px; font-weight: 800; color: {TEXT_PRIMARY};")
        de_lay.addWidget(self.lbl_dispatch_empty_title)

        self.lbl_dispatch_empty_desc = QLabel()
        self.lbl_dispatch_empty_desc.setAlignment(Qt.AlignCenter)
        self.lbl_dispatch_empty_desc.setStyleSheet("font-size: 12px; color: #64748B;")
        de_lay.addWidget(self.lbl_dispatch_empty_desc)

        self.btn_empty_reset = QPushButton()
        self.btn_empty_reset.setIcon(get_duotone_icon("refresh", 16))
        self.btn_empty_reset.setIconSize(QSize(16, 16))
        self.btn_empty_reset.setFixedHeight(34)
        self.btn_empty_reset.setCursor(Qt.PointingHandCursor)
        self.btn_empty_reset.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_empty_reset.clicked.connect(self._reset_order_filters)
        de_lay.addWidget(self.btn_empty_reset, alignment=Qt.AlignCenter)
        self.dispatch_empty_state.setVisible(False)
        layout.addWidget(self.dispatch_empty_state, 1)

        # Shortcuts
        self._shortcut_f5 = QShortcut(QKeySequence(Qt.Key_F5), self)
        self._shortcut_f5.setContext(Qt.WidgetWithChildrenShortcut)
        self._shortcut_f5.activated.connect(self.refresh_dispatch_queue)

        self._shortcut_ctrl_r = QShortcut(QKeySequence("Ctrl+R"), self)
        self._shortcut_ctrl_r.setContext(Qt.WidgetWithChildrenShortcut)
        self._shortcut_ctrl_r.activated.connect(self.refresh_dispatch_queue)

        self._shortcut_esc = QShortcut(QKeySequence(Qt.Key_Escape), self)
        self._shortcut_esc.setContext(Qt.WidgetWithChildrenShortcut)
        self._shortcut_esc.activated.connect(self._reset_order_filters)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.lbl_title.setText(tr("desks.dispatch.title"))
        self.btn_status_pending.setToolTip(tr("desks.dispatch.chip_pending_tip"))
        self.btn_status_completed.setToolTip(tr("desks.dispatch.chip_completed_tip"))
        self.btn_status_all.setToolTip(tr("desks.dispatch.chip_all_tip"))
        self.lbl_status.setText(tr("desks.dispatch.lbl_hint"))
        self.btn_refresh.setText(tr("desks.dispatch.btn_refresh"))
        self.btn_refresh.setToolTip(tr("desks.dispatch.btn_refresh_tip"))

        self.btn_filter_all.setToolTip(tr("desks.dispatch.type_all_tip"))
        self.btn_filter_pc.setToolTip(tr("desks.dispatch.type_pc_tip"))
        self.btn_filter_pl.setToolTip(tr("desks.dispatch.type_pl_tip"))
        self.btn_filter_cr.setToolTip(tr("desks.dispatch.type_cr_tip"))
        self.txt_order_search.setPlaceholderText(tr("desks.dispatch.search_placeholder"))

        self.table.setHorizontalHeaderLabels([
            tr("desks.dispatch.col_bon_num"),
            tr("desks.dispatch.col_type"),
            tr("desks.dispatch.col_client"),
            tr("desks.dispatch.col_date"),
            tr("desks.dispatch.col_items"),
            tr("desks.dispatch.col_total_ttc"),
            tr("desks.dispatch.col_delivery"),
            tr("desks.dispatch.col_transporter"),
            tr("desks.dispatch.col_status"),
            tr("desks.dispatch.col_action"),
        ])
        self.lbl_dispatch_empty_title.setText(tr("desks.dispatch.empty_title"))
        self.lbl_dispatch_empty_desc.setText(tr("desks.dispatch.empty_desc"))
        self.btn_empty_reset.setText(tr("desks.dispatch.btn_empty_reset"))
        if hasattr(self, "chk_bring_up_sound"):
            self.chk_bring_up_sound.setText(tr("desks.dispatch.chk_sound_basement"))
        if hasattr(self, "cmb_date_filter"):
            _date_keys = ("desks.dispatch.date_all", "desks.dispatch.date_today", "desks.dispatch.date_yesterday", "desks.dispatch.date_custom")
            for _di, _dk in enumerate(_date_keys):
                if _di < self.cmb_date_filter.count():
                    _dt_txt = tr(_dk)
                    if _di == 0:
                        _dt_txt = _dt_txt.replace("📅", "").strip()
                    self.cmb_date_filter.setItemText(_di, _dt_txt)
        if hasattr(self, "btn_route_planner"):
            self.btn_route_planner.setText(tr("desks.dispatch.btn_route_planner").replace("🗺️", "").replace("🗺", "").strip())
            self.btn_route_planner.setToolTip(tr("desks.dispatch.btn_route_planner_tip"))
        if hasattr(self, "btn_entree_magasin"):
            self.btn_entree_magasin.setText(tr("desks.dispatch.btn_entree_magasin"))
            self.btn_entree_magasin.setToolTip(tr("desks.dispatch.btn_entree_magasin_tip"))
        if hasattr(self, "btn_request_slip_dispatch"):
            self.btn_request_slip_dispatch.setText(tr("desks.dispatch.btn_request_slip").replace("📝", "").strip())
            self.btn_request_slip_dispatch.setToolTip(tr("desks.dispatch.btn_request_slip_tip"))
        if hasattr(self, "btn_today_exit_bons"):
            self.btn_today_exit_bons.setText(tr("desks.dispatch.btn_today_exit_bons").replace("📤", "").strip())
            self.btn_today_exit_bons.setToolTip(tr("desks.dispatch.btn_today_exit_bons_tip"))
        if hasattr(self, "btn_entry_traces_dispatch"):
            self.btn_entry_traces_dispatch.setToolTip(tr("desks.dispatch.btn_entry_traces_tip"))
            self._apply_entry_traces_badge_ui(getattr(self, "_entry_traces_count", 0))
        if hasattr(self, "btn_target_pc"):
            self._update_target_pc_ui()

        self._update_filter_counts()
        if getattr(self, "_initial_load_done", False) or getattr(self, "_dispatch_orders", None):
            self._populate_bons_table()
