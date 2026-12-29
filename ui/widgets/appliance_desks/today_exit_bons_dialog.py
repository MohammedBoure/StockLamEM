# -*- coding: utf-8 -*-
"""Dialog listing all Bons de Sortie (BS) issued today (or any chosen date)."""
from __future__ import annotations

import logging
from typing import Any, Dict, List

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDateEdit,
    QDialog,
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

from database.gate_exit_manager import list_exit_bonds_by_date
from i18n import get_translator, is_rtl, tr

logger = logging.getLogger(__name__)


class TodayExitBonsDialog(QDialog):
    """Clean overview of all `Bon de Sortie` vouchers issued on a selected date."""

    def __init__(self, parent=None, data_manager: Any = None) -> None:
        super().__init__(parent)
        self.data_manager = data_manager
        self._rows: List[Dict[str, Any]] = []
        self._filtered: List[Dict[str, Any]] = []

        self.resize(1120, 640)
        self._build_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.refresh_data()

    def _make_kpi(self, title: str, accent: str) -> tuple[QFrame, QLabel, QLabel]:
        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background:#FFFFFF; border:1px solid #E2E8F0; "
            f"border-radius:10px; border-right:4px solid {accent}; }}"
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(2)
        lbl_t = QLabel(title)
        lbl_t.setStyleSheet("color:#64748B; font-size:11.5px; font-weight:700; border:none;")
        lbl_v = QLabel("0")
        lbl_v.setStyleSheet(f"color:{accent}; font-size:22px; font-weight:900; border:none;")
        lay.addWidget(lbl_t)
        lay.addWidget(lbl_v)
        return card, lbl_t, lbl_v

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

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
            "padding:0 10px; font-weight:700; font-size:12.5px; }"
        )
        self.date_edit.dateChanged.connect(lambda _d: self.refresh_data())
        hdr.addWidget(self.date_edit)

        self.btn_today = QPushButton()
        self.btn_today.setFixedHeight(34)
        self.btn_today.setCursor(Qt.PointingHandCursor)
        self.btn_today.setStyleSheet(
            "QPushButton { background:#F0FDFA; color:#0F766E; border:1.5px solid #5EEAD4; "
            "border-radius:7px; padding:0 12px; font-weight:800; }"
            "QPushButton:hover { background:#CCFBF1; }"
        )
        self.btn_today.clicked.connect(lambda: self.date_edit.setDate(QDate.currentDate()))
        hdr.addWidget(self.btn_today)

        self.btn_yest = QPushButton()
        self.btn_yest.setFixedHeight(34)
        self.btn_yest.setCursor(Qt.PointingHandCursor)
        self.btn_yest.setStyleSheet(
            "QPushButton { background:#F8FAFC; color:#334155; border:1px solid #CBD5E1; "
            "border-radius:7px; padding:0 12px; font-weight:700; }"
            "QPushButton:hover { background:#E2E8F0; }"
        )
        self.btn_yest.clicked.connect(lambda: self.date_edit.setDate(QDate.currentDate().addDays(-1)))
        hdr.addWidget(self.btn_yest)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setFixedHeight(34)
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFFFFF; border:none; "
            "border-radius:7px; padding:0 14px; font-weight:800; }"
            "QPushButton:hover { background:#0D9488; }"
        )
        self.btn_refresh.clicked.connect(self.refresh_data)
        hdr.addWidget(self.btn_refresh)
        root.addLayout(hdr)

        # KPI cards
        kpis = QHBoxLayout()
        kpis.setSpacing(10)
        c1, self.lbl_kpi_count_t, self.lbl_kpi_count = self._make_kpi("", "#0F766E")
        c2, self.lbl_kpi_qty_t, self.lbl_kpi_qty = self._make_kpi("", "#0369A1")
        c3, self.lbl_kpi_drv_t, self.lbl_kpi_drv = self._make_kpi("", "#B45309")
        c4, self.lbl_kpi_direct_t, self.lbl_kpi_direct = self._make_kpi("", "#475569")
        for c in (c1, c2, c3, c4):
            kpis.addWidget(c)
        root.addLayout(kpis)

        # Search
        self.txt_search = QLineEdit()
        self.txt_search.setFixedHeight(36)
        self.txt_search.setClearButtonEnabled(True)
        self.txt_search.setStyleSheet(
            "QLineEdit { background:#FFFFFF; border:1.5px solid #CBD5E1; border-radius:8px; "
            "padding:0 12px; font-size:12.5px; }"
            "QLineEdit:focus { border-color:#0F766E; }"
        )
        self.txt_search.textChanged.connect(self._apply_filter)
        root.addWidget(self.txt_search)

        # Table
        self.table = QTableWidget(0, 9)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setStyleSheet(
            "QTableWidget { background:#FFFFFF; border:1px solid #E2E8F0; border-radius:8px; "
            "font-size:12px; gridline-color:#F1F5F9; }"
            "QHeaderView::section { background:#F8FAFC; color:#334155; font-weight:800; "
            "padding:8px 6px; border:none; border-bottom:2px solid #CBD5E1; }"
            "QTableWidget::item:selected { background:#E6F4F1; color:#0F172A; }"
        )
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.Interactive)
        self.table.setColumnWidth(3, 170)
        hh.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.Stretch)
        hh.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(7, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(8, QHeaderView.ResizeToContents)
        root.addWidget(self.table, 1)

        # Footer
        foot = QHBoxLayout()
        self.lbl_foot = QLabel("")
        self.lbl_foot.setStyleSheet("color:#64748B; font-size:12px; font-weight:600;")
        foot.addWidget(self.lbl_foot)
        foot.addStretch(1)

        self.btn_close = QPushButton()
        self.btn_close.setFixedHeight(36)
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setStyleSheet(
            "QPushButton { background:#F1F5F9; color:#334155; border:1px solid #CBD5E1; "
            "border-radius:7px; padding:0 18px; font-weight:800; }"
            "QPushButton:hover { background:#E2E8F0; }"
        )
        self.btn_close.clicked.connect(self.accept)
        foot.addWidget(self.btn_close)
        root.addLayout(foot)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.today_exit.title"))
        self.lbl_title.setText(tr("desks.today_exit.header_title"))
        self.btn_today.setText(tr("desks.today_exit.btn_today"))
        self.btn_yest.setText(tr("desks.today_exit.btn_yesterday"))
        self.btn_refresh.setText(tr("desks.today_exit.btn_refresh"))
        self.lbl_kpi_count_t.setText(tr("desks.today_exit.kpi_count"))
        self.lbl_kpi_qty_t.setText(tr("desks.today_exit.kpi_qty"))
        self.lbl_kpi_drv_t.setText(tr("desks.today_exit.kpi_drv"))
        self.lbl_kpi_direct_t.setText(tr("desks.today_exit.kpi_direct"))
        self.txt_search.setPlaceholderText(tr("desks.today_exit.search_placeholder"))
        self.table.setHorizontalHeaderLabels([
            "N° BS",
            tr("desks.today_exit.col_time"),
            "N° Bon",
            tr("desks.today_exit.col_client"),
            tr("desks.today_exit.col_qty"),
            tr("desks.today_exit.col_items"),
            tr("desks.today_exit.col_driver"),
            tr("desks.today_exit.col_storekeeper"),
            tr("desks.today_exit.col_status"),
        ])
        self.btn_close.setText(tr("common.close"))
        self._populate_table()

    def refresh_data(self) -> None:
        db = getattr(self.data_manager, "db", None) if self.data_manager else None
        if not db:
            QMessageBox.warning(self, tr("common.warning"), tr("desks.today_exit.warn_no_db"))
            return
        target_date = self.date_edit.date().toString("yyyy-MM-dd")
        try:
            self._rows = list_exit_bonds_by_date(db, target_date)
        except Exception as exc:
            logger.error("list_exit_bonds_by_date failed: %s", exc, exc_info=True)
            QMessageBox.critical(self, tr("common.error"), tr("desks.today_exit.err_load", error=exc))
            self._rows = []
        self._apply_filter()

    def _apply_filter(self) -> None:
        q = self.txt_search.text().strip().lower()
        if not q:
            self._filtered = list(self._rows)
        else:
            self._filtered = [
                r
                for r in self._rows
                if q in " ".join(
                    [
                        r.get("exit_bond_number", ""),
                        r.get("order_number", ""),
                        r.get("gate_pass", ""),
                        r.get("client_name", ""),
                        r.get("transporter_name", ""),
                        r.get("items_summary", ""),
                        r.get("storekeeper_name", ""),
                    ]
                ).lower()
            ]
        self._populate_table()

    def _populate_table(self) -> None:
        rows = self._filtered
        self.table.setRowCount(len(rows))
        bold_f = QFont()
        bold_f.setBold(True)
        mono_f = QFont("Consolas", 10, QFont.Bold)

        total_qty = 0
        with_drv = 0
        direct = 0

        for idx, r in enumerate(rows):
            self.table.setRowHeight(idx, 38)
            qty = int(r.get("scanned_qty") or 0)
            total_qty += qty
            drv = str(r.get("transporter_name") or "").strip()
            if drv:
                with_drv += 1
            else:
                direct += 1

            it_bs = QTableWidgetItem(str(r.get("exit_bond_number") or "—"))
            it_bs.setFont(mono_f)
            it_bs.setForeground(QColor("#0F766E"))
            it_bs.setTextAlignment(Qt.AlignCenter)

            it_tm = QTableWidgetItem(str(r.get("exit_time") or "—"))
            it_tm.setTextAlignment(Qt.AlignCenter)

            it_ord = QTableWidgetItem(str(r.get("order_number") or "—"))
            it_ord.setFont(mono_f)
            it_ord.setTextAlignment(Qt.AlignCenter)

            it_cli = QTableWidgetItem(str(r.get("client_name") or "—"))
            it_cli.setFont(bold_f)

            it_qty = QTableWidgetItem(str(qty))
            it_qty.setFont(bold_f)
            it_qty.setForeground(QColor("#0369A1"))
            it_qty.setTextAlignment(Qt.AlignCenter)

            items_txt = str(r.get("items_summary") or "—")
            it_items = QTableWidgetItem(items_txt)
            it_items.setToolTip(items_txt)

            it_drv = QTableWidgetItem(drv if drv else tr("desks.today_exit.driver_direct"))
            it_drv.setTextAlignment(Qt.AlignCenter)
            it_drv.setForeground(QColor("#B45309" if drv else "#64748B"))

            it_sk = QTableWidgetItem(str(r.get("storekeeper_name") or "—"))
            it_sk.setTextAlignment(Qt.AlignCenter)

            st = str(r.get("exit_status") or "").upper()
            is_ret_depot = bool(r.get("depot_returned"))
            if st == "CANCELLED":
                st_txt, st_fg, st_bg = tr("desks.today_exit.status_cancelled"), "#B91C1C", "#FEE2E2"
            elif is_ret_depot:
                rq = int(r.get("depot_returned_qty") or 0)
                st_txt = tr("desks.today_exit.status_returned", qty=rq)
                st_fg, st_bg = "#92400E", "#FEF3C7"
            else:
                st_txt, st_fg, st_bg = tr("desks.today_exit.status_closed"), "#047857", "#ECFDF5"
            it_st = QTableWidgetItem(st_txt)
            it_st.setFont(bold_f)
            it_st.setForeground(QColor(st_fg))
            it_st.setBackground(QColor(st_bg))
            it_st.setTextAlignment(Qt.AlignCenter)
            if is_ret_depot:
                it_st.setToolTip(
                    tr(
                        "desks.today_exit.return_tooltip",
                        at=r.get("depot_returned_at") or "—",
                        qty=r.get("depot_returned_qty") or 0,
                        reason=r.get("depot_return_reason") or "—",
                    )
                )

            for c, it in enumerate((it_bs, it_tm, it_ord, it_cli, it_qty, it_items, it_drv, it_sk, it_st)):
                self.table.setItem(idx, c, it)

        self.lbl_kpi_count.setText(str(len(rows)))
        self.lbl_kpi_qty.setText(str(total_qty))
        self.lbl_kpi_drv.setText(str(with_drv))
        self.lbl_kpi_direct.setText(str(direct))
        d_txt = self.date_edit.date().toString("yyyy-MM-dd")
        self.lbl_foot.setText(tr("desks.today_exit.foot_count", count=len(rows), date=d_txt))
