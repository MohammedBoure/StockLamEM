# -*- coding: utf-8 -*-

"""OrderBonDetailsDialog for inspecting line items and metadata of a selected bon."""

from typing import Any, Dict, Optional
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from i18n import is_rtl, tr
from ui.formatting import format_money
from ui.icons import get_duotone_icon
from ui.widgets.appliance_desks.bon_pdf_export import export_order_bon_to_pdf
from ._constants import BOND_TYPE_LABEL_KEYS, STATUS_LABEL_KEYS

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
