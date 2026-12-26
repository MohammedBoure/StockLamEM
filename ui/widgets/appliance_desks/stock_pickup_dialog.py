# ui/widgets/appliance_desks/stock_pickup_dialog.py
"""
Dialog for managing non-sale internal stock replenishment pickup tasks
from:
  - محل جيجل كنيوة (JIJEL_CASINO) -> auto-supplier: Magasin Jijel
  - مخزن بوشرقة (ETS_KENIOUA)    -> auto-supplier: ETS Kenioua

Confirming arrival automatically adds the stock into Taher's Inventory_Batches
and logs a Reception_Log entry under the corresponding supplier.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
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

from database.stock_pickup_manager import (
    cancel_stock_pickup_task,
    create_stock_pickup_task,
    list_catalog_products,
    list_pending_stock_pickups,
    receive_stock_pickup_to_inventory,
)


class StockPickupDialog(QDialog):
    def __init__(self, parent: Optional[QWidget] = None, data_manager: Any = None, user_id: Optional[int] = None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.db = getattr(data_manager, "db", None)
        self.user_id = user_id
        self.setObjectName("StockPickupDialog")
        self.setWindowTitle("📦 مهام سحب المخزون (تزويد غير مبيع)")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.resize(980, 620)
        self.setStyleSheet(
            "QDialog#StockPickupDialog { background:#F1F5F9; }"
            "QLabel { color:#0F172A; }"
            "QComboBox, QLineEdit, QSpinBox { min-height:34px; border:1.5px solid #CBD5E1; "
            "border-radius:7px; padding:0 8px; background:#FFFFFF; color:#0F172A; font-size:12.5px; }"
            "QTableWidget { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:8px; "
            "gridline-color:#E2E8F0; font-size:12px; }"
            "QHeaderView::section { background:#F8FAFC; color:#334155; font-weight:800; "
            "font-size:11.5px; padding:6px; border:none; border-bottom:1.5px solid #CBD5E1; }"
        )
        self._products: List[Dict[str, Any]] = []
        self._init_ui()
        self._load_products()
        self._reload_table()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # Header explanation
        hdr = QFrame()
        hdr.setStyleSheet(
            "QFrame { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:10px; }"
        )
        h_lay = QVBoxLayout(hdr)
        h_lay.setContentsMargins(12, 8, 12, 8)
        h_lay.setSpacing(2)
        t = QLabel("📦 مهام سحب سلعة للمخزون (بدون بيع — تستغل نفس الجولة لتوفير الترانسبور)")
        t.setStyleSheet("font-size:14px; font-weight:900; color:#0F766E; border:none;")
        sub = QLabel(
            "• من محل جيجل كنيوة ← يُسجّل تلقائياً تحت المورّد: Magasin Jijel (ويدخل في مقاصة جيجل).\n"
            "• من مخزن بوشرقة ← يُسجّل تلقائياً تحت المورّد: ETS Kenioua ويُضاف فوراً لستوك الطاهير عند تأكيد الاستلام."
        )
        sub.setStyleSheet("font-size:11.5px; color:#475569; border:none;")
        h_lay.addWidget(t)
        h_lay.addWidget(sub)
        root.addWidget(hdr)

        # Add task form
        form_card = QFrame()
        form_card.setStyleSheet(
            "QFrame { background:#FFFFFF; border:1.5px solid #99F6E4; border-radius:10px; }"
        )
        f_lay = QVBoxLayout(form_card)
        f_lay.setContentsMargins(12, 10, 12, 10)
        f_lay.setSpacing(8)

        row1 = QHBoxLayout()
        row1.setSpacing(8)

        self.cmb_branch = QComboBox()
        self.cmb_branch.addItem("📍 محل جيجل كنيوة  (← Magasin Jijel)", "JIJEL_CASINO")
        self.cmb_branch.addItem("🏭 مخزن بوشرقة  (← ETS Kenioua)", "ETS_KENIOUA")
        self.cmb_branch.setMinimumWidth(250)
        row1.addWidget(QLabel("المصدر:"))
        row1.addWidget(self.cmb_branch)

        self.cmb_product = QComboBox()
        self.cmb_product.setEditable(True)
        self.cmb_product.setInsertPolicy(QComboBox.NoInsert)
        self.cmb_product.setMinimumWidth(320)
        row1.addWidget(QLabel("المنتج:"))
        row1.addWidget(self.cmb_product, 1)

        self.spn_qty = QSpinBox()
        self.spn_qty.setRange(1, 999)
        self.spn_qty.setValue(1)
        self.spn_qty.setMinimumWidth(75)
        row1.addWidget(QLabel("الكمية:"))
        row1.addWidget(self.spn_qty)

        f_lay.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.txt_notes = QLineEdit()
        self.txt_notes.setPlaceholderText("ملاحظة اختيارية للسائق (مثلاً: اللون أبيض، كرتونة مختومة...)")
        row2.addWidget(QLabel("ملاحظة:"))
        row2.addWidget(self.txt_notes, 1)

        btn_add = QPushButton("➕ إضافة مهمة سحب للمخزون")
        btn_add.setCursor(Qt.PointingHandCursor)
        btn_add.setFixedHeight(36)
        btn_add.setStyleSheet(
            "QPushButton { background:#0E7471; color:#FFFFFF; border:none; border-radius:7px; "
            "padding:0 16px; font-size:12.5px; font-weight:800; }"
            "QPushButton:hover { background:#0A5C59; }"
        )
        btn_add.clicked.connect(self._on_add_task)
        row2.addWidget(btn_add)
        f_lay.addLayout(row2)
        root.addWidget(form_card)

        # Table of pending / recent tasks
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels([
            "المرجع", "المصدر", "المنتج", "الكمية", "المورّد التلقائي", "الحالة", "إجراءات"
        ])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        root.addWidget(self.table, 1)

        # Footer
        bot = QHBoxLayout()
        self.lbl_count = QLabel("")
        self.lbl_count.setStyleSheet("font-size:12px; font-weight:700; color:#475569;")
        bot.addWidget(self.lbl_count)
        bot.addStretch()

        self.btn_print_voucher = QPushButton("🖨️ طباعة وصل سحب (نسختان PDF)")
        self.btn_print_voucher.setCursor(Qt.PointingHandCursor)
        self.btn_print_voucher.setFixedHeight(34)
        self.btn_print_voucher.setStyleSheet(
            "QPushButton { background:#EFF6FF; color:#1D4ED8; border:1.5px solid #93C5FD; "
            "border-radius:7px; padding:0 14px; font-size:12px; font-weight:800; }"
            "QPushButton:hover { background:#DBEAFE; }"
        )
        self.btn_print_voucher.clicked.connect(self._on_print_voucher_pdf)
        bot.addWidget(self.btn_print_voucher)

        self.btn_receive_all = QPushButton("✅ استلام الكل ← ستوك")
        self.btn_receive_all.setCursor(Qt.PointingHandCursor)
        self.btn_receive_all.setFixedHeight(34)
        self.btn_receive_all.setStyleSheet(
            "QPushButton { background:#15803D; color:#FFFFFF; border:none; "
            "border-radius:7px; padding:0 14px; font-size:12px; font-weight:800; }"
            "QPushButton:hover { background:#166534; }"
        )
        self.btn_receive_all.clicked.connect(self._on_receive_all)
        bot.addWidget(self.btn_receive_all)

        btn_close = QPushButton("إغلاق")
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.setFixedHeight(34)
        btn_close.setStyleSheet(
            "QPushButton { background:#FFFFFF; color:#334155; border:1px solid #CBD5E1; "
            "border-radius:7px; padding:0 18px; font-weight:700; }"
        )
        btn_close.clicked.connect(self.accept)
        bot.addWidget(btn_close)
        root.addLayout(bot)

    def _load_products(self) -> None:
        self._products = list_catalog_products(db=self.db)
        self.cmb_product.clear()
        for p in self._products:
            name = str(p.get("Product_Name") or "")
            ref = str(p.get("Manuf_Cat_No") or p.get("Barcode") or "").strip()
            disp = f"{name}  [{ref}]" if ref else name
            self.cmb_product.addItem(disp, int(p["Product_ID"]))
        completer = self.cmb_product.completer()
        if completer:
            completer.setCaseSensitivity(Qt.CaseInsensitive)
            completer.setFilterMode(Qt.MatchContains)

    def _reload_table(self) -> None:
        rows = list_pending_stock_pickups(include_recent_settled=True, db=self.db)
        self.table.setRowCount(len(rows))
        pending_cnt = 0
        for r_idx, row in enumerate(rows):
            st = str(row.get("Status") or "PENDING").upper()
            if st in ("PENDING", "PICKED_UP"):
                pending_cnt += 1
            self.table.setItem(r_idx, 0, QTableWidgetItem(str(row.get("Transfer_Ref") or "")))
            it_src = QTableWidgetItem(str(row.get("Branch_Label") or ""))
            it_src.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(r_idx, 1, it_src)
            pname = str(row.get("Product_Name") or "")
            if row.get("Notes"):
                pname += f"  ({row['Notes']})"
            self.table.setItem(r_idx, 2, QTableWidgetItem(pname))
            it_q = QTableWidgetItem(str(row.get("Quantity") or 0))
            it_q.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(r_idx, 3, it_q)
            it_sup = QTableWidgetItem(str(row.get("Supplier_Name") or ""))
            it_sup.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(r_idx, 4, it_sup)

            if st == "SETTLED":
                it_st = QTableWidgetItem("✅ أُضيف للستوك")
                it_st.setForeground(Qt.darkGreen)
            else:
                it_st = QTableWidgetItem("⏳ في انتظار السحب")
            it_st.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(r_idx, 5, it_st)

            act_w = QWidget()
            act_lay = QHBoxLayout(act_w)
            act_lay.setContentsMargins(4, 2, 4, 2)
            act_lay.setSpacing(5)
            tid = int(row["Transfer_ID"])
            if st in ("PENDING", "PICKED_UP"):
                btn_recv = QPushButton("✅ استلام ← ستوك")
                btn_recv.setCursor(Qt.PointingHandCursor)
                btn_recv.setStyleSheet(
                    "QPushButton { background:#15803D; color:#FFFFFF; border:none; "
                    "border-radius:5px; padding:4px 8px; font-size:11px; font-weight:800; }"
                    "QPushButton:hover { background:#166534; }"
                )
                btn_recv.clicked.connect(lambda _=False, x=tid: self._on_receive_task(x))
                act_lay.addWidget(btn_recv)

                btn_del = QPushButton("✖")
                btn_del.setToolTip("إلغاء المهمة")
                btn_del.setCursor(Qt.PointingHandCursor)
                btn_del.setStyleSheet(
                    "QPushButton { background:#FEE2E2; color:#B91C1C; border:1px solid #FCA5A5; "
                    "border-radius:5px; padding:4px 8px; font-size:11px; font-weight:800; }"
                )
                btn_del.clicked.connect(lambda _=False, x=tid: self._on_cancel_task(x))
                act_lay.addWidget(btn_del)
            else:
                lbl_done = QLabel("مكتملة")
                lbl_done.setStyleSheet("color:#64748B; font-size:11px; font-weight:700;")
                act_lay.addWidget(lbl_done)
            self.table.setCellWidget(r_idx, 6, act_w)

        self.lbl_count.setText(f"المهام المعلّقة حالياً: {pending_cnt}")

    def _on_add_task(self) -> None:
        branch = str(self.cmb_branch.currentData() or "JIJEL_CASINO")
        pid = self.cmb_product.currentData()
        if not pid:
            QMessageBox.warning(self, "تنبيه", "يرجى اختيار منتج من القائمة.")
            return
        qty = int(self.spn_qty.value())
        notes = self.txt_notes.text().strip()
        try:
            res = create_stock_pickup_task(
                partner_branch=branch,
                product_id=int(pid),
                quantity=qty,
                notes=notes,
                created_by=self.user_id,
                db=self.db,
            )
            self.txt_notes.clear()
            self.spn_qty.setValue(1)
            self._reload_table()
            QMessageBox.information(
                self,
                "تمت إضافة مهمة السحب",
                f"✅ المرجع: {res['Transfer_Ref']}\n"
                f"المنتج: {res['Product_Name']} ×{res['Quantity']}\n"
                f"يمكنك الآن إرفاقها مع أي جولة في تنظيم الجولات، وبعد وصولها اضغط «استلام ← ستوك».",
            )
        except Exception as exc:
            QMessageBox.warning(self, "خطأ", str(exc))

    def _on_receive_task(self, transfer_id: int) -> None:
        ans = QMessageBox.question(
            self,
            "تأكيد الاستلام وإضافة للستوك",
            "هل وصلت السلعة فعلياً إلى محل الطاهير؟\n"
            "سيتم إضافتها تلقائياً في المخزون (Inventory) وتسجيلها تحت المورّد المطابق (Magasin Jijel أو ETS Kenioua).",
        )
        if ans != QMessageBox.Yes:
            return
        try:
            res = receive_stock_pickup_to_inventory(
                transfer_id=transfer_id,
                received_by=self.user_id,
                db=self.db,
            )
            self._reload_table()
            QMessageBox.information(
                self,
                "تم الإضافة للمخزون",
                f"✅ تمت إضافة {res['product_name']} ×{res['quantity']} إلى مخزون الطاهير بنجاح!\n"
                f"• المورّد المسجّل: {res['supplier_name']}\n"
                f"• رقم الوصول (BL): {res['transfer_ref']} (BR #{res['br_id']})",
            )
        except Exception as exc:
            QMessageBox.warning(self, "خطأ في الاستلام", str(exc))

    def _on_cancel_task(self, transfer_id: int) -> None:
        ans = QMessageBox.question(self, "إلغاء المهمة", "هل تريد إلغاء مهمة السحب هذه؟")
        if ans != QMessageBox.Yes:
            return
        cancel_stock_pickup_task(transfer_id, db=self.db)
        self._reload_table()

    def _on_receive_all(self) -> None:
        pending = list_pending_stock_pickups(include_recent_settled=False, db=self.db)
        if not pending:
            QMessageBox.information(self, "تنبيه", "لا توجد مهام سحب معلّقة للاستلام حالياً.")
            return
        ans = QMessageBox.question(
            self,
            "تأكيد استلام جميع المهام المعلّقة",
            f"سيتم تأكيد وصول {len(pending)} مهمة سحب إلى محل الطاهير وإضافتها جميعاً في المخزون تلقائياً "
            "تحت المورّد المطابق (Magasin Jijel / ETS Kenioua).\n\nهل وصلت جميع القطع؟",
        )
        if ans != QMessageBox.Yes:
            return
        ok_cnt = 0
        errors = []
        for row in pending:
            try:
                receive_stock_pickup_to_inventory(
                    transfer_id=int(row["Transfer_ID"]),
                    received_by=self.user_id,
                    db=self.db,
                )
                ok_cnt += 1
            except Exception as exc:
                errors.append(f"{row.get('Transfer_Ref')}: {exc}")
        self._reload_table()
        msg = f"✅ تمت إضافة {ok_cnt} مهمة إلى مخزون الطاهير بنجاح."
        if errors:
            msg += "\n\nأخطاء:\n" + "\n".join(errors)
        QMessageBox.information(self, "نتيجة الاستلام الجماعي", msg)

    def _on_print_voucher_pdf(self) -> None:
        """Export a 2-copy cut-ready A4 RTL Pickup Voucher (zero prices) grouped by source."""
        import os
        from datetime import datetime
        from html import escape
        from PySide6.QtCore import QMarginsF, QUrl
        from PySide6.QtGui import QDesktopServices, QPageLayout, QPageSize, QTextDocument
        from PySide6.QtPrintSupport import QPrinter
        from PySide6.QtWidgets import QFileDialog

        pending = list_pending_stock_pickups(include_recent_settled=False, db=self.db)
        if not pending:
            QMessageBox.information(self, "تنبيه", "لا توجد مهام سحب معلّقة للطباعة حالياً.")
            return

        default_name = f"Bon_Retrait_Stock_{datetime.now().strftime('%Y%m%d_%H%M')}.pdf"
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            "حفظ وصل سحب المخزون (PDF)",
            os.path.join(os.path.expanduser("~"), "Desktop", default_name),
            "PDF Files (*.pdf)",
        )
        if not out_path:
            return

        groups: Dict[str, List[Dict[str, Any]]] = {}
        for r in pending:
            groups.setdefault(str(r.get("Partner_Branch") or "ETS_KENIOUA").upper(), []).append(r)

        dt_str = datetime.now().strftime("%Y-%m-%d %H:%M")
        pages_html: List[str] = []

        for branch, items in groups.items():
            is_jijel = branch == "JIJEL_CASINO"
            accent = "#B45309" if is_jijel else "#1D4ED8"
            soft_bg = "#FEF3C7" if is_jijel else "#DBEAFE"
            src_title = "محل جيجل كنيوة — Magasin Jijel" if is_jijel else "مخزن بوشرقة — ETS Kenioua"
            src_addr = escape(str(items[0].get("Branch_Address") or ""))

            rows_html = []
            for idx, it in enumerate(items, 1):
                tref = escape(str(it.get("Transfer_Ref") or ""))
                pname = escape(str(it.get("Product_Name") or ""))
                ref_c = escape(str(it.get("Manuf_Cat_No") or it.get("Barcode") or "—"))
                qty = int(it.get("Quantity") or 0)
                note = escape(str(it.get("Notes") or ""))
                prod_cell = f"<b>{pname}</b>" + (f"<br/><span style='color:#475569;font-size:8pt;'>{note}</span>" if note else "")
                rows_html.append(
                    f"<tr>"
                    f"<td style='border:1px solid #94A3B8; padding:5px; text-align:center;'>{idx}</td>"
                    f"<td style='border:1px solid #94A3B8; padding:5px; text-align:center; font-size:8pt;'>{tref}</td>"
                    f"<td style='border:1px solid #94A3B8; padding:5px;'>{prod_cell}</td>"
                    f"<td style='border:1px solid #94A3B8; padding:5px; text-align:center; font-size:8pt;'>{ref_c}</td>"
                    f"<td style='border:1px solid #94A3B8; padding:5px; text-align:center; font-weight:bold; font-size:10pt;'>{qty}</td>"
                    f"<td style='border:1px solid #94A3B8; padding:5px; width:85px;'>&nbsp;</td>"
                    f"</tr>"
                )
            tbl_body = "\n".join(rows_html)

            def _half(copy_badge: str) -> str:
                return f"""
                <div style="border:1.8px solid {accent}; border-radius:6px; padding:10px 12px;">
                    <table style="width:100%; border-collapse:collapse;">
                        <tr>
                            <td style="font-size:11pt; font-weight:bold; color:{accent};">
                                وصل سحب مخزون داخلي (ليس بيعاً) — {src_title}
                            </td>
                            <td style="text-align:left;">
                                <span style="background:{soft_bg}; color:{accent}; border:1px solid {accent};
                                      padding:2px 8px; font-size:8.5pt; font-weight:bold;">
                                    {copy_badge}
                                </span>
                            </td>
                        </tr>
                    </table>
                    <p style="margin:4px 0 6px 0; font-size:8.5pt; color:#334155;">
                        <b>المصدر:</b> {src_addr} &nbsp;|&nbsp;
                        <b>الوجهة:</b> محل الطاهير (إضافة للمخزون) &nbsp;|&nbsp;
                        <b>التاريخ:</b> {dt_str} &nbsp;|&nbsp;
                        <b>العدد:</b> {len(items)} سطر
                    </p>
                    <table style="width:100%; border-collapse:collapse; font-size:8.5pt;">
                        <tr style="background:{soft_bg}; color:#0F172A;">
                            <th style="border:1px solid #94A3B8; padding:4px; width:28px;">#</th>
                            <th style="border:1px solid #94A3B8; padding:4px; width:98px;">المرجع</th>
                            <th style="border:1px solid #94A3B8; padding:4px;">المنتج والملاحظات</th>
                            <th style="border:1px solid #94A3B8; padding:4px; width:92px;">الرمز</th>
                            <th style="border:1px solid #94A3B8; padding:4px; width:46px;">الكمية</th>
                            <th style="border:1px solid #94A3B8; padding:4px; width:85px;">تم التسليم</th>
                        </tr>
                        {tbl_body}
                    </table>
                    <table style="width:100%; margin-top:14px; font-size:8.5pt; text-align:center;">
                        <tr>
                            <td style="width:33%;"><b>المُرسِل (محل الطاهير)</b><br/><br/>___________________</td>
                            <td style="width:33%;"><b>أمين المخزن / {escape('جيجل' if is_jijel else 'بوشرقة')}</b><br/><br/>___________________</td>
                            <td style="width:34%;"><b>السائق المعتمد 🛡️</b><br/><br/>___________________</td>
                        </tr>
                    </table>
                </div>
                """

            pages_html.append(
                _half("النسخة 1: تبقى عند المخزن")
                + "<p style='text-align:center; color:#64748B; font-size:8.5pt; margin:14px 0;'>"
                  "✂ ────────────────────────────────────────────────────────── خط القص ✂</p>"
                + _half("النسخة 2: ترجع موقّعة مع السائق إلى محل الطاهير")
            )

        full_html = (
            "<html dir='rtl'><body style='font-family: Cairo, Segoe UI, Arial; color:#0F172A;'>"
            + "<div style='page-break-after: always;'></div>".join(pages_html)
            + "</body></html>"
        )
        printer = QPrinter(QPrinter.HighResolution)
        printer.setOutputFormat(QPrinter.PdfFormat)
        printer.setPageSize(QPageSize(QPageSize.A4))
        printer.setPageMargins(QMarginsF(10, 10, 10, 10), QPageLayout.Millimeter)
        printer.setOutputFileName(out_path)
        doc = QTextDocument()
        doc.setHtml(full_html)
        doc.print_(printer)
        QDesktopServices.openUrl(QUrl.fromLocalFile(out_path))
