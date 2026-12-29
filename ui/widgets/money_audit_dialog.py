# ui/widgets/money_audit_dialog.py
"""
Admin-only Read-Only Money & Security Audit Trail (🛡️ سجل الرقابة المالية).
- Strictly accessible from the sidebar for admin/superadmin only.
- ZERO Edit or Delete buttons (permanent trace / La trace).
- Includes KPI cards, quick category filters, date range, search, and RTL A4 PDF export.
"""

from __future__ import annotations

import os
from datetime import datetime
from html import escape
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QMarginsF, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPageLayout, QPageSize, QTextDocument
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from database.money_audit_manager import get_money_audit_kpis, query_money_events
from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money


class MoneyAuditDialog(QDialog):
    def __init__(self, parent: Optional[QWidget] = None, data_manager: Any = None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.db = getattr(data_manager, "db", None)
        self._active_cat = "ALL"
        self._rows: List[Dict[str, Any]] = []

        self.setObjectName("MoneyAuditDialog")
        self.resize(1180, 720)
        self.setStyleSheet(
            "QDialog#MoneyAuditDialog { background:#F1F5F9; }"
            "QLabel { color:#0F172A; }"
            "QLineEdit, QComboBox { min-height:34px; border:1.5px solid #CBD5E1; border-radius:7px; "
            "padding:0 10px; background:#FFFFFF; font-size:12.5px; }"
            "QTableWidget { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:8px; "
            "gridline-color:#E2E8F0; font-size:12px; }"
            "QHeaderView::section { background:#F8FAFC; color:#334155; font-weight:800; "
            "font-size:11.5px; padding:6px; border:none; border-bottom:1.5px solid #CBD5E1; }"
        )
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self._reload()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # Header
        hdr = QFrame()
        hdr.setStyleSheet("QFrame { background:#FFFFFF; border:1px solid #FECACA; border-radius:10px; }")
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(14, 10, 14, 10)
        v = QVBoxLayout()
        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet("font-size:15px; font-weight:900; color:#991B1B; border:none;")
        self.lbl_subtitle = QLabel()
        self.lbl_subtitle.setStyleSheet("font-size:11.5px; color:#475569; border:none;")
        v.addWidget(self.lbl_title)
        v.addWidget(self.lbl_subtitle)
        hl.addLayout(v, 1)

        self.btn_z = QPushButton()
        self.btn_z.setCursor(Qt.PointingHandCursor)
        self.btn_z.setFixedHeight(36)
        self.btn_z.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFFFFF; border:none; border-radius:7px; "
            "padding:0 16px; font-weight:800; font-size:12px; }"
            "QPushButton:hover { background:#0D9488; }"
        )
        self.btn_z.clicked.connect(self._open_z_report)
        hl.addWidget(self.btn_z)

        self.btn_pdf = QPushButton()
        self.btn_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_pdf.setFixedHeight(36)
        self.btn_pdf.setStyleSheet(
            "QPushButton { background:#1D4ED8; color:#FFFFFF; border:none; border-radius:7px; "
            "padding:0 16px; font-weight:800; font-size:12px; }"
            "QPushButton:hover { background:#1E40AF; }"
        )
        self.btn_pdf.clicked.connect(self._export_pdf)
        hl.addWidget(self.btn_pdf)
        root.addWidget(hdr)

        # KPI strip
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self._kpis: Dict[str, QLabel] = {}
        self._kpi_titles: Dict[str, QLabel] = {}
        for k, fg, bg, br in (
            ("total", "#0F172A", "#FFFFFF", "#CBD5E1"),
            ("alerts", "#B91C1C", "#FEF2F2", "#FCA5A5"),
            ("versements", "#065F46", "#ECFDF5", "#6EE7B7"),
            ("cancellations", "#92400E", "#FFFBEB", "#FCD34D"),
        ):
            box = QFrame()
            box.setStyleSheet(
                f"QFrame {{ background:{bg}; border:1.5px solid {br}; border-radius:9px; }}"
                "QLabel { border:none; background:transparent; }"
            )
            bl = QVBoxLayout(box)
            bl.setContentsMargins(12, 6, 12, 6)
            tl = QLabel()
            tl.setStyleSheet(f"font-size:11px; font-weight:700; color:{fg};")
            vl = QLabel("0")
            vl.setStyleSheet(f"font-size:18px; font-weight:900; color:{fg};")
            bl.addWidget(tl)
            bl.addWidget(vl)
            self._kpi_titles[k] = tl
            self._kpis[k] = vl
            kpi_row.addWidget(box, 1)
        root.addLayout(kpi_row)

        # Filter bar
        flt = QHBoxLayout()
        flt.setSpacing(6)
        self._cat_btns: Dict[str, QPushButton] = {}
        for code in (
            "ALL",
            "ALERTS",
            "VERSEMENT",
            "CANCELLATION",
            "SOURCE_CHANGE",
            "STOCK_ENTRY",
            "PRICE_DISCOUNT",
        ):
            b = QPushButton()
            b.setCheckable(True)
            b.setChecked(code == "ALL")
            b.setCursor(Qt.PointingHandCursor)
            b.setFixedHeight(32)
            b.clicked.connect(lambda _=False, c=code: self._set_cat(c))
            self._cat_btns[code] = b
            flt.addWidget(b)
        flt.addStretch()

        self.cmb_days = QComboBox()
        self.cmb_days.addItem("", 1)
        self.cmb_days.addItem("", 7)
        self.cmb_days.addItem("", 30)
        self.cmb_days.addItem("", 0)
        self.cmb_days.setCurrentIndex(1)
        self.cmb_days.currentIndexChanged.connect(self._reload)
        flt.addWidget(self.cmb_days)

        self.txt_search = QLineEdit()
        self.txt_search.setMinimumWidth(220)
        self.txt_search.textChanged.connect(self._reload)
        flt.addWidget(self.txt_search)

        self.btn_ref = QPushButton("↻")
        self.btn_ref.setFixedSize(34, 34)
        self.btn_ref.setCursor(Qt.PointingHandCursor)
        self.btn_ref.clicked.connect(self._reload)
        flt.addWidget(self.btn_ref)
        root.addLayout(flt)
        self._style_cat_btns()

        # Read-only table
        self.table = QTableWidget(0, 7)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(6, QHeaderView.Stretch)
        root.addWidget(self.table, 1)

        bot = QHBoxLayout()
        self.lbl_foot = QLabel("")
        self.lbl_foot.setStyleSheet("font-size:11.5px; color:#64748B; font-weight:700;")
        bot.addWidget(self.lbl_foot)
        bot.addStretch()
        self.btn_close = QPushButton()
        self.btn_close.setFixedHeight(34)
        self.btn_close.clicked.connect(self.accept)
        bot.addWidget(self.btn_close)
        root.addLayout(bot)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("money_audit.window_title"))
        self.lbl_title.setText(tr("money_audit.header_title"))
        self.lbl_subtitle.setText(tr("money_audit.header_subtitle"))
        self.btn_z.setText(tr("money_audit.btn_z_report"))
        self.btn_z.setToolTip(tr("money_audit.btn_z_report_tip"))
        self.btn_pdf.setText(tr("money_audit.btn_export_pdf"))

        kpi_keys = {
            "total": "money_audit.kpi_total",
            "alerts": "money_audit.kpi_alerts",
            "versements": "money_audit.kpi_versements",
            "cancellations": "money_audit.kpi_cancellations",
        }
        for k, key in kpi_keys.items():
            if k in self._kpi_titles:
                self._kpi_titles[k].setText(tr(key))

        cat_keys = {
            "ALL": "money_audit.cat_all",
            "ALERTS": "money_audit.cat_alerts",
            "VERSEMENT": "money_audit.cat_versement",
            "CANCELLATION": "money_audit.cat_cancellation",
            "SOURCE_CHANGE": "money_audit.cat_source_change",
            "STOCK_ENTRY": "money_audit.cat_stock_entry",
            "PRICE_DISCOUNT": "money_audit.cat_price_discount",
        }
        for code, key in cat_keys.items():
            if code in self._cat_btns:
                self._cat_btns[code].setText(tr(key))

        day_keys = (
            "money_audit.days_today",
            "money_audit.days_7",
            "money_audit.days_30",
            "money_audit.days_all",
        )
        for i, key in enumerate(day_keys):
            if i < self.cmb_days.count():
                self.cmb_days.setItemText(i, tr(key))

        self.txt_search.setPlaceholderText(tr("money_audit.search_placeholder"))
        self.btn_ref.setToolTip(tr("common.refresh"))
        self.table.setHorizontalHeaderLabels([
            tr("money_audit.col_datetime"),
            tr("money_audit.col_user"),
            tr("money_audit.col_type"),
            tr("money_audit.col_action"),
            tr("money_audit.col_ref"),
            tr("money_audit.col_entity"),
            tr("money_audit.col_details"),
        ])
        self.btn_close.setText(tr("common.close"))
        self.lbl_foot.setText(tr("money_audit.footer_count", count=len(self._rows)))

    def _style_cat_btns(self) -> None:
        for code, b in self._cat_btns.items():
            active = code == self._active_cat
            if active:
                bg = "#991B1B" if code == "ALERTS" else "#0F766E"
                b.setStyleSheet(
                    f"QPushButton {{ background:{bg}; color:#FFFFFF; border:none; border-radius:6px; "
                    "padding:0 10px; font-weight:800; font-size:11.5px; }"
                )
            else:
                b.setStyleSheet(
                    "QPushButton { background:#FFFFFF; color:#334155; border:1px solid #CBD5E1; "
                    "border-radius:6px; padding:0 10px; font-weight:700; font-size:11.5px; }"
                    "QPushButton:hover { background:#F8FAFC; }"
                )

    def _set_cat(self, code: str) -> None:
        self._active_cat = code
        for c, b in self._cat_btns.items():
            b.setChecked(c == code)
        self._style_cat_btns()
        self._reload()

    def _reload(self) -> None:
        days_val = int(self.cmb_days.currentData() or 0) or None
        search = self.txt_search.text().strip()
        kpis = get_money_audit_kpis(days=days_val, db=self.db)
        for k, v in kpis.items():
            self._kpis[k].setText(str(v))

        self._rows = query_money_events(
            category=self._active_cat,
            days=days_val,
            search=search,
            limit=500,
            db=self.db,
        )
        self.table.setRowCount(len(self._rows))
        bold = QFont("Segoe UI", 9, QFont.Bold)
        for i, r in enumerate(self._rows):
            sev = str(r.get("Severity") or "INFO").upper()
            bg = QColor("#FEF2F2") if sev == "ALERT" else (QColor("#FFFBEB") if sev == "WARN" else QColor("#FFFFFF"))

            amt_parts = []
            ab, aa = r.get("Amount_Before"), r.get("Amount_After")
            if ab is not None and aa is not None:
                amt_parts.append(f"{format_money(float(ab))} ← {format_money(float(aa))} DA")
            elif aa is not None:
                amt_parts.append(f"{format_money(float(aa))} DA")
            if r.get("Details"):
                amt_parts.append(str(r["Details"]))
            det_txt = "  |  ".join(amt_parts) or "—"

            vals = [
                str(r.get("Created_At") or "")[:19],
                str(r.get("User_Name") or (f"#{r.get('User_ID')}" if r.get("User_ID") else tr("money_audit.system_user"))),
                str(r.get("Category_Label") or ""),
                str(r.get("Action_Label") or ""),
                str(r.get("Ref_Doc") or "—"),
                str(r.get("Client_Or_Entity") or "—"),
                det_txt,
            ]
            for c_idx, txt in enumerate(vals):
                it = QTableWidgetItem(txt)
                it.setBackground(bg)
                if sev == "ALERT" and c_idx in (2, 3):
                    it.setForeground(QColor("#B91C1C"))
                    it.setFont(bold)
                if c_idx in (0, 2, 4):
                    it.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(i, c_idx, it)
        self.lbl_foot.setText(tr("money_audit.footer_count", count=len(self._rows)))

    def _open_z_report(self) -> None:
        from ui.widgets.appliance_desks.z_report_dialog import ZReportDialog
        uid = getattr(self.data_manager, "current_user_id", None) if self.data_manager else None
        dlg = ZReportDialog(parent=self, data_manager=self.data_manager, user_id=uid)
        dlg.exec()
        self._reload()

    def _export_pdf(self) -> None:
        if not self._rows:
            return
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            tr("money_audit.save_pdf_title"),
            os.path.join(os.path.expanduser("~"), "Desktop", f"Audit_Finance_{datetime.now().strftime('%Y%m%d_%H%M')}.pdf"),
            tr("money_audit.pdf_filter"),
        )
        if not out_path:
            return
        rows_html = []
        for r in self._rows:
            sev = str(r.get("Severity") or "INFO").upper()
            bg = "#FEF2F2" if sev == "ALERT" else ("#FFFBEB" if sev == "WARN" else "#FFFFFF")
            aa = f"{format_money(float(r['Amount_After']))} DA" if r.get("Amount_After") is not None else "—"
            rows_html.append(
                f"<tr style='background:{bg};'>"
                f"<td style='border:1px solid #CBD5E1; padding:4px;'>{escape(str(r.get('Created_At') or '')[:16])}</td>"
                f"<td style='border:1px solid #CBD5E1; padding:4px;'>{escape(str(r.get('User_Name') or '—'))}</td>"
                f"<td style='border:1px solid #CBD5E1; padding:4px;'>{escape(str(r.get('Action_Label') or ''))}</td>"
                f"<td style='border:1px solid #CBD5E1; padding:4px; text-align:center;'>{escape(str(r.get('Ref_Doc') or '—'))}</td>"
                f"<td style='border:1px solid #CBD5E1; padding:4px;'>{escape(str(r.get('Client_Or_Entity') or '—'))}</td>"
                f"<td style='border:1px solid #CBD5E1; padding:4px; text-align:center;'>{escape(aa)}</td>"
                f"</tr>"
            )
        html_dir = "rtl" if is_rtl() else "ltr"
        pdf_meta = tr("money_audit.pdf_meta", date=datetime.now().strftime("%Y-%m-%d %H:%M"), count=len(self._rows))
        html = f"""
        <html dir='{html_dir}'>
        <body style='font-family: Cairo, Segoe UI, Arial; font-size:8.5pt; color:#0F172A;'>
          <h2 style='margin:0; color:#991B1B;'>{escape(tr('money_audit.pdf_title'))}</h2>
          <p style='margin:4px 0 8px 0;'>{escape(pdf_meta)}</p>
          <table width='100%' cellspacing='0' style='border-collapse:collapse;'>
            <tr style='background:#F1F5F9;'>
              <th style='border:1px solid #CBD5E1; padding:5px;'>{escape(tr('money_audit.pdf_col_date'))}</th>
              <th style='border:1px solid #CBD5E1; padding:5px;'>{escape(tr('money_audit.col_user'))}</th>
              <th style='border:1px solid #CBD5E1; padding:5px;'>{escape(tr('money_audit.col_action'))}</th>
              <th style='border:1px solid #CBD5E1; padding:5px;'>{escape(tr('money_audit.col_ref'))}</th>
              <th style='border:1px solid #CBD5E1; padding:5px;'>{escape(tr('money_audit.col_entity'))}</th>
              <th style='border:1px solid #CBD5E1; padding:5px;'>{escape(tr('money_audit.pdf_col_amount'))}</th>
            </tr>
            {''.join(rows_html)}
          </table>
        </body>
        </html>
        """
        printer = QPrinter(QPrinter.HighResolution)
        printer.setOutputFormat(QPrinter.PdfFormat)
        printer.setPageSize(QPageSize(QPageSize.A4))
        printer.setPageMargins(QMarginsF(10, 10, 10, 10), QPageLayout.Millimeter)
        printer.setOutputFileName(out_path)
        doc = QTextDocument()
        doc.setHtml(html)
        doc.print_(printer)
        QDesktopServices.openUrl(QUrl.fromLocalFile(out_path))
