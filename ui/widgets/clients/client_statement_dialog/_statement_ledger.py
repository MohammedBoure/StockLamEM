# -*- coding: utf-8 -*-
"""Date presets, ledger loading, formatting, and transaction drill-down mixin."""

import logging
from datetime import date, timedelta
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidgetItem,
    QSizePolicy,
    QWidget,
)
from PySide6.QtCore import Qt, QDate, QSize
from PySide6.QtGui import QFont, QColor
from i18n import is_rtl, tr
from ui.async_loader import cancel_async, run_async, set_loading
from ui.formatting import format_money
from ui.icons import get_duotone_icon
from ._transaction_details_dialog import TransactionDetailsDialog

logger = logging.getLogger(__name__)


class _ClientStatementLedgerMixin:
    """Manages period presets, ledger data loading, table population, and detail popups."""

    def _on_date_changed(self):
        idx = self.preset_combo.findData("custom")
        if idx >= 0 and self.preset_combo.currentIndex() != idx:
            self.preset_combo.blockSignals(True)
            self.preset_combo.setCurrentIndex(idx)
            self.preset_combo.blockSignals(False)

    def _on_preset_changed(self, index):
        presets = ["this_month", "last_month", "last_quarter", "last_30_days", "this_year", "all", "custom"]
        if 0 <= index < len(presets):
            self.apply_preset(presets[index])

    def _set_preset_dates(self, preset_key):
        today = date.today()
        if preset_key == "this_month":
            start = date(today.year, today.month, 1)
            end = today
        elif preset_key == "last_month":
            first_this_month = date(today.year, today.month, 1)
            last_day_prev = first_this_month - timedelta(days=1)
            start = date(last_day_prev.year, last_day_prev.month, 1)
            end = last_day_prev
        elif preset_key == "last_quarter":
            curr_quarter = (today.month - 1) // 3 + 1
            if curr_quarter == 1:
                prev_quarter = 4
                year = today.year - 1
            else:
                prev_quarter = curr_quarter - 1
                year = today.year
            start_month = (prev_quarter - 1) * 3 + 1
            start = date(year, start_month, 1)
            end_month = start_month + 2
            if end_month in (1, 3, 5, 7, 8, 10, 12):
                end_day = 31
            elif end_month == 2:
                end_day = 29 if (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)) else 28
            else:
                end_day = 30
            end = date(year, end_month, end_day)
        elif preset_key == "last_30_days":
            start = today - timedelta(days=30)
            end = today
        elif preset_key == "this_year":
            start = date(today.year, 1, 1)
            end = today
        elif preset_key == "all":
            start = date(2020, 1, 1)
            end = today
        else:
            start = date(today.year, today.month, 1)
            end = today

        self.date_start.blockSignals(True)
        self.date_end.blockSignals(True)
        self.date_start.setDate(QDate(start.year, start.month, start.day))
        self.date_end.setDate(QDate(end.year, end.month, end.day))
        self.date_start.blockSignals(False)
        self.date_end.blockSignals(False)

    def apply_preset(self, preset_key):
        if preset_key == "custom":
            self.load_ledger()
            return
        self._set_preset_dates(preset_key)
        self.load_ledger()

    def _fmt_money_display(self, amount: float, currency: str) -> str:
        """Format monetary string safely for both RTL (keeps negative sign attached to number while preserving Arabic 'number + currency' order) and LTR."""
        formatted = format_money(amount)
        if is_rtl():
            return f"\u200f\u2066{formatted}\u2069 {currency}"
        return f"{formatted} {currency}"

    def _format_statement_type(self, tx: dict) -> str:
        code = str(tx.get("doc_code") or "").upper()
        if not code:
            raw_t = str(tx.get("type") or "")
            if "Paiement Complet" in raw_t or "(PC)" in raw_t:
                code = "BON_C"
            elif "Livraison" in raw_t or "(PL)" in raw_t:
                code = "BON_LIVRAISON"
            elif "Crédit" in raw_t or "(CR)" in raw_t:
                code = "BON_CREDIT"
            elif raw_t == "Versement":
                code = "BON_VERSEMENT"
            elif "Paiement" in raw_t or "Règlement" in raw_t:
                code = "PAYMENT"
            elif "Avoir" in raw_t:
                code = "CREDIT_NOTE"
        if code == "PAYMENT":
            raw_m = str(tx.get("payment_method") or "Cash").strip()
            m_base = raw_m.split("_")[0]
            m_lbl = tr(f"clients.statement.methods.{m_base}", default=raw_m)
            return tr("clients.statement.doc_types.PAYMENT", method=m_lbl)
        if code:
            return tr(f"clients.statement.doc_types.{code}", default=str(tx.get("type") or code))
        return str(tx.get("type") or "")

    def _format_statement_note(self, tx: dict) -> str:
        raw_note = str(tx.get("notes") or "").strip()
        if tx.get("doc_category") == "invoice":
            st_raw = str(tx.get("status") or "").strip()
            st_lbl = tr(f"clients.statement.status_notes.{st_raw}", default=st_raw)
            return st_lbl or raw_note
        if raw_note.startswith("Paiement direct sur ") or raw_note.startswith("Encaissement sur ") or raw_note == "Paiement direct à la vente":
            ref_disp = str(tx.get("order_number") or tx.get("reference") or "").strip()
            return tr("clients.statement.direct_payment_note", ref=ref_disp)
        return raw_note

    def _create_type_badge(self, type_label, is_non_binding, doc_code: str = ""):
        w = QWidget()
        w.setObjectName("StatementTypeBadgeCell")
        w.setStyleSheet("QWidget#StatementTypeBadgeCell { background: transparent; }")
        lay = QHBoxLayout(w)
        lay.setContentsMargins(8, 0, 8, 0)
        lay.setAlignment(Qt.AlignVCenter)
        lbl = QLabel(type_label)
        lbl.setObjectName("StatementTypeBadge")
        lbl.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        code_up = (doc_code or "").upper()
        if is_non_binding:
            bg, fg, bc = "#F1F5F9", "#64748B", "#CBD5E1"
        elif code_up == "BON_C":
            bg, fg, bc = "#DCFCE7", "#15803D", "#86EFAC"
        elif code_up == "BON_LIVRAISON":
            bg, fg, bc = "#E0F2FE", "#0369A1", "#BAE6FD"
        elif code_up == "BON_VERSEMENT":
            bg, fg, bc = "#EEF2FF", "#4338CA", "#C7D2FE"
        elif code_up == "BON_CREDIT":
            bg, fg, bc = "#FEF3C7", "#B45309", "#FDE68A"
        elif code_up == "PAYMENT" or "تسديد" in type_label or "Paiement" in type_label or "Règlement" in type_label:
            bg, fg, bc = "#DCFCE7", "#15803D", "#BBF7D0"
        elif code_up == "CREDIT_NOTE" or "Avoir" in type_label:
            bg, fg, bc = "#F3E8FF", "#7E22CE", "#E9D5FF"
        elif "Gros" in type_label or "Wholesale" in type_label:
            bg, fg, bc = "#E0F2FE", "#0369A1", "#BAE6FD"
        else:
            bg, fg, bc = "#F0FDF4", "#0E7471", "#BCE3DC"

        lbl.setStyleSheet(f"""
            QLabel#StatementTypeBadge {{
                background-color: {bg};
                color: {fg};
                border: 1px solid {bc};
                border-radius: 6px;
                padding: 2px 10px;
                font-size: 11px;
                font-weight: 700;
            }}
        """)
        lay.addWidget(lbl)
        lay.addStretch(1)
        return w

    def load_ledger(self):
        if self.client_id is None or not self.client_manager:
            cancel_async(self, "ledger")
            set_loading(getattr(self, "_loading_bar", None), False)
            self.ledger_data = {}
            self.lbl_client_title.setText(tr("clients.tab.msg_select_statement"))
            self.lbl_client_meta.setText("")
            if hasattr(self, "table"):
                self.table.setRowCount(0)
            return
        cid = int(self.client_id)
        start_str = self.date_start.date().toString("yyyy-MM-dd")
        end_str = self.date_end.date().toString("yyyy-MM-dd")
        client_mgr = self.client_manager

        def _fetch():
            return client_mgr.get_client_ledger(cid, start_date=start_str, end_date=end_str) or {}

        def _on_success(data):
            self.ledger_data = data if isinstance(data, dict) else {}
            self._render_ledger()

        def _on_error(exc):
            logger.error("Failed to load client ledger for client_id=%s: %s", cid, exc, exc_info=True)

        run_async(
            self,
            "ledger",
            _fetch,
            _on_success,
            on_error=_on_error,
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )

    def _render_ledger(self):
        client = self.ledger_data.get('client', {})
        name = client.get('Client_Name') or tr("clients.statement.unknown_client")
        contact = client.get('Phone') or client.get('Contact_Person') or ""
        city = client.get('City') or ""
        raw_tier = str(client.get('Price_Tier') or "Prix_1")
        tier = tr(f"clients.tab.tiers.{raw_tier}", default=raw_tier)
        limit = float(client.get('Credit_Limit') or 0.0)
        currency = tr("clients.statement.currency")

        self.lbl_client_title.setText(name)
        self.lbl_client_meta.setText(
            tr("clients.statement.client_meta", contact=contact, city=city, tier=tier, limit=format_money(limit))
        )

        initial = float(self.ledger_data.get('initial_balance', 0.0))
        final = float(self.ledger_data.get('final_balance', 0.0))
        txs = self.ledger_data.get('transactions', [])

        total_debit = sum(t.get('debit', 0.0) for t in txs)
        total_credit = sum(t.get('credit', 0.0) for t in txs)

        self._update_card_val(self.card_initial, self._fmt_money_display(initial, currency))
        self._update_card_val(self.card_debit, self._fmt_money_display(total_debit, currency))
        self._update_card_val(self.card_credit, self._fmt_money_display(total_credit, currency))
        self._update_card_val(self.card_final, self._fmt_money_display(final, currency))

        # Color final balance
        val_lbl = self.card_final.findChild(QLabel, "val")
        if val_lbl:
            if final <= 0:
                val_lbl.setStyleSheet("font-size: 16px; font-weight: 800; color: #16A34A;")
            elif limit > 0 and final > limit:
                val_lbl.setStyleSheet("font-size: 16px; font-weight: 800; color: #DC2626;")
            else:
                val_lbl.setStyleSheet("font-size: 16px; font-weight: 800; color: #D97706;")

        # Populate table
        self.table.setRowCount(0)
        max_badge_w = 0
        for row_idx, t in enumerate(txs):
            self.table.insertRow(row_idx)

            # 0. Date
            date_item = QTableWidgetItem(t['date'])
            date_item.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row_idx, 0, date_item)

            # 1. Type with localized PC/PL/V/CR badge
            type_label = self._format_statement_type(t)
            is_non_binding = t.get('is_non_binding', False)
            off_tag = tr("clients.statement.off_balance_tag")
            if is_non_binding and "[Hors bilan]" not in type_label and off_tag not in type_label:
                type_label += f" {off_tag}"

            badge_widget = self._create_type_badge(type_label, is_non_binding, doc_code=str(t.get("doc_code") or ""))
            self.table.setCellWidget(row_idx, 1, badge_widget)
            badge_lbl = badge_widget.findChild(QLabel, "StatementTypeBadge")
            if badge_lbl is not None:
                badge_lbl.ensurePolished()
                badge_w = max(badge_widget.sizeHint().width(), badge_lbl.sizeHint().width() + 20)
                max_badge_w = max(max_badge_w, badge_w)

            # 2. Reference (real Bon Number like 9-0007; internal invoice/payment ref in tooltip)
            disp_ref = str(t.get("order_number") or t.get("reference") or "")
            ref_item = QTableWidgetItem(disp_ref)
            ref_item.setTextAlignment(Qt.AlignCenter)
            ref_item.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
            internal_ref = str(t.get("internal_ref") or "").strip()
            if internal_ref and internal_ref != disp_ref:
                ref_item.setToolTip(f"{disp_ref}  ({internal_ref})")
            if is_non_binding:
                ref_item.setForeground(QColor("#64748B"))
            else:
                ref_item.setForeground(QColor("#0E7471"))
            self.table.setItem(row_idx, 2, ref_item)

            # 3. Débit (+)
            debit_val = t['debit']
            if is_non_binding:
                raw_amt = t.get('raw_amount', 0.0)
                debit_item = QTableWidgetItem(self._fmt_money_display(0.0, currency))
                debit_item.setToolTip(tr("clients.statement.off_balance_tooltip", amount=format_money(raw_amt)))
                debit_item.setForeground(QColor("#94A3B8"))
                font = debit_item.font()
                font.setItalic(True)
                debit_item.setFont(font)
            else:
                debit_item = QTableWidgetItem(self._fmt_money_display(debit_val, currency) if debit_val > 0 else "-")
                if debit_val > 0:
                    debit_item.setForeground(QColor("#0284C7"))
                    debit_item.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
            debit_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(row_idx, 3, debit_item)

            # 4. Crédit (-)
            credit_val = t['credit']
            credit_item = QTableWidgetItem(self._fmt_money_display(credit_val, currency) if credit_val > 0 else "-")
            credit_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if credit_val > 0:
                credit_item.setForeground(QColor("#16A34A"))
                credit_item.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
            self.table.setItem(row_idx, 4, credit_item)

            # 5. Solde Progressif
            bal_val = t['balance']
            bal_item = QTableWidgetItem(self._fmt_money_display(bal_val, currency))
            bal_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            bal_item.setFont(QFont("Segoe UI", 9, QFont.Bold))
            if bal_val > 0:
                bal_item.setForeground(QColor("#DC2626"))
            elif bal_val < 0:
                bal_item.setForeground(QColor("#16A34A"))
            else:
                bal_item.setForeground(QColor("#475569"))
            self.table.setItem(row_idx, 5, bal_item)

            # 6. Notes (localized, no raw French status leaks)
            note_str = self._format_statement_note(t)
            if is_non_binding and "Hors bilan" not in note_str:
                note_str = f"{tr('clients.statement.off_balance_note')} | {note_str}".strip(" |")
            note_item = QTableWidgetItem(note_str)
            note_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            if is_non_binding:
                note_item.setForeground(QColor("#64748B"))
            self.table.setItem(row_idx, 6, note_item)

            # 7. Actions Button (Modalless Preview)
            act_container = QWidget()
            act_container.setObjectName("StatementActionCell")
            act_container.setStyleSheet("QWidget#StatementActionCell { background: transparent; }")
            act_layout = QHBoxLayout(act_container)
            act_layout.setContentsMargins(8, 0, 8, 0)
            act_layout.setAlignment(Qt.AlignCenter)

            btn_view = QPushButton(tr("clients.statement.btn_details"))
            btn_view.setObjectName("BtnStatementDetails")
            btn_view.setIcon(get_duotone_icon("statement", 13))
            btn_view.setIconSize(QSize(13, 13))
            btn_view.setCursor(Qt.PointingHandCursor)
            btn_view.setFixedHeight(32)
            btn_view.setMinimumWidth(104)
            btn_view.setStyleSheet("""
                QPushButton#BtnStatementDetails {
                    background-color: #F0FDFA;
                    color: #0F766E;
                    font-size: 12px;
                    font-weight: 700;
                    border-radius: 6px;
                    padding: 0px 12px;
                    border: 1.5px solid #0E7471;
                }
                QPushButton#BtnStatementDetails:hover {
                    background-color: #0E7471;
                    color: #FFFFFF;
                    border-color: #0E7471;
                }
                QPushButton#BtnStatementDetails:pressed {
                    background-color: #0A5C59;
                    color: #FFFFFF;
                }
            """)
            btn_view.clicked.connect(lambda _, r=row_idx: self.open_transaction_details(r))
            act_layout.addWidget(btn_view)
            self.table.setCellWidget(row_idx, 7, act_container)

        header_col1_w = self.table.horizontalHeader().sectionSizeHint(1)
        self.table.setColumnWidth(1, max(140, header_col1_w + 16, max_badge_w + 12))

    def open_transaction_details(self, row_idx: int):
        """
        Ouvre un dialogue modalless (non-modal) affichant les détails réels de l'opération.
        Plusieurs fenêtres peuvent être ouvertes et comparées en même temps sans bloquer le relevé.
        """
        if row_idx < 0:
            return
        txs = self.ledger_data.get('transactions', [])
        if row_idx >= len(txs):
            return
        t = txs[row_idx]
        client_info = self.ledger_data.get('client', {})

        dlg = TransactionDetailsDialog(self.data_manager, t, client_info, parent=self)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

        # Conserver la référence pour éviter le garbage collection
        self._open_detail_dialogs.append(dlg)
        dlg.destroyed.connect(lambda: self._open_detail_dialogs.remove(dlg) if dlg in self._open_detail_dialogs else None)
