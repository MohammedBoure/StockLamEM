# -*- coding: utf-8 -*-
"""Daily Caisse Z-Report Dialog (`إغلاق يومي Z-Report — Cash + TPE + فرق`)."""
from __future__ import annotations

import logging
import os
import tempfile
from html import escape
from typing import Any, Dict, Optional

from PySide6.QtCore import QDate, QMarginsF, Qt
from PySide6.QtGui import QColor, QFont, QPageLayout, QPageSize, QTextDocument
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import (
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from database.z_report_manager import build_z_report, save_z_report_closing
from i18n import is_rtl

logger = logging.getLogger(__name__)


def _fmt(val: float) -> str:
    return f"{float(val or 0.0):,.2f} DA".replace(",", " ")


class ZReportDialog(QDialog):
    """Zero-scroll daily Caisse Z-Report showing Cash, TPE/Bank, BS count, and live Cash diff."""

    def __init__(
        self,
        parent=None,
        data_manager: Any = None,
        user_id: Optional[int] = None,
        user_name: str = "",
    ) -> None:
        super().__init__(parent)
        self.data_manager = data_manager
        self.db = getattr(data_manager, "db", None)
        self.user_id = user_id
        self.user_name = user_name or str(
            (getattr(data_manager, "current_user", None) or {}).get("Full_Name")
            or (getattr(data_manager, "current_user", None) or {}).get("Username")
            or "الكاشيي"
        )
        self._report: Dict[str, Any] = {}

        self.setObjectName("ZReportDialog")
        self.setWindowTitle("🧾 إغلاق يومي Z-Report للاكيس" if is_rtl() else "🧾 Z-Report — Clôture journalière")
        if is_rtl():
            self.setLayoutDirection(Qt.RightToLeft)
        self.resize(900, 620)
        self.setMinimumSize(820, 580)
        self.setStyleSheet(
            "QDialog#ZReportDialog { background:#F1F5F9; }"
            "QLabel { color:#0F172A; }"
        )

        self._build_ui()
        self.refresh_report()

    def _make_kpi(self, title: str, accent: str) -> tuple[QFrame, QLabel]:
        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background:#FFFFFF; border:1px solid #E2E8F0; border-radius:10px; "
            f"border-right:4px solid {accent}; }}"
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(12, 9, 12, 9)
        lay.setSpacing(2)
        lt = QLabel(title)
        lt.setStyleSheet("color:#64748B; font-size:11px; font-weight:700; border:none;")
        lv = QLabel("0.00 DA")
        lv.setStyleSheet(f"color:{accent}; font-size:17px; font-weight:900; border:none;")
        lay.addWidget(lt)
        lay.addWidget(lv)
        return card, lv

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Header
        hdr = QHBoxLayout()
        title = QLabel("🧾 إغلاق يومي Z-Report (Cash + TPE + فرق)" if is_rtl() else "🧾 Z-Report Journalier (Cash + TPE + Écart)")
        title.setStyleSheet("font-size:16px; font-weight:900; color:#0F172A;")
        hdr.addWidget(title)
        hdr.addStretch(1)

        self.date_edit = QDateEdit(QDate.currentDate())
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setFixedHeight(34)
        self.date_edit.setStyleSheet(
            "QDateEdit { background:#FFFFFF; border:1.5px solid #CBD5E1; border-radius:7px; "
            "padding:0 10px; font-weight:800; font-size:12.5px; }"
        )
        self.date_edit.dateChanged.connect(lambda _d: self.refresh_report())
        hdr.addWidget(self.date_edit)

        for label, offset in (("اليوم" if is_rtl() else "Aujourd'hui", 0), ("أمس" if is_rtl() else "Hier", -1)):
            b = QPushButton(label)
            b.setFixedHeight(34)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(
                "QPushButton { background:#F0FDFA; color:#0F766E; border:1px solid #99F6E4; "
                "border-radius:7px; padding:0 12px; font-weight:800; }"
                "QPushButton:hover { background:#CCFBF1; }"
            )
            b.clicked.connect(lambda _=False, off=offset: self.date_edit.setDate(QDate.currentDate().addDays(off)))
            hdr.addWidget(b)

        btn_ref = QPushButton("🔄 تحديث" if is_rtl() else "🔄 Actualiser")
        btn_ref.setFixedHeight(34)
        btn_ref.setCursor(Qt.PointingHandCursor)
        btn_ref.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFFFFF; border:none; "
            "border-radius:7px; padding:0 14px; font-weight:800; }"
            "QPushButton:hover { background:#0D9488; }"
        )
        btn_ref.clicked.connect(self.refresh_report)
        hdr.addWidget(btn_ref)
        root.addLayout(hdr)

        # Last closing badge
        self.lbl_last_closing = QLabel("")
        self.lbl_last_closing.setVisible(False)
        self.lbl_last_closing.setStyleSheet(
            "background:#ECFDF5; color:#065F46; border:1px solid #6EE7B7; "
            "border-radius:7px; padding:5px 10px; font-size:11.5px; font-weight:800;"
        )
        root.addWidget(self.lbl_last_closing)

        # KPI cards
        kpis = QHBoxLayout()
        kpis.setSpacing(10)
        c1, self.lbl_kpi_cash = self._make_kpi("المتوقّع في الصندوق (Cash)" if is_rtl() else "Cash attendu", "#0F766E")
        c2, self.lbl_kpi_noncash = self._make_kpi("غير نقدي (TPE / BaridiMob / CCP)" if is_rtl() else "Non-cash (TPE/Banque)", "#1D4ED8")
        c3, self.lbl_kpi_total = self._make_kpi("إجمالي مقبوضات اليوم" if is_rtl() else "Total encaissé", "#047857")
        c4, self.lbl_kpi_bs = self._make_kpi("وصولات الخروج (BS)" if is_rtl() else "Bons de Sortie", "#B45309")
        for c in (c1, c2, c3, c4):
            kpis.addWidget(c)
        root.addLayout(kpis)

        # Breakdown table
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            [
                "وسيلة الدفع" if is_rtl() else "Moyen",
                "مبيعات لاكيس" if is_rtl() else "Ventes Caisse",
                "فيرسمون زبائن" if is_rtl() else "Versements",
                "مصاريف / خروج" if is_rtl() else "Dépenses",
                "الصافي" if is_rtl() else "Net",
            ]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setStyleSheet(
            "QTableWidget { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:8px; "
            "font-size:12.5px; gridline-color:#F1F5F9; }"
            "QHeaderView::section { background:#F8FAFC; color:#334155; font-weight:800; "
            "padding:7px; border:none; border-bottom:1.5px solid #CBD5E1; }"
        )
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        for col in (1, 2, 3, 4):
            hh.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        root.addWidget(self.table, 1)

        # Cash count & live difference card
        diff_card = QFrame()
        diff_card.setStyleSheet(
            "QFrame { background:#FFFFFF; border:1.5px solid #CBD5E1; border-radius:10px; }"
            "QLabel { border:none; background:transparent; }"
        )
        dl = QHBoxLayout(diff_card)
        dl.setContentsMargins(14, 10, 14, 10)
        dl.setSpacing(12)

        lbl_cnt = QLabel("المبلغ المعدود في الصندوق (Cash):" if is_rtl() else "Cash compté:")
        lbl_cnt.setStyleSheet("font-size:13px; font-weight:800; color:#0F172A;")
        dl.addWidget(lbl_cnt)

        self.spn_counted = QDoubleSpinBox()
        self.spn_counted.setRange(0.0, 999999999.0)
        self.spn_counted.setDecimals(2)
        self.spn_counted.setSingleStep(500.0)
        self.spn_counted.setSuffix(" DA")
        self.spn_counted.setFixedHeight(38)
        self.spn_counted.setMinimumWidth(190)
        self.spn_counted.setStyleSheet(
            "QDoubleSpinBox { background:#F8FAFC; border:2px solid #0F766E; border-radius:8px; "
            "padding:0 10px; font-size:14px; font-weight:900; color:#0F172A; }"
        )
        self.spn_counted.valueChanged.connect(self._update_diff_badge)
        dl.addWidget(self.spn_counted)

        self.lbl_diff = QLabel("الفرق: 0.00 DA")
        self.lbl_diff.setAlignment(Qt.AlignCenter)
        self.lbl_diff.setFixedHeight(38)
        self.lbl_diff.setMinimumWidth(210)
        dl.addWidget(self.lbl_diff, 1)
        root.addWidget(diff_card)

        # Notes
        self.txt_notes = QLineEdit()
        self.txt_notes.setFixedHeight(34)
        self.txt_notes.setPlaceholderText(
            "ملاحظات الإغلاق (مثلاً: سبب الفائض أو العجز إن وُجد)..."
            if is_rtl()
            else "Notes de clôture (ex: motif de l'écart éventuel)..."
        )
        self.txt_notes.setStyleSheet(
            "QLineEdit { background:#FFFFFF; border:1.5px solid #CBD5E1; border-radius:7px; padding:0 10px; }"
        )
        root.addWidget(self.txt_notes)

        # Footer buttons
        foot = QHBoxLayout()
        foot.setSpacing(10)
        self.lbl_opening_info = QLabel("")
        self.lbl_opening_info.setStyleSheet("color:#475569; font-size:11.5px; font-weight:700;")
        foot.addWidget(self.lbl_opening_info)
        foot.addStretch(1)

        btn_print = QPushButton("🖨️ طباعة / PDF" if is_rtl() else "🖨️ Imprimer / PDF")
        btn_print.setFixedHeight(38)
        btn_print.setCursor(Qt.PointingHandCursor)
        btn_print.setStyleSheet(
            "QPushButton { background:#EFF6FF; color:#1D4ED8; border:1.5px solid #93C5FD; "
            "border-radius:8px; padding:0 14px; font-weight:800; }"
            "QPushButton:hover { background:#DBEAFE; }"
        )
        btn_print.clicked.connect(self._export_pdf)
        foot.addWidget(btn_print)

        btn_save = QPushButton("💾 حفظ الإغلاق اليومي (Z-Report)" if is_rtl() else "💾 Enregistrer la clôture")
        btn_save.setFixedHeight(38)
        btn_save.setCursor(Qt.PointingHandCursor)
        btn_save.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFFFFF; border:none; "
            "border-radius:8px; padding:0 18px; font-weight:900; font-size:12.5px; }"
            "QPushButton:hover { background:#0D9488; }"
        )
        btn_save.clicked.connect(self._save_closing)
        foot.addWidget(btn_save)

        btn_close = QPushButton("إغلاق" if is_rtl() else "Fermer")
        btn_close.setFixedHeight(38)
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.setStyleSheet(
            "QPushButton { background:#E2E8F0; color:#334155; border:none; "
            "border-radius:8px; padding:0 16px; font-weight:800; }"
        )
        btn_close.clicked.connect(self.accept)
        foot.addWidget(btn_close)
        root.addLayout(foot)

    def refresh_report(self) -> None:
        if not self.db:
            return
        d_str = self.date_edit.date().toString("yyyy-MM-dd")
        try:
            self._report = build_z_report(self.db, d_str)
        except Exception as exc:
            logger.error("build_z_report failed: %s", exc, exc_info=True)
            QMessageBox.critical(self, "خطأ", f"تعذر حساب Z-Report:\n{exc}")
            return

        r = self._report
        self.lbl_kpi_cash.setText(_fmt(r["expected_cash"]))
        self.lbl_kpi_noncash.setText(_fmt(r["non_cash_total"]))
        self.lbl_kpi_total.setText(_fmt(r["grand_total"]))
        self.lbl_kpi_bs.setText(str(int(r["bs_count"])))
        self.lbl_opening_info.setText(
            f"رصيد الافتتاح: {_fmt(r['opening_cash'])}  •  عمليات بيع: {r['pos_count']}  •  فيرسمون: {r['versement_count']}"
        )

        rows = r.get("breakdown") or []
        self.table.setRowCount(len(rows))
        bold_f = QFont()
        bold_f.setBold(True)
        for i, b in enumerate(rows):
            self.table.setRowHeight(i, 34)
            is_c = b.get("is_cash", 0) > 0.5
            name_disp = f"💵 {b['method']}" if is_c else f"💳 {b['method']}"
            vals = [
                (name_disp, True, Qt.AlignVCenter | (Qt.AlignRight if is_rtl() else Qt.AlignLeft), "#0F172A"),
                (_fmt(b["pos_sales"]), False, Qt.AlignCenter, "#334155"),
                (_fmt(b["versements"]), False, Qt.AlignCenter, "#334155"),
                (_fmt(b["expenses"]), False, Qt.AlignCenter, "#B91C1C" if b["expenses"] > 0 else "#94A3B8"),
                (_fmt(b["net"]), True, Qt.AlignCenter, "#0F766E" if is_c else "#1D4ED8"),
            ]
            for col, (txt, is_b, align, fg) in enumerate(vals):
                it = QTableWidgetItem(txt)
                it.setTextAlignment(align)
                it.setForeground(QColor(fg))
                if is_b:
                    it.setFont(bold_f)
                self.table.setItem(i, col, it)

        lc = r.get("last_closing")
        if lc:
            self.lbl_last_closing.setVisible(True)
            self.lbl_last_closing.setText(
                f"✅ آخر إغلاق مسجّل بتاريخ {d_str}: المعدود {_fmt(lc['counted_cash'])}  |  "
                f"الفرق: {lc['cash_difference']:+,.2f} DA  |  بواسطة: {lc['closed_by_name']} ({lc['closed_at']})"
            )
            self.spn_counted.setValue(float(lc["counted_cash"]))
        else:
            self.lbl_last_closing.setVisible(False)
            self.spn_counted.setValue(float(r["expected_cash"]))

        self._update_diff_badge()

    def _update_diff_badge(self) -> None:
        expected = float(self._report.get("expected_cash") or 0.0)
        counted = float(self.spn_counted.value())
        diff = round(counted - expected, 2)
        if abs(diff) <= 0.01:
            self.lbl_diff.setText("✅ مطابق تماماً (0.00 DA)")
            self.lbl_diff.setStyleSheet(
                "background:#ECFDF5; color:#047857; border:1.5px solid #10B981; "
                "border-radius:8px; font-weight:900; font-size:13px;"
            )
        elif diff > 0:
            self.lbl_diff.setText(f"🔵 فائض: +{diff:,.2f} DA".replace(",", " "))
            self.lbl_diff.setStyleSheet(
                "background:#EFF6FF; color:#1D4ED8; border:1.5px solid #3B82F6; "
                "border-radius:8px; font-weight:900; font-size:13px;"
            )
        else:
            self.lbl_diff.setText(f"🚨 عجز: {diff:,.2f} DA".replace(",", " "))
            self.lbl_diff.setStyleSheet(
                "background:#FEF2F2; color:#B91C1C; border:1.5px solid #EF4444; "
                "border-radius:8px; font-weight:900; font-size:13px;"
            )

    def _save_closing(self) -> None:
        if not self.db or not self._report:
            return
        counted = float(self.spn_counted.value())
        expected = float(self._report.get("expected_cash") or 0.0)
        diff = round(counted - expected, 2)
        notes = self.txt_notes.text().strip()

        from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal
        modal = AdminAuthModal(
            data_manager=self.data_manager,
            client_name=f"إغلاق لاكيس ليوم {self._report['date']}",
            requested_amount=counted,
            credit_limit=0.0,
            prior_debt=0.0,
            parent=self,
            window_title="Autorisation Administrateur — Clôture Caisse (Z-Report)",
            header_title="Validation Administrateur Requise (إغلاق يومي للاكيس)",
            amount_label="Montant compté (Cash) :",
            confirm_text="تأكيد وإغلاق لاكيس",
            show_credit_limit=False,
        )
        if modal.exec() != QDialog.Accepted:
            return
        auth_uid = int(getattr(modal, "admin_user_id", None) or self.user_id or 1)
        auth_name = str(getattr(modal, "admin_name", None) or self.user_name)

        reply = QMessageBox.question(
            self,
            "تأكيد الإغلاق اليومي",
            f"هل تريد حفظ إغلاق يوم {self._report['date']}؟\n"
            f"• المتوقّع (Cash): {_fmt(expected)}\n"
            f"• المعدود: {_fmt(counted)}\n"
            f"• الفرق: {diff:+,.2f} DA",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        try:
            res = save_z_report_closing(
                self.db,
                report_data=self._report,
                counted_cash=counted,
                notes=notes,
                user_id=auth_uid,
                user_name=auth_name,
            )
            QMessageBox.information(
                self,
                "تم الحفظ",
                f"✅ تم حفظ الإغلاق اليومي Z-Report #{res['closing_id']} بنجاح.\n"
                + ("⚠️ تم تسجيل تنبيه بالفرق في الرقابة المالية." if abs(diff) > 0.01 else "الصندوق مطابق تماماً!"),
            )
            self.refresh_report()
        except Exception as exc:
            QMessageBox.critical(self, "خطأ", f"تعذر حفظ الإغلاق:\n{exc}")

    def _export_pdf(self) -> None:
        if not self._report:
            return
        r = self._report
        counted = float(self.spn_counted.value())
        diff = round(counted - float(r["expected_cash"]), 2)
        rows_html = "".join(
            f"<tr>"
            f"<td style='border:1px solid #CBD5E1;padding:6px;font-weight:bold;'>{escape(str(b['method']))}</td>"
            f"<td style='border:1px solid #CBD5E1;padding:6px;text-align:center;'>{escape(_fmt(b['pos_sales']))}</td>"
            f"<td style='border:1px solid #CBD5E1;padding:6px;text-align:center;'>{escape(_fmt(b['versements']))}</td>"
            f"<td style='border:1px solid #CBD5E1;padding:6px;text-align:center;'>{escape(_fmt(b['expenses']))}</td>"
            f"<td style='border:1px solid #CBD5E1;padding:6px;text-align:center;font-weight:bold;'>{escape(_fmt(b['net']))}</td>"
            f"</tr>"
            for b in (r.get("breakdown") or [])
        )
        html = f"""
        <html dir="rtl" lang="ar"><head><meta charset="utf-8">
        <style>body {{ font-family:'Segoe UI','Tahoma',sans-serif; color:#0F172A; }}</style></head>
        <body>
          <h2 style="color:#0F766E;margin-bottom:4px;">تقرير الإغلاق اليومي — Z-Report ({escape(r['date'])})</h2>
          <p style="color:#475569;margin-top:0;">المسؤول: {escape(self.user_name)} &nbsp;|&nbsp; عدد الـ BS: {r['bs_count']}</p>
          <table style="width:100%;border-collapse:collapse;margin-top:10px;">
            <thead><tr style="background:#F1F5F9;">
              <th style="border:1px solid #CBD5E1;padding:6px;">وسيلة الدفع</th>
              <th style="border:1px solid #CBD5E1;padding:6px;">مبيعات لاكيس</th>
              <th style="border:1px solid #CBD5E1;padding:6px;">فيرسمون</th>
              <th style="border:1px solid #CBD5E1;padding:6px;">مصاريف</th>
              <th style="border:1px solid #CBD5E1;padding:6px;">الصافي</th>
            </tr></thead>
            <tbody>{rows_html}</tbody>
          </table>
          <div style="margin-top:14px;padding:10px;border:1.5px solid #0F766E;border-radius:6px;background:#F0FDFA;">
            <b>رصيد الافتتاح:</b> {escape(_fmt(r['opening_cash']))} &nbsp;|&nbsp;
            <b>المتوقّع كاش:</b> {escape(_fmt(r['expected_cash']))} &nbsp;|&nbsp;
            <b>المعدود:</b> {escape(_fmt(counted))} &nbsp;|&nbsp;
            <b>الفرق:</b> <span style="color:{'#047857' if abs(diff)<=0.01 else '#B91C1C'};font-weight:bold;">{diff:+,.2f} DA</span>
          </div>
          <p style="margin-top:8px;"><b>غير نقدي (TPE/بنك):</b> {escape(_fmt(r['non_cash_total']))} &nbsp;|&nbsp; <b>الإجمالي العام:</b> {escape(_fmt(r['grand_total']))}</p>
          <p><b>ملاحظات:</b> {escape(self.txt_notes.text().strip() or '—')}</p>
        </body></html>
        """
        try:
            fd, path = tempfile.mkstemp(prefix=f"ZReport_{r['date']}_", suffix=".pdf")
            os.close(fd)
            doc = QTextDocument()
            doc.setHtml(html)
            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(path)
            printer.setPageLayout(
                QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait, QMarginsF(12, 12, 12, 12))
            )
            doc.print_(printer)
            os.startfile(path)
        except Exception as exc:
            QMessageBox.critical(self, "خطأ", f"تعذر إنشاء PDF:\n{exc}")
