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

from PySide6.QtCore import QDate, QDateTime, QSize, QTime, Qt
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

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money_ltr
from ui.icons import get_duotone_icon

logger = logging.getLogger(__name__)

_UI_EMOJI_RE = re.compile(r"[\U0001F000-\U0001FAFF\u2300-\u27BF\u25A0-\u25FF\uFE0F\u2190-\u21FF]+")


def _clean_ui_text(text: Any) -> str:
    cleaned = _UI_EMOJI_RE.sub("", str(text or ""))
    return " ".join(cleaned.split()).strip()

_ZONE_CHIPS = [
    ("tassoust", "تاسوست", 800),
    ("jijel_east", "شرق جيجل", 1100),
    ("jijel_center_west", "وسط/غرب جيجل", 1200),
    ("el_aouana", "العوانة", 1600),
]


def check_delivery_edit_lock(
    db: Any,
    order_id: int,
    order_data: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    """Return a user-facing lock reason if delivery MUST NOT be modified (full exit / delivered / completed / cancelled)."""
    data = order_data or {}
    st = str(data.get("Status") or "").upper()
    notes = str(data.get("Delivery_Notes") or "")
    has_full_exit = False

    if db and order_id:
        try:
            with db.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                try:
                    cur.execute(
                        "SELECT Status, Delivery_Notes FROM Sales_Orders_Theoretical WHERE Order_ID = %s LIMIT 1",
                        (int(order_id),),
                    )
                    r = cur.fetchone()
                    if isinstance(r, dict):
                        st = str(r.get("Status") or st).upper()
                        notes = str(r.get("Delivery_Notes") or notes)
                    cur.execute(
                        """
                        SELECT Exit_Status FROM Delivery_Exit_Bonds
                        WHERE Order_ID = %s AND Exit_Status = 'VALIDATED_EXIT'
                        LIMIT 1
                        """,
                        (int(order_id),),
                    )
                    r_exit = cur.fetchone()
                    if isinstance(r_exit, dict) and str(r_exit.get("Exit_Status") or "").upper() == "VALIDATED_EXIT":
                        has_full_exit = True
                finally:
                    cur.close()
        except Exception as exc:
            logger.warning("check_delivery_edit_lock failed for order %s: %s", order_id, exc)

    rtl = is_rtl()
    if st == "CANCELLED":
        return (
            "لا يمكن تعديل التوصيل لأن البون ملغى."
            if rtl
            else "Modification impossible : ce bon est annulé."
        )
    if "[DÉLIVRÉ]" in notes or st == "COMPLETED":
        return (
            "لا يمكن تعديل التوصيل لأن البون مسلّم ومكتمل نهائياً.\nلأي تعديل لاحق يرجى استخدام Bon de Retour."
            if rtl
            else "Modification impossible : ce bon est déjà livré et clôturé.\nUtilisez un Bon de Retour pour toute correction."
        )
    if has_full_exit:
        return (
            "لا يمكن تعديل التوصيل لأن البون لديه خروج كامل (Sortie complète / VALIDATED_EXIT).\nالسلعة خرجت فعلاً من المخزن."
            if rtl
            else "Modification impossible : ce bon a déjà une sortie complète (VALIDATED_EXIT).\nLa marchandise a déjà quitté le magasin."
        )
    return None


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
        self._ord_num = str(self.order_data.get("Order_Number") or f"#{self.order_id}")
        self.resize(620, 580)
        self.setMinimumSize(540, 500)
        from ui.theme_tokens import fit_dialog_to_screen
        fit_dialog_to_screen(self, center=True)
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
        self.retranslate_ui()
        self._populate_initial_values()
        get_translator().connect_retranslate(self, self.retranslate_ui)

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
                            "SELECT Client_ID, Client_Name, Phone, Address, City "
                            "FROM Clients WHERE Client_ID = %s LIMIT 1",
                            (cid,),
                        )
                        _c_row = cur.fetchone()
                        self._client_info = _c_row if isinstance(_c_row, dict) else {}
                    cur.execute(
                        "SELECT Transporter_ID, Full_Name, Phone, COALESCE(Is_Warehouse_Approved, 0) AS Approved "
                        "FROM Transporters WHERE COALESCE(Is_Active, 1) = 1 AND Deleted_At IS NULL "
                        "ORDER BY Full_Name ASC"
                    )
                    self._transporters = [r for r in (cur.fetchall() or []) if isinstance(r, dict)]
                finally:
                    cur.close()
        except Exception as exc:
            logger.warning("BonDeliveryEditDialog load error: %s", exc)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Live payment & type summary banner
        tot_ttc = float(self.order_data.get("Total_Amount_TTC") or 0.0)
        self._rem_amount = max(0.0, round(tot_ttc - self.total_paid, 2))
        b_type = str(self.order_data.get("Bond_Type") or "BON_C").upper()
        self._b_lbl = {"BON_C": "PC", "BON_LIVRAISON": "PL", "BON_CREDIT": "CR", "BON_VERSEMENT": "V"}.get(b_type, b_type)
        if b_type == "BON_C" and str(self.order_data.get("Delivery_Mode") or "").upper() == "WITH_DELIVERY":
            self._b_lbl = "PC+L"

        banner = QFrame()
        banner.setStyleSheet(
            "QFrame { background:#EFF6FF; border:1.5px solid #93C5FD; border-radius:9px; }"
            "QLabel { border:none; background:transparent; }"
        )
        bl = QHBoxLayout(banner)
        bl.setContentsMargins(12, 8, 12, 8)
        bl.setSpacing(12)
        self.lbl_banner = QLabel()
        self.lbl_banner.setWordWrap(True)
        bl.addWidget(self.lbl_banner, 1)
        root.addWidget(banner)

        # Delivery toggle + Urgent
        mode_row = QHBoxLayout()
        mode_row.setSpacing(14)
        self.chk_delivery = QCheckBox()
        self.chk_delivery.setStyleSheet("font-size:13px; font-weight:800; color:#0F766E;")
        self.chk_delivery.toggled.connect(self._sync_enabled)
        mode_row.addWidget(self.chk_delivery)

        self.chk_urgent = QCheckBox()
        self.chk_urgent.setStyleSheet("font-size:12.5px; font-weight:800; color:#B91C1C;")
        mode_row.addWidget(self.chk_urgent)
        mode_row.addStretch(1)
        root.addLayout(mode_row)

        # Quick Zone Tariff Chips
        z_row = QHBoxLayout()
        z_row.setSpacing(6)
        self.lbl_zones = QLabel()
        z_row.addWidget(self.lbl_zones)
        self._zone_btns: List[tuple[QPushButton, str, int]] = []
        for z_key, z_name, z_fee in _ZONE_CHIPS:
            zb = QPushButton()
            zb.setFixedHeight(28)
            zb.setCursor(Qt.PointingHandCursor)
            zb.setStyleSheet(
                "QPushButton { background:#F0FDFA; color:#0F766E; border:1px solid #99F6E4; "
                "border-radius:6px; padding:0 9px; font-size:11px; font-weight:700; }"
                "QPushButton:hover { background:#CCFBF1; }"
            )
            zb.clicked.connect(lambda _=False, zn=z_name, zf=z_fee: self._apply_zone(zn, zf))
            self._zone_btns.append((zb, z_key, z_fee))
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

        self.lbl_phone_cap = QLabel()
        self.txt_phone = QLineEdit()
        self.txt_phone.setPlaceholderText("05XX / 06XX / 07XX")
        form.addRow(self.lbl_phone_cap, self.txt_phone)

        # Commune + Neighborhood location picker (auto-fills address & fee)
        self.lbl_loc_cap = QLabel()
        loc_row = QHBoxLayout()
        loc_row.setSpacing(8)
        self.cmb_commune = QComboBox()
        self.cmb_commune.setEditable(True)
        self.cmb_commune.addItem("", "")
        try:
            from ui.widgets.appliance_desks.jijel_locations import JIJEL_COMMUNES_MAP
            for _comm in JIJEL_COMMUNES_MAP.keys():
                self.cmb_commune.addItem(_comm, _comm)
        except Exception:
            pass
        self.cmb_commune.currentIndexChanged.connect(self._on_commune_picked)
        loc_row.addWidget(self.cmb_commune, 1)

        self.cmb_neighborhood = QComboBox()
        self.cmb_neighborhood.setEditable(True)
        self.cmb_neighborhood.addItem("", "")
        self.cmb_neighborhood.currentIndexChanged.connect(self._on_neighborhood_picked)
        loc_row.addWidget(self.cmb_neighborhood, 1)
        form.addRow(self.lbl_loc_cap, loc_row)

        self.lbl_addr_cap = QLabel()
        self.txt_addr = QLineEdit()
        form.addRow(self.lbl_addr_cap, self.txt_addr)

        fee_row = QHBoxLayout()
        fee_row.setSpacing(8)
        self.spn_fee = QSpinBox()
        self.spn_fee.setRange(0, 50000)
        self.spn_fee.setSingleStep(100)
        self.spn_fee.setSuffix(" DA")
        fee_row.addWidget(self.spn_fee, 1)

        self.cmb_payer = QComboBox()
        self.cmb_payer.addItem("", "CLIENT")
        self.cmb_payer.addItem("", "MAGASIN")
        fee_row.addWidget(self.cmb_payer, 1)
        self.lbl_fee_cap = QLabel()
        form.addRow(self.lbl_fee_cap, fee_row)

        sched_row = QHBoxLayout()
        sched_row.setSpacing(8)
        self.cmb_sched = QComboBox()
        self.cmb_sched.addItem("", "ON_CALL")
        self.cmb_sched.addItem("", "SCHEDULED")
        self.cmb_sched.addItem("", "ON_STORE_CALL")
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
        sched_row.addWidget(self.time_sched, 1)
        self.lbl_sched_cap = QLabel()
        form.addRow(self.lbl_sched_cap, sched_row)

        # One-click quick time preset chips (auto-selects SCHEDULED + fills date/time)
        t_chips_row = QHBoxLayout()
        t_chips_row.setSpacing(6)
        _preset_codes = ("PLUS2H", "TODAY_AM", "TODAY_PM", "TMR_AM", "TMR_PM")
        self._time_preset_btns: List[QPushButton] = []
        self._time_preset_codes = list(_preset_codes)
        for p_code in _preset_codes:
            pb = QPushButton()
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
        form.addRow("", t_chips_row)

        self.cmb_driver = QComboBox()
        self.cmb_driver.addItem("", 0)
        for trp in self._transporters:
            nm = str(trp.get("Full_Name") or "")
            ph = str(trp.get("Phone") or "")
            tag = (" [معتمد]" if is_rtl() else " [Agréé]") if int(trp.get("Approved") or 0) == 1 else ""
            disp = f"{nm} ({ph}){tag}" if ph else f"{nm}{tag}"
            self.cmb_driver.addItem(disp, int(trp["Transporter_ID"]))
        self.lbl_driver_cap = QLabel()
        form.addRow(self.lbl_driver_cap, self.cmb_driver)

        self.txt_notes = QLineEdit()
        self.lbl_notes_cap = QLabel()
        form.addRow(self.lbl_notes_cap, self.txt_notes)
        root.addWidget(card, 1)

        # Footer
        foot = QHBoxLayout()
        foot.addStretch(1)
        self.btn_cancel = QPushButton()
        self.btn_cancel.setIcon(get_duotone_icon("close_slate", 15))
        self.btn_cancel.setIconSize(QSize(15, 15))
        self.btn_cancel.setFixedHeight(36)
        self.btn_cancel.setStyleSheet(
            "QPushButton { background:#E2E8F0; color:#334155; border:none; border-radius:7px; padding:0 16px; font-weight:800; }"
        )
        self.btn_cancel.clicked.connect(self.reject)
        foot.addWidget(self.btn_cancel)

        self.btn_save = QPushButton()
        self.btn_save.setIcon(get_duotone_icon("save_white", 15))
        self.btn_save.setIconSize(QSize(15, 15))
        self.btn_save.setFixedHeight(36)
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFFFFF; border:none; border-radius:7px; padding:0 18px; font-weight:900; }"
            "QPushButton:hover { background:#0D9488; }"
        )
        self.btn_save.clicked.connect(self._on_save)
        foot.addWidget(self.btn_save)
        root.addLayout(foot)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        self.setWindowTitle(tr("versement.delivery_edit.window_title", order_num=self._ord_num))
        c_name = str(
            self._client_info.get("Client_Name")
            or self.order_data.get("Client_Name")
            or tr("versement.delivery_edit.walkin_client")
        )
        rem_color = "#B45309" if self._rem_amount > 0.01 else "#047857"
        self.lbl_banner.setText(
            tr(
                "versement.delivery_edit.banner_html",
                bon=self._b_lbl,
                client=c_name,
                paid=format_money_ltr(self.total_paid, currency="DA"),
                rem=format_money_ltr(self._rem_amount, currency="DA"),
                rem_color=rem_color,
            )
        )
        self.chk_delivery.setText(_clean_ui_text(tr("versement.delivery_edit.chk_delivery")))
        self.chk_urgent.setText(_clean_ui_text(tr("versement.delivery_edit.chk_urgent")))
        self.lbl_zones.setText(_clean_ui_text(tr("versement.delivery_edit.lbl_zones")))
        for zb, z_key, z_fee in self._zone_btns:
            zb.setText(_clean_ui_text(tr("versement.delivery_edit.zone_chip_fmt", zone=tr(f"versement.delivery_edit.zone_{z_key}"), fee=z_fee)))

        self.lbl_phone_cap.setText(_clean_ui_text(tr("versement.delivery_edit.lbl_phone")))
        if hasattr(self, "lbl_loc_cap"):
            self.lbl_loc_cap.setText("تغيير المكان :" if is_rtl() else "Lieu (Commune / Quartier) :")
        if hasattr(self, "cmb_commune") and self.cmb_commune.count() > 0:
            self.cmb_commune.setItemText(0, "— البلدية —" if is_rtl() else "— Commune —")
        if hasattr(self, "cmb_neighborhood") and self.cmb_neighborhood.count() > 0:
            self.cmb_neighborhood.setItemText(0, "— الحي —" if is_rtl() else "— Quartier —")
        self.lbl_addr_cap.setText(_clean_ui_text(tr("versement.delivery_edit.lbl_addr")))
        self.txt_addr.setPlaceholderText(_clean_ui_text(tr("versement.delivery_edit.addr_placeholder")))
        self.lbl_fee_cap.setText(_clean_ui_text(tr("versement.delivery_edit.lbl_fee")))
        payer_keys = ("versement.delivery_edit.payer_client", "versement.delivery_edit.payer_store")
        for i, pk in enumerate(payer_keys):
            if i < self.cmb_payer.count():
                self.cmb_payer.setItemText(i, _clean_ui_text(tr(pk)))
        self.lbl_sched_cap.setText(_clean_ui_text(tr("versement.delivery_edit.lbl_sched")))
        sched_keys = (
            "versement.delivery_edit.sched_on_call",
            "versement.delivery_edit.sched_scheduled",
            "versement.delivery_edit.sched_store_call",
        )
        for i, sk in enumerate(sched_keys):
            if i < self.cmb_sched.count():
                self.cmb_sched.setItemText(i, _clean_ui_text(tr(sk)))
        self.time_sched.setToolTip(_clean_ui_text(tr("versement.delivery_edit.time_tooltip")))
        for pb, code in zip(self._time_preset_btns, self._time_preset_codes):
            pb.setText(_clean_ui_text(tr(f"versement.delivery_edit.preset_{code}")))
        self.lbl_driver_cap.setText(_clean_ui_text(tr("versement.delivery_edit.lbl_driver")))
        if self.cmb_driver.count() > 0:
            self.cmb_driver.setItemText(0, _clean_ui_text(tr("versement.delivery_edit.driver_unassigned")))
        self.lbl_notes_cap.setText(_clean_ui_text(tr("versement.delivery_edit.lbl_notes")))
        self.txt_notes.setPlaceholderText(_clean_ui_text(tr("versement.delivery_edit.notes_placeholder")))
        self.btn_cancel.setText(_clean_ui_text(tr("common.cancel")))
        self.btn_save.setText(_clean_ui_text(tr("versement.delivery_edit.btn_save")))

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

    def _on_commune_picked(self, _index: int) -> None:
        comm = str(self.cmb_commune.currentData() or "").strip()
        self.cmb_neighborhood.blockSignals(True)
        self.cmb_neighborhood.clear()
        self.cmb_neighborhood.addItem("— الحي —" if is_rtl() else "— Quartier —", "")
        if comm:
            try:
                from ui.widgets.appliance_desks.jijel_locations import JIJEL_COMMUNES_MAP
                for nb in JIJEL_COMMUNES_MAP.get(comm, []):
                    self.cmb_neighborhood.addItem(nb, nb)
            except Exception:
                pass
        self.cmb_neighborhood.blockSignals(False)
        if comm:
            self._apply_picked_location(comm, "")

    def _on_neighborhood_picked(self, _index: int) -> None:
        comm = str(self.cmb_commune.currentData() or "").strip()
        nb = str(self.cmb_neighborhood.currentData() or "").strip()
        if comm:
            self._apply_picked_location(comm, nb)

    def _apply_picked_location(self, comm: str, nb: str) -> None:
        full_addr = f"{comm} - {nb}" if nb else comm
        self.txt_addr.setText(full_addr)
        try:
            from ui.widgets.appliance_desks.taher_route_optimizer import (
                classify_order_location,
                estimate_zone_rates,
            )
            corr, _ord, zone_lbl = classify_order_location({"Delivery_Address": full_addr})
            _drv_cost, client_fee = estimate_zone_rates(zone_lbl, corr, full_addr)
            if client_fee > 0:
                self.spn_fee.setValue(int(client_fee))
        except Exception:
            pass

    def _sync_enabled(self) -> None:
        on = self.chk_delivery.isChecked()
        for w in (
            self.txt_phone,
            self.cmb_commune,
            self.cmb_neighborhood,
            self.txt_addr,
            self.spn_fee,
            self.cmb_payer,
            self.cmb_sched,
            self.cmb_driver,
            self.chk_urgent,
        ):
            w.setEnabled(on)
        for pb in getattr(self, "_time_preset_btns", []):
            pb.setEnabled(on)
        is_sched = on and str(self.cmb_sched.currentData() or "") == "SCHEDULED"
        self.date_sched.setEnabled(is_sched)
        self.time_sched.setEnabled(is_sched)

    def _on_save(self) -> None:
        if not self.db or not self.order_id:
            return
        lock_msg = check_delivery_edit_lock(self.db, self.order_id, self.order_data)
        if lock_msg:
            QMessageBox.warning(
                self,
                "تعديل التوصيل مقفول" if is_rtl() else "Livraison verrouillée",
                lock_msg,
            )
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

        # Anti-fraud lock: changing delivery mode, address, or fee after validation requires Admin auth
        old_mode = str(self.order_data.get("Delivery_Mode") or "WITHOUT_DELIVERY").upper()
        old_addr = str(self.order_data.get("Delivery_Address") or "").strip()
        old_notes = str(self.order_data.get("Delivery_Notes") or "")
        _m_old_fee = re.search(r"\[TRANSPORT_FEE:(\d+)\]", old_notes)
        old_fee = int(_m_old_fee.group(1)) if _m_old_fee else 0
        new_fee = int(self.spn_fee.value()) if is_deliv else 0
        old_status = str(self.order_data.get("Status") or "").upper()
        is_validated = old_status not in ("", "DRAFT", "PENDING")
        delivery_changed = (
            new_mode != old_mode
            or (new_addr or "").strip() != old_addr
            or new_fee != old_fee
        )
        if is_validated and delivery_changed:
            from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal
            modal = AdminAuthModal(
                data_manager=self.data_manager,
                client_name=str(self.order_data.get("Client_Name") or ""),
                requested_amount=float(new_fee),
                credit_limit=0.0,
                prior_debt=0.0,
                parent=self,
                window_title="Autorisation Admin — Modification Livraison",
                header_title=(
                    f"موافقة المدير مطلوبة لتعديل التوصيل بعد تأكيد البون\n"
                    f"({old_addr or old_mode} -> {new_addr or new_mode} | {old_fee} -> {new_fee} DA)"
                ),
                amount_label="سعر التوصيل الجديد :",
                confirm_text="موافقة على التعديل",
                show_credit_limit=False,
            )
            if modal.exec() != QDialog.Accepted:
                return

        # Preserve any internal system tags ([DÉLIVRÉ], [RETOUR_MAGASIN], [QR_VER:...], [MONTER_MAGASIN], [BACS_*])
        keep_tags = list(dict.fromkeys(re.findall(r"\[(?:DÉLIVRÉ|RETOUR_MAGASIN|QR_VER:[^\]]+|QR_REPLACED|QR_REVOKED|MONTER_MAGASIN|CLIENT_APPELÉ|MAGASIN\s*→\s*CLIENT|ATTEMPT_[^\]]+|BACS_GAZ_NATUREL|BACS_BOUTEILLE)\]", old_notes)))
        user_note = re.sub(r"\[(?:TRANSPORT_FEE:\d+|URGENT|DÉLIVRÉ|RETOUR_MAGASIN|QR_VER:[^\]]+|QR_REPLACED|QR_REVOKED|MONTER_MAGASIN|CLIENT_APPELÉ|MAGASIN\s*→\s*CLIENT|ATTEMPT_[^\]]+|BACS_GAZ_NATUREL|BACS_BOUTEILLE)\]", "", self.txt_notes.text().strip()).strip()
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
                cur = conn.cursor(dictionary=True)
                try:
                    # Determine exact Bond_Type from Delivery_Mode + Paid/Remaining balance
                    # (never touch Admin-authorized BON_CREDIT).
                    cur.execute(
                        """
                        SELECT o.Bond_Type,
                               o.Delivery_Mode,
                               o.Delivery_Cost_Payer,
                               o.Delivery_Notes,
                               COALESCE(o.Total_Amount_TTC, 0) AS Total_Amount_TTC,
                               COALESCE(c.Client_Name, '') AS Client_Name
                        FROM Sales_Orders_Theoretical o
                        LEFT JOIN Clients c ON c.Client_ID = o.Client_ID
                        WHERE o.Order_ID = %s
                        LIMIT 1
                        """,
                        (self.order_id,),
                    )
                    _raw_ord_row = cur.fetchone()
                    _ord_row = _raw_ord_row if isinstance(_raw_ord_row, dict) else {}
                    _cur_bt = str(_ord_row.get("Bond_Type") or self.order_data.get("Bond_Type") or "BON_C").upper()
                    _tot_ttc = float(_ord_row.get("Total_Amount_TTC") or self.order_data.get("Total_Amount_TTC") or 0.0)
                    _cli_nm = str(_ord_row.get("Client_Name") or self.order_data.get("Client_Name") or "").strip().lower()

                    # Compute client-billed delivery fee delta (only when Delivery_Cost_Payer != MAGASIN)
                    _db_old_mode = str(_ord_row.get("Delivery_Mode") or old_mode or "WITHOUT_DELIVERY").upper()
                    _db_old_payer = str(_ord_row.get("Delivery_Cost_Payer") or "CLIENT").upper()
                    _db_old_notes = str(_ord_row.get("Delivery_Notes") or old_notes or "")
                    _m_db_fee = re.search(r"\[TRANSPORT_FEE:(\d+)\]", _db_old_notes)
                    _db_old_fee = int(_m_db_fee.group(1)) if _m_db_fee else 0
                    _old_cli_fee = _db_old_fee if (_db_old_mode == "WITH_DELIVERY" and _db_old_payer != "MAGASIN") else 0
                    _new_cli_fee = new_fee if (is_deliv and str(new_payer or "CLIENT").upper() != "MAGASIN") else 0
                    _fee_delta = round(float(_new_cli_fee - _old_cli_fee), 2)
                    _new_tot_ttc = max(0.0, round(_tot_ttc + _fee_delta, 2))

                    cur.execute(
                        """
                        SELECT
                            Invoice_ID,
                            COALESCE(Total_Amount_TTC, 0) AS inv_tot_ttc,
                            COALESCE(Amount_Paid_Cash, 0) + COALESCE(Amount_Paid_Card, 0) + COALESCE(Amount_Paid_Wallet, 0) AS inv_paid,
                            Amount_Remaining_Credit
                        FROM Sales_Invoices
                        WHERE Order_ID = %s
                        ORDER BY Invoice_ID DESC
                        LIMIT 1
                        """,
                        (self.order_id,),
                    )
                    _raw_inv_row = cur.fetchone()
                    _inv_row = _raw_inv_row if isinstance(_raw_inv_row, dict) else None
                    if _inv_row:
                        _paid = float(_inv_row.get("inv_paid") or 0.0)
                        _inv_tot = float(_inv_row.get("inv_tot_ttc") or _tot_ttc)
                        _new_inv_tot = max(0.0, round(_inv_tot + _fee_delta, 2))
                        _rem_due = max(0.0, round(_new_inv_tot - _paid, 2))
                    else:
                        _paid = float(
                            self.order_data.get("Amount_Paid_So_Far")
                            or self.order_data.get("Total_Paid")
                            or 0.0
                        )
                        _new_inv_tot = _new_tot_ttc
                        _rem_due = max(0.0, round(_new_tot_ttc - _paid, 2))

                    _overpaid = round(max(0.0, _paid - _new_inv_tot), 2)

                    _new_bt = _cur_bt
                    if _cur_bt != "BON_CREDIT":
                        if not is_deliv:
                            if _rem_due > 0.01:
                                if (not _cli_nm) or any(tok in _cli_nm for tok in ("comptoir", "passager", "عابر")):
                                    QMessageBox.warning(
                                        self,
                                        "زبون مسجّل إجباري" if is_rtl() else "Client identifié obligatoire",
                                        "لا يمكن إزالة التوصيل وتحويل بون غير خالص للزبون العابر إلى Versement!\nيرجى اختيار زبون مسجّل أو إبقاء التوصيل (PL) أو الدفع الكامل (PC)."
                                        if is_rtl()
                                        else "Impossible de retirer la livraison et passer un bon Client Comptoir non soldé en Versement !\nIdentifiez le client, gardez la livraison (PL), ou soldez en PC.",
                                    )
                                    return
                                _new_bt = "BON_VERSEMENT"
                            else:
                                _new_bt = "BON_C"
                        else:
                            _new_bt = "BON_LIVRAISON" if _rem_due > 0.01 else "BON_C"

                    cur.execute(
                        """
                        UPDATE Sales_Orders_Theoretical
                        SET Bond_Type = %s,
                            Total_Amount_TTC = %s,
                            Delivery_Mode = %s,
                            Delivery_Address = %s,
                            Delivery_Phone = %s,
                            Delivery_Cost_Payer = %s,
                            Delivery_Schedule_Type = %s,
                            Delivery_Requested_At = %s,
                            Delivery_Notes = %s
                        WHERE Order_ID = %s
                        """,
                        (_new_bt, _new_tot_ttc, new_mode, new_addr, new_phone, new_payer, new_sched, new_req_at, final_notes, self.order_id),
                    )
                    if _inv_row:
                        if _cur_bt != "BON_CREDIT":
                            _bst = (
                                "BON_C_CASH" if _new_bt == "BON_C"
                                else ("BON_LIVRAISON" if _new_bt == "BON_LIVRAISON" else "BON_VERSEMENT")
                            )
                            cur.execute(
                                """
                                UPDATE Sales_Invoices
                                SET Total_Amount_TTC = %s,
                                    Amount_Remaining_Credit = %s,
                                    Bond_Settlement_Type = %s
                                WHERE Invoice_ID = %s
                                """,
                                (_new_inv_tot, _rem_due, _bst, int(_inv_row["Invoice_ID"])),
                            )
                        elif abs(_fee_delta) > 0.01:
                            cur.execute(
                                """
                                UPDATE Sales_Invoices
                                SET Total_Amount_TTC = %s,
                                    Amount_Remaining_Credit = %s
                                WHERE Invoice_ID = %s
                                """,
                                (_new_inv_tot, _rem_due, int(_inv_row["Invoice_ID"])),
                            )
                    self.order_data["Bond_Type"] = _new_bt
                    self.order_data["Total_Amount_TTC"] = _new_tot_ttc
                    self.order_data["Delivery_Mode"] = new_mode
                    self.order_data["Delivery_Cost_Payer"] = new_payer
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
            if abs(_fee_delta) > 0.01:
                old_tot_s = format_money_ltr(_tot_ttc, currency="DA")
                new_tot_s = format_money_ltr(_new_tot_ttc, currency="DA")
                rem_s = format_money_ltr(_rem_due, currency="DA")
                over_s = format_money_ltr(_overpaid, currency="DA")
                if _overpaid > 0.01:
                    QMessageBox.warning(
                        self,
                        "فائض للزبون" if is_rtl() else "Trop-perçu client",
                        (
                            f"تم تحديث المجموع الكلي للبون:\n"
                            f"{old_tot_s} -> {new_tot_s}\n\n"
                            f"تنبيه: المبلغ المدفوع يفوق المجموع الجديد بـ {over_s}.\n"
                            f"يرجى إرجاع أو تسوية الفارق للزبون في لاكاس."
                            if is_rtl()
                            else f"Total du bon mis à jour :\n"
                            f"{old_tot_s} -> {new_tot_s}\n\n"
                            f"Attention : le montant déjà payé dépasse le nouveau total de {over_s}.\n"
                            f"Veuillez rembourser ou ajuster la différence en caisse."
                        ),
                    )
                elif _new_bt == "BON_LIVRAISON" and _rem_due > 0.01 and _cur_bt != "BON_LIVRAISON":
                    QMessageBox.information(
                        self,
                        "تم التحويل إلى PL" if is_rtl() else "Basculé en PL",
                        (
                            f"تم تحديث المجموع الكلي للبون:\n"
                            f"{old_tot_s} -> {new_tot_s}\n\n"
                            f"تم تحويل البون تلقائياً إلى PL (الدفع عند الاستلام).\n"
                            f"المتبقي المطلوب تحصيله: {rem_s}."
                            if is_rtl()
                            else f"Total du bon mis à jour :\n"
                            f"{old_tot_s} -> {new_tot_s}\n\n"
                            f"Le bon a été automatiquement basculé en PL (paiement à la livraison).\n"
                            f"Reste à encaisser : {rem_s}."
                        ),
                    )
                else:
                    QMessageBox.information(
                        self,
                        "تم تحديث المجموع" if is_rtl() else "Total mis à jour",
                        (
                            f"تم تحديث المجموع الكلي للبون:\n"
                            f"{old_tot_s} -> {new_tot_s}\n"
                            f"المتبقي الحالي: {rem_s}."
                            if is_rtl()
                            else f"Total du bon mis à jour :\n"
                            f"{old_tot_s} -> {new_tot_s}\n"
                            f"Reste actuel : {rem_s}."
                        ),
                    )
            self.accept()
        except Exception as exc:
            logger.error("BonDeliveryEditDialog save failed: %s", exc, exc_info=True)
            QMessageBox.critical(self, tr("common.error"), tr("versement.delivery_edit.err_save", err=exc))
