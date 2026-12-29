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
from i18n import get_translator, is_rtl, tr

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
        self._explicit_user_name = user_name or str(
            (getattr(data_manager, "current_user", None) or {}).get("Full_Name")
            or (getattr(data_manager, "current_user", None) or {}).get("Username")
            or ""
        )
        self.user_name = self._explicit_user_name or tr("desks.z_report.default_cashier")
        self._report: Dict[str, Any] = {}

        self.setObjectName("ZReportDialog")
        self.resize(900, 620)
        self.setMinimumSize(820, 580)
        self.setStyleSheet(
            "QDialog#ZReportDialog { background:#F1F5F9; }"
            "QLabel { color:#0F172A; }"
        )

        self._build_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.refresh_report()

    def _make_kpi(self, title: str, accent: str) -> tuple[QFrame, QLabel, QLabel]:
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
        return card, lt, lv

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Header
        hdr = QHBoxLayout()
        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet("font-size:16px; font-weight:900; color:#0F172A;")
        hdr.addWidget(self.lbl_title)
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

        self._quick_date_btns = []
        for offset in (0, -1):
            b = QPushButton()
            b.setFixedHeight(34)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(
                "QPushButton { background:#F0FDFA; color:#0F766E; border:1px solid #99F6E4; "
                "border-radius:7px; padding:0 12px; font-weight:800; }"
                "QPushButton:hover { background:#CCFBF1; }"
            )
            b.clicked.connect(lambda _=False, off=offset: self.date_edit.setDate(QDate.currentDate().addDays(off)))
            hdr.addWidget(b)
            self._quick_date_btns.append(b)

        self.btn_ref = QPushButton()
        self.btn_ref.setFixedHeight(34)
        self.btn_ref.setCursor(Qt.PointingHandCursor)
        self.btn_ref.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFFFFF; border:none; "
            "border-radius:7px; padding:0 14px; font-weight:800; }"
            "QPushButton:hover { background:#0D9488; }"
        )
        self.btn_ref.clicked.connect(self.refresh_report)
        hdr.addWidget(self.btn_ref)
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
        c1, self.lbl_kpi_cash_t, self.lbl_kpi_cash = self._make_kpi("", "#0F766E")
        c2, self.lbl_kpi_noncash_t, self.lbl_kpi_noncash = self._make_kpi("", "#1D4ED8")
        c3, self.lbl_kpi_total_t, self.lbl_kpi_total = self._make_kpi("", "#047857")
        c4, self.lbl_kpi_bs_t, self.lbl_kpi_bs = self._make_kpi("", "#B45309")
        for c in (c1, c2, c3, c4):
            kpis.addWidget(c)
        root.addLayout(kpis)

        # Breakdown table
        self.table = QTableWidget(0, 5)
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

        self.lbl_cnt = QLabel()
        self.lbl_cnt.setStyleSheet("font-size:13px; font-weight:800; color:#0F172A;")
        dl.addWidget(self.lbl_cnt)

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

        self.lbl_diff = QLabel()
        self.lbl_diff.setAlignment(Qt.AlignCenter)
        self.lbl_diff.setFixedHeight(38)
        self.lbl_diff.setMinimumWidth(210)
        dl.addWidget(self.lbl_diff, 1)
        root.addWidget(diff_card)

        # Notes
        self.txt_notes = QLineEdit()
        self.txt_notes.setFixedHeight(34)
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

        self.btn_print = QPushButton()
        self.btn_print.setFixedHeight(38)
        self.btn_print.setCursor(Qt.PointingHandCursor)
        self.btn_print.setStyleSheet(
            "QPushButton { background:#EFF6FF; color:#1D4ED8; border:1.5px solid #93C5FD; "
            "border-radius:8px; padding:0 14px; font-weight:800; }"
            "QPushButton:hover { background:#DBEAFE; }"
        )
        self.btn_print.clicked.connect(self._export_pdf)
        foot.addWidget(self.btn_print)

        self.btn_save = QPushButton()
        self.btn_save.setFixedHeight(38)
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFFFFF; border:none; "
            "border-radius:8px; padding:0 18px; font-weight:900; font-size:12.5px; }"
            "QPushButton:hover { background:#0D9488; }"
        )
        self.btn_save.clicked.connect(self._save_closing)
        foot.addWidget(self.btn_save)

        self.btn_close = QPushButton()
        self.btn_close.setFixedHeight(38)
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setStyleSheet(
            "QPushButton { background:#E2E8F0; color:#334155; border:none; "
            "border-radius:8px; padding:0 16px; font-weight:800; }"
        )
        self.btn_close.clicked.connect(self.accept)
        foot.addWidget(self.btn_close)
        root.addLayout(foot)

    def retranslate_ui(self) -> None:
        self.user_name = self._explicit_user_name or tr("desks.z_report.default_cashier")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.z_report.title"))
        self.lbl_title.setText(tr("desks.z_report.header_title"))
        self._quick_date_btns[0].setText(tr("desks.z_report.btn_today"))
        self._quick_date_btns[1].setText(tr("desks.z_report.btn_yesterday"))
        self.btn_ref.setText(tr("desks.z_report.btn_refresh"))
        self.lbl_kpi_cash_t.setText(tr("desks.z_report.kpi_cash"))
        self.lbl_kpi_noncash_t.setText(tr("desks.z_report.kpi_noncash"))
        self.lbl_kpi_total_t.setText(tr("desks.z_report.kpi_total"))
        self.lbl_kpi_bs_t.setText(tr("desks.z_report.kpi_bs"))
        self.table.setHorizontalHeaderLabels([
            tr("desks.z_report.col_method"),
            tr("desks.z_report.col_sales"),
            tr("desks.z_report.col_versements"),
            tr("desks.z_report.col_expenses"),
            tr("desks.z_report.col_net"),
        ])
        self.lbl_cnt.setText(tr("desks.z_report.lbl_counted"))
        self.txt_notes.setPlaceholderText(tr("desks.z_report.notes_placeholder"))
        self.btn_print.setText(tr("desks.z_report.btn_print_pdf"))
        self.btn_save.setText(tr("desks.z_report.btn_save_closing"))
        self.btn_close.setText(tr("desks.z_report.btn_close"))
        if self._report:
            self._render_report(update_spin=False)
        else:
            self._update_diff_badge()

    def refresh_report(self) -> None:
        if not self.db:
            return
        d_str = self.date_edit.date().toString("yyyy-MM-dd")
        try:
            self._report = build_z_report(self.db, d_str)
        except Exception as exc:
            logger.error("build_z_report failed: %s", exc, exc_info=True)
            QMessageBox.critical(self, tr("common.error"), tr("desks.z_report.err_calc", error=exc))
            return

        self._render_report(update_spin=True)

    def _render_report(self, update_spin: bool = True) -> None:
        d_str = self._report.get("date") or self.date_edit.date().toString("yyyy-MM-dd")
        r = self._report
        self.lbl_kpi_cash.setText(_fmt(r["expected_cash"]))
        self.lbl_kpi_noncash.setText(_fmt(r["non_cash_total"]))
        self.lbl_kpi_total.setText(_fmt(r["grand_total"]))
        self.lbl_kpi_bs.setText(str(int(r["bs_count"])))
        self.lbl_opening_info.setText(
            tr(
                "desks.z_report.opening_info",
                opening=_fmt(r["opening_cash"]),
                pos_count=r["pos_count"],
                versement_count=r["versement_count"],
            )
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
                tr(
                    "desks.z_report.last_closing",
                    date=d_str,
                    counted=_fmt(lc["counted_cash"]),
                    diff=f"{lc['cash_difference']:+,.2f}",
                    name=lc["closed_by_name"],
                    at=lc["closed_at"],
                )
            )
            if update_spin:
                self.spn_counted.setValue(float(lc["counted_cash"]))
        else:
            self.lbl_last_closing.setVisible(False)
            if update_spin:
                self.spn_counted.setValue(float(r["expected_cash"]))

        self._update_diff_badge()

    def _update_diff_badge(self) -> None:
        expected = float(self._report.get("expected_cash") or 0.0)
        counted = float(self.spn_counted.value())
        diff = round(counted - expected, 2)
        if abs(diff) <= 0.01:
            self.lbl_diff.setText(tr("desks.z_report.diff_exact"))
            self.lbl_diff.setStyleSheet(
                "background:#ECFDF5; color:#047857; border:1.5px solid #10B981; "
                "border-radius:8px; font-weight:900; font-size:13px;"
            )
        elif diff > 0:
            self.lbl_diff.setText(tr("desks.z_report.diff_surplus", diff=f"{diff:,.2f}".replace(",", " ")))
            self.lbl_diff.setStyleSheet(
                "background:#EFF6FF; color:#1D4ED8; border:1.5px solid #3B82F6; "
                "border-radius:8px; font-weight:900; font-size:13px;"
            )
        else:
            self.lbl_diff.setText(tr("desks.z_report.diff_deficit", diff=f"{diff:,.2f}".replace(",", " ")))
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
            client_name=tr("desks.z_report.auth_client_label", date=self._report["date"]),
            requested_amount=counted,
            credit_limit=0.0,
            prior_debt=0.0,
            parent=self,
            window_title=tr("desks.z_report.auth_window_title"),
            header_title=tr("desks.z_report.auth_header_title"),
            amount_label=tr("desks.z_report.auth_amount_label"),
            confirm_text=tr("desks.z_report.auth_confirm_text"),
            show_credit_limit=False,
        )
        if modal.exec() != QDialog.Accepted:
            return
        auth_uid = int(getattr(modal, "admin_user_id", None) or self.user_id or 1)
        auth_name = str(getattr(modal, "admin_name", None) or self.user_name)

        reply = QMessageBox.question(
            self,
            tr("desks.z_report.confirm_save_title"),
            tr(
                "desks.z_report.confirm_save_body",
                date=self._report["date"],
                expected=_fmt(expected),
                counted=_fmt(counted),
                diff=f"{diff:+,.2f}",
            ),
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
            note_txt = tr("desks.z_report.save_note_diff") if abs(diff) > 0.01 else tr("desks.z_report.save_note_exact")
            QMessageBox.information(
                self,
                tr("desks.z_report.save_success_title"),
                tr("desks.z_report.save_success_body", id=res["closing_id"], note=note_txt),
            )
            self.refresh_report()
        except Exception as exc:
            QMessageBox.critical(self, tr("common.error"), tr("desks.z_report.err_save", error=exc))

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
        dir_attr = 'dir="rtl" lang="ar"' if is_rtl() else 'dir="ltr" lang="fr"'
        html = f"""
        <html {dir_attr}><head><meta charset="utf-8">
        <style>body {{ font-family:'Segoe UI','Tahoma',sans-serif; color:#0F172A; }}</style></head>
        <body>
          <h2 style="color:#0F766E;margin-bottom:4px;">{escape(tr('desks.z_report.pdf_title', date=r['date']))}</h2>
          <p style="color:#475569;margin-top:0;">{tr('desks.z_report.pdf_meta', user=escape(self.user_name), bs_count=r['bs_count'])}</p>
          <table style="width:100%;border-collapse:collapse;margin-top:10px;">
            <thead><tr style="background:#F1F5F9;">
              <th style="border:1px solid #CBD5E1;padding:6px;">{escape(tr('desks.z_report.col_method'))}</th>
              <th style="border:1px solid #CBD5E1;padding:6px;">{escape(tr('desks.z_report.col_sales'))}</th>
              <th style="border:1px solid #CBD5E1;padding:6px;">{escape(tr('desks.z_report.col_versements'))}</th>
              <th style="border:1px solid #CBD5E1;padding:6px;">{escape(tr('desks.z_report.col_expenses'))}</th>
              <th style="border:1px solid #CBD5E1;padding:6px;">{escape(tr('desks.z_report.col_net'))}</th>
            </tr></thead>
            <tbody>{rows_html}</tbody>
          </table>
          <div style="margin-top:14px;padding:10px;border:1.5px solid #0F766E;border-radius:6px;background:#F0FDFA;">
            <b>{escape(tr('desks.z_report.pdf_opening'))}</b> {escape(_fmt(r['opening_cash']))} &nbsp;|&nbsp;
            <b>{escape(tr('desks.z_report.pdf_expected'))}</b> {escape(_fmt(r['expected_cash']))} &nbsp;|&nbsp;
            <b>{escape(tr('desks.z_report.pdf_counted'))}</b> {escape(_fmt(counted))} &nbsp;|&nbsp;
            <b>{escape(tr('desks.z_report.pdf_diff'))}</b> <span style="color:{'#047857' if abs(diff)<=0.01 else '#B91C1C'};font-weight:bold;">{diff:+,.2f} DA</span>
          </div>
          <p style="margin-top:8px;"><b>{escape(tr('desks.z_report.pdf_noncash'))}</b> {escape(_fmt(r['non_cash_total']))} &nbsp;|&nbsp; <b>{escape(tr('desks.z_report.pdf_grand_total'))}</b> {escape(_fmt(r['grand_total']))}</p>
          <p><b>{escape(tr('desks.z_report.pdf_notes'))}</b> {escape(self.txt_notes.text().strip() or '—')}</p>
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
            QMessageBox.critical(self, tr("common.error"), tr("desks.z_report.err_pdf", error=exc))
