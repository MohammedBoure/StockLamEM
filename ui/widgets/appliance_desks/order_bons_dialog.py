# -*- coding: utf-8 -*-
"""
Minimal, clean dialogs for viewing, editing, and exporting Order Desk Bons
(Today's Bons + all unclosed Bon de Livraison vouchers).
"""

import logging
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QDate, Qt, QSize, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QCompleter,
    QDateEdit,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabBar,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money
from ui.icons import get_duotone_icon
from .bon_pdf_export import export_order_bon_to_pdf

logger = logging.getLogger("StockLam.UI.OrderBonsDialog")


BOND_TYPE_LABEL_KEYS = {
    "BON_C": "desks.order_bons.bond_type_bon_c",
    "BON_CREDIT": "desks.order_bons.bond_type_bon_credit",
    "BON_LIVRAISON": "desks.order_bons.bond_type_bon_livraison",
    "BON_VERSEMENT": "desks.order_bons.bond_type_bon_versement",
}

STATUS_LABEL_KEYS = {
    "CONFIRMED_PENDING_PAYMENT": "desks.order_bons.status_CONFIRMED_PENDING_PAYMENT",
    "PAID_PENDING_DISPATCH": "desks.order_bons.status_PAID_PENDING_DISPATCH",
    "APPROVED_CREDIT_PENDING_DISPATCH": "desks.order_bons.status_APPROVED_CREDIT_PENDING_DISPATCH",
    "APPROVED_LIVRAISON_PENDING_DISPATCH": "desks.order_bons.status_APPROVED_LIVRAISON_PENDING_DISPATCH",
    "PARTIALLY_DISPATCHED": "desks.order_bons.status_PARTIALLY_DISPATCHED",
    "DISPATCHED_PENDING_COD": "desks.order_bons.status_DISPATCHED_PENDING_COD",
    "COMPLETED": "desks.order_bons.status_COMPLETED",
    "CANCELLED": "desks.order_bons.status_CANCELLED",
}


