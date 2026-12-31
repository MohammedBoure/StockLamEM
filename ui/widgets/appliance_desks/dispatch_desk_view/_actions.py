# -*- coding: utf-8 -*-

"""Actions, dialogs, and barcode scan handlers mixin for DispatchDeskWidget."""

from typing import Any, Dict, Optional
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)
from i18n import is_rtl, tr
from ui.async_loader import run_async
from ui.widgets.appliance_desks.dispatch_bon_scan_dialog import (
    DispatchBonScanDialog,
    OrderDeliveryInfoDialog,
)
from ui.widgets.versement.bon_revision_dialogs import RevisionBarcodePromptDialog
from ui.widgets.appliance_desks.reschedule_delivery_dialog import RescheduleDeliveryDialog
import logging

logger = logging.getLogger("StockLam.UI.DispatchDesk")


class _DispatchActionsMixin:
    """Delivery lifecycle actions, warehouse dialogs, and barcode scan launchers."""

    def _refresh_warehouse_tasks_banner(self) -> None:
        if not hasattr(self, "btn_warehouse_tasks_banner"):
            return
        db = getattr(self.data_manager, "db", None)
        if not db:
            return

        def _fetch() -> tuple:
            try:
                with db.get_db_connection() as conn:
                    cur = conn.cursor(dictionary=True)
                    try:
                        cur.execute(
                            "SELECT COUNT(*) AS cnt, "
                            "SUM(CASE WHEN Audio_Blob IS NOT NULL THEN 1 ELSE 0 END) AS audio_cnt "
                            "FROM Warehouse_Tasks WHERE Status = 'PENDING'"
                        )
                        row = cur.fetchone() or {}
                    finally:
                        cur.close()
                return int(row.get("cnt") or 0), int(row.get("audio_cnt") or 0)
            except Exception:
                return 0, 0

        def _apply(payload: tuple) -> None:
            cnt, audio_cnt = payload
            if not hasattr(self, "btn_warehouse_tasks_banner"):
                return
            if cnt > 0:
                a_txt = tr("desks.dispatch.wt_audio_suffix", count=audio_cnt) if audio_cnt > 0 else ""
                self.btn_warehouse_tasks_banner.setText(
                    tr("desks.dispatch.wt_banner_pending", count=cnt, audio=a_txt)
                )
                self.btn_warehouse_tasks_banner.setVisible(True)
            else:
                self.btn_warehouse_tasks_banner.setVisible(False)

        run_async(self, "dispatch_wt_banner", _fetch, _apply)

    def _open_warehouse_tasks_from_banner(self) -> None:
        from ui.widgets.appliance_desks.warehouse_task_dialog import WarehouseTaskDialog
        dlg = WarehouseTaskDialog(data_manager=self.data_manager, parent=self, inbox_only=True)
        dlg.exec()
        self._refresh_warehouse_tasks_banner()

    def _mark_delivery_delivered(self, order: Dict[str, Any], is_completed: bool = False) -> None:
        """Standalone button handler to manually confirm delivery (Délivré) — ONLY after exit."""
        order_id = order.get("Order_ID")
        if not order_id:
            return
        if not is_completed:
            QMessageBox.warning(
                self,
                tr("common.error"),
                tr("desks.dispatch.delivered_not_dispatched_err"),
            )
            return
        if self._is_returned_to_shop(order):
            QMessageBox.warning(
                self,
                tr("desks.dispatch.returned_block_title"),
                tr("desks.dispatch.returned_block_body"),
            )
            return
        self._last_interacted_order_id = int(order_id)

        dlg = RescheduleDeliveryDialog(
            order,
            is_completed=bool(is_completed),
            transporters_cache=getattr(self, "_transporters_cache", []),
            initial_mode=RescheduleDeliveryDialog.MODE_DELIVERED,
            show_mode_tabs=False,
            parent=self,
        )
        if dlg.exec() != RescheduleDeliveryDialog.Accepted or not dlg.result_payload:
            return
        if not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        p = dlg.result_payload
        try:
            uid = int(
                (getattr(self.data_manager, "current_user", None) or {}).get("User_ID")
                or 1
            )
            res = self.data_manager.bonds.mark_delivery_delivered(
                order_id=int(order_id),
                delivered_at=p.get("delivered_at") or p["new_datetime"],
                notes=p["notes"],
                user_id=uid,
            )
            ord_num = str(res.get("order_number") or order.get("Order_Number") or f"#{order_id}")
            del_dt = str(res.get("delivered_at") or "")[:16]
            QMessageBox.information(
                self,
                tr("desks.dispatch.delivered_ok_title"),
                tr("desks.dispatch.delivered_ok_body", order_num=ord_num, dt=del_dt),
            )
            self.refresh_dispatch_queue()
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))

    def _reschedule_delivery(self, order: Dict[str, Any], is_completed: bool = False) -> None:
        """Open unified Modifier / Reporter / Délivré dialog for the order.

        Any modification after the merchandise has exited (is_completed=True)
        requires supervisor/admin authorization via AdminAuthModal.
        """
        order_id = order.get("Order_ID")
        if not order_id:
            return
        self._last_interacted_order_id = int(order_id)
        authorized_admin_id = None
        if is_completed:
            from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal

            modal = AdminAuthModal(
                data_manager=self.data_manager,
                client_name=str(order.get("Client_Name") or ""),
                requested_amount=float(order.get("Total_Amount_TTC") or 0.0),
                credit_limit=0.0,
                prior_debt=0.0,
                parent=self,
                window_title=tr("desks.dispatch.admin_auth_modify_title"),
                header_title=tr("desks.dispatch.admin_auth_modify_header"),
                amount_label=tr("desks.dispatch.admin_auth_amount_label"),
                confirm_text=tr("desks.dispatch.admin_auth_modify_confirm"),
                show_credit_limit=False,
            )
            if modal.exec() != QDialog.Accepted:
                return
            authorized_admin_id = getattr(modal, "admin_user_id", None) or getattr(
                modal, "authorized_admin_id", None
            )

        dlg = RescheduleDeliveryDialog(
            order,
            is_completed=bool(is_completed),
            transporters_cache=getattr(self, "_transporters_cache", []),
            parent=self,
        )
        if dlg.exec() != RescheduleDeliveryDialog.Accepted or not dlg.result_payload:
            return
        if not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        p = dlg.result_payload
        mode = p.get("mode", RescheduleDeliveryDialog.MODE_RESCHEDULE)
        try:
            uid = int(
                authorized_admin_id
                or (getattr(self.data_manager, "current_user", None) or {}).get("User_ID")
                or 1
            )
            if mode == RescheduleDeliveryDialog.MODE_MODIFY:
                res = self.data_manager.bonds.update_delivery_details(
                    order_id=int(order_id),
                    delivery_address=p.get("delivery_address"),
                    delivery_phone=p.get("delivery_phone"),
                    delivery_cost_payer=p.get("delivery_cost_payer"),
                    transporter_id=p["transporter_id"],
                    transporter_name=p["transporter_name"],
                    transporter_phone=p["transporter_phone"],
                    keep_transporter=p["keep_transporter"],
                    notes=p["notes"],
                    user_id=uid,
                    is_urgent=p.get("is_urgent"),
                )
                ord_num = str(res.get("order_number") or order.get("Order_Number") or f"#{order_id}")
                QMessageBox.information(
                    self,
                    tr("desks.dispatch.modify_ok_title"),
                    tr("desks.dispatch.modify_ok_body", order_num=ord_num),
                )
            elif mode == RescheduleDeliveryDialog.MODE_DELIVERED:
                res = self.data_manager.bonds.mark_delivery_delivered(
                    order_id=int(order_id),
                    delivered_at=p.get("delivered_at") or p["new_datetime"],
                    notes=p["notes"],
                    user_id=uid,
                )
                ord_num = str(res.get("order_number") or order.get("Order_Number") or f"#{order_id}")
                del_dt = str(res.get("delivered_at") or "")[:16]
                QMessageBox.information(
                    self,
                    tr("desks.dispatch.delivered_ok_title"),
                    tr("desks.dispatch.delivered_ok_body", order_num=ord_num, dt=del_dt),
                )
            else:
                res = self.data_manager.bonds.reschedule_delivery(
                    order_id=int(order_id),
                    new_datetime=p["new_datetime"],
                    reason=p["reason"],
                    notes=p["notes"],
                    user_id=uid,
                    return_stock_now=p["return_stock_now"],
                    transporter_id=p["transporter_id"],
                    transporter_name=p["transporter_name"],
                    transporter_phone=p["transporter_phone"],
                    keep_transporter=p["keep_transporter"],
                    delivery_address=p.get("delivery_address"),
                    delivery_phone=p.get("delivery_phone"),
                    delivery_cost_payer=p.get("delivery_cost_payer"),
                )
                ord_num = str(res.get("order_number") or order.get("Order_Number") or f"#{order_id}")
                new_dt_disp = str(res.get("delivery_requested_at") or p["new_datetime"])[:16]
                ret_u = int(res.get("returned_units") or 0)
                body_key = (
                    "desks.dispatch.reschedule_ok_body_with_return"
                    if ret_u > 0
                    else "desks.dispatch.reschedule_ok_body"
                )
                QMessageBox.information(
                    self,
                    tr("desks.dispatch.reschedule_ok_title"),
                    tr(body_key, order_num=ord_num, new_dt=new_dt_disp, units=ret_u),
                )
            self.refresh_dispatch_queue()
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))

    def _mark_returned_to_shop(self, order: Dict[str, Any]) -> None:
        """Record that a dispatched WITH_DELIVERY bon came back to the shop without cancelling it."""

        oid = int(order.get("Order_ID") or 0)
        ord_no = str(order.get("Order_Number") or f"#{oid}")
        if not oid or not self.data_manager or not hasattr(self.data_manager, "db"):
            return
        if self._is_delivered_order(order):
            QMessageBox.warning(
                self,
                tr("desks.dispatch.already_delivered_title"),
                tr("desks.dispatch.already_delivered_body"),
            )
            return

        # Calculate expected dispatched qty from order lines
        order_lines = order.get("lines") or []
        expected_qty = sum(
            int(ln.get("Quantity_Dispatched") or ln.get("Quantity_Ordered") or 0)
            for ln in order_lines
        )
        if expected_qty <= 0:
            expected_qty = 1

        reasons = [
            tr("desks.dispatch.ret_reason_no_answer"),
            tr("desks.dispatch.ret_reason_phone_off"),
            tr("desks.dispatch.ret_reason_postponed"),
            tr("desks.dispatch.ret_reason_absent"),
            tr("desks.dispatch.ret_reason_bad_addr"),
            tr("desks.dispatch.ret_reason_other"),
        ]

        from PySide6.QtWidgets import QSpinBox

        # Crisp inline dialog: verify exact returned quantity (e.g. 3/3) + reason
        dlg_ret = QDialog(self)
        dlg_ret.setWindowTitle(tr("desks.dispatch.ret_dlg_title", order_num=ord_no))
        dlg_ret.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        dlg_ret.setMinimumWidth(440)
        dlay = QVBoxLayout(dlg_ret)
        dlay.setContentsMargins(16, 14, 16, 14)
        dlay.setSpacing(10)

        lbl_info = QLabel(
            tr("desks.dispatch.ret_dlg_info_html", order_num=ord_no, qty=expected_qty)
        )
        lbl_info.setWordWrap(True)
        dlay.addWidget(lbl_info)

        qty_row = QHBoxLayout()
        qty_row.addWidget(QLabel(tr("desks.dispatch.ret_dlg_qty_lbl")))
        spn_ret_qty = QSpinBox()
        spn_ret_qty.setRange(0, expected_qty)
        spn_ret_qty.setValue(expected_qty)
        spn_ret_qty.setFixedHeight(34)
        spn_ret_qty.setMinimumWidth(80)
        qty_row.addWidget(spn_ret_qty)
        qty_row.addWidget(QLabel(f"/ {expected_qty}"))
        qty_row.addStretch(1)
        dlay.addLayout(qty_row)

        lbl_short = QLabel(tr("desks.dispatch.ret_dlg_short_warn"))
        lbl_short.setStyleSheet(
            "background:#FEF2F2;color:#B91C1C;border:1px solid #FCA5A5;border-radius:6px;padding:6px;font-weight:700;font-size:11.5px;"
        )
        lbl_short.setWordWrap(True)
        lbl_short.setVisible(False)
        dlay.addWidget(lbl_short)
        spn_ret_qty.valueChanged.connect(lambda v: lbl_short.setVisible(int(v) < expected_qty))

        dlay.addWidget(QLabel(tr("desks.dispatch.ret_dlg_reason_lbl")))
        cmb_reason = QComboBox()
        cmb_reason.setEditable(True)
        cmb_reason.addItems(reasons)
        cmb_reason.setFixedHeight(34)
        dlay.addWidget(cmb_reason)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        b_cancel = QPushButton(tr("common.cancel"))
        b_cancel.setFixedHeight(34)
        b_cancel.clicked.connect(dlg_ret.reject)
        b_ok = QPushButton(tr("desks.dispatch.ret_dlg_confirm_btn"))
        b_ok.setFixedHeight(34)
        b_ok.setStyleSheet(
            "QPushButton { background:#D97706;color:#FFFFFF;border:none;border-radius:7px;padding:0 14px;font-weight:800; }"
            "QPushButton:hover { background:#B45309; }"
        )
        b_ok.clicked.connect(dlg_ret.accept)
        btn_row.addWidget(b_cancel)
        btn_row.addWidget(b_ok)
        dlay.addLayout(btn_row)

        if dlg_ret.exec() != QDialog.Accepted:
            return
        reason = cmb_reason.currentText().strip() or tr("desks.dispatch.ret_default_reason")
        returned_qty = int(spn_ret_qty.value())

        drv_name = str(order.get("Transporter_Name") or "").strip()
        attempt_tag = ""
        if drv_name:
            reached = QMessageBox.question(
                self,
                tr("desks.dispatch.ret_attempt_title"),
                tr("desks.dispatch.ret_attempt_body", driver=drv_name),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if reached == QMessageBox.Yes:
                attempt_tag = f" [ATTEMPT_DUE:200 — {drv_name}]"
            else:
                attempt_tag = " [ATTEMPT_ZERO]"

        try:
            from database.gate_exit_manager import record_driver_return_to_depot
            u = getattr(self.data_manager, "current_user", None) or {}
            res = record_driver_return_to_depot(
                self.data_manager.db,
                order_id=oid,
                returned_qty=returned_qty,
                expected_qty=expected_qty,
                reason=f"{reason}{attempt_tag}",
                user_id=u.get("User_ID"),
                user_name=str(u.get("Full_Name") or u.get("Username") or tr("desks.dispatch.default_storekeeper")),
            )
            if not res.get("success"):
                QMessageBox.warning(self, tr("common.error"), str(res.get("message") or tr("desks.dispatch.ret_save_err")))
                return
            short_msg = (
                tr("desks.dispatch.ret_ok_short_suffix", returned=returned_qty, expected=expected_qty)
                if res.get("is_short")
                else ""
            )
            QMessageBox.information(
                self,
                tr("desks.dispatch.ret_ok_title"),
                tr(
                    "desks.dispatch.ret_ok_body",
                    exit_no=res.get("exit_bond_number"),
                    returned=returned_qty,
                    expected=expected_qty,
                    short_msg=short_msg,
                ),
            )
            self.refresh_dispatch_queue()
        except Exception as exc:
            QMessageBox.warning(self, tr("common.error"), str(exc))

    def _open_warehouse_slip_request(self) -> None:
        from ui.widgets.appliance_desks.warehouse_slip_dialog import WarehouseSlipDialog
        uid = getattr(self.data_manager, "current_user_id", None) if self.data_manager else None
        dlg = WarehouseSlipDialog(parent=self, data_manager=self.data_manager, user_id=uid)
        dlg.exec()
        self.refresh_dispatch_queue()

    def _open_entree_magasin(self, initial_slip_id: Optional[int] = None) -> None:
        from ui.widgets.appliance_desks.warehouse_entry_dialog import WarehouseEntryDialog
        uid = getattr(self.data_manager, "current_user_id", None) if self.data_manager else None
        dlg = WarehouseEntryDialog(
            parent=self,
            data_manager=self.data_manager,
            user_id=uid,
            initial_slip_id=initial_slip_id,
        )
        dlg.exec()
        self.refresh_dispatch_queue()

    def _apply_entry_traces_badge_ui(self, cnt: int) -> None:
        if not hasattr(self, "btn_entry_traces_dispatch"):
            return
        self._entry_traces_count = int(cnt or 0)
        if self._entry_traces_count > 0:
            txt = tr("desks.dispatch.btn_entry_traces_count", count=self._entry_traces_count)
        else:
            txt = tr("desks.dispatch.btn_entry_traces")
        self.btn_entry_traces_dispatch.setText(txt)

    def _refresh_entry_traces_badge(self) -> None:
        if not hasattr(self, "btn_entry_traces_dispatch"):
            return
        dm = self.data_manager

        def _fetch() -> int:
            try:
                from database.reception_trace import count_today_receptions
                return int(count_today_receptions(data_manager=dm) or 0)
            except Exception:
                return 0

        run_async(self, "dispatch_entry_traces_badge", _fetch, self._apply_entry_traces_badge_ui)

    def _open_entry_traces_dialog(self) -> None:
        from ui.widgets.appliance_desks.reception_trace_dialog import ReceptionTraceDialog
        dlg = ReceptionTraceDialog(
            data_manager=self.data_manager,
            parent=self,
            initial_today_only=True,
        )
        dlg.exec()
        self._refresh_entry_traces_badge()

    def _open_today_exit_bons(self) -> None:
        from ui.widgets.appliance_desks.today_exit_bons_dialog import TodayExitBonsDialog
        dlg = TodayExitBonsDialog(parent=self, data_manager=self.data_manager)
        dlg.exec()

    def _apply_entree_badge_ui(self, cnt: int) -> None:
        if not hasattr(self, "btn_entree_magasin"):
            return
        self._pending_be_count = int(cnt or 0)
        base = tr("desks.dispatch.btn_entree_magasin")
        self.btn_entree_magasin.setText(
            f"{base} ({self._pending_be_count})" if self._pending_be_count > 0 else base
        )

    def _refresh_entree_badge(self) -> None:
        if not hasattr(self, "btn_entree_magasin"):
            return
        db_obj = getattr(self.data_manager, "db", None) if self.data_manager else None
        if db_obj is None:
            return

        def _fetch() -> int:
            try:
                from database.warehouse_slip_manager import count_pending_slips
                return int(count_pending_slips(db=db_obj) or 0)
            except Exception:
                return 0

        run_async(self, "dispatch_entree_badge", _fetch, self._apply_entree_badge_ui)

    def _open_route_planner(self) -> None:
        from ui.widgets.appliance_desks.route_planner_dialog import RoutePlannerDialog

        self._load_transporters_cache()
        dlg = RoutePlannerDialog(
            orders=self._all_dispatch_orders,
            data_manager=self.data_manager,
            transporters=getattr(self, "_transporters_cache", []),
            parent=self,
        )
        dlg.exec()
        if getattr(dlg, "any_assigned", False):
            self.refresh_dispatch_queue()

    def _open_delivery_info(self, order: Dict[str, Any]) -> None:
        oid = int(order.get("Order_ID") or 0)
        if oid:
            self._last_interacted_order_id = oid
        dlg = OrderDeliveryInfoDialog(
            order,
            data_manager=self.data_manager,
            transporters_cache=getattr(self, "_transporters_cache", []),
            parent=self,
        )
        dlg.exec()
        if getattr(dlg, "transporter_updated", False):
            self.refresh_dispatch_queue()

    def _on_table_double_clicked(self, index) -> None:
        row = index.row()
        be_slips = getattr(self, "_table_be_slips", None) or []
        if 0 <= row < len(be_slips):
            self._open_entree_magasin(initial_slip_id=int(be_slips[row].get("Slip_ID") or 0))
            return
        ord_row = row - len(be_slips)
        if 0 <= ord_row < len(self._dispatch_orders):
            if index.column() == 7:
                self._open_delivery_info(self._dispatch_orders[ord_row])
            else:
                self.open_bon_scan_dialog(self._dispatch_orders[ord_row])

    def _try_handle_route_barcode(self, raw_scan: str) -> bool:
        """Intercept driver route barcodes (RT-...) for direct Feuille de Route auto-print."""
        clean = str(raw_scan or "").strip()
        if not clean:
            return False
        from ui.widgets.appliance_desks.route_sheet_printer import (
            handle_route_barcode_scan,
            is_route_barcode,
        )
        if not is_route_barcode(clean):
            return False
        user_name = ""
        u = getattr(self, "current_user", None)
        if isinstance(u, dict):
            user_name = str(u.get("Full_Name") or u.get("Username") or "")
        elif self.data_manager is not None and hasattr(self.data_manager, "current_user"):
            cu = getattr(self.data_manager, "current_user", None)
            if isinstance(cu, dict):
                user_name = str(cu.get("Full_Name") or cu.get("Username") or "")
        handle_route_barcode_scan(self, self.data_manager, clean, printed_by=user_name)
        return True

    def _on_search_enter(self) -> None:
        raw_txt = self.txt_order_search.text().strip()
        if raw_txt and self._try_handle_route_barcode(raw_txt):
            self.txt_order_search.clear()
            return
        if not self._dispatch_orders and raw_txt:
            # Allow re-scanning a completed Bon Rouge / BL barcode even when "En attente" is selected
            if hasattr(self, "btn_status_all") and not self.btn_status_all.isChecked():
                self.btn_status_all.setChecked(True)
                self._apply_order_filters()
        if len(self._dispatch_orders) == 1:
            self.open_bon_scan_dialog(self._dispatch_orders[0])

    def open_bon_scan_dialog(self, order_data: Dict[str, Any]) -> None:
        oid = int(order_data.get("Order_ID") or 0)
        if oid:
            self._last_interacted_order_id = oid

        # Gate modified bons ONLY before/during dispatch exit (En attente):
        # already-completed bons opened via "Voir / PDF" should be viewable without
        # re-scanning the 6-digit revision barcode.
        is_completed_order = self._is_order_completed(order_data)
        bonds_mgr = getattr(self.data_manager, "bonds", None) if self.data_manager else None
        needs_rev = False
        verified_rev_code = None
        if not is_completed_order:
            needs_rev = bool(str(order_data.get("Current_Revision_Code") or "").strip())
            if oid and bonds_mgr and hasattr(bonds_mgr, "verify_bon_revision_code"):
                chk = bonds_mgr.verify_bon_revision_code(oid, None)
                needs_rev = bool(chk.get("expected_required"))

        if needs_rev:
            rev_dlg = RevisionBarcodePromptDialog(
                data_manager=self.data_manager,
                order_id=oid,
                order_number=str(order_data.get("Order_Number") or f"#{oid}"),
                parent=self,
            )
            self._active_dialog = rev_dlg
            try:
                if rev_dlg.exec() != RevisionBarcodePromptDialog.Accepted or not rev_dlg.verified:
                    return
                verified_rev_code = getattr(rev_dlg, "verified_code", None)
            finally:
                self._active_dialog = None

        dlg = DispatchBonScanDialog(
            self.data_manager,
            order_data,
            parent=self,
            verified_revision_code=verified_rev_code,
        )
        self._active_dialog = dlg
        try:
            accepted = dlg.exec() == DispatchBonScanDialog.Accepted
            if accepted and dlg.dispatch_result:
                ord_num = str(order_data.get("Order_Number") or "")
                codes = [
                    c
                    for st in dlg._line_states
                    for c in st.get("scanned_codes", [])
                ]
                # Auto-mark as Délivré when a PC 'À monter au magasin' item is scanned out
                # (the client takes the item immediately from the shop upstairs).
                if (
                    self._order_short_type(order_data) == "PC"
                    and self._is_bring_up_order(order_data)
                    and order_data.get("Order_ID")
                    and self.data_manager
                    and hasattr(self.data_manager, "bonds")
                    and hasattr(self.data_manager.bonds, "mark_delivery_delivered")
                ):
                    try:
                        from datetime import datetime
                        uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                        self.data_manager.bonds.mark_delivery_delivered(
                            order_id=int(order_data["Order_ID"]),
                            delivered_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            notes="Remis directement au client au magasin (auto sortie)",
                            user_id=uid,
                        )
                    except Exception as auto_err:
                        logger.warning(f"Auto-deliver skipped for bring-up bon {ord_num}: {auto_err}")
                self.stockDispatched.emit(ord_num, codes)
                self.refresh_dispatch_queue()
            elif getattr(dlg, "transporter_updated", False):
                self.refresh_dispatch_queue()
        finally:
            self._active_dialog = None

    def process_scanned_barcode(self, raw_scan: str) -> None:
        """Routes hardware HID barcode scanner input either to route-sheet auto-print, active scan dialog, or search bar."""
        clean = str(raw_scan or "").strip()
        if not clean:
            return
        if self._try_handle_route_barcode(clean):
            return
        if self._active_dialog is not None and self._active_dialog.isVisible():
            self._active_dialog.process_scan(clean)
            return
        self.txt_order_search.setText(clean)
        self._apply_order_filters()
        if not self._dispatch_orders and hasattr(self, "btn_status_all") and not self.btn_status_all.isChecked():
            self.btn_status_all.setChecked(True)
            self._apply_order_filters()
        if len(self._dispatch_orders) == 1:
            self.open_bon_scan_dialog(self._dispatch_orders[0])
