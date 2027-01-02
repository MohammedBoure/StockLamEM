# -*- coding: utf-8 -*-
"""Retranslation, edit unlock, header badges, and bon type conversion mixin."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHeaderView, QMessageBox

from i18n import is_rtl, tr
from ui.formatting import format_money_ltr
from ._constants import _UNIFIED_BON_TYPES, _UNIFIED_BON_TYPE_STYLE


class _UnifiedBonHeaderI18nMixin:
    """Handles retranslate_ui, _enable_editing_mode, _refresh_header_badges, and _on_bon_type_changed."""

    def retranslate_ui(self) -> None:
        _target_dir = Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
        if self.layoutDirection() != _target_dir:
            self.setLayoutDirection(_target_dir)
        self.setWindowTitle(tr("desks.caisse.unified.card_window_title", order_num=self._ord_num))
        self.tabs.setTabText(0, tr("desks.caisse.unified.tab_products").replace("&&", "&").replace("&", "&&"))
        self.tabs.setTabText(1, tr("desks.caisse.unified.tab_money").replace("&&", "&").replace("&", "&&"))
        self.tabs.setTabText(2, tr("desks.caisse.unified.tab_history").replace("&&", "&").replace("&", "&&"))

        self.lbl_client_sel.setText(tr("desks.caisse.unified.lbl_client"))
        if getattr(self, "_has_fallback_client_1", False) and hasattr(self, "cmb_client"):
            idx_c1 = self.cmb_client.findData(1)
            if idx_c1 >= 0:
                self.cmb_client.setItemText(idx_c1, f"{tr('versement.workspace.client_walkin')} (0)")
        self.chk_delivery.setText(tr("desks.caisse.unified.chk_delivery"))
        self.txt_deliv_addr.setPlaceholderText(tr("desks.caisse.unified.ph_deliv_addr"))
        self.txt_deliv_phone.setPlaceholderText(tr("desks.caisse.unified.ph_deliv_phone"))
        self.txt_deliv_notes.setPlaceholderText(tr("desks.caisse.unified.ph_deliv_notes"))
        self.txt_cat_search.setPlaceholderText(tr("versement.products_dialog.catalog_search_placeholder"))

        self.cat_table.setHorizontalHeaderLabels([
            tr("versement.products_dialog.cat_col_product"),
            tr("versement.products_dialog.cat_col_ref"),
            tr("versement.products_dialog.cat_col_stock"),
            "",
        ])
        line_hdrs = [
            tr("versement.products_dialog.lines_col_product"),
            tr("versement.products_dialog.lines_col_qty"),
            tr("desks.caisse.unified.col_dispatched"),
            tr("versement.products_dialog.lines_col_unit_price"),
            tr("versement.products_dialog.lines_col_total_ttc"),
        ]
        if not self.read_only:
            line_hdrs.append(tr("versement.products_dialog.lines_col_remove"))
        self.lines_table.setHorizontalHeaderLabels(line_hdrs)

        self.btn_save_products.setText(tr("desks.caisse.unified.btn_save_changes"))
        self.btn_add_cash.setText(tr("desks.caisse.unified.btn_add_cash"))
        self.btn_refund_or_avoir.setText(tr("versement.unified.btn_refund_avoir_admin"))
        if hasattr(self, "btn_hub_retour"):
            self.btn_hub_retour.setText(tr("versement.unified.btn_hub_retour"))
            self.btn_hub_retour.setToolTip("")
        if hasattr(self, "btn_hub_delivery"):
            self.btn_hub_delivery.setText(tr("versement.unified.btn_hub_delivery").replace("🚚", "").strip())
            self.btn_hub_delivery.setToolTip(
                tr("desks.caisse.unified.btn_unlock_edit") if self.read_only else ""
            )
        if hasattr(self, "cmb_sched_type"):
            for i_s, sk_s in enumerate((
                "versement.delivery_edit.sched_on_call",
                "versement.delivery_edit.sched_scheduled",
                "versement.delivery_edit.sched_store_call",
            )):
                if i_s < self.cmb_sched_type.count():
                    self.cmb_sched_type.setItemText(i_s, tr(sk_s))

        self.money_table.setHorizontalHeaderLabels([
            tr("versement.manage_dialog.col_date"),
            tr("versement.manage_dialog.col_source"),
            tr("versement.manage_dialog.col_mode"),
            tr("versement.manage_dialog.col_amount"),
            tr("versement.manage_dialog.col_notes"),
        ])
        self.lbl_hist_sub.setText(tr("desks.caisse.unified.hist_subtitle"))
        self.btn_hist_refresh.setText(tr("common.refresh"))
        self.hist_table.setHorizontalHeaderLabels([
            tr("desks.caisse.unified.hcol_date"),
            tr("desks.revision.hcol_code"),
            tr("desks.caisse.unified.hcol_user"),
            tr("desks.caisse.unified.hcol_event"),
            tr("desks.caisse.unified.hcol_old"),
            tr("desks.caisse.unified.hcol_new"),
            tr("desks.caisse.unified.hcol_summary"),
            tr("desks.revision.hcol_details"),
        ])
        self.btn_print.setText(tr("desks.caisse.recent_bons.btn_row_print"))
        self.btn_pdf.setText(tr("desks.caisse.recent_bons.btn_save_pdf"))
        _bd = getattr(self, "bon_data", None) or {}
        _cur_st = str(
            _bd.get("Status")
            or _bd.get("Order_Status")
            or _bd.get("status")
            or ""
        ).strip().upper()
        _is_pending_caisse = _cur_st in ("CONFIRMED_PENDING_PAYMENT", "DRAFT", "PENDING_PAYMENT", "PENDING")
        self.btn_print.setVisible(not _is_pending_caisse)
        self.btn_print.setEnabled(not _is_pending_caisse)
        self.btn_pdf.setVisible(not _is_pending_caisse)
        self.btn_pdf.setEnabled(not _is_pending_caisse)
        if hasattr(self, "btn_unlock_edit"):
            self.btn_unlock_edit.setText(tr("desks.caisse.unified.btn_unlock_edit"))
        self.btn_delete_bon.setText(tr("desks.caisse.recent_bons.act_cancel_refund"))
        self.btn_close.setText(tr("common.close"))

        self._refresh_header_badges()
        self._update_edit_totals()
        self._render_money_tab()
        self._render_history_tab()

    def _enable_editing_mode(self) -> None:
        """Unlocks the unified card from read-only consultation into edit mode (blocked on closed/delivered/full-exit bons)."""
        if not self.read_only:
            return
        from ui.widgets.versement.bon_delivery_edit_dialog import check_delivery_edit_lock
        lock_msg = check_delivery_edit_lock(
            getattr(self.data_manager, "db", None),
            int(self.order_id or 0),
            self._order_full or self.bon_data,
        )
        if lock_msg:
            QMessageBox.warning(
                self,
                "البون مقفول" if is_rtl() else "Bon verrouillé",
                lock_msg,
            )
            return
        self.read_only = False
        if hasattr(self, "btn_unlock_edit"):
            self.btn_unlock_edit.setVisible(False)
        if hasattr(self, "btn_delete_bon"):
            self.btn_delete_bon.setVisible(True)
        if hasattr(self, "btn_save_products"):
            self.btn_save_products.setVisible(True)
        if hasattr(self, "left_cat_panel"):
            self.left_cat_panel.setVisible(True)
        if hasattr(self, "_money_act_wrap"):
            self._money_act_wrap.setVisible(True)
        if hasattr(self, "cmb_client"):
            self.cmb_client.setEnabled(True)
        if hasattr(self, "chk_delivery"):
            self.chk_delivery.setEnabled(True)
        for txt in (getattr(self, "txt_deliv_addr", None), getattr(self, "txt_deliv_phone", None), getattr(self, "txt_deliv_notes", None)):
            if txt is not None:
                txt.setReadOnly(False)
        st_cur = str(self._order_full.get("Status") or "").upper()
        if hasattr(self, "btn_hub_retour"):
            self.btn_hub_retour.setEnabled(st_cur != "CANCELLED")
            self.btn_hub_retour.setToolTip("")
        if hasattr(self, "btn_hub_delivery"):
            self.btn_hub_delivery.setEnabled(st_cur != "CANCELLED")
            self.btn_hub_delivery.setToolTip("")
        if hasattr(self, "lines_table"):
            self.lines_table.setColumnCount(6)
            lh = self.lines_table.horizontalHeader()
            lh.setSectionResizeMode(5, QHeaderView.Fixed)
            self.lines_table.setColumnWidth(5, 42)
        if hasattr(self, "_products_splitter"):
            self._products_splitter.setSizes([420, 680])
        self._load_catalog_and_clients()
        self._filter_catalog()
        self._rebuild_lines_table()
        self.retranslate_ui()

    def _sync_action_hub_visibility(self) -> None:
        if not hasattr(self, "_action_hub"):
            return
        deliv_shown = hasattr(self, "btn_hub_delivery") and not self.btn_hub_delivery.isHidden()
        retour_shown = hasattr(self, "btn_hub_retour") and not self.btn_hub_retour.isHidden()
        self._action_hub.setVisible(deliv_shown or retour_shown)

    def _refresh_retour_banner(self, is_locked: bool = False) -> None:
        if not hasattr(self, "lbl_retour_banner"):
            return
        db = getattr(self.data_manager, "db", None)
        if not db or not self.order_id:
            self.lbl_retour_banner.setVisible(False)
            return
        rows = []
        try:
            with db.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                try:
                    cur.execute(
                        """
                        SELECT rb.Return_Bond_Number, rb.Total_Return_Value
                        FROM Return_Bonds rb
                        INNER JOIN Sales_Invoices si ON si.Invoice_ID = rb.Original_Invoice_ID
                        WHERE si.Order_ID = %s
                        ORDER BY rb.Return_Bond_ID ASC
                        """,
                        (int(self.order_id),),
                    )
                    raw_rows = cur.fetchall() or []
                    rows = [
                        r for r in raw_rows
                        if isinstance(r, dict)
                        and (r.get("Return_Bond_Number") or r.get("Total_Return_Value") is not None)
                    ]
                finally:
                    cur.close()
        except Exception:
            rows = []

        if not rows:
            if is_locked:
                self.lbl_retour_banner.setStyleSheet(
                    "background:#F1F5F9; color:#334155; border:1.5px solid #94A3B8; "
                    "border-radius:8px; padding:7px 12px; font-size:12px; font-weight:800;"
                )
                self.lbl_retour_banner.setText(
                    "بون مغلوق ومُسلّم — التعديل والحذف مقفولان نهائياً. الإجراء الوحيد المتاح: Bon de Retour."
                    if is_rtl()
                    else "Bon fermé et livré — Modification et suppression verrouillées. Seul Bon de Retour est autorisé."
                )
                self.lbl_retour_banner.setVisible(True)
            else:
                self.lbl_retour_banner.setVisible(False)
            return

        nums = ", ".join(str(r.get("Return_Bond_Number") or "") for r in rows if r.get("Return_Bond_Number"))
        tot_ret = sum(float(r.get("Total_Return_Value") or 0.0) for r in rows)
        orig_tot = float(self._order_full.get("Total_Amount_TTC") or self.bon_data.get("Total_Amount_TTC") or 0.0)
        products_tot = sum(
            max(1, int(ln.get("quantity") or 1)) * float(ln.get("unit_price_ttc") or 0.0)
            for ln in (self._bon_lines or [])
        )
        all_returned = (
            (products_tot > 0.0 and tot_ret >= products_tot - 0.01)
            or (orig_tot > 0.0 and tot_ret >= orig_tot - 0.01)
        )
        net_tot = max(0.0, round(orig_tot - tot_ret, 2))
        if all_returned and hasattr(self, "btn_hub_retour"):
            self.btn_hub_retour.setVisible(False)
            self._sync_action_hub_visibility()
        if all_returned:
            self.lbl_retour_banner.setStyleSheet(
                "background:#ECFDF5; color:#065F46; border:1.5px solid #10B981; "
                "border-radius:8px; padding:7px 12px; font-size:12px; font-weight:800;"
            )
            prefix = "جميع السلع مُرجَعة بالكامل" if is_rtl() else "Tous les articles retournés"
        else:
            self.lbl_retour_banner.setStyleSheet(
                "background:#FFFBEB; color:#92400E; border:1.5px solid #F59E0B; "
                "border-radius:8px; padding:7px 12px; font-size:12px; font-weight:800;"
            )
            prefix = "سندات إرجاع" if is_rtl() else "Retours"
        orig_s = format_money_ltr(orig_tot, currency="DA")
        ret_s = format_money_ltr(tot_ret, currency="DA")
        net_s = format_money_ltr(net_tot, currency="DA")
        nums_ltr = f"\u2066{nums}\u2069" if nums else ""
        if is_rtl():
            self.lbl_retour_banner.setText(
                f"{prefix} ({nums_ltr})  |  "
                f"الأصلي: {orig_s}  -  "
                f"المُرجَع: {ret_s}  =  "
                f"الصافي: {net_s}"
            )
        else:
            self.lbl_retour_banner.setText(
                f"{prefix} ({nums})  |  "
                f"Original : {orig_s}  -  "
                f"Retourné : {ret_s}  =  "
                f"Net : {net_s}"
            )
        self.lbl_retour_banner.setVisible(True)

    def _refresh_header_badges(self) -> None:
        # Clean 3-state button visibility (zero clutter, zero grayed-out irrelevant actions):
        #   CANCELLED          -> view/print/PDF/history only
        #   DELIVERED/CLOSED   -> forced read-only + Bon de Retour ONLY (hidden when 100% returned)
        #   OPEN               -> Unlock / Modify / Delivery edit / Delete; hide Bon de Retour
        st_up_chk = str(self._order_full.get("Status") or "").upper()
        from ui.widgets.versement.bon_delivery_edit_dialog import check_delivery_edit_lock
        is_locked_bon = bool(
            check_delivery_edit_lock(
                getattr(self.data_manager, "db", None),
                int(self.order_id or 0),
                self._order_full or self.bon_data,
            )
        )
        is_cancelled = st_up_chk == "CANCELLED"
        is_delivered_or_exited = is_locked_bon and not is_cancelled

        if hasattr(self, "btn_unlock_edit"):
            self.btn_unlock_edit.setVisible(
                self.read_only and self._bonds_mgr is not None and not is_cancelled and not is_locked_bon
            )
        if hasattr(self, "btn_hub_delivery"):
            self.btn_hub_delivery.setVisible(not is_cancelled and not is_locked_bon)
            self.btn_hub_delivery.setEnabled(not self.read_only and not is_locked_bon)
            self.btn_hub_delivery.setToolTip(
                tr("desks.caisse.unified.btn_unlock_edit") if (self.read_only and not is_locked_bon) else ""
            )
        if hasattr(self, "btn_hub_retour"):
            self.btn_hub_retour.setVisible(is_delivered_or_exited)
            self.btn_hub_retour.setEnabled(is_delivered_or_exited and self.data_manager is not None)
        if is_locked_bon:
            # Force true read-only so NO +/-/delete controls ever render on a closed/delivered bon
            was_editable = not self.read_only
            self.read_only = True
            for attr in ("left_cat_panel", "btn_save_products", "btn_delete_bon", "_money_act_wrap"):
                w = getattr(self, attr, None)
                if w is not None:
                    w.setVisible(False)
            if hasattr(self, "cmb_client"):
                self.cmb_client.setEnabled(False)
            if hasattr(self, "chk_delivery"):
                self.chk_delivery.setEnabled(False)
            if hasattr(self, "lines_table") and self.lines_table.columnCount() > 5:
                self.lines_table.setColumnCount(5)
            if was_editable and hasattr(self, "_rebuild_lines_table"):
                self._rebuild_lines_table()
        if hasattr(self, "lbl_retour_banner"):
            self._refresh_retour_banner(is_locked=is_delivered_or_exited)
        self._sync_action_hub_visibility()
        self.lbl_bon_title.setText(f"Bon {self._ord_num}")
        cname = str(self._order_full.get("Client_Name") or self.bon_data.get("Client_Name") or "Client Comptoir")
        cphone = str(self._order_full.get("Client_Phone") or self.bon_data.get("Client_Phone") or "").strip()
        self.lbl_client_hdr.setText(f"{cname} ({cphone})" if cphone else cname)

        tot = float(self._order_full.get("Total_Amount_TTC") or self.bon_data.get("Total_Amount_TTC") or 0.0)
        rem = max(0.0, round(tot - self._total_paid, 2))
        surplus = max(0.0, round(self._total_paid - tot, 2))
        btype_cur = str(self._order_full.get("Bond_Type") or self.bon_data.get("Bond_Type") or "BON_C").upper()
        dmode_cur = str(self._order_full.get("Delivery_Mode") or self.bon_data.get("Delivery_Mode") or "WITHOUT_DELIVERY").upper()
        st_up_raw = str(self._order_full.get("Status") or "").upper()
        is_with_deliv = (dmode_cur == "WITH_DELIVERY") or (btype_cur == "BON_LIVRAISON")

        # Derive displayed bond mode strictly from REAL money paid + REAL delivery/sortie state
        if st_up_raw in ("CANCELLED", "VOIDED", "REFUNDED"):
            combo_key = btype_cur
        elif tot > 0.0 and rem <= 0.01:
            combo_key = "BON_C__WITH_DELIVERY" if is_with_deliv else "BON_C"
        elif btype_cur == "BON_CREDIT":
            combo_key = "BON_CREDIT"
        elif btype_cur == "BON_VERSEMENT":
            combo_key = "BON_VERSEMENT"
        elif is_with_deliv:
            combo_key = "BON_LIVRAISON"
        else:
            combo_key = btype_cur

        if hasattr(self, "cmb_bon_type"):
            self.cmb_bon_type.blockSignals(True)
            for idx_t, (b_code, b_short) in enumerate(_UNIFIED_BON_TYPES):
                if b_code == "BON_C__WITH_DELIVERY":
                    label_t = "PC+L — Paiement Complet + Livraison"
                else:
                    label_t = f"{b_short} — {tr(f'desks.caisse.bond_types.{b_code}', default=b_short)}"
                self.cmb_bon_type.setItemText(idx_t, label_t)
            cur_idx = self.cmb_bon_type.findData(combo_key)
            if cur_idx >= 0:
                self.cmb_bon_type.setCurrentIndex(cur_idx)
            # Never allow arbitrary manual switching; type follows real payment & sortie/delivery state
            self.cmb_bon_type.setEnabled(False)
            bg_h, fg_h, bc_h = _UNIFIED_BON_TYPE_STYLE.get(combo_key, ("#F1F5F9", "#334155", "#CBD5E1"))
            self.cmb_bon_type.setStyleSheet(
                f"QComboBox#CmbUnifiedBonType {{ background-color:{bg_h}; color:{fg_h}; border:1.5px solid {bc_h}; "
                f"border-radius:8px; padding:2px 10px; font-size:11.5px; font-weight:800; }}"
                f"QComboBox#CmbUnifiedBonType:disabled {{ background-color:{bg_h}; color:{fg_h}; border:1.5px solid {bc_h}; }}"
            )
            self.cmb_bon_type.setToolTip(tr("versement.unified.bon_type_auto_tip"))
            self.cmb_bon_type.blockSignals(False)
        if surplus > 0.01:
            p_txt = tr("desks.caisse.unified.badge_surplus", amount=format_money_ltr(surplus))
            p_css = "background:#DCFCE7; color:#15803D; border:1px solid #86EFAC; padding:4px 10px; border-radius:10px; font-size:11.5px; font-weight:800;"
        elif rem <= 0.01 and tot > 0.0:
            p_txt = tr("desks.caisse.unified.badge_paid")
            p_css = "background:#DCFCE7; color:#15803D; border:1px solid #86EFAC; padding:4px 10px; border-radius:10px; font-size:11.5px; font-weight:800;"
        elif self._total_paid > 0.01:
            p_txt = tr("desks.caisse.unified.badge_partial", rem=format_money_ltr(rem))
            p_css = "background:#FEF3C7; color:#B45309; border:1px solid #FDE68A; padding:4px 10px; border-radius:10px; font-size:11.5px; font-weight:800;"
        else:
            p_txt = tr("desks.caisse.unified.badge_unpaid")
            p_css = "background:#FEE2E2; color:#B91C1C; border:1px solid #FCA5A5; padding:4px 10px; border-radius:10px; font-size:11.5px; font-weight:800;"
        self.lbl_pay_badge.setText(p_txt.replace("✓", "").strip())
        self.lbl_pay_badge.setStyleSheet(p_css)

        q_ord = sum(int(ln.get("quantity") or 0) for ln in self._bon_lines)
        q_disp = sum(int(ln.get("dispatched") or 0) for ln in self._bon_lines)
        st_up = str(self._order_full.get("Status") or "").upper()
        if st_up == "CANCELLED":
            s_txt = tr("desks.caisse.unified.stock_cancelled")
            s_css = "background:#F1F5F9; color:#64748B; border:1px solid #CBD5E1; padding:4px 10px; border-radius:10px; font-size:11.5px; font-weight:800;"
        elif q_ord > 0 and q_disp >= q_ord:
            s_txt = tr("desks.caisse.unified.stock_dispatched")
            s_css = "background:#CCFBF1; color:#0F766E; border:1px solid #99F6E4; padding:4px 10px; border-radius:10px; font-size:11.5px; font-weight:800;"
        elif q_disp > 0 or st_up == "PARTIALLY_DISPATCHED":
            s_txt = tr("desks.caisse.unified.stock_partial", disp=q_disp, tot=q_ord)
            s_css = "background:#FEF3C7; color:#B45309; border:1px solid #FDE68A; padding:4px 10px; border-radius:10px; font-size:11.5px; font-weight:800;"
        else:
            s_txt = tr("desks.caisse.unified.stock_pending")
            s_css = "background:#E0F2FE; color:#0369A1; border:1px solid #BAE6FD; padding:4px 10px; border-radius:10px; font-size:11.5px; font-weight:800;"
        for _g in ("✓", "⚠", "⏳", "✕", "🔒", "\ufe0f"):
            s_txt = s_txt.replace(_g, "")
        self.lbl_stock_badge.setText(" ".join(s_txt.split()).strip())
        self.lbl_stock_badge.setStyleSheet(s_css)

        if hasattr(self, "lbl_rev_code_badge"):
            cur_rev = str(self._order_full.get("Current_Revision_Code") or "").strip()
            if cur_rev:
                self.lbl_rev_code_badge.setText(tr("desks.revision.badge_valid", code=cur_rev))
                self.lbl_rev_code_badge.setStyleSheet(
                    "background:#FFFBEB; color:#B45309; border:1.5px solid #FDE68A; "
                    "padding:4px 10px; border-radius:10px; font-size:11.5px; font-weight:800;"
                )
                self.lbl_rev_code_badge.setVisible(True)
            else:
                self.lbl_rev_code_badge.setVisible(False)

    def _on_bon_type_changed(self, _idx: int) -> None:
        if self.read_only or not self._bonds_mgr or not hasattr(self._bonds_mgr, "convert_caisse_bon_type"):
            return
        new_key = str(self.cmb_bon_type.currentData() or "").upper()
        old_type = str(self._order_full.get("Bond_Type") or self.bon_data.get("Bond_Type") or "BON_C").upper()
        old_deliv = str(self._order_full.get("Delivery_Mode") or self.bon_data.get("Delivery_Mode") or "WITHOUT_DELIVERY").upper()
        old_key = "BON_C__WITH_DELIVERY" if (old_type == "BON_C" and old_deliv == "WITH_DELIVERY") else old_type
        if not new_key or new_key == old_key:
            return
        target_bt = "BON_C" if new_key == "BON_C__WITH_DELIVERY" else new_key
        target_dm = (
            "WITH_DELIVERY" if new_key in ("BON_C__WITH_DELIVERY", "BON_LIVRAISON")
            else ("WITHOUT_DELIVERY" if new_key == "BON_C" else None)
        )
        uid = int(self.current_user.get("User_ID") or 1)

        # Guard 1: BON_VERSEMENT is strictly forbidden for Client Comptoir / Passager
        if target_bt == "BON_VERSEMENT":
            _cli_nm = str(self._order_full.get("Client_Name") or self.bon_data.get("Client_Name") or "").strip().lower()
            if (not _cli_nm) or any(tok in _cli_nm for tok in ("comptoir", "passager", "عابر")):
                QMessageBox.warning(
                    self,
                    "زبون مسجّل إجباري" if is_rtl() else "Client identifié obligatoire",
                    "لا يمكن تحويل بون «الزبون العابر» (Client Comptoir) إلى Versement!\nيرجى اختيار زبون مسجّل أولاً."
                    if is_rtl()
                    else "Impossible de passer un bon Client Comptoir en Versement !\nVeuillez sélectionner un client identifié.",
                )
                self._refresh_header_badges()
                return

        # Guard 2: Switching to BON_CREDIT (CR) always requires AdminAuthModal
        if target_bt == "BON_CREDIT" and old_type != "BON_CREDIT":
            from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal
            _tot = float(self._order_full.get("Total_Amount_TTC") or self.bon_data.get("Total_Amount_TTC") or 0.0)
            modal = AdminAuthModal(
                data_manager=self.data_manager,
                client_name=str(self._order_full.get("Client_Name") or self.bon_data.get("Client_Name") or ""),
                requested_amount=_tot,
                credit_limit=0.0,
                prior_debt=0.0,
                parent=self,
                window_title="Autorisation Administrateur — Conversion en Crédit",
                header_title="Validation Administrateur Requise (Crédit CR)",
                amount_label="Montant du Bon :",
                confirm_text="Autoriser Crédit (CR)",
                show_credit_limit=False,
            )
            if modal.exec() != QDialog.Accepted:
                self._refresh_header_badges()
                return
            uid = int(getattr(modal, "admin_user_id", None) or uid)

        # Guard 3: Never silently allow converting an unpaid bon to PC (BON_C)
        _rem_cur = round(
            float(self._order_full.get("Total_Amount_TTC") or self.bon_data.get("Total_Amount_TTC") or 0.0)
            - float(getattr(self, "_total_paid", 0.0) or 0.0),
            2,
        )
        if target_bt == "BON_C" and _rem_cur > 0.01:
            QMessageBox.warning(
                self,
                "دفع غير مكتمل" if is_rtl() else "Paiement non complet",
                f"لا يمكن تحويل بون غير خالص (باقي {_rem_cur:,.2f} DA) إلى PC!\n"
                + ("مع التوصيل يكون PL، وبدون توصيل يكون Versement." if is_rtl() else "Avec livraison -> PL ; sans livraison -> Versement.")
            )
            self._refresh_header_badges()
            return

        try:
            self._bonds_mgr.convert_caisse_bon_type(
                order_id=self.order_id,
                target_bond_type=target_bt,
                cashier_user_id=uid,
                delivery_mode=target_dm,
                reason=f"Conversion via Modification Bon ({old_key} -> {new_key})",
            )
            self.has_changes = True
            self._reload_bon_state()
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))
            self._refresh_header_badges()
