# -*- coding: utf-8 -*-
"""Unified 3-mode delivery action dialog: Modifier / Reporter / Délivré."""

from typing import Any, Dict, List, Optional

from PySide6.QtCore import QDate, QTime, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from i18n import is_rtl, tr
from ui.widgets.appliance_desks._theme import (
    BORDER_SUBTLE,
    BRAND_TEAL,
    BRAND_TEAL_TINT,
    CARD_BG,
    INPUT_QSS,
    PRIMARY_CTA_QSS,
    SLATE_OUTLINE_QSS,
    TEXT_MUTED,
    TEXT_PRIMARY,
)
from ui.widgets.appliance_desks.jijel_locations import JijelLocationPicker

_MODE_BTN_QSS = f"""
    QPushButton {{
        background: #F8FAFC;
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_SUBTLE};
        border-radius: 7px;
        padding: 7px 14px;
        font-size: 12px;
        font-weight: 700;
    }}
    QPushButton:hover {{
        background: #F1F5F9;
    }}
    QPushButton:checked {{
        background: {BRAND_TEAL};
        color: #FFFFFF;
        border-color: {BRAND_TEAL};
    }}
"""


class RescheduleDeliveryDialog(QDialog):
    """Unified modal dialog to Modify delivery info, Reschedule (Reporter), or mark Delivered (Délivré)."""

    MODE_MODIFY = "modify"
    MODE_RESCHEDULE = "reschedule"
    MODE_DELIVERED = "delivered"

    def __init__(
        self,
        order: Dict[str, Any],
        *,
        is_completed: bool = False,
        transporters_cache: Optional[List[Dict[str, Any]]] = None,
        initial_mode: str = MODE_MODIFY,
        show_mode_tabs: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("RescheduleDeliveryDialog")
        self.order = order or {}
        self.is_completed = bool(is_completed)
        self.transporters_cache = list(transporters_cache or [])
        self._show_mode_tabs = bool(show_mode_tabs)
        self.result_payload: Optional[Dict[str, Any]] = None

        ord_num = str(self.order.get("Order_Number") or f"#{self.order.get('Order_ID', '')}")
        title_key = (
            "desks.dispatch.delivered_dialog_title"
            if initial_mode == self.MODE_DELIVERED and not self._show_mode_tabs
            else "desks.dispatch.modify_dialog_title"
        )
        self.setWindowTitle(tr(title_key, order_num=ord_num))
        self.setMinimumWidth(500)
        self.setModal(True)
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
        )
        self.setStyleSheet(
            f"QDialog#RescheduleDeliveryDialog {{ background-color: {CARD_BG}; }}"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        # Header card
        hdr = QFrame()
        hdr.setStyleSheet(
            f"QFrame {{ background: {BRAND_TEAL_TINT}; border: 1px solid #A7DFD9; border-radius: 8px; }}"
        )
        hdr_lay = QVBoxLayout(hdr)
        hdr_lay.setContentsMargins(14, 10, 14, 10)
        hdr_lay.setSpacing(2)

        lbl_title = QLabel(tr("desks.dispatch.modify_dialog_header", order_num=ord_num))
        lbl_title.setFont(QFont("Segoe UI", 12, QFont.Bold))
        lbl_title.setStyleSheet(f"color: {BRAND_TEAL}; border: none; background: transparent;")
        hdr_lay.addWidget(lbl_title)

        client_name = str(self.order.get("Client_Name") or "")
        client_phone = str(self.order.get("Client_Phone") or "")
        sub_txt = f"{client_name} ({client_phone})" if client_phone else client_name
        lbl_sub = QLabel(sub_txt)
        lbl_sub.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 11px; border: none; background: transparent;")
        hdr_lay.addWidget(lbl_sub)
        root.addWidget(hdr)

        # Segmented mode switcher: Modifier | Reporter (Délivré is its own standalone button)
        self.mode_widget = QWidget()
        mode_row = QHBoxLayout(self.mode_widget)
        mode_row.setContentsMargins(0, 0, 0, 0)
        mode_row.setSpacing(8)
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)

        self.btn_mode_modify = QPushButton(tr("desks.dispatch.mode_modify"))
        self.btn_mode_modify.setObjectName("ModeModifyBtn")
        self.btn_mode_modify.setCheckable(True)
        self.btn_mode_modify.setCursor(Qt.PointingHandCursor)
        self.btn_mode_modify.setStyleSheet(_MODE_BTN_QSS)

        self.btn_mode_reschedule = QPushButton(tr("desks.dispatch.mode_reschedule"))
        self.btn_mode_reschedule.setObjectName("ModeRescheduleBtn")
        self.btn_mode_reschedule.setCheckable(True)
        self.btn_mode_reschedule.setCursor(Qt.PointingHandCursor)
        self.btn_mode_reschedule.setStyleSheet(_MODE_BTN_QSS)

        self.btn_mode_delivered = QPushButton(tr("desks.dispatch.mode_delivered"))
        self.btn_mode_delivered.setObjectName("ModeDeliveredBtn")
        self.btn_mode_delivered.setCheckable(True)
        self.btn_mode_delivered.setCursor(Qt.PointingHandCursor)
        self.btn_mode_delivered.setStyleSheet(_MODE_BTN_QSS)
        self.btn_mode_delivered.setVisible(False)

        self.mode_group.addButton(self.btn_mode_modify)
        self.mode_group.addButton(self.btn_mode_reschedule)
        self.mode_group.addButton(self.btn_mode_delivered)
        mode_row.addWidget(self.btn_mode_modify, 1)
        mode_row.addWidget(self.btn_mode_reschedule, 1)
        self.mode_widget.setVisible(self._show_mode_tabs)
        root.addWidget(self.mode_widget)

        # Form container
        self.form = QFormLayout()
        self.form.setSpacing(10)
        self.form.setLabelAlignment(Qt.AlignLeading | Qt.AlignVCenter)

        # --- Reason (Reporter only) ---
        self.lbl_reason = QLabel(tr("desks.dispatch.reschedule_reason_label"))
        self.cmb_reason = QComboBox()
        self.cmb_reason.setObjectName("RescheduleReasonCombo")
        self.cmb_reason.setMinimumHeight(34)
        self.cmb_reason.setStyleSheet(INPUT_QSS)
        for key in (
            "desks.dispatch.reschedule_reason_unreachable",
            "desks.dispatch.reschedule_reason_absent",
            "desks.dispatch.reschedule_reason_temp_refusal",
            "desks.dispatch.reschedule_reason_other",
        ):
            self.cmb_reason.addItem(tr(key))
        self.form.addRow(self.lbl_reason, self.cmb_reason)

        # --- Quick date buttons (Reporter only) ---
        self.quick_widget = QWidget()
        quick_lay = QHBoxLayout(self.quick_widget)
        quick_lay.setContentsMargins(0, 0, 0, 0)
        quick_lay.setSpacing(8)
        self.btn_tomorrow = QPushButton(tr("desks.dispatch.reschedule_tomorrow"))
        self.btn_tomorrow.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_tomorrow.setCursor(Qt.PointingHandCursor)
        self.btn_tomorrow.clicked.connect(lambda: self.date_edit.setDate(QDate.currentDate().addDays(1)))
        self.btn_day_after = QPushButton(tr("desks.dispatch.reschedule_day_after"))
        self.btn_day_after.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_day_after.setCursor(Qt.PointingHandCursor)
        self.btn_day_after.clicked.connect(lambda: self.date_edit.setDate(QDate.currentDate().addDays(2)))
        quick_lay.addWidget(self.btn_tomorrow)
        quick_lay.addWidget(self.btn_day_after)
        quick_lay.addStretch()
        self.form.addRow("", self.quick_widget)

        # --- Date & Time row (Reporter & Délivré) ---
        self.lbl_datetime = QLabel(tr("desks.dispatch.reschedule_datetime_label"))
        self.dt_widget = QWidget()
        dt_lay = QHBoxLayout(self.dt_widget)
        dt_lay.setContentsMargins(0, 0, 0, 0)
        dt_lay.setSpacing(8)
        self.date_edit = QDateEdit()
        self.date_edit.setObjectName("RescheduleDateEdit")
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setDate(QDate.currentDate().addDays(2))
        self.date_edit.setMinimumHeight(34)
        self.date_edit.setStyleSheet(INPUT_QSS)

        self.time_edit = QTimeEdit()
        self.time_edit.setObjectName("RescheduleTimeEdit")
        self.time_edit.setDisplayFormat("HH:mm")
        self.time_edit.setTime(QTime(10, 0))
        self.time_edit.setMinimumHeight(34)
        self.time_edit.setStyleSheet(INPUT_QSS)
        self.time_edit.setVisible(False)

        self.btn_time_picker = QPushButton("10:00")
        self.btn_time_picker.setObjectName("RescheduleHourPickerBtn")
        self.btn_time_picker.setCursor(Qt.PointingHandCursor)
        self.btn_time_picker.setMinimumHeight(34)
        self.btn_time_picker.setStyleSheet(
            "QPushButton#RescheduleHourPickerBtn { background:#FFFFFF; color:#0F172A; "
            "border:1.5px solid #CBD5E1; border-radius:6px; font-size:13.5px; font-weight:800; padding:0 12px; }"
            "QPushButton#RescheduleHourPickerBtn:hover { background:#F0FDFA; border-color:#007572; color:#007572; }"
        )
        self.btn_time_picker.clicked.connect(self._open_hour_picker)

        dt_lay.addWidget(self.date_edit, 2)
        dt_lay.addWidget(self.btn_time_picker, 1)
        self.form.addRow(self.lbl_datetime, self.dt_widget)

        # --- Transporter (Modifier & Reporter) ---
        self.lbl_transporter = QLabel(tr("desks.dispatch.reschedule_transporter_label"))
        self.cmb_transporter = QComboBox()
        self.cmb_transporter.setObjectName("RescheduleTransporterCombo")
        self.cmb_transporter.setMinimumHeight(34)
        self.cmb_transporter.setStyleSheet(INPUT_QSS)
        curr_t_name = str(self.order.get("Transporter_Name") or "").strip()
        keep_lbl = (
            tr("desks.dispatch.reschedule_keep_transporter_named", name=curr_t_name)
            if curr_t_name
            else tr("desks.dispatch.reschedule_keep_transporter")
        )
        self.cmb_transporter.addItem(keep_lbl, {"__keep__": True})
        self.cmb_transporter.addItem(tr("desks.dispatch.reschedule_clear_transporter"), None)
        for tr_row in self.transporters_cache:
            name = str(tr_row.get("Full_Name") or "").strip()
            phone = str(tr_row.get("Phone") or "").strip()
            disp = f"{name} — {phone}" if phone else name
            self.cmb_transporter.addItem(disp, tr_row)
        self.form.addRow(self.lbl_transporter, self.cmb_transporter)

        # --- Address picker (Modifier & Reporter) ---
        self.lbl_address = QLabel(tr("desks.dispatch.reschedule_address_label"))
        self.txt_address = JijelLocationPicker(self, commune_only=False)
        self.txt_address.setObjectName("RescheduleAddressPicker")
        self.txt_address.cbo_commune.setMinimumHeight(34)
        self.txt_address.cbo_commune.setStyleSheet(INPUT_QSS)
        self.txt_address.cbo_quartier.setMinimumHeight(34)
        self.txt_address.cbo_quartier.setStyleSheet(INPUT_QSS)
        self.txt_address.line_edit.setMinimumHeight(34)
        self.txt_address.line_edit.setStyleSheet(INPUT_QSS)
        self.txt_address.setPlaceholderText(tr("desks.dispatch.reschedule_address_ph"))
        self.txt_address.setText(str(self.order.get("Delivery_Address") or "").strip())
        self.form.addRow(self.lbl_address, self.txt_address)

        # --- Phone (Modifier & Reporter) ---
        self.lbl_phone = QLabel(tr("desks.dispatch.reschedule_phone_label"))
        self.txt_phone = QLineEdit()
        self.txt_phone.setObjectName("ReschedulePhoneInput")
        curr_phone = str(
            self.order.get("Delivery_Phone") or self.order.get("Client_Phone") or ""
        ).strip()
        self.txt_phone.setText(curr_phone)
        self.txt_phone.setPlaceholderText(tr("desks.dispatch.reschedule_phone_ph"))
        self.txt_phone.setMinimumHeight(34)
        self.txt_phone.setStyleSheet(INPUT_QSS)
        self.form.addRow(self.lbl_phone, self.txt_phone)

        # --- Cost payer (Modifier & Reporter) ---
        self.lbl_payer = QLabel(tr("desks.dispatch.reschedule_payer_label"))
        self.cmb_payer = QComboBox()
        self.cmb_payer.setObjectName("ReschedulePayerCombo")
        self.cmb_payer.setMinimumHeight(34)
        self.cmb_payer.setStyleSheet(INPUT_QSS)
        self.cmb_payer.addItem(tr("desks.order.delivery_payer_client"), "CLIENT")
        self.cmb_payer.addItem(tr("desks.order.delivery_payer_magasin"), "MAGASIN")
        curr_payer = str(self.order.get("Delivery_Cost_Payer") or "CLIENT").strip().upper()
        self.cmb_payer.setCurrentIndex(1 if curr_payer == "MAGASIN" else 0)
        self.form.addRow(self.lbl_payer, self.cmb_payer)

        # --- Notes (all modes) ---
        self.lbl_notes = QLabel(tr("desks.dispatch.reschedule_notes_label"))
        self.txt_notes = QLineEdit()
        self.txt_notes.setObjectName("RescheduleNotesInput")
        self.txt_notes.setPlaceholderText(tr("desks.dispatch.reschedule_notes_ph"))
        self.txt_notes.setMinimumHeight(34)
        self.txt_notes.setStyleSheet(INPUT_QSS)
        self.form.addRow(self.lbl_notes, self.txt_notes)

        root.addLayout(self.form)

        # --- Urgent priority checkbox (Modifier & Reporter) ---
        self.chk_urgent = QCheckBox(tr("desks.dispatch.chk_urgent_now"))
        self.chk_urgent.setObjectName("ChkDeliveryUrgent")
        self.chk_urgent.setChecked("[URGENT]" in str(self.order.get("Delivery_Notes") or ""))
        self.chk_urgent.setCursor(Qt.PointingHandCursor)
        self.chk_urgent.setStyleSheet(
            "QCheckBox#ChkDeliveryUrgent { background:#FEF2F2; color:#DC2626; "
            "border:1px solid #FCA5A5; border-radius:7px; padding:6px 12px; font-size:12.5px; font-weight:800; }"
            "QCheckBox#ChkDeliveryUrgent:checked { background:#DC2626; color:#FFFFFF; border-color:#B91C1C; }"
        )
        self.chk_urgent.toggled.connect(self._on_urgent_toggled)
        root.addWidget(self.chk_urgent)

        # --- Return stock checkbox (Reporter only, when completed) ---
        self.chk_return_stock = QCheckBox(tr("desks.dispatch.reschedule_return_stock"))
        self.chk_return_stock.setObjectName("RescheduleReturnStockChk")
        self.chk_return_stock.setChecked(self.is_completed)
        self.chk_return_stock.setEnabled(self.is_completed)
        self.chk_return_stock.setStyleSheet(f"color: {TEXT_PRIMARY}; font-weight: 600;")
        root.addWidget(self.chk_return_stock)

        self.lbl_return_hint = QLabel(tr("desks.dispatch.reschedule_return_stock_hint"))
        self.lbl_return_hint.setWordWrap(True)
        self.lbl_return_hint.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px;")
        root.addWidget(self.lbl_return_hint)

        # --- Delivered hint (Délivré only) ---
        self.lbl_delivered_hint = QLabel(tr("desks.dispatch.delivered_manual_hint"))
        self.lbl_delivered_hint.setWordWrap(True)
        self.lbl_delivered_hint.setStyleSheet(
            "color: #047857; background: #ECFDF5; border: 1px solid #A7F3D0; "
            "border-radius: 6px; padding: 8px 10px; font-size: 11px;"
        )
        root.addWidget(self.lbl_delivered_hint)

        # Separator
        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet(f"color: {BORDER_SUBTLE};")
        root.addWidget(sep)

        # Footer buttons
        btn_lay = QHBoxLayout()
        btn_lay.setSpacing(10)
        btn_lay.addStretch()

        self.btn_cancel = QPushButton(tr("common.cancel"))
        self.btn_cancel.setMinimumHeight(36)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_confirm = QPushButton(tr("desks.dispatch.modify_confirm"))
        self.btn_confirm.setObjectName("BtnConfirmReschedule")
        self.btn_confirm.setMinimumHeight(36)
        self.btn_confirm.setCursor(Qt.PointingHandCursor)
        self.btn_confirm.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_confirm.clicked.connect(self._on_confirm)

        btn_lay.addWidget(self.btn_cancel)
        btn_lay.addWidget(self.btn_confirm)
        root.addLayout(btn_lay)

        # Connect mode buttons
        self.btn_mode_modify.toggled.connect(self._apply_mode_ui)
        self.btn_mode_reschedule.toggled.connect(self._apply_mode_ui)
        self.btn_mode_delivered.toggled.connect(self._apply_mode_ui)

        if initial_mode == self.MODE_RESCHEDULE:
            self.btn_mode_reschedule.setChecked(True)
        elif initial_mode == self.MODE_DELIVERED:
            self.btn_mode_delivered.setChecked(True)
        else:
            self.btn_mode_modify.setChecked(True)
        self._apply_mode_ui()

    def _open_hour_picker(self) -> None:
        from ui.widgets.appliance_desks.order_desk_view import DeliveryHourPickerDialog
        cur_h = self.time_edit.time().hour()
        dlg = DeliveryHourPickerDialog(selected_hour=cur_h, parent=self)
        if dlg.exec() == QDialog.Accepted:
            h = int(dlg.selected_hour)
            self.time_edit.setTime(QTime(h, 0))
            self.btn_time_picker.setText(f"{h:02d}:00")

    def _on_urgent_toggled(self, checked: bool) -> None:
        if checked:
            now_t = QTime.currentTime()
            self.date_edit.setDate(QDate.currentDate())
            self.time_edit.setTime(now_t)
            if hasattr(self, "btn_time_picker"):
                self.btn_time_picker.setText(tr("desks.dispatch.time_now"))
            if hasattr(self, "btn_mode_modify") and self.btn_mode_reschedule.isChecked():
                self.btn_mode_modify.setChecked(True)
        self.dt_widget.setEnabled(not checked)
        if hasattr(self, "quick_widget"):
            self.quick_widget.setEnabled(not checked)

    def current_mode(self) -> str:
        if self.btn_mode_reschedule.isChecked():
            return self.MODE_RESCHEDULE
        if self.btn_mode_delivered.isChecked():
            return self.MODE_DELIVERED
        return self.MODE_MODIFY

    def _apply_mode_ui(self) -> None:
        mode = self.current_mode()
        is_mod = mode == self.MODE_MODIFY
        is_res = mode == self.MODE_RESCHEDULE
        is_del = mode == self.MODE_DELIVERED

        for w in (self.lbl_reason, self.cmb_reason, self.quick_widget):
            w.setVisible(is_res)

        for w in (self.lbl_datetime, self.dt_widget):
            w.setVisible(is_res or is_del)

        for w in (
            self.lbl_transporter,
            self.cmb_transporter,
            self.lbl_address,
            self.txt_address,
            self.lbl_phone,
            self.txt_phone,
            self.lbl_payer,
            self.cmb_payer,
        ):
            w.setVisible(is_mod or is_res)

        self.chk_return_stock.setVisible(is_res)
        if hasattr(self, "chk_urgent"):
            self.chk_urgent.setVisible(is_mod or is_res)
        self.lbl_return_hint.setVisible(is_res and self.is_completed)
        self.lbl_delivered_hint.setVisible(is_del)

        if is_del:
            self.lbl_datetime.setText(tr("desks.dispatch.delivered_datetime_label"))
            now_t = QTime.currentTime()
            self.date_edit.setDate(QDate.currentDate())
            self.time_edit.setTime(now_t)
            if hasattr(self, "btn_time_picker"):
                self.btn_time_picker.setText(now_t.toString("HH:mm"))
            self.txt_notes.setPlaceholderText(tr("desks.dispatch.delivered_notes_ph"))
            self.btn_confirm.setText(tr("desks.dispatch.delivered_confirm"))
        elif is_res:
            if hasattr(self, "chk_urgent") and self.chk_urgent.isChecked():
                self.chk_urgent.setChecked(False)
            self.lbl_datetime.setText(tr("desks.dispatch.reschedule_datetime_label"))
            self.date_edit.setDate(QDate.currentDate().addDays(2))
            self.time_edit.setTime(QTime(10, 0))
            if hasattr(self, "btn_time_picker"):
                self.btn_time_picker.setText("10:00")
            self.txt_notes.setPlaceholderText(tr("desks.dispatch.reschedule_notes_ph"))
            self.btn_confirm.setText(tr("desks.dispatch.reschedule_confirm"))
        else:
            self.txt_notes.setPlaceholderText(tr("desks.dispatch.modify_notes_ph"))
            self.btn_confirm.setText(tr("desks.dispatch.modify_confirm"))

        self.adjustSize()

    def _on_confirm(self) -> None:
        mode = self.current_mode()
        dt_str = (
            f"{self.date_edit.date().toString('yyyy-MM-dd')} "
            f"{self.time_edit.time().toString('HH:mm')}:00"
        )
        sel_tr = self.cmb_transporter.currentData()
        keep_tr = isinstance(sel_tr, dict) and bool(sel_tr.get("__keep__"))
        t_id = None
        t_name = None
        t_phone = None
        if not keep_tr and isinstance(sel_tr, dict):
            t_id = sel_tr.get("Transporter_ID")
            t_name = str(sel_tr.get("Full_Name") or "").strip() or None
            t_phone = str(sel_tr.get("Phone") or "").strip() or None

        self.result_payload = {
            "mode": mode,
            "new_datetime": dt_str,
            "delivered_at": dt_str,
            "reason": self.cmb_reason.currentText().strip(),
            "notes": self.txt_notes.text().strip(),
            "return_stock_now": bool(
                mode == self.MODE_RESCHEDULE and self.chk_return_stock.isChecked() and self.is_completed
            ),
            "keep_transporter": keep_tr,
            "transporter_id": t_id,
            "transporter_name": t_name,
            "transporter_phone": t_phone,
            "delivery_address": self.txt_address.text().strip(),
            "delivery_phone": self.txt_phone.text().strip(),
            "delivery_cost_payer": self.cmb_payer.currentData(),
            "is_urgent": bool(self.chk_urgent.isChecked()) if hasattr(self, "chk_urgent") else None,
        }
        self.accept()
