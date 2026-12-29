# -*- coding: utf-8 -*-

"""Transporter management mixin for DispatchBonScanDialog."""

from typing import Any, Dict, List, Optional
from PySide6.QtWidgets import QDialog, QMessageBox
from i18n import tr
from ._dialogs import QuickTransporterDialog

class _DispatchBonScanTransportersMixin:
    """Transporter selection, creation, badge display, and persistence."""

    def _load_transporters(self, select_id: Optional[int] = None, select_name: Optional[str] = None) -> None:
        transporters: List[Dict[str, Any]] = []
        if self.data_manager and hasattr(self.data_manager, "bonds") and hasattr(self.data_manager.bonds, "get_transporters"):
            try:
                res = self.data_manager.bonds.get_transporters(active_only=True)
                if isinstance(res, list):
                    transporters = res
            except Exception:
                transporters = []
        self._transporters_cache = transporters

        target_id = select_id if select_id is not None else self.order_data.get("Transporter_ID")
        target_name = str(select_name or self.order_data.get("Transporter_Name") or "").strip()

        self.cb_transporter.blockSignals(True)
        self.cb_transporter.clear()
        self.cb_transporter.addItem(tr("desks.dispatch_scan.transporter_none"), None)
        matched_idx = 0
        for row in transporters:
            tid = row.get("Transporter_ID")
            name = str(row.get("Full_Name") or "").strip()
            phone = str(row.get("Phone") or "").strip()
            vehicle = str(row.get("Vehicle_Info") or "").strip()
            parts = [name]
            if phone:
                parts.append(phone)
            if vehicle:
                parts.append(vehicle)
            label = " — ".join(parts)
            self.cb_transporter.addItem(label, row)
            idx = self.cb_transporter.count() - 1
            if target_id and tid == target_id:
                matched_idx = idx
            elif not matched_idx and target_name and name.lower() == target_name.lower():
                matched_idx = idx

        if matched_idx == 0 and target_name:
            fallback_row = {
                "Transporter_ID": target_id,
                "Full_Name": target_name,
                "Phone": str(self.order_data.get("Transporter_Phone") or "").strip(),
            }
            lbl = f"{target_name} — {fallback_row['Phone']}" if fallback_row["Phone"] else target_name
            self.cb_transporter.addItem(lbl, fallback_row)
            matched_idx = self.cb_transporter.count() - 1

        self.cb_transporter.setCurrentIndex(matched_idx)
        self.cb_transporter.blockSignals(False)
        self._on_transporter_selection_changed()

    def _selected_transporter_payload(self) -> Dict[str, Any]:
        idx = self.cb_transporter.currentIndex()
        data = self.cb_transporter.itemData(idx) if idx >= 0 else None
        if isinstance(data, dict):
            return {
                "transporter_id": data.get("Transporter_ID") or None,
                "transporter_name": str(data.get("Full_Name") or "").strip() or None,
                "transporter_phone": str(data.get("Phone") or "").strip() or None,
            }
        raw_txt = self.cb_transporter.currentText().strip()
        none_lbl = tr("desks.dispatch_scan.transporter_none")
        if raw_txt and raw_txt != none_lbl:
            return {
                "transporter_id": None,
                "transporter_name": raw_txt,
                "transporter_phone": None,
            }
        return {"transporter_id": None, "transporter_name": None, "transporter_phone": None}

    def _refresh_transporter_badge(self) -> None:
        if not hasattr(self, "lbl_transporter_badge"):
            return
        t_name = str(self.order_data.get("Transporter_Name") or "").strip()
        t_phone = str(self.order_data.get("Transporter_Phone") or "").strip()
        if t_name:
            disp = f"{t_name} ({t_phone})" if t_phone else t_name
            self.lbl_transporter_badge.setText(tr("desks.dispatch_scan.transporter_assigned_badge", name=disp))
            self.lbl_transporter_badge.setStyleSheet(
                "font-size: 11.5px; font-weight: 700; color: #15803D; background-color: #DCFCE7; "
                "border: 1px solid #BBF7D0; border-radius: 6px; padding: 4px 10px;"
            )
            self.lbl_transporter_badge.setVisible(True)
        else:
            self.lbl_transporter_badge.setVisible(False)

    def _on_transporter_selection_changed(self) -> None:
        if hasattr(self, "btn_assign_transporter") and self.is_completed:
            payload = self._selected_transporter_payload()
            has_choice = bool(payload.get("transporter_id") or payload.get("transporter_name"))
            self.btn_assign_transporter.setEnabled(has_choice)
            self.btn_assign_transporter.setToolTip(
                tr("desks.dispatch_scan.tip_assign_transporter")
                if has_choice
                else tr("desks.dispatch_scan.tip_select_transporter_first")
            )

    def _open_add_transporter_dialog(self) -> None:
        dlg = QuickTransporterDialog(self.data_manager, parent=self)
        if dlg.exec() == QDialog.Accepted and dlg.created_transporter:
            created = dlg.created_transporter
            self._load_transporters(
                select_id=created.get("Transporter_ID"),
                select_name=created.get("Full_Name"),
            )

    def _save_transporter_assignment(self) -> None:
        payload = self._selected_transporter_payload()
        if not (payload.get("transporter_id") or payload.get("transporter_name")):
            QMessageBox.warning(
                self,
                tr("desks.dispatch_scan.lbl_transporter"),
                tr("desks.dispatch_scan.tip_select_transporter_first"),
            )
            return

        order_id = int(self.order_data["Order_ID"])
        exit_bond_id = self.order_data.get("Exit_Bond_ID")
        try:
            uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
            if self.data_manager and hasattr(self.data_manager, "bonds") and hasattr(self.data_manager.bonds, "assign_transporter_to_bon"):
                res = self.data_manager.bonds.assign_transporter_to_bon(
                    order_id=order_id,
                    transporter_id=payload.get("transporter_id"),
                    transporter_name=payload.get("transporter_name"),
                    transporter_phone=payload.get("transporter_phone"),
                    user_id=uid,
                    exit_bond_id=exit_bond_id,
                )
            else:
                res = {
                    "success": True,
                    "transporter_id": payload.get("transporter_id"),
                    "transporter_name": payload.get("transporter_name") or "",
                    "transporter_phone": payload.get("transporter_phone") or "",
                }

            self.order_data["Transporter_ID"] = res.get("transporter_id")
            self.order_data["Transporter_Name"] = res.get("transporter_name") or payload.get("transporter_name") or ""
            self.order_data["Transporter_Phone"] = res.get("transporter_phone") or payload.get("transporter_phone") or ""
            self.transporter_updated = True
            self._refresh_transporter_badge()
            QMessageBox.information(
                self,
                tr("desks.dispatch_scan.msg_transporter_ok_title"),
                tr(
                    "desks.dispatch_scan.msg_transporter_ok_body",
                    order_num=self._ord_num,
                    name=self.order_data["Transporter_Name"],
                ),
            )
        except Exception as err:
            QMessageBox.critical(self, tr("desks.dispatch_scan.msg_transporter_err_title"), str(err))
