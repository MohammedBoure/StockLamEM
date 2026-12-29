# -*- coding: utf-8 -*-
"""Row selection and dialog action mixin for BonPaymentsWorkspaceWidget."""

from typing import Any, Dict

from PySide6.QtWidgets import QDialog

from i18n import tr
from ..bon_payments_dialogs import BonPaymentAddDialog, BonPaymentsManageDialog
from ..bon_products_edit_dialog import BonProductsEditDialog



class _WorkspaceActionsMixin:
    """Handles stage bar selection sync, double-click, add/manage payment, PC PDF export, and product edit."""

    def _on_bon_selection_changed(self) -> None:
        if not hasattr(self, "stage_bar"):
            return
        row = self.bons_table.currentRow()
        if 0 <= row < len(self._filtered_bons):
            self.stage_bar.update_from_bon(self._filtered_bons[row])
        else:
            self.stage_bar.clear()

    def _on_row_double_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._filtered_bons):
            bon = self._filtered_bons[row]
            if self.read_only:
                from ui.widgets.versement.bon_unified_detail_dialog import BonUnifiedDetailDialog

                dlg = BonUnifiedDetailDialog(
                    data_manager=self.data_manager,
                    bon_data=bon,
                    current_user=self.current_user,
                    read_only=True,
                    initial_tab=0,
                    parent=self,
                )
                dlg.exec()
                if getattr(dlg, "has_changes", False):
                    self.refresh_bons()
                    self.paymentUpdated.emit(int(bon.get("Order_ID") or 0))
                return
            self.open_manage_payments_for_bon(bon)

    def open_add_payment_for_bon(self, bon_data: Dict[str, Any]) -> bool:
        add_title = tr(self._add_dialog_title_key) if self._add_dialog_title_key else self._add_dialog_title
        dlg = BonPaymentAddDialog(
            data_manager=self.data_manager,
            bon_data=bon_data,
            current_user=self.current_user,
            dialog_title=add_title,
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted:
            order_id = int(bon_data.get("Order_ID") or 0)
            self.refresh_bons()
            self.paymentUpdated.emit(order_id)
            res = getattr(dlg, "result_data", None) or {}
            if (
                self.bond_type == "BON_VERSEMENT"
                and float(res.get("remaining_amount") if res.get("remaining_amount") is not None else 1.0) <= 0.01
            ):
                from PySide6.QtWidgets import QMessageBox
                reply = QMessageBox.question(
                    self,
                    tr("versement.workspace.msg_pc_title"),
                    tr(
                        "versement.workspace.msg_pc_body",
                        order_ref=bon_data.get("Order_Number") or order_id,
                    ),
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.Yes,
                )
                if reply == QMessageBox.Yes:
                    self.export_pc_pdf_for_bon(bon_data)
            return True
        return False

    def export_pc_pdf_for_bon(self, bon_data: Dict[str, Any]) -> None:
        """Exports a completed Versement bon directly as a Paiement Complet (PC) PDF."""
        from ui.widgets.appliance_desks.bon_pdf_export import export_order_bon_to_pdf
        pc_payload = dict(bon_data or {})
        pc_payload["Bond_Type"] = "BON_C"
        export_order_bon_to_pdf(self.data_manager, pc_payload, parent_widget=self)

    def open_manage_payments_for_bon(self, bon_data: Dict[str, Any]) -> bool:
        order_id = int(bon_data.get("Order_ID") or 0)
        manage_title = tr(self._manage_dialog_title_key) if self._manage_dialog_title_key else self._manage_dialog_title
        dlg = BonPaymentsManageDialog(
            data_manager=self.data_manager,
            order_id=order_id,
            current_user=self.current_user,
            dialog_title=manage_title,
            parent=self,
        )
        dlg.exec()
        if dlg.has_changes:
            self.refresh_bons()
            self.paymentUpdated.emit(order_id)
            return True
        return False

    def open_edit_products_for_bon(self, bon_data: Dict[str, Any]) -> bool:
        order_id = int(bon_data.get("Order_ID") or 0)
        dlg = BonProductsEditDialog(
            data_manager=self.data_manager,
            bon_data=bon_data,
            current_user=self.current_user,
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted and dlg.has_changes:
            self.refresh_bons()
            self.paymentUpdated.emit(order_id)
            return True
        return False
