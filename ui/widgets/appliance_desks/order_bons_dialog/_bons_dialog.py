# -*- coding: utf-8 -*-

"""OrderDeskBonsDialog for browsing, filtering, editing, and exporting daily Order Desk bons."""

from typing import Any, Dict, List, Optional
from PySide6.QtCore import QDate, Qt, QSize, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateEdit,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTabBar,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money
from ui.icons import get_duotone_icon
from ui.widgets.appliance_desks.bon_pdf_export import export_order_bon_to_pdf
import sys
from ._constants import BOND_TYPE_LABEL_KEYS, STATUS_LABEL_KEYS, logger
from ._details_dialog import OrderBonDetailsDialog

def _pkg():
    return sys.modules[__package__]


class OrderDeskBonsDialog(QDialog):
    """
    Minimalist, clutter-free dialog showing all Bons created today PLUS all unclosed
    Bon de Livraison (BL) vouchers, with instant Edit and PDF Export actions.
    """

    editBonRequested = Signal(dict)

    def __init__(
        self,
        data_manager: Any,
        catalog_items: Optional[List[Dict[str, Any]]] = None,
        clients_list: Optional[List[Dict[str, Any]]] = None,
        inline_edit: bool = False,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.catalog_items = catalog_items or []
        self.clients_list = clients_list or []
        self._inline_edit = bool(inline_edit)
        self._bons: List[Dict[str, Any]] = []
        self.was_modified = False

        self.setWindowFlags(
            self.windowFlags()
            | Qt.Window
            | Qt.WindowMinimizeButtonHint
            | Qt.WindowMaximizeButtonHint
            | Qt.WindowCloseButtonHint
        )
        self.resize(1060, 620)
        self.setMinimumSize(820, 480)
        from ui.theme_tokens import fit_dialog_to_screen
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.refresh_bons()
        fit_dialog_to_screen(self, center=True)

    def _init_ui(self) -> None:
        self.setStyleSheet("""
            QDialog { background-color: #FFFFFF; color: #1E293B; }
            QLabel { border: none; background: transparent; color: #1E293B; }
            QLineEdit, QComboBox, QDateEdit {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 4px;
                padding: 4px 10px;
                font-size: 12px;
                color: #1E293B;
            }
            QLineEdit:focus, QComboBox:focus, QDateEdit:focus { border: 1.5px solid #007572; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # Single clean top bar (search + filter + refresh)
        top_bar = QHBoxLayout()
        top_bar.setSpacing(8)

        self.txt_search = QLineEdit()
        self.txt_search.setFixedHeight(34)
        self.txt_search.setClearButtonEnabled(True)
        self.txt_search.textChanged.connect(self._apply_filter)
        top_bar.addWidget(self.txt_search, 1)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setIcon(get_duotone_icon("refresh", 14))
        self.btn_refresh.setIconSize(QSize(14, 14))
        self.btn_refresh.setFixedHeight(34)
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF; color: #475569; border: 1px solid #CBD5E1;
                border-radius: 4px; font-weight: 600; padding: 0 12px;
            }
            QPushButton:hover { background-color: #F8FAFC; }
        """)
        self.btn_refresh.clicked.connect(self.refresh_bons)
        top_bar.addWidget(self.btn_refresh)
        layout.addLayout(top_bar)

        # Date Filter Bar (Today by default, or custom date range / all historical bons)
        date_bar = QHBoxLayout()
        date_bar.setSpacing(8)

        self.cbo_date_scope = QComboBox()
        self.cbo_date_scope.setFixedHeight(32)
        self.cbo_date_scope.addItem("", "TODAY")
        self.cbo_date_scope.addItem("", "RANGE")
        self.cbo_date_scope.addItem("", "ALL_DATES")
        self.cbo_date_scope.currentIndexChanged.connect(self._on_date_scope_changed)
        date_bar.addWidget(self.cbo_date_scope)

        self.lbl_date_from = QLabel()
        self.lbl_date_from.setStyleSheet("font-size: 12px; font-weight: 600; color: #475569;")
        date_bar.addWidget(self.lbl_date_from)

        self.date_from = QDateEdit(QDate.currentDate().addDays(-30))
        self.date_from.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.date_from.setCalendarPopup(True)
        self.date_from.setDisplayFormat("yyyy-MM-dd")
        self.date_from.setFixedHeight(32)
        self.date_from.dateChanged.connect(self._on_date_range_changed)
        date_bar.addWidget(self.date_from)

        self.lbl_date_to = QLabel()
        self.lbl_date_to.setStyleSheet("font-size: 12px; font-weight: 600; color: #475569;")
        date_bar.addWidget(self.lbl_date_to)

        self.date_to = QDateEdit(QDate.currentDate())
        self.date_to.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.date_to.setCalendarPopup(True)
        self.date_to.setDisplayFormat("yyyy-MM-dd")
        self.date_to.setFixedHeight(32)
        self.date_to.dateChanged.connect(self._on_date_range_changed)
        date_bar.addWidget(self.date_to)

        self._update_date_range_visibility()
        date_bar.addStretch()
        layout.addLayout(date_bar)

        # Type Filter Tabs (Tous, PC, CR, PL, VR, BL Ouverts)
        self.type_tab_bar = QTabBar()
        self.type_tab_bar.setDocumentMode(True)
        self.type_tab_bar.setExpanding(False)
        self.type_tab_bar.setStyleSheet("""
            QTabBar { border-bottom: 1px solid #E2E8F0; background: transparent; }
            QTabBar::tab {
                padding: 8px 16px; font-weight: 700; font-size: 12px;
                color: #64748B; border: none; border-bottom: 2.5px solid transparent;
                margin-right: 4px;
            }
            QTabBar::tab:selected {
                color: #007572; border-bottom: 2.5px solid #007572;
                background: #F0FDFA; border-top-left-radius: 5px; border-top-right-radius: 5px;
            }
            QTabBar::tab:hover:!selected { background: #F8FAFC; color: #1E293B; }
        """)
        for code in ("ALL", "BON_C", "BON_CREDIT", "BON_LIVRAISON", "BON_VERSEMENT", "BL_OPEN"):
            idx = self.type_tab_bar.addTab("")
            self.type_tab_bar.setTabData(idx, code)
        self.type_tab_bar.currentChanged.connect(self._apply_filter)
        layout.addWidget(self.type_tab_bar)

        # Clean single Table
        self.table = QTableWidget(0, 7)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setStyleSheet("""
            QTableWidget {
                border: 1px solid #DDE3EA; border-radius: 5px;
                gridline-color: #E2E8F0; selection-background-color: #E6F4F1; selection-color: #0F172A;
            }
            QHeaderView::section {
                background-color: #F8FAFC; color: #0F172A; font-weight: 700; font-size: 12px;
                padding: 6px 5px; border: none; border-bottom: 2px solid #007572;
            }
        """)
        h = self.table.horizontalHeader()
        h.setMinimumSectionSize(55)
        h.setStretchLastSection(False)
        for c, w in ((0, 82), (1, 148), (2, 180), (3, 142), (4, 112), (5, 112), (6, 160)):
            h.setSectionResizeMode(c, QHeaderView.Interactive)
            self.table.setColumnWidth(c, w)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.cellDoubleClicked.connect(lambda r, _c: self._open_selected_details(r))
        layout.addWidget(self.table, 1)

        # Clean Action Footer
        footer = QHBoxLayout()
        footer.setSpacing(8)

        self.lbl_count = QLabel()
        self.lbl_count.setStyleSheet("font-size: 12px; color: #64748B; font-weight: 600;")
        footer.addWidget(self.lbl_count)
        footer.addStretch()

        self.btn_edit = QPushButton()
        self.btn_edit.setIcon(get_duotone_icon("edit", 14))
        self.btn_edit.setIconSize(QSize(14, 14))
        self.btn_edit.setFixedHeight(38)
        self.btn_edit.setCursor(Qt.PointingHandCursor)
        self.btn_edit.setEnabled(False)
        self.btn_edit.setVisible(False)
        self.btn_edit.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF; color: #007572; border: 1.5px solid #007572;
                border-radius: 4px; font-weight: 700; padding: 0 16px;
            }
            QPushButton:hover:enabled { background-color: #E6F4F1; }
            QPushButton:disabled { color: #94A3B8; border-color: #CBD5E1; background-color: #F8FAFC; }
        """)
        self.btn_edit.clicked.connect(self._edit_selected)
        footer.addWidget(self.btn_edit)

        self.btn_pdf = QPushButton()
        self.btn_pdf.setIcon(get_duotone_icon("statement", 14))
        self.btn_pdf.setIconSize(QSize(14, 14))
        self.btn_pdf.setFixedHeight(38)
        self.btn_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_pdf.setEnabled(False)
        self.btn_pdf.setStyleSheet("""
            QPushButton {
                background-color: #007572; color: #FFFFFF; border: none;
                border-radius: 4px; font-weight: 700; padding: 0 18px;
            }
            QPushButton:hover:enabled { background-color: #005A57; }
            QPushButton:disabled { background-color: #E2E8F0; color: #475569; border: 1px solid #CBD5E1; }
        """)
        self.btn_pdf.clicked.connect(self._export_selected_pdf)
        footer.addWidget(self.btn_pdf)

        self.btn_close = QPushButton()
        self.btn_close.setFixedHeight(38)
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF; color: #475569; border: 1px solid #CBD5E1;
                border-radius: 4px; font-weight: 600; padding: 0 14px;
            }
            QPushButton:hover { background-color: #F1F5F9; }
        """)
        self.btn_close.clicked.connect(self.accept)
        footer.addWidget(self.btn_close)
        layout.addLayout(footer)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.order_bons.list_title"))
        self.txt_search.setPlaceholderText(tr("desks.order_bons.search_placeholder"))
        self._refresh_type_tab_labels()
        self.btn_refresh.setText(tr("desks.order_bons.btn_refresh"))
        date_scope_keys = {
            "TODAY": "desks.order_bons.date_scope_today",
            "RANGE": "desks.order_bons.date_scope_range",
            "ALL_DATES": "desks.order_bons.date_scope_all",
        }
        for idx in range(self.cbo_date_scope.count()):
            code = self.cbo_date_scope.itemData(idx)
            if code in date_scope_keys:
                self.cbo_date_scope.setItemText(idx, tr(date_scope_keys[code]))
        self.lbl_date_from.setText(tr("desks.order_bons.lbl_date_from"))
        self.lbl_date_to.setText(tr("desks.order_bons.lbl_date_to"))
        self.table.setHorizontalHeaderLabels([
            tr("desks.order_bons.list_col_num"),
            tr("desks.order_bons.list_col_type"),
            tr("desks.order_bons.list_col_client"),
            tr("desks.order_bons.list_col_date"),
            tr("desks.order_bons.list_col_total"),
            tr("desks.order_bons.list_col_rem"),
            tr("desks.order_bons.list_col_status"),
        ])
        self.btn_edit.setText(tr("desks.order_bons.btn_edit"))
        self.btn_edit.setToolTip(tr("desks.order_bons.btn_edit_tooltip"))
        self.btn_pdf.setText(tr("desks.order_bons.btn_pdf"))
        self.btn_pdf.setToolTip(tr("desks.order_bons.btn_pdf_tooltip"))
        self.btn_close.setText(tr("desks.order_bons.btn_close"))
        if hasattr(self, "_filtered_bons"):
            self._apply_filter()

    def _update_date_range_visibility(self) -> None:
        is_range = (self.cbo_date_scope.currentData() == "RANGE")
        for w in (self.lbl_date_from, self.date_from, self.lbl_date_to, self.date_to):
            w.setVisible(is_range)

    def _on_date_scope_changed(self) -> None:
        self._update_date_range_visibility()
        self.refresh_bons()

    def _on_date_range_changed(self) -> None:
        if self.cbo_date_scope.currentData() == "RANGE":
            self.refresh_bons()

    def refresh_bons(self) -> None:
        bons: List[Dict[str, Any]] = []
        if self.data_manager and hasattr(self.data_manager, "bonds"):
            try:
                scope = self.cbo_date_scope.currentData() if hasattr(self, "cbo_date_scope") else "TODAY"
                if scope == "ALL_DATES":
                    res = self.data_manager.bonds.get_order_desk_bons(include_all_dates=True)
                elif scope == "RANGE":
                    d_from = self.date_from.date().toString("yyyy-MM-dd")
                    d_to = self.date_to.date().toString("yyyy-MM-dd")
                    res = self.data_manager.bonds.get_order_desk_bons(date_from=d_from, date_to=d_to)
                else:
                    res = self.data_manager.bonds.get_order_desk_bons()
                if isinstance(res, list):
                    bons = res
            except Exception as err:
                logger.error(f"Error loading Order Desk bons: {err}")
        self._bons = bons
        self._refresh_type_tab_labels()
        self._apply_filter()

    def _refresh_type_tab_labels(self) -> None:
        if not hasattr(self, "type_tab_bar"):
            return
        counts = {
            "ALL": len(self._bons),
            "BON_C": 0,
            "BON_CREDIT": 0,
            "BON_LIVRAISON": 0,
            "BON_VERSEMENT": 0,
            "BL_OPEN": 0,
        }
        for b in self._bons:
            b_type = str(b.get("Bond_Type") or "BON_C").upper()
            st = str(b.get("Status") or "").upper()
            if b_type in counts:
                counts[b_type] += 1
            if b_type == "BON_LIVRAISON" and st not in ("COMPLETED", "CANCELLED"):
                counts["BL_OPEN"] += 1

        tab_labels = {
            "ALL": tr("desks.order_bons.filter_all"),
            "BON_C": "PC",
            "BON_CREDIT": "CR",
            "BON_LIVRAISON": "PL",
            "BON_VERSEMENT": "VR",
            "BL_OPEN": tr("desks.order_bons.filter_bl_open"),
        }
        for idx in range(self.type_tab_bar.count()):
            code = self.type_tab_bar.tabData(idx)
            base = tab_labels.get(code, str(code))
            self.type_tab_bar.setTabText(idx, f"{base} ({counts.get(code, 0)})")

    def _apply_filter(self) -> None:
        q = (self.txt_search.text() or "").strip().lower()
        cur_idx = self.type_tab_bar.currentIndex() if hasattr(self, "type_tab_bar") else 0
        mode = (self.type_tab_bar.tabData(cur_idx) if hasattr(self, "type_tab_bar") and cur_idx >= 0 else None) or "ALL"

        filtered = []
        for b in self._bons:
            b_type = str(b.get("Bond_Type") or "").upper()
            st = str(b.get("Status") or "").upper()
            if mode == "BL_OPEN" and not (b_type == "BON_LIVRAISON" and st not in ("COMPLETED", "CANCELLED")):
                continue
            elif mode in ("BON_C", "BON_CREDIT", "BON_LIVRAISON", "BON_VERSEMENT") and b_type != mode:
                continue

            if q:
                line_hay = " ".join(
                    f"{ln.get('Barcode', '')} {ln.get('Product_Name', '')}"
                    for ln in (b.get("lines") or [])
                )
                hay = f"{b.get('Order_Number', '')} {b.get('Client_Name', '')} {line_hay}".lower()
                if q not in hay:
                    continue
            filtered.append(b)

        self._filtered_bons = filtered
        self.table.setRowCount(0)
        for row, b in enumerate(filtered):
            self.table.insertRow(row)
            it_num = QTableWidgetItem(str(b.get("Order_Number") or ""))
            it_num.setFont(QFont("Segoe UI", 9, QFont.Bold))
            it_num.setData(Qt.UserRole, b)
            self.table.setItem(row, 0, it_num)

            b_type = str(b.get("Bond_Type") or "BON_C").upper()
            type_key = BOND_TYPE_LABEL_KEYS.get(b_type)
            it_type = QTableWidgetItem(tr(type_key) if type_key else b_type)
            it_type.setTextAlignment(Qt.AlignCenter)
            if b_type == "BON_LIVRAISON":
                it_type.setForeground(QColor("#B45309"))
            elif b_type == "BON_CREDIT":
                it_type.setForeground(QColor("#1D4ED8"))
            else:
                it_type.setForeground(QColor("#007572"))
            it_type.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table.setItem(row, 1, it_type)

            client_txt = str(b.get("Client_Name") or tr("desks.order_client.client_walkin"))
            it_client = QTableWidgetItem(client_txt)
            it_client.setToolTip(client_txt)
            self.table.setItem(row, 2, it_client)

            raw_date = str(b.get("Order_Date") or "")[:16]
            date_disp = f"\u2066{raw_date}\u2069" if (raw_date and is_rtl()) else raw_date
            it_date = QTableWidgetItem(date_disp)
            it_date.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 3, it_date)

            tot = float(b.get("Total_Amount_TTC") or 0.0)
            it_tot = QTableWidgetItem(format_money(tot, "DA"))
            it_tot.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_tot.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table.setItem(row, 4, it_tot)

            rem = float(b.get("Amount_Remaining_Credit") if b.get("Amount_Remaining_Credit") is not None else tot)
            if str(b.get("Status") or "") in ("COMPLETED", "PAID_PENDING_DISPATCH"):
                rem = 0.0
            it_rem = QTableWidgetItem(format_money(rem, "DA"))
            it_rem.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_rem.setFont(QFont("Segoe UI", 9, QFont.Bold))
            it_rem.setForeground(QColor("#DC2626" if rem > 0.01 else "#16A34A"))
            self.table.setItem(row, 5, it_rem)

            raw_st = str(b.get("Status") or "")
            st_key = STATUS_LABEL_KEYS.get(raw_st)
            it_st = QTableWidgetItem(tr(st_key) if st_key else raw_st)
            it_st.setTextAlignment(Qt.AlignCenter)
            it_st.setForeground(QColor("#D97706" if raw_st != "COMPLETED" else "#16A34A"))
            it_st.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table.setItem(row, 6, it_st)

        self.lbl_count.setText(tr("desks.order_bons.count_label", count=len(filtered)))
        self._adjust_table_columns()
        self._on_selection_changed()

    def _adjust_table_columns(self) -> None:
        """Keep Client column (col 2) >= 170px and expand smoothly across remaining width."""
        if not hasattr(self, "table") or self.table is None:
            return
        viewport_w = self.table.viewport().width()
        if viewport_w <= 0:
            if self.table.columnWidth(2) < 170:
                self.table.setColumnWidth(2, 170)
            return
        other_w = sum(self.table.columnWidth(c) for c in range(self.table.columnCount()) if c != 2)
        target_client_w = max(170, viewport_w - other_w)
        if self.table.columnWidth(2) != target_client_w:
            self.table.setColumnWidth(2, target_client_w)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._adjust_table_columns()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._adjust_table_columns()

    def _selected_bon(self) -> Optional[Dict[str, Any]]:
        row = self.table.currentRow()
        if row < 0:
            return None
        it = self.table.item(row, 0)
        return it.data(Qt.UserRole) if it else None

    def _is_editable(self, bon: Optional[Dict[str, Any]]) -> bool:
        if not bon:
            return False
        return str(bon.get("Status") or "").upper() != "CANCELLED"

    def _on_selection_changed(self) -> None:
        bon = self._selected_bon()
        editable = self._is_editable(bon)
        self.btn_pdf.setEnabled(bon is not None)
        self.btn_edit.setVisible(editable)
        self.btn_edit.setEnabled(editable)

    def _open_selected_details(self, row: Optional[int] = None) -> None:
        bon = None
        if row is not None and row >= 0:
            it = self.table.item(row, 0)
            bon = it.data(Qt.UserRole) if it else None
        if not bon:
            bon = self._selected_bon()
        if not bon:
            return
        dlg = OrderBonDetailsDialog(
            data_manager=self.data_manager,
            order_data=bon,
            is_editable=self._is_editable(bon),
            parent=self,
        )
        dlg.exec()
        if dlg.edit_requested:
            self._edit_selected()

    def _edit_selected(self) -> None:
        bon = self._selected_bon()
        if not bon:
            return
        if not self._is_editable(bon):
            return
        lines = bon.get("lines") or []
        has_financial_or_stock = (
            bon.get("Invoice_ID") is not None
            or float(bon.get("Amount_Paid_So_Far") or 0.0) > 0.01
            or any(int(l.get("Quantity_Dispatched") or 0) > 0 for l in lines)
            or str(bon.get("Status") or "").upper() != "CONFIRMED_PENDING_PAYMENT"
        )
        if self._inline_edit and not has_financial_or_stock:
            self.editBonRequested.emit(bon)
            self.accept()
            return
        from ui.widgets.versement.bon_unified_detail_dialog import BonUnifiedDetailDialog

        dlg = BonUnifiedDetailDialog(
            data_manager=self.data_manager,
            bon_data=bon,
            current_user=getattr(self.data_manager, "current_user", None) or {},
            read_only=False,
            initial_tab=0,
            parent=self,
        )
        dlg.exec()
        if getattr(dlg, "has_changes", False):
            self.was_modified = True
            self.refresh_bons()

    def _export_selected_pdf(self) -> None:
        bon = self._selected_bon()
        if not bon:
            return
        export_order_bon_to_pdf(self.data_manager, bon, parent_widget=self)
