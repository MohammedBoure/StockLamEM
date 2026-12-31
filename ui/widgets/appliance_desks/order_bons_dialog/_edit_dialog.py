# -*- coding: utf-8 -*-

"""OrderBonEditDialog for modifying draft/unsettled Order Desk vouchers."""

from typing import Any, Dict, List, Optional
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QCompleter,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money
from ._constants import BOND_TYPE_LABEL_KEYS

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
            label_txt = f"[{bc_txt}] {p_title} — {format_money(p_price, 'DA')}" if bc_txt else f"{p_title} — {format_money(p_price, 'DA')}"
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
            it_p = QTableWidgetItem(format_money(u_price, "DA"))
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
