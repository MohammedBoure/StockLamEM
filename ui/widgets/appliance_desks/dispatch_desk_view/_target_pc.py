# -*- coding: utf-8 -*-

"""Bring-up polling, target-PC identity, and order status predicates for DispatchDeskWidget."""

from typing import Any, Dict, Optional
from PySide6.QtWidgets import QDialog, QMessageBox
from i18n import tr
from ui.async_loader import is_sync_test_mode, run_async

class _DispatchTargetPcMixin:
    """Bring-up polling, target-PC designation, reminder alerts, and status predicates."""

    def _poll_bring_up_updates(self) -> None:
        """Periodically check lightweight DB sync signature off the UI thread so cross-PC updates arrive smoothly."""
        from PySide6.QtWidgets import QApplication
        if getattr(self, "_sync_managed_by_parent", False):
            return
        if QApplication.activeModalWidget() is not None:
            return
        if getattr(self, "_active_dialog", None) is not None:
            return
        if not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        if self.isVisible() and hasattr(self, "txt_order_search") and self.txt_order_search.text().strip():
            return

        dm = self.data_manager

        def _fetch() -> Dict[str, Any]:
            target = None
            if hasattr(dm, "company_settings"):
                getter = getattr(dm.company_settings, "get_bring_up_target_device", None)
                if callable(getter):
                    try:
                        raw = getter()
                        if isinstance(raw, dict) and (raw.get("device_id") or raw.get("hostname")):
                            target = raw
                    except Exception:
                        target = None
            sig = None
            bonds = getattr(dm, "bonds", None)
            get_sig = getattr(bonds, "get_sync_signature", None) if bonds is not None else None
            if callable(get_sig):
                try:
                    raw_sig = get_sig()
                    if isinstance(raw_sig, str) and raw_sig:
                        sig = raw_sig
                except Exception:
                    sig = None
            return {"target": target, "sig": sig, "has_sig_fn": callable(get_sig)}

        def _on_success(payload: Dict[str, Any]) -> None:
            if QApplication.activeModalWidget() is not None or getattr(self, "_active_dialog", None) is not None:
                return
            self._cached_target_device = payload.get("target")
            self._target_device_loaded = True
            self._update_target_pc_ui()
            sig = payload.get("sig")
            if payload.get("has_sig_fn") and sig:
                if sig == self._last_sync_sig:
                    return
                self._last_sync_sig = sig
            self.refresh_dispatch_queue()

        run_async(self, "dispatch_bring_up_poll", _fetch, _on_success)

    @staticmethod
    def _local_device_identity() -> Dict[str, str]:
        try:
            from database.company_settings_manager import get_local_device_identity
            return get_local_device_identity()
        except Exception:
            import socket
            import uuid
            host = socket.gethostname() or "StockLam PC"
            return {"hostname": host, "device_id": f"{host}-{uuid.getnode():012x}"}

    @staticmethod
    def _fetch_target_pc_raw(data_manager: Any) -> Optional[Dict[str, str]]:
        """Pure-Python DB read of the designated basement PC (safe on a worker thread)."""
        if data_manager and hasattr(data_manager, "company_settings"):
            getter = getattr(data_manager.company_settings, "get_bring_up_target_device", None)
            if callable(getter):
                try:
                    raw = getter()
                    if isinstance(raw, dict) and (raw.get("device_id") or raw.get("hostname")):
                        return raw
                except Exception:
                    return None
        return None

    def _refresh_target_pc_state(self) -> None:
        """Reload centrally stored basement target PC from Company_Settings asynchronously."""
        dm = self.data_manager

        def _apply(target: Optional[Dict[str, str]]) -> None:
            self._cached_target_device = target
            self._target_device_loaded = True
            self._update_target_pc_ui()

        run_async(
            self,
            "dispatch_target_pc",
            lambda: self._fetch_target_pc_raw(dm),
            _apply,
        )

    def _is_this_pc_bring_up_target(self) -> bool:
        """Return True ONLY if this PC is explicitly designated as the sous-sol PC (silent when unset)."""
        if not self._target_device_loaded:
            if is_sync_test_mode():
                self._refresh_target_pc_state()
            else:
                self._refresh_target_pc_state()
                return False
        target = self._cached_target_device
        if not isinstance(target, dict) or not (target.get("device_id") or target.get("hostname")):
            return False
        local = self._local_device_identity()
        t_id = str(target.get("device_id") or "").strip()
        t_host = str(target.get("hostname") or "").strip().lower()
        if t_id:
            return t_id == local["device_id"]
        return bool(t_host) and t_host == local["hostname"].lower()

    def _update_target_pc_ui(self) -> None:
        btn = getattr(self, "btn_target_pc", None)
        chk = getattr(self, "chk_bring_up_sound", None)
        if btn is None:
            return
        local = self._local_device_identity()
        target = self._cached_target_device if isinstance(self._cached_target_device, dict) else None
        btn.setToolTip(tr("desks.dispatch.btn_target_pc_tip", local_id=local["device_id"]))

        if target is None:
            btn.setText(tr("desks.dispatch.btn_target_pc_set"))
            btn.setStyleSheet(
                "QPushButton#BtnDispatchTargetPC { background:#FFFFFF; color:#475569; "
                "border:1px solid #CBD5E1; border-radius:6px; padding:0 10px; font-size:11.5px; font-weight:700; }"
                "QPushButton#BtnDispatchTargetPC:hover { background:#F1F5F9; border-color:#94A3B8; }"
            )
            if chk is not None:
                chk.setEnabled(True)
                chk.setToolTip(tr("desks.dispatch.chk_sound_basement_tip"))
        elif self._is_this_pc_bring_up_target():
            btn.setText(tr("desks.dispatch.btn_target_pc_active").replace("🎯", "").strip())
            btn.setStyleSheet(
                "QPushButton#BtnDispatchTargetPC { background:#ECFDF5; color:#047857; "
                "border:1.5px solid #34D399; border-radius:6px; padding:0 10px; font-size:11.5px; font-weight:800; }"
                "QPushButton#BtnDispatchTargetPC:hover { background:#D1FAE5; }"
            )
            if chk is not None:
                chk.setEnabled(True)
                chk.setToolTip(tr("desks.dispatch.chk_sound_basement_tip"))
        else:
            host = str(target.get("label") or target.get("hostname") or target.get("device_id") or "")
            btn.setText(tr("desks.dispatch.btn_target_pc_other", host=host))
            btn.setStyleSheet(
                "QPushButton#BtnDispatchTargetPC { background:#FFFBEB; color:#B45309; "
                "border:1px solid #FCD34D; border-radius:6px; padding:0 10px; font-size:11.5px; font-weight:700; }"
                "QPushButton#BtnDispatchTargetPC:hover { background:#FEF3C7; }"
            )
            if chk is not None:
                chk.setEnabled(False)
                chk.setToolTip(tr("desks.dispatch.chk_sound_basement_tip"))

    def _on_toggle_target_pc(self) -> None:
        if not self.data_manager or not hasattr(self.data_manager, "company_settings"):
            QMessageBox.warning(self, tr("common.warning"), tr("desks.dispatch.target_pc_save_err"))
            return
        setter = getattr(self.data_manager.company_settings, "set_bring_up_target_device", None)
        if not callable(setter):
            QMessageBox.warning(self, tr("common.warning"), tr("desks.dispatch.target_pc_save_err"))
            return

        local = self._local_device_identity()
        target = self._cached_target_device if isinstance(self._cached_target_device, dict) else None
        if target is None:
            msg = tr("desks.dispatch.target_pc_confirm_msg", host=local["hostname"], local_id=local["device_id"])
            new_val = {"device_id": local["device_id"], "hostname": local["hostname"], "label": local["hostname"]}
            done_msg = tr("desks.dispatch.target_pc_set_ok", host=local["hostname"])
        elif self._is_this_pc_bring_up_target():
            msg = tr("desks.dispatch.target_pc_clear_msg", host=local["hostname"])
            new_val = None
            done_msg = tr("desks.dispatch.target_pc_clear_ok")
        else:
            cur_host = str(target.get("label") or target.get("hostname") or target.get("device_id") or "")
            msg = tr("desks.dispatch.target_pc_reassign_msg", current_host=cur_host, host=local["hostname"])
            new_val = {"device_id": local["device_id"], "hostname": local["hostname"], "label": local["hostname"]}
            done_msg = tr("desks.dispatch.target_pc_set_ok", host=local["hostname"])

        ans = QMessageBox.question(
            self,
            tr("desks.dispatch.target_pc_confirm_title"),
            msg,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if ans != QMessageBox.Yes:
            return

        # Setting or clearing the designated basement PC requires Admin approval
        from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal
        action_title = (
            tr("desks.dispatch.target_pc_auth_clear")
            if new_val is None
            else tr("desks.dispatch.target_pc_auth_set", host=local["hostname"])
        )
        auth = AdminAuthModal(
            client_name=action_title,
            requested_amount=0.0,
            data_manager=self.data_manager,
            parent=self,
            window_title=tr("desks.dispatch.target_pc_auth_title"),
            header_title=tr("desks.dispatch.target_pc_auth_header"),
            amount_label=tr("desks.dispatch.target_pc_auth_op_label"),
            confirm_text=tr("desks.dispatch.target_pc_auth_confirm"),
            show_credit_limit=False,
        )
        if auth.exec() != QDialog.Accepted:
            return
        if not setter(new_val):
            QMessageBox.critical(self, tr("common.error"), tr("desks.dispatch.target_pc_save_err"))
            return
        if new_val is not None and hasattr(self, "chk_bring_up_sound"):
            self.chk_bring_up_sound.setChecked(True)
        self._refresh_target_pc_state()
        QMessageBox.information(self, tr("common.success"), done_msg)

    def _notify_bring_up_orders(self, new_ids: set) -> None:
        """Play audible alert and flash taskbar when new [MONTER_MAGASIN] bons arrive."""
        self._play_bring_up_chime()
        try:
            from PySide6.QtWidgets import QApplication
            win = self.window()
            if win is not None:
                QApplication.alert(win, 0)
        except Exception:
            pass

    def _is_bring_up_sound_enabled(self) -> bool:
        """Automatic: sound alerts are ALWAYS ON on the designated sous-sol PC, silent everywhere else."""
        return self._is_this_pc_bring_up_target()

    def _check_bring_up_reminder(self) -> None:
        """Play sound every 15s ONLY if there is a pending bring-up-to-shop ([MONTER_MAGASIN]) order."""
        if not self._is_bring_up_sound_enabled():
            return
        has_bring_up = any(
            not self._is_order_completed(o)
            and self._order_short_type(o) == "PC"
            and self._is_bring_up_order(o)
            for o in self._all_dispatch_orders
        )
        if has_bring_up:
            self._play_bring_up_chime()

    def _check_urgent_reminder(self) -> None:
        """Play sound every 5 minutes ONLY if there is a pending urgent sortie ([URGENT]) order."""
        if not self._is_bring_up_sound_enabled():
            return
        has_urgent = any(
            not self._is_order_completed(o)
            and self._is_urgent_order(o)
            for o in self._all_dispatch_orders
        )
        if has_urgent:
            self._play_bring_up_chime()

    @staticmethod
    def _is_bring_up_order(order: Dict[str, Any]) -> bool:
        return "[MONTER_MAGASIN]" in str(order.get("Delivery_Notes") or "")

    @staticmethod
    def _is_urgent_order(order: Dict[str, Any]) -> bool:
        return "[URGENT]" in str(order.get("Delivery_Notes") or "")

    @staticmethod
    def _is_client_called_order(order: Dict[str, Any]) -> bool:
        return "[CLIENT_APPELÉ]" in str(order.get("Delivery_Notes") or "")

    @staticmethod
    def _is_delivery_delivered(order: Dict[str, Any]) -> bool:
        return "[DÉLIVRÉ]" in str(order.get("Delivery_Notes") or "")

    @staticmethod
    def _is_returned_to_shop(order: Dict[str, Any]) -> bool:
        return "[RETOUR_MAGASIN]" in str(order.get("Delivery_Notes") or "")

    @staticmethod
    def _delivered_trace_line(order: Dict[str, Any]) -> str:
        for ln in reversed(str(order.get("Delivery_Notes") or "").splitlines()):
            if "[DÉLIVRÉ]" in ln:
                return ln.strip()
        return ""

    @staticmethod
    def _play_bring_up_chime() -> None:
        import threading
        def _beep() -> None:
            try:
                import winsound
                winsound.MessageBeep(winsound.MB_ICONHAND)
                for freq, dur in (
                    (1900, 180),
                    (1100, 140),
                    (2100, 180),
                    (1100, 140),
                    (2300, 260),
                ):
                    winsound.Beep(freq, dur)
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            except Exception:
                try:
                    from PySide6.QtWidgets import QApplication
                    QApplication.beep()
                except Exception:
                    pass
        threading.Thread(target=_beep, daemon=True).start()
