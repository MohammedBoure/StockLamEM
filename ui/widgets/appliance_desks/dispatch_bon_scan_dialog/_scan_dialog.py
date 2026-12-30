# -*- coding: utf-8 -*-

"""Main DispatchBonScanDialog coordinating scanning, confirmation, forced admin exit, and PDF export."""

from datetime import datetime
from typing import Any, Dict, List, Optional, Set
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QMessageBox, QWidget
from i18n import get_translator, tr
from ui.widgets.appliance_desks.bon_pdf_export import export_exit_bon_to_pdf
import sys
from ._scan_transporters import _DispatchBonScanTransportersMixin
from ._scan_ui import _DispatchBonScanUiMixin

def _pkg():
    return sys.modules[__package__]


class DispatchBonScanDialog(
    _DispatchBonScanUiMixin,
    _DispatchBonScanTransportersMixin,
    QDialog,
):
    """
    Large verification dialog where the storekeeper must perform a fresh scan
    of every pre-selected unit before confirming & emitting a Bon de Sortie or Bon Rouge.
    """

    def __init__(
        self,
        data_manager: Any,
        order_data: Dict[str, Any],
        parent: Optional[QWidget] = None,
        verified_revision_code: Optional[str] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.order_data = dict(order_data or {})
        self._verified_revision_code = verified_revision_code
        self.is_completed = bool(self.order_data.get("Is_Completed"))
        self.dispatch_result: Optional[Dict[str, Any]] = None
        self.transporter_updated: bool = False
        self._transporters_cache: List[Dict[str, Any]] = []

        self._line_states: List[Dict[str, Any]] = []
        self._used_serials: Set[str] = set()
        self._build_line_states()

        self._ord_num = str(self.order_data.get("Order_Number") or f"#{self.order_data.get('Order_ID', '')}")
        self.setModal(True)
        self.setWindowFlags(
            self.windowFlags()
            | Qt.Window
            | Qt.WindowMinimizeButtonHint
            | Qt.WindowMaximizeButtonHint
            | Qt.WindowCloseButtonHint
        )
        self.resize(1180, 640)
        self.setMinimumSize(620, 420)
        from ui.dialog_utils import fit_dialog_to_screen
        fit_dialog_to_screen(self, center=True)

        self._init_ui()
        self._load_transporters()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self._refresh_table()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self.is_completed and hasattr(self, "txt_scan"):
            QTimer.singleShot(50, self.txt_scan.setFocus)

    def _build_line_states(self) -> None:
        self._line_states = []
        for line in self.order_data.get("lines") or []:
            qty_ordered = max(1, int(line.get("Quantity_Ordered") or 1))
            qty_already_dispatched = max(0, int(line.get("Quantity_Dispatched") or 0))
            qty_required = qty_ordered if self.is_completed else max(0, qty_ordered - qty_already_dispatched)
            if not self.is_completed and qty_required <= 0:
                continue

            # Collect all valid product/Réf/batch codes for this line
            valid_codes: Set[str] = set()
            for field in ("Barcode", "Manuf_Cat_No", "Batch_Barcodes", "Batch_Refs"):
                raw_csv = str(line.get(field) or "")
                for part in raw_csv.split(","):
                    p = part.strip()
                    if p:
                        valid_codes.add(p.upper())

            ref_display = str(line.get("Manuf_Cat_No") or "").strip()
            bc_display = str(line.get("Barcode") or "").strip()
            if not bc_display and line.get("Batch_Barcodes"):
                bc_display = str(line.get("Batch_Barcodes")).split(",")[0].strip()
            if bc_display and ref_display and ref_display != bc_display:
                code_display = f"{bc_display}  |  {ref_display}"
            else:
                code_display = bc_display or ref_display or "—"

            self._line_states.append(
                {
                    "line_id": int(line.get("Line_ID") or 0),
                    "product_id": int(line.get("Product_ID") or 0),
                    "product_name": str(line.get("Product_Name") or ""),
                    "brand": str(line.get("Brand_Mark") or ""),
                    "color": str(line.get("Color_Finish") or ""),
                    "code_display": code_display,
                    "valid_codes": valid_codes,
                    "qty_ordered": qty_ordered,
                    "qty_required": qty_required,
                    "fulfillment_source": str(line.get("Fulfillment_Source") or "TAHER").strip().upper(),
                    "scanned_codes": [] if not self.is_completed else [tr("desks.dispatch_scan.verified_marker")] * qty_ordered,
                    "unit_price_ttc": float(line.get("Unit_Price_TTC") or 0.0),
                    "last_scan_time": "-" if not self.is_completed else str(self.order_data.get("Exit_Timestamp") or "-")[:16],
                }
            )

    def _set_feedback(self, text: str, kind: str = "info") -> None:
        if not hasattr(self, "lbl_scan_feedback"):
            return
        styles = {
            "ok": "font-size: 12px; color: #15803D; font-weight: 700;",
            "error": "font-size: 12px; color: #DC2626; font-weight: 700;",
            "warn": "font-size: 12px; color: #B45309; font-weight: 700;",
            "info": "font-size: 12px; color: #475569; font-weight: 600;",
        }
        self.lbl_scan_feedback.setStyleSheet(styles.get(kind, styles["info"]))
        self.lbl_scan_feedback.setText(text)

    def _reset_scans(self) -> None:
        self._used_serials.clear()
        for st in self._line_states:
            st["scanned_codes"] = []
            st["last_scan_time"] = "-"
        self._set_feedback(tr("desks.dispatch_scan.feedback_reset"), "info")
        self._refresh_table()
        if hasattr(self, "txt_scan"):
            self.txt_scan.setFocus()

    def _on_scan_completer_activated(self, text: str) -> None:
        if hasattr(self, "_auto_scan_timer"):
            self._auto_scan_timer.stop()
        clean = str(text or "").strip()
        if clean:
            self.txt_scan.blockSignals(True)
            self.txt_scan.setText(clean)
            self.txt_scan.blockSignals(False)
            QTimer.singleShot(0, self._on_scan_submit)

    def _on_scan_text_changed(self, text: str) -> None:
        if self.is_completed:
            return
        if hasattr(self, "_auto_scan_timer"):
            self._auto_scan_timer.stop()
        clean_up = str(text or "").strip().upper()
        if not clean_up:
            return
        code_part = clean_up.split("::", 1)[1].strip() if "::" in clean_up else clean_up
        pending_codes = {
            str(c).strip().upper()
            for st in self._line_states
            if len(st.get("scanned_codes", [])) < int(st.get("qty_required") or 0)
            for c in st.get("valid_codes", set())
            if str(c).strip()
        }
        if code_part in pending_codes:
            has_longer_prefix = any(c != code_part and c.startswith(code_part) for c in pending_codes)
            if has_longer_prefix and hasattr(self, "_auto_scan_timer"):
                self._auto_scan_timer.start(180)
            else:
                QTimer.singleShot(0, self._on_scan_submit)

    def _on_scan_submit(self) -> None:
        if hasattr(self, "_auto_scan_timer"):
            self._auto_scan_timer.stop()
        raw = self.txt_scan.text().strip()
        self.txt_scan.blockSignals(True)
        self.txt_scan.clear()
        self.txt_scan.blockSignals(False)
        if raw:
            self.process_scan(raw)
        self.txt_scan.setFocus()

    def process_scan(self, raw_scan: str) -> bool:
        """
        Matches a scanned barcode / Réf / serial number against pending pre-selected lines.
        Supports product-level barcode/Réf tracking AND unique serial tracking.
        """
        if self.is_completed:
            return False

        clean = raw_scan.strip()
        clean_up = clean.upper()
        if not clean_up:
            return False

        explicit_prod_id: Optional[int] = None
        code_part = clean_up
        if "::" in clean_up:
            parts = clean_up.split("::", 1)
            if parts[0].isdigit():
                explicit_prod_id = int(parts[0])
                code_part = parts[1].strip()

        # 1. Check if this code is a registered unique serial in Product_Serials
        is_serial = False
        if self.data_manager and hasattr(self.data_manager, "serials"):
            try:
                db_serial = self.data_manager.serials.get_serial_details(code_part)
            except Exception:
                db_serial = None
            if db_serial:
                if db_serial.get("Status") != "IN_STOCK":
                    self._set_feedback(
                        tr("desks.dispatch_scan.feedback_not_in_stock", code=code_part, status=db_serial.get("Status")),
                        "error",
                    )
                    return False
                if code_part in self._used_serials:
                    self._set_feedback(
                        tr("desks.dispatch_scan.feedback_duplicate_serial", code=code_part),
                        "error",
                    )
                    return False
                explicit_prod_id = int(db_serial["Product_ID"])
                is_serial = True

        # 2. If not resolved yet, try universal barcode lookup (Products_Master / Inventory_Batches / Réf)
        if explicit_prod_id is None and self.data_manager and hasattr(self.data_manager, "serials"):
            if hasattr(self.data_manager.serials, "find_product_by_any_barcode"):
                try:
                    found = self.data_manager.serials.find_product_by_any_barcode(code_part)
                    if isinstance(found, dict) and found.get("Product_ID"):
                        explicit_prod_id = int(found["Product_ID"])
                except Exception:
                    pass

        # 3. Match against a line that still needs scans
        matched_line = None
        already_complete_match = False
        for st in self._line_states:
            code_matches = (
                (explicit_prod_id is not None and st["product_id"] == explicit_prod_id)
                or (code_part in st["valid_codes"])
            )
            if not code_matches:
                continue
            if len(st["scanned_codes"]) < st["qty_required"]:
                matched_line = st
                break
            already_complete_match = True

        if matched_line is None:
            if already_complete_match:
                self._set_feedback(
                    tr("desks.dispatch_scan.feedback_qty_reached", code=code_part),
                    "warn",
                )
            else:
                self._set_feedback(
                    tr("desks.dispatch_scan.feedback_unexpected", code=code_part),
                    "error",
                )
            return False

        # Enforce unique serial scan when the product has IN_STOCK serials registered in Product_Serials
        if (
            not is_serial
            and self.data_manager
            and hasattr(self.data_manager, "serials")
            and hasattr(self.data_manager.serials, "get_all_serials")
        ):
            try:
                in_stock_serials = self.data_manager.serials.get_all_serials(
                    product_id=int(matched_line["product_id"]),
                    status="IN_STOCK",
                )
                if in_stock_serials:
                    self._set_feedback(
                        tr("desks.dispatch_scan.feedback_serial_required", product=matched_line["product_name"]),
                        "error",
                    )
                    return False
            except Exception:
                pass

        matched_line["scanned_codes"].append(code_part)
        matched_line["last_scan_time"] = datetime.now().strftime("%H:%M:%S")
        if is_serial:
            self._used_serials.add(code_part)

        done_cnt = len(matched_line["scanned_codes"])
        req_cnt = matched_line["qty_required"]
        self._set_feedback(
            tr(
                "desks.dispatch_scan.feedback_ok",
                product=matched_line["product_name"],
                done=done_cnt,
                req=req_cnt,
                code=code_part,
            ),
            "ok",
        )
        self._refresh_table()
        return True

    def _submit_dispatch_payload(
        self,
        exit_doc_type: str,
        scans_payload: List[Dict[str, Any]],
        force_admin_exit: bool = False,
        admin_user_id: Optional[int] = None,
        admin_pin_or_pwd: str = "",
        force_reason: str = "",
    ) -> None:
        if not scans_payload:
            return

        order_id = int(self.order_data["Order_ID"])
        invoice_id = int(self.order_data.get("Invoice_ID") or 0)
        doc_label = tr("desks.dispatch_scan.doc_bon_rouge" if exit_doc_type == "BON_ROUGE" else "desks.dispatch_scan.doc_bon_sortie")

        try:
            tr_payload = self._selected_transporter_payload()
            if self.data_manager and hasattr(self.data_manager, "bonds"):
                uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                kwargs: Dict[str, Any] = {
                    "order_id": order_id,
                    "invoice_id": invoice_id,
                    "storekeeper_user_id": uid,
                    "scanned_items": scans_payload,
                    "exit_doc_type": exit_doc_type,
                }
                if tr_payload.get("transporter_id") or tr_payload.get("transporter_name"):
                    kwargs.update(tr_payload)
                if force_admin_exit:
                    kwargs.update(
                        {
                            "force_admin_exit": True,
                            "admin_user_id": admin_user_id,
                            "admin_pin_or_pwd": admin_pin_or_pwd,
                            "force_reason": force_reason,
                        }
                    )
                if self._verified_revision_code:
                    kwargs["revision_code"] = self._verified_revision_code
                res = self.data_manager.bonds.validate_and_dispatch_items(**kwargs)
            else:
                pfx = "BRG" if exit_doc_type == "BON_ROUGE" else "BS"
                res = {
                    "success": True,
                    "exit_bond_number": f"{pfx}-SIM-{order_id}",
                    "exit_doc_type": exit_doc_type,
                    "gate_pass": f"GATE-{order_id:04d}",
                    "order_status": "COMPLETED",
                    **tr_payload,
                }

            if tr_payload.get("transporter_name") or res.get("transporter_name"):
                self.order_data["Transporter_ID"] = res.get("transporter_id") or tr_payload.get("transporter_id")
                self.order_data["Transporter_Name"] = res.get("transporter_name") or tr_payload.get("transporter_name") or ""
                self.order_data["Transporter_Phone"] = res.get("transporter_phone") or tr_payload.get("transporter_phone") or ""
                self.transporter_updated = True

            self.dispatch_result = res
            exit_num = res.get("exit_bond_number", "")
            gate_pass = res.get("gate_pass", "")

            reply = QMessageBox.question(
                self,
                tr("desks.dispatch_scan.msg_success_title", doc_label=doc_label),
                tr(
                    "desks.dispatch_scan.msg_success_body",
                    doc_label=doc_label,
                    exit_num=exit_num,
                    gate_pass=gate_pass,
                ),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if reply == QMessageBox.Yes:
                export_exit_bon_to_pdf(
                    self.data_manager,
                    self.order_data,
                    exit_info={
                        "exit_bond_number": exit_num,
                        "exit_doc_type": exit_doc_type,
                        "gate_pass": gate_pass,
                        "scanned_lines": self._line_states,
                    },
                    parent_widget=self,
                )

            self.accept()
        except Exception as err:
            QMessageBox.critical(self, tr("desks.dispatch_scan.msg_error_title", doc_label=doc_label), str(err))

    def _confirm_dispatch(self, exit_doc_type: str) -> None:
        scans_payload: List[Dict[str, Any]] = []
        for st in self._line_states:
            f_src = str(st.get("fulfillment_source") or "TAHER").strip().upper()
            if f_src != "TAHER":
                req_cnt = int(st.get("qty_required") or 0)
                marker = f"EXTERNAL_{f_src}"
                for _ in range(req_cnt):
                    scans_payload.append(
                        {
                            "order_line_id": st["line_id"],
                            "product_id": st["product_id"],
                            "scanned_code": marker,
                        }
                    )
                continue
            for code in st["scanned_codes"]:
                scans_payload.append(
                    {
                        "order_line_id": st["line_id"],
                        "product_id": st["product_id"],
                        "scanned_code": code,
                    }
                )
        self._submit_dispatch_payload(exit_doc_type, scans_payload)

    def _force_admin_dispatch(self) -> None:
        if self.is_completed:
            return
        total_req = sum(int(st["qty_required"]) for st in self._line_states)
        total_done = sum(len(st["scanned_codes"]) for st in self._line_states)
        remaining = max(0, total_req - total_done)
        if remaining <= 0:
            return

        client_name = str(self.order_data.get("Client_Name") or tr("desks.dispatch_scan.client_walkin"))
        auth_dlg = _pkg().DispatchAdminForceModal(
            order_num=self._ord_num,
            client_name=client_name,
            remaining_units=remaining,
            total_units=total_req,
            data_manager=self.data_manager,
            parent=self,
        )
        if auth_dlg.exec() != QDialog.Accepted or not auth_dlg.approved:
            return

        scans_payload: List[Dict[str, Any]] = []
        forced_marker = tr("desks.dispatch_scan.force_forced_marker")
        for st in self._line_states:
            for code in st["scanned_codes"]:
                scans_payload.append(
                    {
                        "order_line_id": st["line_id"],
                        "product_id": st["product_id"],
                        "scanned_code": code,
                    }
                )
            missing = max(0, int(st["qty_required"]) - len(st["scanned_codes"]))
            for _ in range(missing):
                scans_payload.append(
                    {
                        "order_line_id": st["line_id"],
                        "product_id": st["product_id"],
                        "scanned_code": "FORCE_ADMIN_EXIT",
                    }
                )
                st["scanned_codes"].append(forced_marker)

        self._submit_dispatch_payload(
            exit_doc_type=auth_dlg.selected_doc_type,
            scans_payload=scans_payload,
            force_admin_exit=True,
            admin_user_id=auth_dlg.admin_user_id,
            admin_pin_or_pwd=auth_dlg.admin_secret,
            force_reason=auth_dlg.force_reason,
        )

    def _export_completed_pdf(self, exit_doc_type: str) -> None:
        exit_num = str(self.order_data.get("Exit_Bond_Number") or f"BS-{self.order_data.get('Order_ID', 0)}")
        export_exit_bon_to_pdf(
            self.data_manager,
            self.order_data,
            exit_info={
                "exit_bond_number": exit_num,
                "exit_doc_type": exit_doc_type,
                "gate_pass": "",
                "scanned_lines": self._line_states,
            },
            parent_widget=self,
        )
