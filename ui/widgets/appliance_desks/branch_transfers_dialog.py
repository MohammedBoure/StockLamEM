# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/branch_transfers_dialog.py
=====================================================
Ultra-clean RTL dialog for zero-cash internal transfers between:
  - محل الطاهير (المدخل الغربي — فوق محطة المسافرين)
  - ديبو ETS Kenioua (أمام مستشفى مجذوب السعيد — الطاهير)
  - محل جيجل (مدخل الكازينو)

Supports manual IN/OUT entries, automatic Bon-linked pickups, live KPI summary,
1-page A4 RTL settlement PDF export, and marking transfers SETTLED.
"""

from __future__ import annotations

import os
import tempfile
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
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
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from database.base.database import Database
from database.branch_source_manager import (
    BranchSourceManager,
    SOURCE_ETS_KENIOUA,
    SOURCE_JIJEL_CASINO,
    source_short_label,
)


class BranchTransfersDialog(QDialog):
    """Simple internal transfer ledger & ETS Kenioua settlement sheet."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        current_user: Optional[Dict[str, Any]] = None,
        data_manager: Any = None,
    ):
        super().__init__(parent)
        self.current_user = current_user or {}
        self.data_manager = data_manager
        self.user_id = int(self.current_user.get("User_ID") or 0) or None
        self.mgr = BranchSourceManager()
        self.db = Database()
        self._products: List[Dict[str, Any]] = []
        self._current_rows: List[Dict[str, Any]] = []

        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setWindowTitle("سلع محل جيجل كنيوة / مخزن بوشرقة — تصفية ETS Kenioua")
        self.resize(1020, 660)
        self._load_products()
        self._build_ui()
        self._refresh()

    def _load_products(self) -> None:
        try:
            with self.db.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                cur.execute(
                    """
                    SELECT Product_ID, Product_Name, COALESCE(Barcode, Manuf_Cat_No, '') AS Ref
                    FROM Products_Master
                    ORDER BY Product_Name ASC
                    LIMIT 1500
                    """
                )
                self._products = cur.fetchall() or []
        except Exception:
            self._products = []

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        # Header banner
        hdr = QFrame()
        hdr.setStyleSheet(
            "QFrame { background:#EFF6FF; border:1px solid #BFDBFE; border-radius:8px; padding:6px; }"
        )
        hl = QVBoxLayout(hdr)
        hl.setContentsMargins(10, 6, 10, 6)
        lbl_t = QLabel("🏭 التحويلات الداخلية وتصفية المخزن الرئيسي — ETS Kenioua (0 دج كاش)")
        lbl_t.setStyleSheet("font-size:15px; font-weight:800; color:#1E3A8A; border:none;")
        lbl_sub = QLabel(
            "المحل: المدخل الغربي للطاهير (فوق محطة المسافرين)  |  "
            "مخزن بوشرقة: أمام مستشفى مجذوب السعيد  |  "
            "محل جيجل كنيوة: مدخل الكازينو"
        )
        lbl_sub.setStyleSheet("font-size:11px; color:#475569; border:none;")
        hl.addWidget(lbl_t)
        hl.addWidget(lbl_sub)
        root.addWidget(hdr)

        # KPI strip
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(8)
        self.lbl_kpi_in = self._make_kpi_label("⬅️ المستلم (دخول)", "0 قطعة | 0 DA", "#0F766E", "#CCFBF1")
        self.lbl_kpi_out = self._make_kpi_label("➡️ المُرسل (خروج)", "0 قطعة | 0 DA", "#B45309", "#FEF3C7")
        self.lbl_kpi_net = self._make_kpi_label("⚖️ الصافي لـ ETS Kenioua", "0 DA", "#1E3A8A", "#DBEAFE")
        kpi_row.addWidget(self.lbl_kpi_in, 1)
        kpi_row.addWidget(self.lbl_kpi_out, 1)
        kpi_row.addWidget(self.lbl_kpi_net, 1)
        root.addLayout(kpi_row)

        # Quick manual transfer bar
        add_box = QFrame()
        add_box.setStyleSheet(
            "QFrame { background:#F8FAFC; border:1px solid #CBD5E1; border-radius:6px; }"
        )
        al = QHBoxLayout(add_box)
        al.setContentsMargins(10, 8, 10, 8)
        al.setSpacing(8)

        self.cmb_branch = QComboBox()
        self.cmb_branch.addItem("📍 محل جيجل كنيوة", SOURCE_JIJEL_CASINO)
        self.cmb_branch.addItem("🏭 مخزن بوشرقة", SOURCE_ETS_KENIOUA)
        self.cmb_branch.setFixedWidth(180)
        al.addWidget(self.cmb_branch)

        self.cmb_dir = QComboBox()
        self.cmb_dir.addItem("⬅️ استلام (دخول)", "IN")
        self.cmb_dir.addItem("➡️ إرسال (خروج)", "OUT")
        self.cmb_dir.setFixedWidth(145)
        al.addWidget(self.cmb_dir)

        self.cmb_prod = QComboBox()
        self.cmb_prod.setEditable(True)
        for p in self._products:
            label = str(p.get("Product_Name") or "")
            ref = str(p.get("Ref") or "").strip()
            self.cmb_prod.addItem(f"{label} ({ref})" if ref else label, int(p["Product_ID"]))
        al.addWidget(self.cmb_prod, 2)

        self.spn_qty = QSpinBox()
        self.spn_qty.setRange(1, 500)
        self.spn_qty.setValue(1)
        self.spn_qty.setFixedWidth(68)
        al.addWidget(self.spn_qty)

        self.txt_note = QLineEdit()
        self.txt_note.setPlaceholderText("ملاحظة / سيريال (اختياري)")
        self.txt_note.setFixedWidth(170)
        al.addWidget(self.txt_note)

        btn_add = QPushButton("➕ تسجيل تحويل")
        btn_add.setCursor(Qt.PointingHandCursor)
        btn_add.setStyleSheet(
            "QPushButton { background:#0F766E; color:white; font-weight:700; "
            "border-radius:5px; padding:6px 12px; } QPushButton:hover { background:#115E59; }"
        )
        btn_add.clicked.connect(self._on_add_transfer)
        al.addWidget(btn_add)
        root.addWidget(add_box)

        # Filter bar
        flt_row = QHBoxLayout()
        flt_row.addWidget(QLabel("تصفية الجهة:"))
        self.cmb_filter = QComboBox()
        self.cmb_filter.addItem("الكل (جيجل كنيوة + بوشرقة)", None)
        self.cmb_filter.addItem("📍 محل جيجل كنيوة", SOURCE_JIJEL_CASINO)
        self.cmb_filter.addItem("🏭 مخزن بوشرقة", SOURCE_ETS_KENIOUA)
        self.cmb_filter.currentIndexChanged.connect(self._refresh)
        flt_row.addWidget(self.cmb_filter)

        self.cmb_status_flt = QComboBox()
        self.cmb_status_flt.addItem("المفتوحة فقط (قبل التصفية)", False)
        self.cmb_status_flt.addItem("الكل (شامل المصفّاة)", True)
        self.cmb_status_flt.currentIndexChanged.connect(self._refresh)
        flt_row.addWidget(self.cmb_status_flt)
        flt_row.addStretch()

        btn_ref = QPushButton("🔄 تحديث")
        btn_ref.clicked.connect(self._refresh)
        flt_row.addWidget(btn_ref)
        root.addLayout(flt_row)

        # Table
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels([
            "المرجع", "الجهة", "النوع", "المنتج", "الكمية", "القيمة المرجعية", "رقم البون", "الحالة"
        ])
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        for col in (0, 1, 2, 4, 5, 6, 7):
            hh.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        root.addWidget(self.table, 1)

        # Footer action bar
        bot = QHBoxLayout()
        btn_voucher = QPushButton("📄 طباعة وصل (استلام / خروج — نسختين)")
        btn_voucher.setCursor(Qt.PointingHandCursor)
        btn_voucher.setStyleSheet(
            "QPushButton { background:#B45309; color:white; font-weight:700; "
            "border-radius:6px; padding:8px 14px; } QPushButton:hover { background:#92400E; }"
        )
        btn_voucher.clicked.connect(self._on_print_voucher)
        bot.addWidget(btn_voucher)

        btn_pdf = QPushButton("🖨️ طباعة كشف تصفية A4")
        btn_pdf.setCursor(Qt.PointingHandCursor)
        btn_pdf.setStyleSheet(
            "QPushButton { background:#1D4ED8; color:white; font-weight:700; "
            "border-radius:6px; padding:8px 16px; } QPushButton:hover { background:#1E40AF; }"
        )
        btn_pdf.clicked.connect(self._on_print_pdf)
        bot.addWidget(btn_pdf)

        btn_settle = QPushButton("✅ تمت التصفية مع ETS Kenioua")
        btn_settle.setCursor(Qt.PointingHandCursor)
        btn_settle.setStyleSheet(
            "QPushButton { background:#0F766E; color:white; font-weight:700; "
            "border-radius:6px; padding:8px 16px; } QPushButton:hover { background:#115E59; }"
        )
        btn_settle.clicked.connect(self._on_settle)
        bot.addWidget(btn_settle)

        bot.addStretch()
        btn_close = QPushButton("إغلاق")
        btn_close.clicked.connect(self.accept)
        bot.addWidget(btn_close)
        root.addLayout(bot)

    @staticmethod
    def _make_kpi_label(title: str, value: str, fg: str, bg: str) -> QLabel:
        lbl = QLabel(f"<div style='font-size:11px; color:{fg};'>{title}</div>"
                     f"<div style='font-size:14px; font-weight:800; color:{fg};'>{value}</div>")
        lbl.setAlignment(Qt.AlignCenter)
        lbl.setStyleSheet(
            f"QLabel {{ background:{bg}; border:1px solid {fg}; border-radius:6px; padding:6px; }}"
        )
        return lbl

    def _refresh(self) -> None:
        branch = self.cmb_filter.currentData()
        inc_settled = bool(self.cmb_status_flt.currentData())
        summary = self.mgr.get_open_settlement_summary(partner_branch=branch)
        rows = self.mgr.list_transfers(include_settled=inc_settled, partner_branch=branch)
        self._current_rows = rows

        self.lbl_kpi_in.setText(
            f"<div style='font-size:11px; color:#0F766E;'>⬅️ المستلم (دخول)</div>"
            f"<div style='font-size:14px; font-weight:800; color:#0F766E;'>"
            f"{summary['in_qty']} قطعة | {summary['in_value']:,.0f} DA</div>"
        )
        self.lbl_kpi_out.setText(
            f"<div style='font-size:11px; color:#B45309;'>➡️ المُرسل (خروج)</div>"
            f"<div style='font-size:14px; font-weight:800; color:#B45309;'>"
            f"{summary['out_qty']} قطعة | {summary['out_value']:,.0f} DA</div>"
        )
        net = float(summary["net_value"])
        net_txt = f"{net:,.0f} DA" if net == 0 else (f"علينا {net:,.0f} DA" if net > 0 else f"لنا {abs(net):,.0f} DA")
        self.lbl_kpi_net.setText(
            f"<div style='font-size:11px; color:#1E3A8A;'>⚖️ الصافي لـ ETS Kenioua</div>"
            f"<div style='font-size:14px; font-weight:800; color:#1E3A8A;'>{net_txt}</div>"
        )

        self.table.setRowCount(0)
        st_labels = {
            "PENDING": ("⏳ معلّق", "#FEF3C7", "#92400E"),
            "PICKED_UP": ("📦 تم الاستلام", "#DBEAFE", "#1E40AF"),
            "SETTLED": ("✅ مصفّى", "#DCFCE7", "#166534"),
        }
        for r in rows:
            ri = self.table.rowCount()
            self.table.insertRow(ri)
            dir_lbl = "⬅️ دخول" if r.get("Direction") == "IN" else "➡️ خروج"
            st_lbl, st_bg, st_fg = st_labels.get(str(r.get("Status") or ""), (str(r.get("Status") or ""), "#F1F5F9", "#334155"))
            vals = [
                str(r.get("Transfer_Ref") or ""),
                source_short_label(r.get("Partner_Branch")),
                dir_lbl,
                str(r.get("Product_Name") or ""),
                str(int(r.get("Quantity") or 0)),
                f"{float(r.get('Total_Cost_Ref') or 0):,.2f} DA",
                str(r.get("Order_Number") or "تحويل يدوي"),
                st_lbl,
            ]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                it.setTextAlignment(Qt.AlignCenter if c != 3 else (Qt.AlignRight | Qt.AlignVCenter))
                if c == 7:
                    it.setBackground(QColor(st_bg))
                    it.setForeground(QColor(st_fg))
                    it.setFont(QFont("Segoe UI", 9, QFont.Bold))
                self.table.setItem(ri, c, it)

    def _on_add_transfer(self) -> None:
        pid = self.cmb_prod.currentData()
        if not pid:
            QMessageBox.warning(self, "تنبيه", "يرجى اختيار المنتج من القائمة.")
            return
        direction = str(self.cmb_dir.currentData() or "IN").upper()
        branch = str(self.cmb_branch.currentData())
        qty = int(self.spn_qty.value())
        note = self.txt_note.text().strip()

        # Mandatory Admin approval for any OUT transfer leaving the store with 0 DA cash!
        if direction == "OUT":
            from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal
            prod_label = self.cmb_prod.currentText().strip()
            branch_label = self.cmb_branch.currentText().strip()
            auth_dlg = AdminAuthModal(
                client_name=f"خروج إلى {branch_label}: {prod_label} (×{qty})",
                requested_amount=0.0,
                data_manager=self.data_manager,
                parent=self,
                window_title="موافقة الأدمن — خروج سلعة بدون دفع (0 دج)",
                header_title="إخراج سلعة بدون دراهم يتطلب مصادقة الأدمن",
                amount_label="القيمة النقدية المستلمة (تحويل داخلي)",
                confirm_text="موافقة وإخراج السلعة",
            )
            if auth_dlg.exec() != QDialog.Accepted:
                return
            admin_info = getattr(auth_dlg, "authorized_admin", None) or {}
            admin_name = str(admin_info.get("Username") or admin_info.get("Full_Name") or "Admin")
            note = f"{note} | [موافقة الأدمن: {admin_name}]".strip(" |")

        ok, msg, _ = self.mgr.create_manual_transfer(
            partner_branch=branch,
            direction=direction,
            product_id=int(pid),
            quantity=qty,
            notes=note,
            user_id=self.user_id,
        )
        if ok:
            self.txt_note.clear()
            self.spn_qty.setValue(1)
            self._refresh()
        else:
            QMessageBox.warning(self, "خطأ", msg)

    def _on_print_voucher(self) -> None:
        sel_row = self.table.currentRow()
        if sel_row < 0 or sel_row >= len(self._current_rows):
            if len(self._current_rows) == 1:
                sel_row = 0
            else:
                QMessageBox.information(
                    self,
                    "اختيار التحويل",
                    "يرجى الضغط على السطر المطلوب في الجدول أولاً، ثم اضغط « طباعة وصل ».",
                )
                return
        row = self._current_rows[sel_row]
        prefix = "bon_recup_" if str(row.get("Direction") or "IN").upper() == "IN" else "bon_sortie_"
        fd, path = tempfile.mkstemp(prefix=prefix, suffix=".pdf")
        os.close(fd)
        try:
            self.mgr.export_transfer_voucher_pdf(path, row)
            os.startfile(path)
        except Exception as exc:
            QMessageBox.warning(self, "طباعة الوصل", f"تم إنشاء الملف لكن تعذّر الفتح: {exc}\n{path}")

    def _on_print_pdf(self) -> None:
        branch = self.cmb_filter.currentData()
        summary = self.mgr.get_open_settlement_summary(partner_branch=branch)
        fd, path = tempfile.mkstemp(prefix="ets_kenioua_settlement_", suffix=".pdf")
        os.close(fd)
        try:
            self.mgr.export_settlement_pdf(path, summary)
            os.startfile(path)
        except Exception as exc:
            QMessageBox.warning(self, "طباعة الكشف", f"تم إنشاء الملف لكن تعذّر الفتح: {exc}\n{path}")

    def _on_settle(self) -> None:
        branch = self.cmb_filter.currentData()
        summary = self.mgr.get_open_settlement_summary(partner_branch=branch)
        open_ids = [int(r["Transfer_ID"]) for r in summary["rows"] if r.get("Status") in ("PENDING", "PICKED_UP")]
        if not open_ids:
            QMessageBox.information(self, "تصفية", "لا توجد تحويلات مفتوحة للتصفية حالياً.")
            return
        ans = QMessageBox.question(
            self,
            "تأكيد التصفية مع ETS Kenioua",
            f"سيتم إغلاق {len(open_ids)} تحويل مفتوح وتسجيلها كمصفّاة مع المخزن الرئيسي ETS Kenioua.\nهل تريد المتابعة؟",
        )
        if ans == QMessageBox.Yes:
            ok, n = self.mgr.settle_transfers(open_ids, user_id=self.user_id)
            if ok:
                QMessageBox.information(self, "تم", f"تمت تصفية {n} تحويل بنجاح.")
                self._refresh()
