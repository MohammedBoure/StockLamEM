# -*- coding: utf-8 -*-
"""
Unified read-only Bon d'Entrée (Supplier + Warehouse BL) Trace Dialog.

Shared by `La Caisse -> Les bons récents` and `Gestion Magasin` so staff can
inspect every goods arrival (from Suppliers via `Achats & Entrées` OR from
Warehouses `ETS Kenioua` / `Magasin Jijel` via validated pickup slips) strictly
as an informational trace — ZERO stock or cash mutations.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from database.reception_trace import fetch_recent_reception_traces
from i18n import get_translator, is_rtl, tr
from ui.icons import get_duotone_icon


class ReceptionTraceDialog(QDialog):
    """Read-only trace viewer for Supplier + Warehouse Bons d'Entrée."""

    def __init__(
        self,
        data_manager: Any = None,
        parent: Optional[QWidget] = None,
        focus_br_id: Optional[int] = None,
        initial_today_only: bool = False,
        single_bon: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self._focus_br_id = focus_br_id
        self._single_bon = single_bon
        self._today_only = bool(initial_today_only)
        self._source_filter = "ALL"  # ALL | SUPPLIER | WAREHOUSE
        self._traces: List[Dict[str, Any]] = []
        self._filtered: List[Dict[str, Any]] = []

        self.setObjectName("ReceptionTraceDialog")
        self.resize(1040 if single_bon is None else 780, 610 if single_bon is None else 470)
        self.setStyleSheet(
            "QDialog#ReceptionTraceDialog { background:#F8FAFC; }"
            "QFrame#TraceCard { background:#FFFFFF; border:1px solid #E2E8F0; border-radius:10px; }"
            "QFrame#TraceBanner { background:#E0F2FE; border:1.5px solid #7DD3FC; border-radius:9px; }"
            "QLabel { border:none; background:transparent; color:#0F172A; }"
        )
        self._build_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self._load_data()

    def _build_kpi_pill(self, bg: str, fg: str, bd: str) -> QLabel:
        lbl = QLabel("—")
        lbl.setAlignment(Qt.AlignCenter)
        lbl.setStyleSheet(
            f"background:{bg}; color:{fg}; border:1.5px solid {bd}; "
            "border-radius:8px; padding:5px 12px; font-size:12px; font-weight:800;"
        )
        return lbl

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        banner = QFrame()
        banner.setObjectName("TraceBanner")
        bl = QHBoxLayout(banner)
        bl.setContentsMargins(12, 8, 12, 8)
        bl.setSpacing(8)
        b_ic = QLabel()
        b_ic.setPixmap(get_duotone_icon("procurement", 18).pixmap(18, 18))
        bl.addWidget(b_ic)
        self.lbl_banner = QLabel()
        self.lbl_banner.setWordWrap(True)
        self.lbl_banner.setStyleSheet("font-size:12px; font-weight:800; color:#0369A1;")
        bl.addWidget(self.lbl_banner, 1)
        root.addWidget(banner)

        if self._single_bon is not None:
            self._build_detail_card(root, self._single_bon)
        else:
            kpi_row = QHBoxLayout()
            kpi_row.setSpacing(8)
            self.lbl_kpi_total = self._build_kpi_pill("#F1F5F9", "#0F172A", "#CBD5E1")
            self.lbl_kpi_sup = self._build_kpi_pill("#E0F2FE", "#0369A1", "#7DD3FC")
            self.lbl_kpi_wh = self._build_kpi_pill("#DCFCE7", "#047857", "#6EE7B7")
            self.lbl_kpi_qty = self._build_kpi_pill("#FEF3C7", "#92400E", "#FCD34D")
            for w in (self.lbl_kpi_total, self.lbl_kpi_sup, self.lbl_kpi_wh, self.lbl_kpi_qty):
                kpi_row.addWidget(w)
            kpi_row.addStretch(1)
            root.addLayout(kpi_row)

            bar = QHBoxLayout()
            bar.setSpacing(6)

            self.txt_search = QLineEdit()
            self.txt_search.setObjectName("TxtReceptionTraceSearch")
            self.txt_search.setClearButtonEnabled(True)
            self.txt_search.setFixedHeight(32)
            self.txt_search.setStyleSheet(
                "QLineEdit#TxtReceptionTraceSearch { background:#FFFFFF; border:1.5px solid #CBD5E1; "
                "border-radius:7px; padding:0 10px; font-size:12px; color:#0F172A; }"
                "QLineEdit#TxtReceptionTraceSearch:focus { border-color:#0284C7; }"
            )
            self.txt_search.textChanged.connect(self._apply_filter)
            bar.addWidget(self.txt_search, 1)

            self._source_btns: Dict[str, QPushButton] = {}
            for code, icon_name, active_bg in (
                ("ALL", None, "#0F172A"),
                ("SUPPLIER", "procurement", "#0284C7"),
                ("WAREHOUSE", "truck_delivery", "#059669"),
            ):
                b = QPushButton()
                b.setCheckable(True)
                b.setChecked(self._source_filter == code)
                b.setFixedHeight(32)
                b.setCursor(Qt.PointingHandCursor)
                if icon_name:
                    b.setIcon(get_duotone_icon(icon_name, 14))
                    b.setIconSize(QSize(14, 14))
                b.setStyleSheet(
                    "QPushButton { background:#FFFFFF; color:#334155; border:1.5px solid #CBD5E1; "
                    "border-radius:7px; padding:0 10px; font-size:11.5px; font-weight:800; }"
                    f"QPushButton:checked {{ background:{active_bg}; color:#FFFFFF; border-color:{active_bg}; }}"
                )
                b.clicked.connect(lambda _c=False, c=code: self._set_source_filter(c))
                self._source_btns[code] = b
                bar.addWidget(b)

            self.btn_today = QPushButton()
            self.btn_all = QPushButton()
            for b, is_td in ((self.btn_today, True), (self.btn_all, False)):
                b.setCheckable(True)
                b.setChecked(self._today_only == is_td)
                b.setFixedHeight(32)
                b.setCursor(Qt.PointingHandCursor)
                b.setStyleSheet(
                    "QPushButton { background:#FFFFFF; color:#334155; border:1.5px solid #CBD5E1; "
                    "border-radius:7px; padding:0 10px; font-size:11.5px; font-weight:700; }"
                    "QPushButton:checked { background:#0F766E; color:#FFFFFF; border-color:#0F766E; }"
                )
                b.clicked.connect(lambda _c=False, td=is_td: self._set_today_filter(td))
                bar.addWidget(b)

            self.btn_refresh = QPushButton()
            self.btn_refresh.setIcon(get_duotone_icon("refresh", 15))
            self.btn_refresh.setIconSize(QSize(15, 15))
            self.btn_refresh.setFixedSize(34, 32)
            self.btn_refresh.setCursor(Qt.PointingHandCursor)
            self.btn_refresh.setStyleSheet(
                "QPushButton { background:#FFFFFF; color:#334155; border:1px solid #CBD5E1; "
                "border-radius:7px; }"
                "QPushButton:hover { background:#F1F5F9; }"
            )
            self.btn_refresh.clicked.connect(self._load_data)
            bar.addWidget(self.btn_refresh)
            root.addLayout(bar)

            splitter = QSplitter(Qt.Vertical)
            splitter.setChildrenCollapsible(False)

            self.list_table = QTableWidget(0, 7)
            self.list_table.setObjectName("ReceptionTraceListTable")
            self.list_table.verticalHeader().setVisible(False)
            self.list_table.verticalHeader().setDefaultSectionSize(40)
            self.list_table.setSelectionBehavior(QTableWidget.SelectRows)
            self.list_table.setSelectionMode(QTableWidget.SingleSelection)
            self.list_table.setEditTriggers(QTableWidget.NoEditTriggers)
            self.list_table.setAlternatingRowColors(True)
            self.list_table.setStyleSheet(
                "QTableWidget#ReceptionTraceListTable { background:#FFFFFF; border:1px solid #E2E8F0; "
                "border-radius:8px; font-size:12px; color:#0F172A; }"
                "QTableWidget#ReceptionTraceListTable::item { padding:4px 6px; }"
                "QHeaderView::section { background:#F1F5F9; color:#334155; font-weight:800; "
                "padding:6px; border:none; border-bottom:1.5px solid #CBD5E1; }"
                "QTableWidget#ReceptionTraceListTable::item:selected { background:#E0F2FE; color:#0C4A6E; }"
            )
            lh = self.list_table.horizontalHeader()
            lh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
            lh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
            lh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
            lh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
            lh.setSectionResizeMode(4, QHeaderView.Stretch)
            lh.setSectionResizeMode(5, QHeaderView.ResizeToContents)
            lh.setSectionResizeMode(6, QHeaderView.ResizeToContents)
            self.list_table.itemSelectionChanged.connect(self._on_row_selected)
            splitter.addWidget(self.list_table)

            detail_card = QFrame()
            detail_card.setObjectName("TraceCard")
            dl = QVBoxLayout(detail_card)
            dl.setContentsMargins(10, 8, 10, 8)
            dl.setSpacing(6)
            self.lbl_detail_hdr = QLabel()
            self.lbl_detail_hdr.setStyleSheet("font-size:12.5px; font-weight:800; color:#0369A1;")
            dl.addWidget(self.lbl_detail_hdr)

            self.items_table = self._make_items_table()
            dl.addWidget(self.items_table, 1)
            splitter.addWidget(detail_card)
            splitter.setSizes([270, 200])
            root.addWidget(splitter, 1)

        btn_row = QHBoxLayout()
        self.lbl_footer = QLabel("")
        self.lbl_footer.setStyleSheet("font-size:11.5px; font-weight:700; color:#475569;")
        btn_row.addWidget(self.lbl_footer, 1)

        self.btn_close = QPushButton()
        self.btn_close.setFixedHeight(34)
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setStyleSheet(
            "QPushButton { background:#FFFFFF; color:#334155; border:1px solid #CBD5E1; "
            "border-radius:7px; padding:0 18px; font-size:12px; font-weight:700; }"
            "QPushButton:hover { background:#F1F5F9; }"
        )
        self.btn_close.clicked.connect(self.accept)
        btn_row.addWidget(self.btn_close)
        root.addLayout(btn_row)

    def _make_items_table(self) -> QTableWidget:
        tbl = QTableWidget(0, 4)
        tbl.setObjectName("ReceptionTraceItemsTable")
        tbl.verticalHeader().setVisible(False)
        tbl.verticalHeader().setDefaultSectionSize(34)
        tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        tbl.setSelectionBehavior(QTableWidget.SelectRows)
        tbl.setAlternatingRowColors(True)
        tbl.setStyleSheet(
            "QTableWidget#ReceptionTraceItemsTable { background:#FFFFFF; border:1px solid #E2E8F0; "
            "border-radius:7px; font-size:12px; color:#0F172A; }"
            "QTableWidget#ReceptionTraceItemsTable::item { padding:3px 6px; }"
            "QHeaderView::section { background:#F8FAFC; color:#475569; font-weight:800; "
            "padding:5px; border:none; border-bottom:1px solid #CBD5E1; }"
        )
        hh = tbl.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        return tbl

    def _build_detail_card(self, root: QVBoxLayout, bon: Dict[str, Any]) -> None:
        card = QFrame()
        card.setObjectName("TraceCard")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(8)

        self.lbl_single_title = QLabel()
        self.lbl_single_title.setWordWrap(True)
        is_wh = str(bon.get("Entry_Source") or "").upper() == "WAREHOUSE"
        color = "#047857" if is_wh else "#0369A1"
        self.lbl_single_title.setStyleSheet(f"font-size:15px; font-weight:900; color:{color};")
        cl.addWidget(self.lbl_single_title)

        self.lbl_single_meta = QLabel()
        self.lbl_single_meta.setWordWrap(True)
        self.lbl_single_meta.setStyleSheet("font-size:12px; font-weight:700; color:#334155;")
        cl.addWidget(self.lbl_single_meta)

        self.items_table = self._make_items_table()
        self._populate_items(bon.get("Items") or [])
        cl.addWidget(self.items_table, 1)

        self.lbl_single_note = None
        if bon.get("Variance_Notes"):
            self.lbl_single_note = QLabel()
            self.lbl_single_note.setWordWrap(True)
            self.lbl_single_note.setStyleSheet("font-size:11.5px; color:#64748B;")
            cl.addWidget(self.lbl_single_note)

        root.addWidget(card, 1)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        self.setWindowTitle(tr("desks.reception_trace.window_title"))
        self.lbl_banner.setText(tr("desks.reception_trace.banner"))
        self.btn_close.setText(tr("common.close"))
        self.items_table.setHorizontalHeaderLabels([
            tr("desks.reception_trace.item_col_product"),
            tr("desks.reception_trace.item_col_ref"),
            tr("desks.reception_trace.item_col_qty"),
            tr("desks.reception_trace.item_col_note"),
        ])

        if self._single_bon is not None:
            bon = self._single_bon
            is_wh = str(bon.get("Entry_Source") or "").upper() == "WAREHOUSE"
            badge = tr("desks.reception_trace.badge_warehouse" if is_wh else "desks.reception_trace.badge_supplier")
            self.lbl_single_title.setText(
                f"{badge}  •  {bon.get('Order_Number') or ''}  —  {bon.get('Supplier_Name') or ''}"
            )
            bl_ref = bon.get("Supplier_BL_Ref") or "—"
            drv = bon.get("Driver_Name") or bon.get("Received_By") or "—"
            self.lbl_single_meta.setText(
                tr(
                    "desks.reception_trace.single_meta",
                    bl=bl_ref,
                    date=bon.get("Reception_Date") or "—",
                    qty=int(bon.get("Total_Qty") or 0),
                    receiver=drv,
                )
            )
            if self.lbl_single_note is not None:
                self.lbl_single_note.setText(
                    tr("desks.reception_trace.note_line", note=bon.get("Variance_Notes") or "")
                )
            return

        self.txt_search.setPlaceholderText(tr("desks.reception_trace.search_ph"))
        self._source_btns["ALL"].setText(tr("desks.reception_trace.src_all"))
        self._source_btns["SUPPLIER"].setText(tr("desks.reception_trace.src_supplier"))
        self._source_btns["WAREHOUSE"].setText(tr("desks.reception_trace.src_warehouse"))
        self.btn_today.setText(tr("desks.reception_trace.btn_today"))
        self.btn_all.setText(tr("desks.reception_trace.btn_all_days"))
        self.btn_refresh.setToolTip(tr("desks.reception_trace.btn_refresh_tip"))
        self.list_table.setHorizontalHeaderLabels([
            tr("desks.reception_trace.col_type"),
            tr("desks.reception_trace.col_ref"),
            tr("desks.reception_trace.col_source"),
            tr("desks.reception_trace.col_date"),
            tr("desks.reception_trace.col_items"),
            tr("desks.reception_trace.col_qty"),
            tr("desks.reception_trace.col_receiver"),
        ])
        self._update_kpis()
        self._render_list()

    def _set_source_filter(self, code: str) -> None:
        self._source_filter = code
        for k, b in self._source_btns.items():
            b.setChecked(k == code)
        self._apply_filter()

    def _set_today_filter(self, today_only: bool) -> None:
        self._today_only = bool(today_only)
        self.btn_today.setChecked(self._today_only)
        self.btn_all.setChecked(not self._today_only)
        self._load_data()

    def _load_data(self) -> None:
        if self._single_bon is not None:
            return
        self._traces = fetch_recent_reception_traces(
            data_manager=self.data_manager,
            limit=120,
            only_today=self._today_only,
        )
        self._apply_filter()

    def _apply_filter(self) -> None:
        q = self.txt_search.text().strip().lower() if hasattr(self, "txt_search") else ""
        filtered: List[Dict[str, Any]] = []
        for t in self._traces:
            if self._source_filter != "ALL" and str(t.get("Entry_Source") or "SUPPLIER").upper() != self._source_filter:
                continue
            if q:
                hay = " ".join([
                    str(t.get("Order_Number") or ""),
                    str(t.get("Supplier_BL_Ref") or ""),
                    str(t.get("Supplier_Name") or ""),
                    str(t.get("Driver_Name") or ""),
                    str(t.get("Received_By") or ""),
                    str(t.get("Items_Summary") or ""),
                ]).lower()
                if q not in hay:
                    continue
            filtered.append(t)
        self._filtered = filtered
        self._update_kpis()
        self._render_list()

    def _update_kpis(self) -> None:
        cnt_all = len(self._traces)
        cnt_sup = sum(1 for x in self._traces if str(x.get("Entry_Source") or "") == "SUPPLIER")
        cnt_wh = sum(1 for x in self._traces if str(x.get("Entry_Source") or "") == "WAREHOUSE")
        qty_tot = sum(int(x.get("Total_Qty") or 0) for x in self._filtered)
        self.lbl_kpi_total.setText(tr("desks.reception_trace.kpi_total", count=cnt_all))
        self.lbl_kpi_sup.setText(tr("desks.reception_trace.kpi_supplier", count=cnt_sup))
        self.lbl_kpi_wh.setText(tr("desks.reception_trace.kpi_warehouse", count=cnt_wh))
        self.lbl_kpi_qty.setText(tr("desks.reception_trace.kpi_qty", qty=qty_tot))

    def _render_list(self) -> None:
        self.list_table.setRowCount(0)
        sel_row = -1
        for r_idx, t in enumerate(self._filtered):
            self.list_table.insertRow(r_idx)
            if self._focus_br_id is not None and t.get("BR_ID") and int(t.get("BR_ID") or 0) == int(self._focus_br_id):
                sel_row = r_idx

            is_wh = str(t.get("Entry_Source") or "").upper() == "WAREHOUSE"
            type_txt = tr("desks.reception_trace.src_warehouse" if is_wh else "desks.reception_trace.src_supplier")
            type_lbl = QLabel(type_txt)
            type_lbl.setAlignment(Qt.AlignCenter)
            if is_wh:
                type_lbl.setStyleSheet(
                    "background:#DCFCE7; color:#047857; border:1px solid #6EE7B7; "
                    "border-radius:8px; padding:2px 8px; font-size:11px; font-weight:800;"
                )
            else:
                type_lbl.setStyleSheet(
                    "background:#E0F2FE; color:#0369A1; border:1px solid #7DD3FC; "
                    "border-radius:8px; padding:2px 8px; font-size:11px; font-weight:800;"
                )
            tw = QWidget()
            tw.setStyleSheet("background:transparent;")
            tl = QHBoxLayout(tw)
            tl.setContentsMargins(4, 2, 4, 2)
            tl.addWidget(type_lbl)
            it_t = QTableWidgetItem("")
            type_lbl.ensurePolished()
            it_t.setSizeHint(type_lbl.sizeHint())
            self.list_table.setItem(r_idx, 0, it_t)
            self.list_table.setCellWidget(r_idx, 0, tw)

            it_ref = QTableWidgetItem(str(t.get("Order_Number") or ""))
            it_ref.setFont(QFont("Consolas", 10, QFont.Bold))
            it_ref.setForeground(QColor("#047857" if is_wh else "#0369A1"))
            self.list_table.setItem(r_idx, 1, it_ref)

            it_sup = QTableWidgetItem(str(t.get("Supplier_Name") or ""))
            it_sup.setFont(QFont("Segoe UI", 10, QFont.DemiBold))
            self.list_table.setItem(r_idx, 2, it_sup)

            it_dt = QTableWidgetItem(str(t.get("Reception_Date") or ""))
            it_dt.setTextAlignment(Qt.AlignCenter)
            self.list_table.setItem(r_idx, 3, it_dt)

            it_sum = QTableWidgetItem(str(t.get("Items_Summary") or "—"))
            it_sum.setToolTip(str(t.get("Items_Summary") or ""))
            self.list_table.setItem(r_idx, 4, it_sum)

            it_qty = QTableWidgetItem(f"+{int(t.get('Total_Qty') or 0)}")
            it_qty.setTextAlignment(Qt.AlignCenter)
            it_qty.setFont(QFont("Segoe UI", 10, QFont.Bold))
            it_qty.setForeground(QColor("#047857"))
            self.list_table.setItem(r_idx, 5, it_qty)

            who = str(t.get("Driver_Name") or t.get("Received_By") or "—")
            it_rec = QTableWidgetItem(who)
            it_rec.setTextAlignment(Qt.AlignCenter)
            self.list_table.setItem(r_idx, 6, it_rec)

        tot_qty = sum(int(t.get("Total_Qty") or 0) for t in self._filtered)
        scope = tr("desks.reception_trace.scope_today" if self._today_only else "desks.reception_trace.scope_all")
        self.lbl_footer.setText(
            tr("desks.reception_trace.footer", count=len(self._filtered), scope=scope, qty=tot_qty)
        )
        if self._filtered:
            self.list_table.selectRow(sel_row if sel_row >= 0 else 0)
            self._on_row_selected()
        else:
            self.items_table.setRowCount(0)
            self.lbl_detail_hdr.setText(tr("desks.reception_trace.empty_state"))

    def _on_row_selected(self) -> None:
        r = self.list_table.currentRow()
        if not (0 <= r < len(self._filtered)):
            return
        t = self._filtered[r]
        is_wh = str(t.get("Entry_Source") or "").upper() == "WAREHOUSE"
        tag = tr("desks.reception_trace.src_warehouse" if is_wh else "desks.reception_trace.src_supplier")
        self.lbl_detail_hdr.setText(
            f"{tag}  •  {t.get('Order_Number')}  —  {t.get('Supplier_Name')}  ({t.get('Reception_Date')})"
        )
        self._populate_items(t.get("Items") or [])

    def _populate_items(self, items: List[Dict[str, Any]]) -> None:
        self.items_table.setRowCount(0)
        for idx, it in enumerate(items):
            self.items_table.insertRow(idx)
            self.items_table.setItem(idx, 0, QTableWidgetItem(str(it.get("Product_Name") or "")))
            it_ref = QTableWidgetItem(str(it.get("Reference") or "—"))
            it_ref.setTextAlignment(Qt.AlignCenter)
            self.items_table.setItem(idx, 1, it_ref)
            q = int(float(it.get("Qty_Received") or 0))
            it_q = QTableWidgetItem(f"+{q}")
            it_q.setTextAlignment(Qt.AlignCenter)
            it_q.setFont(QFont("Segoe UI", 10, QFont.Bold))
            it_q.setForeground(QColor("#047857"))
            self.items_table.setItem(idx, 2, it_q)
            self.items_table.setItem(idx, 3, QTableWidgetItem(str(it.get("Line_Note") or "")))
