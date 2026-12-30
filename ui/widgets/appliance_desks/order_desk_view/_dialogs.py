# -*- coding: utf-8 -*-
"""Modal dialogs for configuring order delivery details and delivery hour slots."""

from typing import Any, Dict, List, Optional

from PySide6.QtCore import QDate, QTime, Qt
from PySide6.QtWidgets import (
    QButtonGroup, QDateEdit, QDialog, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QRadioButton, QSpinBox, QVBoxLayout, QWidget,
)

from ..jijel_locations import JijelLocationPicker
from i18n import is_rtl, tr


class OrderDeliveryDetailsDialog(QDialog):
    """Modal dialog for configuring delivery payer, destination, and requested schedule."""

    def __init__(
        self,
        existing_details: Optional[Dict[str, Any]] = None,
        parent: Optional[QWidget] = None,
        client_address: str = "",
        existing_delivery_address: str = "",
        existing_delivery_phone: str = "",
        client_phone: str = "",
    ):
        super().__init__(parent)
        self._existing = dict(existing_details or {})
        self._client_address = str(client_address or "").strip()
        self._existing_delivery_address = str(
            self._existing.get("delivery_address") or existing_delivery_address or ""
        ).strip()
        self._existing_delivery_phone = str(
            self._existing.get("delivery_phone") or existing_delivery_phone or client_phone or ""
        ).strip()
        self.setObjectName("OrderDeliveryDetailsDialog")
        self.setModal(True)
        self.setMinimumWidth(460)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.order.delivery_dlg_title"))
        self.setStyleSheet("""
            QDialog#OrderDeliveryDetailsDialog {
                background-color: #FFFFFF;
            }
            QDialog#OrderDeliveryDetailsDialog QGroupBox {
                background-color: #F8FAFC;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
                margin-top: 10px;
                padding: 12px;
                font-weight: 700;
                color: #0F172A;
            }
            QDialog#OrderDeliveryDetailsDialog QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 6px;
            }
        """)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(12)

        # 1. Delivery Cost Payer
        grp_payer = QGroupBox(tr("desks.order.delivery_payer_group"))
        lay_payer = QHBoxLayout(grp_payer)
        lay_payer.setSpacing(16)
        self.rad_payer_client = QRadioButton(tr("desks.order.delivery_payer_client"))
        self.rad_payer_magasin = QRadioButton(tr("desks.order.delivery_payer_magasin"))
        if self._existing.get("delivery_cost_payer") == "MAGASIN":
            self.rad_payer_magasin.setChecked(True)
        else:
            self.rad_payer_client.setChecked(True)
        lay_payer.addWidget(self.rad_payer_client)
        lay_payer.addWidget(self.rad_payer_magasin)
        lay_payer.addStretch(1)
        lay.addWidget(grp_payer)

        # 2. Schedule (Date & Time OR On-Call)
        grp_sched = QGroupBox(tr("desks.order.delivery_sched_group"))
        lay_sched = QVBoxLayout(grp_sched)
        lay_sched.setSpacing(10)

        sched_opt_row = QHBoxLayout()
        sched_opt_row.setSpacing(10)
        self._sched_group = QButtonGroup(self)
        self._sched_group.setExclusive(True)

        self.rad_sched_datetime = QRadioButton(tr("desks.order.delivery_sched_datetime_chk"))
        self.rad_sched_datetime.setStyleSheet("font-weight: 600; color: #334155;")

        self.chk_on_call = QRadioButton(tr("desks.order.delivery_on_call_chk"))
        self.chk_on_call.setStyleSheet("font-weight: 700; color: #0F766E;")

        self.chk_on_store_call = QRadioButton(tr("desks.order.delivery_on_store_call_chk"))
        self.chk_on_store_call.setStyleSheet("font-weight: 700; color: #B45309;")

        self._sched_group.addButton(self.rad_sched_datetime)
        self._sched_group.addButton(self.chk_on_call)
        self._sched_group.addButton(self.chk_on_store_call)
        sched_opt_row.addWidget(self.rad_sched_datetime)
        sched_opt_row.addWidget(self.chk_on_call)
        sched_opt_row.addWidget(self.chk_on_store_call)
        sched_opt_row.addStretch(1)
        lay_sched.addLayout(sched_opt_row)

        dt_row = QHBoxLayout()
        dt_row.setSpacing(10)
        lbl_date = QLabel(tr("desks.order.delivery_lbl_date"))
        self.date_edit = QDateEdit(QDate.currentDate())
        self.date_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setMinimumWidth(135)
        self.date_edit.setMinimumHeight(34)

        lbl_time = QLabel(tr("desks.order.delivery_lbl_time"))
        self._selected_hour: int = QTime.currentTime().hour()
        self.btn_time_picker = QPushButton(f"{self._selected_hour:02d}:00")
        self.btn_time_picker.setObjectName("BtnDeliveryHourPicker")
        self.btn_time_picker.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.btn_time_picker.setCursor(Qt.PointingHandCursor)
        self.btn_time_picker.setMinimumWidth(100)
        self.btn_time_picker.setMinimumHeight(34)
        self.btn_time_picker.setStyleSheet("""
            QPushButton#BtnDeliveryHourPicker {
                background-color: #FFFFFF;
                color: #0F172A;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 13px;
                font-weight: 700;
            }
            QPushButton#BtnDeliveryHourPicker:hover:enabled {
                background-color: #F0FDFA;
                border-color: #007572;
                color: #007572;
            }
            QPushButton#BtnDeliveryHourPicker:disabled {
                background-color: #F1F5F9;
                color: #94A3B8;
                border-color: #E2E8F0;
            }
        """)
        self.btn_time_picker.clicked.connect(self._open_hour_picker)

        dt_row.addWidget(lbl_date)
        dt_row.addWidget(self.date_edit, 1)
        dt_row.addWidget(lbl_time)
        dt_row.addWidget(self.btn_time_picker, 1)
        lay_sched.addLayout(dt_row)

        if self._existing.get("delivery_requested_at"):
            try:
                raw_dt = str(self._existing["delivery_requested_at"]).strip()
                parts = raw_dt.split(" ")
                qd = QDate.fromString(parts[0], "yyyy-MM-dd")
                if qd.isValid():
                    self.date_edit.setDate(qd)
                if len(parts) > 1:
                    qt = QTime.fromString(parts[1][:5], "HH:mm")
                    if qt.isValid():
                        self._selected_hour = qt.hour()
                        self.btn_time_picker.setText(f"{self._selected_hour:02d}:00")
            except Exception:
                pass

        existing_sched = str(self._existing.get("delivery_schedule_type") or "DATETIME").upper()
        if existing_sched == "ON_CALL":
            self.chk_on_call.setChecked(True)
        elif existing_sched == "ON_STORE_CALL":
            self.chk_on_store_call.setChecked(True)
        else:
            self.rad_sched_datetime.setChecked(True)
        self._sync_sched_inputs()
        self._sched_group.buttonToggled.connect(lambda _b, _c: self._sync_sched_inputs())
        lay.addWidget(grp_sched)

        # 2b. Per-order Delivery Destination (separate from Clients.Address)
        grp_dest = QGroupBox(tr("desks.order.delivery_dest_group"))
        lay_dest = QVBoxLayout(grp_dest)
        lay_dest.setSpacing(6)
        dest_top = QHBoxLayout()
        self.location_picker = JijelLocationPicker(self)
        self.txt_delivery_addr = self.location_picker.line_edit
        self.txt_delivery_addr.setPlaceholderText(tr("desks.order.delivery_dest_ph"))
        if self._existing_delivery_address:
            self.location_picker.setText(self._existing_delivery_address)
        dest_top.addWidget(self.location_picker, 1)

        self.btn_same_client_addr = QPushButton(tr("desks.order.delivery_same_client_addr"))
        self.btn_same_client_addr.setCursor(Qt.PointingHandCursor)
        self.btn_same_client_addr.setMinimumHeight(32)
        self.btn_same_client_addr.setEnabled(bool(self._client_address))
        self.btn_same_client_addr.setToolTip(self._client_address or tr("desks.order.delivery_no_client_addr_tip"))
        self.btn_same_client_addr.setStyleSheet(
            "QPushButton { background: #FFFFFF; color: #0F766E; border: 1px solid #99F6E4; border-radius: 6px; padding: 4px 10px; font-size: 11px; font-weight: 700; }"
            "QPushButton:hover:enabled { background: #F0FDFA; }"
            "QPushButton:disabled { color: #94A3B8; border-color: #E2E8F0; }"
        )
        self.btn_same_client_addr.clicked.connect(lambda: self.location_picker.setText(self._client_address))
        dest_top.addWidget(self.btn_same_client_addr)
        lay_dest.addLayout(dest_top)
        lay.addWidget(grp_dest)

        # 2c. Auto-calculated Delivery Transport Fee (editable + quick pills)
        grp_fee = QGroupBox(tr("desks.order.delivery_fee_group"))
        lay_fee = QVBoxLayout(grp_fee)
        lay_fee.setSpacing(6)
        fee_top = QHBoxLayout()
        fee_top.setSpacing(8)
        self.spn_delivery_fee = QSpinBox()
        self.spn_delivery_fee.setRange(0, 20000)
        self.spn_delivery_fee.setSingleStep(100)
        self.spn_delivery_fee.setSuffix(" DA")
        self.spn_delivery_fee.setMinimumHeight(34)
        self.spn_delivery_fee.setMinimumWidth(130)
        self.spn_delivery_fee.setStyleSheet(
            "QSpinBox { font-size:13px; font-weight:800; color:#0F766E; background:#F0FDFA; "
            "border:1.5px solid #5EEAD4; border-radius:6px; padding:0 8px; }"
        )
        fee_top.addWidget(QLabel(tr("desks.order.delivery_fee_amount_lbl")))
        fee_top.addWidget(self.spn_delivery_fee)

        self.lbl_auto_zone_hint = QLabel("")
        self.lbl_auto_zone_hint.setStyleSheet("font-size:11px; color:#64748B; font-weight:600;")
        fee_top.addWidget(self.lbl_auto_zone_hint, 1)
        lay_fee.addLayout(fee_top)

        pills_row = QHBoxLayout()
        pills_row.setSpacing(5)
        for _amt in (0, 500, 700, 1000, 1500, 2000):
            _pb = QPushButton(f"{_amt}" if _amt > 0 else tr("desks.order.delivery_fee_free"))
            _pb.setCursor(Qt.PointingHandCursor)
            _pb.setFixedHeight(28)
            _pb.setStyleSheet(
                "QPushButton { background:#FFFFFF; color:#0F172A; border:1px solid #CBD5E1; "
                "border-radius:6px; padding:0 9px; font-size:11px; font-weight:700; }"
                "QPushButton:hover { background:#F0FDFA; border-color:#14B8A6; color:#0F766E; }"
            )
            _pb.clicked.connect(lambda _=False, v=_amt: self._set_manual_fee(v))
            pills_row.addWidget(_pb)
        pills_row.addStretch(1)
        lay_fee.addLayout(pills_row)
        lay.addWidget(grp_fee)

        self._manual_fee_override = False
        import re as _re
        existing_fee = int(self._existing.get("delivery_fee_da") or 0)
        if not existing_fee:
            _m = _re.search(r"\[TRANSPORT_FEE:(\d+)\]", str(self._existing.get("delivery_notes_text") or ""))
            if _m:
                existing_fee = int(_m.group(1))
        if existing_fee > 0:
            self.spn_delivery_fee.setValue(existing_fee)
            self._manual_fee_override = True
        else:
            self._auto_fill_delivery_fee()

        self.txt_delivery_addr.textChanged.connect(lambda _t: self._auto_fill_delivery_fee())
        self.rad_payer_client.toggled.connect(lambda _c: self._auto_fill_delivery_fee(force=True))

        # 2b. Mandatory Delivery Phone input
        phone_row = QHBoxLayout()
        phone_row.setSpacing(8)
        lbl_deliv_phone = QLabel(tr("desks.order.delivery_phone_lbl"))
        lbl_deliv_phone.setStyleSheet("font-weight: 700; color: #0F172A;")
        self.txt_phone = QLineEdit(self._existing_delivery_phone)
        self.txt_phone.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.txt_phone.setPlaceholderText("05XX XX XX XX")
        self.txt_phone.setMinimumHeight(34)
        phone_row.addWidget(lbl_deliv_phone)
        phone_row.addWidget(self.txt_phone, 1)
        lay.addLayout(phone_row)

        # 3. Optional delivery note
        self.txt_note = QLineEdit(str(self._existing.get("note") or ""))
        self.txt_note.setPlaceholderText(tr("desks.order.delivery_note_ph"))
        self.txt_note.setMinimumHeight(34)
        lay.addWidget(self.txt_note)

        # Actions
        btns = QHBoxLayout()
        btns.addStretch(1)
        btn_cancel = QPushButton(tr("desks.order.delivery_btn_cancel"))
        btn_cancel.setMinimumHeight(34)
        btn_cancel.clicked.connect(self.reject)

        btn_ok = QPushButton(tr("desks.order.delivery_btn_confirm"))
        btn_ok.setMinimumHeight(34)
        btn_ok.setStyleSheet(
            "QPushButton { background-color: #007572; color: #FFFFFF; border-radius: 6px; padding: 4px 16px; font-weight: 700; }"
            "QPushButton:hover { background-color: #0F766E; }"
        )
        btn_ok.clicked.connect(self._on_confirm_clicked)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_ok)
        lay.addLayout(btns)

    def _set_manual_fee(self, amount: int) -> None:
        self._manual_fee_override = True
        self.spn_delivery_fee.setValue(int(amount))
        self.lbl_auto_zone_hint.setText(tr("desks.order.delivery_fee_manual_hint"))

    def _auto_fill_delivery_fee(self, force: bool = False) -> None:
        if not hasattr(self, "spn_delivery_fee"):
            return
        if self.rad_payer_magasin.isChecked():
            self.spn_delivery_fee.setValue(0)
            self.lbl_auto_zone_hint.setText(tr("desks.order.delivery_fee_store_paid"))
            return
        if self._manual_fee_override and not force:
            return
        addr = self.location_picker.text().strip()
        if not addr:
            self.lbl_auto_zone_hint.setText(tr("desks.order.delivery_fee_choose_zone"))
            return
        try:
            from ui.widgets.appliance_desks.taher_route_optimizer import (
                classify_order_location,
                estimate_zone_rates,
            )
            corr, _ord, zone_lbl = classify_order_location({"Delivery_Address": addr})
            _drv_cost, client_fee = estimate_zone_rates(zone_lbl, corr, addr)
            if client_fee > 0:
                self._manual_fee_override = False
                self.spn_delivery_fee.setValue(int(client_fee))
                self.lbl_auto_zone_hint.setText(
                    tr("desks.order.delivery_fee_auto_hint", zone=zone_lbl, fee=int(client_fee))
                )
        except Exception:
            pass

    def _on_confirm_clicked(self) -> None:
        addr = self.location_picker.text().strip()
        phone = self.txt_phone.text().strip()
        digits = "".join(ch for ch in phone if ch.isdigit())
        missing = []
        if not addr:
            missing.append(tr("desks.order.delivery_missing_addr"))
        if len(digits) < 6:
            missing.append(tr("desks.order.delivery_missing_phone_min6"))
        if missing:
            QMessageBox.warning(
                self,
                tr("desks.order.delivery_required_title"),
                tr("desks.order.delivery_dlg_required_body", items="\n".join(missing)),
            )
            if not addr:
                self.location_picker.setFocus()
            else:
                self.txt_phone.setFocus()
            return
        self.accept()

    def _open_hour_picker(self) -> None:
        dlg = DeliveryHourPickerDialog(selected_hour=self._selected_hour, parent=self)
        if dlg.exec() == QDialog.Accepted:
            self._selected_hour = int(dlg.selected_hour)
            self.btn_time_picker.setText(f"{self._selected_hour:02d}:00")

    def _sync_sched_inputs(self) -> None:
        use_dt = self.rad_sched_datetime.isChecked()
        self.date_edit.setEnabled(use_dt)
        self.btn_time_picker.setEnabled(use_dt)


    def get_details(self) -> Dict[str, Any]:
        payer = "MAGASIN" if self.rad_payer_magasin.isChecked() else "CLIENT"
        payer_lbl = (
            tr("desks.order.delivery_payer_magasin")
            if payer == "MAGASIN"
            else tr("desks.order.delivery_payer_client")
        )
        note_txt = self.txt_note.text().strip()
        if self.chk_on_call.isChecked():
            sched_type = "ON_CALL"
            req_at = None
            req_disp = tr("desks.order.delivery_on_call_short")
        elif self.chk_on_store_call.isChecked():
            sched_type = "ON_STORE_CALL"
            req_at = None
            req_disp = tr("desks.order.delivery_on_store_call_short")
        else:
            sched_type = "DATETIME"
            d_str = self.date_edit.date().toString("yyyy-MM-dd")
            t_str = f"{self._selected_hour:02d}:00"
            req_at = f"{d_str} {t_str}:00"
            req_disp = f"{d_str} {t_str}"

        import re as _re
        clean_note_txt = _re.sub(r"\s*\[TRANSPORT_FEE:\d+\]", "", note_txt).strip()
        fee_da = 0 if payer == "MAGASIN" else int(self.spn_delivery_fee.value())
        notes_parts = [tr("desks.order.btn_with_delivery"), payer_lbl, req_disp]
        if clean_note_txt:
            notes_parts.append(clean_note_txt)
        if fee_da > 0:
            notes_parts.append(f"[TRANSPORT_FEE:{fee_da}]")

        return {
            "delivery_mode": "WITH_DELIVERY",
            "delivery_cost_payer": payer,
            "delivery_schedule_type": sched_type,
            "delivery_requested_at": req_at,
            "delivery_requested_display": req_disp,
            "delivery_address": self.location_picker.text().strip(),
            "delivery_phone": self.txt_phone.text().strip(),
            "delivery_fee_da": fee_da,
            "note": clean_note_txt,
            "delivery_notes_text": " | ".join(notes_parts),
        }


