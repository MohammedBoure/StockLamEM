# -*- coding: utf-8 -*-

"""Queue refresh and filtering mixin for DispatchDeskWidget."""

from typing import Any, Dict, List
from i18n import tr
from ui.async_loader import run_async, set_loading
import logging

logger = logging.getLogger("StockLam.UI.DispatchDesk")


class _DispatchFiltersMixin:
    """Queue refresh, type/status classification, and live filtering logic."""

    def refresh_dispatch_queue(self) -> None:
        self._initial_load_done = True
        dm = self.data_manager
        db_obj = getattr(dm, "db", None) if dm is not None else None

        def _fetch() -> Dict[str, Any]:
            transporters = self._fetch_transporters_raw(dm)
            orders: List[Dict[str, Any]] = []
            if dm and hasattr(dm, "bonds"):
                try:
                    orders = dm.bonds.get_dispatch_order_queue(include_completed=True) or []
                except TypeError:
                    orders = dm.bonds.get_dispatch_order_queue() or []
                except Exception as err:
                    logger.error(f"Error fetching dispatch queue: {err}")
                    orders = []

            filtered_orders = [
                o for o in orders
                if str(o.get("Bond_Type") or "").upper() != "BON_VERSEMENT"
            ]
            returns_by_oid = self._fetch_return_totals_by_oid(dm, filtered_orders)

            be_slips: List[Dict[str, Any]] = []
            pending_be_count = 0
            if db_obj is not None:
                try:
                    from database.warehouse_slip_manager import list_slips
                    be_slips = list_slips(limit=50, only_pending=False, status_filter=None, db=db_obj) or []
                    pending_be_count = sum(
                        1 for s in be_slips if str(s.get("Status") or "PENDING").upper() == "PENDING"
                    )
                except Exception:
                    be_slips = []
                    pending_be_count = 0

            entry_traces_count = 0
            if dm is not None:
                try:
                    from database.reception_trace import count_today_receptions
                    entry_traces_count = int(count_today_receptions(data_manager=dm) or 0)
                except Exception:
                    entry_traces_count = 0

            target_device = self._fetch_target_pc_raw(dm)

            return {
                "transporters": transporters,
                "orders": filtered_orders,
                "returns_by_oid": returns_by_oid,
                "be_slips": be_slips,
                "pending_be_count": pending_be_count,
                "entry_traces_count": entry_traces_count,
                "target_device": target_device,
            }

        def _on_success(payload: Dict[str, Any]) -> None:
            self._transporters_cache = payload.get("transporters") or []
            self._returns_by_oid = payload.get("returns_by_oid") or {}
            self._cached_be_slips = payload.get("be_slips") or []
            self._pending_be_count = int(payload.get("pending_be_count") or 0)
            self._entry_traces_count = int(payload.get("entry_traces_count") or 0)
            self._cached_target_device = payload.get("target_device")
            self._target_device_loaded = True

            if hasattr(self, "_apply_entry_traces_badge_ui"):
                self._apply_entry_traces_badge_ui(self._entry_traces_count)
            self._update_target_pc_ui()

            self._all_dispatch_orders = payload.get("orders") or []
            current_bring_up_ids = {
                int(o.get("Order_ID"))
                for o in self._all_dispatch_orders
                if (
                    o.get("Order_ID")
                    and not self._is_order_completed(o)
                    and self._order_short_type(o) == "PC"
                    and self._is_bring_up_order(o)
                )
            }
            seen_ids = getattr(self, "_seen_bring_up_ids", None)
            if seen_ids is None:
                self._seen_bring_up_ids = set(current_bring_up_ids)
            else:
                new_ids = current_bring_up_ids - seen_ids
                self._seen_bring_up_ids = set(current_bring_up_ids)
                if new_ids and self._is_bring_up_sound_enabled():
                    self._notify_bring_up_orders(new_ids)
            current_urgent_ids = {
                int(o.get("Order_ID"))
                for o in self._all_dispatch_orders
                if (
                    o.get("Order_ID")
                    and not self._is_order_completed(o)
                    and self._is_urgent_order(o)
                )
            }
            seen_urg = getattr(self, "_seen_urgent_ids", None)
            if seen_urg is None:
                self._seen_urgent_ids = set(current_urgent_ids)
            else:
                new_urg = current_urgent_ids - seen_urg
                self._seen_urgent_ids = set(current_urgent_ids)
                if new_urg and self._is_bring_up_sound_enabled():
                    self._notify_bring_up_orders(new_urg)

            current_delivery_ids = {
                int(o.get("Order_ID"))
                for o in self._all_dispatch_orders
                if (
                    o.get("Order_ID")
                    and not self._is_order_completed(o)
                    and str(o.get("Delivery_Mode") or "").upper() == "WITH_DELIVERY"
                )
            }
            seen_deliv = getattr(self, "_seen_delivery_ids", None)
            if seen_deliv is None:
                self._seen_delivery_ids = set(current_delivery_ids)
            else:
                new_deliv = current_delivery_ids - seen_deliv
                self._seen_delivery_ids = set(current_delivery_ids)
                if new_deliv and self._is_bring_up_sound_enabled():
                    self._notify_bring_up_orders(new_deliv)

            self._update_filter_counts()
            self._apply_order_filters()
            if hasattr(self, "queueUpdated"):
                self.queueUpdated.emit()

        def _on_loading(active: bool) -> None:
            set_loading(getattr(self, "_loading_bar", None), active)

        run_async(
            self,
            "dispatch_queue",
            _fetch,
            _on_success,
            on_loading=_on_loading,
        )

    def _reset_order_filters(self) -> None:
        if hasattr(self, "btn_status_all"):
            self.btn_status_all.setChecked(True)
        if hasattr(self, "btn_filter_all"):
            self.btn_filter_all.setChecked(True)
        if hasattr(self, "txt_order_search"):
            self.txt_order_search.clear()
        self._apply_order_filters()
        self._focus_primary_input()

    @staticmethod
    def _order_short_type(order: Dict[str, Any]) -> str:
        b_type = str(order.get("Bond_Type") or "").strip().upper()
        if b_type == "BON_LIVRAISON":
            return "PL"
        if b_type == "BON_CREDIT":
            return "CR"
        if b_type == "BON_C":
            return "PC"
        ord_num = str(order.get("Order_Number") or "").upper()
        if ord_num.startswith(("3-PL", "PL-", "3-BLV", "BLV-")):
            return "PL"
        if ord_num.startswith(("2-CR", "CR-", "2-BCR", "BCR-")):
            return "CR"
        return "PC"

    @staticmethod
    def _is_order_completed(order: Dict[str, Any]) -> bool:
        if "Is_Completed" in order:
            return bool(order.get("Is_Completed"))
        return str(order.get("Status") or "").upper() in ("COMPLETED", "DISPATCHED_PENDING_COD")

    def _update_filter_counts(self) -> None:
        orders = self._all_dispatch_orders
        pending_cnt = sum(1 for o in orders if not self._is_order_completed(o))
        completed_cnt = len(orders) - pending_cnt

        self.btn_status_pending.setText(tr("desks.dispatch.chip_pending", count=pending_cnt))
        self.btn_status_completed.setText(tr("desks.dispatch.chip_completed", count=completed_cnt))
        self.btn_status_all.setText(tr("desks.dispatch.chip_all", count=len(orders)))

        pc_cnt = sum(1 for o in orders if self._order_short_type(o) == "PC")
        pl_cnt = sum(1 for o in orders if self._order_short_type(o) == "PL")
        cr_cnt = sum(1 for o in orders if self._order_short_type(o) == "CR")
        up_cnt = sum(
            1
            for o in orders
            if self._order_short_type(o) == "PC" and self._is_bring_up_order(o)
        )
        self.btn_filter_all.setText(tr("desks.dispatch.type_all", count=len(orders)))
        self.btn_filter_pc.setText(tr("desks.dispatch.type_pc", count=pc_cnt))
        self.btn_filter_pl.setText(tr("desks.dispatch.type_pl", count=pl_cnt))
        self.btn_filter_cr.setText(tr("desks.dispatch.type_cr", count=cr_cnt))
        if hasattr(self, "btn_filter_bring_up"):
            self.btn_filter_bring_up.setText(tr("desks.dispatch.type_bring_up", count=up_cnt))
        if hasattr(self, "btn_filter_urgent"):
            urg_cnt = sum(1 for o in orders if self._is_urgent_order(o))
            self.btn_filter_urgent.setText(tr("desks.dispatch.type_urgent", count=urg_cnt))

    def _on_dispatch_date_filter_changed(self) -> None:
        if hasattr(self, "cmb_date_filter") and hasattr(self, "date_dispatch_filter"):
            self.date_dispatch_filter.setVisible(str(self.cmb_date_filter.currentData() or "ALL") == "CUSTOM")
        self._apply_order_filters()

    def _apply_order_filters(self) -> None:
        orders = self._all_dispatch_orders
        status_code = "ALL"
        if self._status_filter_group.checkedButton():
            status_code = str(self._status_filter_group.checkedButton().property("status_code") or "ALL")

        date_mode = str(self.cmb_date_filter.currentData() or "ALL") if hasattr(self, "cmb_date_filter") else "ALL"
        target_date_str = ""
        if date_mode == "TODAY":
            from PySide6.QtCore import QDate
            target_date_str = QDate.currentDate().toString("yyyy-MM-dd")
        elif date_mode == "YESTERDAY":
            from PySide6.QtCore import QDate
            target_date_str = QDate.currentDate().addDays(-1).toString("yyyy-MM-dd")
        elif date_mode == "CUSTOM" and hasattr(self, "date_dispatch_filter"):
            target_date_str = self.date_dispatch_filter.date().toString("yyyy-MM-dd")

        type_code = "ALL"
        if self._type_filter_group.checkedButton():
            type_code = str(self._type_filter_group.checkedButton().property("filter_code") or "ALL")

        q = self.txt_order_search.text().strip().lower()
        q_norm = q.replace("-", "").replace(" ", "")

        filtered: List[Dict[str, Any]] = []
        for o in orders:
            is_comp = self._is_order_completed(o)
            if status_code == "PENDING" and is_comp:
                continue
            if status_code == "COMPLETED" and not is_comp:
                continue

            if target_date_str:
                ord_d = str(o.get("Order_Date") or "")[:10]
                exit_d = str(o.get("Exit_Timestamp") or "")[:10]
                if target_date_str not in (ord_d, exit_d):
                    continue

            short_t = self._order_short_type(o)
            if type_code == "BRING_UP":
                if not (short_t == "PC" and self._is_bring_up_order(o)):
                    continue
            elif type_code == "URGENT":
                if not self._is_urgent_order(o):
                    continue
            elif type_code != "ALL" and short_t != type_code:
                continue

            if q:
                ord_num = str(o.get("Order_Number") or "").lower()
                ord_norm = ord_num.replace("-", "").replace(" ", "")
                exit_num = str(o.get("Exit_Bond_Number") or "").lower()
                client_name = str(o.get("Client_Name") or "").lower()
                phone = str(o.get("Client_Phone") or o.get("Phone") or "").lower()
                phone_norm = phone.replace("-", "").replace(" ", "")
                transporter_name = str(o.get("Transporter_Name") or "").lower()
                transporter_phone = str(o.get("Transporter_Phone") or "").lower()
                deliv_hay = " ".join([
                    str(o.get("Delivery_Address") or ""),
                    str(o.get("Delivery_Phone") or ""),
                    str(o.get("Delivery_Notes") or ""),
                    str(o.get("Delivery_Mode") or ""),
                ]).lower()
                line_codes = " ".join(
                    f"{ln.get('Barcode', '')} {ln.get('Manuf_Cat_No', '')} {ln.get('Batch_Barcodes', '')}"
                    for ln in (o.get("lines") or [])
                ).lower()
                if not (
                    q in ord_num
                    or (q_norm and q_norm in ord_norm)
                    or q in exit_num
                    or q in client_name
                    or q in phone
                    or (q_norm and q_norm in phone_norm)
                    or q in transporter_name
                    or q in transporter_phone
                    or q in deliv_hay
                    or q in line_codes
                ):
                    continue
            filtered.append(o)

        def _priority_key(o: Dict[str, Any]):
            is_c = self._is_order_completed(o)
            d_mode = str(o.get("Delivery_Mode") or "").upper()
            d_sched = str(o.get("Delivery_Schedule_Type") or "").upper()
            d_req_str = str(o.get("Delivery_Requested_At") or "").strip()[:19]
            oid = int(o.get("Order_ID") or 0)
            if is_c:
                # Completed: In-delivery first, then delivered (newest first)
                deliv_rank = 1 if self._is_delivery_delivered(o) else 0
                return (1, deliv_rank, "", -oid)
            # Pending: 1=Urgent, 2=Bring-up, 3=Client called, 4=Scheduled delivery, 5=Sans livraison, 6=ON_CALL
            if self._is_urgent_order(o):
                p_rank = 0
            elif self._is_bring_up_order(o):
                p_rank = 1
            elif self._is_client_called_order(o):
                p_rank = 2
            elif d_mode == "WITH_DELIVERY" and d_sched != "ON_CALL":
                p_rank = 3
            elif d_sched == "ON_CALL":
                p_rank = 5
            else:
                p_rank = 4
            # Earlier scheduled time first (orders without a time sort after timed ones within same priority)
            time_key = d_req_str if d_req_str else "9999-99-99 99:99:99"
            return (0, p_rank, time_key, oid)

        filtered.sort(key=_priority_key)

        self._dispatch_orders = filtered
        self._populate_bons_table()
