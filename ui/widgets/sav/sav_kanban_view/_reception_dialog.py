# -*- coding: utf-8 -*-
"""SAV intake reception dialog (`SAVReceptionDialog`)."""

from typing import Any, Dict, List, Optional
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMessageBox, QPushButton, QSplitter, QTabWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)
from i18n import get_translator, is_rtl, tr
from ui.icons import get_duotone_icon

from ._modals import INPUT_STYLE, logger

class SAVReceptionDialog(QDialog):
    """
    Stage 1 Intake Dialog:
    Minimal, distraction-free reception workflow with instant Bon Rouge / serial lookup
    or client search, synced directly into a flat 2-column intake form.
    """

    def __init__(self, data_manager=None, parent=None):
        super().__init__(parent)
        self.setObjectName("SAVReceptionDialog")
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)
        self.resize(900, 580)
        self.setMinimumSize(600, 420)
        self.setStyleSheet(
            """
            QDialog#SAVReceptionDialog {
                background-color: #FFFFFF;
                color: #0F172A;
            }
            QDialog#SAVReceptionDialog QLabel {
                border: none;
                background: transparent;
                color: #334155;
                font-size: 12px;
                font-weight: 600;
                padding: 0px;
            }
            QTableWidget {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
                gridline-color: #F1F5F9;
                font-size: 12px;
                color: #0F172A;
                selection-background-color: #E6F4F1;
                selection-color: #0E7471;
            }
            QHeaderView::section {
                background-color: #F8FAFC;
                color: #475569;
                font-size: 11px;
                font-weight: 700;
                border: none;
                border-bottom: 1px solid #CBD5E1;
                padding: 6px 10px;
            }
            """
            + INPUT_STYLE
        )
        self.data_manager = data_manager
        self.created_ticket: Optional[Dict[str, Any]] = None
        self._br_items: List[Dict[str, Any]] = []
        self._br_client_id: Optional[int] = None
        self._client_bons: List[Dict[str, Any]] = []
        self._selected_bon_items: List[Dict[str, Any]] = []
        self._filtered_bon_items: List[Dict[str, Any]] = []
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    @staticmethod
    def _configure_lookup_table(
        table: QTableWidget,
        headers: List[str],
        stretch_col: int,
    ) -> None:
        """Apply consistent flat table geometry with non-clipping headers."""
        table.setHorizontalHeaderLabels(headers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(36)
        header = table.horizontalHeader()
        header.setFixedHeight(36)
        header.setMinimumSectionSize(95)
        for col in range(len(headers)):
            mode = QHeaderView.Stretch if col == stretch_col else QHeaderView.ResizeToContents
            header.setSectionResizeMode(col, mode)

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Top Lookup Area (flat underline tabs, zero nested containers)
        lookup_wrap = QWidget(self)
        lookup_v = QVBoxLayout(lookup_wrap)
        lookup_v.setContentsMargins(20, 14, 20, 12)
        lookup_v.setSpacing(10)

        self.lookup_tabs = QTabWidget(lookup_wrap)
        self.lookup_tabs.setObjectName("SAVLookupTabs")
        self.lookup_tabs.setDocumentMode(True)
        self.lookup_tabs.setStyleSheet("""
            QTabWidget#SAVLookupTabs::pane {
                border: none;
                border-top: 1px solid #E2E8F0;
                background-color: #FFFFFF;
                padding-top: 10px;
            }
            QTabBar::tab {
                background: transparent;
                color: #64748B;
                padding: 8px 16px;
                font-size: 12.5px;
                font-weight: 700;
                border: none;
                border-bottom: 2px solid transparent;
                margin-right: 8px;
            }
            QTabBar::tab:selected {
                color: #0E7471;
                border-bottom: 2px solid #0E7471;
            }
            QTabBar::tab:hover:!selected {
                color: #0F172A;
            }
        """)

        primary_btn_qss = (
            "QPushButton { background: #0E7471; color: #FFFFFF; font-weight: 700; "
            "padding: 0 16px; border: none; border-radius: 6px; }"
            "QPushButton:hover { background: #0A5C59; }"
        )

        # --- Tab 1: Bon Rouge / Direct Lookup ---
        tab_br = QWidget()
        br_layout = QVBoxLayout(tab_br)
        br_layout.setContentsMargins(0, 4, 0, 0)
        br_layout.setSpacing(8)

        br_bar = QHBoxLayout()
        br_bar.setSpacing(8)
        self.txt_bon_rouge = QLineEdit()
        self.txt_bon_rouge.setFixedHeight(36)
        self.txt_bon_rouge.setClearButtonEnabled(True)
        self.txt_bon_rouge.returnPressed.connect(self._lookup_bon_rouge)
        br_bar.addWidget(self.txt_bon_rouge, 1)

        self.btn_br_search = QPushButton()
        self.btn_br_search.setFixedHeight(36)
        self.btn_br_search.setCursor(Qt.PointingHandCursor)
        self.btn_br_search.setStyleSheet(primary_btn_qss)
        self.btn_br_search.clicked.connect(self._lookup_bon_rouge)
        br_bar.addWidget(self.btn_br_search)
        br_layout.addLayout(br_bar)

        self.lbl_br_summary = QLabel()
        self.lbl_br_summary.setStyleSheet(
            "color: #64748B; font-size: 11.5px; font-weight: 500; border: none; background: transparent;"
        )
        br_layout.addWidget(self.lbl_br_summary)

        self.tbl_br_items = QTableWidget(0, 5)
        self._configure_lookup_table(self.tbl_br_items, ["", "", "", "", ""], stretch_col=1)
        self.tbl_br_items.cellClicked.connect(lambda r, _c: self._select_br_item(silent=True, row_idx=r))
        self.tbl_br_items.cellDoubleClicked.connect(lambda r, _c: self._select_br_item(silent=False, row_idx=r))
        br_layout.addWidget(self.tbl_br_items, 1)

        self.lookup_tabs.addTab(tab_br, "")

        # --- Tab 2: Client Search ---
        tab_cl = QWidget()
        cl_layout = QVBoxLayout(tab_cl)
        cl_layout.setContentsMargins(0, 4, 0, 0)
        cl_layout.setSpacing(8)

        cl_search_row = QHBoxLayout()
        cl_search_row.setSpacing(8)
        self.txt_client_phone = QLineEdit()
        self.txt_client_phone.setFixedHeight(36)
        self.txt_client_phone.setClearButtonEnabled(True)
        self.txt_client_phone.returnPressed.connect(self._search_client_bons)
        cl_search_row.addWidget(self.txt_client_phone, 1)

        self.txt_client_fname = QLineEdit()
        self.txt_client_fname.setFixedHeight(36)
        self.txt_client_fname.setClearButtonEnabled(True)
        self.txt_client_fname.returnPressed.connect(self._search_client_bons)
        cl_search_row.addWidget(self.txt_client_fname, 1)

        self.txt_client_lname = QLineEdit()
        self.txt_client_lname.setFixedHeight(36)
        self.txt_client_lname.setClearButtonEnabled(True)
        self.txt_client_lname.returnPressed.connect(self._search_client_bons)
        cl_search_row.addWidget(self.txt_client_lname, 1)

        self.btn_cl_search = QPushButton()
        self.btn_cl_search.setFixedHeight(36)
        self.btn_cl_search.setCursor(Qt.PointingHandCursor)
        self.btn_cl_search.setStyleSheet(primary_btn_qss)
        self.btn_cl_search.clicked.connect(self._search_client_bons)
        cl_search_row.addWidget(self.btn_cl_search)
        cl_layout.addLayout(cl_search_row)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(8)

        self.tbl_client_bons = QTableWidget(0, 5)
        self._configure_lookup_table(self.tbl_client_bons, ["", "", "", "", ""], stretch_col=2)
        self.tbl_client_bons.itemSelectionChanged.connect(self._on_client_bon_selected)
        splitter.addWidget(self.tbl_client_bons)

        right_box = QWidget()
        right_v = QVBoxLayout(right_box)
        right_v.setContentsMargins(0, 0, 0, 0)
        right_v.setSpacing(6)

        self.txt_bon_item_filter = QLineEdit()
        self.txt_bon_item_filter.setFixedHeight(32)
        self.txt_bon_item_filter.setClearButtonEnabled(True)
        self.txt_bon_item_filter.textChanged.connect(self._filter_client_bon_items)
        right_v.addWidget(self.txt_bon_item_filter)

        self.tbl_client_bon_items = QTableWidget(0, 5)
        self._configure_lookup_table(self.tbl_client_bon_items, ["", "", "", "", ""], stretch_col=1)
        self.tbl_client_bon_items.cellClicked.connect(
            lambda r, _c: self._select_client_bon_item(silent=True, row_idx=r)
        )
        self.tbl_client_bon_items.cellDoubleClicked.connect(
            lambda r, _c: self._select_client_bon_item(silent=False, row_idx=r)
        )
        right_v.addWidget(self.tbl_client_bon_items, 1)

        splitter.addWidget(right_box)
        splitter.setSizes([410, 470])
        cl_layout.addWidget(splitter, 1)

        self.lookup_tabs.addTab(tab_cl, "")
        lookup_v.addWidget(self.lookup_tabs, 1)
        layout.addWidget(lookup_wrap, 1)

        # Bottom Intake Form (Flat band with crisp 1px top divider, ZERO label borders)
        intake_section = QFrame(self)
        intake_section.setObjectName("SAVIntakeSection")
        intake_section.setStyleSheet("""
            QFrame#SAVIntakeSection {
                background-color: #F8FAFC;
                border: none;
                border-top: 1px solid #E2E8F0;
            }
            QFrame#SAVIntakeSection QLabel {
                border: none;
                background: transparent;
                color: #334155;
                font-size: 12px;
                font-weight: 600;
                padding: 0px;
            }
        """)
        intake_v = QVBoxLayout(intake_section)
        intake_v.setContentsMargins(20, 14, 20, 16)
        intake_v.setSpacing(10)

        form = QGridLayout()
        form.setVerticalSpacing(8)
        form.setHorizontalSpacing(12)
        form.setColumnStretch(1, 1)
        form.setColumnStretch(3, 1)

        self.lbl_serial = QLabel()
        form.addWidget(self.lbl_serial, 0, 0)
        self.txt_serial = QLineEdit()
        self.txt_serial.setFixedHeight(36)
        self.txt_serial.setClearButtonEnabled(True)
        self.txt_serial.textChanged.connect(self._on_serial_changed)
        form.addWidget(self.txt_serial, 0, 1)

        self.lbl_client = QLabel()
        form.addWidget(self.lbl_client, 0, 2)
        self.cbo_client = QComboBox()
        self.cbo_client.setFixedHeight(36)
        self.cbo_client.addItem("", None)
        if self.data_manager and hasattr(self.data_manager, "clients"):
            try:
                clients = self.data_manager.clients.get_all_clients() or []
                for c in clients:
                    cid = c.get("Client_ID")
                    cname = c.get("Client_Name") or tr("sav.reception_dialog.client_prefix", id=cid)
                    if cid:
                        self.cbo_client.addItem(tr("sav.reception_dialog.client_id_fmt", name=cname, id=cid), int(cid))
            except Exception:
                pass
        form.addWidget(self.cbo_client, 0, 3)

        self.lbl_serial_info = QLabel()
        self.lbl_serial_info.setWordWrap(True)
        self.lbl_serial_info.setStyleSheet(
            "font-size: 11.5px; font-weight: 500; color: #64748B; border: none; background: transparent;"
        )
        form.addWidget(self.lbl_serial_info, 1, 1, 1, 3)

        self.lbl_symptom = QLabel()
        form.addWidget(self.lbl_symptom, 2, 0)
        self.txt_symptom = QLineEdit()
        self.txt_symptom.setFixedHeight(36)
        form.addWidget(self.txt_symptom, 2, 1)

        self.lbl_cosmetic = QLabel()
        form.addWidget(self.lbl_cosmetic, 2, 2)
        self.txt_cosmetic = QLineEdit()
        self.txt_cosmetic.setFixedHeight(36)
        form.addWidget(self.txt_cosmetic, 2, 3)

        self.lbl_acc = QLabel()
        form.addWidget(self.lbl_acc, 3, 0)
        self.txt_acc = QLineEdit()
        self.txt_acc.setFixedHeight(36)
        form.addWidget(self.txt_acc, 3, 1, 1, 3)

        intake_v.addLayout(form)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 4, 0, 0)
        btn_row.setSpacing(8)
        btn_row.addStretch()

        self.btn_cancel = QPushButton()
        self.btn_cancel.setFixedHeight(36)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setStyleSheet(
            "QPushButton { background: #FFFFFF; color: #334155; font-weight: 600; "
            "padding: 0 18px; border: 1px solid #CBD5E1; border-radius: 6px; }"
            "QPushButton:hover { background: #F1F5F9; }"
        )
        self.btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_cancel)

        self.btn_ok = QPushButton()
        self.btn_ok.setFixedHeight(36)
        self.btn_ok.setIcon(get_duotone_icon("wrench_sav", 16))
        self.btn_ok.setCursor(Qt.PointingHandCursor)
        self.btn_ok.setStyleSheet(
            "QPushButton { background: #0E7471; color: #FFFFFF; font-weight: 700; "
            "padding: 0 18px; border: none; border-radius: 6px; }"
            "QPushButton:hover { background: #0A5C59; }"
        )
        self.btn_ok.clicked.connect(self._submit)
        btn_row.addWidget(self.btn_ok)
        intake_v.addLayout(btn_row)

        layout.addWidget(intake_section)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("sav.reception_dialog.title"))
        self.lookup_tabs.setTabText(0, tr("sav.reception_dialog.tab_bon_rouge"))
        self.lookup_tabs.setTabText(1, tr("sav.reception_dialog.tab_client_search"))
        self.txt_bon_rouge.setPlaceholderText(tr("sav.reception_dialog.br_placeholder"))
        self.btn_br_search.setText(tr("sav.reception_dialog.btn_search"))
        if not self._br_items and self.txt_bon_rouge.text().strip() == "":
            self.lbl_br_summary.setText(tr("sav.reception_dialog.br_summary_default"))

        item_headers = [
            tr("sav.reception_dialog.headers_items.brand"),
            tr("sav.reception_dialog.headers_items.product"),
            tr("sav.reception_dialog.headers_items.reference"),
            tr("sav.reception_dialog.headers_items.serial"),
            tr("sav.reception_dialog.headers_items.status"),
        ]
        self.tbl_br_items.setHorizontalHeaderLabels(item_headers)
        self.tbl_client_bon_items.setHorizontalHeaderLabels(item_headers)
        self.tbl_client_bons.setHorizontalHeaderLabels([
            tr("sav.reception_dialog.headers_bons.bon_no"),
            tr("sav.reception_dialog.headers_bons.invoice"),
            tr("sav.reception_dialog.headers_bons.client"),
            tr("sav.reception_dialog.headers_bons.phone"),
            tr("sav.reception_dialog.headers_bons.date"),
        ])

        self.txt_client_phone.setPlaceholderText(tr("sav.reception_dialog.phone_placeholder"))
        self.txt_client_fname.setPlaceholderText(tr("sav.reception_dialog.fname_placeholder"))
        self.txt_client_lname.setPlaceholderText(tr("sav.reception_dialog.lname_placeholder"))
        self.btn_cl_search.setText(tr("sav.reception_dialog.btn_search"))
        self.txt_bon_item_filter.setPlaceholderText(tr("sav.reception_dialog.item_filter_placeholder"))

        self.lbl_serial.setText(tr("sav.reception_dialog.lbl_serial"))
        self.txt_serial.setPlaceholderText(tr("sav.reception_dialog.serial_placeholder"))
        self.lbl_client.setText(tr("sav.reception_dialog.lbl_client"))
        if self.cbo_client.count() > 0 and self.cbo_client.itemData(0) is None:
            self.cbo_client.setItemText(0, tr("sav.reception_dialog.client_auto"))
        if not self.txt_serial.text().strip():
            self.lbl_serial_info.setText(tr("sav.reception_dialog.serial_info_default"))
        self.lbl_symptom.setText(tr("sav.reception_dialog.lbl_symptom"))
        self.txt_symptom.setPlaceholderText(tr("sav.reception_dialog.symptom_placeholder"))
        self.lbl_cosmetic.setText(tr("sav.reception_dialog.lbl_cosmetic"))
        self.txt_cosmetic.setPlaceholderText(tr("sav.reception_dialog.cosmetic_placeholder"))
        self.lbl_acc.setText(tr("sav.reception_dialog.lbl_accessories"))
        self.txt_acc.setPlaceholderText(tr("sav.reception_dialog.accessories_placeholder"))
        self.btn_cancel.setText(tr("common.cancel"))
        self.btn_ok.setText(tr("sav.reception_dialog.btn_confirm"))

    def _populate_items_table(self, table: QTableWidget, items: List[Dict[str, Any]]) -> None:
        table.setRowCount(0)
        for it in items:
            row = table.rowCount()
            table.insertRow(row)
            table.setItem(row, 0, QTableWidgetItem(str(it.get("Brand_Mark") or "")))
            table.setItem(row, 1, QTableWidgetItem(str(it.get("Product_Name") or "")))
            table.setItem(row, 2, QTableWidgetItem(str(it.get("Barcode") or "")))
            table.setItem(row, 3, QTableWidgetItem(str(it.get("Serial_Number") or "")))
            table.setItem(row, 4, QTableWidgetItem(str(it.get("Serial_Status") or "")))

    def _apply_selected_product_to_intake(
        self,
        item: Dict[str, Any],
        client_id: Optional[int],
        silent: bool = False,
    ) -> None:
        sn = str(item.get("Serial_Number") or "").strip()
        if not sn:
            if not silent:
                QMessageBox.warning(
                    self,
                    tr("sav.reception_dialog.warn_missing_serial_title"),
                    tr("sav.reception_dialog.warn_missing_serial_msg"),
                )
            return
        if client_id and hasattr(self, "cbo_client"):
            idx = self.cbo_client.findData(int(client_id))
            if idx >= 0:
                self.cbo_client.setCurrentIndex(idx)
        self.txt_serial.setText(sn)
        self.lbl_serial_info.setText(
            tr(
                "sav.reception_dialog.serial_ready_html",
                brand=item.get('Brand_Mark', ''),
                product=item.get('Product_Name', ''),
                serial=sn,
            )
        )

    def _lookup_bon_rouge(self) -> None:
        code = self.txt_bon_rouge.text().strip()
        if not code or not self.data_manager or not hasattr(self.data_manager, "sav"):
            return
        bon = self.data_manager.sav.find_bon_by_bon_rouge(code)
        if not bon:
            self._br_items = []
            self._br_client_id = None
            self.tbl_br_items.setRowCount(0)
            self.lbl_br_summary.setStyleSheet(
                "color: #DC2626; font-size: 11.5px; font-weight: 600; border: none; background: transparent;"
            )
            self.lbl_br_summary.setText(tr("sav.reception_dialog.br_not_found", code=code))
            return
        self._br_items = bon.get("items") or []
        self._br_client_id = bon.get("Client_ID")
        self.lbl_br_summary.setStyleSheet(
            "color: #0E7471; font-size: 12px; font-weight: 600; border: none; background: transparent;"
        )
        self.lbl_br_summary.setText(
            tr(
                "sav.reception_dialog.br_found_fmt",
                bon_no=bon.get('Order_Number') or bon.get('Invoice_No'),
                client=bon.get('Client_Name') or tr("sav.workspace.dialogs.client_fallback"),
                phone=bon.get('Client_Phone', '-'),
                date=str(bon.get('Order_Date') or '')[:10],
            )
        )
        self._populate_items_table(self.tbl_br_items, self._br_items)
        if len(self._br_items) == 1:
            self.tbl_br_items.selectRow(0)
            self._apply_selected_product_to_intake(self._br_items[0], self._br_client_id, silent=True)

    def _select_br_item(self, silent: bool = False, row_idx: Optional[int] = None) -> None:
        row = self.tbl_br_items.currentRow() if row_idx is None else row_idx
        if row < 0 or row >= len(self._br_items):
            if not silent:
                QMessageBox.information(
                    self,
                    tr("sav.reception_dialog.warn_select_title"),
                    tr("sav.reception_dialog.warn_select_br_item"),
                )
            return
        self._apply_selected_product_to_intake(self._br_items[row], self._br_client_id, silent=silent)

    def _search_client_bons(self) -> None:
        parts = [
            self.txt_client_phone.text().strip(),
            self.txt_client_fname.text().strip(),
            self.txt_client_lname.text().strip(),
        ]
        query = " ".join(p for p in parts if p)
        if not query or not self.data_manager or not hasattr(self.data_manager, "sav"):
            return
        self._client_bons = self.data_manager.sav.search_client_bons(query) or []
        self.tbl_client_bons.setRowCount(0)
        self.tbl_client_bon_items.setRowCount(0)
        for b in self._client_bons:
            r = self.tbl_client_bons.rowCount()
            self.tbl_client_bons.insertRow(r)
            self.tbl_client_bons.setItem(r, 0, QTableWidgetItem(str(b.get("Order_Number") or "")))
            self.tbl_client_bons.setItem(r, 1, QTableWidgetItem(str(b.get("Invoice_No") or "")))
            self.tbl_client_bons.setItem(r, 2, QTableWidgetItem(str(b.get("Client_Name") or "")))
            self.tbl_client_bons.setItem(r, 3, QTableWidgetItem(str(b.get("Client_Phone") or "")))
            self.tbl_client_bons.setItem(r, 4, QTableWidgetItem(str(b.get("Order_Date") or "")[:10]))
        if self._client_bons:
            self.tbl_client_bons.selectRow(0)

    def _on_client_bon_selected(self) -> None:
        row = self.tbl_client_bons.currentRow()
        if row < 0 or row >= len(self._client_bons):
            self._selected_bon_items = []
            self.tbl_client_bon_items.setRowCount(0)
            return
        self._selected_bon_items = self._client_bons[row].get("items") or []
        self._filter_client_bon_items()

    def _filter_client_bon_items(self) -> None:
        q = self.txt_bon_item_filter.text().strip().lower() if hasattr(self, "txt_bon_item_filter") else ""
        filtered = [
            it for it in self._selected_bon_items
            if not q
            or q in str(it.get("Product_Name") or "").lower()
            or q in str(it.get("Brand_Mark") or "").lower()
            or q in str(it.get("Serial_Number") or "").lower()
            or q in str(it.get("Barcode") or "").lower()
        ]
        self._filtered_bon_items = filtered
        self._populate_items_table(self.tbl_client_bon_items, filtered)

    def _select_client_bon_item(self, silent: bool = False, row_idx: Optional[int] = None) -> None:
        row = self.tbl_client_bon_items.currentRow() if row_idx is None else row_idx
        items = getattr(self, "_filtered_bon_items", self._selected_bon_items)
        if row < 0 or row >= len(items):
            if not silent:
                QMessageBox.information(
                    self,
                    tr("sav.reception_dialog.warn_select_title"),
                    tr("sav.reception_dialog.warn_select_client_item"),
                )
            return
        bon_row = self.tbl_client_bons.currentRow()
        cid = self._client_bons[bon_row].get("Client_ID") if 0 <= bon_row < len(self._client_bons) else None
        self._apply_selected_product_to_intake(items[row], cid, silent=silent)

    def _on_serial_changed(self, text: str) -> None:
        sn = (text or "").strip()
        if len(sn) < 3 or not self.data_manager or not hasattr(self.data_manager, "serials"):
            return
        try:
            details = self.data_manager.serials.get_serial_details(sn)
            if details and isinstance(details, dict):
                p_name = details.get("Product_Name") or tr("sav.reception_dialog.appliance_fallback")
                brand = details.get("Brand_Mark") or ""
                cid = details.get("Resolved_Client_ID") or details.get("Original_Client_ID")
                c_name = details.get("Original_Client_Name") or (
                    tr("sav.reception_dialog.client_prefix", id=cid) if cid else tr("sav.reception_dialog.counter_client")
                )
                self.lbl_serial_info.setText(
                    tr("sav.reception_dialog.serial_detected_html", brand=brand, product=p_name, client=c_name)
                )
                if cid and hasattr(self, "cbo_client"):
                    idx = self.cbo_client.findData(int(cid))
                    if idx >= 0:
                        self.cbo_client.setCurrentIndex(idx)
        except Exception:
            pass

    def _submit(self) -> None:
        sn = self.txt_serial.text().strip()
        if not sn:
            QMessageBox.warning(self, tr("common.required_field"), tr("sav.reception_dialog.warn_enter_serial"))
            return
        try:
            if self.data_manager and hasattr(self.data_manager, "sav"):
                uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                cid_override = self.cbo_client.currentData() if hasattr(self, "cbo_client") else None
                kwargs = {
                    "serial_number": sn,
                    "symptom": self.txt_symptom.text().strip(),
                    "cosmetic_condition": self.txt_cosmetic.text().strip(),
                    "accessories": self.txt_acc.text().strip(),
                    "received_by_user_id": uid,
                }
                if cid_override:
                    kwargs["client_id_override"] = int(cid_override)
                self.created_ticket = self.data_manager.sav.check_in_reception(**kwargs)
            else:
                self.created_ticket = {
                    "ticket_id": 899,
                    "ticket_number": "SAV-2026-0899",
                    "bon_reparation_barcode": "BREP-2026-0899",
                    "serial_number": sn,
                    "symptom": self.txt_symptom.text().strip(),
                }
            self.accept()
        except Exception as err:
            QMessageBox.critical(self, tr("sav.reception_dialog.err_bon_title"), str(err))
