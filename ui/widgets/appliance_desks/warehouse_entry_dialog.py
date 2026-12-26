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

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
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
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from database.warehouse_slip_manager import (
    confirm_slip_entry_to_stock,
    list_catalog_products,
    list_slips,
    update_slip_status,
)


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
        self.setWindowTitle("📥 دخول للمخزن — Entrée Magasin (تأكيد وصول السلعة من المخزن)")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.resize(1020, 620)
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
        self._reload_slips()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        hdr = QFrame()
        hdr.setStyleSheet("QFrame { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:10px; }")
        hl = QVBoxLayout(hdr)
        hl.setContentsMargins(12, 8, 12, 8)
        t = QLabel("📥 تأكيد دخول السلعة القادمة من المخزن (Entrée Magasin)")
        t.setStyleSheet("font-size:14px; font-weight:900; color:#0F766E; border:none;")
        sub = QLabel(
            "اختر الوصل، علّم فقط على السلع اللي وصلت فعلياً (مثلاً 3 من 4)، واكتب رقم بون المخزن (N° BL) — "
            "النظام يزيدها أوتوماتيكياً في الستوك تحت ETS Kenioua أو Magasin Jijel."
        )
        sub.setStyleSheet("font-size:11.5px; color:#475569; border:none;")
        hl.addWidget(t)
        hl.addWidget(sub)
        root.addWidget(hdr)

        split = QSplitter(Qt.Horizontal)

        # Left: Pending slips queue
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(6)
        ll.addWidget(QLabel("الوصولات المنتظرة للدخول:"))
        self.tbl_slips = QTableWidget(0, 4)
        self.tbl_slips.setHorizontalHeaderLabels(["المرجع", "المصدر", "السائق المعتمد", "أولوية"])
        self.tbl_slips.verticalHeader().setVisible(False)
        self.tbl_slips.verticalHeader().setDefaultSectionSize(38)
        self.tbl_slips.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl_slips.setSelectionMode(QTableWidget.SingleSelection)
        self.tbl_slips.setEditTriggers(QTableWidget.NoEditTriggers)
        lh = self.tbl_slips.horizontalHeader()
        lh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        lh.setSectionResizeMode(1, QHeaderView.Stretch)
        lh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        lh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tbl_slips.itemSelectionChanged.connect(self._on_slip_selected)
        ll.addWidget(self.tbl_slips, 1)
        split.addWidget(left)

        # Right: Items check & BL ref
        right = QFrame()
        right.setStyleSheet("QFrame { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:10px; }")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(12, 10, 12, 10)
        rl.setSpacing(8)

        self.lbl_sel_info = QLabel("اختر وصلاً من القائمة لعرض منتجاته.")
        self.lbl_sel_info.setStyleSheet("font-size:12.5px; font-weight:800; color:#334155; border:none;")
        self.lbl_sel_info.setWordWrap(True)
        rl.addWidget(self.lbl_sel_info)

        self.tbl_items = QTableWidget(0, 4)
        self.tbl_items.setHorizontalHeaderLabels(["وصل؟", "المنتج", "المطلوب", "الواصل فعلياً"])
        self.tbl_items.verticalHeader().setVisible(False)
        self.tbl_items.verticalHeader().setDefaultSectionSize(40)
        self.tbl_items.setEditTriggers(QTableWidget.NoEditTriggers)
        rh = self.tbl_items.horizontalHeader()
        rh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        rh.setSectionResizeMode(1, QHeaderView.Stretch)
        rh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        rh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        rl.addWidget(self.tbl_items, 1)

        bl_row = QHBoxLayout()
        bl_row.setSpacing(8)
        bl_lbl = QLabel("رقم بون المخزن (N° BL) *إجباري:")
        bl_lbl.setStyleSheet("font-weight:800; color:#991B1B; border:none;")
        self.txt_bl_ref = QLineEdit()
        self.txt_bl_ref.setPlaceholderText("إجباري — مثال: BL-2026-0145 (البون الورقي الذي أحضره السائق)")
        bl_row.addWidget(bl_lbl)
        bl_row.addWidget(self.txt_bl_ref, 1)
        rl.addLayout(bl_row)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self.btn_cancel_slip = QPushButton("🔒 إلغاء (أدمين فقط)")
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

        self.btn_confirm = QPushButton("✅ تأكيد الدخول ← إضافة للستوك")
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
        btn_close = QPushButton("إغلاق")
        btn_close.setFixedHeight(34)
        btn_close.clicked.connect(self.accept)
        bot.addWidget(btn_close)
        root.addLayout(bot)

    def _reload_slips(self) -> None:
        self._slips = list_slips(limit=100, only_pending=True, db=self.db)
        self.tbl_slips.setRowCount(len(self._slips))
        for i, s in enumerate(self._slips):
            it_ref = QTableWidgetItem(str(s.get("Slip_Ref") or ""))
            it_ref.setData(Qt.UserRole, s)
            self.tbl_slips.setItem(i, 0, it_ref)
            self.tbl_slips.setItem(i, 1, QTableWidgetItem(str(s.get("Source_Short") or "")))
            self.tbl_slips.setItem(i, 2, QTableWidgetItem(f"🛡️ {s.get('Driver_Name') or '—'}"))
            is_urg = bool(int(s.get("Is_Urgent") or 0))
            fee = int(s.get("Driver_Fee_DA") or 0)
            it_u = QTableWidgetItem(f"🚨 مستعجل ({fee} DA)" if is_urg else "عادي")
            it_u.setTextAlignment(Qt.AlignCenter)
            if is_urg:
                it_u.setForeground(Qt.red)
            self.tbl_slips.setItem(i, 3, it_u)

        self._selected_slip = None
        self._item_controls = []
        self.tbl_items.setRowCount(0)
        self.txt_bl_ref.clear()
        self.btn_confirm.setEnabled(False)
        self.btn_cancel_slip.setEnabled(False)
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
            self.lbl_sel_info.setText("✅ لا توجد وصولات منتظرة حالياً.")

    def _on_slip_selected(self) -> None:
        row = self.tbl_slips.currentRow()
        if row < 0 or row >= len(self._slips):
            return
        s = self._slips[row]
        self._selected_slip = s
        urg_txt = f"  •  🚨 مستعجل — أجرة السائق: {int(s.get('Driver_Fee_DA') or 0)} DA" if int(s.get("Is_Urgent") or 0) else ""
        self.lbl_sel_info.setText(
            f"الوصل: {s.get('Slip_Ref')}  •  المصدر: {s.get('Source_Short')}  •  "
            f"السائق: 🛡️ {s.get('Driver_Name') or '—'}{urg_txt}"
        )
        items = s.get("items") or []
        self._item_controls = []
        catalog = list_catalog_products(self.db)
        import re as _re
        self.tbl_items.setRowCount(len(items))
        for i, it in enumerate(items):
            nm = str(it.get("name") or "")
            pid = it.get("product_id")
            # Auto-match by [REF] bracket code when product_id was left empty on older slips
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

            has_pid = bool(pid)
            chk = QCheckBox("✅ وصل" if has_pid else "اختر منتجاً")
            chk.setChecked(has_pid)
            chk.setEnabled(True)
            chk.setCursor(Qt.PointingHandCursor)
            cw = QWidget()
            cl = QHBoxLayout(cw)
            cl.setContentsMargins(6, 2, 6, 2)
            cl.setAlignment(Qt.AlignCenter)
            cl.addWidget(chk)
            self.tbl_items.setCellWidget(i, 0, cw)

            it_nm = QTableWidgetItem(nm)
            cmb_link = None
            if not it.get("product_id"):
                cmb_link = QComboBox()
                cmb_link.setMinimumHeight(30)
                cmb_link.addItem("— اختر المنتج المطابق من الستوك —", None)
                sel_idx = 0
                for ci, cp in enumerate(catalog, 1):
                    c_name = str(cp.get("Product_Name") or "")
                    c_ref = str(cp.get("Manuf_Cat_No") or cp.get("Barcode") or "").strip()
                    cmb_link.addItem(f"{c_name} [{c_ref}]" if c_ref else c_name, int(cp["Product_ID"]))
                    if pid and int(cp["Product_ID"]) == int(pid):
                        sel_idx = ci
                cmb_link.setCurrentIndex(sel_idx)
                self.tbl_items.setItem(i, 1, it_nm)
                self.tbl_items.setCellWidget(i, 1, cmb_link)
            else:
                self.tbl_items.setItem(i, 1, it_nm)

            req_q = int(it.get("qty") or 1)
            iq = QTableWidgetItem(str(req_q))
            iq.setTextAlignment(Qt.AlignCenter)
            self.tbl_items.setItem(i, 2, iq)

            spn = QSpinBox()
            spn.setRange(0, 999)
            spn.setValue(req_q if has_pid else 0)
            spn.setEnabled(has_pid)
            spn.setAlignment(Qt.AlignCenter)
            self.tbl_items.setCellWidget(i, 3, spn)

            def _apply_recv_style(checked: bool, _chk=chk, _cw=cw, _spn=spn, _nm=it_nm, _iq=iq) -> None:
                if checked:
                    _chk.setText("✅ وصل")
                    _cw.setStyleSheet("background:#BBF7D0; border-right:3px solid #059669;")
                    _chk.setStyleSheet("QCheckBox { color:#064E3B; font-weight:800; font-size:11.5px; }")
                    _spn.setStyleSheet(
                        "QSpinBox { background:#ECFDF5; color:#065F46; border:2px solid #10B981; "
                        "border-radius:6px; font-weight:900; font-size:13px; }"
                    )
                    _nm.setData(Qt.BackgroundRole, QColor("#ECFDF5"))
                    _iq.setData(Qt.BackgroundRole, QColor("#ECFDF5"))
                else:
                    _chk.setText("⏳ لم يصل")
                    _cw.setStyleSheet("background:#FEF3C7; border-right:3px solid #D97706;")
                    _chk.setStyleSheet("QCheckBox { color:#92400E; font-weight:800; font-size:11.5px; }")
                    _spn.setStyleSheet(
                        "QSpinBox { background:#F8FAFC; color:#94A3B8; border:1px solid #CBD5E1; border-radius:6px; }"
                    )
                    _nm.setData(Qt.BackgroundRole, QColor("#FFFBEB"))
                    _iq.setData(Qt.BackgroundRole, QColor("#FFFBEB"))

            _apply_recv_style(has_pid)
            chk.toggled.connect(lambda ch, s=spn, fn=_apply_recv_style: (s.setEnabled(ch), fn(ch)))
            ctrl = {
                "chk": chk,
                "spn": spn,
                "cmb": cmb_link,
                "product_id": pid,
                "name": nm,
            }
            if cmb_link is not None:
                def _on_link_changed(_idx, c=ctrl, _s=spn, _chk=chk, _rq=req_q) -> None:
                    new_pid = c["cmb"].currentData()
                    c["product_id"] = int(new_pid) if new_pid else None
                    c["name"] = c["cmb"].currentText()
                    if new_pid and _s.value() == 0:
                        _s.setValue(_rq)
                        _chk.setChecked(True)
                cmb_link.currentIndexChanged.connect(_on_link_changed)

            self._item_controls.append(ctrl)

        self.btn_confirm.setEnabled(True)
        self.btn_cancel_slip.setEnabled(True)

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
            QMessageBox.warning(self, "تنبيه", "اختر منتجاً واحداً على الأقل بكمية أكبر من 0.")
            return
        bl_ref = self.txt_bl_ref.text().strip()
        if not bl_ref:
            QMessageBox.warning(
                self,
                "⛔ رقم بون المخزن إجباري",
                "لا يمكن تأكيد دخول السلعة للستوك بدون كتابة رقم البون الورقي (N° BL) الذي أحضره السائق من المخزن.",
            )
            self.txt_bl_ref.setFocus()
            return
        try:
            res = confirm_slip_entry_to_stock(
                slip_id=int(self._selected_slip["Slip_ID"]),
                received_items=received,
                bl_ref=bl_ref,
                received_by=self.user_id,
                db=self.db,
            )
            self._reload_slips()
            QMessageBox.information(
                self,
                "تم دخول السلعة للمخزون",
                f"✅ تمت إضافة {res['added_count']} صنف إلى مخزون الطاهير بنجاح!\n"
                f"• المورّد: {res['supplier_name']}\n"
                f"• رقم البون (BL): {res['bl_ref']} (BR #{res['br_id']})",
            )
        except Exception as exc:
            QMessageBox.warning(self, "خطأ في تأكيد الدخول", str(exc))

    def _on_cancel_slip(self) -> None:
        QMessageBox.warning(
            self,
            "🔒 غير مسموح بالحذف",
            "لا يمكن إلغاء أو حذف وصل دخول المخزن من هذه الشاشة.\n"
            "جميع الوصولات تبقى مسجّلة كأثر دائم للمراقبة.",
        )
