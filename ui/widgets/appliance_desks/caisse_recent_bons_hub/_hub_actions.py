# -*- coding: utf-8 -*-
"""Row actions, context menu, delivery activation, and print/PDF mixin for CaisseRecentBonsHub."""

from typing import Any, Dict

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QVBoxLayout

from i18n import is_rtl, tr
from ui.icons import get_duotone_icon
from ..bon_pdf_export import export_order_bon_to_pdf
from ._constants import _call_pkg_print_bon_directly, _strip_ui_symbols


class _HubActionsMixin:
    """Handles unified detail dialog, row action menu, delivery activation, and printing."""

    def _open_unified_card_selected(self, initial_tab: int = 0) -> None:
        bon = self._selected_bon()
        if bon:
            self._open_unified_card_bon(bon, initial_tab=initial_tab)

    def _open_entry_trace_dialog(self, bon: Dict[str, Any]) -> None:
        from ui.widgets.appliance_desks.reception_trace_dialog import ReceptionTraceDialog
        dlg = ReceptionTraceDialog(
            data_manager=self.data_manager,
            parent=self,
            single_bon=bon,
        )
        dlg.exec()

    def _open_unified_card_bon(self, bon: Dict[str, Any], initial_tab: int = 0) -> None:
        if bon.get("is_entry_trace"):
            self._open_entry_trace_dialog(bon)
            return
        from ui.widgets.versement.bon_unified_detail_dialog import BonUnifiedDetailDialog

        oid = int(bon.get("Order_ID") or 0)
        dlg = BonUnifiedDetailDialog(
            data_manager=self.data_manager,
            bon_data=bon,
            current_user=getattr(self.data_manager, "current_user", None) or {},
            read_only=False,
            initial_tab=initial_tab,
            parent=self,
        )
        dlg.exec()
        if getattr(dlg, "has_changes", False):
            self._after_bon_mutated()
            if not getattr(dlg, "was_deleted", False) and oid:
                self._select_bon_by_order_id(oid)

    def _normalize_bon_payload(self, bon: Dict[str, Any]) -> Dict[str, Any]:
        payload = dict(bon or {})
        paid = float(payload.get("Amount_Paid_So_Far") if payload.get("Amount_Paid_So_Far") is not None else (payload.get("Total_Paid") or 0.0))
        tot = float(payload.get("Total_Amount_TTC") or 0.0)
        rem = float(
            payload.get("Amount_Remaining_Credit")
            if payload.get("Amount_Remaining_Credit") is not None
            else (payload.get("Remaining_Amount") if payload.get("Remaining_Amount") is not None else max(0.0, tot - paid))
        )
        payload["Amount_Paid_So_Far"] = paid
        payload["Total_Paid"] = paid
        payload["Amount_Remaining_Credit"] = rem
        payload["Remaining_Amount"] = rem
        payload["Amount_Surplus"] = float(payload.get("Amount_Surplus") if payload.get("Amount_Surplus") is not None else max(0.0, paid - tot))
        return payload

    def _after_bon_mutated(self) -> None:
        self.refresh_bons()
        self.refresh_caisse_status()
        p = self.parent()
        if p is not None and hasattr(p, "refresh_queue"):
            p.refresh_queue()

    def _open_bon_actions_menu(self, bon: Dict[str, Any], anchor_btn: QPushButton) -> None:
        """Opens a unified contextual menu listing all possible operations for the selected bon."""
        if bon.get("is_entry_trace"):
            self._open_entry_trace_dialog(bon)
            return
        b_norm = self._normalize_bon_payload(bon)
        raw_st = str(b_norm.get("Status") or "").upper()
        has_oid = bool(b_norm.get("Order_ID"))
        not_cancelled = (raw_st != "CANCELLED") and has_oid

        menu = QMenu(self)
        menu.setWindowFlags(menu.windowFlags() | Qt.NoDropShadowWindowHint)
        menu.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        menu.setStyleSheet("""
            QMenu {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                padding: 4px;
                font-size: 12px;
                color: #0F172A;
            }
            QMenu::item {
                padding: 7px 14px;
                border-radius: 4px;
                font-weight: 600;
            }
            QMenu::item:selected {
                background-color: #E6F4F1;
                color: #0F766E;
            }
            QMenu::separator {
                height: 1px;
                background: #E2E8F0;
                margin: 4px 8px;
            }
        """)

        if has_oid:
            act_hist = menu.addAction(get_duotone_icon("clock", 14), tr("desks.caisse.unified.act_view_history"))
            act_hist.setData(lambda b=b_norm: self._open_unified_card_bon(b, initial_tab=2))
            menu.addSeparator()

        # Print & PDF actions (hidden/blocked for unpaid Pending Caisse drafts)
        _st_menu_up = str(b_norm.get("Status") or b_norm.get("Order_Status") or "").strip().upper()
        if _st_menu_up not in ("CONFIRMED_PENDING_PAYMENT", "DRAFT", "PENDING_PAYMENT", "PENDING"):
            act_print = menu.addAction(get_duotone_icon("print", 14), tr("desks.caisse.recent_bons.act_print"))
            act_print.setData(lambda b=b_norm: self._print_bon(b))

            act_pdf = menu.addAction(get_duotone_icon("print", 14), tr("desks.caisse.recent_bons.act_pdf"))
            act_pdf.setData(lambda b=b_norm: export_order_bon_to_pdf(self.data_manager, b, parent_widget=self))

        if callable(self._on_view_articles_cb):
            act_items = menu.addAction(get_duotone_icon("box_product", 14), tr("desks.caisse.recent_bons.act_view_items"))
            act_items.setData(lambda b=b_norm: self._on_view_articles_cb(b))

        # Write / Money / Product Edit actions (enabled in ALL non-cancelled states)
        if not_cancelled:
            b_type_up = str(b_norm.get("Bond_Type") or "").upper()
            lines_chk = b_norm.get("lines") or []
            q_ord_chk = int(b_norm.get("Qty_Ordered_Total") or sum(int(ln.get("Quantity_Ordered") or 0) for ln in lines_chk))
            q_disp_chk = int(b_norm.get("Qty_Dispatched_Total") or sum(int(ln.get("Quantity_Dispatched") or 0) for ln in lines_chk))
            not_fully_dispatched = (q_ord_chk == 0) or (q_disp_chk < q_ord_chk)
            is_delivered_bon = "[DÉLIVRÉ]" in str(b_norm.get("Delivery_Notes") or "")
            can_call_dispatch = not_fully_dispatched and not is_delivered_bon
            if can_call_dispatch:
                menu.addSeparator()
                lbl_called = _strip_ui_symbols(
                    tr("desks.caisse.recent_bons.act_convert_pl_called")
                    if b_type_up == "BON_VERSEMENT"
                    else tr("desks.caisse.recent_bons.act_send_called")
                )
                act_called = menu.addAction(get_duotone_icon("truck_delivery", 14), lbl_called)
                act_called.setData(lambda b=b_norm: self._mark_bon_client_called(b, is_urgent=False))
                lbl_urg = _strip_ui_symbols(
                    tr("desks.caisse.recent_bons.act_convert_pl_urgent")
                    if b_type_up == "BON_VERSEMENT"
                    else tr("desks.caisse.recent_bons.act_mark_urgent")
                )
                act_urgent = menu.addAction(get_duotone_icon("alert_warning", 14), lbl_urg)
                act_urgent.setData(lambda b=b_norm: self._mark_bon_client_called(b, is_urgent=True))
                d_notes_cur = str(b_norm.get("Delivery_Notes") or "")
                if "[QR_REVOKED]" not in d_notes_cur:
                    act_revoke_qr = menu.addAction(
                        get_duotone_icon("security", 14),
                        _strip_ui_symbols(tr("desks.caisse.recent_bons.act_revoke_qr")),
                    )
                    act_revoke_qr.setData(lambda b=b_norm: self._revoke_bon_qr_link(b))

            menu.addSeparator()
            act_hub = menu.addAction(
                get_duotone_icon("settings", 14),
                _strip_ui_symbols(tr("desks.caisse.recent_bons.act_center_hub")),
            )
            act_hub.setData(lambda b=b_norm: self._open_unified_card_bon(b, initial_tab=0))

            # Post-payment "Monter au magasin" toggle (sends immediate sound/visual alert to downstairs warehouse)
            st_cur = str(b_norm.get("Status") or "").upper()
            if st_cur not in ("CANCELLED", "REJECTED", "COMPLETED", "DISPATCHED"):
                already_monter = "[MONTER_MAGASIN]" in str(b_norm.get("Delivery_Notes") or "")
                menu.addSeparator()
                act_monter = menu.addAction(
                    get_duotone_icon("close_slate" if already_monter else "arrow_up", 14),
                    _strip_ui_symbols(
                        tr("desks.caisse.recent_bons.act_cancel_monter")
                        if already_monter
                        else tr("desks.caisse.recent_bons.act_monter_magasin")
                    ),
                )
                act_monter.setData(lambda b=b_norm, en=(not already_monter): self._toggle_bring_up_to_shop(b, en))

        pos = anchor_btn.mapToGlobal(anchor_btn.rect().bottomLeft())
        chosen = menu.exec(pos)
        if chosen is not None:
            fn = chosen.data()
            if callable(fn):
                QTimer.singleShot(20, fn)

    def _toggle_bring_up_to_shop(self, bon: Dict[str, Any], enabled: bool) -> None:
        order_id = bon.get("Order_ID")
        if not order_id or not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        uid = int(getattr(self.data_manager, "current_user_id", None) or 1)
        try:
            self.data_manager.bonds.set_bring_up_to_shop(int(order_id), enabled=bool(enabled), user_id=uid)
            order_no = str(bon.get("Order_Number") or f"#{order_id}")
            msg = (
                tr("desks.caisse.recent_bons.monter_enabled_msg", order_no=order_no)
                if enabled
                else tr("desks.caisse.recent_bons.monter_disabled_msg", order_no=order_no)
            )
            QMessageBox.information(self, tr("desks.caisse.recent_bons.monter_title"), msg)
            self.refresh_bons()
        except Exception as exc:
            QMessageBox.warning(self, tr("common.error"), str(exc))


    def _open_driver_cash_dialog(self) -> None:
        from ui.widgets.appliance_desks.driver_cash_dialog import DriverCashTrackingDialog
        dlg = DriverCashTrackingDialog(data_manager=self.data_manager, parent=self)
        dlg.exec()
        if getattr(dlg, "settled_any", False):
            self.refresh()

    def _revoke_bon_qr_link(self, b_norm: Dict[str, Any]) -> None:
        """Disable the customer QR link immediately when a paper bon is reported lost."""
        oid = int(b_norm.get("Order_ID") or 0)
        ord_no = str(b_norm.get("Order_Number") or "").strip()
        if not oid or not self.data_manager or not hasattr(self.data_manager, "db"):
            return
        reply = QMessageBox.question(
            self,
            tr("desks.caisse.recent_bons.qr_revoke_title"),
            tr("desks.caisse.recent_bons.qr_revoke_confirm", order_no=ord_no),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        rev_note = "\n[QR_REVOKED] — ⚠️ البون الورقي ضائع — لا تسليم إلا بالاتصال بالرقم الأصلي + CNI"
        try:
            with self.data_manager.db.get_db_connection() as conn:
                cur = conn.cursor()
                try:
                    cur.execute(
                        "UPDATE Sales_Orders_Theoretical "
                        "SET Delivery_Notes = CONCAT(COALESCE(Delivery_Notes, ''), %s) "
                        "WHERE Order_ID = %s",
                        (rev_note, oid),
                    )
                    conn.commit()
                finally:
                    cur.close()
            QMessageBox.information(
                self,
                tr("desks.caisse.recent_bons.qr_revoke_done_title"),
                tr("desks.caisse.recent_bons.qr_revoke_done_body", order_no=ord_no),
            )
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, tr("common.error"), tr("desks.caisse.recent_bons.qr_revoke_err", error=exc))

    def _mark_bon_client_called(self, b_norm: Dict[str, Any], is_urgent: bool = False) -> None:
        oid = int(b_norm.get("Order_ID") or 0)
        if not oid or not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        d_mode_up = str(b_norm.get("Delivery_Mode") or "").upper()
        b_type_up = str(b_norm.get("Bond_Type") or "").upper()
        ord_num = str(b_norm.get("Order_Number") or f"#{oid}")
        delivery_address = None
        delivery_phone = None
        delivery_cost_payer = None
        scheduled_datetime = None

        # When converting a 'Sans livraison' bon into delivery, ask for the 3 essential fields + optional exit hour
        if d_mode_up != "WITH_DELIVERY":
            from datetime import datetime as _dt
            from PySide6.QtWidgets import QDialog, QDialogButtonBox, QButtonGroup
            from ui.widgets.appliance_desks.jijel_locations import JijelLocationPicker
            from ui.widgets.appliance_desks.order_desk_view import DeliveryHourPickerDialog

            client_name = str(b_norm.get("Client_Name") or "Client").strip()
            default_addr = str(b_norm.get("Delivery_Address") or b_norm.get("Client_Address") or "").strip()
            default_phone = str(b_norm.get("Delivery_Phone") or b_norm.get("Client_Phone") or "").strip()
            cid = int(b_norm.get("Client_ID") or 0)
            if (not default_addr or not default_phone) and cid and hasattr(self.data_manager, "db"):
                try:
                    with self.data_manager.db.get_db_connection() as conn:
                        cur = conn.cursor(dictionary=True)
                        cur.execute(
                            "SELECT Phone, Address, City FROM Clients WHERE Client_ID = %s LIMIT 1",
                            (cid,),
                        )
                        c_info = cur.fetchone() or {}
                        cur.close()
                    if not default_phone:
                        default_phone = str(c_info.get("Phone") or "").strip()
                    if not default_addr:
                        default_addr = str(c_info.get("Address") or c_info.get("City") or "").strip()
                except Exception:
                    pass

            dlg = QDialog(self)
            dlg.setWindowTitle(tr("desks.caisse.recent_bons.quick_deliv_title", order_no=ord_num))
            dlg.setMinimumWidth(560)
            dlg.setStyleSheet(
                "QDialog { background:#FFFFFF; }"
                "QLabel#QuickDelivLbl { font-size:12.5px; color:#334155; font-weight:800; }"
                "QLineEdit { min-height:40px; border:1.5px solid #CBD5E1; border-radius:7px; "
                "padding:0 12px; font-size:13.5px; background:#FFFFFF; color:#0F172A; font-weight:700; }"
                "QLineEdit:focus { border-color:#0E7471; }"
            )
            lay = QVBoxLayout(dlg)
            lay.setContentsMargins(20, 18, 20, 16)
            lay.setSpacing(12)

            badge_txt = (
                tr("desks.caisse.recent_bons.quick_deliv_badge_urgent")
                if is_urgent
                else tr("desks.caisse.recent_bons.quick_deliv_badge_called")
            )
            if b_type_up == "BON_VERSEMENT":
                badge_txt += "  (V → PL)"
            lbl_hdr = QLabel(f"{ord_num}  •  {badge_txt}")
            lbl_hdr.setAlignment(Qt.AlignCenter)
            lbl_hdr.setStyleSheet(
                f"background:{'#FEF2F2' if is_urgent else '#ECFDF5'}; "
                f"color:{'#B91C1C' if is_urgent else '#047857'}; "
                f"border:1.5px solid {'#FCA5A5' if is_urgent else '#6EE7B7'}; "
                "border-radius:8px; padding:10px 14px; font-size:13.5px; font-weight:800;"
            )
            lay.addWidget(lbl_hdr)

            # Client summary card
            client_card = QFrame()
            client_card.setStyleSheet(
                "QFrame { background:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px; }"
                "QLabel { border:none; background:transparent; color:#0F172A; font-size:13px; font-weight:700; }"
            )
            cc_lay = QHBoxLayout(client_card)
            cc_lay.setContentsMargins(14, 10, 14, 10)
            cc_lay.setSpacing(10)
            lbl_cli = QLabel(tr("desks.caisse.recent_bons.quick_deliv_client", client=client_name))
            lbl_cli_tel = QLabel(
                f"☎ {default_phone}" if default_phone else tr("desks.caisse.recent_bons.quick_deliv_no_phone")
            )
            lbl_cli_tel.setStyleSheet(
                "color:#0F766E; font-weight:800;" if default_phone else "color:#B45309; font-weight:700;"
            )
            cc_lay.addWidget(lbl_cli, 1)
            cc_lay.addWidget(lbl_cli_tel)
            lay.addWidget(client_card)

            # Phone field (ALWAYS editable & pre-filled with client's saved phone)
            lbl_phone = QLabel(tr("desks.caisse.recent_bons.quick_deliv_phone_lbl"))
            lbl_phone.setObjectName("QuickDelivLbl")
            lay.addWidget(lbl_phone)
            txt_phone = QLineEdit(default_phone)
            txt_phone.setPlaceholderText(tr("desks.caisse.recent_bons.quick_deliv_phone_ph"))
            txt_phone.setMinimumHeight(40)
            lay.addWidget(txt_phone)

            # Destination address toggle + full-width picker
            addr_hdr = QHBoxLayout()
            lbl_addr = QLabel(tr("desks.caisse.recent_bons.quick_deliv_addr_lbl"))
            lbl_addr.setObjectName("QuickDelivLbl")
            btn_change_dest = QPushButton(tr("desks.caisse.recent_bons.quick_deliv_change_dest"))
            btn_change_dest.setCheckable(True)
            btn_change_dest.setChecked(not bool(default_addr))
            btn_change_dest.setCursor(Qt.PointingHandCursor)
            btn_change_dest.setFixedHeight(30)
            btn_change_dest.setStyleSheet(
                "QPushButton { background:#EFF6FF; color:#1D4ED8; border:1px solid #93C5FD; "
                "border-radius:6px; padding:0 12px; font-size:12px; font-weight:700; }"
                "QPushButton:checked { background:#1D4ED8; color:#FFFFFF; border-color:#1E40AF; }"
            )
            addr_hdr.addWidget(lbl_addr, 1)
            addr_hdr.addWidget(btn_change_dest)
            lay.addLayout(addr_hdr)

            addr_picker = JijelLocationPicker(dlg, commune_only=False)
            addr_picker.setMinimumHeight(40)
            addr_picker.cbo_commune.setMinimumHeight(36)
            addr_picker.setText(default_addr)
            lay.addWidget(addr_picker)

            # Clear 2-button toggle for Transport Payer (replaces cramped QComboBox)
            lbl_payer = QLabel(tr("desks.caisse.recent_bons.quick_deliv_payer_lbl"))
            lbl_payer.setObjectName("QuickDelivLbl")
            lay.addWidget(lbl_payer)
            payer_row = QHBoxLayout()
            payer_row.setSpacing(10)
            btn_pay_client = QPushButton(tr("desks.caisse.recent_bons.quick_deliv_pay_client"))
            btn_pay_magasin = QPushButton(tr("desks.caisse.recent_bons.quick_deliv_pay_magasin"))
            grp_payer = QButtonGroup(dlg)
            grp_payer.setExclusive(True)
            for b in (btn_pay_client, btn_pay_magasin):
                b.setCheckable(True)
                b.setAutoExclusive(False)
                grp_payer.addButton(b)
                b.setCursor(Qt.PointingHandCursor)
                b.setFixedHeight(42)
                b.setStyleSheet(
                    "QPushButton { background:#F8FAFC; color:#334155; border:1.5px solid #CBD5E1; "
                    "border-radius:8px; font-size:13px; font-weight:800; }"
                    "QPushButton:hover:!checked { background:#F0FDFA; border-color:#0E7471; color:#0E7471; }"
                    "QPushButton:checked { background:#0E7471; color:#FFFFFF; border-color:#0A5C59; }"
                )
            cur_payer = str(b_norm.get("Delivery_Cost_Payer") or "CLIENT").upper()
            if cur_payer == "MAGASIN":
                btn_pay_magasin.setChecked(True)
            else:
                btn_pay_client.setChecked(True)
            payer_row.addWidget(btn_pay_client, 1)
            payer_row.addWidget(btn_pay_magasin, 1)
            lay.addLayout(payer_row)

            # Clear 2-button toggle for Exit Timing (ONLY for non-urgent; Urgent is always immediate)
            chosen_hour = [None]
            if not is_urgent:
                lbl_hr = QLabel(tr("desks.caisse.recent_bons.quick_deliv_exit_time_lbl"))
                lbl_hr.setObjectName("QuickDelivLbl")
                lay.addWidget(lbl_hr)
                hr_row = QHBoxLayout()
                hr_row.setSpacing(10)

                btn_exit_now = QPushButton(tr("desks.caisse.recent_bons.quick_deliv_exit_now"))
                btn_exit_sched = QPushButton(tr("desks.caisse.recent_bons.quick_deliv_exit_sched"))
                grp_exit = QButtonGroup(dlg)
                grp_exit.setExclusive(True)
                for b in (btn_exit_now, btn_exit_sched):
                    b.setCheckable(True)
                    b.setAutoExclusive(False)
                    grp_exit.addButton(b)
                    b.setCursor(Qt.PointingHandCursor)
                    b.setFixedHeight(42)
                    b.setStyleSheet(
                        "QPushButton { background:#F8FAFC; color:#334155; border:1.5px solid #CBD5E1; "
                        "border-radius:8px; font-size:13px; font-weight:800; }"
                        "QPushButton:hover:!checked { background:#F0FDFA; border-color:#0E7471; color:#0E7471; }"
                        "QPushButton:checked { background:#0E7471; color:#FFFFFF; border-color:#0A5C59; }"
                    )
                btn_exit_now.setChecked(True)

                chosen_date = [None]

                def _select_exit_now() -> None:
                    chosen_hour[0] = None
                    chosen_date[0] = None
                    btn_exit_sched.setText(tr("desks.caisse.recent_bons.quick_deliv_exit_sched"))

                def _pick_exit_hour() -> None:
                    cur_h = chosen_hour[0] if chosen_hour[0] is not None else max(7, min(21, _dt.now().hour))
                    h_dlg = DeliveryHourPickerDialog(selected_hour=cur_h, selected_date=chosen_date[0], parent=dlg)
                    h_dlg.setWindowTitle(tr("desks.caisse.recent_bons.quick_deliv_hour_title", order_no=ord_num))
                    if h_dlg.exec() == QDialog.Accepted:
                        chosen_hour[0] = int(h_dlg.selected_hour)
                        chosen_date[0] = h_dlg.selected_date
                        dt_disp = f"{chosen_date[0].toString('dd/MM')} {chosen_hour[0]:02d}:00"
                        btn_exit_sched.setText(
                            tr("desks.caisse.recent_bons.quick_deliv_exit_sched_val", time=dt_disp)
                        )
                        btn_exit_sched.setChecked(True)
                    elif chosen_hour[0] is None:
                        btn_exit_now.setChecked(True)

                btn_exit_now.clicked.connect(_select_exit_now)
                btn_exit_sched.clicked.connect(_pick_exit_hour)
                hr_row.addWidget(btn_exit_now, 1)
                hr_row.addWidget(btn_exit_sched, 1)
                lay.addLayout(hr_row)
            else:
                lbl_urg_now = QLabel(tr("desks.caisse.recent_bons.quick_deliv_urgent_now"))
                lbl_urg_now.setAlignment(Qt.AlignCenter)
                lbl_urg_now.setStyleSheet(
                    "background:#FEF2F2; color:#B91C1C; border:1px solid #FCA5A5; "
                    "border-radius:7px; padding:8px 12px; font-size:12px; font-weight:800;"
                )
                lay.addWidget(lbl_urg_now)

            def _sync_dest_enabled(editable: bool) -> None:
                addr_picker.setEnabled(editable)
                if editable and not addr_picker.text().strip():
                    addr_picker.cbo_commune.setFocus()
                btn_change_dest.setText(
                    tr("desks.caisse.recent_bons.quick_deliv_restore_dest")
                    if (editable and bool(default_addr))
                    else tr("desks.caisse.recent_bons.quick_deliv_change_dest")
                )
                if not editable:
                    addr_picker.setText(default_addr)

            btn_change_dest.toggled.connect(_sync_dest_enabled)
            _sync_dest_enabled(not bool(default_addr))

            btn_box = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
            btn_box.button(QDialogButtonBox.Save).setText(tr("desks.caisse.recent_bons.quick_deliv_btn_save"))
            btn_box.button(QDialogButtonBox.Cancel).setText(tr("common.cancel"))
            btn_box.button(QDialogButtonBox.Save).setFixedHeight(40)
            btn_box.button(QDialogButtonBox.Cancel).setFixedHeight(40)
            btn_box.button(QDialogButtonBox.Save).setStyleSheet(
                "QPushButton { background:#0E7471; color:#FFFFFF; border:none; border-radius:7px; "
                "padding:0 20px; font-size:13px; font-weight:800; }"
                "QPushButton:hover { background:#0A5C59; }"
            )
            btn_box.button(QDialogButtonBox.Cancel).setStyleSheet(
                "QPushButton { background:#F1F5F9; color:#334155; border:1px solid #CBD5E1; border-radius:7px; "
                "padding:0 16px; font-size:12.5px; font-weight:700; }"
                "QPushButton:hover { background:#E2E8F0; }"
            )
            btn_box.accepted.connect(dlg.accept)
            btn_box.rejected.connect(dlg.reject)
            lay.addSpacing(4)
            lay.addWidget(btn_box)

            if dlg.exec() != QDialog.Accepted:
                return
            delivery_address = addr_picker.text().strip()
            delivery_phone = txt_phone.text().strip()
            delivery_cost_payer = "MAGASIN" if btn_pay_magasin.isChecked() else "CLIENT"
            if chosen_hour[0] is not None:
                _d_str = (
                    chosen_date[0].toString("yyyy-MM-dd")
                    if chosen_date[0] is not None
                    else _dt.now().strftime("%Y-%m-%d")
                )
                scheduled_datetime = f"{_d_str} {chosen_hour[0]:02d}:00:00"
        elif not is_urgent:
            # For orders already WITH_DELIVERY, let user pick both the DAY and scheduled exit hour (07:00 → 21:00)
            from datetime import datetime as _dt
            from PySide6.QtWidgets import QDialog
            from ui.widgets.appliance_desks.order_desk_view import DeliveryHourPickerDialog

            cur_h = max(7, min(21, _dt.now().hour))
            h_dlg = DeliveryHourPickerDialog(selected_hour=cur_h, parent=self)
            h_dlg.setWindowTitle(tr("desks.caisse.recent_bons.quick_deliv_hour_title", order_no=ord_num))
            if h_dlg.exec() == QDialog.Accepted:
                scheduled_datetime = h_dlg.selected_datetime_str()
            else:
                return

        uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
        try:
            self.data_manager.bonds.mark_delivery_client_called(
                order_id=oid,
                is_urgent=is_urgent,
                user_id=uid,
                delivery_address=delivery_address,
                delivery_phone=delivery_phone,
                delivery_cost_payer=delivery_cost_payer,
                scheduled_datetime=scheduled_datetime,
            )
            self._after_bon_mutated()
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))

    def _select_bon_by_order_id(self, order_id: int) -> None:
        if not order_id:
            return
        for row_idx, bon in enumerate(self._filtered_bons):
            if int(bon.get("Order_ID") or 0) == order_id:
                self.table.selectRow(row_idx)
                self.table.setCurrentCell(row_idx, 0)
                item = self.table.item(row_idx, 0)
                if item is not None:
                    self.table.scrollToItem(item)
                self._sync_toolbar_selection_state()
                break

    def _print_bon(self, bon: Dict[str, Any]) -> None:
        _call_pkg_print_bon_directly(self.data_manager, bon, parent_widget=self)

    def _on_print_selected(self) -> None:
        bon = self._selected_bon()
        if bon:
            self._print_bon(bon)

    def _on_save_selected_pdf(self) -> None:
        bon = self._selected_bon()
        if bon:
            export_order_bon_to_pdf(self.data_manager, bon, parent_widget=self)

    def _on_view_selected_items(self) -> None:
        bon = self._selected_bon()
        if bon and callable(self._on_view_articles_cb):
            self._on_view_articles_cb(bon)
