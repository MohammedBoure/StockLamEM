# -*- coding: utf-8 -*-
"""Modal dialog for listing, editing, and deleting payments on a Bon."""

from decimal import Decimal
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QDate, QSize, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractSpinBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money_ltr
from ui.icons import get_duotone_icon
from ui.theme_tokens import fit_dialog_to_screen
from ui.widgets.flow_layout import FlowLayout
from ui.widgets.payment_account_selector import (
    fetch_treasury_accounts,
    format_account_label,
    resolve_account_display_name,
)
from ._add_dialog import BonPaymentAddDialog
from ._common import PAYMENT_METHODS, _resolve_bonds_manager


class BonPaymentsManageDialog(QDialog):
    """
    Modal dialog displaying all payments for a single Bon with direct inline editing,
    deletion of installment payments, and one-click addition of a new payment.
    """

    def __init__(
        self,
        data_manager: Any,
        order_id: int,
        current_user: Optional[Dict[str, Any]] = None,
        dialog_title: Optional[str] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self._bonds_mgr = _resolve_bonds_manager(data_manager)
        self.order_id = int(order_id)
        self.current_user = current_user or {}
        self.has_changes = False
        self._bon_summary: Dict[str, Any] = {}
        self._payments: List[Dict[str, Any]] = []
        self._editing_entry: Optional[Dict[str, Any]] = None
        self._custom_dialog_title = dialog_title

        self.setModal(True)
        self.resize(800, 540)
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.refresh_data()
        fit_dialog_to_screen(self, center=True)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        fit_dialog_to_screen(self, center=True)

    def _init_ui(self) -> None:
        self.setObjectName("BonPaymentsManageDialog")
        self.setStyleSheet(
            """
            QDialog#BonPaymentsManageDialog {
                background-color: #FFFFFF;
                color: #0F172A;
            }
            QLabel {
                border: none;
                background: transparent;
                color: #334155;
            }
            QFrame#ManageSummaryCard, QFrame#InlineEditCard {
                background-color: #F8FAFC;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
            QDialog#BonPaymentsManageDialog QDoubleSpinBox,
            QDialog#BonPaymentsManageDialog QComboBox,
            QDialog#BonPaymentsManageDialog QDateEdit,
            QDialog#BonPaymentsManageDialog QLineEdit {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 4px 10px;
                min-height: 26px;
                max-height: 36px;
                color: #0F172A;
                font-size: 12px;
                font-weight: 600;
            }
            QDialog#BonPaymentsManageDialog QDoubleSpinBox:focus,
            QDialog#BonPaymentsManageDialog QComboBox:focus,
            QDialog#BonPaymentsManageDialog QDateEdit:focus,
            QDialog#BonPaymentsManageDialog QLineEdit:focus {
                border: 1.5px solid #0E7471;
            }
            QTableWidget#BonPaymentsTable {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
                gridline-color: #F1F5F9;
                alternate-background-color: #F8FAFC;
                selection-background-color: #E6F4F1;
                selection-color: #0F172A;
            }
            QTableWidget#BonPaymentsTable QHeaderView::section {
                background-color: #F8FAFC;
                color: #0F172A;
                font-weight: 700;
                font-size: 12px;
                padding: 6px 8px;
                border: none;
                border-bottom: 2px solid #0E7471;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        # Header + Direct Add Button
        top_row = QHBoxLayout()
        top_row.setSpacing(10)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(get_duotone_icon("kpi_wallet", 24).pixmap(24, 24))
        top_row.addWidget(icon_lbl)

        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        self.lbl_title = QLabel("Bon")
        self.lbl_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #0F172A;")
        self.lbl_sub = QLabel("")
        self.lbl_sub.setStyleSheet("font-size: 12px; color: #64748B;")
        info_col.addWidget(self.lbl_title)
        info_col.addWidget(self.lbl_sub)
        top_row.addLayout(info_col, 1)

        self.btn_add_payment = QPushButton("Ajouter Versement")
        self.btn_add_payment.setFixedHeight(36)
        self.btn_add_payment.setCursor(Qt.PointingHandCursor)
        self.btn_add_payment.setIcon(get_duotone_icon("payment_white", 16))
        self.btn_add_payment.setIconSize(QSize(16, 16))
        self.btn_add_payment.setStyleSheet(
            """
            QPushButton {
                background-color: #0E7471;
                border: none;
                border-radius: 6px;
                color: #FFFFFF;
                font-size: 12px;
                font-weight: 700;
                padding: 0 14px;
            }
            QPushButton:hover { background-color: #0A5C59; }
            QPushButton:disabled { background-color: #F1F5F9; color: #475569; border: 1px solid #CBD5E1; }
            """
        )
        self.btn_add_payment.clicked.connect(self._open_add_dialog)
        top_row.addWidget(self.btn_add_payment)
        root.addLayout(top_row)

        # Summary card (wrapping FlowLayout keeps metrics unclipped on narrow screens)
        summary_card = QFrame()
        summary_card.setObjectName("ManageSummaryCard")
        s_outer = QVBoxLayout(summary_card)
        s_outer.setContentsMargins(14, 10, 14, 10)
        s_lay = FlowLayout(margin=0, h_spacing=18, v_spacing=6)

        self.lbl_sum_total = QLabel("Total : 0.00 DA")
        self.lbl_sum_total.setStyleSheet("font-size: 13px; font-weight: 700; color: #0F172A;")
        self.lbl_sum_paid = QLabel("Payé : 0.00 DA")
        self.lbl_sum_paid.setStyleSheet("font-size: 13px; font-weight: 700; color: #0E7471;")
        self.lbl_sum_rem = QLabel("Reste : 0.00 DA")
        self.lbl_sum_rem.setStyleSheet("font-size: 13px; font-weight: 700; color: #D97706;")

        s_lay.addWidget(self.lbl_sum_total)
        s_lay.addWidget(self.lbl_sum_paid)
        s_lay.addWidget(self.lbl_sum_rem)
        s_outer.addLayout(s_lay)
        root.addWidget(summary_card)

        # Video 10: Immutable Financial History Banner (no inline edit/delete)
        self.immutable_notice_banner = QFrame()
        self.immutable_notice_banner.setObjectName("ImmutablePaymentsNotice")
        self.immutable_notice_banner.setStyleSheet(
            "QFrame#ImmutablePaymentsNotice { background-color: #EFF6FF; border: 1px solid #BFDBFE; border-radius: 6px; }"
            "QLabel { border: none; background: transparent; color: #1E40AF; font-size: 11.5px; font-weight: 600; }"
        )
        im_lay = QHBoxLayout(self.immutable_notice_banner)
        im_lay.setContentsMargins(10, 6, 10, 6)
        self.lbl_immutable_notice = QLabel(tr("versement.manage_dialog.immutable_notice"))
        self.lbl_immutable_notice.setWordWrap(True)
        im_lay.addWidget(self.lbl_immutable_notice, 1)
        root.addWidget(self.immutable_notice_banner)

        # Payments Table
        self.table = QTableWidget(0, 6)
        self.table.setObjectName("BonPaymentsTable")
        self.table.setHorizontalHeaderLabels(["Date", "Source", "Mode", "Montant", "Notes", "Actions"])
        self.table.setStyleSheet(
            """
            QTableWidget#BonPaymentsTable::item {
                padding: 4px 8px;
                border-bottom: 1px solid #F1F5F9;
            }
            """
        )
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(48)
        self.table.horizontalHeader().setFixedHeight(38)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)

        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.Stretch)
        hdr.setSectionResizeMode(5, QHeaderView.Fixed)
        self.table.setColumnWidth(5, 110)
        self.table.setColumnHidden(5, True)
        root.addWidget(self.table, 1)

        # Inline Quick Edit Card (hidden until user clicks Modifier on a row)
        self.edit_card = QFrame()
        self.edit_card.setObjectName("InlineEditCard")
        self.edit_card.setVisible(False)
        e_lay = QVBoxLayout(self.edit_card)
        e_lay.setContentsMargins(12, 10, 12, 10)
        e_lay.setSpacing(8)

        self.lbl_edit_title = QLabel("Modifier le paiement sélectionné")
        self.lbl_edit_title.setStyleSheet("font-size: 12px; font-weight: 700; color: #0E7471;")
        e_lay.addWidget(self.lbl_edit_title)

        fields_row = FlowLayout(margin=0, h_spacing=8, v_spacing=8)

        self.edit_amount = QDoubleSpinBox()
        self.edit_amount.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.edit_amount.setRange(0.01, 999999999.99)
        self.edit_amount.setDecimals(2)
        self.edit_amount.setSuffix(" DA")
        self.edit_amount.setFixedHeight(36)
        self.edit_amount.setMinimumWidth(140)

        self.edit_method = QComboBox()
        self._populate_edit_methods()
        self.edit_method.setFixedHeight(36)
        self.edit_method.setMinimumWidth(145)

        self.edit_date = QDateEdit()
        self.edit_date.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.edit_date.setCalendarPopup(True)
        self.edit_date.setDisplayFormat("yyyy-MM-dd")
        self.edit_date.setFixedHeight(36)
        self.edit_date.setMinimumWidth(125)

        self.edit_notes = QLineEdit()
        self.edit_notes.setFixedHeight(36)
        self.edit_notes.setMinimumWidth(180)
        self.edit_notes.setPlaceholderText("Notes...")

        self.btn_save_edit = QPushButton("Enregistrer")
        self.btn_save_edit.setFixedHeight(36)
        self.btn_save_edit.setCursor(Qt.PointingHandCursor)
        self.btn_save_edit.setStyleSheet(
            """
            QPushButton {
                background-color: #0E7471;
                border: none;
                border-radius: 6px;
                color: #FFFFFF;
                font-size: 12px;
                font-weight: 700;
                padding: 0 14px;
            }
            QPushButton:hover { background-color: #0A5C59; }
            """
        )
        self.btn_save_edit.clicked.connect(self._save_inline_edit)

        self.btn_cancel_edit = QPushButton("Annuler")
        self.btn_cancel_edit.setFixedHeight(36)
        self.btn_cancel_edit.setCursor(Qt.PointingHandCursor)
        self.btn_cancel_edit.setStyleSheet(
            """
            QPushButton {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                color: #334155;
                font-size: 12px;
                font-weight: 600;
                padding: 0 12px;
            }
            QPushButton:hover { background-color: #F8FAFC; }
            """
        )
        self.btn_cancel_edit.clicked.connect(self._hide_inline_edit)

        fields_row.addWidget(self.edit_amount)
        fields_row.addWidget(self.edit_method)
        fields_row.addWidget(self.edit_date)
        fields_row.addWidget(self.edit_notes)
        fields_row.addWidget(self.btn_save_edit)
        fields_row.addWidget(self.btn_cancel_edit)
        e_lay.addLayout(fields_row)
        root.addWidget(self.edit_card)

        # Footer
        footer = QHBoxLayout()
        self.lbl_count = QLabel("0 versement(s)")
        self.lbl_count.setStyleSheet("font-size: 12px; color: #64748B;")
        footer.addWidget(self.lbl_count)
        footer.addStretch()

        self.btn_close = QPushButton("Fermer")
        self.btn_close.setFixedHeight(36)
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setStyleSheet(
            """
            QPushButton {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                color: #334155;
                font-size: 12px;
                font-weight: 600;
                padding: 0 18px;
            }
            QPushButton:hover { background-color: #F8FAFC; }
            """
        )
        self.btn_close.clicked.connect(self.accept)
        footer.addWidget(self.btn_close)
        root.addLayout(footer)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(self._custom_dialog_title or tr("versement.manage_dialog.default_title"))
        self.btn_add_payment.setText(tr("versement.manage_dialog.btn_add_payment"))
        if hasattr(self, "lbl_immutable_notice"):
            self.lbl_immutable_notice.setText(tr("versement.manage_dialog.immutable_notice"))
        self.table.setHorizontalHeaderLabels([
            tr("versement.manage_dialog.col_date"),
            tr("versement.manage_dialog.col_source"),
            tr("versement.manage_dialog.col_mode"),
            tr("versement.manage_dialog.col_amount"),
            tr("versement.manage_dialog.col_notes"),
            tr("versement.manage_dialog.col_actions"),
        ])
        self.lbl_edit_title.setText(tr("versement.manage_dialog.lbl_edit_title"))
        self._populate_edit_methods()
        self.edit_notes.setPlaceholderText(tr("versement.manage_dialog.edit_notes_placeholder"))
        self.btn_save_edit.setText(tr("versement.manage_dialog.btn_save_edit"))
        self.btn_cancel_edit.setText(tr("versement.manage_dialog.btn_cancel_edit"))
        self.btn_close.setText(tr("versement.manage_dialog.btn_close"))
        if self._bon_summary:
            self._render_summary_and_table()

    def _populate_edit_methods(self) -> None:
        if not hasattr(self, "edit_method"):
            return
        cur_val = self.edit_method.currentData()
        self.edit_method.clear()
        accounts = fetch_treasury_accounts(self.data_manager, active_only=True)
        defaults_tr = {c: tr(f"versement.add_dialog.method_{c}") for c, _, _ in PAYMENT_METHODS}
        for acc in accounts:
            acode = str(acc.get("Account_Code") or "Cash")
            aname = str(acc.get("Account_Name") or acode)
            disp = defaults_tr[acode] if acode in defaults_tr and aname == acode else format_account_label(acc, show_number=False)
            self.edit_method.addItem(disp, acode)
        if cur_val:
            idx = self.edit_method.findData(str(cur_val))
            if idx >= 0:
                self.edit_method.setCurrentIndex(idx)

    def refresh_data(self) -> None:
        if self._bonds_mgr is None:
            return
        self._populate_edit_methods()
        data = self._bonds_mgr.get_bon_payments(self.order_id)
        if not isinstance(data, dict):
            return

        self._bon_summary = dict(data.get("bon") or {})
        self._payments = list(data.get("payments") or [])
        self._render_summary_and_table()

    def _render_summary_and_table(self) -> None:
        ord_num = str(self._bon_summary.get("Order_Number") or f"Bon #{self.order_id}")
        client_name = str(self._bon_summary.get("Client_Name") or "Client")
        inv_no = str(self._bon_summary.get("Invoice_No") or tr("versement.manage_dialog.unbilled"))
        self.lbl_title.setText(f"{ord_num} — {client_name}")
        self.lbl_sub.setText(tr("versement.manage_dialog.lbl_sub_invoice", invoice=inv_no))

        total_ttc = float(self._bon_summary.get("Total_Amount_TTC") or 0.0)
        total_paid = float(self._bon_summary.get("Total_Paid") or 0.0)
        remaining = float(self._bon_summary.get("Remaining_Amount") or 0.0)

        self.lbl_sum_total.setText(tr("versement.manage_dialog.lbl_total_fmt", amount=format_money_ltr(total_ttc)))
        self.lbl_sum_paid.setText(tr("versement.manage_dialog.lbl_paid_fmt", amount=format_money_ltr(total_paid)))
        rem_color = "#D97706" if remaining > 0.01 else "#16A34A"
        self.lbl_sum_rem.setText(tr("versement.manage_dialog.lbl_rem_fmt", amount=format_money_ltr(remaining)))
        self.lbl_sum_rem.setStyleSheet(f"font-size: 13px; font-weight: 700; color: {rem_color};")

        self.btn_add_payment.setEnabled(remaining > 0.01)
        self.btn_add_payment.setToolTip(
            tr("versement.manage_dialog.add_tip_open")
            if remaining > 0.01
            else tr("versement.manage_dialog.add_tip_closed")
        )
        self.lbl_count.setText(tr("versement.manage_dialog.lbl_count_fmt", count=len(self._payments)))

        self._populate_table()

    def _populate_table(self) -> None:
        self.table.setRowCount(0)
        for row_idx, entry in enumerate(self._payments):
            self.table.insertRow(row_idx)
            self.table.setRowHeight(row_idx, 48)

            src_map = {
                "INVOICE_INITIAL": tr("versement.manage_dialog.src_INVOICE_INITIAL"),
                "INVOICE_WALLET": tr("versement.manage_dialog.src_INVOICE_WALLET"),
                "CLIENT_PAYMENT": tr("versement.manage_dialog.src_CLIENT_PAYMENT"),
            }
            etype = str(entry.get("entry_type") or "")

            it_date = QTableWidgetItem(str(entry.get("payment_date") or ""))
            it_src = QTableWidgetItem(src_map.get(etype, etype))
            pm_code = str(entry.get("payment_method") or "Cash")
            defaults_tr = {c: tr(f"versement.add_dialog.method_{c}") for c, _, _ in PAYMENT_METHODS}
            accounts = fetch_treasury_accounts(self.data_manager, active_only=False)
            pm_disp = resolve_account_display_name(accounts, pm_code, translated_defaults=defaults_tr)
            it_mode = QTableWidgetItem(pm_disp)

            it_amt = QTableWidgetItem(format_money_ltr(float(entry.get("amount") or 0.0)))
            it_amt.setTextAlignment((Qt.AlignLeft if is_rtl() else Qt.AlignRight) | Qt.AlignVCenter)
            f_bold = QFont()
            f_bold.setBold(True)
            it_amt.setFont(f_bold)
            it_amt.setForeground(QColor("#0E7471"))

            it_notes = QTableWidgetItem(str(entry.get("notes") or ""))

            self.table.setItem(row_idx, 0, it_date)
            self.table.setItem(row_idx, 1, it_src)
            self.table.setItem(row_idx, 2, it_mode)
            self.table.setItem(row_idx, 3, it_amt)
            self.table.setItem(row_idx, 4, it_notes)

            action_cell = QWidget()
            action_cell.setStyleSheet("background: transparent;")
            a_lay = QHBoxLayout(action_cell)
            a_lay.setContentsMargins(6, 4, 6, 4)
            a_lay.setSpacing(6)
            a_lay.setAlignment(Qt.AlignCenter)

            if entry.get("editable"):
                btn_ed = QPushButton()
                btn_ed.setIcon(get_duotone_icon("edit", 14))
                btn_ed.setIconSize(QSize(14, 14))
                btn_ed.setFixedSize(28, 28)
                btn_ed.setCursor(Qt.PointingHandCursor)
                btn_ed.setToolTip(tr("versement.workspace.btn_row_edit"))
                btn_ed.setStyleSheet(
                    "QPushButton { background:#EFF6FF; border:1px solid #BFDBFE; border-radius:5px; }"
                    "QPushButton:hover { background:#DBEAFE; }"
                )
                btn_ed.clicked.connect(lambda _=False, e=entry: self._start_inline_edit(e))
                a_lay.addWidget(btn_ed)

            if entry.get("deletable") and entry.get("payment_id"):
                btn_rm = QPushButton()
                btn_rm.setIcon(get_duotone_icon("trash", 14))
                btn_rm.setIconSize(QSize(14, 14))
                btn_rm.setFixedSize(28, 28)
                btn_rm.setCursor(Qt.PointingHandCursor)
                btn_rm.setToolTip(tr("common.delete"))
                btn_rm.setStyleSheet(
                    "QPushButton { background:#FEF2F2; border:1px solid #FECACA; border-radius:5px; }"
                    "QPushButton:hover { background:#FEE2E2; }"
                )
                btn_rm.clicked.connect(lambda _=False, pid=int(entry["payment_id"]): self._delete_payment(pid))
                a_lay.addWidget(btn_rm)

            if not entry.get("editable") and not entry.get("deletable"):
                lbl_locked = QLabel("—")
                lbl_locked.setStyleSheet("font-size: 11px; font-weight: 700; color: #94A3B8;")
                a_lay.addWidget(lbl_locked)

            self.table.setCellWidget(row_idx, 5, action_cell)

    def _on_row_double_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._payments) and self._payments[row].get("editable"):
            self._start_inline_edit(self._payments[row])

    def _start_inline_edit(self, entry: Dict[str, Any]) -> None:
        self._editing_entry = dict(entry)
        self.edit_amount.setValue(float(entry.get("amount") or 0.0))

        method = str(entry.get("payment_method") or "Cash")
        idx = self.edit_method.findData(method)
        if idx < 0:
            idx = self.edit_method.findText(method)
        self.edit_method.setCurrentIndex(idx if idx >= 0 else 0)

        date_str = str(entry.get("payment_date") or "")[:10]
        qd = QDate.fromString(date_str, "yyyy-MM-dd")
        self.edit_date.setDate(qd if qd.isValid() else QDate.currentDate())
        self.edit_notes.setText(str(entry.get("notes") or ""))
        self.edit_card.setVisible(True)
        self.edit_amount.setFocus()

    def _hide_inline_edit(self) -> None:
        self._editing_entry = None
        self.edit_card.setVisible(False)

    def _save_inline_edit(self) -> None:
        if not self._editing_entry or self._bonds_mgr is None:
            return
        new_amt = Decimal(str(self.edit_amount.value())).quantize(Decimal("0.01"))
        new_method = str(self.edit_method.currentData() or self.edit_method.currentText() or "Cash")
        new_date = self.edit_date.date().toString("yyyy-MM-dd")
        new_notes = self.edit_notes.text().strip()

        from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal
        modal = AdminAuthModal(
            data_manager=self.data_manager,
            client_name=str(self._bon_summary.get("Client_Name") or ""),
            requested_amount=float(new_amt),
            credit_limit=0.0,
            prior_debt=0.0,
            parent=self,
            window_title="Autorisation Administrateur — Modification de paiement",
            header_title="Validation Administrateur Requise (Modification de paiement)",
            amount_label="Nouveau montant :",
            confirm_text="Autoriser la modification",
            show_credit_limit=False,
        )
        if modal.exec() != QDialog.Accepted:
            return
        uid = int(getattr(modal, "admin_user_id", None) or self.current_user.get("User_ID") or 1)

        try:
            self._bonds_mgr.update_bon_payment(
                order_id=self.order_id,
                entry_type=str(self._editing_entry.get("entry_type") or "CLIENT_PAYMENT"),
                payment_id=self._editing_entry.get("payment_id"),
                new_amount=new_amt,
                payment_method=new_method,
                payment_date=new_date,
                notes=new_notes,
                user_id=uid,
            )
            self.has_changes = True
            self._hide_inline_edit()
            self.refresh_data()
        except Exception as err:
            QMessageBox.warning(self, tr("versement.manage_dialog.msg_edit_err_title"), str(err))

    def _delete_payment(self, payment_id: int) -> None:
        if self._bonds_mgr is None:
            return
        from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal
        modal = AdminAuthModal(
            data_manager=self.data_manager,
            client_name=str(self._bon_summary.get("Client_Name") or ""),
            requested_amount=float(self._bon_summary.get("Total_Paid") or 0.0),
            credit_limit=0.0,
            prior_debt=0.0,
            parent=self,
            window_title="Autorisation Administrateur — Suppression de paiement",
            header_title="Validation Administrateur Requise (Suppression d’encaissement)",
            amount_label="Total encaissé :",
            confirm_text="Autoriser la suppression",
            show_credit_limit=False,
        )
        if modal.exec() != QDialog.Accepted:
            return
        authorized_uid = int(getattr(modal, "admin_user_id", None) or 0)

        confirm = QMessageBox.question(
            self,
            tr("versement.manage_dialog.msg_confirm_title"),
            tr("versement.manage_dialog.msg_confirm_delete"),
            QMessageBox.Yes | QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return
        uid = authorized_uid or int(self.current_user.get("User_ID") or 1)
        try:
            self._bonds_mgr.delete_bon_payment(self.order_id, int(payment_id), user_id=uid)
            self.has_changes = True
            self._hide_inline_edit()
            self.refresh_data()
        except Exception as err:
            QMessageBox.warning(self, tr("versement.manage_dialog.msg_del_err_title"), str(err))

    def _open_add_dialog(self) -> None:
        dlg = BonPaymentAddDialog(
            data_manager=self.data_manager,
            bon_data=self._bon_summary,
            current_user=self.current_user,
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted:
            self.has_changes = True
            self._hide_inline_edit()
            self.refresh_data()
