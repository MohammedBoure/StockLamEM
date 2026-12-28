# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/dispatch_desk_view.py
================================================
Dispatch Desk UI (Bureau de Sortie & Magasin - مكتب الإخراج والمخزن).
Displays all Caisse-confirmed Bons (both pending/incomplete and completed) with
status & type filters. Opening any Bon launches the large DispatchBonScanDialog
where the storekeeper performs a fresh complete scan of all pre-selected products
and confirms to emit a Bon de Sortie or Bon Rouge.
"""

import logging
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money
from ui.hardware.raw_input_filter import MultiScannerHIDManager
import qtawesome as qta
from ui.icons import get_duotone_icon
from ui.widgets.appliance_desks._theme import (
    BORDER_SUBTLE,
    BRAND_TEAL,
    BRAND_TEAL_TINT,
    BUREAUX_TABLE_QSS,
    CARD_BG,
    FILTER_CHIP_QSS,
    INPUT_QSS,
    PRIMARY_CTA_QSS,
    SLATE_OUTLINE_QSS,
    TEXT_PRIMARY,
)
from ui.widgets.appliance_desks.dispatch_bon_scan_dialog import (
    DispatchBonScanDialog,
    OrderDeliveryInfoDialog,
)
from ui.widgets.versement.bon_revision_dialogs import RevisionBarcodePromptDialog
from ui.widgets.appliance_desks.reschedule_delivery_dialog import (
    RescheduleDeliveryDialog,
)

logger = logging.getLogger("StockLam.UI.DispatchDesk")


class DispatchDeskWidget(QWidget):
    """
    Sortie Magasin workspace listing pending and completed Bons with filters
    and launching the large DispatchBonScanDialog for fresh scanning & Bon de Sortie / Bon Rouge confirmation.
    """

    stockDispatched = Signal(str, list)

    def __init__(
        self,
        data_manager=None,
        hid_manager: Optional[MultiScannerHIDManager] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.hid_manager = hid_manager or MultiScannerHIDManager()
        self.hid_manager.bind_scanner_to_session("SCANNER_DISPATCH", "DISPATCH_DESK_SESSION")
        self.hid_manager.register_session_callback(
            "DISPATCH_DESK_SESSION",
            lambda dev_id, code: self.process_scanned_barcode(code),
        )

        self._all_dispatch_orders: List[Dict[str, Any]] = []
        self._dispatch_orders: List[Dict[str, Any]] = []
        self._last_interacted_order_id: Optional[int] = None
        self._active_dialog: Optional[DispatchBonScanDialog] = None
        self._sync_managed_by_parent: bool = False
        self._last_sync_sig: Optional[str] = None
        self._cached_target_device: Optional[Dict[str, str]] = None
        self._target_device_loaded: bool = False
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.refresh_dispatch_queue()

        # Lightweight standalone cross-PC change poll (skipped if ApplianceWorkflowTab coordinates sync)
        self._bring_up_poll_timer = QTimer(self)
        self._bring_up_poll_timer.setInterval(10_000)
        self._bring_up_poll_timer.timeout.connect(self._poll_bring_up_updates)
        self._bring_up_poll_timer.start()

        # Repeat bring-up sound reminder every 15s ONLY when [MONTER_MAGASIN] is pending
        self._bring_up_reminder_timer = QTimer(self)
        self._bring_up_reminder_timer.setInterval(15_000)
        self._bring_up_reminder_timer.timeout.connect(self._check_bring_up_reminder)
        self._bring_up_reminder_timer.start()

        # Repeat urgent sortie sound reminder every 5 minutes (300_000 ms) ONLY when [URGENT] is pending
        self._urgent_reminder_timer = QTimer(self)
        self._urgent_reminder_timer.setInterval(300_000)
        self._urgent_reminder_timer.timeout.connect(self._check_urgent_reminder)
        self._urgent_reminder_timer.start()

        # Live voice/task notification poller for basement Magasinier (every 10s)
        self._wt_poll_timer = QTimer(self)
        self._wt_poll_timer.setInterval(20_000)
        self._wt_poll_timer.timeout.connect(self._refresh_warehouse_tasks_banner)
        self._wt_poll_timer.start()
        QTimer.singleShot(1200, self._refresh_warehouse_tasks_banner)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self._focus_primary_input)

    def _focus_primary_input(self) -> None:
        if hasattr(self, "txt_order_search"):
            self.txt_order_search.setFocus()

    def _refresh_warehouse_tasks_banner(self) -> None:
        if not hasattr(self, "btn_warehouse_tasks_banner"):
            return
        db = getattr(self.data_manager, "db", None)
        if not db:
            return
        try:
            with db.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                try:
                    cur.execute(
                        "SELECT COUNT(*) AS cnt, "
                        "SUM(CASE WHEN Audio_Blob IS NOT NULL THEN 1 ELSE 0 END) AS audio_cnt "
                        "FROM Warehouse_Tasks WHERE Status = 'PENDING'"
                    )
                    row = cur.fetchone() or {}
                finally:
                    cur.close()
            cnt = int(row.get("cnt") or 0)
            audio_cnt = int(row.get("audio_cnt") or 0)
            if cnt > 0:
                a_txt = f" (🎙️ {audio_cnt} صوتية)" if audio_cnt > 0 else ""
                self.btn_warehouse_tasks_banner.setText(
                    f"🔔 مهام معلّقة للمخزن ({cnt}){a_txt} — اضغط هنا للاستماع والتأكيد (✓ تم)"
                )
                self.btn_warehouse_tasks_banner.setVisible(True)
            else:
                self.btn_warehouse_tasks_banner.setVisible(False)
        except Exception:
            pass

    def _open_warehouse_tasks_from_banner(self) -> None:
        from ui.widgets.appliance_desks.warehouse_task_dialog import WarehouseTaskDialog
        dlg = WarehouseTaskDialog(data_manager=self.data_manager, parent=self, inbox_only=True)
        dlg.exec()
        self._refresh_warehouse_tasks_banner()

    def _reset_order_filters(self) -> None:
        if hasattr(self, "btn_status_all"):
            self.btn_status_all.setChecked(True)
        if hasattr(self, "btn_filter_all"):
            self.btn_filter_all.setChecked(True)
        if hasattr(self, "txt_order_search"):
            self.txt_order_search.clear()
        self._apply_order_filters()
        self._focus_primary_input()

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
        self.lbl_title.setStyleSheet(f"font-size: 14.5px; font-weight: 800; color: {TEXT_PRIMARY};")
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
        self.cmb_date_filter.addItem("📅 كل التواريخ" if is_rtl() else "📅 Toutes dates", "ALL")
        self.cmb_date_filter.addItem("اليوم" if is_rtl() else "Aujourd'hui", "TODAY")
        self.cmb_date_filter.addItem("أمس" if is_rtl() else "Hier", "YESTERDAY")
        self.cmb_date_filter.addItem("تاريخ محدد" if is_rtl() else "Date précise", "CUSTOM")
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
        from PySide6.QtWidgets import QCheckBox
        self._sound_settings = QSettings("StockLam", "DispatchDesk")
        # Default False (opt-in) so non-target Sortie PCs never ring accidentally
        sound_enabled = self._sound_settings.value("bring_up_sound_enabled", False, type=bool)
        self.btn_route_planner = QPushButton("🗺️ جولات السائقين" if is_rtl() else "🗺️ Tournées")
        self.btn_route_planner.setObjectName("BtnDispatchRoutePlanner")
        self.btn_route_planner.setCursor(Qt.PointingHandCursor)
        self.btn_route_planner.setFixedHeight(30)
        self.btn_route_planner.setToolTip(
            "اقتراح أفضل جولات الناقلين والتوصيل من الطاهير (وسط المدينة) حسب المحور والأولوية"
            if is_rtl()
            else "Optimiser les tournées Harbin depuis Taher (centre-ville)"
        )
        self.btn_route_planner.setStyleSheet(
            "QPushButton#BtnDispatchRoutePlanner { background:#F0FDFA; color:#0F766E; "
            "border:1.5px solid #5EEAD4; border-radius:6px; padding:0 12px; font-size:11.5px; font-weight:800; }"
            "QPushButton#BtnDispatchRoutePlanner:hover { background:#CCFBF1; border-color:#0F766E; }"
        )
        self.btn_route_planner.clicked.connect(self._open_route_planner)
        tools_row.addWidget(self.btn_route_planner)

        self.btn_entree_magasin = QPushButton("📥 دخول للمخزن" if is_rtl() else "📥 Entrée Magasin")
        self.btn_entree_magasin.setObjectName("BtnDispatchEntreeMagasin")
        self.btn_entree_magasin.setCursor(Qt.PointingHandCursor)
        self.btn_entree_magasin.setFixedHeight(30)
        self.btn_entree_magasin.setToolTip(
            "تأكيد دخول السلع المطلوبة من مخزن ETS Kenioua أو محل جيجل (اختيار ما وصل فعلياً + رقم البون N° BL)"
        )
        self.btn_entree_magasin.setStyleSheet(
            "QPushButton { background:#ECFDF5; color:#065F46; border:1.5px solid #6EE7B7; "
            "border-radius:6px; padding:0 10px; font-size:11.5px; font-weight:800; }"
            "QPushButton:hover { background:#D1FAE5; border-color:#10B981; }"
        )
        self.btn_entree_magasin.clicked.connect(self._open_entree_magasin)
        tools_row.addWidget(self.btn_entree_magasin)

        self.btn_request_slip_dispatch = QPushButton("📝 طلب سحب (عادي/مستعجل)" if is_rtl() else "📝 Demande retrait")
        self.btn_request_slip_dispatch.setObjectName("BtnDispatchRequestSlip")
        self.btn_request_slip_dispatch.setCursor(Qt.PointingHandCursor)
        self.btn_request_slip_dispatch.setFixedHeight(30)
        self.btn_request_slip_dispatch.setToolTip(
            "إنشاء وصل جلب سلعة يدوي (عادي أو مستعجل 🚨) من ETS Kenioua أو Magasin Jijel"
        )
        self.btn_request_slip_dispatch.setStyleSheet(
            "QPushButton { background:#FFF7ED; color:#C2410C; border:1.5px solid #FDBA74; "
            "border-radius:6px; padding:0 10px; font-size:11.5px; font-weight:800; }"
            "QPushButton:hover { background:#FFEDD5; border-color:#F97316; }"
        )
        self.btn_request_slip_dispatch.clicked.connect(self._open_warehouse_slip_request)
        tools_row.addWidget(self.btn_request_slip_dispatch)

        self.btn_today_exit_bons = QPushButton("📤 خرجوا اليوم (BS)" if is_rtl() else "📤 Sortis aujourd'hui")
        self.btn_today_exit_bons.setObjectName("BtnDispatchTodayExitBons")
        self.btn_today_exit_bons.setCursor(Qt.PointingHandCursor)
        self.btn_today_exit_bons.setFixedHeight(30)
        self.btn_today_exit_bons.setToolTip(
            "عرض كل وصولات الخروج (Bons de Sortie) التي خرجت اليوم أو في أي تاريخ"
            if is_rtl()
            else "Afficher tous les Bons de Sortie émis aujourd'hui"
        )
        self.btn_today_exit_bons.setStyleSheet(
            "QPushButton#BtnDispatchTodayExitBons { background:#EFF6FF; color:#1D4ED8; "
            "border:1.5px solid #93C5FD; border-radius:6px; padding:0 10px; font-size:11.5px; font-weight:800; }"
            "QPushButton#BtnDispatchTodayExitBons:hover { background:#DBEAFE; border-color:#2563EB; }"
        )
        self.btn_today_exit_bons.clicked.connect(self._open_today_exit_bons)
        tools_row.addWidget(self.btn_today_exit_bons)

        self.btn_entry_traces_dispatch = QPushButton(
            "📥 دخول السلعة اليوم" if is_rtl() else "📥 Entrées (Trace)"
        )
        self.btn_entry_traces_dispatch.setObjectName("BtnDispatchEntryTraces")
        self.btn_entry_traces_dispatch.setCursor(Qt.PointingHandCursor)
        self.btn_entry_traces_dispatch.setFixedHeight(30)
        self.btn_entry_traces_dispatch.setToolTip(
            "عرض بونات دخول السلعة (Trace فقط — المسجلة في Achats & Entrées مع رقم الـ BL)"
            if is_rtl()
            else "Voir les Bons d'Entrée / BL enregistrés dans Achats & Entrées (lecture seule)"
        )
        self.btn_entry_traces_dispatch.setStyleSheet(
            "QPushButton#BtnDispatchEntryTraces { background:#E0F2FE; color:#0369A1; "
            "border:1.5px solid #38BDF8; border-radius:6px; padding:0 10px; font-size:11.5px; font-weight:800; }"
            "QPushButton#BtnDispatchEntryTraces:hover { background:#BAE6FD; border-color:#0284C7; }"
        )
        self.btn_entry_traces_dispatch.clicked.connect(self._open_entry_traces_dialog)
        tools_row.addWidget(self.btn_entry_traces_dispatch)
        self._refresh_entry_traces_badge()

        self.btn_target_pc = QPushButton()
        self.btn_target_pc.setObjectName("BtnDispatchTargetPC")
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
        self._refresh_target_pc_state()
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
                btn.setStyleSheet(
                    "QPushButton { background:#F5F3FF; color:#6D28D9; border:1.5px solid #C4B5FD; "
                    "border-radius:16px; padding:0 12px; font-size:12px; font-weight:800; }"
                    "QPushButton:checked { background:#6D28D9; color:#FFFFFF; border-color:#5B21B6; }"
                    "QPushButton:hover:!checked { background:#EDE9FE; }"
                )
            elif code == "URGENT":
                btn.setStyleSheet(
                    "QPushButton { background:#FEF2F2; color:#DC2626; border:1.5px solid #FCA5A5; "
                    "border-radius:16px; padding:0 12px; font-size:12px; font-weight:800; }"
                    "QPushButton:checked { background:#DC2626; color:#FFFFFF; border-color:#B91C1C; }"
                    "QPushButton:hover:!checked { background:#FEE2E2; }"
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
        self.txt_order_search.setPlaceholderText(
            "Rechercher ou scanner N° Bon, N° Sortie, Client ou Téléphone..."
        )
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
            "N° Bon",
            "Type",
            "Client",
            "Date",
            "Articles",
            "Total TTC",
            "Livraison",
            "Transporteur",
            "Statut Sortie",
            "Action",
        ])
        self.table.setStyleSheet(BUREAUX_TABLE_QSS)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(68)
        self.table.horizontalHeader().setFixedHeight(38)
        self.table.setShowGrid(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.doubleClicked.connect(self._on_table_double_clicked)

        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(6, QHeaderView.Interactive)
        self.table.setColumnWidth(6, 245)
        hdr.setSectionResizeMode(7, QHeaderView.Interactive)
        self.table.setColumnWidth(7, 125)
        hdr.setSectionResizeMode(8, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(9, QHeaderView.Fixed)
        self.table.setColumnWidth(9, 280)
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

        self.lbl_dispatch_empty_title = QLabel("Aucun bon trouvé")
        self.lbl_dispatch_empty_title.setAlignment(Qt.AlignCenter)
        self.lbl_dispatch_empty_title.setStyleSheet(f"font-size: 14px; font-weight: 800; color: {TEXT_PRIMARY};")
        de_lay.addWidget(self.lbl_dispatch_empty_title)

        self.lbl_dispatch_empty_desc = QLabel(
            "Aucun bon ne correspond aux filtres sélectionnés (En attente / Complétés)."
        )
        self.lbl_dispatch_empty_desc.setAlignment(Qt.AlignCenter)
        self.lbl_dispatch_empty_desc.setStyleSheet("font-size: 12px; color: #64748B;")
        de_lay.addWidget(self.lbl_dispatch_empty_desc)

        self.btn_empty_reset = QPushButton("Afficher tous les bons")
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
        if hasattr(self, "btn_route_planner"):
            self.btn_route_planner.setText("🗺️ جولات السائقين" if is_rtl() else "🗺️ Tournées")
            self.btn_route_planner.setToolTip(
                "اقتراح أفضل جولات الناقلين والتوصيل من الطاهير (وسط المدينة) حسب المحور والأولوية"
                if is_rtl()
                else "Optimiser les tournées Harbin depuis Taher (centre-ville)"
            )
        if hasattr(self, "btn_target_pc"):
            self._update_target_pc_ui()

        self._update_filter_counts()
        self._populate_bons_table()

    def refresh_dispatch_queue(self) -> None:
        self._load_transporters_cache()
        orders: List[Dict[str, Any]] = []
        if self.data_manager and hasattr(self.data_manager, "bonds"):
            try:
                orders = self.data_manager.bonds.get_dispatch_order_queue(include_completed=True) or []
            except TypeError:
                orders = self.data_manager.bonds.get_dispatch_order_queue() or []
            except Exception as err:
                logger.error(f"Error fetching dispatch queue: {err}")
                orders = []

        self._all_dispatch_orders = [
            o for o in orders
            if str(o.get("Bond_Type") or "").upper() != "BON_VERSEMENT"
        ]
        current_bring_up_ids = {
            int(o.get("Order_ID"))
            for o in self._all_dispatch_orders
            if (
                o.get("Order_ID")
                and not self._is_order_completed(o)
                and self._order_short_type(o) == "PC"
                and self._is_bring_up_order(o)
            )
        }
        seen_ids = getattr(self, "_seen_bring_up_ids", None)
        if seen_ids is None:
            self._seen_bring_up_ids = set(current_bring_up_ids)
        else:
            new_ids = current_bring_up_ids - seen_ids
            self._seen_bring_up_ids = set(current_bring_up_ids)
            if new_ids and self._is_bring_up_sound_enabled():
                self._notify_bring_up_orders(new_ids)
        current_urgent_ids = {
            int(o.get("Order_ID"))
            for o in self._all_dispatch_orders
            if (
                o.get("Order_ID")
                and not self._is_order_completed(o)
                and self._is_urgent_order(o)
            )
        }
        seen_urg = getattr(self, "_seen_urgent_ids", None)
        if seen_urg is None:
            self._seen_urgent_ids = set(current_urgent_ids)
        else:
            new_urg = current_urgent_ids - seen_urg
            self._seen_urgent_ids = set(current_urgent_ids)
            if new_urg and self._is_bring_up_sound_enabled():
                self._notify_bring_up_orders(new_urg)

        current_delivery_ids = {
            int(o.get("Order_ID"))
            for o in self._all_dispatch_orders
            if (
                o.get("Order_ID")
                and not self._is_order_completed(o)
                and str(o.get("Delivery_Mode") or "").upper() == "WITH_DELIVERY"
            )
        }
        seen_deliv = getattr(self, "_seen_delivery_ids", None)
        if seen_deliv is None:
            self._seen_delivery_ids = set(current_delivery_ids)
        else:
            new_deliv = current_delivery_ids - seen_deliv
            self._seen_delivery_ids = set(current_delivery_ids)
            if new_deliv and self._is_bring_up_sound_enabled():
                self._notify_bring_up_orders(new_deliv)

        self._update_filter_counts()
        self._apply_order_filters()

    def _poll_bring_up_updates(self) -> None:
        """Periodically check lightweight DB sync signature so cross-PC updates arrive automatically."""
        from PySide6.QtWidgets import QApplication
        if getattr(self, "_sync_managed_by_parent", False):
            return
        if QApplication.activeModalWidget() is not None:
            return
        if getattr(self, "_active_dialog", None) is not None:
            return
        if not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        if self.isVisible() and hasattr(self, "txt_order_search") and self.txt_order_search.text().strip():
            return
        self._refresh_target_pc_state()
        bonds = self.data_manager.bonds
        get_sig = getattr(bonds, "get_sync_signature", None)
        if callable(get_sig):
            sig = get_sig()
            if isinstance(sig, str) and sig:
                if sig == self._last_sync_sig:
                    return
                self._last_sync_sig = sig
        self.refresh_dispatch_queue()

    @staticmethod
    def _local_device_identity() -> Dict[str, str]:
        try:
            from database.company_settings_manager import get_local_device_identity
            return get_local_device_identity()
        except Exception:
            import socket
            import uuid
            host = socket.gethostname() or "StockLam PC"
            return {"hostname": host, "device_id": f"{host}-{uuid.getnode():012x}"}

    def _refresh_target_pc_state(self) -> None:
        """Reload centrally stored basement target PC from Company_Settings."""
        target = None
        if self.data_manager and hasattr(self.data_manager, "company_settings"):
            getter = getattr(self.data_manager.company_settings, "get_bring_up_target_device", None)
            if callable(getter):
                try:
                    raw = getter()
                    if isinstance(raw, dict) and (raw.get("device_id") or raw.get("hostname")):
                        target = raw
                except Exception:
                    target = None
        self._cached_target_device = target
        self._target_device_loaded = True
        self._update_target_pc_ui()

    def _is_this_pc_bring_up_target(self) -> bool:
        """Return True ONLY if this PC is explicitly designated as the sous-sol PC (silent when unset)."""
        if not self._target_device_loaded:
            self._refresh_target_pc_state()
        target = self._cached_target_device
        if not isinstance(target, dict) or not (target.get("device_id") or target.get("hostname")):
            return False
        local = self._local_device_identity()
        t_id = str(target.get("device_id") or "").strip()
        t_host = str(target.get("hostname") or "").strip().lower()
        if t_id:
            return t_id == local["device_id"]
        return bool(t_host) and t_host == local["hostname"].lower()

    def _update_target_pc_ui(self) -> None:
        btn = getattr(self, "btn_target_pc", None)
        chk = getattr(self, "chk_bring_up_sound", None)
        if btn is None:
            return
        local = self._local_device_identity()
        target = self._cached_target_device if isinstance(self._cached_target_device, dict) else None
        btn.setToolTip("")

        if target is None:
            btn.setText(tr("desks.dispatch.btn_target_pc_set"))
            btn.setStyleSheet(
                "QPushButton#BtnDispatchTargetPC { background:#FFFFFF; color:#475569; "
                "border:1px solid #CBD5E1; border-radius:6px; padding:0 10px; font-size:11.5px; font-weight:700; }"
                "QPushButton#BtnDispatchTargetPC:hover { background:#F1F5F9; border-color:#94A3B8; }"
            )
            if chk is not None:
                chk.setEnabled(True)
                chk.setToolTip("")
        elif self._is_this_pc_bring_up_target():
            btn.setText(tr("desks.dispatch.btn_target_pc_active"))
            btn.setStyleSheet(
                "QPushButton#BtnDispatchTargetPC { background:#ECFDF5; color:#047857; "
                "border:1.5px solid #34D399; border-radius:6px; padding:0 10px; font-size:11.5px; font-weight:800; }"
                "QPushButton#BtnDispatchTargetPC:hover { background:#D1FAE5; }"
            )
            if chk is not None:
                chk.setEnabled(True)
                chk.setToolTip("")
        else:
            host = str(target.get("label") or target.get("hostname") or target.get("device_id") or "")
            btn.setText(tr("desks.dispatch.btn_target_pc_other", host=host))
            btn.setStyleSheet(
                "QPushButton#BtnDispatchTargetPC { background:#FFFBEB; color:#B45309; "
                "border:1px solid #FCD34D; border-radius:6px; padding:0 10px; font-size:11.5px; font-weight:700; }"
                "QPushButton#BtnDispatchTargetPC:hover { background:#FEF3C7; }"
            )
            if chk is not None:
                chk.setEnabled(False)
                chk.setToolTip("")

    def _on_toggle_target_pc(self) -> None:
        if not self.data_manager or not hasattr(self.data_manager, "company_settings"):
            QMessageBox.warning(self, tr("common.warning"), tr("desks.dispatch.target_pc_save_err"))
            return
        setter = getattr(self.data_manager.company_settings, "set_bring_up_target_device", None)
        if not callable(setter):
            QMessageBox.warning(self, tr("common.warning"), tr("desks.dispatch.target_pc_save_err"))
            return

        local = self._local_device_identity()
        target = self._cached_target_device if isinstance(self._cached_target_device, dict) else None
        if target is None:
            msg = tr("desks.dispatch.target_pc_confirm_msg", host=local["hostname"], local_id=local["device_id"])
            new_val = {"device_id": local["device_id"], "hostname": local["hostname"], "label": local["hostname"]}
            done_msg = tr("desks.dispatch.target_pc_set_ok", host=local["hostname"])
        elif self._is_this_pc_bring_up_target():
            msg = tr("desks.dispatch.target_pc_clear_msg", host=local["hostname"])
            new_val = None
            done_msg = tr("desks.dispatch.target_pc_clear_ok")
        else:
            cur_host = str(target.get("label") or target.get("hostname") or target.get("device_id") or "")
            msg = tr("desks.dispatch.target_pc_reassign_msg", current_host=cur_host, host=local["hostname"])
            new_val = {"device_id": local["device_id"], "hostname": local["hostname"], "label": local["hostname"]}
            done_msg = tr("desks.dispatch.target_pc_set_ok", host=local["hostname"])

        ans = QMessageBox.question(
            self,
            tr("desks.dispatch.target_pc_confirm_title"),
            msg,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if ans != QMessageBox.Yes:
            return

        # Setting or clearing the designated basement PC requires Admin approval
        from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal
        action_title = (
            "إلغاء تحديد حاسوب المخزن (Sous-sol)"
            if new_val is None
            else f"تحديد حاسوب المخزن: {local['hostname']}"
        )
        auth = AdminAuthModal(
            client_name=action_title,
            requested_amount=0.0,
            data_manager=self.data_manager,
            parent=self,
            window_title="موافقة الأدمن — حاسوب المخزن",
            header_title="تغيير إعداد حاسوب المخزن (Sous-sol) يتطلب موافقة الأدمن",
            amount_label="العملية",
            confirm_text="مصادقة وتأكيد",
            show_credit_limit=False,
        )
        if auth.exec() != QDialog.Accepted:
            return
        if not setter(new_val):
            QMessageBox.critical(self, tr("common.error"), tr("desks.dispatch.target_pc_save_err"))
            return
        if new_val is not None and hasattr(self, "chk_bring_up_sound"):
            self.chk_bring_up_sound.setChecked(True)
        self._refresh_target_pc_state()
        QMessageBox.information(self, tr("common.success"), done_msg)

    def _notify_bring_up_orders(self, new_ids: set) -> None:
        """Play audible alert and flash taskbar when new [MONTER_MAGASIN] bons arrive."""
        self._play_bring_up_chime()
        try:
            from PySide6.QtWidgets import QApplication
            win = self.window()
            if win is not None:
                QApplication.alert(win, 0)
        except Exception:
            pass

    def _is_bring_up_sound_enabled(self) -> bool:
        """Automatic: sound alerts are ALWAYS ON on the designated sous-sol PC, silent everywhere else."""
        return self._is_this_pc_bring_up_target()

    def _check_bring_up_reminder(self) -> None:
        """Play sound every 15s ONLY if there is a pending bring-up-to-shop ([MONTER_MAGASIN]) order."""
        if not self._is_bring_up_sound_enabled():
            return
        has_bring_up = any(
            not self._is_order_completed(o)
            and self._order_short_type(o) == "PC"
            and self._is_bring_up_order(o)
            for o in self._all_dispatch_orders
        )
        if has_bring_up:
            self._play_bring_up_chime()

    def _check_urgent_reminder(self) -> None:
        """Play sound every 5 minutes ONLY if there is a pending urgent sortie ([URGENT]) order."""
        if not self._is_bring_up_sound_enabled():
            return
        has_urgent = any(
            not self._is_order_completed(o)
            and self._is_urgent_order(o)
            for o in self._all_dispatch_orders
        )
        if has_urgent:
            self._play_bring_up_chime()

    @staticmethod
    def _is_bring_up_order(order: Dict[str, Any]) -> bool:
        return "[MONTER_MAGASIN]" in str(order.get("Delivery_Notes") or "")

    @staticmethod
    def _is_urgent_order(order: Dict[str, Any]) -> bool:
        return "[URGENT]" in str(order.get("Delivery_Notes") or "")

    @staticmethod
    def _is_client_called_order(order: Dict[str, Any]) -> bool:
        return "[CLIENT_APPELÉ]" in str(order.get("Delivery_Notes") or "")

    @staticmethod
    def _is_delivery_delivered(order: Dict[str, Any]) -> bool:
        return "[DÉLIVRÉ]" in str(order.get("Delivery_Notes") or "")

    @staticmethod
    def _is_returned_to_shop(order: Dict[str, Any]) -> bool:
        return "[RETOUR_MAGASIN]" in str(order.get("Delivery_Notes") or "")

    @staticmethod
    def _delivered_trace_line(order: Dict[str, Any]) -> str:
        for ln in reversed(str(order.get("Delivery_Notes") or "").splitlines()):
            if "[DÉLIVRÉ]" in ln:
                return ln.strip()
        return ""

    @staticmethod
    def _play_bring_up_chime() -> None:
        import threading
        def _beep() -> None:
            try:
                import winsound
                winsound.MessageBeep(winsound.MB_ICONHAND)
                for freq, dur in (
                    (1900, 180),
                    (1100, 140),
                    (2100, 180),
                    (1100, 140),
                    (2300, 260),
                ):
                    winsound.Beep(freq, dur)
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            except Exception:
                try:
                    from PySide6.QtWidgets import QApplication
                    QApplication.beep()
                except Exception:
                    pass
        threading.Thread(target=_beep, daemon=True).start()

    @staticmethod
    def _order_short_type(order: Dict[str, Any]) -> str:
        b_type = str(order.get("Bond_Type") or "").strip().upper()
        if b_type == "BON_LIVRAISON":
            return "PL"
        if b_type == "BON_CREDIT":
            return "CR"
        if b_type == "BON_C":
            return "PC"
        ord_num = str(order.get("Order_Number") or "").upper()
        if ord_num.startswith(("3-PL", "PL-", "3-BLV", "BLV-")):
            return "PL"
        if ord_num.startswith(("2-CR", "CR-", "2-BCR", "BCR-")):
            return "CR"
        return "PC"

    @staticmethod
    def _is_order_completed(order: Dict[str, Any]) -> bool:
        if "Is_Completed" in order:
            return bool(order.get("Is_Completed"))
        return str(order.get("Status") or "").upper() in ("COMPLETED", "DISPATCHED_PENDING_COD")

    def _update_filter_counts(self) -> None:
        orders = self._all_dispatch_orders
        pending_cnt = sum(1 for o in orders if not self._is_order_completed(o))
        completed_cnt = len(orders) - pending_cnt

        self.btn_status_pending.setText(tr("desks.dispatch.chip_pending", count=pending_cnt))
        self.btn_status_completed.setText(tr("desks.dispatch.chip_completed", count=completed_cnt))
        self.btn_status_all.setText(tr("desks.dispatch.chip_all", count=len(orders)))

        pc_cnt = sum(1 for o in orders if self._order_short_type(o) == "PC")
        pl_cnt = sum(1 for o in orders if self._order_short_type(o) == "PL")
        cr_cnt = sum(1 for o in orders if self._order_short_type(o) == "CR")
        up_cnt = sum(
            1
            for o in orders
            if self._order_short_type(o) == "PC" and self._is_bring_up_order(o)
        )
        self.btn_filter_all.setText(tr("desks.dispatch.type_all", count=len(orders)))
        self.btn_filter_pc.setText(tr("desks.dispatch.type_pc", count=pc_cnt))
        self.btn_filter_pl.setText(tr("desks.dispatch.type_pl", count=pl_cnt))
        self.btn_filter_cr.setText(tr("desks.dispatch.type_cr", count=cr_cnt))
        if hasattr(self, "btn_filter_bring_up"):
            self.btn_filter_bring_up.setText(tr("desks.dispatch.type_bring_up", count=up_cnt))
        if hasattr(self, "btn_filter_urgent"):
            urg_cnt = sum(1 for o in orders if self._is_urgent_order(o))
            self.btn_filter_urgent.setText(f"مستعجل ({urg_cnt})")

    def _on_dispatch_date_filter_changed(self) -> None:
        if hasattr(self, "cmb_date_filter") and hasattr(self, "date_dispatch_filter"):
            self.date_dispatch_filter.setVisible(str(self.cmb_date_filter.currentData() or "ALL") == "CUSTOM")
        self._apply_order_filters()

    def _apply_order_filters(self) -> None:
        orders = self._all_dispatch_orders
        status_code = "ALL"
        if self._status_filter_group.checkedButton():
            status_code = str(self._status_filter_group.checkedButton().property("status_code") or "ALL")

        date_mode = str(self.cmb_date_filter.currentData() or "ALL") if hasattr(self, "cmb_date_filter") else "ALL"
        target_date_str = ""
        if date_mode == "TODAY":
            from PySide6.QtCore import QDate
            target_date_str = QDate.currentDate().toString("yyyy-MM-dd")
        elif date_mode == "YESTERDAY":
            from PySide6.QtCore import QDate
            target_date_str = QDate.currentDate().addDays(-1).toString("yyyy-MM-dd")
        elif date_mode == "CUSTOM" and hasattr(self, "date_dispatch_filter"):
            target_date_str = self.date_dispatch_filter.date().toString("yyyy-MM-dd")

        type_code = "ALL"
        if self._type_filter_group.checkedButton():
            type_code = str(self._type_filter_group.checkedButton().property("filter_code") or "ALL")

        q = self.txt_order_search.text().strip().lower()
        q_norm = q.replace("-", "").replace(" ", "")

        filtered: List[Dict[str, Any]] = []
        for o in orders:
            is_comp = self._is_order_completed(o)
            if status_code == "PENDING" and is_comp:
                continue
            if status_code == "COMPLETED" and not is_comp:
                continue

            if target_date_str:
                ord_d = str(o.get("Order_Date") or "")[:10]
                exit_d = str(o.get("Exit_Timestamp") or "")[:10]
                if target_date_str not in (ord_d, exit_d):
                    continue

            short_t = self._order_short_type(o)
            if type_code == "BRING_UP":
                if not (short_t == "PC" and self._is_bring_up_order(o)):
                    continue
            elif type_code == "URGENT":
                if not self._is_urgent_order(o):
                    continue
            elif type_code != "ALL" and short_t != type_code:
                continue

            if q:
                ord_num = str(o.get("Order_Number") or "").lower()
                ord_norm = ord_num.replace("-", "").replace(" ", "")
                exit_num = str(o.get("Exit_Bond_Number") or "").lower()
                client_name = str(o.get("Client_Name") or "").lower()
                phone = str(o.get("Client_Phone") or o.get("Phone") or "").lower()
                phone_norm = phone.replace("-", "").replace(" ", "")
                transporter_name = str(o.get("Transporter_Name") or "").lower()
                transporter_phone = str(o.get("Transporter_Phone") or "").lower()
                deliv_hay = " ".join([
                    str(o.get("Delivery_Address") or ""),
                    str(o.get("Delivery_Phone") or ""),
                    str(o.get("Delivery_Notes") or ""),
                    str(o.get("Delivery_Mode") or ""),
                ]).lower()
                line_codes = " ".join(
                    f"{ln.get('Barcode', '')} {ln.get('Manuf_Cat_No', '')} {ln.get('Batch_Barcodes', '')}"
                    for ln in (o.get("lines") or [])
                ).lower()
                if not (
                    q in ord_num
                    or (q_norm and q_norm in ord_norm)
                    or q in exit_num
                    or q in client_name
                    or q in phone
                    or (q_norm and q_norm in phone_norm)
                    or q in transporter_name
                    or q in transporter_phone
                    or q in deliv_hay
                    or q in line_codes
                ):
                    continue
            filtered.append(o)

        def _priority_key(o: Dict[str, Any]):
            is_c = self._is_order_completed(o)
            d_mode = str(o.get("Delivery_Mode") or "").upper()
            d_sched = str(o.get("Delivery_Schedule_Type") or "").upper()
            d_req_str = str(o.get("Delivery_Requested_At") or "").strip()[:19]
            oid = int(o.get("Order_ID") or 0)
            if is_c:
                # Completed: In-delivery first, then delivered (newest first)
                deliv_rank = 1 if self._is_delivery_delivered(o) else 0
                return (1, deliv_rank, "", -oid)
            # Pending: 1=Urgent, 2=Bring-up, 3=Client called, 4=Scheduled delivery, 5=Sans livraison, 6=ON_CALL
            if self._is_urgent_order(o):
                p_rank = 0
            elif self._is_bring_up_order(o):
                p_rank = 1
            elif self._is_client_called_order(o):
                p_rank = 2
            elif d_mode == "WITH_DELIVERY" and d_sched != "ON_CALL":
                p_rank = 3
            elif d_sched == "ON_CALL":
                p_rank = 5
            else:
                p_rank = 4
            # Earlier scheduled time first (orders without a time sort after timed ones within same priority)
            time_key = d_req_str if d_req_str else "9999-99-99 99:99:99"
            return (0, p_rank, time_key, oid)

        filtered.sort(key=_priority_key)

        self._dispatch_orders = filtered
        self._populate_bons_table()

    def _populate_bons_table(self) -> None:
        self.table.setRowCount(0)
        self._table_be_slips: List[Dict[str, Any]] = []
        show_be = not (hasattr(self, "btn_status_completed") and self.btn_status_completed.isChecked())
        # Show pending Bon d'Entrée (BE) slips inside the SAME waiting queue, pinned at top
        try:
            from database.warehouse_slip_manager import list_slips
            db_obj = getattr(self.data_manager, "db", None) if self.data_manager else None
            if show_be:
                status_sel = ""
                if self._status_filter_group.checkedButton():
                    status_sel = str(self._status_filter_group.checkedButton().property("status_code") or "ALL")
                self._table_be_slips = list_slips(
                    limit=50,
                    only_pending=(status_sel == "PENDING"),
                    status_filter=("ARRIVED" if status_sel == "COMPLETED" else None),
                    db=db_obj,
                )
        except Exception:
            self._table_be_slips = []

        be_offset = len(self._table_be_slips)
        has_rows = (be_offset + len(self._dispatch_orders)) > 0
        self.table.setVisible(has_rows)
        self.dispatch_empty_state.setVisible(not has_rows)
        has_completed = any(self._is_order_completed(o) for o in self._dispatch_orders)
        min_action_w = 350 if has_completed else 270
        max_action_w = min_action_w
        bold_font = QFont("Segoe UI", 10, QFont.Bold)

        for be_idx, slip in enumerate(self._table_be_slips):
            self.table.insertRow(be_idx)
            is_urg = bool(int(slip.get("Is_Urgent") or 0))
            fee_da = int(slip.get("Driver_Fee_DA") or 0)
            stage = str(slip.get("Driver_Stage") or "WAITING").upper()
            acc_t = str(slip.get("Driver_Accepted_At") or "")[11:16]
            way_t = str(slip.get("Driver_OnWay_At") or "")[11:16]

            be_status = str(slip.get("Status") or "PENDING").upper()
            if be_status in ("ARRIVED", "CONFIRMED"):
                done_t = str(slip.get("Updated_At") or slip.get("Created_At") or "")[11:16]
                bl_ref_s = str(slip.get("Warehouse_BL_Ref") or "").strip()
                row_bg_hex, row_border_hex = "#86EFAC", "#059669"
                fg_main = QColor("#065F46")
                status_txt = f"🟢 دخل للمخزن {done_t}" + (f" ({bl_ref_s})" if bl_ref_s else "")
                status_fg = QColor("#065F46")
            elif be_status == "CANCELLED":
                row_bg_hex, row_border_hex = "#E2E8F0", "#94A3B8"
                fg_main = QColor("#475569")
                status_txt = "⛔ ملغى"
                status_fg = QColor("#475569")
            elif stage == "ON_THE_WAY":
                row_bg_hex, row_border_hex = "#BAE6FD", "#0284C7"
                fg_main = QColor("#0C4A6E")
                status_txt = f"🚚 في الطريق للمحل ({way_t})" if way_t else "🚚 في الطريق للمحل"
                status_fg = QColor("#0369A1")
            elif stage == "ACCEPTED":
                row_bg_hex, row_border_hex = "#FDE68A", "#D97706"
                fg_main = QColor("#78350F")
                status_txt = f"🟡 قبلها السائق ({acc_t})" if acc_t else "🟡 قبلها السائق"
                status_fg = QColor("#92400E")
            elif is_urg:
                row_bg_hex, row_border_hex = "#FECACA", "#DC2626"
                fg_main = QColor("#7F1D1D")
                status_txt = "🚨 ينتظر قبول سائق معتمد"
                status_fg = QColor("#7F1D1D")
            else:
                row_bg_hex, row_border_hex = "#FEE2E2", "#EF4444"
                fg_main = QColor("#991B1B")
                status_txt = "🔴 ينتظر قبول سائق معتمد"
                status_fg = QColor("#991B1B")

            row_bg = QColor(row_bg_hex)
            sref = str(slip.get("Slip_Ref") or "")
            items = slip.get("items") or []
            tot_q = sum(int(it.get("qty") or 0) for it in items)

            cells = [
                (sref, True, Qt.AlignCenter, fg_main),
                ("📥 دخول BE", True, Qt.AlignCenter, fg_main),
                (f"من: {slip.get('Source_Short') or '—'}", True, Qt.AlignVCenter | Qt.AlignRight, fg_main),
                (str(slip.get("Created_At") or "")[:16], True, Qt.AlignCenter, fg_main),
                (f"{len(items)} أصناف • {tot_q} قطع", True, Qt.AlignCenter, fg_main),
                (f"🚨 {fee_da} DA" if is_urg else "—", True, Qt.AlignCenter, QColor("#991B1B") if is_urg else fg_main),
                ("🚨 دخول مستعجل للمخزن" if is_urg else "دخول للمخزن (BE)", True, Qt.AlignCenter, QColor("#991B1B") if is_urg else fg_main),
                (f"🛡️ {slip.get('Driver_Name') or '—'}", True, Qt.AlignCenter, fg_main),
                (status_txt, True, Qt.AlignCenter, status_fg),
            ]
            for col_i, (txt, is_b, align, fg_c) in enumerate(cells):
                it = QTableWidgetItem(txt)
                it.setTextAlignment(align)
                it.setData(Qt.BackgroundRole, row_bg)
                it.setForeground(fg_c)
                if is_b:
                    it.setFont(bold_font)
                self.table.setItem(be_idx, col_i, it)

            aw = QWidget()
            aw.setStyleSheet(
                f"background-color: {row_bg_hex}; border-left: 4px solid {row_border_hex};"
            )
            al = QHBoxLayout(aw)
            al.setContentsMargins(8, 4, 8, 4)
            al.setSpacing(6)
            if be_status in ("ARRIVED", "CONFIRMED"):
                btn_in = QPushButton("👁️ تم الدخول (مقفل)")
                btn_in.setStyleSheet(
                    "QPushButton { background:#FFFFFF; color:#065F46; border:1.5px solid #059669; "
                    "border-radius:6px; padding:0 14px; font-size:12px; font-weight:800; }"
                    "QPushButton:hover { background:#DCFCE7; }"
                )
            elif be_status == "CANCELLED":
                btn_in = QPushButton("⛔ ملغى (عرض)")
                btn_in.setStyleSheet(
                    "QPushButton { background:#FFFFFF; color:#64748B; border:1px solid #94A3B8; "
                    "border-radius:6px; padding:0 14px; font-size:12px; font-weight:700; }"
                    "QPushButton:hover { background:#E2E8F0; }"
                )
            else:
                btn_in = QPushButton("✅ تأكيد الاستلام ← ستوك")
                btn_bg = "#B91C1C" if is_urg else "#047857"
                btn_hv = "#991B1B" if is_urg else "#065F46"
                btn_in.setStyleSheet(
                    f"QPushButton {{ background:{btn_bg}; color:#FFFFFF; border:none; border-radius:6px; "
                    "padding:0 14px; font-size:12px; font-weight:800; }"
                    f"QPushButton:hover {{ background:{btn_hv}; }}"
                )
            btn_in.setFixedHeight(36)
            btn_in.setCursor(Qt.PointingHandCursor)
            sid = int(slip.get("Slip_ID") or 0)
            btn_in.clicked.connect(lambda _=False, x=sid: self._open_entree_magasin(initial_slip_id=x))
            al.addWidget(btn_in)
            self.table.setCellWidget(be_idx, 9, aw)
            hw = aw.sizeHint().width() + 24
            if hw > max_action_w:
                max_action_w = hw

        if show_be and hasattr(self, "btn_entree_magasin"):
            base_be = "📥 دخول للمخزن" if is_rtl() else "📥 Entrée Magasin"
            self.btn_entree_magasin.setText(f"{base_be} ({be_offset})" if be_offset > 0 else base_be)
        else:
            self._refresh_entree_badge()

        for ord_idx, order in enumerate(self._dispatch_orders):
            row_idx = be_offset + ord_idx
            self.table.insertRow(row_idx)
            is_comp = self._is_order_completed(order)
            short_t = self._order_short_type(order)
            ord_num = str(order.get("Order_Number") or f"#{order.get('Order_ID', '')}")
            client_name = str(order.get("Client_Name") or tr("desks.dispatch.client_walkin"))
            d_mode_row = str(order.get("Delivery_Mode") or "").upper()
            d_phone_row = str(order.get("Delivery_Phone") or "").strip()
            phone = (d_phone_row if (d_mode_row == "WITH_DELIVERY" and d_phone_row) else str(order.get("Client_Phone") or d_phone_row or "")).strip()
            client_disp = f"{client_name} ({phone})" if phone else client_name
            date_disp = str(order.get("Order_Date") or "")[:16]

            lines = order.get("lines") or []
            total_units = sum(int(l.get("Quantity_Ordered") or 0) for l in lines)
            disp_units = sum(int(l.get("Quantity_Dispatched") or 0) for l in lines)
            if is_comp and disp_units == 0 and total_units > 0:
                disp_units = total_units
            articles_disp = tr("desks.dispatch.articles_fmt", disp=disp_units, total=total_units, refs=len(lines))
            total_ttc = float(order.get("Total_Amount_TTC") or 0.0)

            disp_ord_num = f"\u2066{ord_num}\u2069" if (is_rtl() and ord_num) else ord_num
            it_num = QTableWidgetItem(disp_ord_num)
            it_num.setFont(bold_font)
            it_num.setData(Qt.UserRole, order)
            self.table.setItem(row_idx, 0, it_num)

            it_type = QTableWidgetItem(short_t)
            it_type.setTextAlignment(Qt.AlignCenter)
            it_type.setFont(bold_font)
            type_colors = {"PC": "#0F766E", "PL": "#B45309", "CR": "#1D4ED8"}
            it_type.setForeground(QColor(type_colors.get(short_t, "#334155")))
            self.table.setItem(row_idx, 1, it_type)

            self.table.setItem(row_idx, 2, QTableWidgetItem(client_disp))

            it_date = QTableWidgetItem(date_disp)
            it_date.setTextAlignment(Qt.AlignCenter)
            it_date.setForeground(QColor("#475569"))
            self.table.setItem(row_idx, 3, it_date)

            it_art = QTableWidgetItem(articles_disp)
            it_art.setTextAlignment(Qt.AlignCenter)
            if lines:
                tip_lines = []
                for ln in lines:
                    bc = str(ln.get("Barcode") or ln.get("Manuf_Cat_No") or "").strip()
                    pname = str(ln.get("Product_Name") or "").strip()
                    q_ord = int(ln.get("Quantity_Ordered") or 0)
                    tip_lines.append(f"[{bc}] {pname} × {q_ord}" if bc else f"{pname} × {q_ord}")
                it_art.setToolTip("\n".join(tip_lines))
            self.table.setItem(row_idx, 4, it_art)

            it_tot = QTableWidgetItem(f"\u2066{format_money(total_ttc)} DA\u2069")
            it_tot.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_tot.setFont(bold_font)
            self.table.setItem(row_idx, 5, it_tot)

            # Column 6: Delivery summary + full tooltip
            d_mode = str(order.get("Delivery_Mode") or "").upper()
            d_payer = str(order.get("Delivery_Cost_Payer") or "").upper()
            d_sched = str(order.get("Delivery_Schedule_Type") or "").upper()
            d_req = str(order.get("Delivery_Requested_At") or "")[:16]
            d_addr = str(order.get("Delivery_Address") or "").strip()
            d_phone = str(order.get("Delivery_Phone") or "").strip()
            d_notes = str(order.get("Delivery_Notes") or "").strip()
            is_bring_up = self._is_bring_up_order(order)
            deliv_bg = "#F1F5F9"
            deliv_border = "#CBD5E1"
            deliv_bold = True
            if d_mode == "WITH_DELIVERY":
                payer_lbl = tr("desks.order.delivery_payer_magasin") if d_payer == "MAGASIN" else tr("desks.order.delivery_payer_client")
                sched_lbl = (
                    tr("desks.order.delivery_on_call_short")
                    if d_sched == "ON_CALL"
                    else (
                        tr("desks.order.delivery_on_store_call_short")
                        if d_sched == "ON_STORE_CALL"
                        else (d_req or "")
                    )
                )
                parts = [tr("desks.order.btn_with_delivery"), payer_lbl]
                if is_bring_up:
                    parts.insert(0, tr("desks.dispatch.badge_bring_up"))
                if d_addr:
                    parts.append(d_addr)
                if sched_lbl:
                    parts.append(sched_lbl)
                if d_phone:
                    parts.append(d_phone)
                deliv_short = " • ".join(p for p in parts if p)
                tip_parts = list(parts)
                if is_bring_up:
                    tip_parts.insert(0, tr("desks.dispatch.badge_bring_up_tip"))
                if d_notes:
                    tip_parts.append(d_notes)
                deliv_tip = "\n".join(tip_parts)
                d_hhmm = d_req[11:16] if len(d_req) >= 16 and ":" in d_req[11:16] else ""
                d_day_label = ""
                d_is_overdue = False
                if len(d_req) >= 10 and d_req[4] == "-" and d_req[7] == "-":
                    try:
                        from datetime import date as _d_cls
                        _tgt = _d_cls.fromisoformat(d_req[:10])
                        _delta = (_tgt - _d_cls.today()).days
                        if _delta == 0:
                            d_day_label = f"اليوم {d_hhmm}".strip()
                        elif _delta == 1:
                            d_day_label = f"غداً {d_hhmm}".strip()
                        elif _delta == 2:
                            d_day_label = f"بعد غد {d_hhmm}".strip()
                        elif _delta < 0:
                            d_day_label = f"{_tgt.strftime('%d/%m')} • {d_hhmm}".strip(" •")
                            d_is_overdue = True
                        else:
                            d_day_label = f"{_tgt.strftime('%d/%m')} • {d_hhmm}".strip(" •")
                    except Exception:
                        d_day_label = d_hhmm
                else:
                    d_day_label = d_hhmm
                if is_comp and self._is_delivery_delivered(order):
                    deliv_pill_text = "Avec livraison\n✓ وصل للزبون"
                    deliv_color = "#047857"
                    deliv_bg = "#D1FAE5"
                    deliv_border = "#6EE7B7"
                elif self._is_returned_to_shop(order):
                    deliv_pill_text = "Avec livraison\n↩ عاد للمحل — أعد البرمجة"
                    deliv_color = "#B45309"
                    deliv_bg = "#FEF3C7"
                    deliv_border = "#F59E0B"
                elif is_comp:
                    deliv_pill_text = "Avec livraison\nقيد التوصيل"
                    deliv_color = "#1D4ED8"
                    deliv_bg = "#DBEAFE"
                    deliv_border = "#93C5FD"
                elif self._is_urgent_order(order):
                    deliv_pill_text = "Avec livraison\n🚨 مستعجل • الآن"
                    deliv_color = "#B91C1C"
                    deliv_bg = "#FEE2E2"
                    deliv_border = "#F87171"
                elif self._is_client_called_order(order):
                    _sub = f"✓ جاهز • {d_day_label}" if d_day_label else "✓ جاهز للخروج"
                    deliv_pill_text = f"Avec livraison\n{_sub}"
                    deliv_color = "#047857"
                    deliv_bg = "#D1FAE5"
                    deliv_border = "#6EE7B7"
                elif d_sched == "ON_CALL":
                    _sub = "⬆ المحل • حتى يتصل" if is_bring_up else "⏳ حتى يتصل العميل"
                    deliv_pill_text = f"Avec livraison • غير مبرمجة\n{_sub}"
                    deliv_color = "#B45309"
                    deliv_bg = "#FEF3C7"
                    deliv_border = "#FCD34D"
                elif d_is_overdue and d_day_label:
                    deliv_pill_text = f"Avec livraison • مبرمجة\n⚠ متأخر {d_day_label}"
                    deliv_color = "#C2410C"
                    deliv_bg = "#FFEDD5"
                    deliv_border = "#FB923C"
                elif is_bring_up:
                    _sub = f"⬆ المحل • {d_day_label}" if d_day_label else "⬆ المحل • توصيل"
                    _tag = "مبرمجة" if d_day_label else "غير مبرمجة"
                    deliv_pill_text = f"Avec livraison • {_tag}\n{_sub}"
                    deliv_color = "#6D28D9"
                    deliv_bg = "#EDE9FE"
                    deliv_border = "#C4B5FD"
                else:
                    if d_day_label:
                        deliv_pill_text = f"Avec livraison • مبرمجة\n⏰ {d_day_label}"
                    else:
                        deliv_pill_text = "Avec livraison\nغير مبرمجة"
                    deliv_color = "#0F766E"
                    deliv_bg = "#CCFBF1"
                    deliv_border = "#5EEAD4"
            elif is_bring_up:
                deliv_short = tr("desks.dispatch.badge_bring_up")
                deliv_pill_text = (
                    "✓ تم التسليم (المحل)"
                    if (is_comp and self._is_delivery_delivered(order))
                    else deliv_short
                )
                deliv_tip = tr("desks.dispatch.badge_bring_up_tip")
                if is_comp and self._is_delivery_delivered(order):
                    deliv_color = "#047857"
                    deliv_bg = "#D1FAE5"
                    deliv_border = "#6EE7B7"
                else:
                    deliv_color = "#6D28D9"
                    deliv_bg = "#EDE9FE"
                    deliv_border = "#C4B5FD"
            else:
                # Never fall back to Clients.Address when Delivery_Mode != WITH_DELIVERY (Video 5 & 9)
                deliv_short = tr("desks.dispatch.sans_livraison")
                deliv_pill_text = deliv_short
                deliv_tip = tr("desks.dispatch.sans_livraison")
                deliv_color = "#DC2626"
                deliv_bg = "#FEF2F2"
                deliv_border = "#FCA5A5"
                deliv_bold = True
            it_deliv = QTableWidgetItem("")
            it_deliv.setTextAlignment(Qt.AlignCenter)
            if deliv_tip:
                it_deliv.setToolTip(deliv_tip)
            self.table.setItem(row_idx, 6, it_deliv)

            deliv_wrap = QWidget()
            deliv_wrap.setStyleSheet("background: transparent;")
            deliv_lay = QHBoxLayout(deliv_wrap)
            deliv_lay.setContentsMargins(6, 4, 6, 4)
            deliv_lay.setAlignment(Qt.AlignCenter)

            pill_frame = QFrame()
            pill_frame.setObjectName("DispatchDelivPill")
            pill_frame.setToolTip(deliv_tip)
            pill_frame.setStyleSheet(
                f"QFrame#DispatchDelivPill {{ background:{deliv_bg}; "
                f"border:1.5px solid {deliv_border}; border-radius:10px; }}"
                "QFrame#DispatchDelivPill QLabel { border:none; background:transparent; padding:0px; margin:0px; }"
            )
            pill_v = QVBoxLayout(pill_frame)
            pill_v.setContentsMargins(12, 6, 12, 7)
            pill_v.setSpacing(3)
            pill_v.setAlignment(Qt.AlignCenter)

            pill_lines = [ln.strip() for ln in str(deliv_pill_text or "").splitlines() if ln.strip()]
            if not pill_lines:
                pill_lines = [""]
            for li, ln_txt in enumerate(pill_lines):
                sub_lbl = QLabel(ln_txt)
                sub_lbl.setAlignment(Qt.AlignCenter)
                sub_lbl.setMinimumHeight(19)
                sub_lbl.setToolTip(deliv_tip)
                if len(pill_lines) == 1:
                    sub_lbl.setStyleSheet(
                        f"color:{deliv_color}; font-size:12px; font-weight:800;"
                    )
                elif li == 0:
                    sub_lbl.setStyleSheet(
                        f"color:{deliv_color}; font-size:11px; font-weight:800;"
                    )
                else:
                    sub_lbl.setStyleSheet(
                        f"color:{deliv_color}; font-size:11.5px; font-weight:700;"
                    )
                pill_v.addWidget(sub_lbl)

            deliv_lay.addWidget(pill_frame)
            self.table.setCellWidget(row_idx, 6, deliv_wrap)
            self.table.setRowHeight(row_idx, 68)

            transporter_name = str(order.get("Transporter_Name") or "").strip()
            transporter_phone = str(order.get("Transporter_Phone") or "").strip()

            # Column 7: Clean text cell (no heavy per-row QComboBox); edit transporter via details dialog
            if transporter_name:
                t_disp = f"{transporter_name} ({transporter_phone})" if transporter_phone else transporter_name
                t_color = "#0E7471"
            elif d_mode == "WITH_DELIVERY":
                t_disp = tr("desks.dispatch.transporter_unassigned")
                t_color = "#94A3B8"
            else:
                t_disp = "—"
                t_color = "#94A3B8"
            it_tr = QTableWidgetItem(t_disp)
            it_tr.setTextAlignment(Qt.AlignCenter)
            it_tr.setForeground(QColor(t_color))
            it_tr.setFont(QFont("Segoe UI", 9, QFont.Bold if transporter_name else QFont.Normal))
            it_tr.setToolTip(tr("desks.dispatch.transporter_click_tip"))
            self.table.setItem(row_idx, 7, it_tr)

            if is_comp:
                exit_no = str(order.get("Exit_Bond_Number") or "")
                doc_tag = tr("desks.dispatch.doc_bon_rouge") if order.get("Exit_Doc_Type") == "BON_ROUGE" else tr("desks.dispatch.doc_bon_sortie")
                exit_part = f" ({exit_no})" if exit_no else ""
                if self._is_delivery_delivered(order):
                    st_text = f"✓ تم التسليم{exit_part}"
                    st_color = "#047857"
                elif d_mode == "WITH_DELIVERY":
                    st_text = f"قيد التوصيل{exit_part}"
                    st_color = "#1D4ED8"
                else:
                    st_text = tr("desks.dispatch.status_completed_fmt", doc_tag=doc_tag, exit_part=exit_part)
                    st_color = "#B91C1C" if order.get("Exit_Doc_Type") == "BON_ROUGE" else "#15803D"
            else:
                q_ord_tot = sum(int(ln.get("Quantity_Ordered") or 0) for ln in lines)
                q_disp_tot = sum(int(ln.get("Quantity_Dispatched") or 0) for ln in lines)
                if q_disp_tot > 0 or str(order.get("Status") or "").upper() == "PARTIALLY_DISPATCHED":
                    st_text = tr("desks.caisse.unified.dispatch_new_items", disp=q_disp_tot, tot=q_ord_tot)
                    st_color = "#B45309"
                else:
                    st_text = tr("desks.dispatch.status_pending")
                    st_color = "#D97706"

            it_st = QTableWidgetItem(st_text)
            it_st.setTextAlignment(Qt.AlignCenter)
            it_st.setFont(QFont("Segoe UI", 9, QFont.Bold))
            it_st.setForeground(QColor(st_color))
            if transporter_name:
                tr_tip = f"{transporter_name} ({transporter_phone})" if transporter_phone else transporter_name
                it_st.setToolTip(tr("desks.dispatch_scan.transporter_assigned_badge", name=tr_tip))
            self.table.setItem(row_idx, 8, it_st)

            # Action Button Cell
            cell_w = QWidget()
            cell_lay = QHBoxLayout(cell_w)
            cell_lay.setContentsMargins(6, 4, 6, 4)
            cell_lay.setSpacing(6)
            cell_lay.setAlignment(Qt.AlignCenter)

            btn_deliv_info = QPushButton()
            btn_deliv_info.setIcon(get_duotone_icon("truck_delivery", 15))
            btn_deliv_info.setIconSize(QSize(15, 15))
            btn_deliv_info.setFixedSize(34, 32)
            btn_deliv_info.setCursor(Qt.PointingHandCursor)
            btn_deliv_info.setToolTip(tr("desks.dispatch.btn_delivery_info_tip"))
            btn_deliv_info.setStyleSheet(SLATE_OUTLINE_QSS)
            btn_deliv_info.clicked.connect(
                lambda _=False, o=order: self._open_delivery_info(o)
            )
            cell_lay.addWidget(btn_deliv_info)

            if order.get("Order_ID"):
                if (not is_comp) or self._is_returned_to_shop(order):
                    btn_resched = QPushButton(tr("desks.dispatch.btn_modify"))
                    btn_resched.setObjectName("BtnDispatchReschedule")
                    btn_resched.setIcon(qta.icon("fa5s.edit", color="#1D4ED8"))
                    btn_resched.setIconSize(QSize(13, 13))
                    btn_resched.setFixedHeight(32)
                    btn_resched.setCursor(Qt.PointingHandCursor)
                    btn_resched.setToolTip(tr("desks.dispatch.btn_modify_tip"))
                    btn_resched.setStyleSheet(
                        "QPushButton#BtnDispatchReschedule { background:#EFF6FF; color:#1D4ED8; "
                        "border:1px solid #93C5FD; border-radius:6px; padding:0 9px; font-size:11px; font-weight:700; }"
                        "QPushButton#BtnDispatchReschedule:hover { background:#DBEAFE; border-color:#2563EB; }"
                    )
                    btn_resched.clicked.connect(
                        lambda _=False, o=order, comp=is_comp: self._reschedule_delivery(o, is_completed=comp)
                    )
                    cell_lay.addWidget(btn_resched)

                if is_comp:
                    already_deliv = self._is_delivery_delivered(order)
                    deliv_trace = self._delivered_trace_line(order)
                    is_returned_shop = self._is_returned_to_shop(order)
                    if already_deliv or not is_returned_shop:
                        btn_deliv_done = QPushButton("تم التسليم" if already_deliv else "تأكيد الوصول")
                        btn_deliv_done.setObjectName("BtnDispatchDelivered")
                        btn_deliv_done.setIcon(
                            qta.icon("fa5s.check-double", color="#FFFFFF" if already_deliv else "#047857")
                        )
                        btn_deliv_done.setIconSize(QSize(13, 13))
                        btn_deliv_done.setFixedHeight(32)
                        btn_deliv_done.setToolTip(deliv_trace or tr("desks.dispatch.delivered_manual_hint"))
                        if already_deliv:
                            btn_deliv_done.setEnabled(False)
                            btn_deliv_done.setCursor(Qt.ArrowCursor)
                            btn_deliv_done.setStyleSheet(
                                "QPushButton#BtnDispatchDelivered { background:#059669; color:#FFFFFF; "
                                "border:1px solid #047857; border-radius:6px; padding:0 10px; font-size:11px; font-weight:800; }"
                                "QPushButton#BtnDispatchDelivered:disabled { background:#059669; color:#FFFFFF; "
                                "border:1px solid #047857; }"
                            )
                        else:
                            btn_deliv_done.setCursor(Qt.PointingHandCursor)
                            btn_deliv_done.setStyleSheet(
                                "QPushButton#BtnDispatchDelivered { background:#ECFDF5; color:#047857; "
                                "border:1px solid #6EE7B7; border-radius:6px; padding:0 10px; font-size:11px; font-weight:700; }"
                                "QPushButton#BtnDispatchDelivered:hover { background:#D1FAE5; border-color:#059669; }"
                            )
                            btn_deliv_done.clicked.connect(
                                lambda _=False, o=order, comp=is_comp: self._mark_delivery_delivered(o, is_completed=comp)
                            )
                        cell_lay.addWidget(btn_deliv_done)

                    if not already_deliv and d_mode == "WITH_DELIVERY" and not is_returned_shop:
                        btn_ret_shop = QPushButton("↩ عاد للمحل")
                        btn_ret_shop.setObjectName("BtnDispatchReturnShop")
                        btn_ret_shop.setFixedHeight(32)
                        btn_ret_shop.setCursor(Qt.PointingHandCursor)
                        btn_ret_shop.setToolTip("تسجيل عودة السلعة للمحل (لم يرد الزبون / مؤجل) بدون إلغاء البون")
                        btn_ret_shop.setStyleSheet(
                            "QPushButton#BtnDispatchReturnShop { background:#FFFBEB; color:#B45309; "
                            "border:1px solid #FCD34D; border-radius:6px; padding:0 9px; font-size:11px; font-weight:800; }"
                            "QPushButton#BtnDispatchReturnShop:hover { background:#FEF3C7; border-color:#D97706; }"
                        )
                        btn_ret_shop.clicked.connect(
                            lambda _=False, o=order: self._mark_returned_to_shop(o)
                        )
                        cell_lay.addWidget(btn_ret_shop)

            btn_open = QPushButton(tr("desks.dispatch.btn_view_pdf") if is_comp else tr("desks.dispatch.btn_scan_bon"))
            btn_open.setIcon(get_duotone_icon("print" if is_comp else "barcode_scan_white", 15))
            btn_open.setIconSize(QSize(15, 15))
            btn_open.setFixedHeight(32)
            btn_open.setCursor(Qt.PointingHandCursor)
            btn_open.setStyleSheet(SLATE_OUTLINE_QSS if is_comp else PRIMARY_CTA_QSS)
            btn_open.clicked.connect(lambda _=False, o=order: self.open_bon_scan_dialog(o))
            cell_lay.addWidget(btn_open)

            self.table.setCellWidget(row_idx, 9, cell_w)
            hint_w = cell_w.sizeHint().width() + 30
            if hint_w > max_action_w:
                max_action_w = hint_w

        self.table.setColumnWidth(9, max_action_w)

        if has_rows:
            self.table.selectRow(0)
            self.table.setCurrentCell(0, 0)
            self.table.scrollToTop()

    def _load_transporters_cache(self) -> None:
        transporters: List[Dict[str, Any]] = []
        if self.data_manager:
            if hasattr(self.data_manager, "bonds") and hasattr(self.data_manager.bonds, "get_transporters"):
                try:
                    transporters = self.data_manager.bonds.get_transporters(active_only=True) or []
                except Exception:
                    transporters = []
            elif hasattr(self.data_manager, "transporters") and hasattr(self.data_manager.transporters, "get_all_transporters"):
                try:
                    transporters = self.data_manager.transporters.get_all_transporters(only_active=True) or []
                except Exception:
                    transporters = []
        self._transporters_cache = transporters

    def _find_claimed_route_for_order(self, order: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Check if this order belongs to a CLAIMED route in Driver_Routes_Board."""
        if not self.data_manager or not hasattr(self.data_manager, "get_db_connection"):
            return None
        ord_num = str(order.get("Order_Number") or "").strip()
        if not ord_num:
            return None
        try:
            import json as _json
            with self.data_manager.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                cur.execute(
                    """
                    SELECT Route_ID, Route_Code, Claimed_By_Name, Claimed_By_Phone, Private_Stops_JSON
                    FROM Driver_Routes_Board
                    WHERE Status = 'CLAIMED'
                    ORDER BY Claimed_At DESC
                    """
                )
                rows = cur.fetchall() or []
            for r in rows:
                raw_stops = r.get("Private_Stops_JSON") or ""
                if not raw_stops:
                    continue
                try:
                    stops = _json.loads(raw_stops) if isinstance(raw_stops, str) else raw_stops
                except Exception:
                    continue
                if isinstance(stops, list):
                    for s in stops:
                        if isinstance(s, dict) and str(s.get("order_number") or "").strip() == ord_num:
                            return r
        except Exception:
            return None
        return None

    def _restore_transporter_combo(self, combo: QComboBox, order: Dict[str, Any]) -> None:
        """Restore combo selection to the order's current saved transporter without firing signals."""
        prev_tid = order.get("Transporter_ID")
        prev_name = str(order.get("Transporter_Name") or "").strip().lower()
        target_idx = 0
        for i in range(combo.count()):
            data = combo.itemData(i)
            if isinstance(data, dict):
                if prev_tid and data.get("Transporter_ID") == prev_tid:
                    target_idx = i
                    break
                if not prev_tid and prev_name and str(data.get("Full_Name") or "").strip().lower() == prev_name:
                    target_idx = i
                    break
        combo.blockSignals(True)
        combo.setCurrentIndex(target_idx)
        combo.blockSignals(False)

    def _on_row_transporter_changed(self, order: Dict[str, Any], combo: QComboBox) -> None:
        sel = combo.currentData()
        t_id = sel.get("Transporter_ID") if isinstance(sel, dict) else None
        t_name = str(sel.get("Full_Name") or "").strip() if isinstance(sel, dict) else None
        t_phone = str(sel.get("Phone") or "").strip() if isinstance(sel, dict) else None
        order_id = order.get("Order_ID")
        if not order_id:
            return

        # Guard against accidentally overwriting a driver who already CLAIMED this route on /driver
        claimed = self._find_claimed_route_for_order(order)
        if claimed:
            c_name = str(claimed.get("Claimed_By_Name") or "").strip()
            c_phone = str(claimed.get("Claimed_By_Phone") or "").strip()
            new_phone = "".join(ch for ch in (t_phone or "") if ch.isdigit())
            claimed_phone_digits = "".join(ch for ch in c_phone if ch.isdigit())
            same_driver = bool(
                (t_name and c_name and t_name.lower() == c_name.lower())
                or (new_phone and claimed_phone_digits and new_phone == claimed_phone_digits)
            )
            if not same_driver:
                route_code = str(claimed.get("Route_Code") or "")
                route_id = int(claimed.get("Route_ID") or 0)
                ord_num = str(order.get("Order_Number") or f"#{order_id}")
                new_lbl = t_name if t_name else "بدون سائق"

                box = QMessageBox(self)
                box.setIcon(QMessageBox.Warning)
                box.setWindowTitle("🔒 جولة محجوزة عبر بوابة السائقين")
                box.setText(
                    f"لا يمكن تغيير السائق مباشرة لأن البون {ord_num} تابع للجولة {route_code} "
                    f"المقبولة حالياً في هاتف السائق:\n"
                    f"• السائق الحالي: {c_name or 'غير محدد'} ({c_phone or '—'})\n\n"
                    f"إذا تعذّر على السائق الرد أو فقد هاتفه/الإنترنت، يمكنك سحب الجولة "
                    f"بموافقة الـ Admin وتعيين: {new_lbl}."
                )
                btn_admin_release = box.addButton(
                    "🔐 سحب الجولة بموافقة Admin", QMessageBox.AcceptRole
                )
                btn_cancel = box.addButton("إلغاء", QMessageBox.RejectRole)
                box.setDefaultButton(btn_cancel)
                box.exec()
                if box.clickedButton() is not btn_admin_release:
                    self._restore_transporter_combo(combo, order)
                    return

                from PySide6.QtWidgets import QDialog
                from .cashier_desk_view import AdminAuthModal

                modal = AdminAuthModal(
                    data_manager=self.data_manager,
                    client_name=f"جولة {route_code} — {c_name or '—'} → {new_lbl}",
                    requested_amount=0.0,
                    credit_limit=0.0,
                    prior_debt=0.0,
                    parent=self,
                    window_title="موافقة Admin — سحب جولة من سائق",
                    header_title="تأكيد سحب الجولة وإزالتها من هاتف السائق الأول",
                    amount_label="",
                    confirm_text="تأكيد السحب والتغيير",
                    show_credit_limit=False,
                )
                if modal.exec() != QDialog.Accepted:
                    self._restore_transporter_combo(combo, order)
                    return

                # Cancel/remove the CLAIMED route from the old driver's phone so no duplicate exists
                if route_id > 0 and hasattr(self.data_manager, "get_db_connection"):
                    try:
                        with self.data_manager.get_db_connection() as conn:
                            cur = conn.cursor()
                            cur.execute(
                                """
                                UPDATE Driver_Routes_Board
                                SET Status = 'CANCELLED',
                                    Claimed_By_Name = '',
                                    Claimed_By_Phone = '',
                                    Claimed_At = NULL,
                                    Last_Lat = NULL,
                                    Last_Lng = NULL,
                                    Last_Accuracy_M = NULL,
                                    Last_Location_At = NULL
                                WHERE Route_ID = %s AND Status = 'CLAIMED'
                                """,
                                (route_id,),
                            )
                            conn.commit()
                    except Exception as rel_err:
                        QMessageBox.warning(self, tr("common.error"), f"تعذر سحب الجولة: {rel_err}")
                        self._restore_transporter_combo(combo, order)
                        return

        if self.data_manager and hasattr(self.data_manager, "bonds") and hasattr(self.data_manager.bonds, "assign_transporter_to_bon"):
            try:
                uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                res = self.data_manager.bonds.assign_transporter_to_bon(
                    order_id=int(order_id),
                    transporter_id=t_id,
                    transporter_name=t_name,
                    transporter_phone=t_phone,
                    user_id=uid,
                    exit_bond_id=order.get("Exit_Bond_ID"),
                    allow_clear=True,
                )
                order["Transporter_ID"] = res.get("transporter_id")
                order["Transporter_Name"] = res.get("transporter_name") or ""
                order["Transporter_Phone"] = res.get("transporter_phone") or ""
            except Exception as err:
                QMessageBox.warning(self, tr("common.error"), str(err))

    def _cancel_completed_bon(self, order: Dict[str, Any]) -> None:
        """Video 7: Admin-authorized reversal of dispatched stock & optional payment refund."""
        order_id = order.get("Order_ID")
        if not order_id:
            return
        ord_num = str(order.get("Order_Number") or f"#{order_id}")
        from PySide6.QtWidgets import QDialog
        from .cashier_desk_view import AdminAuthModal

        modal = AdminAuthModal(
            data_manager=self.data_manager,
            client_name=str(order.get("Client_Name") or ""),
            requested_amount=float(order.get("Total_Amount_TTC") or 0.0),
            credit_limit=0.0,
            prior_debt=0.0,
            parent=self,
            window_title=tr("desks.dispatch.admin_auth_cancel_title"),
            header_title=tr("desks.dispatch.admin_auth_cancel_header"),
            amount_label=tr("desks.dispatch.admin_auth_amount_label"),
            confirm_text=tr("desks.dispatch.admin_auth_cancel_confirm"),
            show_credit_limit=False,
        )
        if modal.exec() != QDialog.Accepted:
            return
        reason, ok = QInputDialog.getText(
            self,
            tr("desks.dispatch.cancel_return_title"),
            tr("desks.dispatch.cancel_return_prompt", order_num=ord_num),
        )
        if not ok:
            return
        reason_clean = str(reason or "").strip() or tr("desks.dispatch.cancel_return_reason_default")
        if not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        try:
            uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
            res = self.data_manager.bonds.cancel_completed_dispatch_bon_and_return_stock(
                order_id=int(order_id),
                user_id=uid,
                admin_user_id=getattr(modal, "authorized_admin_id", None) or uid,
                reason=reason_clean,
            )
            ret_u = int((res or {}).get("returned_units") or 0)
            ref_amt = float((res or {}).get("refunded_amount") or 0.0)
            QMessageBox.information(
                self,
                tr("desks.dispatch.cancel_return_ok_title"),
                tr(
                    "desks.dispatch.cancel_return_ok_body",
                    order_num=ord_num,
                    units=ret_u,
                    refund=f"{format_money(ref_amt)} DA",
                ),
            )
            self.refresh_dispatch_queue()
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))

    def _mark_delivery_delivered(self, order: Dict[str, Any], is_completed: bool = False) -> None:
        """Standalone button handler to manually confirm delivery (Délivré) — ONLY after exit."""
        order_id = order.get("Order_ID")
        if not order_id:
            return
        if not is_completed:
            QMessageBox.warning(
                self,
                tr("common.error"),
                tr("desks.dispatch.delivered_not_dispatched_err"),
            )
            return
        if self._is_returned_to_shop(order):
            QMessageBox.warning(
                self,
                "↩ البون عاد إلى المحل",
                "لا يمكن تأكيد الوصول لبون مسجّل بأنه عاد إلى المحل.\n"
                "أعد برمجة التوصيل أولاً ليخرج من جديد.",
            )
            return
        self._last_interacted_order_id = int(order_id)

        dlg = RescheduleDeliveryDialog(
            order,
            is_completed=bool(is_completed),
            transporters_cache=getattr(self, "_transporters_cache", []),
            initial_mode=RescheduleDeliveryDialog.MODE_DELIVERED,
            show_mode_tabs=False,
            parent=self,
        )
        if dlg.exec() != RescheduleDeliveryDialog.Accepted or not dlg.result_payload:
            return
        if not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        p = dlg.result_payload
        try:
            uid = int(
                (getattr(self.data_manager, "current_user", None) or {}).get("User_ID")
                or 1
            )
            res = self.data_manager.bonds.mark_delivery_delivered(
                order_id=int(order_id),
                delivered_at=p.get("delivered_at") or p["new_datetime"],
                notes=p["notes"],
                user_id=uid,
            )
            ord_num = str(res.get("order_number") or order.get("Order_Number") or f"#{order_id}")
            del_dt = str(res.get("delivered_at") or "")[:16]
            QMessageBox.information(
                self,
                tr("desks.dispatch.delivered_ok_title"),
                tr("desks.dispatch.delivered_ok_body", order_num=ord_num, dt=del_dt),
            )
            self.refresh_dispatch_queue()
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))

    def _reschedule_delivery(self, order: Dict[str, Any], is_completed: bool = False) -> None:
        """Open unified Modifier / Reporter / Délivré dialog for the order.

        Any modification after the merchandise has exited (is_completed=True)
        requires supervisor/admin authorization via AdminAuthModal.
        """
        order_id = order.get("Order_ID")
        if not order_id:
            return
        self._last_interacted_order_id = int(order_id)
        authorized_admin_id = None
        if is_completed:
            from PySide6.QtWidgets import QDialog
            from .cashier_desk_view import AdminAuthModal

            modal = AdminAuthModal(
                data_manager=self.data_manager,
                client_name=str(order.get("Client_Name") or ""),
                requested_amount=float(order.get("Total_Amount_TTC") or 0.0),
                credit_limit=0.0,
                prior_debt=0.0,
                parent=self,
                window_title=tr("desks.dispatch.admin_auth_modify_title"),
                header_title=tr("desks.dispatch.admin_auth_modify_header"),
                amount_label=tr("desks.dispatch.admin_auth_amount_label"),
                confirm_text=tr("desks.dispatch.admin_auth_modify_confirm"),
                show_credit_limit=False,
            )
            if modal.exec() != QDialog.Accepted:
                return
            authorized_admin_id = getattr(modal, "admin_user_id", None) or getattr(
                modal, "authorized_admin_id", None
            )

        dlg = RescheduleDeliveryDialog(
            order,
            is_completed=bool(is_completed),
            transporters_cache=getattr(self, "_transporters_cache", []),
            parent=self,
        )
        if dlg.exec() != RescheduleDeliveryDialog.Accepted or not dlg.result_payload:
            return
        if not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        p = dlg.result_payload
        mode = p.get("mode", RescheduleDeliveryDialog.MODE_RESCHEDULE)
        try:
            uid = int(
                authorized_admin_id
                or (getattr(self.data_manager, "current_user", None) or {}).get("User_ID")
                or 1
            )
            if mode == RescheduleDeliveryDialog.MODE_MODIFY:
                res = self.data_manager.bonds.update_delivery_details(
                    order_id=int(order_id),
                    delivery_address=p.get("delivery_address"),
                    delivery_phone=p.get("delivery_phone"),
                    delivery_cost_payer=p.get("delivery_cost_payer"),
                    transporter_id=p["transporter_id"],
                    transporter_name=p["transporter_name"],
                    transporter_phone=p["transporter_phone"],
                    keep_transporter=p["keep_transporter"],
                    notes=p["notes"],
                    user_id=uid,
                    is_urgent=p.get("is_urgent"),
                )
                ord_num = str(res.get("order_number") or order.get("Order_Number") or f"#{order_id}")
                QMessageBox.information(
                    self,
                    tr("desks.dispatch.modify_ok_title"),
                    tr("desks.dispatch.modify_ok_body", order_num=ord_num),
                )
            elif mode == RescheduleDeliveryDialog.MODE_DELIVERED:
                res = self.data_manager.bonds.mark_delivery_delivered(
                    order_id=int(order_id),
                    delivered_at=p.get("delivered_at") or p["new_datetime"],
                    notes=p["notes"],
                    user_id=uid,
                )
                ord_num = str(res.get("order_number") or order.get("Order_Number") or f"#{order_id}")
                del_dt = str(res.get("delivered_at") or "")[:16]
                QMessageBox.information(
                    self,
                    tr("desks.dispatch.delivered_ok_title"),
                    tr("desks.dispatch.delivered_ok_body", order_num=ord_num, dt=del_dt),
                )
            else:
                res = self.data_manager.bonds.reschedule_delivery(
                    order_id=int(order_id),
                    new_datetime=p["new_datetime"],
                    reason=p["reason"],
                    notes=p["notes"],
                    user_id=uid,
                    return_stock_now=p["return_stock_now"],
                    transporter_id=p["transporter_id"],
                    transporter_name=p["transporter_name"],
                    transporter_phone=p["transporter_phone"],
                    keep_transporter=p["keep_transporter"],
                    delivery_address=p.get("delivery_address"),
                    delivery_phone=p.get("delivery_phone"),
                    delivery_cost_payer=p.get("delivery_cost_payer"),
                )
                ord_num = str(res.get("order_number") or order.get("Order_Number") or f"#{order_id}")
                new_dt_disp = str(res.get("delivery_requested_at") or p["new_datetime"])[:16]
                ret_u = int(res.get("returned_units") or 0)
                body_key = (
                    "desks.dispatch.reschedule_ok_body_with_return"
                    if ret_u > 0
                    else "desks.dispatch.reschedule_ok_body"
                )
                QMessageBox.information(
                    self,
                    tr("desks.dispatch.reschedule_ok_title"),
                    tr(body_key, order_num=ord_num, new_dt=new_dt_disp, units=ret_u),
                )
            self.refresh_dispatch_queue()
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))

    def _mark_returned_to_shop(self, order: Dict[str, Any]) -> None:
        """Record that a dispatched WITH_DELIVERY bon came back to the shop without cancelling it."""
        from datetime import datetime as _dt
        from PySide6.QtWidgets import QInputDialog

        oid = int(order.get("Order_ID") or 0)
        ord_no = str(order.get("Order_Number") or f"#{oid}")
        if not oid or not self.data_manager or not hasattr(self.data_manager, "db"):
            return
        if self._is_delivered_order(order):
            QMessageBox.warning(
                self,
                "✅ تم التسليم مسبقاً",
                "لا يمكن تسجيل عودة بون تم تأكيد تسليمه للزبون.",
            )
            return

        # Calculate expected dispatched qty from order lines
        order_lines = order.get("lines") or []
        expected_qty = sum(
            int(ln.get("Quantity_Dispatched") or ln.get("Quantity_Ordered") or 0)
            for ln in order_lines
        )
        if expected_qty <= 0:
            expected_qty = 1

        reasons = [
            "الزبون لم يرد على الهاتف",
            "الهاتف مغلق / خارج التغطية",
            "الزبون طلب تأجيل الموعد",
            "الزبون غير موجود بالمنزل",
            "العنوان غير واضح",
            "سبب آخر",
        ]

        from PySide6.QtWidgets import QSpinBox

        # Crisp inline dialog: verify exact returned quantity (e.g. 3/3) + reason
        dlg_ret = QDialog(self)
        dlg_ret.setWindowTitle(f"↩ عاد للمحل — قفل BS #1 ({ord_no})")
        dlg_ret.setLayoutDirection(Qt.RightToLeft)
        dlg_ret.setMinimumWidth(440)
        dlay = QVBoxLayout(dlg_ret)
        dlay.setContentsMargins(16, 14, 16, 14)
        dlay.setSpacing(10)

        lbl_info = QLabel(
            f"<b>البون:</b> {ord_no} &nbsp;|&nbsp; <b>الكمية الخارجة:</b> {expected_qty} قطعة<br>"
            "<span style='color:#64748B;font-size:11.5px;'>"
            "سيُقفل وصل الخروج الأول (BS #1) كـ «راجع للديبو»، وتبقى السلعة محجوزة لنفس الزبون لإصدار BS #2 عند إعادة البرمجة."
            "</span>"
        )
        lbl_info.setWordWrap(True)
        dlay.addWidget(lbl_info)

        qty_row = QHBoxLayout()
        qty_row.addWidget(QLabel("<b>عدد القطع التي رجعت فعلياً للديبو:</b>"))
        spn_ret_qty = QSpinBox()
        spn_ret_qty.setRange(0, expected_qty)
        spn_ret_qty.setValue(expected_qty)
        spn_ret_qty.setFixedHeight(34)
        spn_ret_qty.setMinimumWidth(80)
        qty_row.addWidget(spn_ret_qty)
        qty_row.addWidget(QLabel(f"/ {expected_qty}"))
        qty_row.addStretch(1)
        dlay.addLayout(qty_row)

        lbl_short = QLabel("⚠️ تنبيه: العدد الراجع أقل من العدد الخارج — سيُسجّل تنبيه أمني أحمر في الرقابة المالية!")
        lbl_short.setStyleSheet(
            "background:#FEF2F2;color:#B91C1C;border:1px solid #FCA5A5;border-radius:6px;padding:6px;font-weight:700;font-size:11.5px;"
        )
        lbl_short.setWordWrap(True)
        lbl_short.setVisible(False)
        dlay.addWidget(lbl_short)
        spn_ret_qty.valueChanged.connect(lambda v: lbl_short.setVisible(int(v) < expected_qty))

        dlay.addWidget(QLabel("<b>سبب عودة السلعة للديبو:</b>"))
        cmb_reason = QComboBox()
        cmb_reason.setEditable(True)
        cmb_reason.addItems(reasons)
        cmb_reason.setFixedHeight(34)
        dlay.addWidget(cmb_reason)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        b_cancel = QPushButton("إلغاء")
        b_cancel.setFixedHeight(34)
        b_cancel.clicked.connect(dlg_ret.reject)
        b_ok = QPushButton("↩ تأكيد العودة وقفل BS #1")
        b_ok.setFixedHeight(34)
        b_ok.setStyleSheet(
            "QPushButton { background:#D97706;color:#FFFFFF;border:none;border-radius:7px;padding:0 14px;font-weight:800; }"
            "QPushButton:hover { background:#B45309; }"
        )
        b_ok.clicked.connect(dlg_ret.accept)
        btn_row.addWidget(b_cancel)
        btn_row.addWidget(b_ok)
        dlay.addLayout(btn_row)

        if dlg_ret.exec() != QDialog.Accepted:
            return
        reason = cmb_reason.currentText().strip() or "عاد للمحل"
        returned_qty = int(spn_ret_qty.value())

        drv_name = str(order.get("Transporter_Name") or "").strip()
        attempt_tag = ""
        if drv_name:
            reached = QMessageBox.question(
                self,
                "أجرة محاولة السائق",
                f"هل وصل السائق ({drv_name}) إلى عنوان الزبون فعلاً؟\n\n"
                "• نعم = يُحتسب له تلقائياً +200 DA (محاولة فاشلة) في La Caisse.\n"
                "• لا (رجع قبل الانطلاق) = 0 DA.",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if reached == QMessageBox.Yes:
                attempt_tag = f" [ATTEMPT_DUE:200 — {drv_name}]"
            else:
                attempt_tag = " [ATTEMPT_ZERO]"

        try:
            from database.gate_exit_manager import record_driver_return_to_depot
            u = getattr(self.data_manager, "current_user", None) or {}
            res = record_driver_return_to_depot(
                self.data_manager.db,
                order_id=oid,
                returned_qty=returned_qty,
                expected_qty=expected_qty,
                reason=f"{reason}{attempt_tag}",
                user_id=u.get("User_ID"),
                user_name=str(u.get("Full_Name") or u.get("Username") or "مسؤول المخزن"),
            )
            if not res.get("success"):
                QMessageBox.warning(self, tr("common.error"), str(res.get("message") or "تعذر التسجيل"))
                return
            short_msg = (
                f"\n\n⚠️ تنبيه: راجع {returned_qty} من أصل {expected_qty} فقط! تم تسجيل تنبيه حرج في الرقابة المالية."
                if res.get("is_short")
                else ""
            )
            QMessageBox.information(
                self,
                "تم قفل BS #1 وتسجيل العودة",
                f"↩ تم قفل وصل الخروج ({res.get('exit_bond_number')}) كـ «راجع للديبو» "
                f"({returned_qty}/{expected_qty}).\n"
                f"يمكنك الآن الضغط على «Modifier» لإعادة البرمجة وإصدار BS #2 جديد."
                f"{short_msg}",
            )
            self.refresh_dispatch_queue()
        except Exception as exc:
            QMessageBox.warning(self, tr("common.error"), str(exc))

    def _open_warehouse_slip_request(self) -> None:
        from ui.widgets.appliance_desks.warehouse_slip_dialog import WarehouseSlipDialog
        uid = getattr(self.data_manager, "current_user_id", None) if self.data_manager else None
        dlg = WarehouseSlipDialog(parent=self, data_manager=self.data_manager, user_id=uid)
        dlg.exec()
        self.refresh_dispatch_queue()

    def _open_entree_magasin(self, initial_slip_id: Optional[int] = None) -> None:
        from ui.widgets.appliance_desks.warehouse_entry_dialog import WarehouseEntryDialog
        uid = getattr(self.data_manager, "current_user_id", None) if self.data_manager else None
        dlg = WarehouseEntryDialog(
            parent=self,
            data_manager=self.data_manager,
            user_id=uid,
            initial_slip_id=initial_slip_id,
        )
        dlg.exec()
        self._populate_bons_table()

    def _refresh_entry_traces_badge(self) -> None:
        if not hasattr(self, "btn_entry_traces_dispatch"):
            return
        try:
            from database.reception_trace import count_today_receptions
            cnt = count_today_receptions(data_manager=self.data_manager)
            if is_rtl():
                txt = f"📥 دخول اليوم ({cnt})" if cnt > 0 else "📥 دخول اليوم"
            else:
                txt = f"📥 Entrées ({cnt})" if cnt > 0 else "📥 Entrées (Trace)"
            self.btn_entry_traces_dispatch.setText(txt)
        except Exception:
            pass

    def _open_entry_traces_dialog(self) -> None:
        from ui.widgets.appliance_desks.reception_trace_dialog import ReceptionTraceDialog
        dlg = ReceptionTraceDialog(
            data_manager=self.data_manager,
            parent=self,
            initial_today_only=True,
        )
        dlg.exec()
        self._refresh_entry_traces_badge()

    def _open_today_exit_bons(self) -> None:
        from ui.widgets.appliance_desks.today_exit_bons_dialog import TodayExitBonsDialog
        dlg = TodayExitBonsDialog(parent=self, data_manager=self.data_manager)
        dlg.exec()

    def _refresh_entree_badge(self) -> None:
        if not hasattr(self, "btn_entree_magasin"):
            return
        try:
            from database.warehouse_slip_manager import count_pending_slips
            db_obj = getattr(self.data_manager, "db", None) if self.data_manager else None
            cnt = count_pending_slips(db=db_obj)
            base = "📥 دخول للمخزن" if is_rtl() else "📥 Entrée Magasin"
            self.btn_entree_magasin.setText(f"{base} ({cnt})" if cnt > 0 else base)
        except Exception:
            pass

    def _open_route_planner(self) -> None:
        from ui.widgets.appliance_desks.route_planner_dialog import RoutePlannerDialog

        self._load_transporters_cache()
        dlg = RoutePlannerDialog(
            orders=self._all_dispatch_orders,
            data_manager=self.data_manager,
            transporters=getattr(self, "_transporters_cache", []),
            parent=self,
        )
        dlg.exec()
        if getattr(dlg, "any_assigned", False):
            self.refresh_dispatch_queue()

    def _open_delivery_info(self, order: Dict[str, Any]) -> None:
        oid = int(order.get("Order_ID") or 0)
        if oid:
            self._last_interacted_order_id = oid
        dlg = OrderDeliveryInfoDialog(
            order,
            data_manager=self.data_manager,
            transporters_cache=getattr(self, "_transporters_cache", []),
            parent=self,
        )
        dlg.exec()
        if getattr(dlg, "transporter_updated", False):
            self.refresh_dispatch_queue()

    def _on_table_double_clicked(self, index) -> None:
        row = index.row()
        be_slips = getattr(self, "_table_be_slips", None) or []
        if 0 <= row < len(be_slips):
            self._open_entree_magasin(initial_slip_id=int(be_slips[row].get("Slip_ID") or 0))
            return
        ord_row = row - len(be_slips)
        if 0 <= ord_row < len(self._dispatch_orders):
            if index.column() == 7:
                self._open_delivery_info(self._dispatch_orders[ord_row])
            else:
                self.open_bon_scan_dialog(self._dispatch_orders[ord_row])

    def _on_search_enter(self) -> None:
        if not self._dispatch_orders and self.txt_order_search.text().strip():
            # Allow re-scanning a completed Bon Rouge / BL barcode even when "En attente" is selected
            if hasattr(self, "btn_status_all") and not self.btn_status_all.isChecked():
                self.btn_status_all.setChecked(True)
                self._apply_order_filters()
        if len(self._dispatch_orders) == 1:
            self.open_bon_scan_dialog(self._dispatch_orders[0])

    def open_bon_scan_dialog(self, order_data: Dict[str, Any]) -> None:
        oid = int(order_data.get("Order_ID") or 0)
        if oid:
            self._last_interacted_order_id = oid

        # Gate modified bons ONLY before/during dispatch exit (En attente):
        # already-completed bons opened via "Voir / PDF" should be viewable without
        # re-scanning the 6-digit revision barcode.
        is_completed_order = self._is_order_completed(order_data)
        bonds_mgr = getattr(self.data_manager, "bonds", None) if self.data_manager else None
        needs_rev = False
        if not is_completed_order:
            needs_rev = bool(str(order_data.get("Current_Revision_Code") or "").strip())
            if oid and bonds_mgr and hasattr(bonds_mgr, "verify_bon_revision_code"):
                chk = bonds_mgr.verify_bon_revision_code(oid, None)
                needs_rev = bool(chk.get("expected_required"))

        if needs_rev:
            rev_dlg = RevisionBarcodePromptDialog(
                data_manager=self.data_manager,
                order_id=oid,
                order_number=str(order_data.get("Order_Number") or f"#{oid}"),
                parent=self,
            )
            self._active_dialog = rev_dlg
            try:
                if rev_dlg.exec() != RevisionBarcodePromptDialog.Accepted or not rev_dlg.verified:
                    return
            finally:
                self._active_dialog = None

        dlg = DispatchBonScanDialog(self.data_manager, order_data, parent=self)
        self._active_dialog = dlg
        try:
            accepted = dlg.exec() == DispatchBonScanDialog.Accepted
            if accepted and dlg.dispatch_result:
                ord_num = str(order_data.get("Order_Number") or "")
                codes = [
                    c
                    for st in dlg._line_states
                    for c in st.get("scanned_codes", [])
                ]
                # Auto-mark as Délivré when a PC 'À monter au magasin' item is scanned out
                # (the client takes the item immediately from the shop upstairs).
                if (
                    self._order_short_type(order_data) == "PC"
                    and self._is_bring_up_order(order_data)
                    and order_data.get("Order_ID")
                    and self.data_manager
                    and hasattr(self.data_manager, "bonds")
                    and hasattr(self.data_manager.bonds, "mark_delivery_delivered")
                ):
                    try:
                        from datetime import datetime
                        uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                        self.data_manager.bonds.mark_delivery_delivered(
                            order_id=int(order_data["Order_ID"]),
                            delivered_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            notes="Remis directement au client au magasin (auto sortie)",
                            user_id=uid,
                        )
                    except Exception as auto_err:
                        logger.warning(f"Auto-deliver skipped for bring-up bon {ord_num}: {auto_err}")
                self.stockDispatched.emit(ord_num, codes)
                self.refresh_dispatch_queue()
            elif getattr(dlg, "transporter_updated", False):
                self.refresh_dispatch_queue()
        finally:
            self._active_dialog = None

    def process_scanned_barcode(self, raw_scan: str) -> None:
        """Routes hardware HID barcode scanner input either to the active scan dialog or search bar."""
        clean = str(raw_scan or "").strip()
        if not clean:
            return
        if self._active_dialog is not None and self._active_dialog.isVisible():
            self._active_dialog.process_scan(clean)
            return
        self.txt_order_search.setText(clean)
        self._apply_order_filters()
        if not self._dispatch_orders and hasattr(self, "btn_status_all") and not self.btn_status_all.isChecked():
            self.btn_status_all.setChecked(True)
            self._apply_order_filters()
        if len(self._dispatch_orders) == 1:
            self.open_bon_scan_dialog(self._dispatch_orders[0])
