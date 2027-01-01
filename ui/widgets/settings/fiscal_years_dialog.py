# -*- coding: utf-8 -*-
"""
ui/widgets/settings/fiscal_years_dialog.py
==========================================
Clean bilingual viewer for automatic Year-End Closing (`Fiscal_Years`):
  - Shows OPEN / CLOSED years with total sales TTC, carry-forward debts, and stock snapshot.
  - Lets admin open any JSON archive file or trigger an immediate rollover check.
"""

from __future__ import annotations

import os
import subprocess
import sys
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from database.fiscal_year_manager import ensure_auto_year_rollover, list_fiscal_years
from i18n import is_rtl
from ui.formatting import format_money


def _fmt_da(v: Any) -> str:
    try:
        return f"{format_money(float(v or 0.0))} DA"
    except Exception:
        return "0 DA"


class FiscalYearsDialog(QDialog):
    def __init__(self, data_manager: Any, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.db = getattr(data_manager, "db", None)
        self._rows: List[Dict[str, Any]] = []
        self.setWindowTitle("السنوات المالية والأرشيف — Exercices Fiscaux")
        self.resize(960, 480)
        self.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        self._build_ui()
        self.refresh_rows()

    def _build_ui(self) -> None:
        self.setStyleSheet(
            """
            QDialog { background:#F8FAFC; }
            QTableWidget { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:8px; font-size:12.5px; }
            QHeaderView::section { background:#0F172A; color:#FFFFFF; font-weight:700; padding:7px 6px; border:none; }
            """
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        hdr = QHBoxLayout()
        title = QLabel("📅 السنوات المالية والإقفال السنوي الآلي (Clôture Annuelle)")
        title.setStyleSheet("font-size:16px; font-weight:800; color:#0F172A;")
        hdr.addWidget(title)
        hdr.addStretch(1)

        btn_check = QPushButton("🔄 فحص وتحديث الآن")
        btn_check.setCursor(Qt.PointingHandCursor)
        btn_check.setStyleSheet(
            "QPushButton { background:#0D9488; color:#FFFFFF; border:none; border-radius:7px; padding:6px 14px; font-weight:700; }"
            "QPushButton:hover { background:#0F766E; }"
        )
        btn_check.clicked.connect(self._on_rollover_check)
        hdr.addWidget(btn_check)
        root.addLayout(hdr)

        hint = QLabel(
            "يتم إقفال كل سنة منتهية تلقائياً وأخذ نسخة أرشيف JSON عند دخول سنة جديدة — "
            "مع بقاء كل بيانات السنوات السابقة متاحة للتصفح وإعادة الطباعة."
        )
        hint.setStyleSheet("font-size:12px; color:#475569;")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels([
            "السنة", "الحالة", "إجمالي المبيعات (TTC)", "الديون المرحّلة",
            "المخزون الافتتاحي", "تاريخ الإقفال", "ملف الأرشيف"
        ])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        hv = self.table.horizontalHeader()
        hv.setSectionResizeMode(QHeaderView.ResizeToContents)
        hv.setSectionResizeMode(6, QHeaderView.Stretch)
        root.addWidget(self.table, 1)

        foot = QHBoxLayout()
        btn_open = QPushButton("📂 فتح ملف الأرشيف (JSON)")
        btn_open.setCursor(Qt.PointingHandCursor)
        btn_open.setStyleSheet(
            "QPushButton { background:#1E40AF; color:#FFFFFF; border:none; border-radius:7px; padding:7px 14px; font-weight:700; }"
            "QPushButton:hover { background:#1D4ED8; }"
        )
        btn_open.clicked.connect(self._on_open_archive)
        foot.addWidget(btn_open)
        foot.addStretch(1)
        btn_close = QPushButton("إغلاق")
        btn_close.setStyleSheet(
            "QPushButton { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:7px; padding:7px 18px; font-weight:700; }"
        )
        btn_close.clicked.connect(self.accept)
        foot.addWidget(btn_close)
        root.addLayout(foot)

    def refresh_rows(self) -> None:
        if not self.db:
            return
        self._rows = list_fiscal_years(self.db)
        self.table.setRowCount(len(self._rows))
        for i, r in enumerate(self._rows):
            st = str(r.get("Status") or "OPEN").upper()
            sm = r.get("summary") or {}
            cf = sm.get("carry_forward") or {}
            vals = [
                str(r.get("Year_Int") or ""),
                "🔒 مقفلة (CLOSED)" if st == "CLOSED" else "✅ مفتوحة (OPEN)",
                _fmt_da(sm.get("total_sales_ttc") or 0) if st == "CLOSED" else "—",
                _fmt_da(cf.get("total_clients_debt") or 0) if st == "CLOSED" else "—",
                f"{int(round(float(cf.get('stock_initial_qty') or 0)))} قطعة" if st == "CLOSED" else "—",
                str(r.get("Closed_At") or "—")[:19],
                str(r.get("Backup_File") or "—"),
            ]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c in (0, 1, 2, 3, 4, 5):
                    it.setTextAlignment(Qt.AlignCenter)
                if c == 1:
                    it.setBackground(QColor("#FEE2E2" if st == "CLOSED" else "#D1FAE5"))
                    it.setForeground(QColor("#991B1B" if st == "CLOSED" else "#065F46"))
                self.table.setItem(i, c, it)
        self.table.resizeRowsToContents()

    def _on_rollover_check(self) -> None:
        if not self.db:
            return
        res = ensure_auto_year_rollover(self.db)
        self.refresh_rows()
        n = len(res.get("closed_years") or [])
        QMessageBox.information(
            self,
            "تم الفحص",
            f"تم إقفال وأرشفة {n} سنة منتهية." if n else "كل السنوات المنتهية مقفلة ومؤرشفة بالفعل.",
        )

    def _on_open_archive(self) -> None:
        row = self.table.currentRow()
        if not (0 <= row < len(self._rows)):
            QMessageBox.information(self, "تنبيه", "اختر سنة من الجدول أولاً.")
            return
        fp = str(self._rows[row].get("Backup_File") or "").strip()
        if not fp or not os.path.exists(fp):
            QMessageBox.warning(self, "غير موجود", "لا يوجد ملف أرشيف لهذه السنة بعد.")
            return
        try:
            if sys.platform.startswith("win"):
                os.startfile(fp)
            else:
                subprocess.Popen(["xdg-open", fp])
        except Exception as err:
            QMessageBox.warning(self, "خطأ", str(err))
