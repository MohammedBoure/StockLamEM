# -*- coding: utf-8 -*-
"""HID barcode routing, product lookup, tiered/purchase pricing, and cart insertion."""

import math
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtWidgets import QMessageBox

from i18n import tr

from ._constants import logger


class _OrderScannerPricingMixin:
    """HID barcode routing, product lookup, tiered/purchase pricing, and cart insertion."""

    def _resolve_session_for_device(self, device_id: str) -> str:
        clean_dev = str(device_id).strip()

        # 1. Device already mapped in hid_manager to an existing session
        bound_sid = self.hid_manager.get_session_for_device(clean_dev)
        if bound_sid and bound_sid in self._sessions:
            return bound_sid

        # 2. Device recorded in _sessions
        for sid, sdata in self._sessions.items():
            if sdata.get("scanner_id") == clean_dev:
                self.hid_manager.bind_scanner_to_session(clean_dev, sid)
                return sid

        # 3. Only auto-bind the initial empty SESSION_1 if it is the sole session and has no cart items
        if len(self._sessions) == 1:
            sole_sid, sole_data = next(iter(self._sessions.items()))
            if not sole_data.get("scanner_id") and not sole_data.get("cart"):
                self.bind_scanner_to_session(sole_sid, clean_dev)
                return sole_sid

        # 4. Brand new device (different from first device): automatically create new session (unlimited)
        new_sid = self._create_new_session(scanner_id=clean_dev)
        sdata = self._sessions[new_sid]
        self.lbl_scanner_status.setText(tr("desks.order.status_new_scanner_session", scanner_id=clean_dev))
        return new_sid

    def _on_any_scanner_input(self, device_id: str, barcode: str, session_id: Optional[str] = None) -> None:
        """Entry point called by MultiScannerHIDManager when a complete barcode arrives."""
        from PySide6.QtCore import QThread
        if QThread.currentThread() == self.thread():
            self._process_scanned_barcode(str(device_id), str(barcode))
        else:
            self.scanDispatched.emit(str(device_id), str(barcode))

    def _process_scanned_barcode(self, device_id: str, barcode: str) -> None:
        """Main GUI thread barcode handler resolving device to session and adding product to cart."""
        target_sid = self._resolve_session_for_device(device_id)
        self._on_scanner_input_for_session(target_sid, device_id, barcode)

    def _find_product_by_barcode(self, barcode: str) -> Optional[Dict[str, Any]]:
        """
        Universal barcode resolver for Order Desk:
        Matches barcode against:
        - serial tracking manager (checking Products_Master, Inventory_Batches, Product_Serials)
        - catalog cache (with comma-separated barcode support and composite barcodes)
        - database catalog reload
        The barcode is strictly used for theoretical product recognition; no serial is locked in cart.
        """
        clean_bc = str(barcode or "").strip()
        if not clean_bc:
            return None

        # 1. Ask serial_tracking_manager if available
        if self.data_manager and hasattr(self.data_manager, "serials"):
            if hasattr(self.data_manager.serials, "find_product_by_any_barcode"):
                try:
                    found = self.data_manager.serials.find_product_by_any_barcode(
                        clean_bc, prefer_split_main=True
                    )
                except TypeError:
                    found = self.data_manager.serials.find_product_by_any_barcode(clean_bc)
                if found:
                    return found

        # 2. Check in-memory catalog cache (exact Barcode first, then Ref, then Product_ID)
        cache = getattr(self, "_catalog_cache", [])
        for p in cache:
            p_bar = str(p.get("Barcode") or "").strip()
            p_partner_bar = str(p.get("Split_Partner_Barcode") or "").strip()
            bar_tokens = [t.strip() for t in (p_bar + "," + p_partner_bar).split(",") if t.strip()]
            if clean_bc in bar_tokens or p_bar == clean_bc or (p_partner_bar and p_partner_bar == clean_bc):
                return p
            if "::" in clean_bc and clean_bc.split("::")[0] == str(p.get("Product_ID")):
                return p
        for p in cache:
            p_ref = str(p.get("Primary_Ref") or p.get("Manuf_Cat_No") or "").strip()
            if p_ref and p_ref == clean_bc:
                return p
        for p in cache:
            if str(p.get("Product_ID")) == clean_bc:
                return p

        # 3. If cache was filtered, check if data_manager can reload without filter
        if self.data_manager and hasattr(self.data_manager, "serials"):
            full_items = self.data_manager.serials.get_catalog_with_theoretical_stock(search=clean_bc)
            if full_items:
                return full_items[0]

        return None

    def _on_search_return_pressed(self) -> None:
        """Handles enter key / scanner wedge in the search field to auto-add matched barcode product."""
        query = self.txt_search.text().strip()
        if not query:
            return
        matched_prod = self._find_product_by_barcode(query)
        if matched_prod:
            self._add_product_to_session(self._active_session_id, matched_prod)
            self.txt_search.blockSignals(True)
            self.txt_search.clear()
            self.txt_search.blockSignals(False)
            self.refresh_catalog()
            s_label = self._sessions.get(self._active_session_id, {}).get("label", tr("desks.order.session_fallback"))
            self.lbl_scanner_status.setText(
                tr("desks.order.status_barcode_added", label=s_label, product_name=matched_prod.get("Product_Name"))
            )
        else:
            self.refresh_catalog()

    def _on_scanner_input_for_session(self, session_id: str, device_id: str, barcode: str) -> None:
        """Routes a barcode scan directly into its bound session's cart without disturbing other sessions."""
        clean_bc = barcode.strip()
        matched_prod = self._find_product_by_barcode(clean_bc)

        if matched_prod:
            self._add_product_to_session(session_id, matched_prod)
            self._mark_session_event(session_id)
            s_label = self._sessions.get(session_id, {}).get("label", session_id)
            self.lbl_scanner_status.setText(
                tr(
                    "desks.order.status_scan_added",
                    device_id=device_id,
                    label=s_label,
                    product_name=matched_prod.get("Product_Name"),
                )
            )
        else:
            self._mark_session_event(session_id)
            self.lbl_scanner_status.setText(
                tr("desks.order.status_scan_not_found", device_id=device_id, barcode=clean_bc)
            )

    def _get_client_tiered_price(self, session_id: str, prod: Dict[str, Any]) -> float:
        """Determines the appropriate unit price TTC based on explicit user dropdown selection or the active client's Price_Tier."""
        if prod.get("selected_price_ttc") is not None:
            return float(prod["selected_price_ttc"])

        base_price = float(prod.get("Unit_Price_TTC") or prod.get("Default_Selling_Price_HT") or 0.0)
        p1 = float(prod.get("Price_1_TTC") or base_price)
        p2 = float(prod.get("Price_2_TTC") or (p1 * 0.95))
        p3 = float(prod.get("Price_3_TTC") or (p1 * 0.90))

        client_id = None
        if hasattr(self, "_sessions") and session_id in self._sessions:
            client_id = self._sessions[session_id].get("client_id")

        tier = "Prix_1"
        if client_id and hasattr(self, "_clients_cache"):
            for c in self._clients_cache:
                if c.get("Client_ID") == client_id:
                    tier = str(c.get("Price_Tier") or "Prix_1")
                    break

        if "prix_3" in tier.lower() or "gros" in tier.lower():
            return p3
        elif "prix_2" in tier.lower() or "demi" in tier.lower():
            return p2
        return p1

    def _get_last_nonzero_purchase_price(self, product_id: int) -> float:
        """Return the most recent non-zero purchase cost for a product from Inventory_Batches."""
        pid = int(product_id or 0)
        if pid <= 0 or not self.data_manager or not hasattr(self.data_manager, "get_db_connection"):
            return 0.0
        cache = getattr(self, "_last_purchase_price_cache", None)
        if cache is None:
            cache = {}
            self._last_purchase_price_cache = cache
        if pid in cache:
            return cache[pid]
        val = 0.0
        try:
            with self.data_manager.get_db_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT Unit_Price_Received
                    FROM Inventory_Batches
                    WHERE Product_ID = %s AND Unit_Price_Received > 0
                    ORDER BY Batch_ID DESC
                    LIMIT 1
                    """,
                    (pid,),
                )
                row = cur.fetchone()
                if row and row[0] is not None:
                    cand = float(row[0] or 0.0)
                    if cand > 0 and math.isfinite(cand):
                        val = round(cand, 2)
        except Exception:
            val = 0.0
        cache[pid] = val
        return val

    @staticmethod
    def _extract_purchase_price(prod: Dict[str, Any]) -> float:
        raw = (
            prod.get("Purchase_Price_TTC")
            or prod.get("Purchase_Price")
            or prod.get("Unit_Cost_Landed")
            or prod.get("Unit_Price_Received")
            or prod.get("purchase_price")
            or 0.0
        )
        try:
            val = float(raw or 0.0)
            return round(val, 2) if val > 0 and math.isfinite(val) else 0.0
        except (TypeError, ValueError):
            return 0.0

    def _resolve_catalog_product_by_id(self, product_id: int) -> Optional[Dict[str, Any]]:
        pid_target = int(product_id)
        for p in getattr(self, "_catalog_data", []) or []:
            if int(p.get("Product_ID") or 0) == pid_target:
                return p
        if self.data_manager and hasattr(self.data_manager, "serials"):
            try:
                rows = self.data_manager.serials.get_catalog_with_theoretical_stock(
                    product_id=pid_target, only_available=False
                ) or []
                if rows:
                    return rows[0]
            except Exception:
                pass
        return None

    def _resolve_linked_bundle_entries(
        self, session_id: str, prod: Dict[str, Any], qty_to_add: int = 1, price_tier: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Retourne la liste des produits à ajouter ensemble (produit principal + compagnons à prix 0).
        Si l'utilisateur scanne/sélectionne le produit compagnon (0 DA), résout automatiquement
        son produit principal (avec son prix) + tous ses compagnons liés.
        """
        pid = int(prod["Product_ID"])
        bundle = None
        if self.data_manager and hasattr(self.data_manager, "products") and hasattr(self.data_manager.products, "get_linked_bundle_for_product"):
            try:
                bundle = self.data_manager.products.get_linked_bundle_for_product(pid)
            except Exception as err:
                logger.warning(f"Linked bundle resolution failed for #{pid}: {err}")

        if not bundle or not bundle.get("companion_ids"):
            return [{"prod": prod, "qty": int(qty_to_add), "is_companion": False, "main_pid": None, "qpu": 1}]

        main_pid = int(bundle["main_product_id"])
        comp_ids = [int(c) for c in bundle.get("companion_ids") or []]
        qty_map = bundle.get("companion_qty_map") or {}

        main_prod = prod if main_pid == pid else self._resolve_catalog_product_by_id(main_pid)
        entries: List[Dict[str, Any]] = []
        if main_prod is not None:
            entries.append({"prod": main_prod, "qty": int(qty_to_add), "is_companion": False, "main_pid": None, "qpu": 1})
        else:
            entries.append({"prod": prod, "qty": int(qty_to_add), "is_companion": False, "main_pid": None, "qpu": 1})

        for cid in comp_ids:
            c_prod = prod if cid == pid else self._resolve_catalog_product_by_id(cid)
            if c_prod is None:
                continue
            if str(c_prod.get("Split_Role") or "").upper() == "EXT" or cid == int(prod.get("Split_Partner_ID") or 0):
                continue
            qpu = max(1, int(qty_map.get(cid, 1)))
            entries.append({
                "prod": c_prod,
                "qty": int(qty_to_add) * qpu,
                "is_companion": True,
                "main_pid": main_pid,
                "qpu": qpu,
            })
        return entries

    def _add_entries_to_session_cart(
        self,
        session_id: str,
        entries: List[Dict[str, Any]],
        price_tier: Optional[str] = None,
        show_dialogs: bool = True,
    ) -> Tuple[bool, str]:
        cart = self._sessions[session_id]["cart"]

        # 1. Atomic stock pre-check for all entries in the linked bundle
        external_source_choices: Dict[int, str] = {}
        for ent in entries:
            ep = ent["prod"]
            epid = int(ep["Product_ID"])
            eqty = int(ent["qty"])
            phys = int(ep.get("Physical_Qty") or ep.get("Physical_Stock_Qty") or 0)
            avail = int(ep.get("Available_Theoretical_Qty") or 0)
            existing = next((it for it in cart if int(it["product_id"]) == epid), None)
            new_total = (int(existing["quantity"]) if existing else 0) + eqty
            if existing and str(existing.get("fulfillment_source") or "TAHER").upper() != "TAHER":
                external_source_choices[epid] = str(existing.get("fulfillment_source")).upper()
                continue
            if avail <= 0:
                msg = tr("desks.order.mobile_out_of_stock", name=ep.get("Product_Name"))
                if show_dialogs:
                    box = QMessageBox(self)
                    box.setIcon(QMessageBox.Question)
                    box.setWindowTitle("المخزون = 0 في محل الطاهير")
                    box.setText(
                        f"المنتج غير متوفر في محل الطاهير:\n<b>{ep.get('Product_Name')}</b>\n\n"
                        "هل يُحضر مباشرة من مكان آخر؟"
                    )
                    btn_bouch = box.addButton("🏭 مخزن بوشرقة", QMessageBox.AcceptRole)
                    btn_jijel = box.addButton("📍 محل جيجل كنيوة", QMessageBox.AcceptRole)
                    box.addButton("إلغاء", QMessageBox.RejectRole)
                    box.exec()
                    clicked = box.clickedButton()
                    if clicked == btn_bouch:
                        external_source_choices[epid] = "ETS_KENIOUA"
                        continue
                    if clicked == btn_jijel:
                        external_source_choices[epid] = "JIJEL_CASINO"
                        continue
                return False, msg
            if new_total > avail:
                msg = tr("desks.order.mobile_insufficient_stock", avail=avail)
                if show_dialogs:
                    QMessageBox.warning(
                        self,
                        tr("desks.order.msg_insufficient_stock_title"),
                        f"{tr('desks.order.msg_insufficient_stock_body', avail=avail)}\n({ep.get('Product_Name')})",
                    )
                return False, msg

        # 2. Apply additions to cart
        for ent in entries:
            ep = ent["prod"]
            epid = int(ep["Product_ID"])
            eqty = int(ent["qty"])
            avail = int(ep.get("Available_Theoretical_Qty") or 0)
            is_comp = bool(ent.get("is_companion"))
            existing = next((it for it in cart if int(it["product_id"]) == epid), None)
            if existing:
                existing["quantity"] += eqty
                if is_comp and not existing.get("linked_main_product_id"):
                    existing["linked_main_product_id"] = ent.get("main_pid")
                    existing["linked_qty_per_unit"] = ent.get("qpu", 1)
                continue

            if is_comp:
                unit_price = 0.0
                purchase_price = 0.0
            else:
                if price_tier == "Prix_3":
                    unit_price = float(ep.get("Price_3_TTC") or ep.get("Price_1_TTC") or ep.get("Unit_Price_TTC") or 0)
                elif price_tier == "Prix_2":
                    unit_price = float(ep.get("Price_2_TTC") or ep.get("Price_1_TTC") or ep.get("Unit_Price_TTC") or 0)
                elif price_tier == "Prix_1":
                    unit_price = float(ep.get("Price_1_TTC") or ep.get("Unit_Price_TTC") or 0)
                else:
                    unit_price = self._get_client_tiered_price(session_id, ep)
                purchase_price = self._extract_purchase_price(ep)
                if purchase_price <= 0:
                    purchase_price = self._get_last_nonzero_purchase_price(epid)

            ref_price = float(
                ep.get("Price_1_TTC")
                or ep.get("Unit_Price_TTC")
                or ep.get("Default_Selling_Price_HT")
                or ep.get("Selling_Price_1")
                or unit_price
                or 0.0
            )
            ep_phys = int(ep.get("Physical_Qty") or ep.get("Physical_Stock_Qty") or 0)
            f_src = external_source_choices.get(epid, "TAHER")
            cart_max = 999 if f_src != "TAHER" else (max(999, ep_phys, avail) if ep_phys > 0 else max(1, avail))
            cart_item = {
                "product_id": epid,
                "fulfillment_source": f_src,
                "mark": str(ep.get("Brand_Mark") or ""),
                "name": str(ep.get("Product_Name") or ""),
                "ref": str(
                    ep.get("Primary_Ref")
                    or ep.get("Manuf_Cat_No")
                    or ep.get("Reference")
                    or ep.get("Product_Code")
                    or ep.get("Barcode")
                    or "---"
                ),
                "barcode": str(ep.get("Barcode") or "").strip(),
                "coloure": str(ep.get("Color_Finish") or "Standard"),
                "unit_price_ttc": unit_price,
                "purchase_price": purchase_price,
                "ref_selling_price": round(ref_price, 2) if ref_price > 0 else 0.0,
                "quantity": eqty,
                "max_avail": cart_max,
            }
            if is_comp:
                cart_item["linked_main_product_id"] = ent.get("main_pid")
                cart_item["linked_qty_per_unit"] = ent.get("qpu", 1)
            cart.append(cart_item)

        return True, ""

    def _add_product_to_session(self, session_id: str, prod: Dict[str, Any]) -> None:
        if session_id not in self._sessions:
            return
        entries = self._resolve_linked_bundle_entries(session_id, prod, qty_to_add=1)
        ok, _ = self._add_entries_to_session_cart(session_id, entries, show_dialogs=True)
        if not ok:
            return
        if session_id == self._active_session_id:
            self._refresh_cart_ui()
            added_main_pids = {
                int(ent["prod"]["Product_ID"])
                for ent in entries
                if not ent.get("is_companion") and ent.get("prod", {}).get("Product_ID")
            }
            cart_items = self._sessions[session_id]["cart"]
            if any(
                int(c.get("product_id") or 0) in added_main_pids
                and not c.get("linked_main_product_id")
                and float(c.get("unit_price_ttc") or 0.0) <= 0.0
                for c in cart_items
            ):
                self._show_cart_price_error(tr("desks.order.warn_zero_price_line"))
        self._update_tab_label(session_id)
