# -*- coding: utf-8 -*-
"""
Unified 'Modifier la livraison' Dialog (`🚚 تعديل التوصيل`).

Auto-fills EVERY existing detail from the order AND from the registered `Clients` row
(phone, address, city) so staff NEVER retype from scratch.
Updates `Sales_Orders_Theoretical` (and active `Delivery_Exit_Bonds` transporter if assigned).
"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QDate, QDateTime, QTime, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from i18n import is_rtl
from ui.formatting import format_money_ltr

logger = logging.getLogger(__name__)

_ZONE_CHIPS = [
    ("تاسوست", 800),
    ("شرق جيجل", 1100),
    ("وسط/غرب جيجل", 1200),
    ("العوانة", 1600),
]


class BonDeliveryEditDialog(QDialog):
    """Single clean dialog to view/edit all delivery details for a Bon (with client auto-fill)."""

    def __init__(
        self,
        data_manager: Any,
        order_data: Dict[str, Any],
        total_paid: float = 0.0,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.data_manager = data_manager
        self.db = getattr(data_manager, "db", None)
        self.order_data = dict(order_data or {})
        self.order_id = int(self.order_data.get("Order_ID") or 0)
        self.total_paid = float(total_paid or 0.0)
        self.has_changes = False
        self._transporters: List[Dict[str, Any]] = []
        self._client_info: Dict[str, Any] = {}

        self.setObjectName("BonDeliveryEditDialog")
        ord_num = str(self.order_data.get("Order_Number") or f"#{self.order_id}")
        self.setWindowTitle(
            f"🚚 تعديل التوصيل — {ord_num}" if is_rtl() else f"🚚 Modifier la livraison — {ord_num}"
        )
        self.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        self.resize(600, 560)
        self.setMinimumSize(540, 510)
        self.setStyleSheet(
            "QDialog#BonDeliveryEditDialog { background:#F8FAFC; }"
            "QLabel { color:#0F172A; font-size:12px; }"
            "QLineEdit, QComboBox, QSpinBox, QDateEdit, QTimeEdit { "
            "background:#FFFFFF; border:1.5px solid #CBD5E1; border-radius:7px; "
            "padding:0 10px; min-height:34px; font-size:12.5px; color:#0F172A; }"
            "QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDateEdit:focus, QTimeEdit:focus { border-color:#0F766E; }"
        )

        self._load_client_and_transporters()
        self._build_ui()
        self._populate_initial_values()

    def _load_client_and_transporters(self) -> None:
        if not self.db:
            return
        cid = int(self.order_data.get("Client_ID") or 0)
        try:
            with self.db.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                try:
                    if cid > 0:
                        cur.execute(
                            "SELECT Client_ID, Client_Name, Phone, Phone_2, Address, City "
                            "FROM Clients WHERE Client_ID = %s LIMIT 1",
                            (cid,),
                        )
                        self._client_info = cur.fetchone() or {}
                    cur.execute(
                        "SELECT Transporter_ID, Full_Name, Phone, COALESCE(Is_Warehouse_Approved, 0) AS Approved "
                        "FROM Transporters WHERE COALESCE(Is_Active, 1) = 1 AND Deleted_At IS NULL "
                        "ORDER BY Full_Name ASC"
                    )
                    self._transporters = cur.fetchall() or []
                finally:
                    cur.close()
        except Exception as exc:
            logger.warning("BonDeliveryEditDialog load error: %s", exc)

    def _build_ui(self) -> None:
        ar = is_rtl()
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Live payment & type summary banner
        tot_ttc = float(self.order_data.get("Total_Amount_TTC") or 0.0)
        rem = max(0.0, round(tot_ttc - self.total_paid, 2))
        b_type = str(self.order_data.get("Bond_Type") or "BON_C").upper()
        b_lbl = {"BON_C": "PC", "BON_LIVRAISON": "PL", "BON_CREDIT": "CR", "BON_VERSEMENT": "V"}.get(b_type, b_type)
        if b_type == "BON_C" and str(self.order_data.get("Delivery_Mode") or "").upper() == "WITH_DELIVERY":
            b_lbl = "PC+L"

        banner = QFrame()
        banner.setStyleSheet(
            "QFrame { background:#EFF6FF; border:1.5px solid #93C5FD; border-radius:9px; }"
            "QLabel { border:none; background:transparent; }"
        )
        bl = QHBoxLayout(banner)
        bl.setContentsMargins(12, 8, 12, 8)
        bl.setSpacing(12)
        c_name = str(self._client_info.get("Client_Name") or self.order_data.get("Client_Name") or "زبون عابر")
        lbl_b = QLabel(
            f"<b>البون:</b> {b_lbl} &nbsp;|&nbsp; <b>الزبون:</b> {c_name} &nbsp;|&nbsp; "
            f"<b>المدفوع:</b> <span style='color:#047857'>{format_money_ltr(self.total_paid, currency='DA')}</span> &nbsp;|&nbsp; "
            f"<b>الباقي:</b> <span style='color:{'#B45309' if rem > 0.01 else '#047857'}'>{format_money_ltr(rem, currency='DA')}</span>"
        )
        lbl_b.setWordWrap(True)
        bl.addWidget(lbl_b, 1)
        root.addWidget(banner)

        # Delivery toggle + Urgent
        mode_row = QHBoxLayout()
        mode_row.setSpacing(14)
        self.chk_delivery = QCheckBox("🚚 مع التوصيل (Avec livraison)" if ar else "🚚 Avec livraison")
        self.chk_delivery.setStyleSheet("font-size:13px; font-weight:800; color:#0F766E;")
        self.chk_delivery.toggled.connect(self._sync_enabled)
        mode_row.addWidget(self.chk_delivery)

        self.chk_urgent = QCheckBox("🚨 مستعجل (Urgent)" if ar else "🚨 Urgent")
        self.chk_urgent.setStyleSheet("font-size:12.5px; font-weight:800; color:#B91C1C;")
        mode_row.addWidget(self.chk_urgent)
        mode_row.addStretch(1)
        root.addLayout(mode_row)

        # Quick Zone Tariff Chips
        z_row = QHBoxLayout()
        z_row.setSpacing(6)
        z_row.addWidget(QLabel("مناطق سريعة:" if ar else "Zones:"))
        for z_name, z_fee in _ZONE_CHIPS:
            zb = QPushButton(f"{z_name} ({z_fee} DA)")
            zb.setFixedHeight(28)
            zb.setCursor(Qt.PointingHandCursor)
            zb.setStyleSheet(
                "QPushButton { background:#F0FDFA; color:#0F766E; border:1px solid #99F6E4; "
                "border-radius:6px; padding:0 9px; font-size:11px; font-weight:700; }"
                "QPushButton:hover { background:#CCFBF1; }"
            )
            zb.clicked.connect(lambda _=False, zn=z_name, zf=z_fee: self._apply_zone(zn, zf))
            z_row.addWidget(zb)
        z_row.addStretch(1)
        root.addLayout(z_row)

        # Form card
        card = QFrame()
        card.setStyleSheet(
            "QFrame { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:10px; }"
            "QLabel { border:none; background:transparent; font-weight:700; color:#334155; }"
        )
        form = QFormLayout(card)
        form.setContentsMargins(14, 12, 14, 12)
        form.setSpacing(9)

        self.txt_phone = QLineEdit()
        self.txt_phone.setPlaceholderText("05XX / 06XX / 07XX")
        form.addRow("📞 رقم الهاتف:" if ar else "📞 Téléphone:", self.txt_phone)

        self.txt_addr = QLineEdit()
        self.txt_addr.setPlaceholderText("البلدية، الحي، العنوان الكامل...")
        form.addRow("📍 عنوان التوصيل:" if ar else "📍 Adresse:", self.txt_addr)

        fee_row = QHBoxLayout()
        fee_row.setSpacing(8)
        self.spn_fee = QSpinBox()
        self.spn_fee.setRange(0, 50000)
        self.spn_fee.setSingleStep(100)
        self.spn_fee.setSuffix(" DA")
        fee_row.addWidget(self.spn_fee, 1)

        self.cmb_payer = QComboBox()
        self.cmb_payer.addItem("الزبون يدفع التوصيل" if ar else "Client paie", "CLIENT")
        self.cmb_payer.addItem("المحل يدفع التوصيل" if ar else "Magasin paie", "MAGASIN")
        fee_row.addWidget(self.cmb_payer, 1)
        form.addRow("💰 تسعيرة النقل:" if ar else "💰 Tarif:", fee_row)

        sched_row = QHBoxLayout()
        sched_row.setSpacing(8)
        self.cmb_sched = QComboBox()
        self.cmb_sched.addItem("📞 على اتصال الزبون" if ar else "📞 Sur appel client", "ON_CALL")
        self.cmb_sched.addItem("📅 موعد محدد" if ar else "📅 Date & heure", "SCHEDULED")
        self.cmb_sched.addItem("🏪 اتصال المحل" if ar else "🏪 Appel magasin", "ON_STORE_CALL")
        self.cmb_sched.currentIndexChanged.connect(lambda _i: self._sync_enabled())
        sched_row.addWidget(self.cmb_sched, 2)

        self.date_sched = QDateEdit(QDate.currentDate())
        self.date_sched.setCalendarPopup(True)
        self.date_sched.setDisplayFormat("yyyy-MM-dd")
        self.date_sched.setMinimumWidth(122)
        sched_row.addWidget(self.date_sched, 1)

        self.time_sched = QTimeEdit(QTime(10, 0))
        self.time_sched.setDisplayFormat("HH:mm")
        self.time_sched.setMinimumWidth(92)
        self.time_sched.setToolTip("اكتب الساعة والدقائق يدوياً (مثال 14:30) أو استخدم الأسهم" if ar else "Saisir l'heure manuellement (ex: 14:30)")
        sched_row.addWidget(self.time_sched, 1)
        form.addRow("⏰ وقت التوصيل:" if ar else "⏰ Horaire:", sched_row)

        # One-click quick time preset chips (auto-selects SCHEDULED + fills date/time)
        t_chips_row = QHBoxLayout()
        t_chips_row.setSpacing(6)
        _presets = [
            ("بعد 2 ساعة" if ar else "+2h", "PLUS2H"),
            ("اليوم 10:00" if ar else "Auj. 10:00", "TODAY_AM"),
            ("اليوم 15:00" if ar else "Auj. 15:00", "TODAY_PM"),
            ("غداً 10:00" if ar else "Dem. 10:00", "TMR_AM"),
            ("غداً 15:00" if ar else "Dem. 15:00", "TMR_PM"),
        ]
        self._time_preset_btns: List[QPushButton] = []
        for p_lbl, p_code in _presets:
            pb = QPushButton(p_lbl)
            pb.setFixedHeight(28)
            pb.setCursor(Qt.PointingHandCursor)
            pb.setStyleSheet(
                "QPushButton { background:#EFF6FF; color:#1D4ED8; border:1px solid #93C5FD; "
                "border-radius:6px; padding:0 8px; font-size:11px; font-weight:700; }"
                "QPushButton:hover { background:#DBEAFE; border-color:#2563EB; }"
                "QPushButton:disabled { background:#F1F5F9; color:#94A3B8; border-color:#CBD5E1; }"
            )
            pb.clicked.connect(lambda _=False, c=p_code: self._apply_time_preset(c))
            self._time_preset_btns.append(pb)
            t_chips_row.addWidget(pb)
        t_chips_row.addStretch(1)
        form.addRow("" if ar else "", t_chips_row)

        self.cmb_driver = QComboBox()
        self.cmb_driver.addItem("— غير معيّن بعد —" if ar else "— Non assigné —", 0)
        for trp in self._transporters:
            nm = str(trp.get("Full_Name") or "")
            ph = str(trp.get("Phone") or "")
            badge = "🛡️ " if int(trp.get("Approved") or 0) == 1 else ""
            disp = f"{badge}{nm} ({ph})" if ph else f"{badge}{nm}"
            self.cmb_driver.addItem(disp, int(trp["Transporter_ID"]))
        form.addRow("🚛 السائق:" if ar else "🚛 Livreur:", self.cmb_driver)

        self.txt_notes = QLineEdit()
        self.txt_notes.setPlaceholderText("ملاحظات التوصيل (اختياري)...")
        form.addRow("📝 ملاحظات:" if ar else "📝 Notes:", self.txt_notes)
        root.addWidget(card, 1)

        # Footer
        foot = QHBoxLayout()
        foot.addStretch(1)
        btn_cancel = QPushButton("إلغاء" if ar else "Annuler")
        btn_cancel.setFixedHeight(36)
        btn_cancel.setStyleSheet(
            "QPushButton { background:#E2E8F0; color:#334155; border:none; border-radius:7px; padding:0 16px; font-weight:800; }"
        )
        btn_cancel.clicked.connect(self.reject)
        foot.addWidget(btn_cancel)

        btn_save = QPushButton("💾 حفظ تعديلات التوصيل" if ar else "💾 Enregistrer")
        btn_save.setFixedHeight(36)
        btn_save.setCursor(Qt.PointingHandCursor)
        btn_save.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFFFFF; border:none; border-radius:7px; padding:0 18px; font-weight:900; }"
            "QPushButton:hover { background:#0D9488; }"
        )
        btn_save.clicked.connect(self._on_save)
        foot.addWidget(btn_save)
        root.addLayout(foot)

    def _apply_zone(self, zone_name: str, fee_da: int) -> None:
        self.chk_delivery.setChecked(True)
        self.spn_fee.setValue(int(fee_da))
        cur_addr = self.txt_addr.text().strip()
        if not cur_addr:
            self.txt_addr.setText(zone_name)

    def _apply_time_preset(self, code: str) -> None:
        self.chk_delivery.setChecked(True)
        idx_s = self.cmb_sched.findData("SCHEDULED")
        if idx_s >= 0:
            self.cmb_sched.setCurrentIndex(idx_s)
        today = QDate.currentDate()
        if code == "PLUS2H":
            dt = QDateTime.currentDateTime().addSecs(7200)
        elif code == "TODAY_AM":
            dt = QDateTime(today, QTime(10, 0))
        elif code == "TODAY_PM":
            dt = QDateTime(today, QTime(15, 0))
        elif code == "TMR_AM":
            dt = QDateTime(today.addDays(1), QTime(10, 0))
        else:
            dt = QDateTime(today.addDays(1), QTime(15, 0))
        self.date_sched.setDate(dt.date())
        self.time_sched.setTime(dt.time())
        self._sync_enabled()

    def _populate_initial_values(self) -> None:
        o = self.order_data
        c = self._client_info

        d_mode = str(o.get("Delivery_Mode") or "").upper()
        b_type = str(o.get("Bond_Type") or "").upper()
        self.chk_delivery.setChecked(d_mode == "WITH_DELIVERY" or b_type == "BON_LIVRAISON")

        raw_notes = str(o.get("Delivery_Notes") or "")
        self.chk_urgent.setChecked("[URGENT]" in raw_notes)

        m_fee = re.search(r"\[TRANSPORT_FEE:(\d+)\]", raw_notes)
        self.spn_fee.setValue(int(m_fee.group(1)) if m_fee else 0)

        # AUTO-FILL from registered Client if order fields are blank (never force retyping from 0!)
        ph = str(o.get("Delivery_Phone") or "").strip() or str(c.get("Phone") or "").strip() or str(c.get("Phone_2") or "").strip()
        self.txt_phone.setText(ph)

        addr = str(o.get("Delivery_Address") or "").strip()
        if not addr:
            parts = [str(c.get("Address") or "").strip(), str(c.get("City") or "").strip()]
            addr = " - ".join(p for p in parts if p)
        self.txt_addr.setText(addr)

        payer = str(o.get("Delivery_Cost_Payer") or "CLIENT").upper()
        pi = self.cmb_payer.findData(payer)
        self.cmb_payer.setCurrentIndex(pi if pi >= 0 else 0)

        sched = str(o.get("Delivery_Schedule_Type") or "ON_CALL").upper()
        si = self.cmb_sched.findData(sched)
        self.cmb_sched.setCurrentIndex(si if si >= 0 else 0)

        req_raw = str(o.get("Delivery_Requested_At") or "").strip()[:19]
        pdt = QDateTime.fromString(req_raw, "yyyy-MM-dd HH:mm:ss") if req_raw else QDateTime()
        if not pdt.isValid() and req_raw:
            pdt = QDateTime.fromString(req_raw[:16], "yyyy-MM-dd HH:mm")
        if not pdt.isValid():
            pdt = QDateTime(QDate.currentDate(), QTime(10, 0))
        self.date_sched.setDate(pdt.date())
        self.time_sched.setTime(pdt.time())

        cur_tid = int(o.get("Transporter_ID") or 0)
        ti = self.cmb_driver.findData(cur_tid)
        self.cmb_driver.setCurrentIndex(ti if ti >= 0 else 0)

        clean_notes = re.sub(r"\[(?:TRANSPORT_FEE:\d+|URGENT)\]", "", raw_notes).strip()
        self.txt_notes.setText(clean_notes)
        self._sync_enabled()

    def _sync_enabled(self) -> None:
        on = self.chk_delivery.isChecked()
        for w in (self.txt_phone, self.txt_addr, self.spn_fee, self.cmb_payer, self.cmb_sched, self.cmb_driver, self.chk_urgent):
            w.setEnabled(on)
        for pb in getattr(self, "_time_preset_btns", []):
            pb.setEnabled(on)
        is_sched = on and str(self.cmb_sched.currentData() or "") == "SCHEDULED"
        self.date_sched.setEnabled(is_sched)
        self.time_sched.setEnabled(is_sched)

    def _on_save(self) -> None:
        if not self.db or not self.order_id:
            return
        is_deliv = self.chk_delivery.isChecked()
        new_mode = "WITH_DELIVERY" if is_deliv else "WITHOUT_DELIVERY"
        new_addr = self.txt_addr.text().strip() or None
        new_phone = self.txt_phone.text().strip() or None
        new_payer = str(self.cmb_payer.currentData() or "CLIENT") if is_deliv else None
        new_sched = str(self.cmb_sched.currentData() or "ON_CALL") if is_deliv else None
        new_req_at = (
            f"{self.date_sched.date().toString('yyyy-MM-dd')} {self.time_sched.time().toString('HH:mm')}:00"
            if (is_deliv and new_sched == "SCHEDULED")
            else None
        )

        # Preserve any internal system tags ([DÉLIVRÉ], [RETOUR_MAGASIN], [QR_VER:...], [MONTER_MAGASIN])
        old_notes = str(self.order_data.get("Delivery_Notes") or "")
        keep_tags = re.findall(r"\[(?:DÉLIVRÉ|RETOUR_MAGASIN|QR_VER:[^\]]+|QR_REPLACED|QR_REVOKED|MONTER_MAGASIN|CLIENT_APPELÉ|MAGASIN\s*→\s*CLIENT|ATTEMPT_[^\]]+)\]", old_notes)
        user_note = re.sub(r"\[(?:TRANSPORT_FEE:\d+|URGENT)\]", "", self.txt_notes.text().strip()).strip()
        note_parts: List[str] = []
        if is_deliv and int(self.spn_fee.value()) > 0:
            note_parts.append(f"[TRANSPORT_FEE:{int(self.spn_fee.value())}]")
        if is_deliv and self.chk_urgent.isChecked():
            note_parts.append("[URGENT]")
        note_parts.extend(keep_tags)
        if user_note:
            note_parts.append(user_note)
        final_notes = " ".join(note_parts).strip() or None

        sel_tid = int(self.cmb_driver.currentData() or 0) if is_deliv else 0
        sel_drv = next((t for t in self._transporters if int(t["Transporter_ID"]) == sel_tid), None)
        drv_name = str(sel_drv.get("Full_Name") or "") if sel_drv else None
        drv_phone = str(sel_drv.get("Phone") or "") if sel_drv else None

        try:
            with self.db.get_db_connection() as conn:
                cur = conn.cursor()
                try:
                    cur.execute(
                        """
                        UPDATE Sales_Orders_Theoretical
                        SET Delivery_Mode = %s,
                            Delivery_Address = %s,
                            Delivery_Phone = %s,
                            Delivery_Cost_Payer = %s,
                            Delivery_Schedule_Type = %s,
                            Delivery_Requested_At = %s,
                            Delivery_Notes = %s
                        WHERE Order_ID = %s
                        """,
                        (new_mode, new_addr, new_phone, new_payer, new_sched, new_req_at, final_notes, self.order_id),
                    )
                    if is_deliv and sel_tid > 0:
                        cur.execute(
                            """
                            UPDATE Delivery_Exit_Bonds
                            SET Transporter_ID = %s,
                                Transporter_Name = %s,
                                Transporter_Phone = %s,
                                Transporter_Assigned_At = NOW()
                            WHERE Order_ID = %s AND Exit_Status != 'CANCELLED'
                            ORDER BY Exit_Bond_ID DESC
                            LIMIT 1
                            """,
                            (sel_tid, drv_name, drv_phone, self.order_id),
                        )
                    conn.commit()
                finally:
                    cur.close()
            self.has_changes = True
            self.accept()
        except Exception as exc:
            logger.error("BonDeliveryEditDialog save failed: %s", exc, exc_info=True)
            QMessageBox.critical(self, "خطأ", f"تعذر حفظ تعديلات التوصيل:\n{exc}")
