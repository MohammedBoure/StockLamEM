# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/monthly_report_dialog.py
===================================================
Clean Admin RTL dialog displaying Monthly Sales (TPE/Bank vs Cash),
G50 HT/TVA 19%/TTC totals, Expenses/Décharges, and Blind Close discrepancies,
with 1-click A4 PDF export for the Comptable.
"""

from __future__ import annotations

import os
import tempfile
from datetime import date
from typing import Any, Dict, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from database.monthly_accounting_report import (
    build_monthly_accounting_summary,
    export_monthly_accounting_pdf,
)


class MonthlyAccountingDialog(QDialog):
    def __init__(self, parent: Optional[QWidget] = None, data_manager: Any = None):
        super().__init__(parent)
        self.data_manager = data_manager
        self._summary: Dict[str, Any] = {}
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setWindowTitle("📊 التقرير الشهري للمحاسبة و G50 (TPE / Cash)")
        self.resize(780, 520)
        self._build_ui()
        self._refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        top = QHBoxLayout()
        top.addWidget(QLabel("السنة:"))
        self.spn_year = QSpinBox()
        self.spn_year.setRange(2020, 2035)
        self.spn_year.setValue(date.today().year)
        top.addWidget(self.spn_year)

        top.addWidget(QLabel("الشهر:"))
        self.cmb_month = QComboBox()
        for m in range(1, 13):
            self.cmb_month.addItem(f"{m:02d}", m)
        self.cmb_month.setCurrentIndex(date.today().month - 1)
        top.addWidget(self.cmb_month)

        btn_load = QPushButton("🔄 عرض التقرير")
        btn_load.setCursor(Qt.PointingHandCursor)
        btn_load.clicked.connect(self._refresh)
        top.addWidget(btn_load)

        self.chk_tpe_only = QCheckBox("💳 G50 على TPE / البنك فقط (بدون Cash)")
        self.chk_tpe_only.setStyleSheet("font-weight:800; color:#1E40AF; margin-right:8px;")
        self.chk_tpe_only.toggled.connect(self._refresh)
        top.addWidget(self.chk_tpe_only)

        top.addStretch(1)
        root.addLayout(top)

        kpi = QHBoxLayout()
        kpi.setSpacing(10)
        self.lbl_bank = self._kpi_box("#1E40AF", "#DBEAFE")
        self.lbl_cash = self._kpi_box("#0F766E", "#CCFBF1")
        self.lbl_disc = self._kpi_box("#92400E", "#FEF3C7")
        kpi.addWidget(self.lbl_bank, 1)
        kpi.addWidget(self.lbl_cash, 1)
        kpi.addWidget(self.lbl_disc, 1)
        root.addLayout(kpi)

        self.tbl = QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels(["القناة", "HT", "TVA 19%", "TTC"])
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        hh = self.tbl.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        for c in (1, 2, 3):
            hh.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        root.addWidget(self.tbl, 1)

        self.lbl_footer = QLabel("")
        self.lbl_footer.setStyleSheet("color:#334155; font-size:12px; font-weight:700;")
        root.addWidget(self.lbl_footer)

        bot = QHBoxLayout()
        btn_pdf = QPushButton("🖨️ طباعة كشف المحاسب A4 (G50)")
        btn_pdf.setFixedHeight(38)
        btn_pdf.setCursor(Qt.PointingHandCursor)
        btn_pdf.setStyleSheet(
            "QPushButton { background:#1D4ED8; color:white; font-weight:800; "
            "border-radius:7px; padding:0 16px; }"
        )
        btn_pdf.clicked.connect(self._on_print)
        bot.addWidget(btn_pdf)
        bot.addStretch(1)
        btn_close = QPushButton("إغلاق")
        btn_close.clicked.connect(self.accept)
        bot.addWidget(btn_close)
        root.addLayout(bot)

    @staticmethod
    def _kpi_box(fg: str, bg: str) -> QLabel:
        lbl = QLabel("")
        lbl.setAlignment(Qt.AlignCenter)
        lbl.setStyleSheet(
            f"QLabel {{ background:{bg}; border:1.5px solid {fg}; border-radius:8px; padding:10px; }}"
        )
        return lbl

    def _refresh(self) -> None:
        db = getattr(self.data_manager, "db", None) if self.data_manager is not None else None
        s = build_monthly_accounting_summary(
            year=int(self.spn_year.value()),
            month=int(self.cmb_month.currentData()),
            db=db,
        )
        self._summary = s
        b, c, t = s["bank_tpe"], s["cash"], s["total"]
        tpe_only = self.chk_tpe_only.isChecked() if hasattr(self, "chk_tpe_only") else False
        g50_base = b if tpe_only else t

        self.lbl_bank.setText(
            f"<div style='font-size:11px;color:#1E40AF;'>💳 البنك (TPE + التحويلات)</div>"
            f"<div style='font-size:16px;font-weight:800;color:#1E40AF;' dir='ltr'>{b['ttc']:,.0f} DA</div>"
            f"<div style='font-size:10px;color:#1E40AF;' dir='ltr'>TVA: {b['tva']:,.0f} DA</div>"
        )
        self.lbl_cash.setVisible(not tpe_only)
        self.lbl_cash.setText(
            f"<div style='font-size:11px;color:#0F766E;'>💵 الكاش (الدرج)</div>"
            f"<div style='font-size:16px;font-weight:800;color:#0F766E;' dir='ltr'>{c['ttc']:,.0f} DA</div>"
            f"<div style='font-size:10px;color:#0F766E;' dir='ltr'>TVA: {c['tva']:,.0f} DA</div>"
        )
        self.lbl_disc.setText(
            f"<div style='font-size:11px;color:#92400E;'>⚠️ فروقات لاكاس ({s['sessions_count']} جلسة)</div>"
            f"<div style='font-size:14px;font-weight:800;color:#92400E;' dir='ltr'>Cash: {s['cash_diff_total']:+,.0f}</div>"
            f"<div style='font-size:10px;color:#92400E;' dir='ltr'>TPE: {s['card_diff_total']:+,.0f}</div>"
        )

        if tpe_only:
            rows = [("💳 أساس G50 (TPE / البنك فقط — بدون Cash)", g50_base)]
        else:
            rows = [
                ("💳 البنك (TPE + تحويلات)", b),
                ("💵 الكاش (الدرج)", c),
                ("Σ إجمالي المبيعات (شامل Crédit / Versement)", t),
            ]
        self.tbl.setRowCount(0)
        for name, grp in rows:
            ri = self.tbl.rowCount()
            self.tbl.insertRow(ri)
            for col, val in enumerate((name, f"{grp['ht']:,.2f} DA", f"{grp['tva']:,.2f} DA", f"{grp['ttc']:,.2f} DA")):
                it = QTableWidgetItem(val)
                it.setTextAlignment((Qt.AlignRight | Qt.AlignVCenter) if col == 0 else Qt.AlignCenter)
                self.tbl.setItem(ri, col, it)

        self.lbl_footer.setText(
            f"عدد الفواتير: {s['invoice_count']}  |  "
            f"إجمالي المصاريف / Décharges: {s['total_expenses']:,.2f} DA  |  "
            f"جلسات بها فرق جرد: {len(s['discrepancy_sessions'])}"
        )

    def _on_print(self) -> None:
        fd, path = tempfile.mkstemp(prefix=f"g50_{self._summary.get('period_label', 'month')}_", suffix=".pdf")
        os.close(fd)
        try:
            export_monthly_accounting_pdf(path, self._summary, tpe_only=self.chk_tpe_only.isChecked())
            os.startfile(path)
        except Exception as exc:
            QMessageBox.warning(self, "طباعة الكشف", f"تعذّر الفتح: {exc}\n{path}")