class DeliveryHourPickerDialog(QDialog):
    """Modal dialog displaying day chips + calendar date + clean hour buttons (07:00..21:00)."""

    def __init__(
        self,
        selected_hour: int = 10,
        parent: Optional[QWidget] = None,
        selected_date: Optional[QDate] = None,
        show_date: bool = True,
    ):
        super().__init__(parent)
        self.selected_hour = max(7, min(21, int(selected_hour)))
        self.selected_date: QDate = selected_date if isinstance(selected_date, QDate) and selected_date.isValid() else QDate.currentDate()
        self._show_date = bool(show_date)
        self.setObjectName("DeliveryHourPickerDialog")
        self.setModal(True)
        self.setWindowTitle(tr("desks.order.delivery_hour_dlg_title"))
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.setStyleSheet("QDialog#DeliveryHourPickerDialog { background-color: #FFFFFF; }")

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        if self._show_date:
            ar = is_rtl()
            day_row = QHBoxLayout()
            day_row.setSpacing(6)
            self._day_btns: List[tuple[int, QPushButton]] = []
            for offset, lbl in (
                (0, "اليوم" if ar else "Aujourd'hui"),
                (1, "غدوة" if ar else "Demain"),
                (2, "بعد غد" if ar else "Après-demain"),
            ):
                dbtn = QPushButton(lbl)
                dbtn.setCheckable(True)
                dbtn.setCursor(Qt.PointingHandCursor)
                dbtn.setFixedHeight(32)
                dbtn.setStyleSheet(
                    "QPushButton { background:#F8FAFC; color:#334155; border:1.5px solid #CBD5E1; "
                    "border-radius:8px; padding:0 10px; font-size:12px; font-weight:700; }"
                    "QPushButton:hover:!checked { background:#F0FDFA; border-color:#007572; color:#007572; }"
                    "QPushButton:checked { background:#007572; color:#FFFFFF; border-color:#007572; }"
                )
                dbtn.clicked.connect(lambda _=False, off=offset: self._pick_day_offset(off))
                self._day_btns.append((offset, dbtn))
                day_row.addWidget(dbtn, 1)

            self.date_edit = QDateEdit(self.selected_date)
            self.date_edit.setCalendarPopup(True)
            self.date_edit.setDisplayFormat("yyyy-MM-dd")
            self.date_edit.setFixedHeight(32)
            self.date_edit.setMinimumWidth(116)
            self.date_edit.setStyleSheet(
                "QDateEdit { background:#FFFFFF; color:#0F172A; border:1.5px solid #94A3B8; "
                "border-radius:8px; padding:0 8px; font-size:12.5px; font-weight:700; }"
                "QDateEdit:focus { border-color:#007572; }"
            )
            self.date_edit.dateChanged.connect(self._on_date_edit_changed)
            day_row.addWidget(self.date_edit)
            root.addLayout(day_row)
            self._sync_day_buttons()

        grid = QGridLayout()
        grid.setSpacing(10)
        self.hour_buttons: Dict[int, QPushButton] = {}
        hours = list(range(7, 22))
        for idx, h in enumerate(hours):
            btn = QPushButton(f"{h:02d}:00")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedSize(82, 48)
            is_sel = (h == self.selected_hour)
            if is_sel:
                btn.setStyleSheet(
                    "QPushButton { background-color: #007572; color: #FFFFFF; border: 2px solid #007572; "
                    "border-radius: 10px; font-size: 15px; font-weight: 800; }"
                    "QPushButton:hover { background-color: #0F766E; }"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton { background-color: #F8FAFC; color: #0F172A; border: 1.5px solid #CBD5E1; "
                    "border-radius: 10px; font-size: 15px; font-weight: 700; }"
                    "QPushButton:hover { background-color: #F0FDFA; border-color: #007572; color: #007572; }"
                )
            btn.clicked.connect(lambda _chk=False, hr=h: self._pick_hour(hr))
            self.hour_buttons[h] = btn
            grid.addWidget(btn, idx // 5, idx % 5)
        root.addLayout(grid)

    def _pick_day_offset(self, offset: int) -> None:
        d = QDate.currentDate().addDays(int(offset))
        self.selected_date = d
        if hasattr(self, "date_edit"):
            self.date_edit.blockSignals(True)
            self.date_edit.setDate(d)
            self.date_edit.blockSignals(False)
        self._sync_day_buttons()

    def _on_date_edit_changed(self, d: QDate) -> None:
        self.selected_date = d
        self._sync_day_buttons()

    def _sync_day_buttons(self) -> None:
        today = QDate.currentDate()
        for off, b in getattr(self, "_day_btns", []):
            b.setChecked(self.selected_date == today.addDays(off))

    def selected_datetime_str(self) -> str:
        return f"{self.selected_date.toString('yyyy-MM-dd')} {int(self.selected_hour):02d}:00:00"

    def _pick_hour(self, hour: int) -> None:
        self.selected_hour = int(hour)
        if hasattr(self, "date_edit"):
            self.selected_date = self.date_edit.date()
        self.accept()
