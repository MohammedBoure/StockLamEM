# -*- coding: utf-8 -*-
"""OrderArticlesDialog showing full bon line items and fulfillment source switching."""

from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFrame, QHBoxLayout, QHeaderView, QLabel,
    QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money
from ..order_desk_view import TABLE_STYLE
from ._constants import _call_pkg_print_bon_directly

class OrderArticlesDialog(QDialog):
    """Dialogue affichant les détails complets des articles et produits d'un bon de commande."""

    def __init__(
        self,
        order_data: Dict[str, Any],
        parent: Optional[QWidget] = None,
        lines: Optional[List[Dict[str, Any]]] = None,
    ):
        super().__init__(parent)
        self.order_data = order_data or {}
        self.lines = lines if lines is not None else (self.order_data.get("lines") or [])
        self.setMinimumSize(580, 380)
        self.resize(860, 500)
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _init_ui(self) -> None:
        self.setStyleSheet("""
            QDialog {
                background-color: #F8FAFC;
            }
            QLabel {
                color: #1E293B;
                font-family: 'Segoe UI', -apple-system, sans-serif;
            }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        # Header Info Card
        header_card = QFrame()
        header_card.setObjectName("OrderArticlesHeaderCard")
        header_card.setStyleSheet("""
            QFrame#OrderArticlesHeaderCard {
                background-color: #FFFFFF;
                border: 1px solid #DDE3EA;
                border-radius: 6px;
            }
            QLabel {
                border: none;
                background: transparent;
            }
        """)
        h_layout = QHBoxLayout(header_card)
        h_layout.setContentsMargins(16, 12, 16, 12)
        h_layout.setSpacing(16)

        # Left Column: Order No, Client, Date
        v_left = QVBoxLayout()
        v_left.setSpacing(4)
        self.lbl_order_no = QLabel()
        self.lbl_order_no.setStyleSheet("font-size: 15px;")
        v_left.addWidget(self.lbl_order_no)

        self.lbl_client = QLabel()
        self.lbl_client.setStyleSheet("font-size: 12px; color: #334155;")
        v_left.addWidget(self.lbl_client)

        date_val = str(self.order_data.get("Order_Date") or "")
        self.lbl_date = QLabel()
        self.lbl_date.setStyleSheet("font-size: 11px; color: #64748B;")
        self.lbl_date.setVisible(bool(date_val))
        v_left.addWidget(self.lbl_date)

        h_layout.addLayout(v_left, 1)

        # Right Column: Type Badge, Total TTC, Status
        v_right = QVBoxLayout()
        v_right.setSpacing(4)
        v_right.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        self.lbl_total = QLabel()
        self.lbl_total.setStyleSheet("font-size: 16px;")
        self.lbl_total.setAlignment(Qt.AlignRight)
        v_right.addWidget(self.lbl_total)

        self.lbl_type = QLabel()
        self.lbl_type.setStyleSheet("""
            background-color: #E6F4F1;
            color: #0E7471;
            border: 1px solid #99D1C9;
            border-radius: 4px;
            padding: 2px 10px;
            font-size: 11px;
            font-weight: 700;
        """)
        self.lbl_type.setAlignment(Qt.AlignCenter)
        v_right.addWidget(self.lbl_type, 0, Qt.AlignRight)

        h_layout.addLayout(v_right)
        layout.addWidget(header_card)

        # Products Table (with inline 3-source dropdown inside Caisse only)
        self.table = QTableWidget(0, 9)
        self.table.setStyleSheet(TABLE_STYLE)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.horizontalHeader().setFixedHeight(36)
        self.table.setShowGrid(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)

        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(8, QHeaderView.ResizeToContents)

        self._populate_lines()
        layout.addWidget(self.table, 1)

        # Bottom Bar
        b_row = QHBoxLayout()
        b_row.setSpacing(12)

        self.lbl_summary = QLabel()
        self.lbl_summary.setStyleSheet("font-size: 12px; color: #475569;")
        b_row.addWidget(self.lbl_summary)

        b_row.addStretch()

        self.btn_reprint_bon = QPushButton()
        self.btn_reprint_bon.setCursor(Qt.PointingHandCursor)
        self.btn_reprint_bon.setStyleSheet(
            "QPushButton { background:#1D4ED8; color:white; border:none; border-radius:6px; "
            "padding:7px 14px; font-weight:700; font-size:12px; } "
            "QPushButton:hover { background:#1E40AF; }"
        )
        self.btn_reprint_bon.clicked.connect(self._on_reprint_updated_bon)
        b_row.addWidget(self.btn_reprint_bon)

        self.btn_close = QPushButton()
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setFixedHeight(34)
        self.btn_close.setStyleSheet("""
            QPushButton {
                background-color: #0E7471;
                color: #FFFFFF;
                border: 1px solid #005A57;
                border-radius: 4px;
                padding: 0 20px;
                font-weight: 700;
                font-size: 12px;
            }
            QPushButton:hover { background-color: #005A57; }
        """)
        self.btn_close.clicked.connect(self.accept)
        b_row.addWidget(self.btn_close)

        layout.addLayout(b_row)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        order_no = self.order_data.get("Order_Number") or f"#{self.order_data.get('Order_ID', '')}"
        self.setWindowTitle(tr("desks.caisse.articles_dialog.window_title", order_no=order_no))
        self.lbl_order_no.setText(tr("desks.caisse.articles_dialog.lbl_bon_no", order_no=order_no))

        client_name = self.order_data.get("Client_Name") or tr("desks.caisse.articles_dialog.default_client")
        client_phone = self.order_data.get("Client_Phone") or self.order_data.get("Delivery_Phone") or ""
        phone_txt = tr("desks.caisse.articles_dialog.phone_sep", phone=client_phone) if client_phone else ""
        self.lbl_client.setText(tr("desks.caisse.articles_dialog.lbl_client", client=client_name, phone=phone_txt))

        date_val = str(self.order_data.get("Order_Date") or "")
        if date_val:
            self.lbl_date.setText(tr("desks.caisse.articles_dialog.lbl_date", date=date_val[:16]))

        tot_ttc = float(self.order_data.get("Total_Amount_TTC") or 0.0)
        self.lbl_total.setText(tr("desks.caisse.articles_dialog.lbl_total_ttc", amount=format_money(tot_ttc)))

        btype = self.order_data.get("Bond_Type") or "BON_C"
        self.lbl_type.setText(tr(f"desks.caisse.bond_types.{btype}", default=btype))

        self.table.setHorizontalHeaderLabels([
            tr("desks.caisse.articles_dialog.col_index"),
            tr("desks.caisse.articles_dialog.col_ref"),
            tr("desks.caisse.articles_dialog.col_designation"),
            tr("desks.caisse.articles_dialog.col_brand"),
            tr("desks.caisse.articles_dialog.col_color"),
            tr("desks.caisse.articles_dialog.col_qty"),
            tr("desks.caisse.articles_dialog.col_unit_price"),
            tr("desks.caisse.articles_dialog.col_total_ttc"),
            tr("desks.caisse.articles_dialog.col_source"),
        ])

        nb_lines = len(self.lines)
        total_units = sum(int(l.get("Quantity_Ordered") or 0) for l in self.lines)
        self.lbl_summary.setText(
            tr("desks.caisse.articles_dialog.lbl_summary", lines=nb_lines, units=total_units)
        )
        self.btn_reprint_bon.setText(tr("desks.caisse.articles_dialog.btn_reprint_updated"))
        _st_up = str(
            self.order_data.get("Status")
            or self.order_data.get("Order_Status")
            or self.order_data.get("status")
            or ""
        ).strip().upper()
        _is_pending_caisse = _st_up in ("CONFIRMED_PENDING_PAYMENT", "DRAFT", "PENDING_PAYMENT", "PENDING")
        self.btn_reprint_bon.setVisible(not _is_pending_caisse)
        self.btn_reprint_bon.setEnabled(not _is_pending_caisse)
        self.btn_close.setText(tr("desks.caisse.articles_dialog.btn_close"))

    def _populate_lines(self) -> None:
        self.table.setRowCount(0)
        for idx, line in enumerate(self.lines, start=1):
            row = self.table.rowCount()
            self.table.insertRow(row)

            # 0: #
            it_idx = QTableWidgetItem(str(idx))
            it_idx.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 0, it_idx)

            # 1: Code / Réf / Code-barres
            bc_val = str(line.get("Barcode") or "").strip()
            m_ref = str(line.get("Primary_Ref") or line.get("Manuf_Cat_No") or "").strip()
            if bc_val and m_ref and bc_val != m_ref:
                ref_val = f"{bc_val}  |  {m_ref}"
            else:
                ref_val = bc_val or m_ref or str(line.get("Product_ID") or "")
            it_ref = QTableWidgetItem(ref_val)
            it_ref.setTextAlignment(Qt.AlignCenter)
            it_ref.setFont(QFont("Consolas", 9, QFont.Bold))
            if bc_val or m_ref:
                it_ref.setToolTip(f"{bc_val or '—'}" + (f" | {m_ref}" if m_ref and m_ref != bc_val else ""))
            self.table.setItem(row, 1, it_ref)

            # 2: Désignation Produit
            p_name = str(
                line.get("Product_Name")
                or tr("desks.caisse.articles_dialog.default_product", id=line.get("Product_ID", ""))
            )
            it_name = QTableWidgetItem(p_name)
            it_name.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.table.setItem(row, 2, it_name)

            # 3: Marque
            it_brand = QTableWidgetItem(str(line.get("Brand_Mark") or "-"))
            it_brand.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 3, it_brand)

            # 4: Couleur
            it_col = QTableWidgetItem(str(line.get("Color_Finish") or line.get("Requested_Color") or "-"))
            it_col.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 4, it_col)

            # 5: Qté
            qty = int(line.get("Quantity_Ordered") or 0)
            it_qty = QTableWidgetItem(str(qty))
            it_qty.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 5, it_qty)

            # 6: Prix Unitaire TTC
            pu = float(line.get("Unit_Price_TTC") or 0.0)
            it_pu = QTableWidgetItem(f"{format_money(pu)} DA")
            it_pu.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(row, 6, it_pu)

            # 7: Total TTC
            ltot = float(line.get("Line_Total_TTC") or (pu * qty))
            it_tot = QTableWidgetItem(f"{format_money(ltot)} DA")
            it_tot.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(row, 7, it_tot)

            # 8: Inline Fulfillment Source selector (TAHER / BOUCHERGA / JIJEL KENIOUA)
            line_id = int(line.get("Line_ID") or 0)
            curr_src = str(line.get("Fulfillment_Source") or "TAHER").strip().upper()
            cmb_src = QComboBox()
            cmb_src.addItem(tr("desks.caisse.articles_dialog.src_taher"), "TAHER")
            cmb_src.addItem(tr("desks.caisse.articles_dialog.src_ets_kenioua"), "ETS_KENIOUA")
            cmb_src.addItem(tr("desks.caisse.articles_dialog.src_jijel_casino"), "JIJEL_CASINO")
            c_idx = cmb_src.findData(curr_src)
            cmb_src.setCurrentIndex(c_idx if c_idx >= 0 else 0)
            self._style_source_combo(cmb_src, curr_src)
            cmb_src.setEnabled(line_id > 0 and int(line.get("Quantity_Dispatched") or 0) == 0)
            cmb_src.currentIndexChanged.connect(
                lambda _i, lid=line_id, cb=cmb_src, ln=line: self._on_line_source_changed(lid, cb, ln)
            )
            self.table.setCellWidget(row, 8, cmb_src)

    @staticmethod
    def _style_source_combo(cb: QComboBox, src_code: str) -> None:
        if src_code == "JIJEL_CASINO":
            bg, fg, bd = "#FEF3C7", "#92400E", "#F59E0B"
        elif src_code == "ETS_KENIOUA":
            bg, fg, bd = "#DBEAFE", "#1E40AF", "#3B82F6"
        else:
            bg, fg, bd = "#CCFBF1", "#0F766E", "#14B8A6"
        cb.setStyleSheet(
            f"QComboBox {{ background:{bg}; color:{fg}; border:1px solid {bd}; "
            f"border-radius:4px; padding:2px 6px; font-weight:700; font-size:11px; }}"
        )

    def _on_line_source_changed(self, line_id: int, cb: QComboBox, line: Dict[str, Any]) -> None:
        new_src = str(cb.currentData() or "TAHER")
        try:
            from database.base.database import Database
            with Database().get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                cur.execute(
                    "SELECT Product_ID, Quantity_Ordered, COALESCE(Quantity_Dispatched, 0) AS disp, "
                    "COALESCE(Fulfillment_Source, 'TAHER') AS old_src "
                    "FROM Sales_Order_Lines_Theoretical WHERE Line_ID = %s FOR UPDATE",
                    (int(line_id),),
                )
                row = cur.fetchone()
                if not row:
                    return
                if int(row["disp"] or 0) > 0:
                    QMessageBox.warning(
                        self,
                        tr("desks.caisse.articles_dialog.src_change_title"),
                        tr("desks.caisse.articles_dialog.src_change_dispatched_err"),
                    )
                    return
                old_src = str(row["old_src"] or "TAHER").upper()
                cur.execute(
                    "UPDATE Sales_Order_Lines_Theoretical SET Fulfillment_Source = %s WHERE Line_ID = %s",
                    (new_src, int(line_id)),
                )
                # Release Taher theoretical reservation if switched away from TAHER
                if old_src == "TAHER" and new_src != "TAHER":
                    rem = max(0, int(row["Quantity_Ordered"] or 0) - int(row["disp"] or 0))
                    if rem > 0:
                        cur.execute(
                            "SELECT Batch_ID, COALESCE(Theoretical_Reserved_Qty, 0) AS rq "
                            "FROM Inventory_Batches WHERE Product_ID = %s AND COALESCE(Theoretical_Reserved_Qty, 0) > 0 "
                            "ORDER BY Batch_ID DESC FOR UPDATE",
                            (int(row["Product_ID"]),),
                        )
                        for b in cur.fetchall() or []:
                            rel = min(rem, int(b["rq"] or 0))
                            if rel > 0:
                                cur.execute(
                                    "UPDATE Inventory_Batches SET Theoretical_Reserved_Qty = GREATEST(0, COALESCE(Theoretical_Reserved_Qty, 0) - %s) WHERE Batch_ID = %s",
                                    (rel, int(b["Batch_ID"])),
                                )
                                rem -= rel
                                if rem <= 0:
                                    break
                conn.commit()
            line["Fulfillment_Source"] = new_src
            self._style_source_combo(cb, new_src)
            self.lbl_summary.setText(
                tr("desks.caisse.articles_dialog.src_updated_hint", source=cb.currentText())
            )
        except Exception as exc:
            QMessageBox.warning(self, tr("common.error"), str(exc))

    def _on_reprint_updated_bon(self) -> None:
        dm = getattr(self.parent(), "data_manager", None) if self.parent() is not None else None
        bon_copy = dict(self.order_data)
        bon_copy["lines"] = list(self.lines)
        bon_copy["items"] = list(self.lines)
        _call_pkg_print_bon_directly(dm, bon_copy, parent_widget=self)
