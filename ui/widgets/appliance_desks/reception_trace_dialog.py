# -*- coding: utf-8 -*-
"""
Unified read-only Bon d'Entrée (Supplier + Warehouse BL) Trace Dialog.

Shared by `La Caisse → Les bons récents` and `Gestion Magasin` so staff can
inspect every goods arrival (from Suppliers via `Achats & Entrées` OR from
Warehouses `ETS Kenioua` / `Magasin Jijel` via validated pickup slips) strictly
as an informational trace — ZERO stock or cash mutations.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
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
from i18n import is_rtl


class ReceptionTraceDialog(QDialog):
    """Professional read-only trace viewer for Supplier + Warehouse Bons d'Entrée."""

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

        ar = is_rtl()
        self.setLayoutDirection(Qt.RightToLeft if ar else Qt.LeftToRight)
        self.setWindowTitle(
            "📥 تتبع دخول السلعة (مورّد + مخزن — Trace فقط)"
            if ar
            else "📥 Trace des Entrées (Fournisseurs & Dépôts — Lecture seule)"
        )
        self.resize(1040 if single_bon is None else 780, 610 if single_bon is None else 470)
        self.setStyleSheet(
            "QDialog { background:#F8FAFC; }"
            "QFrame#Card { background:#FFFFFF; border:1px solid #E2E8F0; border-radius:10px; }"
            "QLabel { border:none; background:transparent; color:#0F172A; }"
        )
        self._build_ui(ar)
        self._load_data()

    def _build_kpi_pill(self, label: str, bg: str, fg: str, bd: str) -> QLabel:
        lbl = QLabel(label)
        lbl.setAlignment(Qt.AlignCenter)
        lbl.setStyleSheet(
            f"background:{bg}; color:{fg}; border:1.5px solid {bd}; "
            "border-radius:8px; padding:5px 12px; font-size:12px; font-weight:800;"
        )
        return lbl

    def _build_ui(self, ar: bool) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        banner = QFrame()
        banner.setStyleSheet(
            "QFrame { background:#E0F2FE; border:1.5px solid #7DD3FC; border-radius:9px; }"
        )
        bl = QHBoxLayout(banner)
        bl.setContentsMargins(12, 8, 12, 8)
        lbl_b = QLabel(
            "📥 تتبع موحّد للقراءة فقط (بدون أي عملية أو تعديل على الستوك أو الصندوق) — يجمع المورّدين (Achats & Entrées) ووصولات المخزن المؤكدة"
            if ar
            else "📥 Trace unifiée en lecture seule (aucun impact stock/caisse) — Fournisseurs (Achats & Entrées) + Dépôts validés"
        )
        lbl_b.setWordWrap(True)
        lbl_b.setStyleSheet("font-size:12px; font-weight:800; color:#0369A1;")
        bl.addWidget(lbl_b, 1)
        root.addWidget(banner)

        if self._single_bon is not None:
            self._build_detail_card(root, self._single_bon, ar)
        else:
            # KPI summary strip
            kpi_row = QHBoxLayout()
            kpi_row.setSpacing(8)
            self.lbl_kpi_total = self._build_kpi_pill("—", "#F1F5F9", "#0F172A", "#CBD5E1")
            self.lbl_kpi_sup = self._build_kpi_pill("—", "#E0F2FE", "#0369A1", "#7DD3FC")
            self.lbl_kpi_wh = self._build_kpi_pill("—", "#DCFCE7", "#047857", "#6EE7B7")
            self.lbl_kpi_qty = self._build_kpi_pill("—", "#FEF3C7", "#92400E", "#FCD34D")
            for w in (self.lbl_kpi_total, self.lbl_kpi_sup, self.lbl_kpi_wh, self.lbl_kpi_qty):
                kpi_row.addWidget(w)
            kpi_row.addStretch(1)
            root.addLayout(kpi_row)

            # Search + Date + Source filter toolbar
            bar = QHBoxLayout()
            bar.setSpacing(6)

            self.txt_search = QLineEdit()
            self.txt_search.setClearButtonEnabled(True)
            self.txt_search.setPlaceholderText(
                "🔍 بحث برقم الـ BL، المورّد/المخزن، السائق أو المنتج..."
                if ar
                else "🔍 N° BL, fournisseur/dépôt, chauffeur ou produit..."
            )
            self.txt_search.setFixedHeight(32)
            self.txt_search.setStyleSheet(
                "QLineEdit { background:#FFFFFF; border:1.5px solid #CBD5E1; border-radius:7px; "
                "padding:0 10px; font-size:12px; }"
                "QLineEdit:focus { border-color:#0284C7; }"
            )
            self.txt_search.textChanged.connect(self._apply_filter)
            bar.addWidget(self.txt_search, 1)

            # Source chips
            self._source_btns: Dict[str, QPushButton] = {}
            for code, txt_ar, txt_fr, active_bg in (
                ("ALL", "الكل", "Tout", "#0F172A"),
                ("SUPPLIER", "🏭 مورّد", "🏭 Fournisseur", "#0284C7"),
                ("WAREHOUSE", "🚚 مخزن", "🚚 Dépôt", "#059669"),
            ):
                b = QPushButton(txt_ar if ar else txt_fr)
                b.setCheckable(True)
                b.setChecked(self._source_filter == code)
                b.setFixedHeight(32)
                b.setCursor(Qt.PointingHandCursor)
                b.setStyleSheet(
                    "QPushButton { background:#FFFFFF; color:#334155; border:1.5px solid #CBD5E1; "
                    "border-radius:7px; padding:0 10px; font-size:11.5px; font-weight:800; }"
                    f"QPushButton:checked {{ background:{active_bg}; color:#FFFFFF; border-color:{active_bg}; }}"
                )
                b.clicked.connect(lambda _c=False, c=code: self._set_source_filter(c))
                self._source_btns[code] = b
                bar.addWidget(b)

            # Date toggle
            self.btn_today = QPushButton("اليوم فقط" if ar else "Aujourd'hui")
            self.btn_all = QPushButton("كل الأيام" if ar else "Tout l'historique")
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

            btn_ref = QPushButton("↻")
            btn_ref.setFixedSize(34, 32)
            btn_ref.setToolTip("تحديث" if ar else "Actualiser")
            btn_ref.setCursor(Qt.PointingHandCursor)
            btn_ref.setStyleSheet(
                "QPushButton { background:#F0F9FF; color:#0369A1; border:1.5px solid #7DD3FC; "
                "border-radius:7px; font-size:15px; font-weight:900; }"
                "QPushButton:hover { background:#E0F2FE; }"
            )
            btn_ref.clicked.connect(self._load_data)
            bar.addWidget(btn_ref)
            root.addLayout(bar)

            splitter = QSplitter(Qt.Vertical)
            splitter.setChildrenCollapsible(False)

            self.list_table = QTableWidget(0, 7)
            self.list_table.setHorizontalHeaderLabels(
                ["النوع", "المرجع / BL", "المصدر / المورّد", "التاريخ والوقت", "السلعة الداخلة", "القطع", "المستلِم / السائق"]
                if ar
                else ["Type", "Réf / N° BL", "Source / Fournisseur", "Date & heure", "Articles", "Qté", "Reçu par / Chauffeur"]
            )
            self.list_table.verticalHeader().setVisible(False)
            self.list_table.verticalHeader().setDefaultSectionSize(38)
            self.list_table.setSelectionBehavior(QTableWidget.SelectRows)
            self.list_table.setSelectionMode(QTableWidget.SingleSelection)
            self.list_table.setEditTriggers(QTableWidget.NoEditTriggers)
            self.list_table.setAlternatingRowColors(True)
            self.list_table.setStyleSheet(
                "QTableWidget { background:#FFFFFF; border:1px solid #E2E8F0; border-radius:8px; font-size:12px; }"
                "QHeaderView::section { background:#F1F5F9; color:#334155; font-weight:800; "
                "padding:6px; border:none; border-bottom:1.5px solid #CBD5E1; }"
                "QTableWidget::item:selected { background:#E0F2FE; color:#0C4A6E; }"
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
            detail_card.setObjectName("Card")
            dl = QVBoxLayout(detail_card)
            dl.setContentsMargins(10, 8, 10, 8)
            dl.setSpacing(6)
            self.lbl_detail_hdr = QLabel(
                "اختر بون دخول لعرض تفاصيل السلعة" if ar else "Sélectionnez un Bon d'Entrée pour voir le détail"
            )
            self.lbl_detail_hdr.setStyleSheet("font-size:12.5px; font-weight:800; color:#0369A1;")
            dl.addWidget(self.lbl_detail_hdr)

            self.items_table = self._make_items_table(ar)
            dl.addWidget(self.items_table, 1)
            splitter.addWidget(detail_card)
            splitter.setSizes([270, 200])
            root.addWidget(splitter, 1)

        btn_row = QHBoxLayout()
        self.lbl_footer = QLabel("")
        self.lbl_footer.setStyleSheet("font-size:11.5px; font-weight:700; color:#475569;")
        btn_row.addWidget(self.lbl_footer, 1)

        btn_close = QPushButton("إغلاق" if ar else "Fermer")
        btn_close.setFixedHeight(34)
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.setStyleSheet(
            "QPushButton { background:#0F172A; color:#FFFFFF; border:none; "
            "border-radius:7px; padding:0 18px; font-size:12px; font-weight:800; }"
            "QPushButton:hover { background:#1E293B; }"
        )
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_close)
        root.addLayout(btn_row)

    def _make_items_table(self, ar: bool) -> QTableWidget:
        tbl = QTableWidget(0, 4)
        tbl.setHorizontalHeaderLabels(
            ["المنتج", "المرجع", "الكمية الداخلة", "ملاحظة"]
            if ar
            else ["Produit", "Référence", "Qté entrée", "Note"]
        )
        tbl.verticalHeader().setVisible(False)
        tbl.verticalHeader().setDefaultSectionSize(32)
        tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        tbl.setSelectionBehavior(QTableWidget.SelectRows)
        tbl.setAlternatingRowColors(True)
        tbl.setStyleSheet(
            "QTableWidget { background:#FFFFFF; border:1px solid #E2E8F0; border-radius:7px; font-size:12px; }"
            "QHeaderView::section { background:#F8FAFC; color:#475569; font-weight:800; "
            "padding:5px; border:none; border-bottom:1px solid #CBD5E1; }"
        )
        hh = tbl.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        return tbl

    def _build_detail_card(self, root: QVBoxLayout, bon: Dict[str, Any], ar: bool) -> None:
        card = QFrame()
        card.setObjectName("Card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(8)

        is_wh = str(bon.get("Entry_Source") or "").upper() == "WAREHOUSE"
        badge = ("🚚 دخول مخزن" if is_wh else "🏭 دخول مورّد") if ar else ("🚚 Entrée Dépôt" if is_wh else "🏭 Entrée Fournisseur")
        color = "#047857" if is_wh else "#0369A1"

        title = QLabel(
            f"{badge}  •  {bon.get('Order_Number') or ''}  —  {bon.get('Supplier_Name') or ''}"
        )
        title.setStyleSheet(f"font-size:15px; font-weight:900; color:{color};")
        cl.addWidget(title)

        bl_ref = bon.get("Supplier_BL_Ref") or "—"
        drv = bon.get("Driver_Name") or bon.get("Received_By") or "—"
        meta = QLabel(
            f"BL: {bl_ref}   |   "
            f"{'التاريخ' if ar else 'Date'}: {bon.get('Reception_Date') or '—'}   |   "
            f"{'القطع' if ar else 'Qté'}: +{bon.get('Total_Qty') or 0}   |   "
            f"{'المستلِم / السائق' if ar else 'Reçu par / Chauffeur'}: {drv}"
        )
        meta.setStyleSheet("font-size:12px; font-weight:700; color:#334155;")
        cl.addWidget(meta)

        self.items_table = self._make_items_table(ar)
        self._populate_items(bon.get("Items") or [])
        cl.addWidget(self.items_table, 1)

        if bon.get("Variance_Notes"):
            note = QLabel(f"{'ملاحظة' if ar else 'Note'}: {bon.get('Variance_Notes')}")
            note.setWordWrap(True)
            note.setStyleSheet("font-size:11.5px; color:#64748B;")
            cl.addWidget(note)

        root.addWidget(card, 1)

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
        ar = is_rtl()
        cnt_all = len(self._traces)
        cnt_sup = sum(1 for x in self._traces if str(x.get("Entry_Source") or "") == "SUPPLIER")
        cnt_wh = sum(1 for x in self._traces if str(x.get("Entry_Source") or "") == "WAREHOUSE")
        qty_tot = sum(int(x.get("Total_Qty") or 0) for x in self._filtered)
        self.lbl_kpi_total.setText(f"📥 {cnt_all} {'بون' if ar else 'bon(s)'}")
        self.lbl_kpi_sup.setText(f"🏭 {cnt_sup} {'مورّد' if ar else 'Fournisseur'}")
        self.lbl_kpi_wh.setText(f"🚚 {cnt_wh} {'مخزن' if ar else 'Dépôt'}")
        self.lbl_kpi_qty.setText(f"+{qty_tot} {'قطعة' if ar else 'unité(s)'}")

    def _render_list(self) -> None:
        ar = is_rtl()
        self.list_table.setRowCount(0)
        sel_row = -1
        for r_idx, t in enumerate(self._filtered):
            self.list_table.insertRow(r_idx)
            if self._focus_br_id is not None and t.get("BR_ID") and int(t.get("BR_ID") or 0) == int(self._focus_br_id):
                sel_row = r_idx

            is_wh = str(t.get("Entry_Source") or "").upper() == "WAREHOUSE"
            type_lbl = QLabel(("🚚 مخزن" if is_wh else "🏭 مورّد") if ar else ("🚚 Dépôt" if is_wh else "🏭 Fournisseur"))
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
        scope = ("اليوم" if ar else "aujourd'hui") if self._today_only else ("الكل" if ar else "total")
        self.lbl_footer.setText(
            f"{len(self._filtered)} بون دخول ({scope})  •  +{tot_qty} قطعة"
            if ar
            else f"{len(self._filtered)} bon(s) d'entrée ({scope})  •  +{tot_qty} unité(s)"
        )
        if self._filtered:
            self.list_table.selectRow(sel_row if sel_row >= 0 else 0)
            self._on_row_selected()
        else:
            self.items_table.setRowCount(0)
            self.lbl_detail_hdr.setText(
                "لا توجد بونات دخول مسجلة في هذه الفترة"
                if ar
                else "Aucun Bon d'Entrée enregistré sur cette période"
            )

    def _on_row_selected(self) -> None:
        r = self.list_table.currentRow()
        if not (0 <= r < len(self._filtered)):
            return
        t = self._filtered[r]
        ar = is_rtl()
        is_wh = str(t.get("Entry_Source") or "").upper() == "WAREHOUSE"
        tag = ("🚚 مخزن" if is_wh else "🏭 مورّد") if ar else ("🚚 Dépôt" if is_wh else "🏭 Fournisseur")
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
