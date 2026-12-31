# -*- coding: utf-8 -*-
"""Sync polling, refresh, filtering, and KPI update mixin for BonPaymentsWorkspaceWidget."""

import logging
import time
from typing import Any, Dict, List

from i18n import tr
from ui.async_loader import run_async, set_loading
from ui.formatting import format_money_ltr
from ..bon_payments_dialogs import _resolve_bonds_manager


logger = logging.getLogger("StockLam.UI.BonPaymentsWorkspace")


class _WorkspaceDataFiltersMixin:
    """Polls sync signatures, reloads bons, applies search/status/date/transporter filters, updates KPIs."""

    def _poll_sync_updates(self) -> None:
        """Refresh Bons list automatically off the UI thread when another PC mutates orders while visible."""
        from PySide6.QtWidgets import QApplication
        if not self.isVisible() or not self._bonds_mgr:
            return
        if QApplication.activeModalWidget() is not None:
            return
        if hasattr(self, "txt_search") and self.txt_search.hasFocus():
            return
        get_sig = getattr(self._bonds_mgr, "get_sync_signature", None)
        if not callable(get_sig):
            return

        def _fetch_sig() -> str:
            try:
                res = get_sig()
                return res if isinstance(res, str) else ""
            except Exception as err:
                logger.debug(f"Background bon sync poll error: {err}")
                return ""

        def _on_sig(sig: str) -> None:
            if not sig:
                return
            if self._last_sync_sig is None:
                self._last_sync_sig = sig
                return
            if sig == self._last_sync_sig:
                return
            self._last_sync_sig = sig
            if not self.isVisible() or QApplication.activeModalWidget() is not None:
                return
            if hasattr(self, "txt_search") and self.txt_search.hasFocus():
                return
            self.refresh_bons()

        run_async(self, "bon_payments_sync_sig", _fetch_sig, _on_sig)

    def _set_status_filter(self, code: str) -> None:
        self._active_status_filter = code
        self._apply_filters()

    def _refresh_transporter_filter_options(self) -> None:
        combo = getattr(self, "cbo_transporter_filter", None)
        if combo is None:
            return
        cur_val = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(tr("versement.workspace.filter_all_transporters"), "__ALL__")
        combo.addItem(tr("versement.workspace.filter_no_transporter"), "__NONE__")
        seen = set()
        for bon in getattr(self, "_all_bons", []):
            t_name = str(bon.get("Transporter_Name") or "").strip()
            if t_name and t_name.lower() not in seen:
                seen.add(t_name.lower())
                combo.addItem(t_name, t_name)
        idx = combo.findData(cur_val) if cur_val else 0
        combo.setCurrentIndex(idx if idx >= 0 else 0)
        combo.blockSignals(False)

    def _on_date_filter_toggled(self, checked: bool) -> None:
        if hasattr(self, "date_from"):
            self.date_from.setEnabled(bool(checked))
        if hasattr(self, "date_to"):
            self.date_to.setEnabled(bool(checked))
        self._apply_filters()

    def _reset_filters(self) -> None:
        self._active_status_filter = "ALL"
        if hasattr(self, "btn_filter_all"):
            self.btn_filter_all.setChecked(True)
        if hasattr(self, "txt_search"):
            self.txt_search.clear()
        if hasattr(self, "cbo_transporter_filter"):
            self.cbo_transporter_filter.setCurrentIndex(0)
        if hasattr(self, "cbo_stock_filter"):
            self.cbo_stock_filter.setCurrentIndex(0)
        if hasattr(self, "chk_date_filter"):
            self.chk_date_filter.setChecked(False)
        self._apply_filters()
        if hasattr(self, "txt_search"):
            self.txt_search.setFocus()

    def refresh_bons(self) -> None:
        """Reloads bons of the configured Bond_Type (or ALL) asynchronously from BondLifecycleManager."""
        self._last_refresh_monotonic = time.monotonic()
        if self._bonds_mgr is None:
            self._bonds_mgr = _resolve_bonds_manager(self.data_manager)

        mgr = self._bonds_mgr
        bond_type = self.bond_type

        def _fetch() -> List[Dict[str, Any]]:
            raw_rows: Any = []
            if mgr is not None and hasattr(mgr, "get_bons_with_payments"):
                try:
                    try:
                        raw_rows = mgr.get_bons_with_payments(bond_type=bond_type, include_cancelled=True)
                    except TypeError:
                        raw_rows = mgr.get_bons_with_payments(bond_type=bond_type)
                except Exception as err:
                    logger.error(f"Failed loading bons for {bond_type}: {err}")
                    raw_rows = []
            if isinstance(raw_rows, (list, tuple)):
                return [dict(r) for r in raw_rows]
            return []

        def _on_success(rows: List[Dict[str, Any]]) -> None:
            self._last_refresh_monotonic = time.monotonic()
            self._all_bons = rows
            self._refresh_transporter_filter_options()
            self._apply_filters()

        def _on_loading(active: bool) -> None:
            set_loading(getattr(self, "_loading_bar", None), active)

        run_async(
            self,
            "bon_payments_list",
            _fetch,
            _on_success,
            on_loading=_on_loading,
        )

    def _apply_filters(self) -> None:
        q = (self.txt_search.text() or "").strip().lower()
        sf = self._active_status_filter
        tf = self.cbo_transporter_filter.currentData() if hasattr(self, "cbo_transporter_filter") else "__ALL__"
        skf = self.cbo_stock_filter.currentData() if hasattr(self, "cbo_stock_filter") else "__ALL__"
        use_date = bool(getattr(self, "chk_date_filter", None) and self.chk_date_filter.isChecked())
        d_from = self.date_from.date().toString("yyyy-MM-dd") if use_date and hasattr(self, "date_from") else ""
        d_to = self.date_to.date().toString("yyyy-MM-dd") if use_date and hasattr(self, "date_to") else ""

        filtered: List[Dict[str, Any]] = []
        for bon in self._all_bons:
            state = str(bon.get("Payment_State") or "").upper()
            if not state:
                if str(bon.get("Status") or "").upper() == "CANCELLED":
                    state = "CANCELLED"
                else:
                    rem = float(bon.get("Remaining_Amount") or 0.0)
                    paid = float(bon.get("Total_Paid") or 0.0)
                    tot = float(bon.get("Total_Amount_TTC") or 0.0)
                    state = "SURPLUS" if (paid - tot) > 0.01 else ("PAID" if rem <= 0.01 else ("PARTIAL" if paid > 0.01 else "UNPAID"))

            btype = str(bon.get("Bond_Type") or "").strip().upper()
            if sf == "CANCELLED":
                if state != "CANCELLED":
                    continue
            elif state == "CANCELLED":
                continue
            elif sf in ("BON_C", "BON_LIVRAISON", "BON_CREDIT", "BON_VERSEMENT"):
                if btype != sf:
                    continue
            elif sf == "UNPAID_PARTIAL" and state in ("PAID", "SURPLUS"):
                continue
            elif sf == "PAID" and state != "PAID":
                continue
            elif sf == "SURPLUS" and state != "SURPLUS":
                continue

            if use_date:
                bon_dt = str(bon.get("Order_Date") or bon.get("Invoice_Date") or "")[:10]
                if not bon_dt or (d_from and bon_dt < d_from) or (d_to and bon_dt > d_to):
                    continue

            if self.bond_type in ("BON_LIVRAISON", "ALL") and tf and tf != "__ALL__":
                t_name = str(bon.get("Transporter_Name") or "").strip()
                if tf == "__NONE__":
                    if t_name:
                        continue
                elif t_name.lower() != str(tf).strip().lower():
                    continue

            if self.bond_type == "ALL" and skf and skf != "__ALL__":
                if str(bon.get("Stock_State") or "PENDING").upper() != str(skf).upper():
                    continue

            if q:
                haystack = " ".join(
                    str(bon.get(k) or "")
                    for k in (
                        "Order_Number",
                        "Invoice_No",
                        "Client_Name",
                        "Client_Phone",
                        "Delivery_Address",
                        "Delivery_Phone",
                        "Delivery_Notes",
                        "Transporter_Name",
                        "Transporter_Phone",
                    )
                ).lower()
                if q not in haystack:
                    continue

            filtered.append(bon)

        self._filtered_bons = filtered
        self._update_kpis()
        self._populate_table()

    def _update_kpis(self) -> None:
        count = len(self._filtered_bons)
        sum_total = sum(float(b.get("Total_Amount_TTC") or 0.0) for b in self._filtered_bons)
        sum_paid = sum(float(b.get("Total_Paid") or 0.0) for b in self._filtered_bons)
        sum_rem = sum(float(b.get("Remaining_Amount") or 0.0) for b in self._filtered_bons)

        self.lbl_kpi_count.setText(str(count))
        self.lbl_kpi_total.setText(format_money_ltr(sum_total, currency="DA"))
        self.lbl_kpi_paid.setText(format_money_ltr(sum_paid, currency="DA"))
        self.lbl_kpi_rem.setText(format_money_ltr(sum_rem, currency="DA"))
        self.lbl_footer_info.setText(tr("versement.workspace.footer_count", count=count))

        # Update segmented filter chip counts across all loaded bons
        total_all = 0
        pending_count = 0
        surplus_count = 0
        paid_count = 0
        cancelled_count = 0
        type_counts = {"BON_C": 0, "BON_LIVRAISON": 0, "BON_CREDIT": 0, "BON_VERSEMENT": 0}
        for bon in self._all_bons:
            state = str(bon.get("Payment_State") or "").upper()
            if not state:
                if str(bon.get("Status") or "").upper() == "CANCELLED":
                    state = "CANCELLED"
                else:
                    rem = float(bon.get("Remaining_Amount") or 0.0)
                    paid = float(bon.get("Total_Paid") or 0.0)
                    tot = float(bon.get("Total_Amount_TTC") or 0.0)
                    state = "SURPLUS" if (paid - tot) > 0.01 else ("PAID" if rem <= 0.01 else ("PARTIAL" if paid > 0.01 else "UNPAID"))
            if state == "CANCELLED":
                cancelled_count += 1
                continue
            total_all += 1
            bt = str(bon.get("Bond_Type") or "").strip().upper()
            if bt in type_counts:
                type_counts[bt] += 1
            if state == "SURPLUS":
                surplus_count += 1
            elif state == "PAID":
                paid_count += 1
            else:
                pending_count += 1

        self.btn_filter_all.setText(tr("versement.workspace.filter_all_count", count=total_all))
        if self.bond_type == "ALL":
            self.btn_filter_pc.setText(f"PC ({type_counts['BON_C']})")
            self.btn_filter_pl.setText(f"PL ({type_counts['BON_LIVRAISON']})")
            self.btn_filter_cr.setText(f"CR ({type_counts['BON_CREDIT']})")
            self.btn_filter_vrs.setText(tr("versement.workspace.filter_vrs_count", count=type_counts["BON_VERSEMENT"]))
        else:
            self.btn_filter_pending.setText(tr("versement.workspace.filter_pending_count", count=pending_count))
            if hasattr(self, "btn_filter_surplus"):
                self.btn_filter_surplus.setText(tr("desks.caisse.unified.filter_surplus", count=surplus_count))
            self.btn_filter_paid.setText(tr("versement.workspace.filter_paid_count", count=paid_count))
        if hasattr(self, "btn_filter_cancelled"):
            self.btn_filter_cancelled.setText(tr("versement.workspace.filter_cancelled_count", count=cancelled_count))
