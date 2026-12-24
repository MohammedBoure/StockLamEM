# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/branch_transfers_dialog.py
=====================================================
Ultra-clean, calm RTL dialog for managing stock moved between:
  - محل الطاهير (المدخل الغربي — فوق محطة المسافرين)
  - محل جيجل كنيوة (مدخل الكازينو)
  - مخزن بوشرقة (أمام مستشفى مجذوب السعيد — الطاهير)

Organized into 3 simple tabs so IN, OUT, and Settlement never mix:
  1) 📥 سلعة جبتوها (دخول)
  2) 📤 سلعة بعثتوها (خروج — موافقة الأدمن)
  3) ⚖️ الحساب الصافي (تصفية ETS Kenioua)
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
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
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


class _QuickTransferEntryDialog(QDialog):
    """Minimal 4-field entry dialog for either IN (pickup) or OUT (send with Admin approval)."""

    def __init__(
        self,
        direction: str,
        products: List[Dict[str, Any]],
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.direction = "OUT" if str(direction).upper() == "OUT" else "IN"
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.resize(460, 260)

        is_out = self.direction == "OUT"
        self.setWindowTitle(
            "📤 خروج سلعة (يتطلب موافقة الأدمن)" if is_out else "📥 تسجيل سلعة جبتوها للمحل"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(12)

        banner = QLabel(
            "📤 إرسال سلعة بدون دراهم (0 دج) — موافقة الأدمن إجبارية"
            if is_out
            else "📥 استلام سلعة من محل جيجل كنيوة أو مخزن بوشرقة (0 دج)"
        )
        banner.setAlignment(Qt.AlignCenter)
        banner.setStyleSheet(
            f"background:{'#DBEAFE' if is_out else '#FEF3C7'}; "
            f"color:{'#1E40AF' if is_out else '#92400E'}; "
            f"border-radius:6px; padding:8px; font-weight:800; font-size:12px;"
        )
        root.addWidget(banner)

        form = QFormLayout()
        form.setSpacing(10)

        self.cmb_branch = QComboBox()
        self.cmb_branch.addItem("📍 محل جيجل كنيوة (مدخل الكازينو)", SOURCE_JIJEL_CASINO)
        self.cmb_branch.addItem("🏭 مخزن بوشرقة (أمام مستشفى مجذوب السعيد)", SOURCE_ETS_KENIOUA)
        form.addRow("المكان:", self.cmb_branch)

        self.cmb_prod = QComboBox()
        self.cmb_prod.setEditable(True)
        for p in products:
            label = str(p.get("Product_Name") or "")
            ref = str(p.get("Ref") or "").strip()
            self.cmb_prod.addItem(f"{label} ({ref})" if ref else label, int(p["Product_ID"]))
        form.addRow("المنتج:", self.cmb_prod)

        self.spn_qty = QSpinBox()
        self.spn_qty.setRange(1, 500)
        self.spn_qty.setValue(1)
        form.addRow("الكمية:", self.spn_qty)

        self.txt_note = QLineEdit()
        self.txt_note.setPlaceholderText("ملاحظة أو رقم سيريال (اختياري)")
        form.addRow("ملاحظة:", self.txt_note)

        root.addLayout(form)
        root.addStretch(1)

        btns = QHBoxLayout()
        btn_cancel = QPushButton("إلغاء")
        btn_cancel.clicked.connect(self.reject)
        btns.addWidget(btn_cancel)
        btns.addStretch(1)

        btn_ok = QPushButton("📤 متابعة لموافقة الأدمن" if is_out else "📥 حفظ الدخول")
        btn_ok.setCursor(Qt.PointingHandCursor)
        btn_ok.setStyleSheet(
            f"QPushButton {{ background:{'#1D4ED8' if is_out else '#B45309'}; color:white; "
            f"font-weight:800; border-radius:6px; padding:8px 18px; }}"
        )
        btn_ok.clicked.connect(self._submit)
        btns.addWidget(btn_ok)
        root.addLayout(btns)

    def _submit(self) -> None:
        if not self.cmb_prod.currentData():
            QMessageBox.warning(self, "تنبيه", "يرجى اختيار المنتج من القائمة.")
            return
        self.accept()

    def values(self) -> Dict[str, Any]:
        return {
            "partner_branch": str(self.cmb_branch.currentData()),
            "branch_label": self.cmb_branch.currentText().strip(),
            "product_id": int(self.cmb_prod.currentData()),
            "product_label": self.cmb_prod.currentText().strip(),
            "quantity": int(self.spn_qty.value()),
            "notes": self.txt_note.text().strip(),
            "direction": self.direction,
        }


class BranchTransfersDialog(QDialog):
    """Calm, tab-separated internal stock dialog for محل جيجل كنيوة & مخزن بوشرقة."""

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
        self._rows_in: List[Dict[str, Any]] = []
        self._rows_out: List[Dict[str, Any]] = []

        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setWindowTitle("سلع محل جيجل كنيوة / مخزن بوشرقة")
        self.resize(920, 600)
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
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        # Two big, unmistakable action buttons at the top
        top_btns = QHBoxLayout()
        top_btns.setSpacing(12)

        btn_new_in = QPushButton("📥  جبت سلعة للمحل (دخول)")
        btn_new_in.setFixedHeight(44)
        btn_new_in.setCursor(Qt.PointingHandCursor)
        btn_new_in.setStyleSheet(
            "QPushButton { background:#FEF3C7; color:#92400E; border:1.5px solid #F59E0B; "
            "border-radius:8px; font-size:13.5px; font-weight:800; } "
            "QPushButton:hover { background:#FDE68A; }"
        )
        btn_new_in.clicked.connect(lambda: self._open_quick_entry("IN"))
        top_btns.addWidget(btn_new_in, 1)

        btn_new_out = QPushButton("📤  بعثت سلعة (خروج — موافقة الأدمن)")
        btn_new_out.setFixedHeight(44)
        btn_new_out.setCursor(Qt.PointingHandCursor)
        btn_new_out.setStyleSheet(
            "QPushButton { background:#DBEAFE; color:#1E40AF; border:1.5px solid #3B82F6; "
            "border-radius:8px; font-size:13.5px; font-weight:800; } "
            "QPushButton:hover { background:#BFDBFE; }"
        )
        btn_new_out.clicked.connect(lambda: self._open_quick_entry("OUT"))
        top_btns.addWidget(btn_new_out, 1)
        root.addLayout(top_btns)

        # Clean 3-tab view (IN / OUT / Settlement)
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(
            "QTabBar::tab { padding:8px 18px; font-size:12.5px; font-weight:700; }"
        )

        # Tab 1: IN
        t_in = QWidget()
        li = QVBoxLayout(t_in)
        li.setContentsMargins(8, 10, 8, 8)
        self.tbl_in = self._make_table()
        li.addWidget(self.tbl_in, 1)
        li.addLayout(self._make_row_actions(is_in=True))
        self.tabs.addTab(t_in, "📥 سلعة جبتوها (دخول)")

        # Tab 2: OUT
        t_out = QWidget()
        lo = QVBoxLayout(t_out)
        lo.setContentsMargins(8, 10, 8, 8)
        self.tbl_out = self._make_table()
        lo.addWidget(self.tbl_out, 1)
        lo.addLayout(self._make_row_actions(is_in=False))
        self.tabs.addTab(t_out, "📤 سلعة بعثتوها (خروج)")

        # Tab 3: Settlement
        t_set = QWidget()
        ls = QVBoxLayout(t_set)
        ls.setContentsMargins(16, 20, 16, 16)
        ls.setSpacing(14)

        lbl_explain = QLabel(
            "هذا هو دفتر الحساب بينكم وبين المخزن الرئيسي (ETS Kenioua — مخزن بوشرقة) بدون كاش:"
        )
        lbl_explain.setStyleSheet("font-size:13px; color:#334155; font-weight:700;")
        lbl_explain.setAlignment(Qt.AlignCenter)
        ls.addWidget(lbl_explain)

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)
        self.lbl_kpi_in = self._make_kpi("#0F766E", "#CCFBF1")
        self.lbl_kpi_out = self._make_kpi("#B45309", "#FEF3C7")
        self.lbl_kpi_net = self._make_kpi("#1E3A8A", "#DBEAFE")
        kpi_row.addWidget(self.lbl_kpi_in, 1)
        kpi_row.addWidget(self.lbl_kpi_out, 1)
        kpi_row.addWidget(self.lbl_kpi_net, 1)
        ls.addLayout(kpi_row)

        ls.addStretch(1)
        set_btns = QHBoxLayout()
        set_btns.setSpacing(12)
        btn_pdf = QPushButton("🖨️ طباعة كشف الحساب A4")
        btn_pdf.setFixedHeight(42)
        btn_pdf.setCursor(Qt.PointingHandCursor)
        btn_pdf.setStyleSheet(
            "QPushButton { background:#1D4ED8; color:white; font-weight:800; "
            "border-radius:8px; padding:0 20px; font-size:13px; }"
        )
        btn_pdf.clicked.connect(self._on_print_pdf)
        set_btns.addWidget(btn_pdf, 1)

        btn_settle = QPushButton("✅ تمت التصفية — ابدأ حساب جديد")
        btn_settle.setFixedHeight(42)
        btn_settle.setCursor(Qt.PointingHandCursor)
        btn_settle.setStyleSheet(
            "QPushButton { background:#0F766E; color:white; font-weight:800; "
            "border-radius:8px; padding:0 20px; font-size:13px; }"
        )
        btn_settle.clicked.connect(self._on_settle)
        set_btns.addWidget(btn_settle, 1)
        ls.addLayout(set_btns)
        self.tabs.addTab(t_set, "⚖️ الحساب الصافي (التصفية)")

        root.addWidget(self.tabs, 1)

        # Clean bottom close row
        bot = QHBoxLayout()
        btn_ref = QPushButton("🔄 تحديث")
        btn_ref.clicked.connect(self._refresh)
        bot.addWidget(btn_ref)
        bot.addStretch(1)
        btn_close = QPushButton("إغلاق")
        btn_close.setFixedWidth(100)
        btn_close.clicked.connect(self.accept)
        bot.addWidget(btn_close)
        root.addLayout(bot)

    def _make_table(self) -> QTableWidget:
        tbl = QTableWidget(0, 5)
        tbl.setHorizontalHeaderLabels(["المكان", "المنتج", "الكمية", "البون / المرجع", "الحالة"])
        tbl.verticalHeader().setVisible(False)
        tbl.verticalHeader().setDefaultSectionSize(38)
        tbl.setAlternatingRowColors(True)
        tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        tbl.setSelectionBehavior(QTableWidget.SelectRows)
        hh = tbl.horizontalHeader()
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        for c in (0, 2, 3, 4):
            hh.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        return tbl

    def _make_row_actions(self, is_in: bool) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        btn_pr = QPushButton("📄 طباعة وصل السائق (نسختين A4)")
        btn_pr.setFixedHeight(36)
        btn_pr.setCursor(Qt.PointingHandCursor)
        btn_pr.setStyleSheet(
            f"QPushButton {{ background:{'#B45309' if is_in else '#1D4ED8'}; color:white; "
            f"font-weight:700; border-radius:6px; padding:0 16px; }}"
        )
        btn_pr.clicked.connect(lambda: self._on_print_voucher(is_in))
        row.addWidget(btn_pr)

        btn_cancel = QPushButton("🗑️ إلغاء السطر")
        btn_cancel.setFixedHeight(36)
        btn_cancel.setCursor(Qt.PointingHandCursor)
        btn_cancel.setStyleSheet(
            "QPushButton { background:#FEF2F2; color:#B91C1C; border:1px solid #FCA5A5; "
            "font-weight:700; border-radius:6px; padding:0 14px; }"
        )
        btn_cancel.clicked.connect(lambda: self._on_cancel_row(is_in))
        row.addWidget(btn_cancel)
        row.addStretch(1)
        return row

    @staticmethod
    def _make_kpi(fg: str, bg: str) -> QLabel:
        lbl = QLabel("")
        lbl.setAlignment(Qt.AlignCenter)
        lbl.setStyleSheet(
            f"QLabel {{ background:{bg}; border:1.5px solid {fg}; border-radius:10px; padding:16px; }}"
        )
        return lbl

    def _fill_table(self, tbl: QTableWidget, rows: List[Dict[str, Any]]) -> None:
        st_map = {
            "PENDING": ("⏳ في انتظار السائق", "#FEF3C7", "#92400E"),
            "PICKED_UP": ("✅ تم التسجيل", "#DBEAFE", "#1E40AF"),
            "SETTLED": ("✔️ مصفّى", "#DCFCE7", "#166534"),
        }
        tbl.setRowCount(0)
        for r in rows:
            ri = tbl.rowCount()
            tbl.insertRow(ri)
            st_lbl, st_bg, st_fg = st_map.get(str(r.get("Status") or ""), (str(r.get("Status") or ""), "#F1F5F9", "#334155"))
            ref_txt = str(r.get("Order_Number") or r.get("Transfer_Ref") or "")
            vals = [
                source_short_label(r.get("Partner_Branch")),
                str(r.get("Product_Name") or ""),
                str(int(r.get("Quantity") or 0)),
                ref_txt,
                st_lbl,
            ]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                it.setTextAlignment(Qt.AlignCenter if c != 1 else (Qt.AlignRight | Qt.AlignVCenter))
                if c == 4:
                    it.setBackground(QColor(st_bg))
                    it.setForeground(QColor(st_fg))
                    it.setFont(QFont("Segoe UI", 9, QFont.Bold))
                tbl.setItem(ri, c, it)

    def _refresh(self) -> None:
        open_rows = self.mgr.list_transfers(include_settled=False)
        self._rows_in = [r for r in open_rows if r.get("Direction") == "IN"]
        self._rows_out = [r for r in open_rows if r.get("Direction") == "OUT"]

        self._fill_table(self.tbl_in, self._rows_in)
        self._fill_table(self.tbl_out, self._rows_out)
        self.tabs.setTabText(0, f"📥 سلعة جبتوها ({len(self._rows_in)})")
        self.tabs.setTabText(1, f"📤 سلعة بعثتوها ({len(self._rows_out)})")

        summary = self.mgr.get_open_settlement_summary()
        self.lbl_kpi_in.setText(
            f"<div style='font-size:12px; color:#0F766E;'>📥 جبتوها (دخول)</div>"
            f"<div style='font-size:20px; font-weight:800; color:#0F766E; margin-top:4px;'>{summary['in_qty']} قطعة</div>"
            f"<div style='font-size:12px; color:#0F766E;'>{summary['in_value']:,.0f} DA</div>"
        )
        self.lbl_kpi_out.setText(
            f"<div style='font-size:12px; color:#B45309;'>📤 بعثتوها (خروج)</div>"
            f"<div style='font-size:20px; font-weight:800; color:#B45309; margin-top:4px;'>{summary['out_qty']} قطعة</div>"
            f"<div style='font-size:12px; color:#B45309;'>{summary['out_value']:,.0f} DA</div>"
        )
        net = float(summary["net_value"])
        net_txt = "متوازن (0 DA)" if net == 0 else (f"علينا {net:,.0f} DA" if net > 0 else f"لنا {abs(net):,.0f} DA")
        self.lbl_kpi_net.setText(
            f"<div style='font-size:12px; color:#1E3A8A;'>⚖️ الصافي لـ ETS Kenioua</div>"
            f"<div style='font-size:20px; font-weight:800; color:#1E3A8A; margin-top:4px;'>{net_txt}</div>"
            f"<div style='font-size:11px; color:#475569;'>بدون كاش (0 DA في لاكاس)</div>"
        )

    def _open_quick_entry(self, direction: str) -> None:
        dlg = _QuickTransferEntryDialog(direction, self._products, parent=self)
        if dlg.exec() != QDialog.Accepted:
            return
        v = dlg.values()
        note = v["notes"]

        if direction == "OUT":
            from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal
            auth_dlg = AdminAuthModal(
                client_name=f"خروج إلى {v['branch_label']}: {v['product_label']} (×{v['quantity']})",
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
            partner_branch=v["partner_branch"],
            direction=direction,
            product_id=v["product_id"],
            quantity=v["quantity"],
            notes=note,
            user_id=self.user_id,
        )
        if ok:
            self._refresh()
            self.tabs.setCurrentIndex(0 if direction == "IN" else 1)
        else:
            QMessageBox.warning(self, "خطأ", msg)

    def _selected_row(self, is_in: bool) -> Optional[Dict[str, Any]]:
        tbl = self.tbl_in if is_in else self.tbl_out
        rows = self._rows_in if is_in else self._rows_out
        idx = tbl.currentRow()
        if idx < 0 or idx >= len(rows):
            if len(rows) == 1:
                return rows[0]
            QMessageBox.information(self, "تنبيه", "اضغط على السطر المطلوب في الجدول أولاً.")
            return None
        return rows[idx]

    def _on_print_voucher(self, is_in: bool) -> None:
        row = self._selected_row(is_in)
        if not row:
            return
        prefix = "bon_recup_" if is_in else "bon_sortie_"
        fd, path = tempfile.mkstemp(prefix=prefix, suffix=".pdf")
        os.close(fd)
        try:
            self.mgr.export_transfer_voucher_pdf(path, row)
            os.startfile(path)
        except Exception as exc:
            QMessageBox.warning(self, "طباعة الوصل", f"تعذّر فتح الملف: {exc}\n{path}")

    def _on_cancel_row(self, is_in: bool) -> None:
        row = self._selected_row(is_in)
        if not row:
            return
        ans = QMessageBox.question(
            self,
            "تأكيد الإلغاء",
            f"هل تريد إلغاء السطر:\n{row.get('Product_Name')} (×{row.get('Quantity')}) — {source_short_label(row.get('Partner_Branch'))} ؟",
        )
        if ans == QMessageBox.Yes:
            ok, msg = self.mgr.cancel_transfer(int(row["Transfer_ID"]))
            if ok:
                self._refresh()
            else:
                QMessageBox.warning(self, "إلغاء", msg)

    def _on_print_pdf(self) -> None:
        summary = self.mgr.get_open_settlement_summary()
        fd, path = tempfile.mkstemp(prefix="ets_kenioua_settlement_", suffix=".pdf")
        os.close(fd)
        try:
            self.mgr.export_settlement_pdf(path, summary)
            os.startfile(path)
        except Exception as exc:
            QMessageBox.warning(self, "طباعة الكشف", f"تعذّر الفتح: {exc}\n{path}")

    def _on_settle(self) -> None:
        summary = self.mgr.get_open_settlement_summary()
        open_ids = [int(r["Transfer_ID"]) for r in summary["rows"] if r.get("Status") in ("PENDING", "PICKED_UP")]
        if not open_ids:
            QMessageBox.information(self, "تصفية", "لا توجد سلع مفتوحة للتصفية حالياً.")
            return
        ans = QMessageBox.question(
            self,
            "تأكيد التصفية مع ETS Kenioua",
            f"سيتم إغلاق {len(open_ids)} سطر مفتوح وبدء حساب جديد.\nهل تريد المتابعة؟",
        )
        if ans == QMessageBox.Yes:
            ok, n = self.mgr.settle_transfers(open_ids, user_id=self.user_id)
            if ok:
                QMessageBox.information(self, "تم", f"تمت تصفية {n} سطر بنجاح.")
                self._refresh()
