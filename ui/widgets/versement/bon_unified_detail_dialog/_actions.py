# -*- coding: utf-8 -*-
"""Print, PDF export, delivery edit, retour, and cancel/delete actions mixin."""

from PySide6.QtWidgets import QDialog, QMessageBox

from i18n import is_rtl, tr
from ..bon_money_choice_dialog import BonMoneyChoiceDialog


class _UnifiedBonActionsMixin:
    """Handles bon print/PDF, delivery edit dialog, retour dialog, and unified cancellation."""

    def _print_bon(self) -> None:
        from ui.widgets.appliance_desks.bon_pdf_export import print_bon_directly

        payload = dict(self._order_full)
        payload["Amount_Paid_So_Far"] = self._total_paid
        payload["Amount_Remaining_Credit"] = max(0.0, float(payload.get("Total_Amount_TTC") or 0.0) - self._total_paid)
        payload["Amount_Surplus"] = max(0.0, self._total_paid - float(payload.get("Total_Amount_TTC") or 0.0))
        print_bon_directly(self.data_manager, payload, parent_widget=self)

    def _export_pdf(self) -> None:
        from ui.widgets.appliance_desks.bon_pdf_export import export_order_bon_to_pdf

        payload = dict(self._order_full)
        payload["Amount_Paid_So_Far"] = self._total_paid
        payload["Amount_Remaining_Credit"] = max(0.0, float(payload.get("Total_Amount_TTC") or 0.0) - self._total_paid)
        payload["Amount_Surplus"] = max(0.0, self._total_paid - float(payload.get("Total_Amount_TTC") or 0.0))
        export_order_bon_to_pdf(self.data_manager, payload, parent_widget=self)

    def _open_delivery_edit_from_hub(self) -> None:
        if self.read_only or not self.data_manager:
            return
        try:
            from ui.widgets.versement.bon_delivery_edit_dialog import (
                BonDeliveryEditDialog,
                check_delivery_edit_lock,
            )
            merged = dict(self.bon_data or {})
            merged.update(self._order_full or {})
            lock_msg = check_delivery_edit_lock(
                getattr(self.data_manager, "db", None),
                int(self.order_id or 0),
                merged,
            )
            if lock_msg:
                QMessageBox.warning(
                    self,
                    "تعديل التوصيل مقفول" if is_rtl() else "Livraison verrouillée",
                    lock_msg,
                )
                return
            dlg = BonDeliveryEditDialog(
                data_manager=self.data_manager,
                order_data=merged,
                total_paid=self._total_paid,
                parent=self,
            )
            if dlg.exec() == QDialog.Accepted and dlg.has_changes:
                self.has_changes = True
                self._reload_bon_state(preserve_lines=True)
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))

    def _open_retour_from_hub(self) -> None:
        if not self.data_manager:
            return
        if str(self._order_full.get("Status") or "").upper() == "CANCELLED":
            return
        try:
            from ui.widgets.appliance_desks.cashier_desk_view import BonRetourDialog
            inv_id = int(self._order_full.get("Invoice_ID") or 0) or None
            if not inv_id and self.order_id and hasattr(self.data_manager, "db"):
                try:
                    with self.data_manager.db.get_db_connection() as conn:
                        cur = conn.cursor()
                        cur.execute(
                            "SELECT Invoice_ID FROM Sales_Invoices WHERE Order_ID = %s ORDER BY Invoice_ID DESC LIMIT 1",
                            (int(self.order_id),),
                        )
                        row = cur.fetchone()
                        if row and row[0]:
                            inv_id = int(row[0])
                        cur.close()
                except Exception:
                    inv_id = None
            merged = dict(self.bon_data or {})
            merged.update(self._order_full or {})
            dlg = BonRetourDialog(
                self.data_manager,
                self,
                order_data=merged,
                bon_lines=list(self._bon_lines or []),
                invoice_id=inv_id,
            )
            if dlg.exec() == QDialog.Accepted:
                self.has_changes = True
                self._reload_bon_state()
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))

    def _delete_bon(self) -> None:
        if self.read_only or not self._bonds_mgr:
            return
        from ui.widgets.versement.bon_delivery_edit_dialog import check_delivery_edit_lock
        lock_msg = check_delivery_edit_lock(
            getattr(self.data_manager, "db", None),
            int(self.order_id or 0),
            self._order_full or self.bon_data,
        )
        if lock_msg:
            QMessageBox.warning(
                self,
                "حذف البون مقفول" if is_rtl() else "Suppression verrouillée",
                lock_msg,
            )
            return

        from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal
        tot_amt = float(self._order_full.get("Total_Amount_TTC") or self._total_paid or 0.0)
        modal = AdminAuthModal(
            data_manager=self.data_manager,
            client_name=str(self._order_full.get("Client_Name") or ""),
            requested_amount=self._total_paid if self._total_paid > 0.01 else tot_amt,
            credit_limit=0.0,
            prior_debt=0.0,
            parent=self,
            window_title="Autorisation Administrateur — Suppression / Annulation de Bon",
            header_title="Validation Administrateur Requise (Annulation / Suppression de Bon)",
            amount_label="Montant encaissé :" if self._total_paid > 0.01 else "Montant du Bon :",
            confirm_text="Autoriser l’annulation",
            show_credit_limit=False,
        )
        if modal.exec() != QDialog.Accepted:
            return
        uid = int(getattr(modal, "admin_user_id", None) or self.current_user.get("User_ID") or 1)
        money_action = "NONE"
        reason = ""
        return_condition = "GOOD"
        refund_method = "Cash"
        if self._total_paid > 0.01:
            choice = BonMoneyChoiceDialog(
                order_number=self._ord_num,
                amount=self._total_paid,
                context_mode="DELETE",
                client_name=str(self._order_full.get("Client_Name") or ""),
                parent=self,
            )
            if choice.exec() != QDialog.Accepted:
                return
            money_action = choice.chosen_action or "NONE"
            reason = choice.reason_text or ""
            return_condition = getattr(choice, "return_condition", "GOOD") or "GOOD"
            refund_method = getattr(choice, "refund_method", "Cash") or "Cash"
        else:
            confirm = QMessageBox.question(
                self,
                tr("desks.caisse.recent_bons.act_cancel_refund"),
                tr("desks.caisse.unified.confirm_delete_bon", order_num=self._ord_num),
                QMessageBox.Yes | QMessageBox.No,
            )
            if confirm != QMessageBox.Yes:
                return

        try:
            try:
                self._bonds_mgr.cancel_or_delete_bon_unified(
                    order_id=self.order_id,
                    user_id=uid,
                    money_action=money_action,
                    reason=reason or f"Suppression {self._ord_num}",
                    return_condition=return_condition,
                    refund_method=refund_method,
                )
            except TypeError:
                self._bonds_mgr.cancel_or_delete_bon_unified(
                    order_id=self.order_id,
                    user_id=uid,
                    money_action=money_action,
                    reason=reason or f"Suppression {self._ord_num}",
                )
            self.has_changes = True
            self.was_deleted = True
            self.accept()
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))