class OrderBonEditDialog(QDialog):
    """Sleek, container-free modal dialog for editing an Order Desk Bon."""

    def __init__(
        self,
        data_manager: Any,
        order_data: Dict[str, Any],
        catalog_items: Optional[List[Dict[str, Any]]] = None,
        clients_list: Optional[List[Dict[str, Any]]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.order_data = dict(order_data)
        self.catalog_items = list(catalog_items or [])
        self.clients_list = list(clients_list or [])
        self.updated_result: Optional[Dict[str, Any]] = None
        self._edit_lines: List[Dict[str, Any]] = []

        self.resize(740, 480)
        self._load_initial_data()
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self._refresh_table()

    def _load_initial_data(self) -> None:
        if not self.clients_list and self.data_manager and hasattr(self.data_manager, "clients"):
            try:
                self.clients_list = self.data_manager.clients.get_all_clients() or []
            except Exception:
                self.clients_list = []

        if not self.catalog_items and self.data_manager and hasattr(self.data_manager, "serials"):
            try:
                self.catalog_items = self.data_manager.serials.get_catalog_with_theoretical_stock(only_available=True) or []
            except Exception:
                self.catalog_items = []

        raw_lines = self.order_data.get("lines") or []
        if not raw_lines and self.data_manager and hasattr(self.data_manager, "bonds"):
            oid = self.order_data.get("Order_ID")
            if oid:
                raw_lines = self.data_manager.bonds.get_order_lines(int(oid)) or []

        for ln in raw_lines:
            self._edit_lines.append({
                "product_id": int(ln.get("Product_ID") or ln.get("product_id") or 0),
                "name": str(ln.get("Product_Name") or ln.get("name") or ""),
                "mark": str(ln.get("Brand_Mark") or ln.get("mark") or ""),
                "barcode": str(ln.get("Barcode") or ln.get("barcode") or "").strip(),
                "coloure": str(ln.get("Color_Finish") or ln.get("coloure") or "Standard"),
                "quantity": int(ln.get("Quantity_Ordered") or ln.get("quantity") or 1),
                "unit_price_ttc": float(ln.get("Unit_Price_TTC") or ln.get("unit_price_ttc") or 0.0),
            })

    def _init_ui(self) -> None:
        self.setStyleSheet("""
            QDialog { background-color: #FFFFFF; color: #1E293B; }
            QLabel { border: none; background: transparent; color: #334155; font-size: 12px; }
            QLineEdit, QComboBox {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 4px;
                padding: 4px 8px;
                font-size: 12px;
                color: #1E293B;
            }
            QLineEdit:focus, QComboBox:focus { border: 1.5px solid #007572; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # Row 1: Client + Type de Bon
        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        self.lbl_client = QLabel()
        top_row.addWidget(self.lbl_client)
        self.cbo_client = QComboBox()
        self.cbo_client.setEditable(True)
        self.cbo_client.setFixedHeight(34)
        curr_cid = int(self.order_data.get("Client_ID") or 1)
        sel_idx = 0
        for idx, c in enumerate(self.clients_list):
            cid = int(c.get("Client_ID") or 0)
            cname = str(c.get("Client_Name") or f"Client #{cid}")
            self.cbo_client.addItem(cname, cid)
            if cid == curr_cid:
                sel_idx = idx
        if self.cbo_client.count() == 0:
            self.cbo_client.addItem(str(self.order_data.get("Client_Name") or tr("desks.order_bons.client_standard")), curr_cid)
        self.cbo_client.setCurrentIndex(sel_idx)
        completer = QCompleter(self.cbo_client.model(), self.cbo_client)
        completer.setFilterMode(Qt.MatchContains)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.cbo_client.setCompleter(completer)
        top_row.addWidget(self.cbo_client, 2)

        self.lbl_type = QLabel()
        top_row.addWidget(self.lbl_type)
        self.cbo_type = QComboBox()
        self.cbo_type.setFixedHeight(34)
        for code, key in BOND_TYPE_LABEL_KEYS.items():
            self.cbo_type.addItem(tr(key), code)
        curr_type = str(self.order_data.get("Bond_Type") or "BON_C").upper()
        t_idx = self.cbo_type.findData(curr_type)
        if t_idx >= 0:
            self.cbo_type.setCurrentIndex(t_idx)
        # Lock type change if an invoice already exists
        if self.order_data.get("Invoice_ID"):
            self.cbo_type.setEnabled(False)
        self.cbo_type.currentIndexChanged.connect(self._on_type_changed)
        top_row.addWidget(self.cbo_type, 1)
        layout.addLayout(top_row)

        # Row 2: Delivery Address (visible when BON_LIVRAISON or non-empty)
        self.txt_addr = QLineEdit(str(self.order_data.get("Delivery_Address") or ""))
        self.txt_addr.setFixedHeight(34)
        layout.addWidget(self.txt_addr)
        self._on_type_changed()

        # Row 3: Quick Add Product Bar
        add_row = QHBoxLayout()
        add_row.setSpacing(8)
        self.cbo_add_prod = QComboBox()
        self.cbo_add_prod.setEditable(True)
        self.cbo_add_prod.setFixedHeight(34)
        for p in self.catalog_items:
            p_title = f"{p.get('Brand_Mark', '')} {p.get('Product_Name', '')}".strip()
            bc_txt = str(p.get("Barcode") or "").strip()
            p_price = float(p.get("Unit_Price_TTC") or p.get("Price_1_TTC") or 0.0)
            label_txt = f"[{bc_txt}] {p_title} — {format_money(p_price)} DA" if bc_txt else f"{p_title} — {format_money(p_price)} DA"
            self.cbo_add_prod.addItem(label_txt, p)
        prod_comp = QCompleter(self.cbo_add_prod.model(), self.cbo_add_prod)
        prod_comp.setFilterMode(Qt.MatchContains)
        prod_comp.setCaseSensitivity(Qt.CaseInsensitive)
        self.cbo_add_prod.setCompleter(prod_comp)
        if self.cbo_add_prod.lineEdit():
            self.cbo_add_prod.lineEdit().returnPressed.connect(self._on_add_prod_enter)
        add_row.addWidget(self.cbo_add_prod, 1)

        self.btn_add = QPushButton()
        self.btn_add.setFixedHeight(34)
        self.btn_add.setCursor(Qt.PointingHandCursor)
        self.btn_add.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF; color: #007572; border: 1px solid #007572;
                border-radius: 4px; font-weight: 700; padding: 0 12px;
            }
            QPushButton:hover { background-color: #E6F4F1; }
        """)
        self.btn_add.clicked.connect(self._add_selected_product)
        add_row.addWidget(self.btn_add)
        layout.addLayout(add_row)

        # Row 4: Lines Table (6 columns: Désignation, Code-barres, Couleur, Qté, Prix U., Suppr.)
        self.table = QTableWidget(0, 6)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setStyleSheet("""
            QTableWidget { border: 1px solid #DDE3EA; border-radius: 4px; gridline-color: #E2E8F0; }
            QHeaderView::section {
                background-color: #F8FAFC; color: #1E293B; font-weight: 700;
                padding: 6px; border: none; border-bottom: 2px solid #007572;
            }
        """)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.Fixed)
        self.table.setColumnWidth(3, 85)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.Fixed)
        self.table.setColumnWidth(5, 60)
        layout.addWidget(self.table, 1)

        # Row 5: Total + Save / Cancel
        footer = QHBoxLayout()
        self.lbl_total = QLabel()
        self.lbl_total.setStyleSheet("font-size: 14px; font-weight: 800; color: #007572;")
        footer.addWidget(self.lbl_total)
        footer.addStretch()

        self.btn_cancel = QPushButton()
        self.btn_cancel.setFixedHeight(38)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF; color: #475569; border: 1px solid #CBD5E1;
                border-radius: 4px; font-weight: 600; padding: 0 14px;
            }
            QPushButton:hover { background-color: #F1F5F9; }
        """)
        self.btn_cancel.clicked.connect(self.reject)
        footer.addWidget(self.btn_cancel)

        self.btn_save = QPushButton()
        self.btn_save.setFixedHeight(38)
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.setStyleSheet("""
            QPushButton {
                background-color: #007572; color: #FFFFFF; border: none;
                border-radius: 4px; font-weight: 700; padding: 0 18px;
            }
            QPushButton:hover { background-color: #005A57; }
        """)
        self.btn_save.clicked.connect(self._save_changes)
        footer.addWidget(self.btn_save)
        layout.addLayout(footer)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(
            tr("desks.order_bons.edit_title", order_num=self.order_data.get("Order_Number", "Bon"))
        )
        self.lbl_client.setText(tr("desks.order_bons.lbl_client"))
        self.lbl_type.setText(tr("desks.order_bons.lbl_type"))
        for idx in range(self.cbo_type.count()):
            code = self.cbo_type.itemData(idx)
            if code in BOND_TYPE_LABEL_KEYS:
                self.cbo_type.setItemText(idx, tr(BOND_TYPE_LABEL_KEYS[code]))
        if self.order_data.get("Invoice_ID"):
            self.cbo_type.setToolTip(tr("desks.order_bons.type_locked_tooltip"))
        self.txt_addr.setPlaceholderText(tr("desks.order_bons.addr_placeholder"))
        if self.cbo_add_prod.lineEdit():
            self.cbo_add_prod.lineEdit().setPlaceholderText(tr("desks.order_bons.add_prod_placeholder"))
        self.btn_add.setText(tr("desks.order_bons.btn_add"))
        self.table.setHorizontalHeaderLabels([
            tr("desks.order_bons.edit_col_designation"),
            tr("desks.order_bons.edit_col_barcode"),
            tr("desks.order_bons.edit_col_color"),
            tr("desks.order_bons.edit_col_qty"),
            tr("desks.order_bons.edit_col_unit_price"),
            tr("desks.order_bons.edit_col_remove"),
        ])
        self.btn_cancel.setText(tr("desks.order_bons.btn_cancel"))
        self.btn_save.setText(tr("desks.order_bons.btn_save"))
        tot = sum(float(x["unit_price_ttc"]) * int(x["quantity"]) for x in self._edit_lines)
        self.lbl_total.setText(tr("desks.order_bons.lbl_total_ttc", amount=format_money(tot)))

    def _on_type_changed(self) -> None:
        is_bl = self.cbo_type.currentData() == "BON_LIVRAISON"
        self.txt_addr.setVisible(is_bl or bool(self.txt_addr.text().strip()))

    def _on_add_prod_enter(self) -> None:
        raw = (self.cbo_add_prod.currentText() or "").strip()
        if raw:
            for idx, p in enumerate(self.catalog_items):
                tokens = [t.strip() for t in str(p.get("Barcode") or "").split(",") if t.strip()]
                if raw in tokens or raw == str(p.get("Barcode") or "").strip():
                    self.cbo_add_prod.setCurrentIndex(idx)
                    break
        self._add_selected_product()

    def _add_selected_product(self) -> None:
        prod = self.cbo_add_prod.currentData()
        if not isinstance(prod, dict):
            return
        pid = int(prod.get("Product_ID") or 0)
        if not pid:
            return
        for item in self._edit_lines:
            if item["product_id"] == pid:
                item["quantity"] += 1
                self._refresh_table()
                return
        self._edit_lines.append({
            "product_id": pid,
            "name": str(prod.get("Product_Name") or ""),
            "mark": str(prod.get("Brand_Mark") or ""),
            "barcode": str(prod.get("Barcode") or "").strip(),
            "coloure": str(prod.get("Color_Finish") or "Standard"),
            "quantity": 1,
            "unit_price_ttc": float(prod.get("Unit_Price_TTC") or prod.get("Price_1_TTC") or 0.0),
        })
        self._refresh_table()

    def _refresh_table(self) -> None:
        self.table.setRowCount(0)
        tot = 0.0
        for idx, item in enumerate(self._edit_lines):
            self.table.insertRow(idx)
            title = f"{item.get('mark', '')} {item.get('name', '')}".strip()
            self.table.setItem(idx, 0, QTableWidgetItem(title))

            bc_txt = str(item.get("barcode") or item.get("Barcode") or "—").strip() or "—"
            it_bc = QTableWidgetItem(bc_txt)
            it_bc.setTextAlignment(Qt.AlignCenter)
            it_bc.setFont(QFont("Consolas", 9, QFont.Bold))
            self.table.setItem(idx, 1, it_bc)

            self.table.setItem(idx, 2, QTableWidgetItem(str(item.get("coloure") or "-")))

            spn = QSpinBox()
            spn.setRange(1, 999)
            spn.setValue(int(item["quantity"]))
            spn.setAlignment(Qt.AlignCenter)
            spn.valueChanged.connect(lambda val, i=idx: self._on_qty_changed(i, val))
            self.table.setCellWidget(idx, 3, spn)

            u_price = float(item["unit_price_ttc"])
            tot += u_price * int(item["quantity"])
            it_p = QTableWidgetItem(f"{format_money(u_price)} DA")
            it_p.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(idx, 4, it_p)

            btn_del = QPushButton("×")
            btn_del.setCursor(Qt.PointingHandCursor)
            btn_del.setStyleSheet("""
                QPushButton {
                    background: transparent; color: #DC2626; font-size: 16px;
                    font-weight: 800; border: none; padding: 0;
                }
                QPushButton:hover { background-color: #FEE2E2; border-radius: 4px; }
            """)
            btn_del.clicked.connect(lambda _=False, i=idx: self._remove_line(i))
            self.table.setCellWidget(idx, 5, btn_del)

        self.lbl_total.setText(tr("desks.order_bons.lbl_total_ttc", amount=format_money(tot)))

    def _on_qty_changed(self, idx: int, val: int) -> None:
        if 0 <= idx < len(self._edit_lines):
            self._edit_lines[idx]["quantity"] = int(val)
            tot = sum(float(x["unit_price_ttc"]) * int(x["quantity"]) for x in self._edit_lines)
            self.lbl_total.setText(tr("desks.order_bons.lbl_total_ttc", amount=format_money(tot)))

    def _remove_line(self, idx: int) -> None:
        if 0 <= idx < len(self._edit_lines):
            del self._edit_lines[idx]
            self._refresh_table()

    def _save_changes(self) -> None:
        if not self._edit_lines:
            QMessageBox.warning(
                self,
                tr("desks.order_bons.msg_items_required_title"),
                tr("desks.order_bons.msg_items_required_body"),
            )
            return
        try:
            oid = int(self.order_data["Order_ID"])
            cid = int(self.cbo_client.currentData() or self.order_data.get("Client_ID") or 1)
            b_type = str(self.cbo_type.currentData() or "BON_C")
            addr = self.txt_addr.text().strip() or None
            uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)

            if self.data_manager and hasattr(self.data_manager, "bonds"):
                self.updated_result = self.data_manager.bonds.update_sales_order_draft(
                    order_id=oid,
                    client_id=cid,
                    bond_type=b_type,
                    items=self._edit_lines,
                    delivery_address=addr,
                    user_id=uid,
                )
            else:
                tot = sum(float(x["unit_price_ttc"]) * int(x["quantity"]) for x in self._edit_lines)
                self.updated_result = {
                    "success": True,
                    "order_id": oid,
                    "order_number": self.order_data.get("Order_Number"),
                    "bond_type": b_type,
                    "total_ttc": tot,
                }
            self.accept()
        except Exception as err:
            QMessageBox.critical(self, tr("desks.order_bons.msg_edit_error_title"), str(err))


class OrderBonDetailsDialog(QDialog):
    """Read-only modal displaying the Bon header and all products inside the selected Bon."""

    def __init__(
        self,
        data_manager: Any,
        order_data: Dict[str, Any],
        is_editable: bool = False,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.order_data = dict(order_data or {})
        self.is_editable = bool(is_editable)
        self.edit_requested = False

        self.setModal(True)
        self.setWindowFlags(
            self.windowFlags()
            | Qt.Window
            | Qt.WindowMinimizeButtonHint
            | Qt.WindowMaximizeButtonHint
            | Qt.WindowCloseButtonHint
        )
        self.resize(900, 560)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)

        ord_num = str(self.order_data.get("Order_Number") or f"#{self.order_data.get('Order_ID', '')}")
        self.setWindowTitle(f"{ord_num} — {tr('desks.order_bons.list_title')}")
        self.setStyleSheet("""
            QDialog { background-color: #FFFFFF; color: #1E293B; }
            QLabel { border: none; background: transparent; color: #1E293B; }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)

        # Header Summary Card
        card = QWidget()
        card.setStyleSheet(
            "QWidget { background-color: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 6px; }"
            "QLabel { border: none; background: transparent; }"
        )
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(14, 10, 14, 10)
        card_lay.setSpacing(6)

        row1 = QHBoxLayout()
        row1.setSpacing(16)
        b_type = str(self.order_data.get("Bond_Type") or "BON_C").upper()
        type_key = BOND_TYPE_LABEL_KEYS.get(b_type)
        type_lbl = tr(type_key) if type_key else b_type

        raw_st = str(self.order_data.get("Status") or "")
        st_key = STATUS_LABEL_KEYS.get(raw_st)
        st_lbl = tr(st_key) if st_key else raw_st

        lbl_num = QLabel(f"<b>{ord_num}</b>  •  {type_lbl}")
        lbl_num.setStyleSheet("font-size: 14px; color: #007572;")
        row1.addWidget(lbl_num)

        row1.addStretch()
        lbl_date = QLabel(str(self.order_data.get("Order_Date") or "")[:16])
        lbl_date.setStyleSheet("font-size: 12px; color: #64748B; font-weight: 600;")
        row1.addWidget(lbl_date)

        lbl_st = QLabel(st_lbl)
        lbl_st.setStyleSheet(
            "font-size: 12px; font-weight: 700; padding: 3px 10px; border-radius: 4px; "
            + ("background-color: #DCFCE7; color: #15803D;" if raw_st == "COMPLETED" else "background-color: #FEF3C7; color: #B45309;")
        )
        row1.addWidget(lbl_st)
        card_lay.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(16)
        c_name = str(self.order_data.get("Client_Name") or tr("desks.order_client.client_walkin"))
        c_phone = str(self.order_data.get("Client_Phone") or "").strip()
        client_txt = f"{tr('desks.order_bons.lbl_client')} <b>{c_name}</b>" + (f" ({c_phone})" if c_phone else "")
        lbl_client = QLabel(client_txt)
        lbl_client.setStyleSheet("font-size: 12.5px;")
        row2.addWidget(lbl_client)

        addr = str(self.order_data.get("Delivery_Address") or "").strip()
        if addr:
            lbl_addr = QLabel(f"• {addr}")
            lbl_addr.setStyleSheet("font-size: 12px; color: #475569;")
            row2.addWidget(lbl_addr)
        row2.addStretch()

        tot = float(self.order_data.get("Total_Amount_TTC") or 0.0)
        lbl_tot = QLabel(tr("desks.order_bons.lbl_total_ttc", amount=format_money(tot)))
        lbl_tot.setStyleSheet("font-size: 13.5px; font-weight: 800; color: #0F172A;")
        row2.addWidget(lbl_tot)
        card_lay.addLayout(row2)
        layout.addWidget(card)

        # Products Table
        lines = list(self.order_data.get("lines") or [])
        if not lines and self.data_manager and hasattr(self.data_manager, "bonds") and self.order_data.get("Order_ID"):
            try:
                lines = self.data_manager.bonds.get_order_lines(int(self.order_data["Order_ID"])) or []
                self.order_data["lines"] = lines
            except Exception:
                lines = []

        self.table = QTableWidget(0, 6)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setHorizontalHeaderLabels([
            tr("desks.order_bons.edit_col_designation"),
            tr("desks.order_bons.edit_col_barcode"),
            tr("desks.order_bons.edit_col_color"),
            tr("desks.order_bons.edit_col_qty"),
            tr("desks.order_bons.edit_col_unit_price"),
            tr("desks.order_bons.list_col_total"),
        ])
        self.table.setStyleSheet("""
            QTableWidget {
                border: 1px solid #DDE3EA; border-radius: 5px;
                gridline-color: #E2E8F0; selection-background-color: #E6F4F1; selection-color: #0F172A;
            }
            QHeaderView::section {
                background-color: #F8FAFC; color: #0F172A; font-weight: 700; font-size: 12px;
                padding: 7px; border: none; border-bottom: 2px solid #007572;
            }
        """)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeToContents)

        for row, ln in enumerate(lines):
            self.table.insertRow(row)
            it_name = QTableWidgetItem(str(ln.get("Product_Name") or ""))
            it_name.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table.setItem(row, 0, it_name)

            bc = str(ln.get("Barcode") or "").strip()
            ref = str(ln.get("Manuf_Cat_No") or ln.get("Primary_Ref") or "").strip()
            code_txt = f"{bc} | {ref}" if (bc and ref and bc != ref) else (bc or ref or "—")
            it_code = QTableWidgetItem(code_txt)
            it_code.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 1, it_code)

            it_col = QTableWidgetItem(str(ln.get("Color_Finish") or "Standard"))
            it_col.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 2, it_col)

            q_ord = int(ln.get("Quantity_Ordered") or 0)
            q_disp = int(ln.get("Quantity_Dispatched") or 0)
            qty_txt = f"{q_ord}" if q_disp <= 0 else f"{q_ord} ({q_disp}/{q_ord})"
            it_qty = QTableWidgetItem(qty_txt)
            it_qty.setTextAlignment(Qt.AlignCenter)
            it_qty.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table.setItem(row, 3, it_qty)

            up = float(ln.get("Unit_Price_TTC") or 0.0)
            it_up = QTableWidgetItem(f"{format_money(up)} DA")
            it_up.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(row, 4, it_up)

            lt = float(ln.get("Line_Total_TTC") if ln.get("Line_Total_TTC") is not None else up * q_ord)
            it_lt = QTableWidgetItem(f"{format_money(lt)} DA")
            it_lt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_lt.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table.setItem(row, 5, it_lt)

        layout.addWidget(self.table, 1)

        # Footer
        footer = QHBoxLayout()
        footer.setSpacing(8)
        footer.addStretch()

        if self.is_editable:
            self.btn_edit = QPushButton(tr("desks.order_bons.btn_edit"))
            self.btn_edit.setIcon(get_duotone_icon("edit", 14))
            self.btn_edit.setIconSize(QSize(14, 14))
            self.btn_edit.setFixedHeight(36)
            self.btn_edit.setCursor(Qt.PointingHandCursor)
            self.btn_edit.setStyleSheet("""
                QPushButton {
                    background-color: #FFFFFF; color: #007572; border: 1.5px solid #007572;
                    border-radius: 4px; font-weight: 700; padding: 0 14px;
                }
                QPushButton:hover { background-color: #E6F4F1; }
            """)
            self.btn_edit.clicked.connect(self._on_edit_clicked)
            footer.addWidget(self.btn_edit)

        self.btn_pdf = QPushButton(tr("desks.order_bons.btn_pdf"))
        self.btn_pdf.setIcon(get_duotone_icon("statement", 14))
        self.btn_pdf.setIconSize(QSize(14, 14))
        self.btn_pdf.setFixedHeight(36)
        self.btn_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_pdf.setStyleSheet("""
            QPushButton {
                background-color: #007572; color: #FFFFFF; border: none;
                border-radius: 4px; font-weight: 700; padding: 0 16px;
            }
            QPushButton:hover { background-color: #005A57; }
        """)
        self.btn_pdf.clicked.connect(
            lambda: export_order_bon_to_pdf(self.data_manager, self.order_data, parent_widget=self)
        )
        footer.addWidget(self.btn_pdf)

        self.btn_close = QPushButton(tr("desks.order_bons.btn_close"))
        self.btn_close.setFixedHeight(36)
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

    def _on_edit_clicked(self) -> None:
        self.edit_requested = True
        self.accept()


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
        self.resize(1200, 760)
        self.setWindowState(self.windowState() | Qt.WindowMaximized)
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.refresh_bons()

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
        self.date_from.setCalendarPopup(True)
        self.date_from.setDisplayFormat("yyyy-MM-dd")
        self.date_from.setFixedHeight(32)
        self.date_from.dateChanged.connect(self._on_date_range_changed)
        date_bar.addWidget(self.date_from)

        self.lbl_date_to = QLabel()
        self.lbl_date_to.setStyleSheet("font-size: 12px; font-weight: 600; color: #475569;")
        date_bar.addWidget(self.lbl_date_to)

        self.date_to = QDateEdit(QDate.currentDate())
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
        self.table.setStyleSheet("""
            QTableWidget {
                border: 1px solid #DDE3EA; border-radius: 5px;
                gridline-color: #E2E8F0; selection-background-color: #E6F4F1; selection-color: #0F172A;
            }
            QHeaderView::section {
                background-color: #F8FAFC; color: #0F172A; font-weight: 700; font-size: 12px;
                padding: 7px; border: none; border-bottom: 2px solid #007572;
            }
        """)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.Stretch)
        h.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(6, QHeaderView.ResizeToContents)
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
            QPushButton:disabled { background-color: #CBD5E1; color: #FFFFFF; }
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

            self.table.setItem(row, 2, QTableWidgetItem(str(b.get("Client_Name") or tr("desks.order_client.client_walkin"))))
            self.table.setItem(row, 3, QTableWidgetItem(str(b.get("Order_Date") or "")[:16]))

            tot = float(b.get("Total_Amount_TTC") or 0.0)
            it_tot = QTableWidgetItem(f"{format_money(tot)} DA")
            it_tot.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_tot.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table.setItem(row, 4, it_tot)

            rem = float(b.get("Amount_Remaining_Credit") if b.get("Amount_Remaining_Credit") is not None else tot)
            if str(b.get("Status") or "") in ("COMPLETED", "PAID_PENDING_DISPATCH"):
                rem = 0.0
            it_rem = QTableWidgetItem(f"{format_money(rem)} DA")
            it_rem.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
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
        self._on_selection_changed()

    def _selected_bon(self) -> Optional[Dict[str, Any]]:
        row = self.table.currentRow()
        if row < 0:
            return None
        it = self.table.item(row, 0)
        return it.data(Qt.UserRole) if it else None

    def _is_editable(self, bon: Optional[Dict[str, Any]]) -> bool:
        if not bon:
            return False
        st = str(bon.get("Status") or "")
        b_type = str(bon.get("Bond_Type") or "")
        lines = bon.get("lines") or []
        if any(int(l.get("Quantity_Dispatched") or 0) > 0 for l in lines):
            return False
        if bon.get("Invoice_ID") is not None:
            return False
        if float(bon.get("Amount_Paid_So_Far") or 0.0) > 0.01:
            return False
        if st == "CONFIRMED_PENDING_PAYMENT":
            return True
        if b_type == "BON_LIVRAISON" and st == "APPROVED_LIVRAISON_PENDING_DISPATCH":
            return True
        return False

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
            QMessageBox.information(
                self,
                tr("desks.order_bons.msg_not_editable_title"),
                tr("desks.order_bons.msg_not_editable_body"),
            )
            return
        if self._inline_edit:
            self.editBonRequested.emit(bon)
            self.accept()
            return
        dlg = OrderBonEditDialog(
            data_manager=self.data_manager,
            order_data=bon,
            catalog_items=self.catalog_items,
            clients_list=self.clients_list,
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted and dlg.updated_result:
            self.was_modified = True
            self.refresh_bons()

    def _export_selected_pdf(self) -> None:
        bon = self._selected_bon()
        if not bon:
            return
        export_order_bon_to_pdf(self.data_manager, bon, parent_widget=self)
