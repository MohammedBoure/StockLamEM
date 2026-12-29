# -*- coding: utf-8 -*-
"""Complete Payments History filtering, rendering, double-click navigation, and empty-state helper."""

from typing import Any, Dict, List

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QTableWidgetItem

from i18n import tr
from ._delegates import _fmt_money_rtl_safe


class _ActivityPaymentsViewMixin:
    """Handles payments history filters, table rendering, bon jump, and empty-state banner."""

    def _on_pay_status_clicked(self, btn: QPushButton) -> None:
        self._pay_status_filter = str(btn.property("status_key") or "ALL")
        self._apply_payments_filter()

    def _reset_payments_filters(self) -> None:
        self.pay_search.clear()
        self._pay_status_filter = "ALL"
        self._pay_filter_btns["ALL"].setChecked(True)
        self.cbo_pay_method.setCurrentIndex(0)
        self._apply_payments_filter()

    def _apply_payments_filter(self) -> None:
        if self.client_id is None:
            return
        q = self.pay_search.text().strip().lower()
        st_filter = self._pay_status_filter
        method_filter = self.cbo_pay_method.currentData() or "ALL"

        filtered: List[Dict[str, Any]] = []
        for p in self._all_payments:
            st = str(p.get("status") or "PAID")
            if st_filter == "PAID" and st != "PAID":
                continue
            if st_filter == "PARTIAL" and st != "PARTIAL":
                continue
            if st_filter == "WALLET" and st != "WALLET_CREDIT":
                continue
            if st_filter == "CANCELLED" and st not in ("CANCELLED", "REFUND"):
                continue
            if method_filter != "ALL" and str(p.get("payment_method") or "").strip() != method_filter:
                continue
            if q:
                hay = " ".join(
                    str(p.get(k) or "")
                    for k in ("bon_number", "invoice_no", "reference", "payment_method", "notes", "payment_date")
                ).lower()
                if q not in hay:
                    continue
            filtered.append(p)

        self._filtered_payments = filtered
        self._render_payments_table()

    def _render_payments_table(self) -> None:
        cur = tr("clients.tab.currency")
        self.payments_table.setRowCount(0)

        if not self._filtered_payments:
            has_any = bool(self._all_payments)
            self._show_empty(
                self.payments_empty,
                tr("clients.activity.empty_payments_title") if has_any else tr("clients.activity.empty_no_payments_yet"),
                tr("clients.activity.empty_payments_sub") if has_any else "",
                show_reset=has_any,
            )
            self.payments_stack.setCurrentWidget(self.payments_empty)
            self.lbl_payments_footer.setText(
                tr("clients.activity.footer_payments", shown=0, total=len(self._all_payments), amount=_fmt_money_rtl_safe(0.0, cur))
            )
            return

        self.payments_stack.setCurrentWidget(self.payments_table)
        for row_idx, p in enumerate(self._filtered_payments):
            self.payments_table.insertRow(row_idx)
            st = str(p.get("status") or "PAID")

            # 0. Date
            it_dt = QTableWidgetItem(p.get("payment_date") or "-")
            it_dt.setTextAlignment(Qt.AlignCenter)
            self.payments_table.setItem(row_idx, 0, it_dt)

            # 1. Bon / Reference
            ref_txt = p.get("bon_number") or p.get("reference") or "-"
            it_ref = QTableWidgetItem(ref_txt)
            it_ref.setData(Qt.UserRole, p.get("bon_key"))
            it_ref.setTextAlignment(Qt.AlignCenter)
            it_ref.setFont(QFont("Segoe UI", 9, QFont.Bold))
            it_ref.setForeground(QColor("#0E7471" if p.get("bon_key") else "#475569"))
            self.payments_table.setItem(row_idx, 1, it_ref)

            # 2. Source / Operation Type
            src = str(p.get("source_type") or "CLIENT_PAYMENT")
            it_src = QTableWidgetItem(tr(f"clients.activity.pay_sources.{src}"))
            self.payments_table.setItem(row_idx, 2, it_src)

            # 3. Method
            it_meth = QTableWidgetItem(str(p.get("payment_method") or "-"))
            it_meth.setTextAlignment(Qt.AlignCenter)
            self.payments_table.setItem(row_idx, 3, it_meth)

            # 4. Amount
            amt = float(p.get("amount") or 0.0)
            it_amt = QTableWidgetItem(_fmt_money_rtl_safe(amt, cur))
            it_amt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            font_a = QFont("Segoe UI", 9, QFont.Bold)
            if st == "CANCELLED":
                font_a.setStrikeOut(True)
                it_amt.setForeground(QColor("#94A3B8"))
            elif st == "REFUND":
                it_amt.setForeground(QColor("#7E22CE"))
            else:
                it_amt.setForeground(QColor("#16A34A"))
            it_amt.setFont(font_a)
            self.payments_table.setItem(row_idx, 4, it_amt)

            # 5. Status badge
            it_st = QTableWidgetItem(tr(f"clients.activity.pay_status.{st}"))
            it_st.setData(Qt.UserRole + 1, st)
            self.payments_table.setItem(row_idx, 5, it_st)

            # 6. Notes
            notes = str(p.get("notes") or "")
            if not notes and p.get("invoice_no") and p.get("invoice_no") != ref_txt:
                notes = p["invoice_no"]
            it_notes = QTableWidgetItem(notes)
            it_notes.setForeground(QColor("#475569"))
            self.payments_table.setItem(row_idx, 6, it_notes)

        shown_total = sum(
            float(p.get("amount") or 0.0)
            for p in self._filtered_payments
            if p.get("status") not in ("CANCELLED", "REFUND")
        )
        self.lbl_payments_footer.setText(
            tr(
                "clients.activity.footer_payments",
                shown=len(self._filtered_payments),
                total=len(self._all_payments),
                amount=_fmt_money_rtl_safe(shown_total, cur),
            )
        )

    def _on_payment_double_clicked(self, row: int, _col: int) -> None:
        if not (0 <= row < len(self._filtered_payments)):
            return
        bon_key = self._filtered_payments[row].get("bon_key")
        if not bon_key:
            return
        # Jump directly to the linked Bon in Section 0 so user sees its products immediately
        self._selected_bon_key = bon_key
        self._bon_scope_filter = "ALL"
        self._bon_filter_btns["ALL"].setChecked(True)
        self.bons_search.clear()
        self.cbo_bon_type.setCurrentIndex(0)
        self._apply_bons_filter()
        self.btn_seg_bons.setChecked(True)
        self.section_stack.setCurrentIndex(0)

    def _show_empty(self, box: QFrame, title: str, subtitle: str, show_reset: bool) -> None:
        t_lbl = box.findChild(QLabel, "empty_title")
        s_lbl = box.findChild(QLabel, "empty_sub")
        btn = box.findChild(QPushButton, "empty_reset_btn")
        if t_lbl:
            t_lbl.setText(title)
        if s_lbl:
            s_lbl.setText(subtitle)
            s_lbl.setVisible(bool(subtitle))
        if btn:
            btn.setVisible(show_reset)
