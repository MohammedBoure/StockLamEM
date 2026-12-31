# -*- coding: utf-8 -*-
"""Bond type selection, client/payment confirmation prompts, order submission, and edit/daily dialogs."""

import os
from decimal import Decimal
from typing import Any, Dict, Optional

from PySide6.QtWidgets import QDialog, QMessageBox

from ..bon_pdf_export import export_order_bon_to_pdf
from ..order_bons_dialog import OrderDeskBonsDialog
from ..order_client_dialog import OrderClientDialog
from ..order_payment_dialog import OrderPaymentConfirmationDialog
from i18n import tr
from ui.formatting import format_money

from ._widgets import CartPriceEditor


class _OrderSubmitMixin:
    """Bond type selection, client/payment confirmation prompts, order submission, and edit/daily dialogs."""

    @staticmethod
    def _normalize_bond_type(bond_type: Optional[str]) -> str:
        val = str(bond_type or "BON_C").strip().upper()
        if val in ("BON_C", "BON_CREDIT", "BON_LIVRAISON", "BON_VERSEMENT"):
            return val
        return "BON_C"

    def _on_bond_type_selected(self, bond_type: str) -> None:
        sid = getattr(self, "_active_session_id", None)
        if sid and sid in self._sessions:
            norm = self._normalize_bond_type(bond_type)
            sdata = self._sessions[sid]
            sdata["selected_bond_type"] = norm
            if norm == "BON_LIVRAISON":
                det = sdata.get("delivery_details")
                if not isinstance(det, dict) or det.get("delivery_mode") != "WITH_DELIVERY":
                    sdata["delivery_details"] = {
                        "delivery_mode": "WITH_DELIVERY",
                        "delivery_cost_payer": "CLIENT",
                        "delivery_schedule_type": "ON_CALL",
                        "delivery_requested_at": None,
                        "delivery_requested_display": tr("desks.order.delivery_on_call_short"),
                        "delivery_address": str(sdata.get("delivery_address") or "").strip(),
                        "note": "",
                        "delivery_notes_text": " | ".join([
                            tr("desks.order.btn_with_delivery"),
                            tr("desks.order.delivery_payer_client"),
                            tr("desks.order.delivery_on_call_short"),
                        ]),
                    }
                    self._sync_delivery_bar_from_session(sid)

    def _sync_bond_type_from_session(self, sid: Optional[str] = None) -> None:
        target_sid = sid or getattr(self, "_active_session_id", None)
        sdata = self._sessions.get(target_sid, {}) if target_sid else {}
        norm = self._normalize_bond_type(sdata.get("selected_bond_type"))
        btn_map = {
            "BON_C": getattr(self, "btn_bon_c", None),
            "BON_CREDIT": getattr(self, "btn_credit", None),
            "BON_LIVRAISON": getattr(self, "btn_livraison", None),
            "BON_VERSEMENT": getattr(self, "btn_versement", None),
        }
        group = getattr(self, "bond_type_group", None)
        if group is not None:
            group.blockSignals(True)
        for key, btn in btn_map.items():
            if btn is not None:
                btn.blockSignals(True)
                btn.setChecked(key == norm)
                btn.blockSignals(False)
        if group is not None:
            group.blockSignals(False)

    def _confirm_active_order(self) -> None:
        sid = getattr(self, "_active_session_id", None)
        sdata = self._sessions.get(sid, {}) if sid else {}
        bond_type = self._normalize_bond_type(sdata.get("selected_bond_type"))
        if hasattr(self, "btn_credit") and self.btn_credit.isChecked():
            bond_type = "BON_CREDIT"
        elif hasattr(self, "btn_livraison") and self.btn_livraison.isChecked():
            bond_type = "BON_LIVRAISON"
        elif hasattr(self, "btn_versement") and self.btn_versement.isChecked():
            bond_type = "BON_VERSEMENT"
        elif hasattr(self, "btn_bon_c") and self.btn_bon_c.isChecked():
            bond_type = "BON_C"
        if bond_type == "BON_VERSEMENT":
            _cid = sdata.get("client_id")
            _cn = str(sdata.get("client_name") or "").strip().lower()
            if (not _cid) or (not _cn) or any(tok in _cn for tok in ("comptoir", "passager", "عابر")):
                QMessageBox.warning(
                    self,
                    tr("desks.order.versement_client_req_title"),
                    tr("desks.order.versement_client_req_body"),
                )
                return
        self._submit_order(bond_type)

    def _prompt_order_client(self, sdata: Dict[str, Any], bond_type: str = "BON_C") -> Optional[Dict[str, Any]]:
        """Opens the popup OrderClientDialog so user can verify/edit mobile client info or choose a client."""
        dlg = OrderClientDialog(
            data_manager=self.data_manager,
            clients_cache=getattr(self, "_clients_cache", []),
            session_data=sdata,
            bond_type=bond_type,
            parent=self,
        )
        if dlg.exec() != QDialog.Accepted or not dlg.selected_client_info:
            return None
        if dlg.clients_cache_updated:
            self._clients_cache = list(dlg.clients_cache)
        return dict(dlg.selected_client_info)

    def _prompt_payment_confirmation(
        self,
        sdata: Dict[str, Any],
        client_info: Dict[str, Any],
        bond_type: str,
        total_ttc: float,
    ) -> Optional[Dict[str, Any]]:
        """Opens the centered Méthode de paiement & shipping location dialog after client selection."""
        initial_addr = str(client_info.get("delivery_address") or sdata.get("delivery_address") or "").strip()
        from_mobile = bool(sdata.get("source") == "mobile" and str(sdata.get("delivery_address") or "").strip())
        dlg = OrderPaymentConfirmationDialog(
            bond_type=bond_type,
            client_name=str(client_info.get("client_name") or tr("desks.order.client_walkin")),
            total_ttc=total_ttc,
            delivery_address=initial_addr,
            from_mobile=from_mobile,
            parent=self,
        )
        if dlg.exec() != QDialog.Accepted or not dlg.result_info:
            return None
        return dict(dlg.result_info)

    def _submit_order(self, bond_type: str) -> None:
        sdata = self._sessions[self._active_session_id]
        cart = sdata["cart"]
        if not cart:
            QMessageBox.warning(
                self,
                tr("desks.order.msg_empty_cart_title"),
                tr("desks.order.msg_empty_cart_body"),
            )
            return

        # Commit any active price editor and enforce margin floor against purchase price
        if hasattr(self, "cart_table") and self.cart_table is not None:
            for r in range(self.cart_table.rowCount()):
                editor = self.cart_table.cellWidget(r, 4)
                if isinstance(editor, CartPriceEditor):
                    if not editor.commit_edit():
                        QMessageBox.warning(
                            self,
                            tr("desks.order.msg_price_forbidden_title"),
                            self.lbl_cart_price_error.text() or tr("desks.order.msg_price_forbidden_default"),
                        )
                        return

        suspicious_items = []
        for it in cart:
            if it.get("linked_main_product_id"):
                continue
            p_floor = float(it.get("purchase_price") or 0.0)
            if p_floor <= 0:
                p_floor = self._get_last_nonzero_purchase_price(int(it.get("product_id") or 0))
                if p_floor > 0:
                    it["purchase_price"] = p_floor
            p_sell = float(it.get("unit_price_ttc") or 0.0)
            if p_sell <= 0 or (p_floor > 0 and p_sell + 1e-6 < p_floor):
                msg = tr(
                    "desks.order.msg_price_forbidden_item",
                    name=it.get("name", ""),
                    sell=format_money(p_sell),
                    floor=format_money(p_floor),
                )
                self._show_cart_price_error(msg)
                QMessageBox.warning(self, tr("desks.order.msg_price_forbidden_title"), msg)
                return
            # Layer 2: If no purchase cost exists anywhere, guard against missing-zero typos (< 70% of ref selling price)
            if p_floor <= 0:
                p_ref = float(it.get("ref_selling_price") or 0.0)
                if p_ref > 0 and (p_sell + 1e-6) < (p_ref * 0.70):
                    suspicious_items.append((it.get("name", ""), p_sell, p_ref))

        if suspicious_items:
            from ..cashier_desk_view import AdminAuthModal
            details = "\n".join(
                tr(
                    "desks.order.low_price_item_line",
                    name=nm,
                    entered=format_money(ps),
                    ref=format_money(pr),
                )
                for nm, ps, pr in suspicious_items
            )
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle(tr("desks.order.low_price_title"))
            box.setText(tr("desks.order.low_price_body", details=details))
            btn_admin = box.addButton(tr("desks.order.low_price_btn_admin"), QMessageBox.AcceptRole)
            btn_cancel = box.addButton(tr("desks.order.low_price_btn_back"), QMessageBox.RejectRole)
            box.setDefaultButton(btn_cancel)
            box.exec()
            if box.clickedButton() is not btn_admin:
                return
            modal = AdminAuthModal(
                data_manager=self.data_manager,
                client_name=str(suspicious_items[0][0]),
                requested_amount=float(suspicious_items[0][1]),
                credit_limit=0.0,
                prior_debt=0.0,
                parent=self,
                window_title=tr("desks.order.low_price_auth_title"),
                header_title=tr("desks.order.low_price_auth_header"),
                amount_label=tr("desks.order.low_price_auth_amt_lbl"),
                confirm_text=tr("desks.order.low_price_auth_confirm"),
                show_credit_limit=False,
            )
            if modal.exec() != QDialog.Accepted:
                return

        if (
            sdata.get("source", "desktop") != "mobile"
            and sdata.get("client_confirmed")
            and int(sdata.get("client_id") or 0) > 0
        ):
            client_info = {
                "client_id": int(sdata["client_id"]),
                "client_name": str(sdata.get("client_name") or "").strip(),
                "client_phone": str(sdata.get("client_phone") or "").strip(),
                "client_address": str(sdata.get("client_address") or "").strip(),
                "delivery_address": str(sdata.get("delivery_address") or "").strip(),
            }
        else:
            client_info = self._prompt_order_client(sdata, bond_type=bond_type)
            if not client_info:
                return

        client_id = int(client_info.get("client_id") or self._resolve_comptoir_client_id())
        client_label = str(client_info.get("client_name") or "").strip() or tr("desks.order.client_walkin")

        # Fast cuisinière gas-nozzle check (default = normal bottle gas, 1 click for Gaz Naturel)
        cuisin_names = [
            str(it.get("name") or "")
            for it in cart
            if any(k in str(it.get("name") or "").lower() for k in ("cuisin", "feux", "plaque", "طباخة", "كويزينيير", "كوشة"))
        ]
        gas_tag = ""
        if cuisin_names and not os.environ.get("PYTEST_CURRENT_TEST"):
            gbox = QMessageBox(self)
            gbox.setIcon(QMessageBox.Question)
            gbox.setWindowTitle("نوع الغاز — آلة الطبخ / Type de gaz (Cuisinière)")
            gbox.setText(
                "تحتوي السلة على آلة طبخ (Cuisinière) :\n"
                f"• {', '.join(cuisin_names[:2])}\n\n"
                "اختر نوع الغاز المطلوب :"
            )
            btn_bouteille = gbox.addButton("غاز القارورة (Butane)", QMessageBox.AcceptRole)
            btn_gn = gbox.addButton("غاز طبيعي (Gaz Naturel)", QMessageBox.ActionRole)
            btn_cancel_g = gbox.addButton("إلغاء", QMessageBox.RejectRole)
            gbox.setDefaultButton(btn_bouteille)
            gbox.exec()
            clicked = gbox.clickedButton()
            if clicked is btn_cancel_g or clicked is None:
                return
            gas_tag = "[BACS_GAZ_NATUREL]" if clicked is btn_gn else "[BACS_BOUTEILLE]"
            gas_suffix = " (غاز طبيعي)" if clicked is btn_gn else " (غاز القارورة)"
            for _it in cart:
                _nm = str(_it.get("name") or "")
                _low_nm = _nm.lower()
                if any(k in _low_nm for k in ("cuisin", "feux", "plaque", "طباخة", "كويزينيير", "كوشة")):
                    _clean_nm = _nm.replace(" (غاز طبيعي)", "").replace(" (غاز القارورة)", "")
                    _it["name"] = _clean_nm + gas_suffix

        # Internal partner transfer (محل جيجل كنيوة / JIJEL-KENIOUA  OR  مخزن بوشرقة / ETS Kenioua / BOUCHERGA):
        # Always requires Admin approval, bypasses Caisse cash collection, and routes
        # straight to Sortie de Magasin + المقاصة (offsetting the corresponding supplier account).
        internal_partner_label = None
        _cl_low = client_label.lower()
        if "جيجل كنيوة" in _cl_low or "magasin jijel" in _cl_low:
            internal_partner_label = "محل جيجل كنيوة"
        elif "بوشرقة" in _cl_low or "boucherga" in _cl_low or "ets kenioua" in _cl_low:
            internal_partner_label = "مخزن بوشرقة / ETS Kenioua"
        elif client_id and self.data_manager and hasattr(self.data_manager, "db"):
            try:
                with self.data_manager.db.get_db_connection() as _c_chk:
                    _cur_chk = _c_chk.cursor()
                    _cur_chk.execute(
                        "SELECT Client_Code, Client_Name FROM Clients WHERE Client_ID = %s LIMIT 1",
                        (int(client_id),),
                    )
                    _r_chk = _cur_chk.fetchone()
                    _cur_chk.close()
                    if _r_chk:
                        _code_chk = str(_r_chk[0] or "").strip().upper()
                        _name_chk = str(_r_chk[1] or "").strip().lower()
                        if _code_chk == "JIJEL-KENIOUA" or "جيجل كنيوة" in _name_chk or "magasin jijel" in _name_chk:
                            internal_partner_label = "محل جيجل كنيوة"
                        elif _code_chk == "BOUCHERGA" or "بوشرقة" in _name_chk or "boucherga" in _name_chk or "ets kenioua" in _name_chk:
                            internal_partner_label = "مخزن بوشرقة / ETS Kenioua"
            except Exception:
                pass
        is_internal_transfer = bool(internal_partner_label)

        if is_internal_transfer:
            from ..cashier_desk_view import AdminAuthModal
            req_total_val = float(sum(Decimal(str(i["unit_price_ttc"])) * int(i["quantity"]) for i in cart))
            internal_modal = AdminAuthModal(
                data_manager=self.data_manager,
                client_name=client_label,
                requested_amount=req_total_val,
                credit_limit=0.0,
                prior_debt=0.0,
                parent=self,
                window_title=f"Autorisation Admin — Transfert Interne ({internal_partner_label})",
                header_title=f"موافقة المدير مطلوبة: تحويل داخلي إلى {internal_partner_label} (يتجاوز الكاس مباشرة إلى Sortie de Magasin والمقاصة)",
                amount_label="قيمة التحويل :",
                confirm_text="موافقة وتحويل للمقاصة",
                show_credit_limit=False,
            )
            if internal_modal.exec() != QDialog.Accepted:
                return

        deliv_det = sdata.get("delivery_details") or {}
        deliv_phone = (
            str(deliv_det.get("delivery_phone") or "").strip()
            or str(client_info.get("client_phone") or "").strip()
            or None
        )
        if bond_type == "BON_LIVRAISON":
            deliv_mode = "WITH_DELIVERY"
            if not isinstance(sdata.get("delivery_details"), dict) or deliv_det.get("delivery_mode") != "WITH_DELIVERY":
                deliv_det = {
                    "delivery_mode": "WITH_DELIVERY",
                    "delivery_cost_payer": str(deliv_det.get("delivery_cost_payer") or "CLIENT").upper(),
                    "delivery_schedule_type": str(deliv_det.get("delivery_schedule_type") or "ON_CALL").upper(),
                    "delivery_requested_at": deliv_det.get("delivery_requested_at"),
                    "delivery_notes_text": str(
                        deliv_det.get("delivery_notes_text")
                        or " | ".join([
                            tr("desks.order.btn_with_delivery"),
                            tr("desks.order.delivery_payer_client"),
                            tr("desks.order.delivery_on_call_short"),
                        ])
                    ),
                }
                sdata["delivery_details"] = deliv_det
        else:
            deliv_mode = deliv_det.get("delivery_mode") or "WITHOUT_DELIVERY"
        explicit_deliv_addr = str(deliv_det.get("delivery_address") or "").strip()
        confirmed_deliv_addr = str(client_info.get("delivery_address") or "").strip()
        if deliv_mode == "WITH_DELIVERY":
            deliv_addr = confirmed_deliv_addr or explicit_deliv_addr or None
            if isinstance(sdata.get("delivery_details"), dict) and deliv_addr:
                sdata["delivery_details"]["delivery_address"] = deliv_addr
            # Mandatory delivery fields guard: never let WITH_DELIVERY pass without address & phone!
            phone_digits = "".join(ch for ch in str(deliv_phone or "") if ch.isdigit())
            missing_parts = []
            if not deliv_addr:
                missing_parts.append(tr("desks.order.delivery_missing_addr"))
            if len(phone_digits) < 6:
                missing_parts.append(tr("desks.order.delivery_missing_phone"))
            if missing_parts:
                QMessageBox.warning(
                    self,
                    tr("desks.order.delivery_required_title"),
                    tr("desks.order.delivery_required_body", items="\n".join(missing_parts)),
                )
                if not deliv_addr:
                    self._open_delivery_details_dialog(force_reopen=True)
                return
        else:
            # Order delivery_address is strictly independent from Clients.Address
            deliv_addr = confirmed_deliv_addr or None

        sdata["client_id"] = client_id
        sdata["client_name"] = client_label
        sdata["client_phone"] = deliv_phone or ""
        sdata["client_address"] = str(client_info.get("client_address") or "").strip()
        sdata["delivery_address"] = deliv_addr or ""

        user_id = 1
        if self.data_manager and getattr(self.data_manager, "current_user", None):
            user_id = int(
                self.data_manager.current_user.get("User_ID")
                or self.data_manager.current_user.get("id")
                or 1
            )

        payment_req_map = {
            "BON_C": "CASH",
            "BON_CREDIT": "CREDIT",
            "BON_LIVRAISON": "LIVRAISON_COD",
            "BON_VERSEMENT": "VERSEMENT",
        }

        try:
            deliv_payer = deliv_det.get("delivery_cost_payer")
            deliv_sched_type = deliv_det.get("delivery_schedule_type")
            deliv_req_at = deliv_det.get("delivery_requested_at")
            deliv_notes = deliv_det.get("delivery_notes_text")
            if gas_tag:
                cleaned_lines = [
                    ln for ln in str(deliv_notes or "").splitlines()
                    if "[BACS_GAZ_NATUREL]" not in ln and "[BACS_BOUTEILLE]" not in ln
                ]
                cleaned_lines.append(gas_tag)
                deliv_notes = "\n".join(ln for ln in cleaned_lines if ln.strip())

            edit_meta = sdata.get("edit_order")
            if edit_meta:
                oid = int(edit_meta["order_id"])
                if self.data_manager and hasattr(self.data_manager, "bonds"):
                    try:
                        res = self.data_manager.bonds.update_sales_order_draft(
                            order_id=oid,
                            client_id=client_id,
                            bond_type=bond_type,
                            items=cart,
                            delivery_address=deliv_addr,
                            user_id=user_id,
                            delivery_mode=deliv_mode,
                            delivery_cost_payer=deliv_payer,
                            delivery_schedule_type=deliv_sched_type,
                            delivery_requested_at=deliv_req_at,
                            delivery_notes=deliv_notes,
                            delivery_phone=deliv_phone,
                        )
                    except TypeError:
                        res = self.data_manager.bonds.update_sales_order_draft(
                            order_id=oid,
                            client_id=client_id,
                            bond_type=bond_type,
                            items=cart,
                            delivery_address=deliv_addr,
                            user_id=user_id,
                        )
                else:
                    total_val = sum(Decimal(str(i["unit_price_ttc"])) * int(i["quantity"]) for i in cart)
                    res = {
                        "success": True,
                        "order_id": oid,
                        "order_number": edit_meta.get("order_number") or f"BON-{oid}",
                        "bond_type": bond_type,
                        "total_ttc": float(total_val),
                        "scanner_session_id": self._active_session_id,
                    }
            elif self.data_manager and hasattr(self.data_manager, "bonds"):
                try:
                    res = self.data_manager.bonds.create_sales_order_draft(
                        client_id=client_id,
                        order_desk_user_id=user_id,
                        items=cart,
                        payment_method_requested=payment_req_map.get(bond_type, "CASH"),
                        bond_type=bond_type,
                        scanner_session_id=self._active_session_id,
                        delivery_address=deliv_addr,
                        delivery_phone=deliv_phone,
                        delivery_notes=deliv_notes,
                        delivery_mode=deliv_mode,
                        delivery_cost_payer=deliv_payer,
                        delivery_schedule_type=deliv_sched_type,
                        delivery_requested_at=deliv_req_at,
                    )
                except TypeError:
                    res = self.data_manager.bonds.create_sales_order_draft(
                        client_id=client_id,
                        order_desk_user_id=user_id,
                        items=cart,
                        payment_method_requested=payment_req_map.get(bond_type, "CASH"),
                        bond_type=bond_type,
                        scanner_session_id=self._active_session_id,
                        delivery_address=deliv_addr,
                        delivery_phone=deliv_phone,
                    )
            else:
                total_val = sum(Decimal(str(i["unit_price_ttc"])) * int(i["quantity"]) for i in cart)
                cid_key = 0 if (not client_id or client_id == 1) else int(client_id)
                res = {
                    "success": True,
                    "order_id": 900,
                    "order_number": f"{cid_key}-0900",
                    "bond_type": bond_type,
                    "total_ttc": float(total_val),
                    "scanner_session_id": self._active_session_id,
                }

            order_num = res["order_number"]
            total_ttc = res["total_ttc"]

            if is_internal_transfer and res.get("order_id") and self.data_manager and hasattr(self.data_manager, "db"):
                try:
                    with self.data_manager.db.get_db_connection() as _c_tr:
                        _cur_tr = _c_tr.cursor()
                        _cur_tr.execute(
                            """
                            UPDATE Sales_Orders_Theoretical
                            SET Status = 'PAID_PENDING_DISPATCH'
                            WHERE Order_ID = %s
                            """,
                            (int(res["order_id"]),),
                        )
                        # Auto-deduct from ETS Kenioua supplier balance via supplier_credit_notes
                        if internal_partner_label and "ETS Kenioua" in internal_partner_label:
                            _cur_tr.execute(
                                "SELECT Supplier_ID FROM Suppliers WHERE LOWER(TRIM(Supplier_Name)) = 'ets kenioua' AND Deleted_At IS NULL LIMIT 1"
                            )
                            _sup_row = _cur_tr.fetchone()
                            if _sup_row and _sup_row[0]:
                                _sup_id = int(_sup_row[0])
                                _cn_ref = f"AV-ETS-{order_num}"
                                _cur_tr.execute(
                                    "SELECT Credit_Note_ID FROM supplier_credit_notes WHERE Credit_Note_Ref = %s LIMIT 1",
                                    (_cn_ref,),
                                )
                                _existing_cn = _cur_tr.fetchone()
                                _cn_notes = f"تحويل/إرجاع سلعة إلى مخزن بوشرقة (ETS Kenioua) — البون {order_num}"
                                if _existing_cn:
                                    _cur_tr.execute(
                                        """
                                        UPDATE supplier_credit_notes
                                        SET Total_Amount_HT = %s, Total_Amount_TTC = %s,
                                            Status = 'Validated', Notes = %s
                                        WHERE Credit_Note_ID = %s
                                        """,
                                        (float(total_ttc), float(total_ttc), _cn_notes, int(_existing_cn[0])),
                                    )
                                else:
                                    _cur_tr.execute(
                                        """
                                        INSERT INTO supplier_credit_notes (
                                            Credit_Note_Ref, Supplier_ID, BR_ID, Credit_Date,
                                            Type, Status, Total_Amount_HT, Total_TVA,
                                            Total_Amount_TTC, Notes, Created_By
                                        ) VALUES (%s, %s, NULL, CURDATE(), 'Return_Goods', 'Validated', %s, 0.00, %s, %s, %s)
                                        """,
                                        (_cn_ref, _sup_id, float(total_ttc), float(total_ttc), _cn_notes, int(user_id or 1)),
                                    )
                        _c_tr.commit()
                        _cur_tr.close()
                except Exception:
                    pass

            bon_snapshot = {
                "Order_ID": res.get("order_id"),
                "Order_Number": order_num,
                "Client_ID": client_id,
                "Client_Name": client_label,
                "Client_Phone": deliv_phone or "",
                "Client_Address": str(client_info.get("client_address") or ""),
                "Bond_Type": bond_type,
                "Total_Amount_TTC": total_ttc,
                "Delivery_Address": deliv_addr or "",
                "Delivery_Phone": deliv_phone or "",
                "Delivery_Mode": deliv_mode,
                "Delivery_Cost_Payer": deliv_payer or "",
                "Delivery_Schedule_Type": deliv_sched_type or "",
                "Delivery_Requested_At": deliv_req_at,
                "Delivery_Notes": deliv_notes or "",
                "lines": [
                    {
                        "Product_ID": it["product_id"],
                        "Product_Name": it.get("name", ""),
                        "Brand_Mark": it.get("mark", ""),
                        "Barcode": it.get("barcode", ""),
                        "Manuf_Cat_No": it.get("ref", ""),
                        "Color_Finish": it.get("coloure", "Standard"),
                        "Quantity_Ordered": it["quantity"],
                        "Unit_Price_TTC": it["unit_price_ttc"],
                        "Line_Total_TTC": float(it["unit_price_ttc"]) * int(it["quantity"]),
                    }
                    for it in cart
                ],
            }
            self._last_created_bon = bon_snapshot

            if is_internal_transfer:
                self.bonLivraisonGenerated.emit(res)
                title_txt = f"تحويل داخلي — {internal_partner_label}"
                msg_txt = (
                    f"تم اعتماد التحويل الداخلي {order_num} ({format_money(total_ttc)} DA) إلى {internal_partner_label} بموافقة المدير.\n"
                    "تجاوز الكاس بنجاح وأُرسل مباشرةً إلى Sortie de Magasin وحساب المقاصة."
                )
            elif bond_type == "BON_C":
                self.bonCGenerated.emit(res)
                title_txt = tr("desks.order.bon_updated_title") if edit_meta else tr("desks.order.bon_c_created_title")
                msg_txt = (
                    tr("desks.order.bon_updated_msg", order_num=order_num, total=format_money(total_ttc))
                    if edit_meta
                    else tr("desks.order.bon_c_created_msg", order_num=order_num, total=format_money(total_ttc))
                )
            elif bond_type == "BON_CREDIT":
                self.bonCreditRequested.emit(res)
                title_txt = tr("desks.order.bon_updated_title") if edit_meta else tr("desks.order.bon_credit_created_title")
                msg_txt = (
                    tr("desks.order.bon_updated_msg", order_num=order_num, total=format_money(total_ttc))
                    if edit_meta
                    else tr("desks.order.bon_credit_created_msg", order_num=order_num, total=format_money(total_ttc))
                )
            elif bond_type == "BON_VERSEMENT":
                self.bonCGenerated.emit(res)
                title_txt = tr("desks.order.bon_updated_title") if edit_meta else tr("desks.order.bon_versement_created_title")
                msg_txt = (
                    tr("desks.order.bon_updated_msg", order_num=order_num, total=format_money(total_ttc))
                    if edit_meta
                    else tr("desks.order.bon_versement_created_msg", order_num=order_num, total=format_money(total_ttc))
                )
            else:
                self.bonLivraisonGenerated.emit(res)
                title_txt = tr("desks.order.bon_updated_title") if edit_meta else tr("desks.order.bon_livraison_created_title")
                msg_txt = (
                    tr("desks.order.bon_updated_msg", order_num=order_num, total=format_money(total_ttc))
                    if edit_meta
                    else tr("desks.order.bon_livraison_created_msg", order_num=order_num, total=format_money(total_ttc))
                )

            if os.environ.get("PYTEST_CURRENT_TEST"):
                QMessageBox.information(self, title_txt, msg_txt)
            else:
                box = QMessageBox(self)
                box.setWindowTitle(title_txt)
                box.setIcon(QMessageBox.Information)
                box.setText(msg_txt)
                btn_pdf = box.addButton(tr("desks.order.btn_export_pdf"), QMessageBox.ActionRole)
                box.addButton(tr("desks.order.btn_close"), QMessageBox.AcceptRole)
                box.exec()
                if box.clickedButton() == btn_pdf:
                    export_order_bon_to_pdf(self.data_manager, bon_snapshot, parent_widget=self)

            is_mobile_session = (sdata.get("source") == "mobile")
            if edit_meta or is_mobile_session:
                if len(self._sessions) > 1:
                    self._close_session_by_id(self._active_session_id, force=True)
                else:
                    sdata["edit_order"] = None
                    sdata["source"] = "desktop"
                    sdata["created_by"] = ""
                    sdata["label"] = tr("desks.order.session_default", n=sdata.get("session_num") or 1)
                    self._clear_current_cart()
                    self._update_tab_label(self._active_session_id)
            else:
                self._clear_current_cart()
            self.refresh_catalog()
        except Exception as err:
            QMessageBox.critical(
                self,
                tr("desks.order.msg_create_error_title"),
                tr("desks.order.msg_create_error_body", err=err),
            )
            self.refresh_catalog()

    def open_bon_in_edit_session(self, bon: Dict[str, Any]) -> str:
        """Opens an existing editable Bon inside a dedicated 'تعديل' session in the main Order Desk."""
        oid = int(bon["Order_ID"])
        order_num = str(bon.get("Order_Number") or f"#{oid}")

        # Reuse existing edit session if the same bon is already open
        for existing_sid, existing_data in self._sessions.items():
            meta = existing_data.get("edit_order")
            if meta and int(meta.get("order_id", -1)) == oid:
                if hasattr(self, "session_tab_bar"):
                    for i in range(self.session_tab_bar.count()):
                        if self.session_tab_bar.tabData(i) == existing_sid:
                            self.session_tab_bar.setCurrentIndex(i)
                            break
                return existing_sid

        raw_lines = bon.get("lines") or []
        if not raw_lines and self.data_manager and hasattr(self.data_manager, "bonds"):
            try:
                raw_lines = self.data_manager.bonds.get_order_lines(oid) or []
            except Exception:
                raw_lines = []

        catalog_by_id = {
            int(p["Product_ID"]): p
            for p in getattr(self, "_catalog_cache", [])
            if p.get("Product_ID") is not None
        }
        cart_items = []
        for ln in raw_lines:
            pid = int(ln.get("Product_ID") or ln.get("product_id") or 0)
            qty = int(ln.get("Quantity_Ordered") or ln.get("quantity") or 1)
            cat_prod = catalog_by_id.get(pid, {})
            avail = int(cat_prod.get("Available_Theoretical_Qty") or 0) + qty
            ref_val = str(
                ln.get("Primary_Ref")
                or ln.get("ref")
                or cat_prod.get("Primary_Ref")
                or cat_prod.get("Manuf_Cat_No")
                or cat_prod.get("Reference")
                or ln.get("Barcode")
                or cat_prod.get("Barcode")
                or "---"
            )
            cart_items.append({
                "product_id": pid,
                "mark": str(ln.get("Brand_Mark") or ln.get("mark") or cat_prod.get("Brand_Mark") or ""),
                "name": str(ln.get("Product_Name") or ln.get("name") or cat_prod.get("Product_Name") or ""),
                "ref": ref_val,
                "barcode": str(ln.get("Barcode") or cat_prod.get("Barcode") or "").strip(),
                "coloure": str(ln.get("Color_Finish") or ln.get("coloure") or cat_prod.get("Color_Finish") or "Standard"),
                "unit_price_ttc": float(ln.get("Unit_Price_TTC") or ln.get("unit_price_ttc") or 0.0),
                "purchase_price": self._extract_purchase_price(ln) or self._extract_purchase_price(cat_prod),
                "quantity": qty,
                "max_avail": max(avail, qty),
            })

        sid = self._create_new_session()
        sdata = self._sessions[sid]
        norm_bond = self._normalize_bond_type(bon.get("Bond_Type"))
        sdata["edit_order"] = {
            "order_id": oid,
            "order_number": order_num,
            "bond_type": norm_bond,
        }
        sdata["selected_bond_type"] = norm_bond
        sdata["label"] = tr("desks.order.edit_session_prefix", order_num=order_num)
        sdata["client_id"] = int(bon.get("Client_ID") or self._resolve_comptoir_client_id())
        sdata["client_name"] = str(bon.get("Client_Name") or "")
        sdata["client_phone"] = str(bon.get("Client_Phone") or bon.get("Delivery_Phone") or "")
        sdata["client_address"] = str(
            bon.get("Client_Address") or self._resolve_session_client_address(sdata["client_id"]) or ""
        )
        sdata["delivery_address"] = str(bon.get("Delivery_Address") or "")
        if str(bon.get("Delivery_Mode") or "").upper() == "WITH_DELIVERY":
            sdata["delivery_details"] = {
                "delivery_mode": "WITH_DELIVERY",
                "delivery_cost_payer": str(bon.get("Delivery_Cost_Payer") or "CLIENT").upper(),
                "delivery_schedule_type": str(bon.get("Delivery_Schedule_Type") or "ON_CALL").upper(),
                "delivery_requested_at": bon.get("Delivery_Requested_At"),
                "delivery_address": sdata["delivery_address"],
                "delivery_notes_text": str(bon.get("Delivery_Notes") or ""),
            }
        else:
            sdata["delivery_details"] = None
        sdata["cart"] = cart_items

        if hasattr(self, "session_tab_bar"):
            for i in range(self.session_tab_bar.count()):
                if self.session_tab_bar.tabData(i) == sid:
                    self._apply_session_tab_visuals(i, sid)
                    self.session_tab_bar.setCurrentIndex(i)
                    break

        # Explicitly sync active UI widgets in case currentIndex was already sid
        self._on_session_tab_switched(self.session_tab_bar.currentIndex() if hasattr(self, "session_tab_bar") else -1)
        return sid

    def _open_daily_bons_dialog(self) -> None:
        """Opens the dialog listing today's Bons and unclosed BLs; editing opens an inline 'تعديل' session."""
        dlg = OrderDeskBonsDialog(
            data_manager=self.data_manager,
            catalog_items=getattr(self, "_catalog_cache", None),
            clients_list=getattr(self, "_clients_cache", None),
            inline_edit=True,
            parent=self,
        )
        dlg.editBonRequested.connect(self.open_bon_in_edit_session)
        dlg.exec()
        if dlg.was_modified:
            self.refresh_catalog()
