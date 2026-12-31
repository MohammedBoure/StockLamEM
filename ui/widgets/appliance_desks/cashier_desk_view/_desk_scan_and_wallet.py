# -*- coding: utf-8 -*-
"""Barcode scan detection, queue filtering, removal, wallet/versement, and amount calculation mixin."""

import os
from typing import Any, Dict

from PySide6.QtWidgets import QDialog, QMessageBox

from i18n import tr
from ui.formatting import format_money
from .._theme import (
    BORDER_CONTROL, BRAND_TEAL, CARD_BG, STATUS_DANGER, STATUS_SUCCESS,
    STATUS_WARN, TEXT_BODY, TEXT_MUTED,
)
from ..caisse_versement_flow_dialogs import (
    VersementAmountApplyDialog,
    VersementTypeChoiceDialog,
)
from ._admin_auth_modal import AdminAuthModal
from ._constants import _PAYMENT_METHOD_TOOLTIP_KEYS, _call_pkg_print_bon_directly


class _DeskScanWalletMixin:
    """Handles barcode scan badges, filtering, bon removal, wallet deductions, and live amounts."""

    # =========================================================================
    # BARCODE SCANNING, BON TYPE DETECTION & QUEUE MANAGEMENT (Task #5)
    # =========================================================================

    def _update_scan_type_badge(self, text: str) -> None:
        raw = (text or "").strip()
        if not raw:
            self.lbl_scan_type_badge.setText(tr("desks.caisse.desk.badge_all_types"))
            self.lbl_scan_type_badge.setStyleSheet("""
                background-color: #F1F5F9;
                color: #475569;
                border: 1px solid #CBD5E1;
                border-radius: 5px;
                padding: 1px 8px;
                font-size: 11.5px;
                font-weight: 700;
            """)
            self.lbl_scan_type_badge.setVisible(False)
            return

        self.lbl_scan_type_badge.setVisible(True)
        up = raw.upper()
        is_comptant = up == "1" or up.startswith(("PC-", "1-PC", "BC-", "1-BC"))
        is_credit = up == "2" or up.startswith(("CR-", "2-CR", "BCR-", "2-BCR"))
        is_livraison = up == "3" or up.startswith(("PL-", "3-PL", "BLV-", "3-BLV"))
        is_versement = up == "4" or up.startswith(("VER-", "4-VER", "VRS-", "4-VRS"))

        if is_comptant:
            self.lbl_scan_type_badge.setText(tr("desks.caisse.desk.badge_type_1"))
            self.lbl_scan_type_badge.setStyleSheet("""
                background-color: #E6F4F1;
                color: #007572;
                border: 1.5px solid #007572;
                border-radius: 5px;
                padding: 1px 8px;
                font-size: 11.5px;
                font-weight: 800;
            """)
        elif is_credit:
            self.lbl_scan_type_badge.setText(tr("desks.caisse.desk.badge_type_2"))
            self.lbl_scan_type_badge.setStyleSheet("""
                background-color: #EFF6FF;
                color: #1D4ED8;
                border: 1.5px solid #2563EB;
                border-radius: 5px;
                padding: 1px 8px;
                font-size: 11.5px;
                font-weight: 800;
            """)
        elif is_livraison:
            self.lbl_scan_type_badge.setText(tr("desks.caisse.desk.badge_type_3"))
            self.lbl_scan_type_badge.setStyleSheet("""
                background-color: #FEF3C7;
                color: #B45309;
                border: 1.5px solid #D97706;
                border-radius: 5px;
                padding: 1px 8px;
                font-size: 11.5px;
                font-weight: 800;
            """)
        elif is_versement:
            self.lbl_scan_type_badge.setText(tr("desks.caisse.desk.badge_type_4"))
            self.lbl_scan_type_badge.setStyleSheet("""
                background-color: #ECFDF5;
                color: #047857;
                border: 1.5px solid #047857;
                border-radius: 5px;
                padding: 1px 8px;
                font-size: 11.5px;
                font-weight: 800;
            """)
        else:
            self.lbl_scan_type_badge.setText(tr("desks.caisse.desk.badge_search"))
            self.lbl_scan_type_badge.setStyleSheet("""
                background-color: #F8FAFC;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 5px;
                padding: 1px 8px;
                font-size: 11.5px;
                font-weight: 700;
            """)

    def _on_scan_text_changed(self, text: str) -> None:
        raw = (text or "").strip()
        self._update_scan_type_badge(raw)
        self._filter_queue_table(raw)

    def _filter_queue_table(self, query: str) -> None:
        q = (query or "").strip().upper()
        chip_type = str(getattr(self, "_active_type_filter", "ALL") or "ALL").upper()
        first_visible_row = -1
        exact_match_row = -1

        for row in range(self.queue_table.rowCount()):
            if row >= len(self._orders_queue):
                continue
            ord_item = self._orders_queue[row]
            ord_num = str(ord_item.get("Order_Number") or "").upper()
            client_name = str(ord_item.get("Client_Name") or "").upper()
            b_type = str(ord_item.get("Bond_Type") or "").upper()

            if chip_type != "ALL" and b_type != chip_type:
                self.queue_table.setRowHidden(row, True)
                continue

            if not q:
                show = True
            elif q == "1":
                show = b_type == "BON_C" or ("1" in ord_num) or ord_num.startswith("BC-")
            elif q == "2":
                show = b_type == "BON_CREDIT" or ("2" in ord_num) or ord_num.startswith("BCR-")
            elif q == "3":
                show = b_type == "BON_LIVRAISON" or ("3" in ord_num) or ord_num.startswith("BLV-")
            elif q == "4":
                show = b_type == "BON_VERSEMENT" or ("4" in ord_num) or ord_num.startswith("VRS-")
            else:
                line_codes = " ".join(
                    f"{ln.get('Barcode', '')} {ln.get('Manuf_Cat_No', '')}"
                    for ln in (ord_item.get("lines") or [])
                ).upper()
                show = (
                    (q in ord_num)
                    or (q in client_name)
                    or (ord_num.replace("-", "") in q.replace("-", ""))
                    or (q in ord_num.replace("-", ""))
                    or (len(q) >= 3 and q in line_codes)
                )

            self.queue_table.setRowHidden(row, not show)
            if show:
                if first_visible_row == -1:
                    first_visible_row = row
                if q and (ord_num == q or ord_num.replace("-", "") == q.replace("-", "")):
                    exact_match_row = row

        if exact_match_row != -1:
            self.queue_table.blockSignals(True)
            self.queue_table.setCurrentCell(exact_match_row, 0)
            self.queue_table.blockSignals(False)
            item = self.queue_table.item(exact_match_row, 0)
            if item:
                self.queue_table.scrollToItem(item)
            self._on_order_selected()
        elif first_visible_row != -1 and q and len(q) >= 2:
            visible_count = sum(1 for r in range(self.queue_table.rowCount()) if not self.queue_table.isRowHidden(r))
            if visible_count == 1:
                self.queue_table.blockSignals(True)
                self.queue_table.setCurrentCell(first_visible_row, 0)
                self.queue_table.blockSignals(False)
                item = self.queue_table.item(first_visible_row, 0)
                if item:
                    self.queue_table.scrollToItem(item)
                self._on_order_selected()

    def _on_bon_scanned(self) -> None:
        raw = self.txt_scan_bon.text().strip()
        if not raw:
            return

        target_row = -1
        q = raw.upper()
        for row in range(self.queue_table.rowCount()):
            if row >= len(self._orders_queue):
                continue
            ord_item = self._orders_queue[row]
            ord_num = str(ord_item.get("Order_Number") or "").upper()
            client_name = str(ord_item.get("Client_Name") or "").upper()
            line_codes = " ".join(
                f"{ln.get('Barcode', '')} {ln.get('Manuf_Cat_No', '')}"
                for ln in (ord_item.get("lines") or [])
            ).upper()
            if (
                ord_num == q
                or ord_num.replace("-", "") == q.replace("-", "")
                or q in ord_num
                or q in client_name
                or (len(q) >= 3 and q in line_codes)
            ):
                target_row = row
                break

        if target_row != -1:
            self.queue_table.setRowHidden(target_row, False)
            self.queue_table.blockSignals(True)
            self.queue_table.setCurrentCell(target_row, 0)
            self.queue_table.blockSignals(False)
            item = self.queue_table.item(target_row, 0)
            if item:
                self.queue_table.scrollToItem(item)
            self._on_order_selected()

            # Focus appropriate validation control based on bond type
            b_type = str(self._orders_queue[target_row].get("Bond_Type") or "")
            if b_type == "BON_C":
                self.txt_cash.setFocus()
                self.txt_cash.selectAll()
            elif b_type == "BON_CREDIT":
                self.btn_val_credit.setFocus()
            elif b_type == "BON_LIVRAISON":
                self.btn_val_livraison.setFocus()
        else:
            # Refresh queue asynchronously and try matching once more when fresh data arrives
            def _after_refresh() -> None:
                self._filter_queue_table(raw)
                found = False
                for row in range(self.queue_table.rowCount()):
                    if not self.queue_table.isRowHidden(row):
                        self.queue_table.selectRow(row)
                        self._on_order_selected()
                        found = True
                        break
                if not found:
                    QMessageBox.warning(
                        self,
                        tr("desks.caisse.desk.msg_bon_not_found_title"),
                        tr("desks.caisse.desk.msg_bon_not_found_body", code=raw),
                    )

            self.refresh_queue(on_done=_after_refresh)

    def _reset_scan_filter(self) -> None:
        self._active_type_filter = "ALL"
        if hasattr(self, "btn_filter_all"):
            self.btn_filter_all.setChecked(True)
        self.txt_scan_bon.clear()
        for row in range(self.queue_table.rowCount()):
            self.queue_table.setRowHidden(row, False)
        self.lbl_scan_type_badge.setText(tr("desks.caisse.desk.badge_all_types"))
        self.lbl_scan_type_badge.setStyleSheet(f"""
            background-color: {CARD_BG};
            color: {TEXT_BODY};
            border: 1px solid {BORDER_CONTROL};
            border-radius: 5px;
            padding: 1px 8px;
            font-size: 11.5px;
            font-weight: 700;
        """)
        self.lbl_scan_type_badge.setVisible(False)
        self.txt_scan_bon.setFocus()

    def _remove_selected_bon(self) -> None:
        if not self._selected_order:
            QMessageBox.warning(
                self,
                tr("desks.caisse.desk.msg_select_required_title"),
                tr("desks.caisse.desk.msg_select_remove_body"),
            )
            return

        order_num = str(self._selected_order.get("Order_Number") or "")
        client_name = str(self._selected_order.get("Client_Name") or "Client")
        tot_amt = float(self._selected_order.get("Total_Amount_TTC") or 0.0)
        paid_amt = float(
            self._selected_order.get("Amount_Paid_Total")
            or self._selected_order.get("Paid_Amount")
            or self._selected_order.get("Deposit_Paid")
            or 0.0
        )
        tot_str = format_money(tot_amt)
        order_id = int(self._selected_order.get("Order_ID") or 0)

        # Unpaid bons in Encaissement can be deleted directly by the cashier (no money collected)
        if paid_amt > 0.01:
            modal = AdminAuthModal(
                data_manager=self.data_manager,
                client_name=client_name,
                requested_amount=tot_amt,
                credit_limit=0.0,
                prior_debt=0.0,
                parent=self,
                window_title="Autorisation Administrateur — Retirer / Annuler Bon",
                header_title="Validation Administrateur Requise (Retrait de la Caisse)",
                amount_label="Montant du Bon :",
                confirm_text="Autoriser le retrait",
                show_credit_limit=False,
            )
            if modal.exec() != QDialog.Accepted:
                return
            authorized_uid = int(getattr(modal, "admin_user_id", None) or 0)
        else:
            authorized_uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)

        reply = QMessageBox.question(
            self,
            tr("desks.caisse.desk.msg_confirm_remove_title"),
            tr(
                "desks.caisse.desk.msg_confirm_remove_body",
                order_num=order_num,
                client_name=client_name,
                amount=tot_str,
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return

        try:
            if self.data_manager and hasattr(self.data_manager, "bonds"):
                uid = authorized_uid or int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                self.data_manager.bonds.cancel_or_remove_caisse_order(
                    order_id=order_id,
                    user_id=uid,
                    reason=tr("desks.caisse.desk.remove_reason_default"),
                )
            elif os.environ.get("PYTEST_CURRENT_TEST"):
                if hasattr(self, "_pytest_dummy_orders"):
                    for o in self._pytest_dummy_orders:
                        if o.get("Order_ID") == order_id:
                            o["Status"] = "CANCELLED"
                self._orders_queue = [o for o in self._orders_queue if o.get("Order_ID") != order_id]

            QMessageBox.information(
                self,
                tr("desks.caisse.desk.msg_removed_title"),
                tr("desks.caisse.desk.msg_removed_body", order_num=order_num),
            )
            self._selected_order = None
            self.refresh_queue()
            self.focus_scan_input()
        except Exception as err:
            QMessageBox.critical(
                self,
                tr("desks.caisse.desk.msg_remove_error_title"),
                tr("desks.caisse.desk.msg_remove_error_body", err=err),
            )

    def _get_active_base_due(self) -> float:
        if not self._selected_order:
            return 0.0
        raw_st = str(self._selected_order.get("Status") or "")
        tot = float(self._selected_order.get("Total_Amount_TTC") or 0.0)
        if raw_st in ("DISPATCHED_PENDING_COD", "APPROVED_LIVRAISON_PENDING_DISPATCH", "PARTIALLY_DISPATCHED"):
            return float(
                self._selected_order.get("Amount_Remaining_Credit")
                if self._selected_order.get("Amount_Remaining_Credit") is not None
                else tot
            )
        return tot

    def _on_wallet_checkbox_toggled(self, checked: bool) -> None:
        if not checked:
            self._custom_wallet_source = None
            self._custom_wallet_amount = 0.0
            if hasattr(self, "applied_versement_row"):
                self.applied_versement_row.setVisible(False)
        elif self._selected_order is not None and hasattr(self, "txt_cash"):
            # Automatically cap/zero the tendered field so Avoir + BaridiMob/Cash don't double-charge
            base_due = self._get_active_base_due()
            w_ded = self._get_wallet_deduction()
            net_due = max(0.0, round(base_due - w_ded, 2))
            cur_cash = self._parse_cash_input()
            if net_due <= 0.01 or (cur_cash + w_ded) > (base_due + 0.01):
                self.txt_cash.setText(str(int(net_due)) if net_due.is_integer() else f"{net_due:.2f}")
        self._recalculate_amounts()

    def _clear_custom_versement(self) -> None:
        self._custom_wallet_source = None
        self._custom_wallet_amount = 0.0
        if hasattr(self, "applied_versement_row"):
            self.applied_versement_row.setVisible(False)
        if hasattr(self, "cb_wallet"):
            self.cb_wallet.blockSignals(True)
            self.cb_wallet.setChecked(False)
            self.cb_wallet.blockSignals(False)
        self._recalculate_amounts()

    def _apply_custom_versement(self, versement_type: str, amount: float) -> None:
        src = "VIRTUAL" if str(versement_type).upper() == "VIRTUAL" else "REAL"
        type_key = "virtual_credit_balance" if src == "VIRTUAL" else "real_deposit_balance"
        type_label = (
            tr("desks.caisse.desk.versement_virtual_label")
            if src == "VIRTUAL"
            else tr("desks.caisse.desk.versement_real_label")
        )
        avail = max(0.0, float(self._wallet_info.get(type_key) or 0.0))
        base_due = self._get_active_base_due()
        applied = max(0.0, min(float(amount or 0.0), avail, base_due))
        if applied <= 0.0:
            return

        self._custom_wallet_source = src
        self._custom_wallet_amount = applied
        rem_client = max(0.0, avail - applied)

        if hasattr(self, "cb_wallet"):
            self.cb_wallet.blockSignals(True)
            self.cb_wallet.setChecked(True)
            self.cb_wallet.blockSignals(False)

        if hasattr(self, "lbl_applied_versement") and hasattr(self, "applied_versement_row"):
            self.lbl_applied_versement.setText(
                tr(
                    "desks.caisse.desk.applied_versement",
                    type_label=type_label,
                    amount=format_money(applied),
                    rem=format_money(rem_client),
                )
            )
            self.applied_versement_row.setVisible(True)

        cur_cash = self._parse_cash_input()
        new_cash = max(0.0, round(base_due - applied, 2))
        if new_cash <= 0.01 or (cur_cash + applied) > (base_due + 0.01):
            self.txt_cash.setText(str(int(new_cash)) if new_cash.is_integer() else f"{new_cash:.2f}")

        self._recalculate_amounts()

    def _open_use_versement_flow(self) -> None:
        """Sequential 2-dialog flow: (1) choose Versement Réel vs Virtuel, (2) enter amount & show remaining balance."""
        if not self._selected_order:
            QMessageBox.warning(
                self,
                tr("desks.caisse.desk.msg_select_required_title"),
                tr("desks.caisse.desk.msg_select_versement_body"),
            )
            return

        client_name = str(self._selected_order.get("Client_Name") or "Client")
        real_bal = float(self._wallet_info.get("real_deposit_balance") or 0.0)
        virt_bal = float(self._wallet_info.get("virtual_credit_balance") or 0.0)
        order_due = self._get_active_base_due()

        dlg_type = VersementTypeChoiceDialog(
            client_name=client_name,
            real_balance=real_bal,
            virtual_balance=virt_bal,
            parent=self,
        )
        if dlg_type.exec() != QDialog.Accepted or not dlg_type.selected_type:
            return

        chosen_type = dlg_type.selected_type
        avail_for_type = virt_bal if chosen_type == "VIRTUAL" else real_bal
        initial_amt = (
            self._custom_wallet_amount
            if self._custom_wallet_source == chosen_type and self._custom_wallet_amount > 0
            else 0.0
        )

        dlg_amt = VersementAmountApplyDialog(
            client_name=client_name,
            versement_type=chosen_type,
            available_balance=avail_for_type,
            order_due=order_due,
            initial_amount=initial_amt,
            parent=self,
        )
        if dlg_amt.exec() == QDialog.Accepted and dlg_amt.applied_amount > 0:
            self._apply_custom_versement(chosen_type, dlg_amt.applied_amount)

    def _get_wallet_deduction(self) -> float:
        if not self._selected_order or not self.cb_wallet.isChecked():
            return 0.0
        tot = self._get_active_base_due()
        if self._custom_wallet_source in ("REAL", "VIRTUAL"):
            type_key = "real_deposit_balance" if self._custom_wallet_source == "REAL" else "virtual_credit_balance"
            avail = max(0.0, float(self._wallet_info.get(type_key) or 0.0))
            return min(tot, avail, max(0.0, float(self._custom_wallet_amount or 0.0)))
        return min(tot, float(self._wallet_info.get("current_balance") or 0.0))

    def _sync_payment_controls_state(self, base_due: float, net_due: float) -> None:
        """Disables payment inputs/quick chips automatically when Reste == 0,00 DA or bon is settled."""
        has_order = self._selected_order is not None
        status = str((self._selected_order or {}).get("Status") or "").upper()
        b_type = str((self._selected_order or {}).get("Bond_Type") or "BON_C").upper()
        wallet_bal = max(0.0, float((self._wallet_info or {}).get("current_balance") or 0.0))

        is_settled = (
            not has_order
            or status == "PAID_PENDING_DISPATCH"
            or (b_type == "BON_LIVRAISON" and status != "CONFIRMED_PENDING_PAYMENT" and base_due <= 0.01)
        )
        no_cash_needed = is_settled or net_due <= 0.01

        cash_tip = (
            tr("desks.caisse.desk.tip_no_bon")
            if not has_order
            else (
                tr("desks.caisse.desk.tip_settled")
                if is_settled
                else (tr("desks.caisse.desk.tip_zero_due") if no_cash_needed else "")
            )
        )

        if hasattr(self, "txt_cash"):
            self.txt_cash.setEnabled(not no_cash_needed)
            self.txt_cash.setToolTip(cash_tip or tr("desks.caisse.desk.tip_enter_cash"))
        if hasattr(self, "btn_exact_cash"):
            self.btn_exact_cash.setEnabled(not no_cash_needed)
            self.btn_exact_cash.setToolTip(cash_tip or tr("desks.caisse.desk.btn_exact_cash_tooltip"))
        for chip in getattr(self, "quick_cash_buttons", []):
            chip.setEnabled(not no_cash_needed)
            chip.setToolTip(cash_tip)
        for kbtn in getattr(self, "touch_numpad_buttons", []):
            kbtn.setEnabled(not no_cash_needed)
            if no_cash_needed and cash_tip:
                kbtn.setToolTip(cash_tip)
            else:
                kbtn.setToolTip("")

        allow_method = has_order and not is_settled and base_due > 0.01
        for pm_code, pm_btn in getattr(self, "payment_method_buttons", {}).items():
            pm_btn.setEnabled(allow_method)
            if not allow_method and cash_tip:
                pm_btn.setToolTip(cash_tip)
            else:
                tip_key = _PAYMENT_METHOD_TOOLTIP_KEYS.get(pm_code)
                pm_btn.setToolTip(tr(tip_key) if tip_key else "")

        allow_wallet = has_order and not is_settled and base_due > 0.01 and wallet_bal > 0.01
        if hasattr(self, "cb_wallet"):
            self.cb_wallet.setEnabled(allow_wallet)
            if not has_order:
                self.cb_wallet.setToolTip(tr("desks.caisse.desk.tip_no_bon"))
            elif is_settled or base_due <= 0.01:
                self.cb_wallet.setToolTip(tr("desks.caisse.desk.tip_wallet_no_due"))
            elif wallet_bal <= 0.01:
                self.cb_wallet.setToolTip(tr("desks.caisse.desk.tip_wallet_empty"))
            else:
                self.cb_wallet.setToolTip(tr("desks.caisse.desk.tip_wallet_use"))

        if hasattr(self, "btn_use_versement"):
            self.btn_use_versement.setVisible(allow_wallet)
            self.btn_use_versement.setEnabled(allow_wallet)

        if hasattr(self, "lbl_change_due") and has_order and is_settled:
            self.lbl_change_due.setText(tr("desks.caisse.desk.lbl_settled_banner"))
            self.lbl_change_due.setStyleSheet(f"font-size: 14px; font-weight: 700; color: {BRAND_TEAL};")
            self.lbl_change_due.setVisible(True)
        self._sync_cod_later_button_state()

    def _recalculate_amounts(self) -> None:
        if not self._selected_order:
            self._current_remaining_due = 0.0
            self._remaining_after_payment = 0.0
            if hasattr(self, "lbl_total_montant"):
                self.lbl_total_montant.setText(f"{format_money(0.0)} DA")
            if hasattr(self, "lbl_rem_due"):
                self.lbl_rem_due.setText(tr("desks.caisse.desk.lbl_reste_val", amount=format_money(0.0)))
                self.lbl_rem_due.setStyleSheet(f"font-size: 16.5px; font-weight: 800; color: {TEXT_MUTED};")
            if hasattr(self, "lbl_change_due"):
                self.lbl_change_due.setVisible(False)
            self._sync_payment_controls_state(0.0, 0.0)
            return

        raw_st = str(self._selected_order.get("Status") or "")
        tot_base = float(self._selected_order.get("Total_Amount_TTC") or 0.0)
        transport_fee = (
            float(getattr(self, "_transport_fee_da", 0) or 0.0)
            if self._is_order_with_delivery(self._selected_order)
            else 0.0
        )
        tot = tot_base + transport_fee
        if raw_st in ("DISPATCHED_PENDING_COD", "APPROVED_LIVRAISON_PENDING_DISPATCH", "PARTIALLY_DISPATCHED"):
            base_rem = float(
                self._selected_order.get("Amount_Remaining_Credit")
                if self._selected_order.get("Amount_Remaining_Credit") is not None
                else tot_base
            )
            base_due = base_rem + transport_fee
        else:
            base_due = tot

        w_ded = self._get_wallet_deduction()
        net_due = max(0.0, base_due - w_ded)
        self._current_remaining_due = net_due

        cash_val = self._parse_cash_input()
        rem_after_payment = max(0.0, net_due - cash_val)
        self._remaining_after_payment = rem_after_payment

        # Rule: any full amount in all cases on a pending bon is PC (BON_C).
        if (
            raw_st.upper() == "CONFIRMED_PENDING_PAYMENT"
            and base_due > 0.01
            and rem_after_payment <= 0.01
            and self._effective_bond_type() != "BON_C"
        ):
            self._target_bond_type = "BON_C"
            self._sync_bon_mode_strip()
            self._refresh_selected_order_labels()
            self._update_action_buttons_for_order()

        if hasattr(self, "lbl_total_montant"):
            self.lbl_total_montant.setText(f"{format_money(tot)} DA")

        self.lbl_rem_due.setText(tr("desks.caisse.desk.lbl_reste_val", amount=format_money(rem_after_payment)))
        due_color = STATUS_SUCCESS if rem_after_payment <= 0.01 else STATUS_DANGER
        self.lbl_rem_due.setStyleSheet(f"font-size: 16.5px; font-weight: 800; color: {due_color};")

        if hasattr(self, "lbl_change_due"):
            diff = cash_val - net_due
            b_type = self._effective_bond_type()
            if diff > 0.01 and b_type != "BON_VERSEMENT":
                self.lbl_change_due.setText(tr("desks.caisse.desk.lbl_change_due", amount=format_money(diff)))
                self.lbl_change_due.setStyleSheet(f"font-size: 12.5px; font-weight: 800; color: {STATUS_SUCCESS};")
                self.lbl_change_due.setVisible(True)
            elif diff < -0.01 and b_type == "BON_C":
                self.lbl_change_due.setText(tr("desks.caisse.desk.lbl_missing_due", amount=format_money(abs(diff))))
                self.lbl_change_due.setStyleSheet(f"font-size: 12.5px; font-weight: 700; color: {STATUS_WARN};")
                self.lbl_change_due.setVisible(True)
            else:
                self.lbl_change_due.setVisible(False)

        self._sync_payment_controls_state(base_due, net_due)

    def _maybe_print_settled_bon(
        self,
        order_snapshot: Dict[str, Any],
        effective_bond_type: str,
        paid_amount: float,
        remaining_amount: float,
    ) -> None:
        bon_copy = dict(order_snapshot)
        bon_copy["Bond_Type"] = effective_bond_type
        if effective_bond_type == "BON_LIVRAISON":
            self._ensure_livraison_delivery_mode(bon_copy)
        bon_copy["Amount_Paid_So_Far"] = round(float(paid_amount), 2)
        bon_copy["Amount_Remaining_Credit"] = max(0.0, round(float(remaining_amount), 2))
        if remaining_amount <= 0.01 and float(paid_amount) > 0.0:
            bon_copy["Status"] = "PAID_PENDING_DISPATCH"
        _call_pkg_print_bon_directly(self.data_manager, bon_copy, parent_widget=self)
