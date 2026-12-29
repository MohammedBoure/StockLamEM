# -*- coding: utf-8 -*-
"""Dialogs, voiding, and CSV export actions mixin for TreasuryTab."""

import csv
from typing import Any, Dict

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

from i18n import tr
from ui.formatting import format_money
from ..treasury_accounts_dialog import TreasuryAccountsDialog
from ..treasury_dialogs import (
    TreasuryMovementDetailsDialog,
    TreasuryOperationDialog,
    TreasuryTransferDialog,
    _resolve_treasury_manager,
)



class _TreasuryActionsMixin:
    """Opens movement details, manual operations, transfers, accounts manager, and CSV export."""

    def _on_row_double_clicked(self, row: int, _col: int) -> None:
        movs = self._snapshot.get("movements") or []
        if 0 <= row < len(movs):
            self._open_details(movs[row])

    def _open_details(self, movement: Dict[str, Any]) -> None:
        dlg = TreasuryMovementDetailsDialog(movement, parent=self)
        dlg.exec()

    def _cancel_manual_movement(self, movement: Dict[str, Any]) -> None:
        mov_id = movement.get("movement_id")
        if mov_id is None or self._treasury_mgr is None:
            return
        code = str(movement.get("movement_code") or f"#{mov_id}")
        amt = float(movement.get("amount") or 0.0)

        from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal
        modal = AdminAuthModal(
            data_manager=self.data_manager,
            client_name=str(movement.get("label") or movement.get("category") or code),
            requested_amount=amt,
            credit_limit=0.0,
            prior_debt=0.0,
            parent=self,
            window_title="Autorisation Administrateur — Annulation Trésorerie",
            header_title="Validation Administrateur Requise (Annulation mouvement caisse)",
            amount_label="Montant mouvement :",
            confirm_text="Autoriser l’annulation",
            show_credit_limit=False,
        )
        if modal.exec() != QDialog.Accepted:
            return
        authorized_uid = int(getattr(modal, "admin_user_id", None) or 0)

        reply = QMessageBox.question(
            self,
            tr("treasury.msg_cancel_title"),
            tr("treasury.msg_cancel_body", code=code, amount=format_money(amt)),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        try:
            uid = authorized_uid or (int(self.current_user.get("User_ID") or 1) if isinstance(self.current_user, dict) else 1)
            self._treasury_mgr.cancel_manual_movement(int(mov_id), user_id=uid)
            self.refresh_data()
            self.movementRecorded.emit()
        except Exception as exc:
            QMessageBox.critical(self, tr("treasury.msg_cancel_err_title"), str(exc))

    def _balances_lookup(self) -> Dict[str, float]:
        merged = dict(self._snapshot.get("balances_by_method") or {})
        merged.update(self._snapshot.get("balances_by_account") or {})
        return merged

    def open_operation_dialog(self, direction: str = "IN", default_method: str = "Cash") -> bool:
        dlg = TreasuryOperationDialog(
            data_manager=self.data_manager,
            direction=direction,
            balances_by_method=self._balances_lookup(),
            current_user=self.current_user,
            default_method=default_method,
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted:
            self.refresh_data()
            self.movementRecorded.emit()
            return True
        return False

    def open_transfer_dialog(self) -> bool:
        dlg = TreasuryTransferDialog(
            data_manager=self.data_manager,
            balances_by_method=self._balances_lookup(),
            current_user=self.current_user,
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted:
            self.refresh_data()
            self.movementRecorded.emit()
            return True
        return False

    def open_accounts_dialog(self) -> bool:
        if self._treasury_mgr is None:
            self._treasury_mgr = _resolve_treasury_manager(self.data_manager)
        if self._treasury_mgr is None:
            return False
        dlg = TreasuryAccountsDialog(
            treasury_mgr=self._treasury_mgr,
            balances_by_account=self._snapshot.get("balances_by_account"),
            parent=self,
        )
        dlg.exec()
        if dlg.changed:
            self.refresh_data()
            self.accountsUpdated.emit()
            return True
        return False

    def export_csv(self) -> None:
        movs = list(self._snapshot.get("movements") or [])
        if not movs:
            QMessageBox.information(self, tr("treasury.export_title"), tr("treasury.export_empty"))
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("treasury.export_save_title"),
            f"tresorerie_{QDate.currentDate().toString('yyyyMMdd')}.csv",
            tr("treasury.export_filter"),
        )
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as fh:
                writer = csv.writer(fh, delimiter=";")
                writer.writerow([
                    tr("treasury.col_dt"),
                    tr("treasury.col_ref"),
                    tr("treasury.col_dir"),
                    tr("treasury.col_mode"),
                    tr("treasury.col_cat"),
                    tr("treasury.col_motif"),
                    tr("treasury.col_amount"),
                    tr("treasury.col_balance"),
                    tr("treasury.col_operator"),
                ])
                for m in movs:
                    amt = float(m.get("amount") or 0.0)
                    signed = amt if m.get("direction") == "IN" else -amt
                    writer.writerow(
                        [
                            m.get("timestamp", ""),
                            m.get("reference") or m.get("movement_code") or "",
                            m.get("direction", ""),
                            m.get("payment_account_name") or m.get("payment_method", ""),
                            m.get("category", ""),
                            m.get("reason", ""),
                            m.get("counterparty", ""),
                            f"{signed:.2f}",
                            f"{float(m.get('display_balance_after') or 0.0):.2f}",
                            m.get("operator", ""),
                        ]
                    )
            QMessageBox.information(self, tr("treasury.export_title"), tr("treasury.export_ok", path=path))
        except Exception as exc:
            QMessageBox.critical(self, tr("treasury.export_err_title"), str(exc))
