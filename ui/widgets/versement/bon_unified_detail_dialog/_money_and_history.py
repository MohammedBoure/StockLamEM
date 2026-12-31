# -*- coding: utf-8 -*-
"""Money/payments and audit history tabs mixin for BonUnifiedDetailDialog."""

from decimal import Decimal
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QDialog, QInputDialog, QMessageBox, QPushButton, QTableWidgetItem

from i18n import is_rtl, tr
from ui.formatting import format_money_ltr
from ..bon_money_choice_dialog import BonMoneyChoiceDialog
from ..bon_payments_dialogs import BonPaymentAddDialog
from ..bon_revision_dialogs import BonStageSnapshotDialog


class _UnifiedBonMoneyHistoryMixin:
    """Renders Money tab, handles payment/refund/avoir actions, and renders History snapshots."""

    def _render_money_tab(self) -> None:
        if not hasattr(self, "money_table"):
            return
        tot = float(self._order_full.get("Total_Amount_TTC") or self.bon_data.get("Total_Amount_TTC") or 0.0)
        rem = max(0.0, round(tot - self._total_paid, 2))
        surplus = max(0.0, round(self._total_paid - tot, 2))

        self.lbl_m_total.setText(f"{tr('desks.caisse.recent_bons.headers.total')}\n{format_money_ltr(tot, currency='DA')}")
        self.lbl_m_paid.setText(f"{tr('desks.caisse.recent_bons.headers.paid')}\n{format_money_ltr(self._total_paid, currency='DA')}")
        if surplus > 0.01:
            self.lbl_m_balance.setText(tr("desks.caisse.unified.kpi_surplus", amount=format_money_ltr(surplus)))
            self.lbl_m_balance.setStyleSheet(
                "background:#DCFCE7; color:#15803D; border:1px solid #86EFAC; border-radius:8px; padding:10px; font-size:13.5px; font-weight:800;"
            )
        else:
            self.lbl_m_balance.setText(f"{tr('desks.caisse.recent_bons.headers.remaining')}\n{format_money_ltr(rem, currency='DA')}")
            self.lbl_m_balance.setStyleSheet(
                "background:#FEF3C7; color:#B45309; border:1px solid #FDE68A; border-radius:8px; padding:10px; font-size:13.5px; font-weight:800;"
            )

        if hasattr(self, "btn_refund_or_avoir"):
            can_refund = self._total_paid > 0.01
            self.btn_refund_or_avoir.setEnabled(can_refund)
            self.btn_refund_or_avoir.setToolTip(
                ""
                if can_refund
                else (
                    "لا يوجد مبلغ مدفوع بعد لإرجاعه أو تحويله إلى Avoir"
                    if is_rtl()
                    else "Aucun montant encaissé à rembourser ou convertir en avoir"
                )
            )

        self.money_table.setRowCount(0)
        for row_idx, entry in enumerate(self._payments):
            self.money_table.insertRow(row_idx)
            amt = float(entry.get("amount") or 0.0)
            self.money_table.setItem(row_idx, 0, QTableWidgetItem(str(entry.get("payment_date") or "")))
            self.money_table.setItem(row_idx, 1, QTableWidgetItem(str(entry.get("entry_type") or "")))
            self.money_table.setItem(row_idx, 2, QTableWidgetItem(str(entry.get("payment_method") or "")))
            it_a = QTableWidgetItem(format_money_ltr(amt, currency="DA"))
            it_a.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_a.setForeground(QColor("#15803D" if amt >= 0 else "#DC2626"))
            self.money_table.setItem(row_idx, 3, it_a)
            self.money_table.setItem(row_idx, 4, QTableWidgetItem(str(entry.get("notes") or "")))

    def _on_add_payment(self) -> None:
        if self.read_only:
            return
        payload = dict(self._order_full)
        payload["Total_Paid"] = self._total_paid
        payload["Remaining_Amount"] = max(0.0, float(payload.get("Total_Amount_TTC") or 0.0) - self._total_paid)
        dlg = BonPaymentAddDialog(
            data_manager=self.data_manager,
            bon_data=payload,
            current_user=self.current_user,
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted:
            self.has_changes = True
            self._reload_bon_state()

    def _on_refund_or_avoir(self) -> None:
        if self.read_only or not self._bonds_mgr or not hasattr(self._bonds_mgr, "record_bon_money_adjustment"):
            return
        tot = float(self._order_full.get("Total_Amount_TTC") or 0.0)
        surplus = max(0.0, round(self._total_paid - tot, 2))
        default_amt = surplus if surplus > 0.01 else self._total_paid
        if default_amt <= 0.01:
            return

        from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal
        modal = AdminAuthModal(
            data_manager=self.data_manager,
            client_name=str(self._order_full.get("Client_Name") or ""),
            requested_amount=default_amt,
            credit_limit=0.0,
            prior_debt=0.0,
            parent=self,
            window_title=tr("versement.unified.admin_auth_window_title"),
            header_title=tr("versement.unified.admin_auth_header_title"),
            amount_label=tr("versement.unified.admin_auth_amount_label"),
            confirm_text=tr("versement.unified.admin_auth_confirm"),
            show_credit_limit=False,
        )
        if modal.exec() != QDialog.Accepted:
            return
        authorized_uid = int(getattr(modal, "admin_user_id", None) or 0)

        amt_val, ok = QInputDialog.getDouble(
            self,
            tr("versement.unified.prompt_refund_title"),
            tr("desks.caisse.unified.prompt_money_amount", max_amt=format_money_ltr(self._total_paid)),
            default_amt,
            0.01,
            max(default_amt, self._total_paid),
            2,
        )
        if not ok or amt_val <= 0.0:
            return

        choice = BonMoneyChoiceDialog(
            order_number=self._ord_num,
            amount=amt_val,
            context_mode="SURPLUS" if surplus > 0.01 else "DELETE",
            client_name=str(self._order_full.get("Client_Name") or ""),
            parent=self,
        )
        if choice.exec() != QDialog.Accepted or choice.chosen_action not in ("REFUND_CAISSE", "CLIENT_AVOIR"):
            return

        uid = authorized_uid or int(self.current_user.get("User_ID") or 1)
        try:
            self._bonds_mgr.record_bon_money_adjustment(
                order_id=self.order_id,
                user_id=uid,
                action=choice.chosen_action,
                amount=Decimal(str(amt_val)).quantize(Decimal("0.01")),
                payment_method=getattr(choice, "refund_method", "Cash") or "Cash",
                reason=choice.reason_text or f"Ajustement manuel {self._ord_num}",
            )
            self.has_changes = True
            self._reload_bon_state()
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))

    def _open_history_snapshot(self, row_idx: int) -> None:
        if 0 <= row_idx < len(self._history_rows):
            h = self._history_rows[row_idx]
            cur_rev = str(self._order_full.get("Current_Revision_Code") or "").strip()
            row_rev = str(h.get("Revision_Code") or "").strip()
            is_cur = bool(cur_rev and row_rev == cur_rev)
            dlg = BonStageSnapshotDialog(h, is_current_revision=is_cur, parent=self)
            dlg.exec()

    def _render_history_tab(self) -> None:
        if not hasattr(self, "hist_table"):
            return
        cur_rev = str(self._order_full.get("Current_Revision_Code") or "").strip()
        self.hist_table.setRowCount(0)
        for row_idx, h in enumerate(self._history_rows):
            self.hist_table.insertRow(row_idx)
            dt_str = str(h.get("Created_At") or "")[:19]
            row_rev = str(h.get("Revision_Code") or "").strip()
            uname = str(h.get("User_Name") or f"User #{h.get('User_ID') or ''}")
            ev = str(h.get("Event_Type") or "")
            ev_lbl = tr(f"desks.caisse.unified.events.{ev}", default=ev)

            self.hist_table.setItem(row_idx, 0, QTableWidgetItem(dt_str))

            it_rev = QTableWidgetItem(row_rev or "—")
            it_rev.setTextAlignment(Qt.AlignCenter)
            if row_rev:
                it_rev.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
                if cur_rev and row_rev == cur_rev:
                    it_rev.setForeground(QColor("#15803D"))
                    it_rev.setToolTip(tr("desks.revision.badge_valid", code=row_rev))
                else:
                    it_rev.setForeground(QColor("#B91C1C"))
                    it_rev.setToolTip(tr("desks.revision.badge_old", code=row_rev))
            else:
                it_rev.setForeground(QColor("#94A3B8"))
            self.hist_table.setItem(row_idx, 1, it_rev)

            self.hist_table.setItem(row_idx, 2, QTableWidgetItem(uname))
            it_ev = QTableWidgetItem(ev_lbl)
            it_ev.setFont(QFont("Segoe UI", 9, QFont.Bold))
            it_ev.setForeground(QColor("#DC2626" if "CANCEL" in ev or "REFUND" in ev or "DELETE" in ev else "#0E7471"))
            self.hist_table.setItem(row_idx, 3, it_ev)
            rtl_mode = is_rtl()
            def _iso_val(raw_val: Any) -> str:
                txt = str(raw_val or "—")
                if rtl_mode and txt != "—" and any("A" <= ch <= "Z" or "a" <= ch <= "z" for ch in txt):
                    return f"\u2066{txt}\u2069"
                return txt
            self.hist_table.setItem(row_idx, 4, QTableWidgetItem(_iso_val(h.get("Old_Value"))))
            self.hist_table.setItem(row_idx, 5, QTableWidgetItem(_iso_val(h.get("New_Value"))))
            self.hist_table.setItem(row_idx, 6, QTableWidgetItem(_iso_val(h.get("Summary"))))

            btn_snap = QPushButton(tr("desks.revision.btn_view_stage"))
            btn_snap.setObjectName("UnifiedHistSnapBtn")
            btn_snap.setCursor(Qt.PointingHandCursor)
            btn_snap.setFixedHeight(28)
            btn_snap.setStyleSheet(
                "QPushButton#UnifiedHistSnapBtn { background:#F0FDFA; color:#0E7471; border:1px solid #99F6E4; "
                "border-radius:5px; font-size:11px; font-weight:700; padding:0 8px; min-height:26px; max-height:30px; }"
                "QPushButton#UnifiedHistSnapBtn:hover { background:#0E7471; color:#FFFFFF; }"
            )
            btn_snap.clicked.connect(lambda _=False, r=row_idx: self._open_history_snapshot(r))
            self.hist_table.setCellWidget(row_idx, 7, btn_snap)
