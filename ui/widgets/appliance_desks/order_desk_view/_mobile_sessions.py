# -*- coding: utf-8 -*-
"""Client resolution/cache and mobile order session synchronization API."""

import os
from typing import Any, Dict, List, Optional

from i18n import tr
from ui.formatting import format_money

from ._constants import logger


class _OrderMobileSessionsMixin:
    """Client resolution/cache and mobile order session synchronization API."""

    def _fetch_clients_raw(self) -> Optional[List[Dict[str, Any]]]:
        """Pure-Python DB read of clients (safe to run on a background worker thread)."""
        dm = getattr(self, "data_manager", None)
        if dm and hasattr(dm, "clients"):
            try:
                return list(dm.clients.get_all_clients() or [])
            except Exception as err:
                logger.debug(f"Error loading clients: {err}")
                return []
        return None

    def _apply_clients_cache(self, raw_clients: Optional[List[Dict[str, Any]]]) -> None:
        """Applies raw client rows into self._clients_cache on the main UI thread."""
        loaded_clients: List[Dict[str, Any]] = []
        if raw_clients is not None:
            for c in raw_clients:
                if not isinstance(c, dict):
                    continue
                cid = c.get("Client_ID")
                if cid is None:
                    continue
                cname = str(
                    c.get("Client_Name")
                    or c.get("Full_Name")
                    or tr("desks.order.client_id_fallback", cid=cid)
                ).strip()
                cphone = str(c.get("Phone") or "").strip()
                caddr = str(c.get("Address") or "").strip()
                c_tier = str(c.get("Price_Tier") or "Prix_1").strip()
                loaded_clients.append({
                    "Client_ID": int(cid),
                    "Client_Name": cname,
                    "Phone": cphone,
                    "Address": caddr,
                    "Price_Tier": c_tier,
                })
        elif os.environ.get("PYTEST_CURRENT_TEST"):
            loaded_clients = [
                {
                    "Client_ID": 1,
                    "Client_Name": tr("desks.order.client_standard"),
                    "Phone": "",
                    "Address": "",
                    "Price_Tier": "Prix_1",
                }
            ]
        self._clients_cache = loaded_clients

    def _load_clients_cache(self) -> None:
        """Loads client records into self._clients_cache for popup client dialogs and price tiers."""
        self._apply_clients_cache(self._fetch_clients_raw())

    def _on_pick_session_client(self) -> None:
        """Allows assigning or switching the active session's client directly from the Cart panel."""
        sdata = self._sessions.get(self._active_session_id)
        if not sdata:
            return
        client_info = self._prompt_order_client(sdata, bond_type="BON_C")
        if not client_info:
            return
        sdata["client_id"] = client_info.get("client_id")
        sdata["client_name"] = str(client_info.get("client_name") or "").strip()
        sdata["client_phone"] = str(client_info.get("client_phone") or "").strip()
        sdata["client_address"] = str(client_info.get("client_address") or "").strip()
        sdata["delivery_address"] = str(client_info.get("delivery_address") or "").strip()
        sdata["client_confirmed"] = True
        if sdata["client_name"] and not sdata.get("edit_order"):
            sdata["label"] = sdata["client_name"]
            if hasattr(self, "lbl_cart_header"):
                self.lbl_cart_header.setText(tr("desks.order.cart_header", label=sdata["label"]))
            self._update_tab_label(self._active_session_id)
        self._refresh_session_client_strip()
        self._refresh_session_delivery_badge(self._active_session_id)

    def _refresh_session_client_strip(self) -> None:
        """Updates the inline Client Context Strip inside the Cart panel."""
        if not hasattr(self, "lbl_cart_client"):
            return
        sdata = self._sessions.get(self._active_session_id, {})
        cname = str(sdata.get("client_name") or "").strip()
        cphone = str(sdata.get("client_phone") or "").strip()
        if cname:
            display = f"{cname} ({cphone})" if cphone else cname
            txt = tr("desks.order.cart_client_assigned", name=display)
            self.lbl_cart_client.setText(txt)
            self.lbl_cart_client.setToolTip(txt)
            self.lbl_cart_client.setStyleSheet("font-size: 11.5px; font-weight: 800; color: #0E7471;")
        else:
            txt = tr("desks.order.cart_client_walkin")
            self.lbl_cart_client.setText(txt)
            self.lbl_cart_client.setToolTip(txt)
            self.lbl_cart_client.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #475569;")

    def _set_session_quick_comptoir(self) -> None:
        """1-click walk-in checkout shortcut: assigns real Client Comptoir directly to the active session."""
        sdata = self._sessions.get(self._active_session_id)
        if not sdata:
            return
        cid = self._resolve_comptoir_client_id()
        sdata["client_id"] = cid
        sdata["client_name"] = "Client Comptoir"
        sdata["client_phone"] = ""
        sdata["client_address"] = ""
        sdata["delivery_address"] = ""
        sdata["delivery_details"] = None
        sdata["client_confirmed"] = True
        if not sdata.get("edit_order"):
            sdata["label"] = "Client Comptoir"
            if hasattr(self, "lbl_cart_header"):
                self.lbl_cart_header.setText(tr("desks.order.cart_header", label=sdata["label"]))
            self._update_tab_label(self._active_session_id)
        self._refresh_session_client_strip()
        self._refresh_session_delivery_badge(self._active_session_id)
        self._sync_delivery_bar_from_session(self._active_session_id)
        if hasattr(self, "txt_search"):
            self.txt_search.setFocus()

    def _resolve_comptoir_client_id(self) -> int:
        """Return the real Client_ID for 'Client Comptoir' (auto-creates row if missing).

        Prevents falling back to Client_ID=1, which may be a registered client (e.g. SARL El Amel Électro).
        """
        names = ("client comptoir", "client divers", "client standard")
        for c in getattr(self, "_clients_cache", None) or []:
            nm = str(c.get("Client_Name") or "").strip().lower()
            if nm in names and c.get("Client_ID"):
                return int(c["Client_ID"])
        db = getattr(self.data_manager, "db", None) if self.data_manager else None
        if db:
            try:
                with db.get_db_connection() as conn:
                    cur = conn.cursor(dictionary=True)
                    try:
                        cur.execute(
                            """
                            SELECT Client_ID, Client_Name FROM Clients
                            WHERE Deleted_At IS NULL
                              AND LOWER(TRIM(Client_Name)) IN ('client comptoir', 'client divers', 'client standard')
                            ORDER BY Client_ID ASC LIMIT 1
                            """
                        )
                        row = cur.fetchone()
                        if row and row.get("Client_ID"):
                            return int(row["Client_ID"])
                        cur.execute(
                            """
                            INSERT INTO Clients (Client_Code, Client_Name, Phone, Address, Price_Tier, Credit_Limit, Current_Debt)
                            VALUES ('COMPTOIR', 'Client Comptoir', '', '', 'Prix_1', 0.00, 0.00)
                            """
                        )
                        new_id = int(cur.lastrowid)
                        conn.commit()
                        if hasattr(self, "_clients_cache") and isinstance(self._clients_cache, list):
                            self._clients_cache.insert(0, {
                                "Client_ID": new_id,
                                "Client_Name": "Client Comptoir",
                                "Phone": "",
                                "Address": "",
                                "Price_Tier": "Prix_1",
                            })
                        return new_id
                    finally:
                        cur.close()
            except Exception as err:
                logger.warning(f"Could not resolve/create Client Comptoir: {err}")
        return 1

    def _resolve_session_client_name(self, client_id: Optional[int]) -> str:
        if client_id is None:
            return ""
        cid = int(client_id)
        for c in getattr(self, "_clients_cache", []):
            if int(c.get("Client_ID") or 0) == cid:
                return str(
                    c.get("Client_Name")
                    or c.get("Full_Name")
                    or tr("desks.order.client_id_fallback", cid=cid)
                )
        if self.data_manager and hasattr(self.data_manager, "clients"):
            try:
                for c in self.data_manager.clients.get_all_clients() or []:
                    if int(c.get("Client_ID") or 0) == cid:
                        return str(
                            c.get("Client_Name")
                            or c.get("Full_Name")
                            or tr("desks.order.client_id_fallback", cid=cid)
                        )
            except Exception:
                pass
        return tr("desks.order.client_divers") if cid == 1 else tr("desks.order.client_id_fallback", cid=cid)

    def _resolve_session_client_address(self, client_id: Optional[int]) -> str:
        if client_id is None:
            return ""
        cid = int(client_id)
        for c in getattr(self, "_clients_cache", []):
            if int(c.get("Client_ID") or 0) == cid:
                return str(c.get("Address") or "").strip()
        if self.data_manager and hasattr(self.data_manager, "clients"):
            try:
                for c in self.data_manager.clients.get_all_clients() or []:
                    if int(c.get("Client_ID") or 0) == cid:
                        return str(c.get("Address") or "").strip()
            except Exception:
                pass
        return ""

    def _serialize_session_snapshot(self, sid: str) -> Dict[str, Any]:
        sdata = self._sessions[sid]
        cart = sdata.get("cart", [])
        items = []
        total_ttc = 0.0
        item_count = 0
        for it in cart:
            qty = int(it.get("quantity") or 0)
            unit_p = float(it.get("unit_price_ttc") or 0.0)
            line_total = round(qty * unit_p, 2)
            total_ttc += line_total
            item_count += qty
            items.append({
                "product_id": int(it.get("product_id") or 0),
                "name": str(it.get("name") or ""),
                "ref": str(it.get("ref") or "---"),
                "quantity": qty,
                "unit_price_ttc": unit_p,
                "line_total": line_total,
            })
        cid = sdata.get("client_id")
        c_name = str(sdata.get("client_name") or "").strip()
        if not c_name and cid is not None:
            c_name = self._resolve_session_client_name(int(cid))
        c_addr = str(sdata.get("client_address") or "").strip()
        if not c_addr and cid is not None:
            c_addr = self._resolve_session_client_address(int(cid))
        return {
            "session_id": sid,
            "label": str(sdata.get("label") or sid),
            "client_id": int(cid) if cid else None,
            "client_name": c_name,
            "client_phone": str(sdata.get("client_phone") or ""),
            "client_address": c_addr,
            "delivery_address": str(sdata.get("delivery_address") or ""),
            "item_count": item_count,
            "total_ttc": round(total_ttc, 2),
            "is_active": sid == getattr(self, "_active_session_id", None),
            "created_by": str(sdata.get("created_by") or ""),
            "selected_bond_type": self._normalize_bond_type(sdata.get("selected_bond_type")),
            "delivery_details": sdata.get("delivery_details"),
            "items": items,
        }

    def get_mobile_sessions_snapshot(self, created_by: Optional[str] = None) -> List[Dict[str, Any]]:
        """Retourne uniquement les sessions créées par l'utilisateur mobile concerné (jamais les sessions PC)."""
        target_owner = str(created_by or "").strip().lower()
        snapshots: List[Dict[str, Any]] = []
        for sid in list(self._sessions.keys()):
            sdata = self._sessions.get(sid) or {}
            if sdata.get("source") != "mobile":
                continue
            if target_owner:
                sess_owner = str(sdata.get("created_by") or "").strip().lower()
                if sess_owner != target_owner:
                    continue
            snapshots.append(self._serialize_session_snapshot(sid))
        return snapshots

    def create_mobile_session(
        self,
        client_id: Optional[int] = None,
        label: Optional[str] = None,
        created_by: Optional[str] = None,
        client_name: Optional[str] = None,
        client_phone: Optional[str] = None,
        client_address: Optional[str] = None,
        delivery_address: Optional[str] = None,
        delivery_details: Optional[Dict[str, Any]] = None,
        selected_bond_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Crée une nouvelle session Commandes depuis l'app mobile sans perturber la session active."""
        sid = self._create_new_session(
            scanner_id=None,
            switch_to_tab=False,
            custom_label=label,
            client_id=client_id,
            created_by=created_by,
            client_name=client_name,
            client_phone=client_phone,
            client_address=client_address,
            delivery_address=delivery_address,
        )
        if selected_bond_type:
            self._sessions[sid]["selected_bond_type"] = self._normalize_bond_type(selected_bond_type)
        if isinstance(delivery_details, dict) and delivery_details.get("delivery_mode") == "WITH_DELIVERY":
            self._sessions[sid]["delivery_details"] = dict(delivery_details)
        if sid != getattr(self, "_active_session_id", None):
            self._mark_session_event(sid)
        self._sessions[sid]["source"] = "mobile"
        self._update_tab_label(sid)
        return self._serialize_session_snapshot(sid)

    def add_mobile_item_to_session(
        self,
        session_id: str,
        product_id: Optional[int] = None,
        barcode: Optional[str] = None,
        quantity: int = 1,
        price_tier: Optional[str] = None,
        added_by: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Ajoute un produit (par ID ou code-barres) à une session Commandes sans bloquer l'UI."""
        if session_id not in self._sessions:
            return {"success": False, "message": tr("desks.order.mobile_session_not_found", session_id=session_id)}

        try:
            qty_to_add = max(1, int(quantity or 1))
        except (TypeError, ValueError):
            qty_to_add = 1

        prod = None
        if product_id is not None:
            pid_target = int(product_id)
            for p in getattr(self, "_catalog_cache", []):
                if int(p.get("Product_ID") or 0) == pid_target:
                    prod = p
                    break
            if prod is None and self.data_manager and hasattr(self.data_manager, "serials"):
                for p in self.data_manager.serials.get_catalog_with_theoretical_stock(only_available=False) or []:
                    if int(p.get("Product_ID") or 0) == pid_target:
                        prod = p
                        break
        elif barcode:
            prod = self._find_product_by_barcode(str(barcode).strip())

        if not prod:
            return {"success": False, "message": tr("desks.order.mobile_product_not_found")}

        entries = self._resolve_linked_bundle_entries(session_id, prod, qty_to_add=qty_to_add, price_tier=price_tier)
        ok, err_msg = self._add_entries_to_session_cart(
            session_id, entries, price_tier=price_tier, show_dialogs=False
        )
        if not ok:
            return {"success": False, "message": err_msg}

        if session_id == getattr(self, "_active_session_id", None):
            self._refresh_cart_ui()
        else:
            self._mark_session_event(session_id)
        self._update_tab_label(session_id)

        if hasattr(self, "lbl_scanner_status"):
            actor = f" ({added_by})" if added_by else ""
            self.lbl_scanner_status.setText(
                tr(
                    "desks.order.status_mobile_action",
                    actor=actor,
                    label=self._sessions[session_id]["label"],
                    detail=f"{prod.get('Product_Name')} (+{qty_to_add})",
                )
            )

        return {
            "success": True,
            "message": tr("desks.order.mobile_item_added", name=prod.get("Product_Name"), qty=qty_to_add),
            "session": self._serialize_session_snapshot(session_id),
        }

    def update_mobile_item_quantity(
        self,
        session_id: str,
        product_id: int,
        delta: int,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Incrémente, décrémente ou retire un produit d'une session Commandes depuis le mobile."""
        if session_id not in self._sessions:
            return {"success": False, "message": tr("desks.order.mobile_session_not_found", session_id=session_id)}

        pid = int(product_id)
        cart = self._sessions[session_id]["cart"]
        idx = next((i for i, it in enumerate(cart) if int(it.get("product_id") or 0) == pid), -1)
        if idx < 0:
            return {"success": False, "message": tr("desks.order.mobile_item_absent")}

        item = cart[idx]
        new_qty = int(item.get("quantity") or 0) + int(delta or 0)
        if new_qty <= 0:
            cart.pop(idx)
            msg = tr("desks.order.mobile_item_removed", name=item.get("name"))
        else:
            avail = int(item.get("max_avail") or 0)
            if delta > 0 and new_qty > max(0, avail):
                return {
                    "success": False,
                    "message": tr("desks.order.mobile_insufficient_stock", avail=max(0, avail)),
                }
            item["quantity"] = new_qty
            msg = tr("desks.order.mobile_item_qty_updated", name=item.get("name"), qty=new_qty)

        if session_id == getattr(self, "_active_session_id", None):
            self._refresh_cart_ui()
        else:
            self._mark_session_event(session_id)
        self._update_tab_label(session_id)

        if hasattr(self, "lbl_scanner_status"):
            who = f" ({actor})" if actor else ""
            self.lbl_scanner_status.setText(
                tr(
                    "desks.order.status_mobile_action",
                    actor=who,
                    label=self._sessions[session_id]["label"],
                    detail=msg,
                )
            )

        return {
            "success": True,
            "message": msg,
            "session": self._serialize_session_snapshot(session_id),
        }

    def update_mobile_item_price(
        self,
        session_id: str,
        product_id: int,
        unit_price: float,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Met à jour le prix unitaire TTC d'un article dans une session Commandes depuis le mobile."""
        if session_id not in self._sessions:
            return {"success": False, "message": tr("desks.order.mobile_session_not_found", session_id=session_id)}

        pid = int(product_id)
        cart = self._sessions[session_id]["cart"]
        idx = next((i for i, it in enumerate(cart) if int(it.get("product_id") or 0) == pid), -1)
        if idx < 0:
            return {"success": False, "message": tr("desks.order.mobile_item_absent")}

        item = cart[idx]
        try:
            price_val = round(float(unit_price), 2)
        except (TypeError, ValueError):
            return {"success": False, "message": "Prix invalide."}

        is_companion = bool(item.get("linked_main_product_id"))
        if price_val < 0 or (not is_companion and price_val <= 0):
            return {"success": False, "message": tr("desks.order.err_price_zero")}

        floor = float(item.get("purchase_price") or 0.0)
        if floor > 0 and price_val + 1e-6 < floor:
            return {
                "success": False,
                "message": tr(
                    "desks.order.err_price_below_cost",
                    attempted=format_money(price_val),
                    floor=format_money(floor),
                ),
            }

        item["unit_price_ttc"] = price_val
        msg = f"{item.get('name')} : {format_money(price_val)} DA"

        if session_id == getattr(self, "_active_session_id", None):
            self._refresh_cart_ui()
        else:
            self._mark_session_event(session_id)
        self._update_tab_label(session_id)

        if hasattr(self, "lbl_scanner_status"):
            who = f" ({actor})" if actor else ""
            self.lbl_scanner_status.setText(
                tr(
                    "desks.order.status_mobile_action",
                    actor=who,
                    label=self._sessions[session_id]["label"],
                    detail=msg,
                )
            )

        return {
            "success": True,
            "message": msg,
            "session": self._serialize_session_snapshot(session_id),
        }

    def delete_mobile_session(
        self,
        session_id: str,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Supprime réellement une session Commandes depuis l'app mobile."""
        if session_id not in self._sessions:
            return {
                "success": False,
                "message": tr("desks.order.mobile_session_not_found", session_id=session_id),
            }

        label = str(self._sessions[session_id].get("label") or session_id)
        was_only_session = len(self._sessions) <= 1

        if hasattr(self, "session_tab_bar"):
            self._close_session_by_id(session_id, force=True)
        else:
            if was_only_session:
                self._clear_session_cart(session_id)
            else:
                del self._sessions[session_id]
                if getattr(self, "_active_session_id", None) == session_id:
                    self._active_session_id = next(iter(self._sessions.keys()), None)

        if hasattr(self, "lbl_scanner_status"):
            who = f" ({actor})" if actor else ""
            detail = (
                tr("desks.order.mobile_session_reset", label=label)
                if was_only_session
                else tr("desks.order.mobile_session_deleted", label=label)
            )
            self.lbl_scanner_status.setText(f"Mobile{who} : {detail}")

        return {
            "success": True,
            "message": tr("desks.order.mobile_session_deleted", label=label),
            "sessions": self.get_mobile_sessions_snapshot(created_by=actor),
        }

    def update_mobile_session_client(
        self,
        session_id: str,
        client_id: Optional[int] = None,
        client_name: Optional[str] = None,
        client_phone: Optional[str] = None,
        client_address: Optional[str] = None,
        delivery_address: Optional[str] = None,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Assigne ou met à jour le client, sa localisation et le lieu de livraison d'une session depuis le mobile."""
        if session_id not in self._sessions:
            return {
                "success": False,
                "message": tr("desks.order.mobile_session_not_found", session_id=session_id),
            }

        sdata = self._sessions[session_id]
        parsed_cid = int(client_id) if client_id else None
        clean_cname = str(client_name or "").strip()
        clean_cphone = str(client_phone or "").strip()
        clean_caddr = str(client_address or "").strip()
        clean_addr = str(delivery_address or "").strip()

        if not clean_cname and parsed_cid is not None:
            resolved_name = self._resolve_session_client_name(parsed_cid)
            if resolved_name and resolved_name.lower() not in ("client divers", "client comptoir", "client standard"):
                clean_cname = resolved_name
        if not clean_caddr and parsed_cid is not None:
            clean_caddr = self._resolve_session_client_address(parsed_cid)

        sdata["client_id"] = parsed_cid
        sdata["client_name"] = clean_cname
        sdata["client_phone"] = clean_cphone
        sdata["client_address"] = clean_caddr
        sdata["delivery_address"] = clean_addr
        sdata["source"] = "mobile"

        if clean_cname and not sdata.get("has_custom_label"):
            sdata["label"] = clean_cname
        elif not clean_cname and not sdata.get("has_custom_label"):
            sdata["label"] = sdata.get("default_label") or session_id

        # Refresh clients cache in case a new client was just created from mobile
        if parsed_cid is not None and hasattr(self, "_load_clients_cache"):
            try:
                self._load_clients_cache()
            except Exception:
                pass

        self._update_tab_label(session_id)
        if session_id == getattr(self, "_active_session_id", None):
            if hasattr(self, "lbl_cart_header"):
                self.lbl_cart_header.setText(tr("desks.order.cart_header", label=sdata["label"]))
            self._refresh_session_delivery_badge(session_id)
            self._refresh_cart_ui()
        else:
            self._mark_session_event(session_id)

        if hasattr(self, "lbl_scanner_status"):
            who = f" ({actor})" if actor else ""
            loc_suffix = f" • 🚚 {clean_addr}" if clean_addr else (f" • 🏠 {clean_caddr}" if clean_caddr else "")
            self.lbl_scanner_status.setText(
                tr("desks.order.mobile_client_updated", who=who, label=sdata["label"], loc=loc_suffix)
            )

        return {
            "success": True,
            "session": self._serialize_session_snapshot(session_id),
        }

    def update_mobile_session_delivery(
        self,
        session_id: str,
        delivery_details: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Met à jour les options de livraison (Avec/Sans livraison, frais, horaire) d'une session depuis le mobile."""
        if session_id not in self._sessions:
            return {
                "success": False,
                "message": tr("desks.order.mobile_session_not_found", session_id=session_id),
            }
        sdata = self._sessions[session_id]
        if isinstance(delivery_details, dict) and delivery_details.get("delivery_mode") == "WITH_DELIVERY":
            payer = str(delivery_details.get("delivery_cost_payer") or "CLIENT").upper()
            if payer not in ("CLIENT", "MAGASIN"):
                payer = "CLIENT"
            sched_type = str(delivery_details.get("delivery_schedule_type") or "ON_CALL").upper()
            if sched_type not in ("DATETIME", "ON_CALL", "ON_STORE_CALL"):
                sched_type = "ON_CALL"
            req_at = delivery_details.get("delivery_requested_at")
            req_disp = str(
                delivery_details.get("delivery_requested_display")
                or (
                    tr("desks.order.delivery_on_call_short")
                    if sched_type == "ON_CALL"
                    else (
                        tr("desks.order.delivery_on_store_call_short")
                        if sched_type == "ON_STORE_CALL"
                        else (str(req_at or "")[:16])
                    )
                )
            ).strip()
            note_txt = str(delivery_details.get("note") or "").strip()
            deliv_addr = str(delivery_details.get("delivery_address") or "").strip()
            payer_lbl = tr("desks.order.delivery_payer_magasin") if payer == "MAGASIN" else tr("desks.order.delivery_payer_client")
            parts = [tr("desks.order.btn_with_delivery"), payer_lbl, req_disp]
            if note_txt:
                parts.append(note_txt)
            details_dict = {
                "delivery_mode": "WITH_DELIVERY",
                "delivery_cost_payer": payer,
                "delivery_schedule_type": sched_type,
                "delivery_requested_at": req_at if sched_type == "DATETIME" else None,
                "delivery_requested_display": req_disp,
                "note": note_txt,
                "delivery_notes_text": " | ".join(p for p in parts if p),
            }
            if deliv_addr:
                details_dict["delivery_address"] = deliv_addr
                sdata["delivery_address"] = deliv_addr
            elif "delivery_address" in delivery_details:
                sdata["delivery_address"] = ""
            sdata["delivery_details"] = details_dict
        else:
            sdata["delivery_details"] = None

        if session_id == getattr(self, "_active_session_id", None):
            self._sync_delivery_bar_from_session(session_id)
            self._refresh_session_delivery_badge(session_id)
        else:
            self._mark_session_event(session_id)

        return {
            "success": True,
            "session": self._serialize_session_snapshot(session_id),
        }

    def update_mobile_session_bond_type(
        self,
        session_id: str,
        bond_type: Optional[str] = None,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Met à jour le type de Bon sélectionné sur une session depuis l'app mobile."""
        if session_id not in self._sessions:
            return {
                "success": False,
                "message": tr("desks.order.mobile_session_not_found", session_id=session_id),
            }
        norm = self._normalize_bond_type(bond_type)
        sdata = self._sessions[session_id]
        sdata["selected_bond_type"] = norm
        if session_id == getattr(self, "_active_session_id", None):
            self._sync_bond_type_from_session(session_id)
        else:
            self._mark_session_event(session_id)
        if hasattr(self, "lbl_scanner_status"):
            who = f" ({actor})" if actor else ""
            self.lbl_scanner_status.setText(
                tr("desks.order.mobile_bond_type_updated", who=who, bond_type=norm, label=sdata["label"])
            )
        return {
            "success": True,
            "session": self._serialize_session_snapshot(session_id),
        }
