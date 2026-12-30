# ui/widgets/appliance_desks/warehouse_entry_dialog.py
"""
Entrée Magasin Dialog (📥 تأكيد دخول السلعة للمخزون).
Opened from Sortie / Entrée Magasin (DispatchDeskView).
Lets warehouse staff:
  - Pick a PENDING pickup slip (🚨 Urgent 400 DA runs pinned to top).
  - Check only the items that actually arrived (e.g. 3 out of 4) and adjust received qty.
  - Enter the warehouse paper bon number (N° BL) brought back by the approved driver.
  - Confirm -> atomically adds ONLY those items into Inventory_Batches + Reception_Log
    under 'ETS Kenioua' or 'Magasin Jijel'.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QStyle,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from database.warehouse_slip_manager import (
    confirm_slip_entry_to_stock, list_catalog_products, list_slips,
)
from i18n import get_translator, is_rtl, tr


class _SlipRowColorDelegate(QStyledItemDelegate):
    """Paints unmistakable red/green/slate row backgrounds across ALL columns, immune to QSS overrides."""

    def paint(self, painter: QPainter, option, index) -> None:
        bg_val = index.data(Qt.BackgroundRole)
        fg_val = index.data(Qt.ForegroundRole)
        bg_color = bg_val.color() if hasattr(bg_val, "color") else (bg_val if isinstance(bg_val, QColor) else None)
        fg_color = fg_val.color() if hasattr(fg_val, "color") else (fg_val if isinstance(fg_val, QColor) else None)

        painter.save()
        rect = option.rect
        if bg_color is not None and bg_color.isValid():
            painter.fillRect(rect, bg_color)
        else:
            painter.fillRect(rect, QColor("#FFFFFF"))

        # Subtle row divider
        painter.setPen(QPen(QColor("#CBD5E1"), 1))
        painter.drawLine(rect.left(), rect.bottom(), rect.right(), rect.bottom())

        # Crisp teal selection top/bottom border so red/green stays 100% visible when selected
        if option.state & QStyle.State_Selected:
            painter.setPen(QPen(QColor("#0F766E"), 2))
            painter.drawLine(rect.left(), rect.top() + 1, rect.right(), rect.top() + 1)
            painter.drawLine(rect.left(), rect.bottom() - 1, rect.right(), rect.bottom() - 1)

        text = str(index.data(Qt.DisplayRole) or "")
        font = option.font
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(fg_color if (fg_color is not None and fg_color.isValid()) else QColor("#0F172A"))
        align_val = index.data(Qt.TextAlignmentRole)
        default_align = Qt.AlignVCenter | (Qt.AlignRight if is_rtl() else Qt.AlignLeft)
        align = Qt.AlignmentFlag(align_val) if align_val else default_align
        text_rect = rect.adjusted(8, 2, -8, -2)
        painter.drawText(text_rect, int(align), text)
        painter.restore()


class WarehouseEntryDialog(QDialog):
    """Confirm arrival of pending warehouse pickup slips (Entrée Magasin)."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        data_manager: Any = None,
        user_id: Optional[int] = None,
        initial_slip_id: Optional[int] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.db = getattr(data_manager, "db", None)
        self.user_id = user_id
        self._initial_slip_id = int(initial_slip_id) if initial_slip_id else None
        self._slips: List[Dict[str, Any]] = []
        self._selected_slip: Optional[Dict[str, Any]] = None
        self._item_controls: List[Dict[str, Any]] = []

        self.setObjectName("WarehouseEntryDialog")
        self.setMinimumSize(880, 500)
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint | Qt.WindowMinimizeButtonHint)
        from ui.dialog_utils import fit_dialog_to_screen
        self.resize(1220, 640)
        fit_dialog_to_screen(self, center=True)
        self.setStyleSheet(
            "QDialog#WarehouseEntryDialog { background:#F1F5F9; }"
            "QLabel { color:#0F172A; }"
            "QLineEdit, QSpinBox { min-height:34px; border:1.5px solid #CBD5E1; "
            "border-radius:7px; padding:0 8px; background:#FFFFFF; color:#0F172A; font-size:12.5px; }"
            "QTableWidget { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:8px; "
            "gridline-color:#E2E8F0; font-size:12px; }"
            "QHeaderView::section { background:#F8FAFC; color:#334155; font-weight:800; "
            "font-size:11.5px; padding:5px; border:none; border-bottom:1.5px solid #CBD5E1; }"
        )
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self._reload_slips()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        hdr = QFrame()
        hdr.setStyleSheet("QFrame { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:10px; }")
        hl = QVBoxLayout(hdr)
        hl.setContentsMargins(12, 8, 12, 8)
        self._lbl_title = QLabel()
        self._lbl_title.setStyleSheet("font-size:14px; font-weight:900; color:#0F766E; border:none;")
        self._lbl_sub = QLabel()
        self._lbl_sub.setStyleSheet("font-size:11.5px; color:#475569; border:none;")
        hl.addWidget(self._lbl_title)
        hl.addWidget(self._lbl_sub)
        root.addWidget(hdr)

        split = QSplitter(Qt.Horizontal)

        # Left: Slips queue with status & date filter
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(6)

        flt_row = QHBoxLayout()
        flt_row.setSpacing(6)
        self.cmb_mode = QComboBox()
        self.cmb_mode.addItem("", "ALL_NO_DATE")
        self.cmb_mode.addItem("", "PENDING")
        self.cmb_mode.addItem("", "ARRIVED")
        self.cmb_mode.addItem("", "ALL")
        self.cmb_mode.setFixedHeight(32)
        self.cmb_mode.setStyleSheet(
            "QComboBox { background:#FFFFFF; border:1.5px solid #CBD5E1; border-radius:6px; "
            "padding:0 8px; font-weight:700; font-size:11.5px; color:#0F172A; }"
        )
        self.cmb_mode.currentIndexChanged.connect(self._on_filter_changed)
        flt_row.addWidget(self.cmb_mode, 1)

        self.date_filter = QDateEdit(QDate.currentDate())
        self.date_filter.setCalendarPopup(True)
        self.date_filter.setDisplayFormat("yyyy-MM-dd")
        self.date_filter.setFixedHeight(32)
        self.date_filter.setEnabled(False)
        self.date_filter.setStyleSheet(
            "QDateEdit { background:#FFFFFF; border:1.5px solid #CBD5E1; border-radius:6px; "
            "padding:0 6px; font-weight:700; font-size:11.5px; color:#0F172A; }"
            "QDateEdit:disabled { background:#F1F5F9; color:#94A3B8; }"
        )
        self.date_filter.dateChanged.connect(lambda _d: self._reload_slips())
        flt_row.addWidget(self.date_filter)
        ll.addLayout(flt_row)

        quick_row = QHBoxLayout()
        quick_row.setSpacing(6)
        self.btn_date_today = QPushButton()
        self.btn_date_yest = QPushButton()
        for b in (self.btn_date_today, self.btn_date_yest):
            b.setFixedHeight(26)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(
                "QPushButton { background:#F0FDFA; color:#0F766E; border:1px solid #99F6E4; "
                "border-radius:6px; padding:0 10px; font-weight:800; font-size:11px; }"
                "QPushButton:hover { background:#CCFBF1; }"
            )
        self.btn_date_today.clicked.connect(lambda: self._pick_quick_date(0))
        self.btn_date_yest.clicked.connect(lambda: self._pick_quick_date(-1))
        quick_row.addWidget(self.btn_date_today)
        quick_row.addWidget(self.btn_date_yest)
        self.lbl_slips_count = QLabel("")
        self.lbl_slips_count.setStyleSheet("color:#64748B; font-size:11px; font-weight:700;")
        quick_row.addStretch(1)
        quick_row.addWidget(self.lbl_slips_count)
        ll.addLayout(quick_row)

        self.tbl_slips = QTableWidget(0, 4)
        self.tbl_slips.verticalHeader().setVisible(False)
        self.tbl_slips.verticalHeader().setDefaultSectionSize(40)
        self.tbl_slips.setAlternatingRowColors(False)
        self.tbl_slips.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl_slips.setSelectionMode(QTableWidget.SingleSelection)
        self.tbl_slips.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_slips.setItemDelegate(_SlipRowColorDelegate(self.tbl_slips))
        lh = self.tbl_slips.horizontalHeader()
        lh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        lh.setSectionResizeMode(1, QHeaderView.Stretch)
        lh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        lh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tbl_slips.itemSelectionChanged.connect(self._on_slip_selected)
        ll.addWidget(self.tbl_slips, 1)
        split.addWidget(left)

        # Right: Items check & BL ref
        self._right_panel = QFrame()
        self._right_panel.setStyleSheet("QFrame { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:10px; }")
        right = self._right_panel
        rl = QVBoxLayout(right)
        rl.setContentsMargins(12, 10, 12, 10)
        rl.setSpacing(8)

        self.lbl_sel_info = QLabel()
        self.lbl_sel_info.setStyleSheet("font-size:12.5px; font-weight:800; color:#334155; border:none;")
        self.lbl_sel_info.setWordWrap(True)
        rl.addWidget(self.lbl_sel_info)

        self.tbl_items = QTableWidget(0, 4)
        self.tbl_items.verticalHeader().setVisible(False)
        self.tbl_items.verticalHeader().setDefaultSectionSize(40)
        self.tbl_items.setEditTriggers(QTableWidget.NoEditTriggers)
        rh = self.tbl_items.horizontalHeader()
        rh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        rh.setSectionResizeMode(1, QHeaderView.Stretch)
        rh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        rh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        rl.addWidget(self.tbl_items, 1)

        # Extra item row (when warehouse sends an extra product not on original slip)
        extra_row = QHBoxLayout()
        extra_row.setSpacing(6)
        self._lbl_ext = QLabel()
        self._lbl_ext.setStyleSheet("font-size:11.5px; font-weight:800; color:#0369A1; border:none;")
        extra_row.addWidget(self._lbl_ext)
        self.cmb_extra_prod = QComboBox()
        self.cmb_extra_prod.setEditable(True)
        self.cmb_extra_prod.setInsertPolicy(QComboBox.NoInsert)
        self.cmb_extra_prod.setMinimumWidth(260)
        extra_row.addWidget(self.cmb_extra_prod, 1)
        self.spn_extra_qty = QSpinBox()
        self.spn_extra_qty.setRange(1, 999)
        self.spn_extra_qty.setValue(1)
        self.spn_extra_qty.setMinimumWidth(65)
        extra_row.addWidget(self.spn_extra_qty)
        self.btn_add_extra = QPushButton()
        self.btn_add_extra.setCursor(Qt.PointingHandCursor)
        self.btn_add_extra.setFixedHeight(32)
        self.btn_add_extra.setEnabled(False)
        self.btn_add_extra.setStyleSheet(
            "QPushButton { background:#0284C7; color:#FFFFFF; border:none; border-radius:6px; "
            "padding:0 12px; font-size:11.5px; font-weight:800; }"
            "QPushButton:hover { background:#0369A1; }"
            "QPushButton:disabled { background:#CBD5E1; color:#64748B; }"
        )
        self.btn_add_extra.clicked.connect(self._on_add_extra_item)
        extra_row.addWidget(self.btn_add_extra)
        rl.addLayout(extra_row)
        self._load_extra_catalog()

        bl_row = QHBoxLayout()
        bl_row.setSpacing(8)
        self._bl_lbl = QLabel()
        self._bl_lbl.setStyleSheet("font-weight:800; color:#991B1B; border:none;")
        self.txt_bl_ref = QLineEdit()
        bl_row.addWidget(self._bl_lbl)
        bl_row.addWidget(self.txt_bl_ref, 1)
        rl.addLayout(bl_row)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self.btn_cancel_slip = QPushButton()
        self.btn_cancel_slip.setCursor(Qt.PointingHandCursor)
        self.btn_cancel_slip.setFixedHeight(36)
        self.btn_cancel_slip.setEnabled(False)
        self.btn_cancel_slip.setVisible(False)
        self.btn_cancel_slip.setStyleSheet(
            "QPushButton { background:#FEE2E2; color:#B91C1C; border:1px solid #FCA5A5; "
            "border-radius:7px; padding:0 12px; font-weight:700; }"
        )
        self.btn_cancel_slip.clicked.connect(self._on_cancel_slip)
        act_row.addWidget(self.btn_cancel_slip)

        act_row.addStretch()

        self.btn_confirm = QPushButton()
        self.btn_confirm.setCursor(Qt.PointingHandCursor)
        self.btn_confirm.setFixedHeight(38)
        self.btn_confirm.setEnabled(False)
        self.btn_confirm.setStyleSheet(
            "QPushButton { background:#15803D; color:#FFFFFF; border:none; border-radius:7px; "
            "padding:0 18px; font-size:12.5px; font-weight:800; }"
            "QPushButton:hover { background:#166534; }"
            "QPushButton:disabled { background:#CBD5E1; color:#64748B; }"
        )
        self.btn_confirm.clicked.connect(self._on_confirm_entry)
        act_row.addWidget(self.btn_confirm)
        rl.addLayout(act_row)

        split.addWidget(right)
        split.setSizes([410, 610])
        root.addWidget(split, 1)

        bot = QHBoxLayout()
        bot.addStretch()
        self._btn_close = QPushButton()
        self._btn_close.setFixedHeight(34)
        self._btn_close.clicked.connect(self.accept)
        bot.addWidget(self._btn_close)
        root.addLayout(bot)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.warehouse_entry.title"))
        self._lbl_title.setText(tr("desks.warehouse_entry.header_title"))
        self._lbl_sub.setText(tr("desks.warehouse_entry.header_subtitle"))
        mode_keys = {
            "ALL_NO_DATE": "desks.warehouse_entry.mode_all_no_date",
            "PENDING": "desks.warehouse_entry.mode_pending",
            "ARRIVED": "desks.warehouse_entry.mode_arrived",
            "ALL": "desks.warehouse_entry.mode_all_date",
        }
        self.cmb_mode.blockSignals(True)
        for i in range(self.cmb_mode.count()):
            m = str(self.cmb_mode.itemData(i) or "ALL_NO_DATE")
            self.cmb_mode.setItemText(i, tr(mode_keys.get(m, "desks.warehouse_entry.mode_all_no_date")))
        self.cmb_mode.blockSignals(False)
        self.btn_date_today.setText(tr("desks.warehouse_entry.btn_today"))
        self.btn_date_yest.setText(tr("desks.warehouse_entry.btn_yesterday"))
        self.lbl_slips_count.setText(tr("desks.warehouse_entry.slips_count", count=len(self._slips)))
        self.tbl_slips.setHorizontalHeaderLabels([
            tr("desks.warehouse_entry.slips_col_ref"),
            tr("desks.warehouse_entry.slips_col_source"),
            tr("desks.warehouse_entry.slips_col_driver"),
            tr("desks.warehouse_entry.slips_col_status"),
        ])
        self.tbl_items.setHorizontalHeaderLabels([
            tr("desks.warehouse_entry.items_col_arrived"),
            tr("desks.warehouse_entry.items_col_product"),
            tr("desks.warehouse_entry.items_col_requested"),
            tr("desks.warehouse_entry.items_col_received"),
        ])
        self._lbl_ext.setText(tr("desks.warehouse_entry.lbl_extra_prod"))
        self.cmb_extra_prod.lineEdit().setPlaceholderText(tr("desks.warehouse_entry.extra_placeholder"))
        self.btn_add_extra.setText(tr("desks.warehouse_entry.btn_add_extra"))
        self._bl_lbl.setText(tr("desks.warehouse_entry.lbl_bl_ref"))
        self.txt_bl_ref.setPlaceholderText(tr("desks.warehouse_entry.bl_placeholder"))
        self.btn_cancel_slip.setText(tr("desks.warehouse_entry.btn_cancel_slip"))
        self.btn_confirm.setText(tr("desks.warehouse_entry.btn_confirm_entry"))
        self._btn_close.setText(tr("common.close"))
        self._update_slip_status_cells()
        self._refresh_selected_texts()

    def _on_filter_changed(self) -> None:
        mode = str(self.cmb_mode.currentData() or "ALL_NO_DATE")
        use_date = mode in ("ARRIVED", "CONFIRMED", "ALL")
        self.date_filter.setEnabled(use_date)
        self._reload_slips()

    def _pick_quick_date(self, day_offset: int) -> None:
        if str(self.cmb_mode.currentData() or "ALL_NO_DATE") in ("PENDING", "ALL_NO_DATE"):
            idx = self.cmb_mode.findData("ALL")
            if idx >= 0:
                self.cmb_mode.blockSignals(True)
                self.cmb_mode.setCurrentIndex(idx)
                self.cmb_mode.blockSignals(False)
        self.date_filter.setEnabled(True)
        self.date_filter.blockSignals(True)
        self.date_filter.setDate(QDate.currentDate().addDays(day_offset))
        self.date_filter.blockSignals(False)
        self._reload_slips()

    def _reload_slips(self) -> None:
        mode = str(self.cmb_mode.currentData() or "ALL_NO_DATE")
        if mode == "ALL_NO_DATE":
            self._slips = list_slips(limit=200, only_pending=False, db=self.db)
        elif mode == "PENDING":
            self._slips = list_slips(limit=100, only_pending=True, db=self.db)
        else:
            t_date = self.date_filter.date().toString("yyyy-MM-dd")
            self._slips = list_slips(
                limit=200,
                only_pending=False,
                status_filter=mode,
                target_date=t_date,
                db=self.db,
            )
        if hasattr(self, "lbl_slips_count"):
            self.lbl_slips_count.setText(tr("desks.warehouse_entry.slips_count", count=len(self._slips)))
        self.tbl_slips.setRowCount(len(self._slips))
        for i, s in enumerate(self._slips):
            st = str(s.get("Status") or "PENDING").upper()
            is_arrived = st in ("ARRIVED", "CONFIRMED")
            ref_txt = str(s.get("Slip_Ref") or "")
            if is_arrived:
                ref_txt = f"🟢 {ref_txt}"
            elif st == "CANCELLED":
                ref_txt = f"⛔ {ref_txt}"
            else:
                ref_txt = f"🔴 {ref_txt}"

            it_ref = QTableWidgetItem(ref_txt)
            it_ref.setData(Qt.UserRole, s)
            it_src = QTableWidgetItem(str(s.get("Source_Short") or ""))
            it_drv = QTableWidgetItem(f"🛡️ {s.get('Driver_Name') or '—'}")
            status_lbl, status_tip, row_bg, row_fg = self._slip_status_display(s)
            it_u = QTableWidgetItem(status_lbl)
            if status_tip:
                it_u.setToolTip(status_tip)
            it_u.setTextAlignment(Qt.AlignCenter)

            for c_idx, it_cell in enumerate((it_ref, it_src, it_drv, it_u)):
                it_cell.setBackground(row_bg)
                it_cell.setForeground(row_fg)
                f_b = it_cell.font()
                f_b.setBold(True)
                it_cell.setFont(f_b)
                self.tbl_slips.setItem(i, c_idx, it_cell)

        self._selected_slip = None
        self._item_controls = []
        self.tbl_items.setRowCount(0)
        self.txt_bl_ref.clear()
        self.btn_confirm.setEnabled(False)
        self.btn_cancel_slip.setEnabled(False)
        if hasattr(self, "btn_add_extra"):
            self.btn_add_extra.setEnabled(False)
        if self._slips:
            target_row = 0
            if self._initial_slip_id:
                for idx, sl in enumerate(self._slips):
                    if int(sl.get("Slip_ID") or 0) == self._initial_slip_id:
                        target_row = idx
                        break
                self._initial_slip_id = None
            self.tbl_slips.selectRow(target_row)
        else:
            self._refresh_selected_texts()

    def _slip_status_display(self, s: Dict[str, Any]):
        st = str(s.get("Status") or "PENDING").upper()
        if st in ("ARRIVED", "CONFIRMED"):
            dt_s = str(s.get("Updated_At") or s.get("Created_At") or "")[:16]
            bl_s = str(s.get("Warehouse_BL_Ref") or "").strip()
            bl_part = f" ({bl_s})" if bl_s else ""
            lbl = tr("desks.warehouse_entry.status_entered_dt", dt=dt_s, bl=bl_part)
            tip = tr("desks.warehouse_entry.status_entered_tip", dt=dt_s, bl=bl_s or "—")
            return lbl, tip, QColor("#86EFAC"), QColor("#065F46")
        if st == "CANCELLED":
            dt_s = str(s.get("Updated_At") or s.get("Created_At") or "")[:16]
            lbl = tr("desks.warehouse_entry.status_cancelled_dt", dt=dt_s) if dt_s else tr("desks.warehouse_entry.status_cancelled")
            return lbl, "", QColor("#E2E8F0"), QColor("#475569")
        is_urg = bool(int(s.get("Is_Urgent") or 0))
        fee = int(s.get("Driver_Fee_DA") or 0)
        dt_s = str(s.get("Created_At") or "")[:16]
        base = tr("desks.warehouse_entry.status_urgent", fee=fee) if is_urg else tr("desks.warehouse_entry.status_waiting")
        bg, fg = (QColor("#FECACA"), QColor("#7F1D1D")) if is_urg else (QColor("#FEE2E2"), QColor("#991B1B"))
        return f"{base}  {dt_s}".strip(), "", bg, fg

    def _update_slip_status_cells(self) -> None:
        for i, s in enumerate(self._slips):
            it_u = self.tbl_slips.item(i, 3)
            if it_u is None:
                continue
            lbl, tip, _bg, _fg = self._slip_status_display(s)
            it_u.setText(lbl)
            it_u.setToolTip(tip)

    def _refresh_selected_texts(self) -> None:
        if not self._selected_slip:
            if self._slips:
                self.lbl_sel_info.setText(tr("desks.warehouse_entry.sel_prompt"))
            elif str(self.cmb_mode.currentData() or "ALL_NO_DATE") == "PENDING":
                self.lbl_sel_info.setText(tr("desks.warehouse_entry.empty_pending"))
            else:
                self.lbl_sel_info.setText(
                    tr("desks.warehouse_entry.empty_date", date=self.date_filter.date().toString("yyyy-MM-dd"))
                )
            return
        s = self._selected_slip
        urg_txt = (
            tr("desks.warehouse_entry.sel_info_urgent", fee=int(s.get("Driver_Fee_DA") or 0))
            if int(s.get("Is_Urgent") or 0)
            else ""
        )
        otp_txt = tr("desks.warehouse_entry.sel_info_otp", otp=s.get("Pickup_OTP")) if s.get("Pickup_OTP") else ""
        base_txt = tr(
            "desks.warehouse_entry.sel_info_base",
            ref=s.get("Slip_Ref"),
            src=s.get("Source_Short"),
            driver=s.get("Driver_Name") or "—",
            otp=otp_txt,
            urg=urg_txt,
        )
        st_sel = str(s.get("Status") or "PENDING").upper()
        bl_existing = str(s.get("Warehouse_BL_Ref") or "").strip()
        if st_sel in ("ARRIVED", "CONFIRMED"):
            dt_done = str(s.get("Updated_At") or s.get("Created_At") or "")[:19]
            self.lbl_sel_info.setText(base_txt + tr("desks.warehouse_entry.sel_info_entered", dt=dt_done, bl=bl_existing or "—"))
        elif st_sel != "PENDING":
            dt_done = str(s.get("Updated_At") or s.get("Created_At") or "")[:19]
            self.lbl_sel_info.setText(base_txt + tr("desks.warehouse_entry.sel_info_cancelled", dt=dt_done))
        else:
            self.lbl_sel_info.setText(base_txt)
        for r_idx, ctrl in enumerate(self._item_controls):
            if ctrl.get("is_extra"):
                it_nm = self.tbl_items.item(r_idx, 1)
                if it_nm is not None:
                    it_nm.setText(tr("desks.warehouse_entry.extra_prefix", name=ctrl["name"]))
            chk = ctrl["chk"]
            if st_sel in ("ARRIVED", "CONFIRMED"):
                chk.setText(tr("desks.warehouse_entry.chk_entered"))
            elif not ctrl["product_id"]:
                chk.setText(tr("desks.warehouse_entry.chk_unlinked"))
            else:
                chk.setText(tr("desks.warehouse_entry.chk_arrived") if chk.isChecked() else tr("desks.warehouse_entry.chk_not_arrived"))

    def _load_extra_catalog(self) -> None:
        self._catalog_cache = list_catalog_products(self.db)
        self._extra_catalog_map: Dict[str, Dict[str, Any]] = {}
        self.cmb_extra_prod.clear()
        for cp in self._catalog_cache:
            c_name = str(cp.get("Product_Name") or "")
            c_ref = str(cp.get("Manuf_Cat_No") or cp.get("Barcode") or "").strip()
            disp = f"{c_name} [{c_ref}]" if c_ref else c_name
            self._extra_catalog_map[disp] = cp
            self.cmb_extra_prod.addItem(disp, cp)
        comp = self.cmb_extra_prod.completer()
        if comp:
            comp.setCaseSensitivity(Qt.CaseInsensitive)
            comp.setFilterMode(Qt.MatchContains)
        self.cmb_extra_prod.setCurrentIndex(-1)
        self.cmb_extra_prod.lineEdit().clear()

    def _append_item_row(
        self,
        *,
        product_id: Optional[int],
        name: str,
        req_qty: int,
        is_extra: bool = False,
    ) -> None:
        i = self.tbl_items.rowCount()
        self.tbl_items.insertRow(i)
        has_pid = bool(product_id)

        chk = QCheckBox(tr("desks.warehouse_entry.chk_arrived") if has_pid else tr("desks.warehouse_entry.chk_unlinked"))
        chk.setChecked(has_pid)
        chk.setEnabled(has_pid)
        chk.setCursor(Qt.PointingHandCursor)
        cw = QWidget()
        cl = QHBoxLayout(cw)
        cl.setContentsMargins(6, 2, 6, 2)
        cl.setAlignment(Qt.AlignCenter)
        cl.addWidget(chk)
        self.tbl_items.setCellWidget(i, 0, cw)

        disp_name = tr("desks.warehouse_entry.extra_prefix", name=name) if is_extra else name
        it_nm = QTableWidgetItem(disp_name)
        it_nm.setFlags(it_nm.flags() & ~Qt.ItemIsEditable)
        self.tbl_items.setItem(i, 1, it_nm)

        req_txt = "—" if is_extra else str(req_qty)
        iq = QTableWidgetItem(req_txt)
        iq.setTextAlignment(Qt.AlignCenter)
        self.tbl_items.setItem(i, 2, iq)

        spn = QSpinBox()
        spn.setRange(0, 999)
        spn.setValue(req_qty if has_pid else 0)
        spn.setEnabled(has_pid)
        spn.setAlignment(Qt.AlignCenter)
        self.tbl_items.setCellWidget(i, 3, spn)

        def _apply_recv_style(checked: bool, _chk=chk, _cw=cw, _spn=spn, _nm=it_nm, _iq=iq, _hp=has_pid, _ex=is_extra) -> None:
            if not _hp:
                _cw.setStyleSheet("background:#F1F5F9;")
                _chk.setStyleSheet("QCheckBox { color:#64748B; font-weight:700; }")
                _spn.setStyleSheet("QSpinBox { background:#F1F5F9; color:#94A3B8; border:1px solid #CBD5E1; border-radius:6px; }")
                return
            if checked:
                _chk.setText(tr("desks.warehouse_entry.chk_arrived"))
                bg_main = "#E0F2FE" if _ex else "#ECFDF5"
                bg_cell = "#BAE6FD" if _ex else "#BBF7D0"
                br_col = "#0284C7" if _ex else "#059669"
                fg_col = "#0C4A6E" if _ex else "#064E3B"
                _cw.setStyleSheet(f"background:{bg_cell}; border-right:3px solid {br_col};")
                _chk.setStyleSheet(f"QCheckBox {{ color:{fg_col}; font-weight:800; font-size:11.5px; }}")
                _spn.setStyleSheet(
                    f"QSpinBox {{ background:{bg_main}; color:{fg_col}; border:2px solid {br_col}; "
                    "border-radius:6px; font-weight:900; font-size:13px; }"
                )
                _nm.setData(Qt.BackgroundRole, QColor(bg_main))
                _iq.setData(Qt.BackgroundRole, QColor(bg_main))
            else:
                _chk.setText(tr("desks.warehouse_entry.chk_not_arrived"))
                _cw.setStyleSheet("background:#FEF3C7; border-right:3px solid #D97706;")
                _chk.setStyleSheet("QCheckBox { color:#92400E; font-weight:800; font-size:11.5px; }")
                _spn.setStyleSheet(
                    "QSpinBox { background:#F8FAFC; color:#94A3B8; border:1px solid #CBD5E1; border-radius:6px; }"
                )
                _nm.setData(Qt.BackgroundRole, QColor("#FFFBEB"))
                _iq.setData(Qt.BackgroundRole, QColor("#FFFBEB"))

        _apply_recv_style(has_pid)
        chk.toggled.connect(lambda ch, s=spn, fn=_apply_recv_style: (s.setEnabled(ch), fn(ch)))
        self._item_controls.append({
            "chk": chk,
            "spn": spn,
            "product_id": int(product_id) if product_id else None,
            "name": name,
            "is_extra": is_extra,
        })

    def _on_add_extra_item(self) -> None:
        if not self._selected_slip:
            return
        typed = self.cmb_extra_prod.currentText().strip()
        if not typed:
            return
        prod = self._extra_catalog_map.get(typed)
        if prod is None:
            low = typed.lower()
            for disp, cp in self._extra_catalog_map.items():
                if disp.lower() == low or str(cp.get("Product_Name") or "").strip().lower() == low:
                    prod = cp
                    break
        if not isinstance(prod, dict):
            QMessageBox.warning(self, tr("common.warning"), tr("desks.warehouse_entry.warn_pick_extra"))
            self.cmb_extra_prod.setFocus()
            return
        self._append_item_row(
            product_id=int(prod["Product_ID"]),
            name=str(prod["Product_Name"]),
            req_qty=int(self.spn_extra_qty.value()),
            is_extra=True,
        )
        self.cmb_extra_prod.setCurrentIndex(-1)
        self.cmb_extra_prod.lineEdit().clear()
        self.spn_extra_qty.setValue(1)

    def _on_slip_selected(self) -> None:
        row = self.tbl_slips.currentRow()
        if row < 0 or row >= len(self._slips):
            return
        s = self._slips[row]
        self._selected_slip = s
        items = s.get("items") or []
        self._item_controls = []
        self.tbl_items.setRowCount(0)
        catalog = getattr(self, "_catalog_cache", None) or list_catalog_products(self.db)
        import re as _re
        for it in items:
            nm = str(it.get("name") or "")
            pid = it.get("product_id")
            if not pid:
                m_ref = _re.search(r"\[([^\]]+)\]", nm)
                ref_tok = m_ref.group(1).strip().lower() if m_ref else ""
                if ref_tok:
                    for cp in catalog:
                        if (
                            str(cp.get("Manuf_Cat_No") or "").strip().lower() == ref_tok
                            or str(cp.get("Barcode") or "").strip().lower() == ref_tok
                        ):
                            pid = int(cp["Product_ID"])
                            nm = str(cp["Product_Name"])
                            break
            self._append_item_row(
                product_id=int(pid) if pid else None,
                name=nm,
                req_qty=int(it.get("qty") or 1),
                is_extra=False,
            )

        st_sel = str(s.get("Status") or "PENDING").upper()
        is_pending = st_sel == "PENDING"
        bl_existing = str(s.get("Warehouse_BL_Ref") or "").strip()
        if st_sel in ("ARRIVED", "CONFIRMED"):
            self.txt_bl_ref.setText(bl_existing)
            self._right_panel.setStyleSheet(
                "QFrame { background:#F0FDF4; border:2px solid #10B981; border-radius:10px; }"
            )
            self.txt_bl_ref.setStyleSheet(
                "QLineEdit { background:#DCFCE7; color:#065F46; border:1.5px solid #10B981; "
                "border-radius:7px; padding:0 8px; font-weight:900; font-size:13px; }"
            )
            self.lbl_sel_info.setStyleSheet(
                "font-size:12.5px; font-weight:900; color:#065F46; background:#DCFCE7; "
                "border:1.5px solid #10B981; border-radius:7px; padding:6px 10px;"
            )
            for r_idx, ctrl in enumerate(self._item_controls):
                ctrl["chk"].setChecked(True)
                ctrl["chk"].setText(tr("desks.warehouse_entry.chk_entered"))
                ctrl["chk"].setEnabled(False)
                ctrl["spn"].setEnabled(False)
                for c_idx in (1, 2):
                    it_c = self.tbl_items.item(r_idx, c_idx)
                    if it_c:
                        it_c.setBackground(QColor("#DCFCE7"))
                        it_c.setForeground(QColor("#065F46"))
        elif not is_pending:
            self.txt_bl_ref.setText(bl_existing)
            self._right_panel.setStyleSheet(
                "QFrame { background:#F8FAFC; border:1.5px solid #94A3B8; border-radius:10px; }"
            )
            self.txt_bl_ref.setStyleSheet(
                "QLineEdit { background:#F1F5F9; color:#475569; border:1px solid #CBD5E1; "
                "border-radius:7px; padding:0 8px; font-weight:700; font-size:12.5px; }"
            )
            self.lbl_sel_info.setStyleSheet(
                "font-size:12.5px; font-weight:800; color:#64748B; background:#F1F5F9; "
                "border:1px solid #CBD5E1; border-radius:7px; padding:6px 10px;"
            )
            for ctrl in self._item_controls:
                ctrl["chk"].setEnabled(False)
                ctrl["spn"].setEnabled(False)
        else:
            self._right_panel.setStyleSheet(
                "QFrame { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:10px; }"
            )
            self.txt_bl_ref.setStyleSheet("")
            self.lbl_sel_info.setStyleSheet("font-size:12.5px; font-weight:800; color:#334155; border:none;")
        self._refresh_selected_texts()
        self.txt_bl_ref.setReadOnly(not is_pending)
        if hasattr(self, "cmb_extra_prod"):
            self.cmb_extra_prod.setEnabled(is_pending)
        if hasattr(self, "spn_extra_qty"):
            self.spn_extra_qty.setEnabled(is_pending)
        self.btn_confirm.setEnabled(is_pending)
        self.btn_cancel_slip.setEnabled(is_pending)
        if hasattr(self, "btn_add_extra"):
            self.btn_add_extra.setEnabled(is_pending)

    def _on_confirm_entry(self) -> None:
        if not self._selected_slip:
            return
        received = []
        for c in self._item_controls:
            if c["chk"].isChecked() and c["product_id"] and int(c["spn"].value()) > 0:
                received.append({
                    "product_id": int(c["product_id"]),
                    "name": str(c["name"] or ""),
                    "qty_received": int(c["spn"].value()),
                })
        if not received:
            QMessageBox.warning(self, tr("common.warning"), tr("desks.warehouse_entry.warn_need_received"))
            return
        bl_ref = self.txt_bl_ref.text().strip()
        if not bl_ref:
            QMessageBox.warning(
                self,
                tr("desks.warehouse_entry.warn_bl_required_title"),
                tr("desks.warehouse_entry.warn_bl_required_body"),
            )
            self.txt_bl_ref.setFocus()
            return
        try:
            just_id = int(self._selected_slip["Slip_ID"])
            res = confirm_slip_entry_to_stock(
                slip_id=just_id,
                received_items=received,
                bl_ref=bl_ref,
                received_by=self.user_id,
                db=self.db,
            )
            self._initial_slip_id = just_id
            self._reload_slips()
            QMessageBox.information(
                self,
                tr("desks.warehouse_entry.entry_success_title"),
                tr(
                    "desks.warehouse_entry.entry_success_body",
                    count=res["added_count"],
                    supplier=res["supplier_name"],
                    bl=res["bl_ref"],
                    br_id=res["br_id"],
                ),
            )
        except Exception as exc:
            QMessageBox.warning(self, tr("desks.warehouse_entry.entry_error_title"), str(exc))

    def _on_cancel_slip(self) -> None:
        QMessageBox.warning(
            self,
            tr("desks.warehouse_entry.cancel_forbidden_title"),
            tr("desks.warehouse_entry.cancel_forbidden_body"),
        )
