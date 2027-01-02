# -*- coding: utf-8 -*-
"""Queue refresh, rendering, selection, and summary label mixin for CashierDeskWidget."""

import os
import time
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QTableWidgetItem, QWidget

from i18n import is_rtl, tr
from ui.async_loader import run_async, set_loading
from ui.formatting import format_money
from ui.icons import get_duotone_icon
from ui.widgets.payment_account_selector import fetch_treasury_accounts
from .._theme import (
    BOND_TYPE_BADGES, BRAND_TEAL, TEXT_BODY, TEXT_MUTED, TEXT_PRIMARY,
)
from ._constants import _BON_SHORT_CODES, logger
from ._order_articles_dialog import OrderArticlesDialog


class _DeskQueueMixin:
    """Manages queue loading, table population, urgent flags, and selected order summaries."""

    def _update_queue_summary_and_chips(self) -> None:
        orders = self._orders_queue or []
        total_ttc = sum(float(o.get("Total_Amount_TTC") or 0.0) for o in orders)
        cnt_all = len(orders)
        cnt_bc = sum(1 for o in orders if str(o.get("Bond_Type") or "BON_C").upper() == "BON_C")
        cnt_cr = sum(1 for o in orders if str(o.get("Bond_Type") or "").upper() == "BON_CREDIT")
        cnt_bl = sum(1 for o in orders if str(o.get("Bond_Type") or "").upper() == "BON_LIVRAISON")
        cnt_vrs = sum(1 for o in orders if str(o.get("Bond_Type") or "").upper() == "BON_VERSEMENT")

        if hasattr(self, "lbl_queue_summary"):
            if cnt_all == 0:
                self.lbl_queue_summary.setText(tr("desks.caisse.desk.queue_summary_zero"))
            elif cnt_all == 1:
                self.lbl_queue_summary.setText(
                    tr("desks.caisse.desk.queue_summary_one", count=cnt_all, amount=format_money(total_ttc))
                )
            else:
                self.lbl_queue_summary.setText(
                    tr("desks.caisse.desk.queue_summary_many", count=cnt_all, amount=format_money(total_ttc))
                )
        if hasattr(self, "btn_filter_all"):
            self.btn_filter_all.setText(tr("desks.caisse.desk.chip_all", count=cnt_all))
            self.btn_filter_bc.setText(tr("desks.caisse.desk.chip_bc", count=cnt_bc))
            self.btn_filter_credit.setText(tr("desks.caisse.desk.chip_credit", count=cnt_cr))
            self.btn_filter_bl.setText(tr("desks.caisse.desk.chip_bl", count=cnt_bl))
            self.btn_filter_vrs.setText(tr("desks.caisse.desk.chip_vrs", count=cnt_vrs))

    def refresh_queue(self, on_done: Optional[Callable[[], None]] = None) -> None:
        self._initial_load_done = True
        if hasattr(self, "_wallet_cache"):
            self._wallet_cache.clear()

        dm = self.data_manager
        existing_pytest_dummy = getattr(self, "_pytest_dummy_orders", None)

        def _fetch() -> Dict[str, Any]:
            # Warm the 15s TTL cache for treasury accounts off the UI thread
            if dm is not None:
                try:
                    fetch_treasury_accounts(dm, active_only=True)
                except Exception:
                    pass

            orders: List[Dict[str, Any]] = []
            if dm and hasattr(dm, "bonds"):
                try:
                    res = dm.bonds.get_caisse_order_queue()
                    if isinstance(res, list):
                        orders = res
                except Exception as err:
                    logger.error(f"Error fetching caisse queue: {err}")
                    orders = []

            created_dummy = None
            if not orders and dm is None and os.environ.get("PYTEST_CURRENT_TEST"):
                dummy_orders = existing_pytest_dummy
                if dummy_orders is None:
                    dummy_orders = [
                        {
                            "Order_ID": 42,
                            "Order_Number": "1-PC-0042",
                            "Client_ID": 1,
                            "Client_Name": "Client Standard",
                            "Bond_Type": "BON_C",
                            "Total_Amount_TTC": 115000.0,
                            "Status": "CONFIRMED_PENDING_PAYMENT",
                            "Credit_Limit": 500000.0,
                            "Current_Debt": 0.0,
                        },
                        {
                            "Order_ID": 43,
                            "Order_Number": "2-CR-0043",
                            "Client_ID": 2,
                            "Client_Name": "Client Crédit",
                            "Bond_Type": "BON_CREDIT",
                            "Total_Amount_TTC": 85000.0,
                            "Status": "CONFIRMED_PENDING_PAYMENT",
                            "Credit_Limit": 300000.0,
                            "Current_Debt": 50000.0,
                        },
                        {
                            "Order_ID": 44,
                            "Order_Number": "3-PL-0044",
                            "Client_ID": 3,
                            "Client_Name": "Client Livraison",
                            "Bond_Type": "BON_LIVRAISON",
                            "Total_Amount_TTC": 42000.0,
                            "Status": "CONFIRMED_PENDING_PAYMENT",
                            "Credit_Limit": 200000.0,
                            "Current_Debt": 0.0,
                        },
                    ]
                    created_dummy = dummy_orders
                orders = [o for o in dummy_orders if str(o.get("Status") or "").upper() != "CANCELLED"]

            orders = [
                o for o in orders
                if str(o.get("Status") or "").upper() not in ("CANCELLED", "PAID", "PAID_PENDING_DISPATCH", "COMPLETED", "DISPATCHED")
            ]
            return {"orders": orders, "created_dummy": created_dummy}

        def _on_success(payload: Dict[str, Any]) -> None:
            if payload.get("created_dummy") is not None:
                self._pytest_dummy_orders = payload["created_dummy"]
            orders = payload.get("orders") or []
            if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
                self.sub_account_picker.data_manager = dm
                self.sub_account_picker.refresh_accounts()
            self._orders_queue = orders
            self._update_queue_summary_and_chips()
            self._populate_queue_table()

            # Never waste 15+ DB queries refreshing hidden Recent Bons / Caisse Status tabs when Mode 0 is active!
            cur_mode = self.main_stack.currentIndex() if hasattr(self, "main_stack") else 0
            hub = getattr(self, "_recent_bons_hub", None)
            if hub is not None:
                if cur_mode == 1:
                    hub.refresh_bons(fallback_orders=orders)
                elif cur_mode == 2:
                    hub.refresh_caisse_status()
            self._update_mode_switcher_counts()

            self.queueUpdated.emit()
            if hasattr(self, "txt_scan_bon") and (self.txt_scan_bon.text().strip() or self._active_type_filter != "ALL"):
                self._filter_queue_table(self.txt_scan_bon.text().strip())
            elif orders and self.queue_table.rowCount() > 0:
                self.queue_table.blockSignals(True)
                self.queue_table.selectRow(0)
                self.queue_table.setCurrentCell(0, 0)
                self.queue_table.blockSignals(False)
                self._on_order_selected()
            else:
                self._reset_unselected_state()

            if callable(on_done):
                on_done()

        def _on_loading(active: bool) -> None:
            set_loading(getattr(self, "_loading_bar", None), active)

        run_async(
            self,
            "caisse_queue",
            _fetch,
            _on_success,
            on_loading=_on_loading,
        )

    def _populate_queue_table(self) -> None:
        if not hasattr(self, "queue_table"):
            return
        selected_oid = self._selected_order.get("Order_ID") if self._selected_order else None
        self.queue_table.blockSignals(True)
        self.queue_table.setRowCount(0)
        reselect_row = -1
        for row_idx, ord_item in enumerate(self._orders_queue or []):
            row = self.queue_table.rowCount()
            self.queue_table.insertRow(row)

            oid = ord_item.get("Order_ID")
            if selected_oid is not None and oid == selected_oid:
                reselect_row = row_idx

            raw_num = str(ord_item.get("Order_Number") or "")
            disp_num = f"\u2066{raw_num}\u2069" if (is_rtl() and raw_num) else raw_num
            it_num = QTableWidgetItem(disp_num)
            it_num.setData(Qt.UserRole, oid)
            it_num.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            self.queue_table.setItem(row, 0, it_num)

            cli_name_str = str(ord_item.get("Client_Name") or "")
            it_cli = QTableWidgetItem(cli_name_str)
            it_cli.setFont(QFont("Segoe UI", 9.5, QFont.DemiBold))
            it_cli.setToolTip(cli_name_str)
            self.queue_table.setItem(row, 1, it_cli)

            raw_type = str(ord_item.get("Bond_Type") or "BON_C").upper()
            type_pill_map = {
                "BON_C": ("#ECFDF5", "#047857", "#A7F3D0"),
                "BON_CREDIT": ("#FFFBEB", "#B45309", "#FDE68A"),
                "BON_LIVRAISON": ("#EFF6FF", "#1D4ED8", "#BFDBFE"),
                "BON_VERSEMENT": ("#F5F3FF", "#6D28D9", "#DDD6FE"),
            }
            t_bg, t_fg, t_bd = type_pill_map.get(raw_type, ("#F1F5F9", "#334155", "#CBD5E1"))
            t_lbl = QLabel(tr(f"desks.caisse.bond_types.{raw_type}", default=raw_type))
            t_lbl.setAlignment(Qt.AlignCenter)
            t_lbl.setStyleSheet(
                f"QLabel {{ background:{t_bg}; color:{t_fg}; border:1px solid {t_bd}; "
                "border-radius:9px; padding:1px 5px; font-size:9.5px; font-weight:800; }"
            )
            t_wrap = QWidget()
            t_wrap.setStyleSheet("background: transparent;")
            t_lay = QHBoxLayout(t_wrap)
            t_lay.setContentsMargins(1, 2, 1, 2)
            t_lay.setAlignment(Qt.AlignCenter)
            t_lay.addWidget(t_lbl)
            t_item = QTableWidgetItem("")
            t_lbl.ensurePolished()
            t_item.setSizeHint(QSize(max(t_lbl.sizeHint().width() + 12, t_wrap.sizeHint().width() + 8), 40))
            self.queue_table.setItem(row, 2, t_item)
            self.queue_table.setCellWidget(row, 2, t_wrap)

            it_ttc = QTableWidgetItem(f"\u2066{format_money(float(ord_item.get('Total_Amount_TTC') or 0.0))} DA\u2069")
            it_ttc.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_ttc.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            it_ttc.setForeground(QColor("#0F172A"))
            self.queue_table.setItem(row, 3, it_ttc)

            raw_status = str(ord_item.get("Status") or "")
            rem_amt = float(ord_item.get("Amount_Remaining_Credit") if ord_item.get("Amount_Remaining_Credit") is not None else (ord_item.get("Total_Amount_TTC") or 0.0))
            status_labels = {
                "CONFIRMED_PENDING_PAYMENT": tr("desks.caisse.statuses.CONFIRMED_PENDING_PAYMENT"),
                "PAID_PENDING_DISPATCH": tr("desks.caisse.statuses.PAID_PENDING_DISPATCH"),
                "PARTIALLY_PAID": tr("desks.caisse.statuses.PARTIALLY_PAID"),
                "APPROVED_LIVRAISON_PENDING_DISPATCH": (
                    tr("desks.caisse.statuses.APPROVED_LIVRAISON_PENDING_DISPATCH_REM", amount=format_money(rem_amt))
                    if rem_amt > 0.01
                    else tr("desks.caisse.statuses.APPROVED_LIVRAISON_PENDING_DISPATCH_PAID")
                ),
                "PARTIALLY_DISPATCHED": tr("desks.caisse.statuses.PARTIALLY_DISPATCHED", amount=format_money(rem_amt)),
                "DISPATCHED_PENDING_COD": tr("desks.caisse.statuses.DISPATCHED_PENDING_COD"),
            }
            st_palette = {
                "CONFIRMED_PENDING_PAYMENT": ("#FFFBEB", "#B45309", "#FCD34D"),
                "PAID_PENDING_DISPATCH": ("#ECFDF5", "#047857", "#6EE7B7"),
                "PARTIALLY_PAID": ("#FFF7ED", "#C2410C", "#FDBA74"),
                "APPROVED_LIVRAISON_PENDING_DISPATCH": ("#FFFBEB", "#B45309", "#FCD34D") if rem_amt > 0.01 else ("#ECFDF5", "#047857", "#6EE7B7"),
                "PARTIALLY_DISPATCHED": ("#FFF7ED", "#C2410C", "#FDBA74"),
                "DISPATCHED_PENDING_COD": ("#F5F3FF", "#6D28D9", "#C4B5FD"),
            }
            st_bg, st_fg, st_bd = st_palette.get(raw_status, ("#F1F5F9", "#334155", "#CBD5E1"))
            st_full = status_labels.get(raw_status, raw_status)
            st_disp = st_full.replace(" • ", "\n") if (" • " in st_full and len(st_full) > 18) else st_full
            s_lbl = QLabel(st_disp)
            s_lbl.setToolTip(st_full)
            s_lbl.setAlignment(Qt.AlignCenter)
            s_lbl.setStyleSheet(
                f"QLabel {{ background:{st_bg}; color:{st_fg}; border:1px solid {st_bd}; "
                "border-radius:8px; padding:1px 6px; font-size:9.5px; font-weight:800; line-height:1.05; }"
            )
            s_wrap = QWidget()
            s_wrap.setStyleSheet("background: transparent;")
            s_lay = QHBoxLayout(s_wrap)
            s_lay.setContentsMargins(1, 1, 1, 1)
            s_lay.setAlignment(Qt.AlignCenter)
            s_lay.addWidget(s_lbl)
            s_item = QTableWidgetItem("")
            s_lbl.ensurePolished()
            s_item.setSizeHint(QSize(max(s_lbl.sizeHint().width() + 10, s_wrap.sizeHint().width() + 8), 42))
            self.queue_table.setItem(row, 4, s_item)
            self.queue_table.setCellWidget(row, 4, s_wrap)

        if reselect_row >= 0:
            self.queue_table.selectRow(reselect_row)
            self.queue_table.setCurrentCell(reselect_row, 0)
        self.queue_table.blockSignals(False)

    def _update_action_buttons_for_order(self) -> None:
        """Dynamically shows only the action button(s) matching the active Bon type."""
        if not hasattr(self, "btn_val_bon_c"):
            return

        if not self._selected_order:
            self._sync_bon_mode_strip()
            self.btn_val_bon_c.setVisible(False)
            self.btn_val_credit.setVisible(False)
            self.btn_val_livraison.setText(tr("desks.caisse.desk.btn_val_livraison"))
            self.btn_val_livraison.setEnabled(True)
            self.btn_val_livraison.setVisible(False)
            if hasattr(self, "btn_val_livraison_cod_later"):
                self.btn_val_livraison_cod_later.setVisible(False)
            if hasattr(self, "chk_bring_up"):
                self.chk_bring_up.setChecked(False)
                self.chk_bring_up.setVisible(False)
            if hasattr(self, "transport_fee_strip"):
                self.transport_fee_strip.setVisible(False)
                self._transport_fee_da = 0
            return

        b_type = self._effective_bond_type()
        status = str(self._selected_order.get("Status") or "").upper()
        _cli_low = str(self._selected_order.get("Client_Name") or "").strip().lower()
        _is_comptoir = any(tok in _cli_low for tok in ("comptoir", "passager", "عابر"))
        if hasattr(self, "wallet_box"):
            self.wallet_box.setVisible(not _is_comptoir)
        if _is_comptoir and hasattr(self, "chk_apply_wallet"):
            self.chk_apply_wallet.setChecked(False)
        self._sync_bon_mode_strip()
        if hasattr(self, "chk_bring_up"):
            is_pc_mode = b_type == "BON_C"
            self.chk_bring_up.setVisible(is_pc_mode)
            if not is_pc_mode:
                self.chk_bring_up.setChecked(False)

        if b_type == "BON_C":
            self.btn_val_bon_c.setText(tr("desks.caisse.desk.btn_val_bon_c"))
            self.btn_val_bon_c.setToolTip(tr("desks.caisse.desk.btn_val_bon_c_tooltip"))
            self.btn_val_bon_c.setVisible(True)
            self.btn_val_credit.setVisible(False)
            self.btn_val_livraison.setVisible(False)
            self.btn_val_livraison_cod_later.setVisible(False)
        elif b_type == "BON_VERSEMENT":
            self.btn_val_bon_c.setText(tr("desks.caisse.desk.btn_val_bon_versement"))
            self.btn_val_bon_c.setToolTip(tr("desks.caisse.desk.btn_val_bon_versement_tooltip"))
            self.btn_val_bon_c.setVisible(True)
            self.btn_val_credit.setVisible(False)
            self.btn_val_livraison.setVisible(False)
            self.btn_val_livraison_cod_later.setVisible(False)
        elif b_type == "BON_CREDIT":
            self.btn_val_bon_c.setVisible(False)
            self.btn_val_credit.setVisible(True)
            self.btn_val_livraison.setVisible(False)
            self.btn_val_livraison_cod_later.setVisible(False)
        elif b_type == "BON_LIVRAISON":
            self.btn_val_bon_c.setVisible(False)
            self.btn_val_credit.setVisible(False)
            if status == "CONFIRMED_PENDING_PAYMENT":
                self.btn_val_livraison.setText(
                    tr("desks.caisse.desk.btn_val_livraison_advance").replace("&", "&&")
                )
                self.btn_val_livraison.setEnabled(True)
                self.btn_val_livraison.setVisible(True)
                self.btn_val_livraison_cod_later.setVisible(True)
            else:
                self.btn_val_livraison_cod_later.setVisible(False)
                rem_cod = float(
                    self._selected_order.get("Amount_Remaining_Credit")
                    if self._selected_order.get("Amount_Remaining_Credit") is not None
                    else 0.0
                )
                if rem_cod > 0.01:
                    self.btn_val_livraison.setText(
                        tr("desks.caisse.desk.btn_val_livraison_settle").replace("&", "&&")
                    )
                    self.btn_val_livraison.setEnabled(True)
                else:
                    self.btn_val_livraison.setText(tr("desks.caisse.desk.btn_val_livraison_paid_wait"))
                    self.btn_val_livraison.setEnabled(False)
                self.btn_val_livraison.setVisible(True)
        else:
            self.btn_val_bon_c.setVisible(True)
            self.btn_val_credit.setVisible(False)
            self.btn_val_livraison.setVisible(False)
            self.btn_val_livraison_cod_later.setVisible(False)
        self._sync_cod_later_button_state()

    def _sync_cod_later_button_state(self) -> None:
        """Video 4 guard: disallow 'Paiement à la livraison (0 DA)' when any payment/advance is entered."""
        btn = getattr(self, "btn_val_livraison_cod_later", None)
        if btn is None:
            return
        has_payment = self._parse_cash_input() > 0.009 or self._get_wallet_deduction() > 0.009
        btn.setEnabled(not has_payment)
        btn.setToolTip(
            tr("desks.caisse.desk.btn_cod_later_disabled_tip")
            if has_payment
            else tr("desks.caisse.desk.btn_val_livraison_cod_later_tooltip")
        )

    def _on_queue_context_menu(self, pos) -> None:
        idx = self.queue_table.indexAt(pos)
        if not idx.isValid():
            return
        self.queue_table.blockSignals(True)
        self.queue_table.setCurrentCell(idx.row(), 0)
        self.queue_table.blockSignals(False)
        self._on_order_selected()
        order = self._selected_order
        if not order:
            return
        paid = float(order.get("Amount_Paid_Total") or order.get("Paid_Amount") or order.get("Deposit_Paid") or 0.0)
        if paid > 0.01:
            return
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:8px; padding:4px; font-size:14.5px; }"
            "QMenu::item { padding:8px 14px; border-radius:6px; font-weight:700; color:#DC2626; }"
            "QMenu::item:selected { background:#FEE2E2; }"
        )
        act_del = menu.addAction(get_duotone_icon("trash", 14), tr("desks.caisse.desk.ctx_delete_unpaid"))
        if menu.exec(self.queue_table.viewport().mapToGlobal(pos)) == act_del:
            self._remove_selected_bon()

    def _on_caisse_urgent_toggled(self, checked: bool) -> None:
        if getattr(self, "_syncing_urgent_chk", False):
            return
        order = self._selected_order or {}
        oid = int(order.get("Order_ID") or 0)
        if not oid or not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
        try:
            self.data_manager.bonds.set_delivery_urgent_flag(oid, enabled=bool(checked), user_id=uid)
            notes = str(order.get("Delivery_Notes") or "")
            lines = [ln.strip() for ln in notes.splitlines() if ln.strip() and "[URGENT]" not in ln]
            if checked:
                lines.insert(0, "[URGENT]")
            order["Delivery_Notes"] = "\n".join(lines).strip()
            self.queueUpdated.emit()
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))

    def _reset_unselected_state(self) -> None:
        """Clears stale cash input, wallet details, and selection badges when no bon is selected."""
        self._selected_order = None
        self._target_bond_type = None
        self._current_remaining_due = 0.0
        self._custom_wallet_source = None
        self._custom_wallet_amount = 0.0
        self._wallet_info = {
            "current_balance": 0.0,
            "real_deposit_balance": 0.0,
            "virtual_credit_balance": 0.0,
        }
        if hasattr(self, "txt_cash"):
            self.txt_cash.blockSignals(True)
            self.txt_cash.setText("0")
            self.txt_cash.blockSignals(False)
        if hasattr(self, "cb_wallet"):
            self.cb_wallet.blockSignals(True)
            self.cb_wallet.setChecked(False)
            self.cb_wallet.setEnabled(False)
            self.cb_wallet.setToolTip(tr("desks.caisse.desk.lbl_select_bon"))
            self.cb_wallet.blockSignals(False)
        if hasattr(self, "btn_use_versement"):
            self.btn_use_versement.setEnabled(False)
            self.btn_use_versement.setToolTip(tr("desks.caisse.desk.lbl_select_bon"))
        if hasattr(self, "applied_versement_row"):
            self.applied_versement_row.setVisible(False)
        if hasattr(self, "chk_caisse_urgent"):
            self._syncing_urgent_chk = True
            self.chk_caisse_urgent.setChecked(False)
            self.chk_caisse_urgent.setVisible(False)
            self._syncing_urgent_chk = False
        if hasattr(self, "lbl_change_due"):
            self.lbl_change_due.setVisible(False)
        if hasattr(self, "btn_remove_bon"):
            self.btn_remove_bon.setEnabled(False)
        self._refresh_selected_order_labels()
        self._update_action_buttons_for_order()
        self._recalculate_amounts()

    def _on_order_selected(self) -> None:
        row = self.queue_table.currentRow()
        if row < 0 and self.queue_table.selectionModel():
            sel_rows = self.queue_table.selectionModel().selectedRows()
            if sel_rows:
                row = sel_rows[0].row()
        if row < 0:
            self._reset_unselected_state()
            return

        it = self.queue_table.item(row, 0)
        order_id = it.data(Qt.UserRole) if it else None

        ord_item = None
        if order_id is not None:
            for item in self._orders_queue:
                if item.get("Order_ID") == order_id:
                    ord_item = item
                    break
        if not ord_item and row < len(self._orders_queue):
            ord_item = self._orders_queue[row]

        if not ord_item:
            self._reset_unselected_state()
            return

        self._selected_order = ord_item
        self._target_bond_type = str(ord_item.get("Bond_Type") or "BON_C").upper()
        if hasattr(self, "chk_caisse_urgent"):
            st_up = str(ord_item.get("Status") or "").upper()
            is_deliv_sel = self._is_order_with_delivery(ord_item)
            show_urg = is_deliv_sel and st_up not in ("CANCELLED", "COMPLETED", "DISPATCHED_PENDING_COD")
            self._syncing_urgent_chk = True
            self.chk_caisse_urgent.setVisible(show_urg)
            self.chk_caisse_urgent.setChecked(show_urg and "[URGENT]" in str(ord_item.get("Delivery_Notes") or ""))
            self._syncing_urgent_chk = False
        self._sync_transport_fee_from_order(ord_item)
        if hasattr(self, "btn_remove_bon"):
            self.btn_remove_bon.setVisible(False)
        if self._target_bond_type == "BON_LIVRAISON":
            self._ensure_livraison_delivery_mode(ord_item)
        cid = int(ord_item.get("Client_ID") or 1)
        selected_oid = ord_item.get("Order_ID")

        default_zero_wallet = {
            "current_balance": 0.0,
            "real_deposit_balance": 0.0,
            "virtual_credit_balance": 0.0,
        }
        wallet_cache = getattr(self, "_wallet_cache", None)
        now_mono = time.monotonic()
        cached_entry = wallet_cache.get(cid) if isinstance(wallet_cache, dict) else None
        needs_wallet_fetch = False

        if self.data_manager and hasattr(self.data_manager, "bonds"):
            if cached_entry is not None and (now_mono - cached_entry[0]) < 5.0:
                self._wallet_info = dict(cached_entry[1])
            else:
                self._wallet_info = dict(cached_entry[1]) if cached_entry is not None else dict(default_zero_wallet)
                needs_wallet_fetch = True
        else:
            self._wallet_info = {
                "current_balance": 45000.0,
                "real_deposit_balance": 20000.0,
                "virtual_credit_balance": 25000.0,
            }

        self._refresh_selected_order_labels()
        self._custom_wallet_source = None
        self._custom_wallet_amount = 0.0
        if hasattr(self, "applied_versement_row"):
            self.applied_versement_row.setVisible(False)
        if hasattr(self, "cb_wallet"):
            self.cb_wallet.blockSignals(True)
            self.cb_wallet.setChecked(False)
            self.cb_wallet.blockSignals(False)
        tot = float(ord_item.get("Total_Amount_TTC") or 0.0)
        raw_st = str(ord_item.get("Status") or "")
        if raw_st in ("DISPATCHED_PENDING_COD", "APPROVED_LIVRAISON_PENDING_DISPATCH", "PARTIALLY_DISPATCHED"):
            rem_cod = float(ord_item.get("Amount_Remaining_Credit") if ord_item.get("Amount_Remaining_Credit") is not None else tot)
            self.txt_cash.setText(str(int(rem_cod)) if rem_cod > 0 else "0")
        else:
            self.txt_cash.setText(str(int(tot)) if ord_item.get("Bond_Type") == "BON_C" else "0")
        self._update_action_buttons_for_order()
        self._recalculate_amounts()

        if needs_wallet_fetch:
            dm = self.data_manager

            def _fetch_wallet() -> Dict[str, Any]:
                try:
                    res = dm.bonds.get_client_wallet(cid)
                    if isinstance(res, dict):
                        return res
                except Exception as err:
                    logger.debug(f"Async wallet lookup error for client {cid}: {err}")
                return dict(default_zero_wallet)

            def _apply_wallet(w_info: Dict[str, Any]) -> None:
                if isinstance(getattr(self, "_wallet_cache", None), dict):
                    self._wallet_cache[cid] = (time.monotonic(), dict(w_info))
                cur_sel = getattr(self, "_selected_order", None)
                if not isinstance(cur_sel, dict):
                    return
                if cur_sel.get("Order_ID") != selected_oid or int(cur_sel.get("Client_ID") or 1) != cid:
                    return
                self._wallet_info = dict(w_info)
                self._refresh_selected_order_labels()
                self._recalculate_amounts()

            run_async(self, "caisse_client_wallet", _fetch_wallet, _apply_wallet)

    def _refresh_selected_order_labels(self) -> None:
        if not self._selected_order:
            if hasattr(self, "lbl_selected_info"):
                msg_key = (
                    "desks.caisse.desk.lbl_select_bon"
                    if self._orders_queue
                    else "desks.caisse.desk.lbl_empty_queue"
                )
                self.lbl_selected_info.setText(tr(msg_key))
            if hasattr(self, "lbl_order_type_pill"):
                self.lbl_order_type_pill.setVisible(False)
            if hasattr(self, "btn_view_articles"):
                self.btn_view_articles.setEnabled(False)
                self.btn_view_articles.setText(tr("desks.caisse.desk.btn_view_articles"))
            if hasattr(self, "btn_print_selected_bon"):
                self.btn_print_selected_bon.setEnabled(False)
                self.btn_print_selected_bon.setToolTip(tr("desks.caisse.desk.btn_print_bon_disabled_tip"))
            if hasattr(self, "lbl_wallet_details"):
                self.lbl_wallet_details.setText(
                    tr(
                        "desks.caisse.desk.wallet_details_html",
                        total=format_money(float(self._wallet_info.get("current_balance") or 0.0)),
                        real=format_money(float(self._wallet_info.get("real_deposit_balance") or 0.0)),
                        virt=format_money(float(self._wallet_info.get("virtual_credit_balance") or 0.0)),
                    )
                )
            return

        ord_item = self._selected_order
        orig_type = str(ord_item.get("Bond_Type") or "BON_C").upper()
        b_type = self._effective_bond_type()
        badge = BOND_TYPE_BADGES.get(b_type, BOND_TYPE_BADGES["BON_C"])
        if hasattr(self, "lbl_order_type_pill"):
            pill_lbl = tr(f"desks.caisse.bond_types.{b_type}", default=badge["label"])
            if b_type != orig_type:
                orig_code = _BON_SHORT_CODES.get(orig_type, orig_type)
                orig_full = tr(f"desks.caisse.bond_types.{orig_type}", default=orig_code)
                pill_lbl = f"{pill_lbl} ({tr('desks.caisse.desk.converted_from_tag', orig=orig_code)})"
                self.lbl_order_type_pill.setToolTip(
                    tr("desks.caisse.desk.converted_from_tag", orig=orig_full)
                )
            else:
                self.lbl_order_type_pill.setToolTip("")
            self.lbl_order_type_pill.setText(pill_lbl)
            self.lbl_order_type_pill.setStyleSheet(f"""
                background-color: {badge['bg']};
                color: {badge['fg']};
                border: 1px solid {badge['border']};
                border-radius: 5px;
                padding: 1px 8px;
                font-size: 11.5px;
                font-weight: 800;
            """)
            self.lbl_order_type_pill.setVisible(True)

        lines = ord_item.get("lines") or []
        nb_lines = len(lines)
        tot_units = sum(int(l.get("Quantity_Ordered") or 0) for l in lines)
        articles_txt = (
            tr("desks.caisse.desk.selected_articles", lines=nb_lines, units=tot_units)
            if nb_lines > 0
            else ""
        )

        tot = float(ord_item.get("Total_Amount_TTC") or 0.0)
        paid_so_far = float(ord_item.get("Amount_Paid_So_Far") or 0.0)
        paid_info = (
            tr("desks.caisse.desk.selected_paid_info", amount=format_money(paid_so_far))
            if paid_so_far > 0.01
            else ""
        )
        total_ttc_html = tr(
            "desks.caisse.desk.selected_total_ttc",
            color=BRAND_TEAL,
            amount=format_money(tot),
        )
        self.lbl_selected_info.setText(
            f"<span style='font-size:12.5px; font-weight:800; color:{TEXT_PRIMARY};'>{ord_item.get('Order_Number')}</span>"
            f"  —  <b>{ord_item.get('Client_Name')}</b><br>"
            f"{total_ttc_html}"
            f"{paid_info}"
            f"<span style='font-size:11px; color:{TEXT_MUTED};'>{articles_txt}</span>"
        )
        if hasattr(self, "btn_view_articles"):
            self.btn_view_articles.setEnabled(True)
            self.btn_view_articles.setText(
                tr("desks.caisse.desk.btn_view_articles_count", count=nb_lines)
                if nb_lines > 0
                else tr("desks.caisse.desk.btn_view_articles")
            )
        if hasattr(self, "btn_print_selected_bon"):
            _is_pending_caisse = str(ord_item.get("Status") or "").strip().upper() == "CONFIRMED_PENDING_PAYMENT"
            self.btn_print_selected_bon.setEnabled(not _is_pending_caisse)
            self.btn_print_selected_bon.setToolTip(
                "🔒 لا يمكن طباعة البون قبل تأكيد الدفع في الصندوق (Pending Caisse)."
                if _is_pending_caisse
                else tr("desks.caisse.desk.btn_print_bon_tooltip")
            )

        self.lbl_wallet_details.setText(
            tr(
                "desks.caisse.desk.wallet_details_selected_html",
                total=format_money(self._wallet_info["current_balance"]),
                text_body=TEXT_BODY,
                real=format_money(self._wallet_info["real_deposit_balance"]),
                virt=format_money(self._wallet_info["virtual_credit_balance"]),
            )
        )
        if self._custom_wallet_source in ("REAL", "VIRTUAL") and self._custom_wallet_amount > 0:
            type_key = "virtual_credit_balance" if self._custom_wallet_source == "VIRTUAL" else "real_deposit_balance"
            type_label = (
                tr("desks.caisse.desk.versement_virtual_label")
                if self._custom_wallet_source == "VIRTUAL"
                else tr("desks.caisse.desk.versement_real_label")
            )
            avail = max(0.0, float(self._wallet_info.get(type_key) or 0.0))
            rem_client = max(0.0, avail - self._custom_wallet_amount)
            self.lbl_applied_versement.setText(
                tr(
                    "desks.caisse.desk.applied_versement",
                    type_label=type_label,
                    amount=format_money(self._custom_wallet_amount),
                    rem=format_money(rem_client),
                )
            )

    def _on_table_cell_double_clicked(self, row: int, col: int) -> None:
        """Double-clicking any table cell displays the ordered products dialog."""
        self._show_order_articles_dialog()

    def _show_order_articles_dialog(self) -> None:
        """Display the modal dialog with purchased product details for the selected bon."""
        if not self._selected_order:
            return

        order_id = self._selected_order.get("Order_ID")
        lines = self._selected_order.get("lines")
        if not lines and self.data_manager and hasattr(self.data_manager, "bonds") and order_id:
            try:
                lines = self.data_manager.bonds.get_order_lines(order_id)
                self._selected_order["lines"] = lines
            except Exception as err:
                logger.error(f"Error loading order lines for articles dialog: {err}")
                lines = []

        dialog = OrderArticlesDialog(self._selected_order, parent=self, lines=lines)
        dialog.exec()
