# -*- coding: utf-8 -*-
"""Transport fee, split payment, Bon C/Crédit/Livraison settlement, and Caisse modal launchers."""

from decimal import Decimal
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QMessageBox,
    QPushButton, QVBoxLayout,
)

from i18n import is_rtl, tr
from ui.formatting import format_money
from .._theme import PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS
from ._admin_auth_modal import AdminAuthModal
from ._constants import _resolve_active_cash_session_id, logger
from ._return_and_wallet_dialogs import BonRetourDialog, ClientWalletDialog
from ._versement_dialog import VersementDialog


class _DeskSettlementMixin:
    """Handles transport fees, atomic settlements, and secondary Caisse action dialogs."""

    # =========================================================================
    # 1. BON C VALIDATION (بيع مباشر)
    # =========================================================================

    def _parse_transport_fee_tag(self, notes: str) -> int:
        import re
        m = re.search(r"\[TRANSPORT_FEE:(\d+)\]", str(notes or ""))
        return int(m.group(1)) if m else 0

    def _is_order_with_delivery(self, ord_item: Optional[Dict[str, Any]]) -> bool:
        if not ord_item:
            return False
        mode = str(ord_item.get("Delivery_Mode") or ord_item.get("Delivery_Method") or "").upper()
        b_type = str(ord_item.get("Bond_Type") or "").upper()
        return mode in ("WITH_DELIVERY", "DELIVERY", "HOME_DELIVERY") or b_type == "BON_LIVRAISON"

    def _sync_transport_fee_from_order(self, ord_item: Optional[Dict[str, Any]]) -> None:
        is_deliv = self._is_order_with_delivery(ord_item)
        if hasattr(self, "transport_fee_strip"):
            self.transport_fee_strip.setVisible(bool(is_deliv))
        if not ord_item or not is_deliv:
            self._set_transport_fee(0)
            return
        payer = str(ord_item.get("Delivery_Cost_Payer") or "").upper()
        fee = self._parse_transport_fee_tag(ord_item.get("Delivery_Notes") or "")
        if payer == "MAGASIN" and fee == 0:
            self._set_transport_fee(0)
        else:
            self._set_transport_fee(fee)

    def _set_transport_fee(self, amount: int) -> None:
        prev_due = float(getattr(self, "_current_remaining_due", 0.0) or 0.0)
        prev_cash = self._parse_cash_input() if hasattr(self, "txt_cash") else 0.0
        was_exact = prev_due > 0.01 and abs(prev_cash - prev_due) <= 0.01
        ord_item = self._selected_order or {}
        is_deliv = self._is_order_with_delivery(ord_item)
        if hasattr(self, "transport_fee_strip"):
            self.transport_fee_strip.setVisible(bool(is_deliv))
        val = max(0, int(amount or 0)) if is_deliv else 0
        self._transport_fee_da = val
        if hasattr(self, "_transport_fee_btns"):
            btn = self._transport_fee_btns.get(val)
            if btn:
                btn.setChecked(True)
            else:
                self._tf_pill_group.setExclusive(False)
                for b in self._transport_fee_btns.values():
                    b.setChecked(False)
                self._tf_pill_group.setExclusive(True)
        if not hasattr(self, "lbl_transport_total"):
            return
        ord_item = self._selected_order or {}
        is_deliv = self._is_order_with_delivery(ord_item)
        payer = str(ord_item.get("Delivery_Cost_Payer") or "").upper()
        if val <= 0:
            if is_deliv and payer == "MAGASIN":
                self.lbl_transport_total.setText(tr("desks.caisse.desk.transport_payer_magasin"))
                self.lbl_transport_total.setStyleSheet("font-size:13.5px; font-weight:800; color:#B45309;")
            elif is_deliv and payer == "CLIENT":
                self.lbl_transport_total.setText(tr("desks.caisse.desk.transport_payer_client_warn"))
                self.lbl_transport_total.setStyleSheet("font-size:13.5px; font-weight:900; color:#DC2626;")
            elif is_deliv:
                self.lbl_transport_total.setText(tr("desks.caisse.desk.transport_none"))
                self.lbl_transport_total.setStyleSheet("font-size:13.5px; font-weight:800; color:#64748B;")
            else:
                self.lbl_transport_total.setText("")
        else:
            ord_tot = float(ord_item.get("Total_Amount_TTC") or 0.0)
            if ord_tot > 0:
                self.lbl_transport_total.setText(
                    tr(
                        "desks.caisse.desk.transport_with_total",
                        fee=f"\u2066{format_money(val)} DA\u2069",
                        total=f"\u2066{format_money(ord_tot + val)} DA\u2069",
                    )
                )
            else:
                self.lbl_transport_total.setText(
                    tr("desks.caisse.desk.transport_fee_only", fee=f"\u2066{format_money(val)} DA\u2069")
                )
            self.lbl_transport_total.setStyleSheet("font-size:13.5px; font-weight:900; color:#059669;")
        self._recalculate_amounts()
        if was_exact and hasattr(self, "txt_cash"):
            new_due = max(0.0, float(getattr(self, "_current_remaining_due", 0.0) or 0.0))
            self.txt_cash.setText(str(int(new_due)) if new_due.is_integer() else f"{new_due:.2f}")

    def _prompt_custom_transport_fee(self) -> None:
        val, ok = QInputDialog.getInt(
            self,
            tr("desks.caisse.desk.transport_input_title"),
            tr("desks.caisse.desk.transport_input_prompt"),
            value=int(self._transport_fee_da or 0),
            minValue=0,
            maxValue=50000,
            step=100,
        )
        if ok:
            self._set_transport_fee(val)

    def _persist_transport_fee(self, order_data: Optional[Dict[str, Any]]) -> None:
        oid = (order_data or {}).get("Order_ID")
        if not oid or not self.data_manager or not getattr(self.data_manager, "db", None):
            return
        is_deliv = self._is_order_with_delivery(order_data)
        fee = max(0, int(getattr(self, "_transport_fee_da", 0) or 0)) if is_deliv else 0
        import re
        try:
            with self.data_manager.db.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                try:
                    cur.execute(
                        "SELECT Delivery_Notes, Delivery_Cost_Payer FROM Sales_Orders_Theoretical WHERE Order_ID = %s",
                        (int(oid),),
                    )
                    row = cur.fetchone() or {}
                    cleaned = re.sub(r"\s*\[TRANSPORT_FEE:\d+\]\s*", " ", str(row.get("Delivery_Notes") or "")).strip()
                    new_notes = f"{cleaned} [TRANSPORT_FEE:{fee}]".strip() if (is_deliv and fee > 0) else cleaned
                    if is_deliv and fee > 0:
                        new_payer = "CLIENT"
                    elif is_deliv:
                        new_payer = "MAGASIN"
                    else:
                        new_payer = row.get("Delivery_Cost_Payer")
                    cur.execute(
                        "UPDATE Sales_Orders_Theoretical SET Delivery_Notes = %s, Delivery_Cost_Payer = %s WHERE Order_ID = %s",
                        (new_notes, new_payer, int(oid)),
                    )
                    conn.commit()
                finally:
                    cur.close()
        except Exception as err:
            logger.warning(f"Could not save transport fee tag for order #{oid}: {err}")
        finally:
            self._set_transport_fee(0)

    def _persist_bring_up_flag(self, order_data: Optional[Dict[str, Any]], user_id: int = 1) -> None:
        self._persist_transport_fee(order_data)
        if not hasattr(self, "chk_bring_up") or not self.chk_bring_up.isChecked():
            return
        oid = (order_data or {}).get("Order_ID")
        if not oid or not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        try:
            self.data_manager.bonds.set_bring_up_to_shop(int(oid), enabled=True, user_id=int(user_id or 1))
        except Exception as err:
            logger.warning(f"Could not save bring-up flag for order #{oid}: {err}")
        finally:
            self.chk_bring_up.setChecked(False)

    def _open_split_payment_dialog(self) -> None:
        """1-click split payment (TPE/BaridiMob/CCP + Cash) via validate_bon_c_cash in one atomic transaction."""
        if not self._selected_order:
            QMessageBox.warning(
                self,
                tr("desks.caisse.desk.msg_select_required_title"),
                tr("desks.caisse.desk.msg_select_bon_body"),
            )
            return

        order_snapshot = dict(self._selected_order)
        order_id = int(order_snapshot["Order_ID"])
        order_num = str(order_snapshot["Order_Number"])
        orig_type = str(order_snapshot.get("Bond_Type") or "BON_C").upper()
        tot = float(order_snapshot.get("Total_Amount_TTC") or 0.0)
        w_ded = float(self._get_wallet_deduction() or 0.0)
        due = max(0.0, round(tot - w_ded, 2))
        if due <= 0.01:
            QMessageBox.information(
                self,
                tr("desks.caisse.desk.split_title"),
                tr("desks.caisse.desk.split_zero_due"),
            )
            return

        from PySide6.QtWidgets import QComboBox as _QCombo, QDoubleSpinBox as _QDouble

        dlg = QDialog(self)
        dlg.setWindowTitle(tr("desks.caisse.desk.split_window_title", order_num=order_num))
        dlg.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        dlg.setMinimumWidth(410)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        lbl_due = QLabel(
            tr(
                "desks.caisse.desk.split_due_html",
                order_num=order_num,
                due=f"\u2066{format_money(due)} DA\u2069",
            )
        )
        lbl_due.setStyleSheet(
            "background:#F0FDFA; border:1.5px solid #99F6E4; border-radius:8px; padding:10px; font-size:15px;"
        )
        lay.addWidget(lbl_due)

        form = QGridLayout()
        form.setSpacing(8)
        form.addWidget(QLabel(tr("desks.caisse.desk.split_card_method_lbl")), 0, 0)
        cmb_card_m = _QCombo()
        cmb_card_m.setFixedHeight(36)
        cmb_card_m.addItem(tr("desks.caisse.desk.split_method_tpe"), "TPE")
        cmb_card_m.addItem("BaridiMob", "BaridiMob")
        cmb_card_m.addItem("CCP", "CCP")
        form.addWidget(cmb_card_m, 0, 1)

        form.addWidget(QLabel(tr("desks.caisse.desk.split_card_amount_lbl")), 1, 0)
        spn_card = _QDouble()
        spn_card.setRange(0.0, due)
        spn_card.setDecimals(2)
        spn_card.setSingleStep(1000.0)
        spn_card.setSuffix(" DA")
        spn_card.setFixedHeight(38)
        spn_card.setStyleSheet("font-size:17px; font-weight:800;")
        try:
            cur_val = float(self.txt_cash.text().strip().replace(" ", "").replace(",", ".") or "0")
            if 0 < cur_val < due:
                spn_card.setValue(cur_val)
            else:
                spn_card.setValue(round(due / 2.0, 2))
        except ValueError:
            spn_card.setValue(round(due / 2.0, 2))
        form.addWidget(spn_card, 1, 1)
        lay.addLayout(form)

        lbl_cash_auto = QLabel("")
        lbl_cash_auto.setAlignment(Qt.AlignCenter)
        lbl_cash_auto.setStyleSheet(
            "background:#ECFDF5; color:#065F46; border:1.5px solid #6EE7B7; "
            "border-radius:8px; padding:10px; font-size:16.5px; font-weight:900;"
        )
        lay.addWidget(lbl_cash_auto)

        def _upd_cash(v: float) -> None:
            rem = max(0.0, round(due - float(v), 2))
            lbl_cash_auto.setText(
                tr("desks.caisse.desk.split_cash_rem", rem=f"\u2066{format_money(rem)} DA\u2069")
            )

        spn_card.valueChanged.connect(_upd_cash)
        _upd_cash(spn_card.value())

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        b_cancel = QPushButton(tr("common.cancel"))
        b_cancel.setFixedHeight(36)
        b_cancel.setStyleSheet(SLATE_OUTLINE_QSS)
        b_cancel.clicked.connect(dlg.reject)
        b_ok = QPushButton(tr("desks.caisse.desk.split_btn_confirm"))
        b_ok.setFixedHeight(36)
        b_ok.setStyleSheet(PRIMARY_CTA_QSS)
        b_ok.clicked.connect(dlg.accept)
        btn_row.addWidget(b_cancel)
        btn_row.addWidget(b_ok)
        lay.addLayout(btn_row)

        if dlg.exec() != QDialog.Accepted:
            return

        card_amt = round(float(spn_card.value()), 2)
        cash_amt = max(0.0, round(due - card_amt, 2))
        card_method = str(cmb_card_m.currentData() or "TPE")
        pay_label = card_method if card_amt > 0 and cash_amt == 0 else ("Cash" if cash_amt > 0 and card_amt == 0 else f"Cash + {card_method}")

        try:
            uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
            if self.data_manager and hasattr(self.data_manager, "bonds"):
                bon_c_kwargs = {
                    "order_id": order_id,
                    "cashier_user_id": uid,
                    "cash_session_id": _resolve_active_cash_session_id(self.data_manager, uid),
                    "amount_paid_cash": Decimal(str(cash_amt)),
                    "amount_paid_card": Decimal(str(card_amt)),
                    "amount_paid_wallet": Decimal(str(w_ded)),
                    "payment_method": card_method if card_amt > 0 else "Cash",
                }
                if w_ded > 0 and self._custom_wallet_source in ("REAL", "VIRTUAL"):
                    bon_c_kwargs["wallet_source"] = self._custom_wallet_source
                if orig_type != "BON_C":
                    bon_c_kwargs["target_bond_type"] = "BON_C"
                self.data_manager.bonds.validate_bon_c_cash(**bon_c_kwargs)
            self._persist_bring_up_flag(order_snapshot, uid)
            self.orderSettled.emit(order_num, "BON_C_PAID")
            self._maybe_print_settled_bon(order_snapshot, "BON_C", tot, 0.0)
            QMessageBox.information(
                self,
                tr("desks.caisse.desk.split_ok_title"),
                tr(
                    "desks.caisse.desk.split_ok_body",
                    order_num=order_num,
                    pay_label=pay_label,
                    card_method=card_method,
                    card_amt=format_money(card_amt),
                    cash_amt=format_money(cash_amt),
                ),
            )
            self.refresh_queue()
            self.focus_scan_input()
        except Exception as err:
            QMessageBox.critical(self, tr("desks.caisse.desk.split_err_title"), str(err))

    def _finalize_bon_c(self) -> None:
        if not self._selected_order:
            QMessageBox.warning(
                self,
                tr("desks.caisse.desk.msg_select_required_title"),
                tr("desks.caisse.desk.msg_select_bon_body"),
            )
            return

        order_snapshot = dict(self._selected_order)
        order_id = int(order_snapshot["Order_ID"])
        order_num = str(order_snapshot["Order_Number"])
        orig_type = str(order_snapshot.get("Bond_Type") or "BON_C").upper()
        b_type = self._effective_bond_type()
        tot = float(order_snapshot["Total_Amount_TTC"])
        w_ded = self._get_wallet_deduction()

        raw_cash = self.txt_cash.text().strip().replace("\u00a0", "").replace(" ", "").replace(",", ".")
        try:
            cash_val = float(raw_cash or "0")
        except ValueError:
            QMessageBox.warning(
                self,
                tr("desks.caisse.desk.msg_invalid_amount_title"),
                tr("desks.caisse.desk.msg_invalid_amount_body"),
            )
            return

        pay_method = self.selected_payment_method()

        # Rule: any full amount in all cases on a pending bon is PC (BON_C).
        status_upper = str(order_snapshot.get("Status") or "").upper()
        if (
            status_upper == "CONFIRMED_PENDING_PAYMENT"
            and tot > 0.01
            and (cash_val + w_ded) >= (tot - 0.01)
        ):
            b_type = "BON_C"
            self._target_bond_type = "BON_C"

        if b_type == "BON_VERSEMENT":
            _cli_name_low = str(order_snapshot.get("Client_Name") or "").strip().lower()
            if any(tok in _cli_name_low for tok in ("comptoir", "passager", "عابر")):
                QMessageBox.warning(
                    self,
                    tr("desks.caisse.versement_dialog.blocked_comptoir_title"),
                    tr("desks.caisse.versement_dialog.blocked_comptoir_bon_body"),
                )
                return
            if cash_val + w_ded <= 0:
                QMessageBox.warning(
                    self,
                    tr("desks.caisse.desk.msg_amount_required_title"),
                    tr("desks.caisse.desk.msg_versement_amount_required_body"),
                )
                return
            try:
                uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                if self.data_manager and hasattr(self.data_manager, "bonds"):
                    vrs_kwargs = {
                        "order_id": order_id,
                        "cashier_user_id": uid,
                        "cash_session_id": _resolve_active_cash_session_id(self.data_manager, uid),
                        "amount_paid_cash": Decimal(str(cash_val)),
                        "amount_paid_wallet": Decimal(str(w_ded)),
                        "payment_method": pay_method,
                    }
                    if w_ded > 0 and self._custom_wallet_source in ("REAL", "VIRTUAL"):
                        vrs_kwargs["wallet_source"] = self._custom_wallet_source
                    if b_type != orig_type:
                        vrs_kwargs["target_bond_type"] = "BON_VERSEMENT"
                    self.data_manager.bonds.validate_bon_versement(**vrs_kwargs)
                self._persist_bring_up_flag(self._selected_order, uid)
                self.orderSettled.emit(order_num, "BON_VERSEMENT_PAID")
                eff_paid = min(tot, cash_val + w_ded) if tot > 0 else (cash_val + w_ded)
                self._maybe_print_settled_bon(order_snapshot, "BON_VERSEMENT", eff_paid, max(0.0, tot - eff_paid))
                QMessageBox.information(
                    self,
                    tr("desks.caisse.desk.msg_versement_ok_title"),
                    tr(
                        "desks.caisse.desk.msg_versement_ok_body",
                        order_num=order_num,
                        amount=format_money(cash_val + w_ded),
                        method=pay_method,
                    ),
                )
                self.refresh_queue()
                self.focus_scan_input()
            except Exception as err:
                QMessageBox.critical(self, tr("desks.caisse.desk.msg_versement_err_title"), str(err))
            return

        if cash_val + w_ded < tot:
            QMessageBox.warning(
                self,
                tr("desks.caisse.desk.msg_insufficient_title"),
                tr(
                    "desks.caisse.desk.msg_insufficient_body",
                    paid=format_money(cash_val + w_ded),
                    total=format_money(tot),
                ),
            )
            return

        try:
            uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
            if self.data_manager and hasattr(self.data_manager, "bonds"):
                non_cash_due = max(0.0, round(tot - w_ded, 2))
                paid_cash_dec = Decimal(str(cash_val)) if pay_method == "Cash" else Decimal("0.00")
                paid_card_dec = (
                    Decimal(str(min(cash_val, non_cash_due))) if pay_method != "Cash" else Decimal("0.00")
                )
                bon_c_kwargs = {
                    "order_id": order_id,
                    "cashier_user_id": uid,
                    "cash_session_id": _resolve_active_cash_session_id(self.data_manager, uid),
                    "amount_paid_cash": paid_cash_dec,
                    "amount_paid_card": paid_card_dec,
                    "amount_paid_wallet": Decimal(str(w_ded)),
                    "payment_method": pay_method,
                }
                if w_ded > 0 and self._custom_wallet_source in ("REAL", "VIRTUAL"):
                    bon_c_kwargs["wallet_source"] = self._custom_wallet_source
                if b_type != orig_type:
                    bon_c_kwargs["target_bond_type"] = "BON_C"
                self.data_manager.bonds.validate_bon_c_cash(**bon_c_kwargs)
            self._persist_bring_up_flag(order_snapshot, uid)
            self.orderSettled.emit(order_num, "BON_C_PAID")
            self._maybe_print_settled_bon(order_snapshot, "BON_C", tot, 0.0)
            QMessageBox.information(
                self,
                tr("desks.caisse.desk.msg_bon_c_ok_title"),
                tr("desks.caisse.desk.msg_bon_c_ok_body", order_num=order_num),
            )
            self.refresh_queue()
            self.focus_scan_input()
        except Exception as err:
            QMessageBox.critical(self, tr("desks.caisse.desk.msg_bon_c_err_title"), str(err))

    # =========================================================================
    # 2. BON CRÉDIT AUTHORIZATION (بيع بالأجل بموافقة المشرف)
    # =========================================================================

    def _authorize_bon_credit(self) -> None:
        if not self._selected_order:
            QMessageBox.warning(
                self,
                tr("desks.caisse.desk.msg_select_required_title"),
                tr("desks.caisse.desk.msg_select_bon_body"),
            )
            return

        order_snapshot = dict(self._selected_order)
        order_id = int(order_snapshot["Order_ID"])
        order_num = str(order_snapshot["Order_Number"])
        orig_type = str(order_snapshot.get("Bond_Type") or "BON_CREDIT").upper()
        client_name = str(order_snapshot.get("Client_Name") or "Client")
        tot = float(order_snapshot.get("Total_Amount_TTC") or 0.0)
        prior_debt = float(order_snapshot.get("Current_Debt") or 0.0)
        credit_limit = float(order_snapshot.get("Credit_Limit") or 500000.0)

        dp_cash = self._parse_cash_input()
        dp_wallet = self._get_wallet_deduction()
        status_upper = str(order_snapshot.get("Status") or "").upper()
        if (
            status_upper == "CONFIRMED_PENDING_PAYMENT"
            and tot > 0.01
            and (dp_cash + dp_wallet) >= (tot - 0.01)
        ):
            self._target_bond_type = "BON_C"
            return self._finalize_bon_c()

        rem_credit = max(0.0, tot - dp_cash - dp_wallet)

        modal = AdminAuthModal(
            client_name=client_name,
            requested_amount=rem_credit,
            prior_debt=prior_debt,
            credit_limit=credit_limit,
            data_manager=self.data_manager,
            parent=self,
        )
        if modal.exec() == QDialog.Accepted and modal.approved:
            pay_method = self.selected_payment_method()
            try:
                if self.data_manager and hasattr(self.data_manager, "bonds"):
                    uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                    cr_kwargs = {
                        "order_id": order_id,
                        "cashier_user_id": uid,
                        "cash_session_id": _resolve_active_cash_session_id(self.data_manager, uid),
                        "admin_user_id": modal.admin_user_id,
                        "admin_pin_or_pwd": modal.admin_secret,
                        "downpayment_cash": Decimal(str(dp_cash)),
                        "downpayment_wallet": Decimal(str(dp_wallet)),
                        "payment_method": pay_method,
                    }
                    if dp_wallet > 0 and self._custom_wallet_source in ("REAL", "VIRTUAL"):
                        cr_kwargs["wallet_source"] = self._custom_wallet_source
                    if orig_type != "BON_CREDIT":
                        cr_kwargs["target_bond_type"] = "BON_CREDIT"
                    self.data_manager.bonds.authorize_bon_credit(**cr_kwargs)
                self._persist_bring_up_flag(self._selected_order, uid)
                self.orderSettled.emit(order_num, "BON_CREDIT_APPROVED")
                self._maybe_print_settled_bon(order_snapshot, "BON_CREDIT", dp_cash + dp_wallet, rem_credit)
                QMessageBox.information(
                    self,
                    tr("desks.caisse.desk.msg_credit_ok_title"),
                    tr(
                        "desks.caisse.desk.msg_credit_ok_body",
                        order_num=order_num,
                        downpayment=format_money(dp_cash + dp_wallet),
                        credit=format_money(rem_credit),
                    ),
                )
                self.refresh_queue()
                self.focus_scan_input()
            except Exception as err:
                QMessageBox.critical(self, tr("desks.caisse.desk.msg_credit_err_title"), str(err))

    # =========================================================================
    # 3. BON DE LIVRAISON (توصيل مع تسبيق واستكمال بعد التوصيل)
    # =========================================================================

    def _handle_bon_livraison(self) -> None:
        if not self._selected_order:
            QMessageBox.warning(
                self,
                tr("desks.caisse.desk.msg_select_required_title"),
                tr("desks.caisse.desk.msg_select_bon_body"),
            )
            return

        order_snapshot = dict(self._selected_order)
        self._ensure_livraison_delivery_mode(order_snapshot)
        order_id = int(order_snapshot["Order_ID"])
        order_num = str(order_snapshot["Order_Number"])
        orig_type = str(order_snapshot.get("Bond_Type") or "BON_LIVRAISON").upper()
        status = str(order_snapshot.get("Status") or "")
        w_ded = self._get_wallet_deduction()
        cash_val = self._parse_cash_input()
        pay_method = self.selected_payment_method()

        try:
            uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
            if status in ("DISPATCHED_PENDING_COD", "APPROVED_LIVRAISON_PENDING_DISPATCH", "PARTIALLY_DISPATCHED"):
                if self.data_manager and hasattr(self.data_manager, "bonds"):
                    inv_id = int(order_snapshot.get("Invoice_ID") or order_id)
                    self.data_manager.bonds.settle_bon_livraison_cod(
                        invoice_id=inv_id,
                        cashier_user_id=uid,
                        cash_session_id=_resolve_active_cash_session_id(self.data_manager, uid),
                        collected_cash=Decimal(str(cash_val)),
                        payment_method=pay_method,
                    )
                self._persist_bring_up_flag(self._selected_order, uid)
                self.orderSettled.emit(order_num, "BON_LIVRAISON_COD_SETTLED")
                tot_ttc = float(order_snapshot.get("Total_Amount_TTC") or 0.0)
                self._maybe_print_settled_bon(order_snapshot, "BON_LIVRAISON", tot_ttc, 0.0)
                QMessageBox.information(
                    self,
                    tr("desks.caisse.desk.msg_bl_cod_settled_title"),
                    tr("desks.caisse.desk.msg_bl_cod_settled_body", order_num=order_num),
                )
            else:
                tot_ttc = float(order_snapshot.get("Total_Amount_TTC") or 0.0)
                if tot_ttc > 0.01 and (cash_val + w_ded) >= (tot_ttc - 0.01):
                    self._target_bond_type = "BON_C"
                    return self._finalize_bon_c()
                if tot_ttc > 0.0 and (cash_val + w_ded) <= 0:
                    QMessageBox.warning(
                        self,
                        tr("desks.caisse.desk.msg_bl_advance_req_title"),
                        tr("desks.caisse.desk.msg_bl_advance_req_body"),
                    )
                    return
                adv_res = {}
                if self.data_manager and hasattr(self.data_manager, "bonds"):
                    bl_kwargs = {
                        "order_id": order_id,
                        "cashier_user_id": uid,
                        "cash_session_id": _resolve_active_cash_session_id(self.data_manager, uid),
                        "advance_cash": Decimal(str(cash_val)),
                        "advance_wallet": Decimal(str(w_ded)),
                        "payment_method": pay_method,
                    }
                    if w_ded > 0 and self._custom_wallet_source in ("REAL", "VIRTUAL"):
                        bl_kwargs["wallet_source"] = self._custom_wallet_source
                    if orig_type != "BON_LIVRAISON":
                        bl_kwargs["target_bond_type"] = "BON_LIVRAISON"
                    adv_res = self.data_manager.bonds.validate_bon_livraison_advance(**bl_kwargs) or {}
                self._persist_bring_up_flag(self._selected_order, uid)
                self.orderSettled.emit(order_num, "BON_LIVRAISON_ADVANCE")
                paid_eff = float(adv_res.get("advance_paid", min(tot_ttc, cash_val + w_ded)))
                change_due = float(adv_res.get("change_due", max(0.0, (cash_val + w_ded) - tot_ttc)))
                _eff_bt_adv = str(adv_res.get("bond_type") or ("BON_C" if (tot_ttc > 0.01 and (tot_ttc - paid_eff) <= 0.01) else "BON_LIVRAISON")).upper()
                self._maybe_print_settled_bon(
                    order_snapshot,
                    _eff_bt_adv,
                    paid_eff,
                    max(0.0, tot_ttc - paid_eff),
                )
                change_txt = (
                    tr("desks.caisse.desk.msg_bl_advance_ok_change", change=format_money(change_due))
                    if change_due > 0.01
                    else ""
                )
                QMessageBox.information(
                    self,
                    tr("desks.caisse.desk.msg_bl_advance_ok_title"),
                    tr(
                        "desks.caisse.desk.msg_bl_advance_ok_body",
                        paid=format_money(paid_eff),
                        order_num=order_num,
                        change_txt=change_txt,
                    ),
                )
            self.refresh_queue()
            self.focus_scan_input()
        except Exception as err:
            QMessageBox.critical(self, tr("desks.caisse.desk.msg_bl_err_title"), str(err))

    def _handle_bon_livraison_cod_later(self) -> None:
        """Validates a Paiement à la livraison with 0 DA upfront (100% payment upon home delivery)."""
        if not self._selected_order:
            return
        if self._parse_cash_input() > 0.009 or self._get_wallet_deduction() > 0.009:
            QMessageBox.warning(
                self,
                tr("desks.caisse.desk.cod_later_blocked_title"),
                tr("desks.caisse.desk.btn_cod_later_disabled_tip"),
            )
            self._sync_cod_later_button_state()
            return
        order_snapshot = dict(self._selected_order)
        self._ensure_livraison_delivery_mode(order_snapshot)
        order_id = int(order_snapshot["Order_ID"])
        order_num = str(order_snapshot["Order_Number"])
        orig_type = str(order_snapshot.get("Bond_Type") or "BON_LIVRAISON").upper()
        try:
            uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
            if self.data_manager and hasattr(self.data_manager, "bonds"):
                bl_later_kwargs = {
                    "order_id": order_id,
                    "cashier_user_id": uid,
                    "cash_session_id": _resolve_active_cash_session_id(self.data_manager, uid),
                    "advance_cash": Decimal("0.00"),
                    "advance_wallet": Decimal("0.00"),
                }
                if orig_type != "BON_LIVRAISON":
                    bl_later_kwargs["target_bond_type"] = "BON_LIVRAISON"
                self.data_manager.bonds.validate_bon_livraison_advance(**bl_later_kwargs)
            self._persist_bring_up_flag(self._selected_order, uid)
            self.orderSettled.emit(order_num, "BON_LIVRAISON_COD_DEFERRED")
            tot_ttc = float(order_snapshot.get("Total_Amount_TTC") or 0.0)
            self._maybe_print_settled_bon(order_snapshot, "BON_LIVRAISON", 0.0, tot_ttc)
            QMessageBox.information(
                self,
                tr("desks.caisse.desk.msg_bl_cod_later_ok_title"),
                tr("desks.caisse.desk.msg_bl_cod_later_ok_body", order_num=order_num),
            )
            self.refresh_queue()
            self.focus_scan_input()
        except Exception as err:
            QMessageBox.critical(self, tr("desks.caisse.desk.msg_bl_err_title"), str(err))

    # =========================================================================
    # 4. VERSEMENT (إيداع مالي فعلي) & 5. BON DE RETOUR (رصيد افتراضي)
    # =========================================================================

    def _open_versement_dialog(self) -> None:
        cid_default = None
        if self._selected_order:
            try:
                cid_default = int(self._selected_order.get("Client_ID") or 0) or None
            except Exception:
                cid_default = None

        dlg = VersementDialog(self.data_manager, default_client_id=cid_default, parent=self)
        if dlg.exec() == QDialog.Accepted and dlg.result_data:
            res = dlg.result_data
            amt = float(res.get("deposit_amount", 0.0))
            cid = res.get("client_id")
            new_bal = float(res.get("new_wallet_balance", 0.0))
            QMessageBox.information(
                self,
                tr("desks.caisse.desk.msg_versement_saved_title"),
                tr(
                    "desks.caisse.desk.msg_versement_saved_body",
                    amount=format_money(amt),
                    client_id=cid,
                    balance=format_money(new_bal),
                ),
            )
            self._on_order_selected()
            if hasattr(self, "recent_bons_hub") and self.recent_bons_hub is not None:
                self.recent_bons_hub.refresh_caisse_status()

    def _refresh_cheques_due_badge(self) -> None:
        """Update Caisse Chèques button with amber alert count if any cheque is due today/overdue."""
        btn = getattr(self, "btn_cheques_tracker", None)
        db = getattr(self.data_manager, "db", None)
        if btn is None or db is None:
            return
        try:
            from database.cheque_manager import count_due_cheques
            due = count_due_cheques(db)
        except Exception:
            due = 0
        if due > 0:
            btn.setText(f"💳 الشيكات ({due} مستحقة!)")
            btn.setStyleSheet("""
                QPushButton#BtnChequesTracker {
                    background-color: #FEF3C7;
                    color: #92400E;
                    border: 1.5px solid #D97706;
                    border-radius: 7px;
                    padding: 0 12px;
                    font-size: 12px;
                    font-weight: 900;
                }
                QPushButton#BtnChequesTracker:hover { background-color: #FDE68A; }
            """)
        else:
            btn.setText("💳 الشيكات / Chèques")
            btn.setStyleSheet("""
                QPushButton#BtnChequesTracker {
                    background-color: #FFFFFF;
                    color: #1E40AF;
                    border: 1.5px solid #93C5FD;
                    border-radius: 7px;
                    padding: 0 12px;
                    font-size: 12px;
                    font-weight: 800;
                }
                QPushButton#BtnChequesTracker:hover { background-color: #EFF6FF; }
                QPushButton#BtnChequesTracker:pressed { background-color: #DBEAFE; }
            """)

    def _open_cheques_dialog(self) -> None:
        from ui.widgets.versement.cheques_dialog import ChequesDialog
        sess_id = getattr(self, "_active_session_id", None) or getattr(self, "cash_session_id", None)
        dlg = ChequesDialog(self.data_manager, cash_session_id=sess_id, parent=self)
        dlg.exec()
        self._refresh_cheques_due_badge()
        self._on_order_selected()
        if hasattr(self, "recent_bons_hub") and self.recent_bons_hub is not None:
            self.recent_bons_hub.refresh_caisse_status()

    def _open_route_planner_from_caisse(self) -> None:
        from ui.widgets.appliance_desks.route_planner_dialog import RoutePlannerDialog
        orders: List[Dict[str, Any]] = []
        transporters: List[Dict[str, Any]] = []
        if self.data_manager is not None and hasattr(self.data_manager, "bonds"):
            try:
                raw_orders = self.data_manager.bonds.get_dispatch_order_queue(include_completed=True) or []
            except TypeError:
                raw_orders = self.data_manager.bonds.get_dispatch_order_queue() or []
            except Exception:
                raw_orders = []
            # Match Sortie Magasin filter identically so both screens show the EXACT same routes
            orders = [
                o for o in raw_orders
                if str(o.get("Bond_Type") or "").upper() != "BON_VERSEMENT"
            ]
            if hasattr(self.data_manager.bonds, "get_transporters"):
                try:
                    transporters = list(self.data_manager.bonds.get_transporters(active_only=True) or [])
                except Exception:
                    transporters = []
            elif hasattr(self.data_manager, "transporters") and hasattr(self.data_manager.transporters, "get_all_transporters"):
                try:
                    transporters = list(self.data_manager.transporters.get_all_transporters() or [])
                except Exception:
                    transporters = []
        dlg = RoutePlannerDialog(
            orders=orders,
            data_manager=self.data_manager,
            transporters=transporters,
            parent=self,
        )
        dlg.exec()

    def _open_warehouse_tasks_from_caisse(self) -> None:
        from ui.widgets.appliance_desks.warehouse_task_dialog import WarehouseTaskDialog
        dlg = WarehouseTaskDialog(data_manager=self.data_manager, parent=self)
        dlg.exec()

    def _open_admin_drivers_map_from_caisse(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from api.driver_portal import get_lan_ip
        QDesktopServices.openUrl(QUrl(f"http://{get_lan_ip()}:8787/admin/drivers-map"))

    def _open_retour_dialog(self) -> None:
        dlg = BonRetourDialog(self.data_manager, self)
        if dlg.exec() == QDialog.Accepted and dlg.result_data:
            r = dlg.result_data
            QMessageBox.information(
                self,
                tr("desks.caisse.desk.msg_retour_ok_title"),
                tr(
                    "desks.caisse.desk.msg_retour_ok_body",
                    bond_no=r.get("return_bond_number"),
                    amount=format_money(float(r.get("credited_virtual_amount", 0.0))),
                ),
            )
            self._on_order_selected()

    def _show_client_wallet_dialog(self) -> None:
        """Opens the modal dialog displaying the client's Versement and Virtual Credit Wallet balance."""
        cid = None
        if self._selected_order:
            try:
                cid = int(self._selected_order.get("Client_ID") or 0) or None
            except Exception:
                cid = None

        dlg = ClientWalletDialog(data_manager=self.data_manager, parent=self, default_client_id=cid)
        dlg.exec()
        if self._selected_order:
            self._on_order_selected()
