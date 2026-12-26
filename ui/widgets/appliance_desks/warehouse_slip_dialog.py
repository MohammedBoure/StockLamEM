# ui/widgets/appliance_desks/warehouse_slip_dialog.py
"""
Simple, lightweight dialog for informal Warehouse Pickup Slips (وصل شكلي لجلب السلعة من المخزن).
- Does NOT touch Inventory_Batches, Reception_Log, or sales orders.
- Only APPROVED drivers (🛡️ معتمد in Données de Base -> Transporteurs) can be selected for ETS Kenioua.
- Goods are entered into Stock normally when they actually arrive.
"""

from __future__ import annotations

import os
from datetime import datetime
from html import escape
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QMarginsF, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPageLayout, QPageSize, QTextDocument
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import (
    QComboBox,
    QCompleter,
    QDialog,
    QFileDialog,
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

from database.warehouse_slip_manager import (
    SOURCES,
    create_slip,
    ensure_warehouse_slip_schema,
    list_approved_drivers,
    list_product_names,
    list_slips,
    update_slip_status,
)


class WarehouseSlipDialog(QDialog):
    """Create, print, and track informal pickup slips (zero automatic stock mutation)."""

    def __init__(self, parent: Optional[QWidget] = None, data_manager: Any = None, user_id: Optional[int] = None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.db = getattr(data_manager, "db", None)
        self.user_id = user_id
        self._draft_items: List[Dict[str, Any]] = []

        self.setObjectName("WarehouseSlipDialog")
        self.setWindowTitle("📝 وصل جلب سلعة شكلي من المخزن (بدون تعديل الستوك)")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.resize(960, 680)
        self.setStyleSheet(
            "QDialog#WarehouseSlipDialog { background:#F1F5F9; }"
            "QLabel { color:#0F172A; }"
            "QComboBox, QLineEdit, QSpinBox { min-height:34px; border:1.5px solid #CBD5E1; "
            "border-radius:7px; padding:0 8px; background:#FFFFFF; color:#0F172A; font-size:12.5px; }"
            "QTableWidget { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:8px; "
            "gridline-color:#E2E8F0; font-size:12px; }"
            "QHeaderView::section { background:#F8FAFC; color:#334155; font-weight:800; "
            "font-size:11.5px; padding:5px; border:none; border-bottom:1.5px solid #CBD5E1; }"
        )
        try:
            ensure_warehouse_slip_schema(self.db)
        except Exception:
            pass
        self._init_ui()
        self._load_approved_drivers()
        self._reload_archive()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # Header note
        hdr = QFrame()
        hdr.setStyleSheet("QFrame { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:10px; }")
        hl = QVBoxLayout(hdr)
        hl.setContentsMargins(12, 8, 12, 8)
        hl.setSpacing(2)
        lbl_t = QLabel("📝 وصل شكلي لجلب سلعة من المخزن — لا يلمس الستوك")
        lbl_t.setStyleSheet("font-size:14px; font-weight:900; color:#0F766E; border:none;")
        lbl_sub = QLabel(
            "تكتب فيه السلع اللي تحب السائق المعتمد (🛡️) يجيبها معاه في الطريق. "
            "كي توصل السلعة فعلياً لمحل الطاهير، مسؤول الستوك يدخلها عادي في «إضافة سريعة للمخزون» تحت المورّد ETS Kenioua أو Magasin Jijel."
        )
        lbl_sub.setWordWrap(True)
        lbl_sub.setStyleSheet("font-size:11.5px; color:#475569; border:none;")
        hl.addWidget(lbl_t)
        hl.addWidget(lbl_sub)
        root.addWidget(hdr)

        # New slip card
        card = QFrame()
        card.setStyleSheet("QFrame { background:#FFFFFF; border:1.5px solid #99F6E4; border-radius:10px; }")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(12, 10, 12, 10)
        cl.setSpacing(8)

        row_top = QHBoxLayout()
        row_top.setSpacing(8)
        row_top.addWidget(QLabel("المصدر:"))
        self.cmb_source = QComboBox()
        self.cmb_source.addItem(SOURCES["ETS_KENIOUA"]["label"], "ETS_KENIOUA")
        self.cmb_source.addItem(SOURCES["JIJEL_CASINO"]["label"], "JIJEL_CASINO")
        self.cmb_source.setMinimumWidth(250)
        row_top.addWidget(self.cmb_source)

        row_top.addWidget(QLabel("السائق المعتمد (🛡️):"))
        self.cmb_driver = QComboBox()
        self.cmb_driver.setMinimumWidth(230)
        row_top.addWidget(self.cmb_driver, 1)

        btn_refresh_drv = QPushButton("↻")
        btn_refresh_drv.setToolTip("تحديث قائمة السائقين المعتمدين")
        btn_refresh_drv.setFixedSize(34, 34)
        btn_refresh_drv.clicked.connect(self._load_approved_drivers)
        row_top.addWidget(btn_refresh_drv)
        cl.addLayout(row_top)

        self.lbl_drv_warn = QLabel(
            "⚠ لا يوجد سائق معتمد حالياً. لتحديد سائق معتمد: Données de Base ← Transporteurs ← تعديل السائق ← «معتمد (🛡️)»."
        )
        self.lbl_drv_warn.setStyleSheet(
            "font-size:11px; font-weight:700; color:#B45309; background:#FFFBEB; "
            "border:1px solid #FCD34D; border-radius:6px; padding:4px 8px;"
        )
        self.lbl_drv_warn.setVisible(False)
        cl.addWidget(self.lbl_drv_warn)

        # Quick add item row
        row_item = QHBoxLayout()
        row_item.setSpacing(8)
        self.txt_item = QLineEdit()
        self.txt_item.setPlaceholderText("اكتب اسم المنتج (أو اختر من القائمة)... ثم اضغط Enter")
        try:
            comp = QCompleter(list_product_names(self.db), self)
            comp.setCaseSensitivity(Qt.CaseInsensitive)
            comp.setFilterMode(Qt.MatchContains)
            self.txt_item.setCompleter(comp)
        except Exception:
            pass
        self.txt_item.returnPressed.connect(self._add_draft_item)
        row_item.addWidget(QLabel("المنتج:"))
        row_item.addWidget(self.txt_item, 1)

        self.spn_qty = QSpinBox()
        self.spn_qty.setRange(1, 999)
        self.spn_qty.setValue(1)
        self.spn_qty.setMinimumWidth(70)
        row_item.addWidget(QLabel("الكمية:"))
        row_item.addWidget(self.spn_qty)

        btn_add_item = QPushButton("➕ أضف")
        btn_add_item.setCursor(Qt.PointingHandCursor)
        btn_add_item.setFixedHeight(34)
        btn_add_item.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFFFFF; border:none; border-radius:7px; "
            "padding:0 14px; font-weight:800; font-size:12px; }"
            "QPushButton:hover { background:#0A5C59; }"
        )
        btn_add_item.clicked.connect(self._add_draft_item)
        row_item.addWidget(btn_add_item)
        cl.addLayout(row_item)

        # Draft table
        self.tbl_draft = QTableWidget(0, 3)
        self.tbl_draft.setHorizontalHeaderLabels(["المنتج", "الكمية", "حذف"])
        self.tbl_draft.verticalHeader().setVisible(False)
        self.tbl_draft.setFixedHeight(125)
        self.tbl_draft.setEditTriggers(QTableWidget.NoEditTriggers)
        dh = self.tbl_draft.horizontalHeader()
        dh.setSectionResizeMode(0, QHeaderView.Stretch)
        dh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        dh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        cl.addWidget(self.tbl_draft)

        row_save = QHBoxLayout()
        row_save.setSpacing(8)
        self.txt_notes = QLineEdit()
        self.txt_notes.setPlaceholderText("ملاحظة اختيارية على الوصل (مثلاً: اللون أبيض، كرتونة مختومة...)")
        row_save.addWidget(QLabel("ملاحظة:"))
        row_save.addWidget(self.txt_notes, 1)

        btn_save_print = QPushButton("🖨️ حفظ وطباعة الوصل الشكلي (PDF)")
        btn_save_print.setCursor(Qt.PointingHandCursor)
        btn_save_print.setFixedHeight(36)
        btn_save_print.setStyleSheet(
            "QPushButton { background:#1D4ED8; color:#FFFFFF; border:none; border-radius:7px; "
            "padding:0 16px; font-weight:800; font-size:12.5px; }"
            "QPushButton:hover { background:#1E40AF; }"
        )
        btn_save_print.clicked.connect(self._on_save_and_print)
        row_save.addWidget(btn_save_print)
        cl.addLayout(row_save)
        root.addWidget(card)

        # Archive table
        lbl_arch = QLabel("📋 أرشيف الوصولات الشكلية (متابعة يدوية — لا يؤثر على الستوك)")
        lbl_arch.setStyleSheet("font-size:12.5px; font-weight:800; color:#334155;")
        root.addWidget(lbl_arch)

        self.tbl_archive = QTableWidget(0, 6)
        self.tbl_archive.setHorizontalHeaderLabels([
            "المرجع", "التاريخ", "المصدر", "السائق المعتمد", "السلع المطلوبة", "الحالة / إجراءات"
        ])
        self.tbl_archive.verticalHeader().setVisible(False)
        self.tbl_archive.verticalHeader().setDefaultSectionSize(44)
        self.tbl_archive.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_archive.setSelectionBehavior(QTableWidget.SelectRows)
        ah = self.tbl_archive.horizontalHeader()
        ah.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        ah.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        ah.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        ah.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        ah.setSectionResizeMode(4, QHeaderView.Stretch)
        ah.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        root.addWidget(self.tbl_archive, 1)

        bot = QHBoxLayout()
        bot.addStretch()
        btn_close = QPushButton("إغلاق")
        btn_close.setFixedHeight(34)
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.setStyleSheet(
            "QPushButton { background:#FFFFFF; color:#334155; border:1px solid #CBD5E1; "
            "border-radius:7px; padding:0 18px; font-weight:700; }"
        )
        btn_close.clicked.connect(self.accept)
        bot.addWidget(btn_close)
        root.addLayout(bot)

    def _load_approved_drivers(self) -> None:
        drivers = list_approved_drivers(self.db)
        self.cmb_driver.clear()
        for d in drivers:
            name = str(d.get("Full_Name") or "")
            phone = str(d.get("Phone") or "").strip()
            disp = f"🛡️ {name} ({phone})" if phone else f"🛡️ {name}"
            self.cmb_driver.addItem(disp, d)
        self.lbl_drv_warn.setVisible(len(drivers) == 0)

    def _add_draft_item(self) -> None:
        name = self.txt_item.text().strip()
        if not name:
            return
        qty = int(self.spn_qty.value())
        self._draft_items.append({"name": name, "qty": qty})
        self.txt_item.clear()
        self.spn_qty.setValue(1)
        self.txt_item.setFocus()
        self._refresh_draft_table()

    def _refresh_draft_table(self) -> None:
        self.tbl_draft.setRowCount(len(self._draft_items))
        for i, it in enumerate(self._draft_items):
            self.tbl_draft.setItem(i, 0, QTableWidgetItem(str(it["name"])))
            iq = QTableWidgetItem(str(it["qty"]))
            iq.setTextAlignment(Qt.AlignCenter)
            self.tbl_draft.setItem(i, 1, iq)
            btn_rm = QPushButton("✖")
            btn_rm.setCursor(Qt.PointingHandCursor)
            btn_rm.setStyleSheet("QPushButton { color:#B91C1C; border:none; font-weight:900; }")
            btn_rm.clicked.connect(lambda _=False, idx=i: self._remove_draft_item(idx))
            self.tbl_draft.setCellWidget(i, 2, btn_rm)

    def _remove_draft_item(self, idx: int) -> None:
        if 0 <= idx < len(self._draft_items):
            self._draft_items.pop(idx)
            self._refresh_draft_table()

    def _on_save_and_print(self) -> None:
        # Allow printing even if user forgot to press 'أضف' on the current line
        if self.txt_item.text().strip():
            self._add_draft_item()
        if not self._draft_items:
            QMessageBox.warning(self, "تنبيه", "أضف منتجاً واحداً على الأقل.")
            return
        drv = self.cmb_driver.currentData()
        if not isinstance(drv, dict):
            QMessageBox.warning(
                self,
                "🛡️ سائق معتمد مطلوب",
                "يرجى اختيار سائق معتمد (🛡️) أولاً.\n"
                "لتفعيل اعتماد السائق: Données de Base ← Transporteurs ← تعديل السائق ← «معتمد (🛡️)».",
            )
            return
        src = str(self.cmb_source.currentData() or "ETS_KENIOUA")
        notes = self.txt_notes.text().strip()
        try:
            slip = create_slip(
                source_code=src,
                driver_id=int(drv["Transporter_ID"]),
                driver_name=str(drv.get("Full_Name") or ""),
                items=self._draft_items,
                notes=notes,
                created_by=self.user_id,
                db=self.db,
            )
            self._draft_items = []
            self.txt_notes.clear()
            self._refresh_draft_table()
            self._reload_archive()
            self._export_slip_pdf(slip)
        except Exception as exc:
            QMessageBox.warning(self, "خطأ", str(exc))

    def _reload_archive(self) -> None:
        rows = list_slips(limit=40, db=self.db)
        self.tbl_archive.setRowCount(len(rows))
        for r_idx, r in enumerate(rows):
            self.tbl_archive.setItem(r_idx, 0, QTableWidgetItem(str(r.get("Slip_Ref") or "")))
            dt_raw = str(r.get("Created_At") or "")[:16]
            self.tbl_archive.setItem(r_idx, 1, QTableWidgetItem(dt_raw))
            self.tbl_archive.setItem(r_idx, 2, QTableWidgetItem(str(r.get("Source_Short") or "")))
            drv_txt = f"🛡️ {r.get('Driver_Name') or '—'}"
            self.tbl_archive.setItem(r_idx, 3, QTableWidgetItem(drv_txt))
            summary = " ، ".join(f"{it.get('name')} ×{it.get('qty')}" for it in (r.get("items") or []))
            if r.get("Notes"):
                summary += f"  ({r['Notes']})"
            self.tbl_archive.setItem(r_idx, 4, QTableWidgetItem(summary))

            st = str(r.get("Status") or "PENDING").upper()
            sid = int(r["Slip_ID"])
            aw = QWidget()
            al = QHBoxLayout(aw)
            al.setContentsMargins(3, 2, 3, 2)
            al.setSpacing(4)
            if st == "PENDING":
                btn_ok = QPushButton("✅ وصل")
                btn_ok.setToolTip("علامة شكلية فقط — لا يلمس الستوك")
                btn_ok.setCursor(Qt.PointingHandCursor)
                btn_ok.setStyleSheet(
                    "QPushButton { background:#15803D; color:#FFF; border:none; border-radius:4px; "
                    "padding:3px 7px; font-size:11px; font-weight:700; }"
                )
                btn_ok.clicked.connect(lambda _=False, x=sid: self._set_status(x, "ARRIVED"))
                al.addWidget(btn_ok)

                btn_no = QPushButton("✖")
                btn_no.setToolTip("إلغاء الوصل")
                btn_no.setCursor(Qt.PointingHandCursor)
                btn_no.setStyleSheet(
                    "QPushButton { background:#FEE2E2; color:#B91C1C; border:1px solid #FCA5A5; "
                    "border-radius:4px; padding:3px 6px; font-size:11px; font-weight:700; }"
                )
                btn_no.clicked.connect(lambda _=False, x=sid: self._set_status(x, "CANCELLED"))
                al.addWidget(btn_no)
            elif st == "ARRIVED":
                lbl = QLabel("✅ وصل (شكلي)")
                lbl.setStyleSheet("color:#15803D; font-size:11px; font-weight:800;")
                al.addWidget(lbl)
            else:
                lbl = QLabel("ملغى")
                lbl.setStyleSheet("color:#64748B; font-size:11px; font-weight:700;")
                al.addWidget(lbl)

            btn_pdf = QPushButton("🖨️")
            btn_pdf.setToolTip("إعادة طباعة الوصل")
            btn_pdf.setCursor(Qt.PointingHandCursor)
            btn_pdf.clicked.connect(lambda _=False, sl=r: self._export_slip_pdf(sl))
            al.addWidget(btn_pdf)
            self.tbl_archive.setCellWidget(r_idx, 5, aw)

    def _set_status(self, slip_id: int, status: str) -> None:
        update_slip_status(slip_id, status, db=self.db)
        self._reload_archive()

    def _export_slip_pdf(self, slip: Dict[str, Any]) -> None:
        sref = str(slip.get("Slip_Ref") or "DEM")
        default_name = f"Bon_Demande_{sref}.pdf"
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            "حفظ الوصل الشكلي (PDF)",
            os.path.join(os.path.expanduser("~"), "Desktop", default_name),
            "PDF Files (*.pdf)",
        )
        if not out_path:
            return

        src_code = str(slip.get("Source_Code") or "ETS_KENIOUA").upper()
        meta = SOURCES.get(src_code) or SOURCES["ETS_KENIOUA"]
        accent = "#B45309" if src_code == "JIJEL_CASINO" else "#1D4ED8"
        soft_bg = "#FEF3C7" if src_code == "JIJEL_CASINO" else "#DBEAFE"
        dt_str = str(slip.get("Created_At") or datetime.now().strftime("%Y-%m-%d %H:%M"))[:16]
        drv_name = escape(str(slip.get("Driver_Name") or "—"))
        note = escape(str(slip.get("Notes") or ""))

        rows_html = []
        for i, it in enumerate(slip.get("items") or [], 1):
            rows_html.append(
                f"<tr>"
                f"<td style='border:1px solid #94A3B8; padding:6px; text-align:center;'>{i}</td>"
                f"<td style='border:1px solid #94A3B8; padding:6px; font-weight:bold;'>{escape(str(it.get('name') or ''))}</td>"
                f"<td style='border:1px solid #94A3B8; padding:6px; text-align:center; font-weight:bold; font-size:10.5pt;'>{int(it.get('qty') or 1)}</td>"
                f"<td style='border:1px solid #94A3B8; padding:6px; width:120px;'>&nbsp;</td>"
                f"</tr>"
            )
        note_html = f"<p style='margin:8px 0; font-size:9pt;'><b>ملاحظات:</b> {note}</p>" if note else ""

        html = f"""
        <html dir='rtl'>
        <body style='font-family: Cairo, Segoe UI, Arial; color:#0F172A;'>
          <div style='border:2px solid {accent}; border-radius:8px; padding:14px 16px;'>
            <table style='width:100%; border-collapse:collapse;'>
              <tr>
                <td style='font-size:13pt; font-weight:bold; color:{accent};'>
                  وصل شكلي لجلب سلعة من المخزن — {escape(meta['short'])}
                </td>
                <td style='text-align:left; font-size:9.5pt;'>
                  <span style='background:{soft_bg}; color:{accent}; border:1px solid {accent}; padding:3px 9px; font-weight:bold;'>
                    {escape(sref)}
                  </span>
                </td>
              </tr>
            </table>
            <p style='margin:6px 0 10px 0; font-size:9.5pt; color:#334155;'>
              <b>المصدر:</b> {escape(meta['address'])} &nbsp;|&nbsp;
              <b>السائق المعتمد 🛡️:</b> {drv_name} &nbsp;|&nbsp;
              <b>التاريخ:</b> {escape(dt_str)}
            </p>
            <table style='width:100%; border-collapse:collapse; font-size:9.5pt;'>
              <tr style='background:{soft_bg};'>
                <th style='border:1px solid #94A3B8; padding:6px; width:36px;'>#</th>
                <th style='border:1px solid #94A3B8; padding:6px;'>السلعة المطلوبة</th>
                <th style='border:1px solid #94A3B8; padding:6px; width:70px;'>الكمية</th>
                <th style='border:1px solid #94A3B8; padding:6px; width:120px;'>تم التسليم / ملاحظة</th>
              </tr>
              {''.join(rows_html)}
            </table>
            {note_html}
            <p style='margin:10px 0 0 0; font-size:8.5pt; color:#64748B;'>
              * هذا الوصل شكلي لتسهيل جلب السلعة مع السائق المعتمد ولا يغيّر المخزون آلياً — عند الوصول الفعلي تُدخل الكميات في الستوك تحت المورّد {escape(meta['short'])}.
            </p>
            <table style='width:100%; margin-top:24px; font-size:9pt; text-align:center;'>
              <tr>
                <td style='width:33%;'><b>الطالب (محل الطاهير)</b><br/><br/>___________________</td>
                <td style='width:33%;'><b>مسؤول {escape(meta['short'])}</b><br/><br/>___________________</td>
                <td style='width:34%;'><b>السائق المعتمد 🛡️</b><br/><br/>___________________</td>
              </tr>
            </table>
          </div>
        </body>
        </html>
        """
        printer = QPrinter(QPrinter.HighResolution)
        printer.setOutputFormat(QPrinter.PdfFormat)
        printer.setPageSize(QPageSize(QPageSize.A4))
        printer.setPageMargins(QMarginsF(12, 12, 12, 12), QPageLayout.Millimeter)
        printer.setOutputFileName(out_path)
        doc = QTextDocument()
        doc.setHtml(html)
        doc.print_(printer)
        QDesktopServices.openUrl(QUrl.fromLocalFile(out_path))
