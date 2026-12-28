# -*- coding: utf-8 -*-
"""
Read-only Bon d'Entrée (Reception + BL) Trace Dialog.

Shared by `La Caisse → Les bons récents` and `Gestion Magasin` so staff can
inspect goods that entered today via `Achats & Entrées` (BL number, supplier,
date/time, products & quantities) strictly as an informational trace — with
ZERO stock or cash mutations.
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
from ui.formatting import format_money


class ReceptionTraceDialog(QDialog):
    """Clean read-only trace viewer for Bons d'Entrée (saved in Achats & Entrées)."""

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
        self._traces: List[Dict[str, Any]] = []
        self._filtered: List[Dict[str, Any]] = []

        ar = is_rtl()
        self.setLayoutDirection(Qt.RightToLeft if ar else Qt.LeftToRight)
        self.setWindowTitle(
            "📥 تتبع بونات دخول السلعة (Trace فقط)" if ar else "📥 Trace des Bons d'Entrée (Lecture seule)"
        )
        self.resize(960 if single_bon is None else 760, 580 if single_bon is None else 460)
        self.setStyleSheet(
            "QDialog { background:#F8FAFC; }"
            "QFrame#Card { background:#FFFFFF; border:1px solid #E2E8F0; border-radius:10px; }"
            "QLabel { border:none; background:transparent; color:#0F172A; }"
        )
        self._build_ui(ar)
        self._load_data()

    def _build_ui(self, ar: bool) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # Top informational banner
        banner = QFrame()
        banner.setStyleSheet(
            "QFrame { background:#E0F2FE; border:1.5px solid #7DD3FC; border-radius:9px; }"
        )
        bl = QHBoxLayout(banner)
        bl.setContentsMargins(12, 8, 12, 8)
        lbl_b = QLabel(
            "📥 تتبع فقط (بدون أي عملية أو تعديل على الستوك أو الصندوق) — المصدر: Achats & Entrées"
            if ar
            else "📥 Trace en lecture seule (aucune action stock/caisse) — Source : Achats & Entrées"
        )
        lbl_b.setStyleSheet("font-size:12.5px; font-weight:800; color:#0369A1;")
        bl.addWidget(lbl_b, 1)
        root.addWidget(banner)

        if self._single_bon is not None:
            # Single-record detail mode (from Caisse → Les bons récents)
            self._build_detail_card(root, self._single_bon, ar)
        else:
            # List + detail split mode (from Gestion Magasin)
            bar = QHBoxLayout()
            bar.setSpacing(8)

            self.txt_search = QLineEdit()
            self.txt_search.setClearButtonEnabled(True)
            self.txt_search.setPlaceholderText(
                "🔍 بحث برقم الـ BL، المورّد أو اسم المنتج..." if ar else "🔍 Rechercher N° BL, fournisseur ou produit..."
            )
            self.txt_search.setFixedHeight(32)
            self.txt_search.setStyleSheet(
                "QLineEdit { background:#FFFFFF; border:1.5px solid #CBD5E1; border-radius:7px; "
                "padding:0 10px; font-size:12px; }"
                "QLineEdit:focus { border-color:#0284C7; }"
            )
            self.txt_search.textChanged.connect(self._apply_filter)
            bar.addWidget(self.txt_search, 1)

            self.btn_today = QPushButton("اليوم فقط" if ar else "Aujourd'hui")
            self.btn_all = QPushButton("الكل" if ar else "Tout")
            for b, is_td in ((self.btn_today, True), (self.btn_all, False)):
                b.setCheckable(True)
                b.setChecked(self._today_only == is_td)
                b.setFixedHeight(32)
                b.setCursor(Qt.PointingHandCursor)
                b.setStyleSheet(
                    "QPushButton { background:#FFFFFF; color:#334155; border:1.5px solid #CBD5E1; "
                    "border-radius:7px; padding:0 12px; font-size:12px; font-weight:700; }"
                    "QPushButton:checked { background:#0284C7; color:#FFFFFF; border-color:#0284C7; }"
                )
                b.clicked.connect(lambda _c=False, td=is_td: self._set_today_filter(td))
                bar.addWidget(b)

            btn_ref = QPushButton("↻ تحديث" if ar else "↻ Actualiser")
            btn_ref.setFixedHeight(32)
            btn_ref.setCursor(Qt.PointingHandCursor)
            btn_ref.setStyleSheet(
                "QPushButton { background:#F0F9FF; color:#0369A1; border:1.5px solid #7DD3FC; "
                "border-radius:7px; padding:0 12px; font-size:12px; font-weight:800; }"
                "QPushButton:hover { background:#E0F2FE; }"
            )
            btn_ref.clicked.connect(self._load_data)
            bar.addWidget(btn_ref)
            root.addLayout(bar)

            splitter = QSplitter(Qt.Vertical)
            splitter.setChildrenCollapsible(False)

            self.list_table = QTableWidget(0, 6)
            self.list_table.setHorizontalHeaderLabels(
                ["المرجع / BL", "المورّد", "التاريخ والوقت", "السلعة", "إجمالي القطع", "المستلِم"]
                if ar
                else ["Réf / N° BL", "Fournisseur", "Date & heure", "Articles", "Qté totale", "Reçu par"]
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
            lh.setSectionResizeMode(3, QHeaderView.Stretch)
            lh.setSectionResizeMode(4, QHeaderView.ResizeToContents)
            lh.setSectionResizeMode(5, QHeaderView.ResizeToContents)
            self.list_table.itemSelectionChanged.connect(self._on_row_selected)
            splitter.addWidget(self.list_table)

            detail_card = QFrame()
            detail_card.setObjectName("Card")
            dl = QVBoxLayout(detail_card)
            dl.setContentsMargins(10, 8, 10, 8)
            dl.setSpacing(6)
            self.lbl_detail_hdr = QLabel("اختر بون دخول لعرض تفاصيل السلعة" if ar else "Sélectionnez un Bon d'Entrée pour voir le détail")
            self.lbl_detail_hdr.setStyleSheet("font-size:12.5px; font-weight:800; color:#0369A1;")
            dl.addWidget(self.lbl_detail_hdr)

            self.items_table = self._make_items_table(ar)
            dl.addWidget(self.items_table, 1)
            splitter.addWidget(detail_card)
            splitter.setSizes([260, 210])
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

        bl_ref = bon.get("Supplier_BL_Ref") or "—"
        title = QLabel(
            f"📥 {bon.get('Order_Number') or ''}  •  {bon.get('Supplier_Name') or ''}"
        )
        title.setStyleSheet("font-size:15px; font-weight:900; color:#0369A1;")
        cl.addWidget(title)

        meta = QLabel(
            f"BL: {bl_ref}   |   "
            f"{'التاريخ' if ar else 'Date'}: {bon.get('Reception_Date') or '—'}   |   "
            f"{'القطع' if ar else 'Qté'}: {bon.get('Total_Qty') or 0}   |   "
            f"{'المستلِم' if ar else 'Reçu par'}: {bon.get('Received_By') or '—'}"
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
            limit=80,
            only_today=self._today_only,
        )
        self._apply_filter()

    def _apply_filter(self) -> None:
        q = self.txt_search.text().strip().lower() if hasattr(self, "txt_search") else ""
        filtered: List[Dict[str, Any]] = []
        for t in self._traces:
            if q:
                hay = " ".join([
                    str(t.get("Order_Number") or ""),
                    str(t.get("Supplier_BL_Ref") or ""),
                    str(t.get("Supplier_Name") or ""),
                    str(t.get("Items_Summary") or ""),
                ]).lower()
                if q not in hay:
                    continue
            filtered.append(t)
        self._filtered = filtered
        self._render_list()

    def _render_list(self) -> None:
        ar = is_rtl()
        self.list_table.setRowCount(0)
        sel_row = -1
        for r_idx, t in enumerate(self._filtered):
            self.list_table.insertRow(r_idx)
            if self._focus_br_id is not None and int(t.get("BR_ID") or 0) == int(self._focus_br_id):
                sel_row = r_idx

            it_ref = QTableWidgetItem(str(t.get("Order_Number") or ""))
            it_ref.setFont(QFont("Consolas", 10, QFont.Bold))
            it_ref.setForeground(QColor("#0369A1"))
            self.list_table.setItem(r_idx, 0, it_ref)

            it_sup = QTableWidgetItem(str(t.get("Supplier_Name") or ""))
            it_sup.setFont(QFont("Segoe UI", 10, QFont.DemiBold))
            self.list_table.setItem(r_idx, 1, it_sup)

            it_dt = QTableWidgetItem(str(t.get("Reception_Date") or ""))
            it_dt.setTextAlignment(Qt.AlignCenter)
            self.list_table.setItem(r_idx, 2, it_dt)

            it_sum = QTableWidgetItem(str(t.get("Items_Summary") or "—"))
            it_sum.setToolTip(str(t.get("Items_Summary") or ""))
            self.list_table.setItem(r_idx, 3, it_sum)

            it_qty = QTableWidgetItem(f"+{int(t.get('Total_Qty') or 0)}")
            it_qty.setTextAlignment(Qt.AlignCenter)
            it_qty.setFont(QFont("Segoe UI", 10, QFont.Bold))
            it_qty.setForeground(QColor("#047857"))
            self.list_table.setItem(r_idx, 4, it_qty)

            it_rec = QTableWidgetItem(str(t.get("Received_By") or "—"))
            it_rec.setTextAlignment(Qt.AlignCenter)
            self.list_table.setItem(r_idx, 5, it_rec)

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
                "لا توجد بونات دخول مسجلة في هذه الفترة" if ar else "Aucun Bon d'Entrée enregistré sur cette période"
            )

    def _on_row_selected(self) -> None:
        r = self.list_table.currentRow()
        if not (0 <= r < len(self._filtered)):
            return
        t = self._filtered[r]
        ar = is_rtl()
        self.lbl_detail_hdr.setText(
            f"📥 {t.get('Order_Number')}  —  {t.get('Supplier_Name')}  ({t.get('Reception_Date')})"
            if ar
            else f"📥 {t.get('Order_Number')}  —  {t.get('Supplier_Name')}  ({t.get('Reception_Date')})"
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
