# -*- coding: utf-8 -*-
"""Data loading and state refresh mixin for BonUnifiedDetailDialog."""

import logging

from PySide6.QtCore import QDateTime

logger = logging.getLogger("StockLam.UI.BonUnifiedDetailDialog")


class _UnifiedBonStateMixin:
    """Loads catalog/clients and reloads order lines, payments, history, and delivery controls."""

    def _load_catalog_and_clients(self) -> None:
        if not self.data_manager:
            return
        if not self.read_only:
            try:
                serials = getattr(self.data_manager, "serials", None)
                if serials is not None and hasattr(serials, "get_catalog_with_theoretical_stock"):
                    try:
                        raw_cat = serials.get_catalog_with_theoretical_stock(only_available=False)
                    except TypeError:
                        raw_cat = serials.get_catalog_with_theoretical_stock()
                    self._catalog_items = list(raw_cat or [])
            except Exception as err:
                logger.warning(f"Catalog load skipped: {err}")
        try:
            if hasattr(self.data_manager, "clients") and hasattr(self.data_manager.clients, "get_all_clients"):
                self._clients_list = list(self.data_manager.clients.get_all_clients() or [])
        except Exception as err:
            logger.warning(f"Clients load skipped: {err}")

    def _reload_bon_state(self, preserve_lines: bool = False) -> None:
        if self._bonds_mgr and self.order_id:
            try:
                fetched = self._bonds_mgr.get_order_by_id(self.order_id)
                if isinstance(fetched, dict):
                    self._order_full = fetched
            except Exception as err:
                logger.error(f"Error loading order #{self.order_id}: {err}")
            try:
                pdata = self._bonds_mgr.get_bon_payments(self.order_id) or {}
                self._pay_summary = dict(pdata.get("bon") or {})
                self._payments = list(pdata.get("payments") or [])
            except Exception as err:
                logger.error(f"Error loading payments #{self.order_id}: {err}")
            try:
                if hasattr(self._bonds_mgr, "get_bon_history"):
                    self._history_rows = list(self._bonds_mgr.get_bon_history(self.order_id) or [])
            except Exception as err:
                logger.error(f"Error loading history #{self.order_id}: {err}")

        if not self._order_full:
            self._order_full = dict(self.bon_data)

        self._ord_num = str(self._order_full.get("Order_Number") or self.bon_data.get("Order_Number") or f"#{self.order_id}")
        self._total_paid = float(
            self._pay_summary.get("Total_Paid")
            if self._pay_summary.get("Total_Paid") is not None
            else (
                self._order_full.get("Amount_Paid_So_Far")
                or self.bon_data.get("Total_Paid")
                or self.bon_data.get("Amount_Paid_So_Far")
                or 0.0
            )
        )

        # Populate editable lines (keep unsaved in-memory edits when refreshing delivery/header only)
        if not preserve_lines:
            self._lines_load_failed = False
            raw_lines = self._order_full.get("lines") or []
            if not raw_lines and self._bonds_mgr and hasattr(self._bonds_mgr, "get_order_lines") and self.order_id:
                try:
                    raw_lines = self._bonds_mgr.get_order_lines(self.order_id) or []
                except Exception as err:
                    logger.error(f"Error loading order lines for #{self.order_id}: {err}")
                    raw_lines = []
                    self._lines_load_failed = True
            if not raw_lines and float(self._order_full.get("Total_Amount_TTC") or 0.0) > 0.01:
                logger.warning(
                    f"Order #{self.order_id} ({self._ord_num}) has Total_Amount_TTC="
                    f"{self._order_full.get('Total_Amount_TTC')} but 0 loaded lines."
                )
                self._lines_load_failed = True
            self._bon_lines = []
            for ln in raw_lines:
                self._bon_lines.append(
                    {
                        "line_id": int(ln.get("Line_ID") or 0),
                        "product_id": int(ln.get("Product_ID") or 0),
                        "name": str(ln.get("Product_Name") or f"Produit #{ln.get('Product_ID', '')}"),
                        "brand": str(ln.get("Brand_Mark") or ""),
                        "color": str(ln.get("Color_Finish") or ln.get("Requested_Color") or ""),
                        "barcode": str(ln.get("Barcode") or ""),
                        "quantity": max(1, int(ln.get("Quantity_Ordered") or 1)),
                        "dispatched": int(ln.get("Quantity_Dispatched") or 0),
                        "unit_price_ttc": float(ln.get("Unit_Price_TTC") or 0.0),
                        "fulfillment_source": str(ln.get("Fulfillment_Source") or "TAHER").strip().upper(),
                    }
                )

        # Populate client & delivery controls
        cur_cid = int(self._order_full.get("Client_ID") or self.bon_data.get("Client_ID") or 0)
        if hasattr(self, "cmb_client"):
            self.cmb_client.blockSignals(True)
            idx = self.cmb_client.findData(cur_cid)
            if idx < 0 and cur_cid > 0:
                cname = str(self._order_full.get("Client_Name") or f"Client #{cur_cid}")
                self.cmb_client.addItem(f"{cname} (#{cur_cid})", cur_cid)
                idx = self.cmb_client.findData(cur_cid)
            self.cmb_client.setCurrentIndex(max(0, idx))
            self.cmb_client.blockSignals(False)

        if hasattr(self, "chk_delivery"):
            dmode = str(self._order_full.get("Delivery_Mode") or "").upper()
            btype = str(self._order_full.get("Bond_Type") or "").upper()
            self.chk_delivery.setChecked(dmode == "WITH_DELIVERY" or btype == "BON_LIVRAISON")
            self.txt_deliv_addr.setText(str(self._order_full.get("Delivery_Address") or ""))
            deliv_ph = str(self._order_full.get("Delivery_Phone") or "").strip()
            if not deliv_ph:
                deliv_ph = str(self._order_full.get("Client_Phone") or self.bon_data.get("Client_Phone") or "").strip()
            self.txt_deliv_phone.setText(deliv_ph)
            self.txt_deliv_notes.setText(str(self._order_full.get("Delivery_Notes") or ""))
            if hasattr(self, "cmb_sched_type"):
                st_raw = str(self._order_full.get("Delivery_Schedule_Type") or "ON_CALL").upper()
                si = self.cmb_sched_type.findData(st_raw)
                self.cmb_sched_type.setCurrentIndex(si if si >= 0 else 0)
            if hasattr(self, "dt_sched_at"):
                req_raw = str(self._order_full.get("Delivery_Requested_At") or "").strip()[:19]
                parsed_dt = QDateTime.fromString(req_raw, "yyyy-MM-dd HH:mm:ss") if req_raw else QDateTime()
                if not parsed_dt.isValid() and req_raw:
                    parsed_dt = QDateTime.fromString(req_raw[:16], "yyyy-MM-dd HH:mm")
                self.dt_sched_at.setDateTime(parsed_dt if parsed_dt.isValid() else QDateTime.currentDateTime().addSecs(3600))
            if hasattr(self, "_sync_sched_controls"):
                self._sync_sched_controls()
            if hasattr(self, "lbl_deliv_summary"):
                from i18n import tr
                if dmode == "WITH_DELIVERY" or btype == "BON_LIVRAISON":
                    _addr_s = str(self._order_full.get("Delivery_Address") or "—").strip()
                    _ph_s = deliv_ph or "—"
                    _req_s = str(self._order_full.get("Delivery_Requested_At") or "").strip()[:16]
                    _st_s = str(self._order_full.get("Delivery_Schedule_Type") or "ON_CALL").upper()
                    _when_s = (
                        _req_s
                        if (_st_s == "SCHEDULED" and _req_s)
                        else tr(
                            "versement.unified.deliv_when_client_call"
                            if _st_s == "ON_CALL"
                            else "versement.unified.deliv_when_store_call"
                        )
                    )
                    _drv_s = str(self._order_full.get("Transporter_Name") or "").strip() or tr(
                        "versement.delivery_edit.driver_unassigned"
                    )
                    _summary_txt = tr(
                        "versement.unified.deliv_summary_with",
                        addr=_addr_s,
                        phone=_ph_s,
                        when=_when_s,
                        driver=_drv_s,
                    )
                    for _tofu in ("⏰ ", "⏰", "🚛 ", "🚛", "🚚 ", "🚚", "📍 ", "📍", "📞 ", "📞", "🏪 ", "🏪"):
                        _summary_txt = _summary_txt.replace(_tofu, "")
                    self.lbl_deliv_summary.setText(_summary_txt.strip())
                    self.lbl_deliv_summary.setStyleSheet(
                        "background:#F0FDFA; color:#0F766E; border:1px solid #99F6E4; "
                        "border-radius:7px; padding:6px 10px; font-size:12px; font-weight:700;"
                    )
                else:
                    _pickup_txt = tr("versement.unified.deliv_summary_pickup")
                    for _tofu in ("🏪 ", "🏪", "🚚 ", "🚚"):
                        _pickup_txt = _pickup_txt.replace(_tofu, "")
                    self.lbl_deliv_summary.setText(_pickup_txt.strip())
                    self.lbl_deliv_summary.setStyleSheet(
                        "background:#F8FAFC; color:#475569; border:1px solid #CBD5E1; "
                        "border-radius:7px; padding:6px 10px; font-size:12px; font-weight:700;"
                    )

        self._refresh_header_badges()
        self._filter_catalog()
        self._rebuild_lines_table()
        self._render_money_tab()
        self._render_history_tab()
