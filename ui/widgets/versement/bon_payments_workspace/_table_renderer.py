# -*- coding: utf-8 -*-
"""Table row rendering mixin for BonPaymentsWorkspaceWidget."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QSizePolicy, QTableWidgetItem, QWidget

from i18n import is_rtl, tr
from ui.formatting import format_money, format_money_ltr
from ui.icons import get_duotone_icon

from ._delegates import BON_TYPE_CODES


class _WorkspaceTableRendererMixin:
    """Populates bons table rows, badges, tooltips, and per-row action buttons."""

    def _populate_table(self) -> None:
        self.bons_table.setUpdatesEnabled(False)
        try:
            self._populate_table_body()
        finally:
            self.bons_table.setUpdatesEnabled(True)
        self._adjust_table_columns()

    def _populate_table_body(self) -> None:
        self.bons_table.setRowCount(0)
        has_rows = len(self._filtered_bons) > 0
        if hasattr(self, "bons_empty_state"):
            self.bons_table.setVisible(has_rows)
            self.bons_empty_state.setVisible(not has_rows)
        bold_font = QFont()
        bold_font.setBold(True)

        for row_idx, bon in enumerate(self._filtered_bons):
            self.bons_table.insertRow(row_idx)
            self.bons_table.setRowHeight(row_idx, 50)

            ord_num = str(bon.get("Order_Number") or f"#{bon.get('Order_ID', '')}")
            date_str = str(bon.get("Order_Date") or "")[:10]
            client_name = str(bon.get("Client_Name") or tr("versement.workspace.client_walkin"))
            phone = str(bon.get("Client_Phone") or "").strip()
            client_display = f"{client_name} ({phone})" if phone else client_name
            inv_raw = bon.get("Invoice_No")
            inv_no = str(inv_raw) if inv_raw else tr("versement.workspace.invoice_pending")

            total_ttc = float(bon.get("Total_Amount_TTC") or 0.0)
            total_paid = float(bon.get("Total_Paid") or 0.0)
            remaining = max(0.0, float(bon.get("Remaining_Amount") if bon.get("Remaining_Amount") is not None else max(0.0, total_ttc - total_paid)))
            surplus = max(0.0, float(bon.get("Surplus_Amount") if bon.get("Surplus_Amount") is not None else max(0.0, total_paid - total_ttc)))
            pay_count = int(bon.get("Payments_Count") or 0)

            if str(bon.get("Payment_State") or "").upper() == "CANCELLED" or str(bon.get("Status") or "").upper() == "CANCELLED":
                status_code = "CANCELLED"
                status_text = tr("versement.workspace.status_cancelled")
            elif surplus > 0.01:
                status_code = "SURPLUS"
                status_text = tr("desks.caisse.unified.badge_surplus_short")
            elif remaining <= 0.01:
                status_code = "PAID"
                if self.bond_type == "BON_VERSEMENT" and total_ttc > 0.0:
                    status_text = tr("versement.workspace.status_paid_pc")
                else:
                    status_text = tr("versement.workspace.status_paid")
            elif total_paid > 0.01:
                status_code = "PARTIAL"
                status_text = tr("versement.workspace.status_partial")
            else:
                status_code = "UNPAID"
                status_text = tr("versement.workspace.status_unpaid")

            it_num = QTableWidgetItem(ord_num)
            it_num.setTextAlignment(Qt.AlignCenter)
            it_num.setData(Qt.UserRole + 2, status_code)

            it_date = QTableWidgetItem(date_str)
            it_date.setTextAlignment(Qt.AlignCenter)
            it_date.setForeground(QColor("#475569"))

            it_client = QTableWidgetItem(client_display)
            it_client.setFont(bold_font)
            it_client.setToolTip(client_display)
            it_client.setTextAlignment((Qt.AlignRight if is_rtl() else Qt.AlignLeft) | Qt.AlignVCenter)

            if self.bond_type == "ALL":
                sk = str(bon.get("Stock_State") or "PENDING").upper()
                sk_lbl = (
                    tr("desks.caisse.unified.stock_dispatched")
                    if sk == "DISPATCHED"
                    else (tr("desks.caisse.unified.stock_partial_short") if sk == "PARTIAL" else tr("desks.caisse.unified.stock_pending"))
                )
                t_name = str(bon.get("Transporter_Name") or "").strip()
                col3_disp = f"{sk_lbl} • {t_name}" if t_name else sk_lbl
                it_inv = QTableWidgetItem(col3_disp)
                it_inv.setTextAlignment(Qt.AlignCenter)
                it_inv.setData(Qt.UserRole, sk)
                it_inv.setData(Qt.UserRole + 1, sk_lbl)
                it_inv.setData(Qt.UserRole + 2, t_name)
                if t_name:
                    it_inv.setToolTip(f"{sk_lbl} — {t_name}")
            elif self.bond_type == "BON_LIVRAISON":
                t_name = str(bon.get("Transporter_Name") or "").strip()
                t_phone = str(bon.get("Transporter_Phone") or "").strip()
                d_mode = str(bon.get("Delivery_Mode") or "").upper()
                d_addr = str(bon.get("Delivery_Address") or "").strip()
                d_phone = str(bon.get("Delivery_Phone") or "").strip()
                d_sched = str(bon.get("Delivery_Schedule_Type") or "").upper()
                d_req = str(bon.get("Delivery_Requested_At") or "").strip()[:16]
                d_notes = str(bon.get("Delivery_Notes") or "").strip()
                if t_name:
                    col3_disp = f"{t_name} ({t_phone})" if t_phone else t_name
                    col3_color = "#0E7471"
                elif d_mode == "WITH_DELIVERY":
                    sched_lbl = (
                        "Sur appel client"
                        if d_sched == "ON_CALL"
                        else ("Appel magasin" if d_sched == "ON_STORE_CALL" else d_req)
                    )
                    extra = " • ".join(p for p in (d_addr, sched_lbl, d_phone) if p)
                    col3_disp = extra or tr("desks.dispatch.transporter_unassigned")
                    col3_color = "#0E7471" if extra else "#94A3B8"
                else:
                    col3_disp = tr("desks.dispatch.sans_livraison")
                    col3_color = "#64748B"
                it_inv = QTableWidgetItem(col3_disp)
                it_inv.setTextAlignment(Qt.AlignCenter)
                it_inv.setForeground(QColor(col3_color))
                sched_tip_lbl = (
                    "Sur appel client"
                    if d_sched == "ON_CALL"
                    else ("Appel magasin" if d_sched == "ON_STORE_CALL" else d_req)
                )
                tip_lines = [p for p in (
                    f"Transporteur: {t_name} ({t_phone})" if t_name else "",
                    f"Adresse: {d_addr}" if d_addr else "",
                    f"Tél: {d_phone}" if d_phone else "",
                    f"Horaire: {sched_tip_lbl}" if sched_tip_lbl else "",
                    f"Notes: {d_notes}" if d_notes else "",
                ) if p]
                if tip_lines:
                    it_inv.setToolTip("\n".join(tip_lines))
                if t_name:
                    f_tr = QFont()
                    f_tr.setBold(True)
                    it_inv.setFont(f_tr)
            else:
                it_inv = QTableWidgetItem(inv_no)
                it_inv.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                if not inv_raw:
                    it_inv.setForeground(QColor("#64748B"))

            it_tot = QTableWidgetItem(format_money_ltr(total_ttc, currency="DA"))
            it_tot.setTextAlignment((Qt.AlignLeft if is_rtl() else Qt.AlignRight) | Qt.AlignVCenter)
            it_tot.setFont(bold_font)

            it_paid = QTableWidgetItem(format_money_ltr(total_paid, currency="DA"))
            it_paid.setTextAlignment((Qt.AlignLeft if is_rtl() else Qt.AlignRight) | Qt.AlignVCenter)
            it_paid.setFont(bold_font)
            it_paid.setForeground(QColor("#0E7471"))

            if surplus > 0.01:
                it_rem = QTableWidgetItem(f"+{format_money_ltr(surplus, currency='DA')}")
                it_rem.setForeground(QColor("#1D4ED8"))
            else:
                it_rem = QTableWidgetItem(format_money_ltr(remaining, currency="DA"))
                it_rem.setForeground(QColor("#D97706") if remaining > 0.01 else QColor("#16A34A"))
            it_rem.setTextAlignment((Qt.AlignLeft if is_rtl() else Qt.AlignRight) | Qt.AlignVCenter)
            it_rem.setFont(bold_font)

            it_status = QTableWidgetItem(status_text)
            it_status.setData(Qt.UserRole, status_code)
            it_status.setTextAlignment(Qt.AlignCenter)

            it_count = QTableWidgetItem(f"{pay_count}")
            it_count.setTextAlignment(Qt.AlignCenter)

            b_type_val = str(bon.get("Bond_Type") or self.bond_type or "BON_C").upper()
            it_type = QTableWidgetItem(BON_TYPE_CODES.get(b_type_val, b_type_val))
            it_type.setData(Qt.UserRole, b_type_val)
            it_type.setTextAlignment(Qt.AlignCenter)
            it_type.setToolTip(tr(f"desks.caisse.bond_types.{b_type_val}", default=b_type_val))

            self.bons_table.setItem(row_idx, 0, it_num)
            self.bons_table.setItem(row_idx, 1, it_type)
            self.bons_table.setItem(row_idx, 2, it_date)
            self.bons_table.setItem(row_idx, 3, it_client)
            self.bons_table.setItem(row_idx, 4, it_inv)
            self.bons_table.setItem(row_idx, 5, it_tot)
            self.bons_table.setItem(row_idx, 6, it_paid)
            self.bons_table.setItem(row_idx, 7, it_rem)
            self.bons_table.setItem(row_idx, 8, it_status)
            self.bons_table.setItem(row_idx, 9, it_count)

            # Rich tooltip exposes full details even when secondary columns hide on small screens
            row_tooltip = tr(
                "versement.workspace.row_tooltip",
                ord_num=ord_num,
                date=date_str,
                client=client_display,
                invoice=inv_no,
                count=pay_count,
                total=format_money(total_ttc),
                paid=format_money(total_paid),
                rem=format_money(remaining),
            )
            for item in (it_num, it_date, it_client, it_inv, it_tot, it_paid, it_rem, it_status, it_count):
                item.setToolTip(row_tooltip)

            # Direct per-row action buttons: '+ <Versement>' and 'Modifier'
            if not self.read_only:
                action_cell = QWidget()
                action_cell.setStyleSheet("background: transparent;")
                a_lay = QHBoxLayout(action_cell)
                a_lay.setContentsMargins(4, 4, 4, 4)
                a_lay.setSpacing(6)
                a_lay.setAlignment(Qt.AlignVCenter)

                add_btn_lbl = tr(self._add_button_key) if self._add_button_key else self._add_button_text
                btn_add = QPushButton(tr("versement.workspace.btn_row_add_fmt", label=add_btn_lbl))
                btn_add.setObjectName("btn_row_add")
                btn_add.setFixedHeight(28)
                btn_add.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                btn_add.setCursor(Qt.PointingHandCursor)
                btn_add.setIcon(get_duotone_icon("payment_white", 16))
                btn_add.setIconSize(QSize(14, 14))
                btn_add.setEnabled(remaining > 0.01)
                if remaining > 0.01:
                    btn_add.setToolTip(tr("versement.workspace.btn_row_add_tip_open"))
                elif total_ttc > 0.0:
                    btn_add.setToolTip(tr("versement.workspace.btn_row_add_tip_paid"))
                else:
                    btn_add.setToolTip(tr("versement.workspace.btn_row_add_tip_zero"))
                btn_add.setStyleSheet(
                    """
                    QPushButton#btn_row_add {
                        background-color: #0E7471;
                        border: 1px solid #0E7471;
                        border-radius: 5px;
                        color: #FFFFFF;
                        font-size: 11px;
                        font-weight: 700;
                        padding: 0px 10px;
                        min-height: 26px;
                        max-height: 26px;
                    }
                    QPushButton#btn_row_add:hover:enabled { background-color: #0A5C59; border-color: #0A5C59; }
                    QPushButton#btn_row_add:disabled {
                        background-color: #F1F5F9;
                        color: #475569;
                        border: 1px solid #CBD5E1;
                    }
                    """
                )
                btn_add.clicked.connect(lambda _=False, b=bon: self.open_add_payment_for_bon(b))

                btn_edit = QPushButton(tr("versement.workspace.btn_row_edit"))
                btn_edit.setObjectName("btn_row_edit")
                btn_edit.setFixedHeight(28)
                btn_edit.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
                btn_edit.setCursor(Qt.PointingHandCursor)
                btn_edit.setIcon(get_duotone_icon("edit", 14))
                btn_edit.setIconSize(QSize(14, 14))
                btn_edit.setToolTip(tr("versement.workspace.btn_row_edit_tip"))
                btn_edit.setStyleSheet(
                    """
                    QPushButton#btn_row_edit {
                        background-color: #FFFFFF;
                        border: 1px solid #CBD5E1;
                        border-radius: 5px;
                        color: #334155;
                        font-size: 11px;
                        font-weight: 600;
                        padding: 0px 10px;
                        min-height: 26px;
                        max-height: 26px;
                    }
                    QPushButton#btn_row_edit:hover {
                        border-color: #94A3B8;
                        color: #0F172A;
                        background-color: #F8FAFC;
                    }
                    """
                )
                btn_edit.clicked.connect(lambda _=False, b=bon: self.open_manage_payments_for_bon(b))

                btn_edit_products = QPushButton(tr("versement.workspace.btn_row_products"))
                btn_edit_products.setObjectName("btn_row_edit_products")
                btn_edit_products.setIcon(get_duotone_icon("box_product", 14))
                btn_edit_products.setIconSize(QSize(14, 14))
                btn_edit_products.setFixedHeight(28)
                btn_edit_products.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
                btn_edit_products.setCursor(Qt.PointingHandCursor)
                btn_edit_products.setToolTip(tr("versement.workspace.btn_row_products_tip"))
                btn_edit_products.setStyleSheet(
                    """
                    QPushButton#btn_row_edit_products {
                        background-color: #FFFFFF;
                        border: 1px solid #0E7471;
                        border-radius: 5px;
                        color: #0E7471;
                        font-size: 11px;
                        font-weight: 700;
                        padding: 0px 8px;
                        min-height: 26px;
                        max-height: 26px;
                    }
                    QPushButton#btn_row_edit_products:hover {
                        background-color: #CCFBF1;
                    }
                    """
                )
                btn_edit_products.clicked.connect(lambda _=False, b=bon: self.open_edit_products_for_bon(b))

                if self.bond_type == "BON_VERSEMENT" and total_ttc > 0.0 and remaining <= 0.01:
                    btn_pc_pdf = QPushButton(tr("versement.workspace.btn_row_pc_pdf"))
                    btn_pc_pdf.setObjectName("btn_row_pc_pdf")
                    btn_pc_pdf.setFixedHeight(28)
                    btn_pc_pdf.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                    btn_pc_pdf.setCursor(Qt.PointingHandCursor)
                    btn_pc_pdf.setIcon(get_duotone_icon("print_white", 14))
                    btn_pc_pdf.setIconSize(QSize(14, 14))
                    btn_pc_pdf.setToolTip(tr("versement.workspace.btn_row_pc_pdf_tip"))
                    btn_pc_pdf.setStyleSheet(
                        """
                        QPushButton#btn_row_pc_pdf {
                            background-color: #15803D;
                            border: 1px solid #15803D;
                            border-radius: 5px;
                            color: #FFFFFF;
                            font-size: 11px;
                            font-weight: 700;
                            padding: 0px 10px;
                            min-height: 26px;
                            max-height: 26px;
                        }
                        QPushButton#btn_row_pc_pdf:hover { background-color: #166534; border-color: #166534; }
                        """
                    )
                    btn_pc_pdf.clicked.connect(lambda _=False, b=bon: self.export_pc_pdf_for_bon(b))
                    a_lay.addWidget(btn_pc_pdf)
                else:
                    a_lay.addWidget(btn_add)
                a_lay.addWidget(btn_edit)
                a_lay.addWidget(btn_edit_products)
                self.bons_table.setCellWidget(row_idx, 10, action_cell)

        if self.read_only:
            self.bons_table.setColumnHidden(10, True)
