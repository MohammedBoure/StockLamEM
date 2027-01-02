# -*- coding: utf-8 -*-
"""CashierDeskWidget main widget uniting all Cashier Desk mixins and controls."""

from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import QSettings, Qt, QTimer, Signal
from PySide6.QtWidgets import QPushButton, QWidget
import shiboken6

from i18n import get_translator, is_rtl, tr
from ui.async_loader import attach_loading_bar, is_sync_test_mode, run_async, set_loading
from ui.icons import get_duotone_icon
from ui.widgets.payment_account_selector import fetch_treasury_accounts
from ._constants import _call_pkg_print_bon_directly, logger
from ._desk_queue import _DeskQueueMixin
from ._desk_scan_and_wallet import _DeskScanWalletMixin
from ._desk_settlement import _DeskSettlementMixin
from ._desk_ui_left import _DeskLeftUiMixin
from ._desk_ui_right import _DeskRightUiMixin
from ._order_articles_dialog import OrderArticlesDialog


class CashierDeskWidget(
    _DeskLeftUiMixin,
    _DeskRightUiMixin,
    _DeskQueueMixin,
    _DeskScanWalletMixin,
    _DeskSettlementMixin,
    QWidget,
):
    """Cashier Desk (Caisse) console handling all Bond financial settlements, POS checkout UX, and Wallet operations."""

    orderSettled = Signal(str, str)
    queueUpdated = Signal()

    def __init__(self, data_manager=None, parent=None, defer_until_visible: bool = False):
        super().__init__(parent)
        self.data_manager = data_manager
        self._defer_until_visible: bool = bool(defer_until_visible)
        self._initial_load_done: bool = False
        self._recent_bons_hub = None
        self._loading_bar = None
        self._wh_slip_pending_count: Optional[int] = None
        self._wallet_cache: Dict[int, Tuple[float, Dict[str, Any]]] = {}
        self._orders_queue: List[Dict[str, Any]] = []
        self._selected_order: Optional[Dict[str, Any]] = None
        self._target_bond_type: Optional[str] = None
        self._active_type_filter: str = "ALL"
        self._current_remaining_due: float = 0.0
        self._remaining_after_payment: float = 0.0
        self._selected_payment_method: str = "Cash"
        self._custom_wallet_source: Optional[str] = None
        self._custom_wallet_amount: float = 0.0
        self.payment_method_buttons: Dict[str, QPushButton] = {}
        self.bon_mode_buttons: Dict[str, QPushButton] = {}
        self._numpad_user_toggled: bool = False
        self._wallet_info: Dict[str, Any] = {
            "current_balance": 0.0,
            "real_deposit_balance": 0.0,
            "virtual_credit_balance": 0.0,
        }
        self._init_ui()
        self._loading_bar = attach_loading_bar(self)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        if is_sync_test_mode():
            self.ensure_initial_loaded()
        elif not self._defer_until_visible:
            QTimer.singleShot(0, self.ensure_initial_loaded)

    def ensure_initial_loaded(self) -> None:
        """Triggers initial async queue and badge loads once."""
        if not shiboken6.isValid(self) or self._initial_load_done:
            return
        self._initial_load_done = True
        self.refresh_queue()
        if hasattr(self, "_refresh_wh_slip_badge"):
            self._refresh_wh_slip_badge(force=True)

    def _refresh_sub_accounts_async(self) -> None:
        """Warms the TTL-cached treasury accounts off the UI thread and updates sub_account_picker."""
        picker = getattr(self, "sub_account_picker", None)
        if picker is None:
            return
        dm = self.data_manager

        def _fetch() -> List[Dict[str, Any]]:
            return fetch_treasury_accounts(dm, active_only=True)

        def _apply(_rows: List[Dict[str, Any]]) -> None:
            if getattr(self, "sub_account_picker", None) is not None:
                self.sub_account_picker.data_manager = dm
                self.sub_account_picker.refresh_accounts()

        run_async(self, "caisse_sub_accounts", _fetch, _apply)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_numpad_default_visibility()
        if not self._initial_load_done:
            if is_sync_test_mode():
                self.ensure_initial_loaded()
            else:
                QTimer.singleShot(0, self.ensure_initial_loaded)
        elif hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
            import time as _t
            _now = _t.monotonic()
            if _now - float(getattr(self, "_last_sub_acc_refresh_ts", 0.0)) >= 15.0:
                self._last_sub_acc_refresh_ts = _now
                self._refresh_sub_accounts_async()
        QTimer.singleShot(0, self.focus_scan_input)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._sync_numpad_default_visibility()

    def _sync_numpad_default_visibility(self) -> None:
        """Collapses the touch numpad by default when window height <= 760px so all primary controls stay above the fold."""
        if self._numpad_user_toggled or not hasattr(self, "touch_numpad_frame"):
            return
        win = self.window()
        win_h = win.height() if win is not None and win.height() > 0 else self.height()
        should_expand = win_h > 760
        if getattr(self, "_last_numpad_expanded", None) is should_expand:
            return
        self._last_numpad_expanded = should_expand
        if hasattr(self, "btn_toggle_numpad"):
            self.btn_toggle_numpad.blockSignals(True)
            self.btn_toggle_numpad.setChecked(should_expand)
            self.btn_toggle_numpad.blockSignals(False)
        self.touch_numpad_frame.setVisible(should_expand)
        self._sync_numpad_layout_stretch(should_expand)
        self._update_numpad_toggle_label()

    def _on_toggle_numpad_clicked(self, checked: bool) -> None:
        self._numpad_user_toggled = True
        if hasattr(self, "touch_numpad_frame"):
            self.touch_numpad_frame.setVisible(bool(checked))
        self._sync_numpad_layout_stretch(bool(checked))
        self._update_numpad_toggle_label()

    def _sync_numpad_layout_stretch(self, expanded: bool) -> None:
        lay = getattr(self, "_settlement_body_layout", None)
        if lay is None:
            return
        cnt = lay.count()
        if cnt >= 2:
            lay.setStretch(cnt - 2, 1 if expanded else 0)
            lay.setStretch(cnt - 1, 0 if expanded else 1)

    def _update_numpad_toggle_label(self) -> None:
        btn = getattr(self, "btn_toggle_numpad", None)
        if btn is None:
            return
        expanded = bool(btn.isChecked())
        if is_rtl():
            btn.setText("إخفاء لوحة الأرقام" if expanded else "لوحة الأرقام")
        else:
            btn.setText("Masquer le pavé numérique" if expanded else "Pavé numérique")
        btn.setIcon(get_duotone_icon("collapse" if expanded else "expand", 12))

    def focus_scan_input(self) -> None:
        """Places keyboard focus on the barcode/bon scan field for rapid POS operation."""
        if hasattr(self, "txt_scan_bon") and self.txt_scan_bon is not None:
            self.txt_scan_bon.setFocus()
            if self.txt_scan_bon.text():
                self.txt_scan_bon.selectAll()

    def _can_do(self, perm_key: str) -> bool:
        """Check if current user has permission; defaults to True if user not set (dev/test)."""
        user = getattr(self.data_manager, "current_user", None)
        if not user:
            return True
        from ui.navigation_permissions import has_permission
        return has_permission(user, perm_key)

    @property
    def recent_bons_hub(self):
        if self._recent_bons_hub is None:
            from ..caisse_recent_bons_hub import CaisseRecentBonsHub
            hub = CaisseRecentBonsHub(
                data_manager=self.data_manager,
                on_view_articles=self._show_articles_for_bon,
                embed_status_panel=False,
                parent=self,
            )
            hub.bonsCountChanged.connect(self._update_mode_switcher_counts)
            self._recent_bons_hub = hub
            if hasattr(self, "main_stack"):
                if getattr(self, "_recent_bons_placeholder", None) is not None:
                    idx1 = self.main_stack.indexOf(self._recent_bons_placeholder)
                    self.main_stack.removeWidget(self._recent_bons_placeholder)
                    self._recent_bons_placeholder.deleteLater()
                    self._recent_bons_placeholder = None
                    self.main_stack.insertWidget(idx1 if idx1 >= 0 else 1, hub)
                if getattr(self, "_caisse_status_placeholder", None) is not None:
                    idx2 = self.main_stack.indexOf(self._caisse_status_placeholder)
                    self.main_stack.removeWidget(self._caisse_status_placeholder)
                    self._caisse_status_placeholder.deleteLater()
                    self._caisse_status_placeholder = None
                    self.main_stack.insertWidget(idx2 if idx2 >= 0 else 2, hub.caisse_status_panel)
        return self._recent_bons_hub

    @recent_bons_hub.setter
    def recent_bons_hub(self, value) -> None:
        self._recent_bons_hub = value

    def _on_caisse_mode_changed(self, mode_idx: int) -> None:
        if hasattr(self, "caisse_queue_actions_bar"):
            self.caisse_queue_actions_bar.setVisible(mode_idx == 0)
        if mode_idx in (1, 2):
            hub = self.recent_bons_hub
            if hasattr(self, "main_stack"):
                self.main_stack.setCurrentWidget(hub if mode_idx == 1 else hub.caisse_status_panel)
            if mode_idx == 1:
                hub.refresh_bons(fallback_orders=self._orders_queue)
            else:
                hub.refresh_caisse_status()
            return
        if hasattr(self, "main_stack"):
            self.main_stack.setCurrentIndex(mode_idx)
        if mode_idx == 0 and not self._initial_load_done:
            self.ensure_initial_loaded()

    def _update_mode_switcher_counts(self, recent_count: Optional[int] = None) -> None:
        if hasattr(self, "btn_mode_queue"):
            q_cnt = len(self._orders_queue or [])
            self.btn_mode_queue.setText(tr("desks.caisse.desk.mode_queue", count=q_cnt).replace("&", "&&"))
        if hasattr(self, "btn_mode_recent"):
            hub = getattr(self, "_recent_bons_hub", None)
            r_cnt = recent_count if recent_count is not None else (len(getattr(hub, "_all_bons", [])) if hub is not None else 0)
            self.btn_mode_recent.setText(tr("desks.caisse.desk.mode_recent", count=r_cnt).replace("&", "&&"))
        if hasattr(self, "btn_mode_caisse_status"):
            self.btn_mode_caisse_status.setText(tr("desks.caisse.desk.mode_caisse_status").replace("&", "&&"))
        if hasattr(self, "btn_new_wallet_versement"):
            self.btn_new_wallet_versement.setText(tr("desks.caisse.desk.btn_new_wallet_versement"))
            self.btn_new_wallet_versement.setToolTip(tr("desks.caisse.desk.btn_new_wallet_versement_tip"))

    def _print_selected_queue_bon(self) -> None:
        if not self._selected_order:
            return
        _call_pkg_print_bon_directly(self.data_manager, self._selected_order, parent_widget=self)

    def _show_articles_for_bon(self, bon: Dict[str, Any]) -> None:
        if not bon:
            return
        order_id = bon.get("Order_ID")
        lines = bon.get("lines")
        if not lines and self.data_manager and hasattr(self.data_manager, "bonds") and order_id:
            try:
                lines = self.data_manager.bonds.get_order_lines(order_id)
                bon["lines"] = lines
            except Exception as err:
                logger.error(f"Error loading order lines for articles dialog: {err}")
                lines = []
        dialog = OrderArticlesDialog(bon, parent=self, lines=lines)
        dialog.exec()

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.lbl_q.setText(tr("desks.caisse.desk.queue_title"))
        self.btn_remove_bon.setText(tr("desks.caisse.desk.btn_remove_bon"))
        self.btn_remove_bon.setToolTip(tr("desks.caisse.desk.btn_remove_bon_tooltip"))

        self.btn_filter_all.setToolTip(tr("desks.caisse.desk.chip_all_tooltip"))
        self.btn_filter_bc.setToolTip(tr("desks.caisse.desk.chip_bc_tooltip"))
        self.btn_filter_credit.setToolTip(tr("desks.caisse.desk.chip_credit_tooltip"))
        self.btn_filter_bl.setToolTip(tr("desks.caisse.desk.chip_bl_tooltip"))
        self.btn_filter_vrs.setToolTip(tr("desks.caisse.desk.chip_vrs_tooltip"))
        self._update_queue_summary_and_chips()

        self.txt_scan_bon.setPlaceholderText(tr("desks.caisse.desk.scan_placeholder"))
        self.btn_scan_find.setText(tr("desks.caisse.desk.btn_scan_find"))
        self.btn_clear_scan.setText(tr("desks.caisse.desk.btn_clear_scan"))
        self._update_scan_type_badge(self.txt_scan_bon.text())

        self.queue_table.setHorizontalHeaderLabels([
            tr("desks.caisse.desk.col_bon_no"),
            tr("desks.caisse.desk.col_client"),
            tr("desks.caisse.desk.col_bon_type"),
            tr("desks.caisse.desk.col_amount_ttc"),
            tr("desks.caisse.desk.col_status"),
        ])
        if self.queue_table.horizontalHeaderItem(3) is not None:
            self.queue_table.horizontalHeaderItem(3).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.queue_table.setToolTip("")

        self.lbl_settle.setText(tr("desks.caisse.desk.settle_title"))
        self.btn_view_articles.setToolTip(tr("desks.caisse.desk.btn_view_articles_tooltip"))
        if hasattr(self, "btn_print_selected_bon"):
            self.btn_print_selected_bon.setText(tr("desks.caisse.desk.btn_print_bon"))
            self.btn_print_selected_bon.setToolTip(
                tr("desks.caisse.desk.btn_print_bon_tooltip")
                if self._selected_order
                else tr("desks.caisse.desk.btn_print_bon_disabled_tip")
            )
        self._update_mode_switcher_counts()
        self.btn_inspect_wallet.setText(tr("desks.caisse.desk.btn_inspect_wallet"))
        self.btn_inspect_wallet.setToolTip(tr("desks.caisse.desk.btn_inspect_wallet_tooltip"))
        self.cb_wallet.setText(tr("desks.caisse.desk.cb_wallet"))
        self.btn_use_versement.setText(tr("desks.caisse.desk.btn_use_versement"))
        self.btn_use_versement.setToolTip(tr("desks.caisse.desk.btn_use_versement_tooltip"))
        self.btn_clear_applied_versement.setToolTip(tr("desks.caisse.desk.btn_clear_applied_versement_tooltip"))

        self.lbl_montant_cap.setText(tr("desks.caisse.desk.lbl_montant_cap"))
        self.lbl_reste_cap.setText(tr("desks.caisse.desk.lbl_reste_cap"))
        self.lbl_m.setText(tr("desks.caisse.desk.lbl_payment_method"))

        pm_keys = {
            "Cash": ("desks.caisse.desk.pm_cash", "desks.caisse.desk.pm_cash_tooltip"),
            "BaridiMob": ("desks.caisse.desk.pm_baridimob", "desks.caisse.desk.pm_baridimob_tooltip"),
            "TPE": ("desks.caisse.desk.pm_tpe", "desks.caisse.desk.pm_tpe_tooltip"),
            "CCP": ("desks.caisse.desk.pm_ccp", "desks.caisse.desk.pm_ccp_tooltip"),
        }
        for code, (lbl_k, tip_k) in pm_keys.items():
            pm_btn = self.payment_method_buttons.get(code)
            if pm_btn is not None:
                pm_btn.setText(tr(lbl_k))
                pm_btn.setToolTip(tr(tip_k))
        if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
            self.sub_account_picker.retranslate_ui()

        self.lbl_c.setText(tr("desks.caisse.desk.lbl_cash_received"))
        self.btn_exact_cash.setText(tr("desks.caisse.desk.btn_exact_cash"))
        self.btn_exact_cash.setToolTip(tr("desks.caisse.desk.btn_exact_cash_tooltip"))

        self.btn_val_bon_c.setText(tr("desks.caisse.desk.btn_val_bon_c"))
        self.btn_val_bon_c.setToolTip(tr("desks.caisse.desk.btn_val_bon_c_tooltip"))
        self.btn_val_credit.setText(tr("desks.caisse.desk.btn_val_credit"))
        self.btn_val_livraison.setText(tr("desks.caisse.desk.btn_val_livraison"))
        self.btn_val_livraison.setToolTip(tr("desks.caisse.desk.btn_val_livraison_tooltip"))
        self.btn_val_livraison_cod_later.setText(tr("desks.caisse.desk.btn_val_livraison_cod_later"))
        if hasattr(self, "chk_caisse_urgent"):
            self.chk_caisse_urgent.setText(tr("desks.caisse.desk.chk_urgent"))
            self.chk_caisse_urgent.setToolTip(tr("desks.caisse.desk.chk_urgent_tip"))
        if hasattr(self, "chk_bring_up"):
            self.chk_bring_up.setText(
                f"{tr('desks.caisse.desk.chk_bring_up')}  •  {tr('desks.caisse.desk.chk_bring_up_fast_tag')}"
            )
            self.chk_bring_up.setToolTip(tr("desks.caisse.desk.chk_bring_up_tip"))
        if hasattr(self, "btn_route_planner_caisse"):
            self.btn_route_planner_caisse.setText(tr("desks.caisse.desk.btn_route_planner"))
        if hasattr(self, "btn_warehouse_tasks_caisse"):
            self.btn_warehouse_tasks_caisse.setText(tr("desks.caisse.desk.btn_warehouse_tasks"))
        if hasattr(self, "btn_wh_slip_caisse"):
            self.btn_wh_slip_caisse.setToolTip(tr("desks.caisse.desk.btn_wh_slip_tip"))
            if hasattr(self, "_apply_wh_slip_badge_ui"):
                self._apply_wh_slip_badge_ui(getattr(self, "_wh_slip_pending_count", None))
        if hasattr(self, "btn_admin_drivers_map_caisse"):
            self.btn_admin_drivers_map_caisse.setText(tr("desks.caisse.desk.btn_drivers_map"))
        if hasattr(self, "btn_split_payment"):
            self.btn_split_payment.setText(tr("desks.caisse.desk.btn_split_payment"))
            self.btn_split_payment.setToolTip(tr("desks.caisse.desk.btn_split_payment_tip"))
        if hasattr(self, "lbl_tf_t"):
            self.lbl_tf_t.setText(tr("desks.caisse.desk.lbl_transport_fee"))
        if hasattr(self, "_transport_fee_btns") and 0 in self._transport_fee_btns:
            self._transport_fee_btns[0].setText(tr("desks.caisse.desk.transport_free"))
        if hasattr(self, "_tf_btn_custom"):
            self._tf_btn_custom.setText(tr("desks.caisse.desk.transport_custom"))
        self.btn_val_livraison_cod_later.setToolTip(tr("desks.caisse.desk.btn_val_livraison_cod_later_tooltip"))

        if hasattr(self, "lbl_bon_mode"):
            self.lbl_bon_mode.setText(tr("desks.caisse.desk.lbl_bon_mode"))
        for b_code, m_btn in getattr(self, "bon_mode_buttons", {}).items():
            m_btn.setText(tr(f"desks.caisse.desk.mode_chip_{b_code}"))
            m_btn.setToolTip(tr(f"desks.caisse.desk.mode_chip_{b_code}_tip"))
        self._update_numpad_toggle_label()

        self._populate_queue_table()
        self._refresh_selected_order_labels()
        self._update_action_buttons_for_order()
        self._recalculate_amounts()

    def _restore_caisse_splitter(self) -> None:
        try:
            saved = QSettings("StockLamPlus", "CashierDesk").value("splitter_sizes")
            if isinstance(saved, list) and len(saved) == 2:
                sizes = [int(s) for s in saved]
                tot = sizes[0] + sizes[1]
                # Ignore stale oversized/cramped splits saved from larger monitors
                if tot >= 910 and sizes[0] >= 480 and sizes[1] >= 430 and tot <= 1160:
                    self.splitter.setSizes(sizes)
                    return
        except Exception:
            pass
        self.splitter.setSizes([540, 490])

    def _save_caisse_splitter(self) -> None:
        try:
            QSettings("StockLamPlus", "CashierDesk").setValue("splitter_sizes", self.splitter.sizes())
        except Exception:
            pass

    def _on_payment_method_clicked(self, btn: QPushButton) -> None:
        base_code = str(btn.property("payment_code") or "Cash")
        if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
            self.sub_account_picker.refresh_accounts()
            self.sub_account_picker.sync_for_type(base_code)
            self._selected_payment_method = self.sub_account_picker.selected_code(base_code)
        else:
            self._selected_payment_method = base_code

    def _on_sub_account_changed(self) -> None:
        checked = self.payment_method_group.checkedButton() if hasattr(self, "payment_method_group") else None
        base_code = str(checked.property("payment_code") or "Cash") if checked is not None else "Cash"
        if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
            self._selected_payment_method = self.sub_account_picker.selected_code(base_code)

    def selected_payment_method(self) -> str:
        """Returns the currently selected payment method or specific sub-account code (e.g. 'CCP_2', 'TPE_2')."""
        checked = self.payment_method_group.checkedButton() if hasattr(self, "payment_method_group") else None
        base_code = str(checked.property("payment_code") or "Cash") if checked is not None else str(getattr(self, "_selected_payment_method", "Cash") or "Cash")
        if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
            return self.sub_account_picker.selected_code(base_code)
        return base_code

    def set_payment_method(self, code: str) -> None:
        """Programmatically selects a payment method tile (and specific CCP/TPE sub-account if passed)."""
        from database.treasury_manager import normalize_treasury_method

        raw = str(code or "Cash").strip() or "Cash"
        base = raw if raw in self.payment_method_buttons else normalize_treasury_method(raw)
        btn = self.payment_method_buttons.get(base)
        if btn is not None:
            btn.setChecked(True)
            if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
                self.sub_account_picker.refresh_accounts()
                self.sub_account_picker.sync_for_type(base, preferred_code=raw)
                self._selected_payment_method = self.sub_account_picker.selected_code(base)
            else:
                self._selected_payment_method = raw

    def _parse_cash_input(self) -> float:
        """Parses numeric cash input tolerating spaces and French decimal commas."""
        raw = (self.txt_cash.text() if hasattr(self, "txt_cash") else "").strip()
        if not raw:
            return 0.0
        normalized = raw.replace("\u00a0", "").replace(" ", "").replace(",", ".")
        try:
            return max(0.0, float(normalized))
        except ValueError:
            return 0.0

    def _on_type_chip_clicked(self, btn: QPushButton) -> None:
        self._active_type_filter = str(btn.property("filter_code") or "ALL")
        self._filter_queue_table(self.txt_scan_bon.text().strip() if hasattr(self, "txt_scan_bon") else "")

    def _effective_bond_type(self) -> str:
        if self._target_bond_type:
            return str(self._target_bond_type).upper()
        if self._selected_order:
            return str(self._selected_order.get("Bond_Type") or "BON_C").upper()
        return "BON_C"

    def _ensure_livraison_delivery_mode(self, order_dict: Optional[Dict[str, Any]]) -> None:
        """Rule: any PL (BON_LIVRAISON) order is automatically tagged WITH_DELIVERY (livraison)."""
        if isinstance(order_dict, dict):
            order_dict["Delivery_Mode"] = "WITH_DELIVERY"

    def _on_bon_mode_clicked(self, btn: QPushButton) -> None:
        if not self._selected_order:
            return
        code = str(btn.property("bon_mode_code") or "BON_C").upper()
        self._target_bond_type = code
        if code == "BON_LIVRAISON":
            self._ensure_livraison_delivery_mode(self._selected_order)
        if hasattr(self, "_sync_transport_fee_from_order"):
            self._sync_transport_fee_from_order(self._selected_order)
        # Rule: any full amount in all cases is PC (BON_C).
        # If switching from PC (which pre-fills full amount) to a non-PC mode while full amount is entered, reset cash to 0.
        if code != "BON_C":
            base_due = self._get_active_base_due()
            w_ded = self._get_wallet_deduction()
            cash_val = self._parse_cash_input()
            if base_due > 0.01 and (cash_val + w_ded) >= (base_due - 0.01):
                if hasattr(self, "txt_cash"):
                    self.txt_cash.blockSignals(True)
                    self.txt_cash.setText("0")
                    self.txt_cash.blockSignals(False)
        self._refresh_selected_order_labels()
        self._update_action_buttons_for_order()
        self._recalculate_amounts()

    def _sync_bon_mode_strip(self) -> None:
        if not hasattr(self, "bon_mode_strip"):
            return
        has_order = self._selected_order is not None
        status = str((self._selected_order or {}).get("Status") or "").upper()
        can_switch = has_order and status == "CONFIRMED_PENDING_PAYMENT"
        self.bon_mode_strip.setVisible(can_switch)
        eff_type = self._effective_bond_type()
        for b_code, m_btn in self.bon_mode_buttons.items():
            m_btn.setEnabled(can_switch)
            m_btn.blockSignals(True)
            m_btn.setChecked(can_switch and b_code == eff_type)
            m_btn.blockSignals(False)

    def _add_quick_cash(self, delta: int) -> None:
        raw = (self.txt_cash.text() or "").strip().replace(" ", "").replace(",", ".")
        try:
            cur = float(raw) if raw else 0.0
        except ValueError:
            cur = 0.0
        nxt = max(0.0, cur + float(delta))
        self.txt_cash.setText(f"{nxt:.0f}" if nxt.is_integer() else f"{nxt:.2f}")

    def _fill_exact_amount(self) -> None:
        self._recalculate_amounts()
        due = max(0.0, float(getattr(self, "_current_remaining_due", 0.0)))
        if due.is_integer():
            self.txt_cash.setText(str(int(due)))
        else:
            self.txt_cash.setText(f"{due:.2f}")
        # Selecting Exact (full amount) on any pending bon switches it automatically to PC (BON_C)
        if self._selected_order is not None:
            status = str(self._selected_order.get("Status") or "").upper()
            if status == "CONFIRMED_PENDING_PAYMENT" and self._effective_bond_type() != "BON_C":
                self._target_bond_type = "BON_C"
                self._sync_bon_mode_strip()
                self._refresh_selected_order_labels()
                self._update_action_buttons_for_order()
                self._recalculate_amounts()
        self.txt_cash.setFocus()
        self.txt_cash.selectAll()

    def _add_cash_increment(self, delta: int) -> None:
        cur = self._parse_cash_input()
        new_val = max(0.0, cur + delta)
        self.txt_cash.setText(str(int(new_val)) if new_val.is_integer() else f"{new_val:.2f}")

    def _on_touch_numpad_key(self, key: str) -> None:
        """Handles touch keypad input directly into Montant Reçu (txt_cash)."""
        if key == "✓":
            self._trigger_primary_validation()
            return
        if not self.txt_cash.isEnabled():
            return
        if key == "Exact":
            self._fill_exact_amount()
            return
        if key == "C":
            self.txt_cash.setText("0")
            return
        raw = self.txt_cash.text().strip().replace(" ", "").replace(",", ".")
        if key == "⌫":
            next_val = raw[:-1] if len(raw) > 1 else "0"
            self.txt_cash.setText(next_val or "0")
            return
        if key == ".":
            if "." not in raw:
                self.txt_cash.setText((raw or "0") + ".")
            return
        # Numeric keys ('0'-'9', '00', '000')
        if raw in ("", "0"):
            self.txt_cash.setText("0" if set(key) == {"0"} else key)
        else:
            if len(raw) < 12:
                self.txt_cash.setText(raw + key)

    def _trigger_primary_validation(self) -> None:
        """Executes the active primary validation button when pressing Enter in Montant Reçu."""
        if not self._selected_order:
            return
        if not self.btn_val_bon_c.isHidden() and self.btn_val_bon_c.isEnabled():
            self._finalize_bon_c()
        elif not self.btn_val_livraison.isHidden() and self.btn_val_livraison.isEnabled():
            self._handle_bon_livraison()
        elif not self.btn_val_credit.isHidden() and self.btn_val_credit.isEnabled():
            self._authorize_bon_credit()
