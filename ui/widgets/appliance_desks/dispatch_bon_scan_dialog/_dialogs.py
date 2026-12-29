# -*- coding: utf-8 -*-

"""Auxiliary modal dialogs for Sortie Magasin (admin force exit, quick transporter, delivery info)."""

from typing import Any, Dict, List, Optional
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from i18n import get_translator, is_rtl, tr
from ui.icons import get_duotone_icon
from ui.navigation_permissions import has_permission
from ui.theme_tokens import fit_dialog_to_screen
from ui.widgets.appliance_desks._theme import (
    BORDER_SUBTLE,
    CARD_BG,
    FILTER_CHIP_QSS,
    INPUT_QSS,
    PRIMARY_CTA_QSS,
    SLATE_OUTLINE_QSS,
    STATUS_WARN,
    STATUS_WARN_BG,
    STATUS_WARN_BORDER,
    TEXT_PRIMARY,
)
from ._constants import BON_ROUGE_CTA_QSS, _FORCE_AUTH_PERM_KEYS

class DispatchAdminForceModal(QDialog):
    """Administrator override dialog required to force physical stock exit without complete scanning."""

    def __init__(
        self,
        order_num: str,
        client_name: str,
        remaining_units: int,
        total_units: int,
        data_manager: Any = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setObjectName("DispatchAdminForceModal")
        self.resize(560, 450)
        self.setMinimumSize(520, 430)
        self.setStyleSheet(
            f"QDialog#DispatchAdminForceModal {{ background-color: {CARD_BG}; color: {TEXT_PRIMARY}; }}"
            "QDialog#DispatchAdminForceModal QLabel { border: none; background: transparent; }"
        )
        self.data_manager = data_manager
        self._order_num = str(order_num or "")
        self._client_name = str(client_name or "")
        self._remaining_units = int(remaining_units)
        self._total_units = int(total_units)

        self.approved = False
        self.admin_user_id: Optional[int] = None
        self.admin_secret = ""
        self.selected_doc_type = "BON_SORTIE"
        self.force_reason = ""

        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        fit_dialog_to_screen(self)

    def _init_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(20, 16, 20, 12)
        layout.setSpacing(10)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(8)
        ic = QLabel()
        ic.setPixmap(get_duotone_icon("shield_admin", 22).pixmap(22, 22))
        hdr_row.addWidget(ic)
        self.lbl_header = QLabel()
        self.lbl_header.setWordWrap(True)
        self.lbl_header.setStyleSheet(f"font-size: 14px; font-weight: 800; color: {STATUS_WARN};")
        hdr_row.addWidget(self.lbl_header, 1)
        layout.addLayout(hdr_row)

        warn_card = QFrame()
        warn_card.setObjectName("DispatchForceWarningCard")
        warn_card.setStyleSheet(
            f"QFrame#DispatchForceWarningCard {{ background-color: {STATUS_WARN_BG}; "
            f"border: 1px solid {STATUS_WARN_BORDER}; border-radius: 6px; }}"
            "QFrame#DispatchForceWarningCard QLabel { border: none; background: transparent; }"
        )
        warn_lay = QVBoxLayout(warn_card)
        warn_lay.setContentsMargins(12, 8, 12, 8)
        self.lbl_warn_desc = QLabel()
        self.lbl_warn_desc.setWordWrap(True)
        self.lbl_warn_desc.setStyleSheet(f"font-size: 12px; color: {TEXT_PRIMARY};")
        warn_lay.addWidget(self.lbl_warn_desc)
        layout.addWidget(warn_card)

        summary = QFrame()
        summary.setObjectName("DispatchForceSummaryCard")
        summary.setStyleSheet(
            f"QFrame#DispatchForceSummaryCard {{ background-color: #F8FAFC; "
            f"border: 1px solid {BORDER_SUBTLE}; border-radius: 6px; }}"
            "QFrame#DispatchForceSummaryCard QLabel { border: none; background: transparent; }"
        )
        form = QFormLayout(summary)
        form.setContentsMargins(12, 8, 12, 8)
        form.setSpacing(6)
        self.lbl_cap_bon = QLabel()
        self.lbl_val_bon = QLabel()
        form.addRow(self.lbl_cap_bon, self.lbl_val_bon)
        self.lbl_cap_client = QLabel()
        self.lbl_val_client = QLabel()
        form.addRow(self.lbl_cap_client, self.lbl_val_client)
        self.lbl_cap_rem = QLabel()
        self.lbl_val_rem = QLabel()
        form.addRow(self.lbl_cap_rem, self.lbl_val_rem)
        layout.addWidget(summary)

        # Exit document type selector (Bon de Sortie only)
        self.lbl_doc_type = QLabel()
        self.lbl_doc_type.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        self.lbl_doc_type.setVisible(False)
        layout.addWidget(self.lbl_doc_type)

        doc_row = QHBoxLayout()
        doc_row.setSpacing(8)
        self._doc_group = QButtonGroup(self)
        self._doc_group.setExclusive(True)
        self.btn_doc_sortie = QPushButton()
        self.btn_doc_sortie.setCheckable(True)
        self.btn_doc_sortie.setChecked(True)
        self.btn_doc_sortie.setFixedHeight(32)
        self.btn_doc_sortie.setCursor(Qt.PointingHandCursor)
        self.btn_doc_sortie.setStyleSheet(FILTER_CHIP_QSS)
        self.btn_doc_sortie.setVisible(False)
        self._doc_group.addButton(self.btn_doc_sortie)
        doc_row.addWidget(self.btn_doc_sortie)
        doc_row.addStretch(1)
        layout.addLayout(doc_row)

        self.lbl_reason = QLabel()
        self.lbl_reason.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        layout.addWidget(self.lbl_reason)
        self.txt_reason = QLineEdit()
        self.txt_reason.setFixedHeight(36)
        self.txt_reason.setStyleSheet(INPUT_QSS)
        layout.addWidget(self.txt_reason)

        creds_row = QHBoxLayout()
        creds_row.setSpacing(12)

        user_col = QVBoxLayout()
        user_col.setSpacing(4)
        self.lbl_admin_user = QLabel()
        self.lbl_admin_user.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        user_col.addWidget(self.lbl_admin_user)
        self.txt_admin_user = QLineEdit("admin")
        self.txt_admin_user.setFixedHeight(36)
        self.txt_admin_user.setStyleSheet(INPUT_QSS)
        user_col.addWidget(self.txt_admin_user)
        creds_row.addLayout(user_col, 1)

        pin_col = QVBoxLayout()
        pin_col.setSpacing(4)
        self.lbl_admin_pin = QLabel()
        self.lbl_admin_pin.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        pin_col.addWidget(self.lbl_admin_pin)
        self.txt_admin_pin = QLineEdit()
        self.txt_admin_pin.setFixedHeight(36)
        self.txt_admin_pin.setEchoMode(QLineEdit.Password)
        self.txt_admin_pin.setStyleSheet(INPUT_QSS)
        self.txt_admin_pin.returnPressed.connect(self._verify_credentials)
        pin_col.addWidget(self.txt_admin_pin)
        creds_row.addLayout(pin_col, 1)

        layout.addLayout(creds_row)
        outer.addWidget(body, 1)

        btn_bar = QFrame()
        btn_bar.setObjectName("DispatchForceBtnBar")
        btn_bar.setStyleSheet(
            f"QFrame#DispatchForceBtnBar {{ background-color: #F8FAFC; border-top: 1px solid {BORDER_SUBTLE}; }}"
        )
        btn_box = QHBoxLayout(btn_bar)
        btn_box.setContentsMargins(16, 10, 16, 12)
        btn_box.setSpacing(10)
        btn_box.addStretch(1)

        self.btn_cancel = QPushButton()
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setFixedHeight(38)
        self.btn_cancel.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_cancel.clicked.connect(self.reject)
        btn_box.addWidget(self.btn_cancel)

        self.btn_authorize = QPushButton()
        self.btn_authorize.setIcon(get_duotone_icon("shield_admin_white", 16))
        self.btn_authorize.setIconSize(QSize(16, 16))
        self.btn_authorize.setCursor(Qt.PointingHandCursor)
        self.btn_authorize.setFixedHeight(38)
        self.btn_authorize.setStyleSheet(BON_ROUGE_CTA_QSS)
        self.btn_authorize.clicked.connect(self._verify_credentials)
        btn_box.addWidget(self.btn_authorize)
        outer.addWidget(btn_bar)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.adjustSize()
        fit_dialog_to_screen(self, center=True)
        QTimer.singleShot(30, self.txt_admin_pin.setFocus)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.dispatch_scan.force_modal.window_title"))
        self.lbl_header.setText(tr("desks.dispatch_scan.force_modal.header_title"))
        self.lbl_warn_desc.setText(tr("desks.dispatch_scan.force_modal.warn_desc"))
        self.lbl_cap_bon.setText(tr("desks.dispatch_scan.force_modal.lbl_bon"))
        disp_ord = f"\u2066{self._order_num}\u2069" if (is_rtl() and self._order_num) else self._order_num
        self.lbl_val_bon.setText(f"<b>{disp_ord}</b>")
        self.lbl_cap_client.setText(tr("desks.dispatch_scan.force_modal.lbl_client"))
        self.lbl_val_client.setText(f"<b>{self._client_name}</b>")
        self.lbl_cap_rem.setText(tr("desks.dispatch_scan.force_modal.lbl_remaining"))
        rem_txt = tr(
            "desks.dispatch_scan.force_modal.remaining_val",
            rem=self._remaining_units,
            total=self._total_units,
        )
        self.lbl_val_rem.setText(f"<b style='color:#B45309;'>{rem_txt}</b>")
        self.lbl_doc_type.setText(tr("desks.dispatch_scan.force_modal.lbl_doc_type"))
        self.btn_doc_sortie.setText(tr("desks.dispatch_scan.force_modal.doc_sortie"))
        self.lbl_reason.setText(tr("desks.dispatch_scan.force_modal.lbl_reason"))
        self.txt_reason.setPlaceholderText(tr("desks.dispatch_scan.force_modal.reason_placeholder"))
        self.lbl_admin_user.setText(tr("desks.dispatch_scan.force_modal.lbl_admin_user"))
        self.lbl_admin_pin.setText(tr("desks.dispatch_scan.force_modal.lbl_admin_pin"))
        self.txt_admin_pin.setPlaceholderText(tr("desks.dispatch_scan.force_modal.pin_placeholder"))
        self.btn_cancel.setText(tr("desks.dispatch_scan.force_modal.btn_cancel"))
        self.btn_authorize.setText(tr("desks.dispatch_scan.force_modal.btn_authorize"))

    @staticmethod
    def user_can_force_dispatch(user: Any) -> bool:
        if not isinstance(user, dict):
            return False
        return any(has_permission(user, key) for key in _FORCE_AUTH_PERM_KEYS)

    def _verify_credentials(self) -> None:
        secret = self.txt_admin_pin.text().strip()
        username = self.txt_admin_user.text().strip() or "admin"
        if not secret:
            QMessageBox.warning(
                self,
                tr("desks.dispatch_scan.force_modal.msg_required_title"),
                tr("desks.dispatch_scan.force_modal.msg_required_body"),
            )
            self.txt_admin_pin.setFocus()
            return

        if self.data_manager and hasattr(self.data_manager, "users"):
            try:
                user = self.data_manager.users.authenticate(username, secret)
            except Exception:
                user = None
            if user and self.user_can_force_dispatch(user):
                self.approved = True
                self.admin_user_id = int(user.get("User_ID") or 1)
                self.admin_secret = secret
                self.selected_doc_type = "BON_SORTIE"
                self.force_reason = self.txt_reason.text().strip() or tr("desks.dispatch_scan.force_modal.default_reason")
                self.accept()
                return

        QMessageBox.critical(
            self,
            tr("desks.dispatch_scan.force_modal.msg_denied_title"),
            tr("desks.dispatch_scan.force_modal.msg_denied_body"),
        )
        self.txt_admin_pin.clear()
        self.txt_admin_pin.setFocus()


class QuickTransporterDialog(QDialog):
    """Compact modal dialog to quickly create a new Transporter / Driver from Sortie Magasin."""

    def __init__(self, data_manager: Any = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("QuickTransporterDialog")
        self.data_manager = data_manager
        self.created_transporter: Optional[Dict[str, Any]] = None
        self.resize(420, 260)
        self.setMinimumSize(340, 220)
        self.setModal(True)
        self.setStyleSheet(
            f"QDialog#QuickTransporterDialog {{ background-color: {CARD_BG}; color: {TEXT_PRIMARY}; }}"
            "QDialog#QuickTransporterDialog QLabel { border: none; background: transparent; }"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        lbl_title = QLabel(tr("desks.dispatch_scan.quick_transporter_title"))
        lbl_title.setStyleSheet(f"font-size: 15px; font-weight: 800; color: {TEXT_PRIMARY};")
        root.addWidget(lbl_title)

        form = QFormLayout()
        form.setSpacing(10)

        self.txt_name = QLineEdit()
        self.txt_name.setFixedHeight(36)
        self.txt_name.setStyleSheet(INPUT_QSS)
        self.txt_name.setPlaceholderText(tr("desks.dispatch_scan.transporter_name_ph"))
        form.addRow(tr("desks.dispatch_scan.transporter_name_lbl"), self.txt_name)

        self.txt_phone = QLineEdit()
        self.txt_phone.setFixedHeight(36)
        self.txt_phone.setStyleSheet(INPUT_QSS)
        self.txt_phone.setPlaceholderText(tr("desks.dispatch_scan.transporter_phone_ph"))
        form.addRow(tr("desks.dispatch_scan.transporter_phone_lbl"), self.txt_phone)

        self.txt_vehicle = QLineEdit()
        self.txt_vehicle.setFixedHeight(36)
        self.txt_vehicle.setStyleSheet(INPUT_QSS)
        self.txt_vehicle.setPlaceholderText(tr("desks.dispatch_scan.transporter_vehicle_ph"))
        form.addRow(tr("desks.dispatch_scan.transporter_vehicle_lbl"), self.txt_vehicle)

        root.addLayout(form)
        root.addStretch(1)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        btn_cancel = QPushButton(tr("common.cancel"))
        btn_cancel.setFixedHeight(38)
        btn_cancel.setCursor(Qt.PointingHandCursor)
        btn_cancel.setStyleSheet(SLATE_OUTLINE_QSS)
        btn_cancel.clicked.connect(self.reject)
        btns.addWidget(btn_cancel)

        btns.addStretch(1)

        btn_save = QPushButton(tr("common.save"))
        btn_save.setIcon(get_duotone_icon("check_white", 15))
        btn_save.setIconSize(QSize(15, 15))
        btn_save.setFixedHeight(38)
        btn_save.setCursor(Qt.PointingHandCursor)
        btn_save.setStyleSheet(PRIMARY_CTA_QSS)
        btn_save.clicked.connect(self._save)
        btns.addWidget(btn_save)
        root.addLayout(btns)

        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        fit_dialog_to_screen(self)

    def _save(self) -> None:
        name = self.txt_name.text().strip()
        if not name:
            QMessageBox.warning(
                self,
                tr("desks.dispatch_scan.quick_transporter_title"),
                tr("desks.dispatch_scan.transporter_name_required"),
            )
            self.txt_name.setFocus()
            return
        phone = self.txt_phone.text().strip()
        vehicle = self.txt_vehicle.text().strip()
        try:
            if self.data_manager and hasattr(self.data_manager, "bonds") and hasattr(self.data_manager.bonds, "create_transporter"):
                self.created_transporter = self.data_manager.bonds.create_transporter(
                    full_name=name,
                    phone=phone,
                    vehicle_info=vehicle,
                )
            else:
                self.created_transporter = {
                    "Transporter_ID": 0,
                    "Full_Name": name,
                    "Phone": phone,
                    "Vehicle_Info": vehicle,
                }
            self.accept()
        except Exception as err:
            QMessageBox.critical(self, tr("desks.dispatch_scan.quick_transporter_title"), str(err))


class OrderDeliveryInfoDialog(QDialog):
    """Structured modal displaying full delivery agreement details and transporter assignment."""

    def __init__(
        self,
        order_data: Dict[str, Any],
        parent: Optional[QWidget] = None,
        data_manager=None,
        transporters_cache: Optional[List[Dict[str, Any]]] = None,
    ):
        super().__init__(parent)
        self.order_data = dict(order_data or {})
        self.data_manager = data_manager
        self._transporters_cache = list(transporters_cache or [])
        self.transporter_updated = False
        self.setModal(True)
        self.setMinimumWidth(480)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        ord_num = str(self.order_data.get("Order_Number") or f"#{self.order_data.get('Order_ID', '')}")
        self.setWindowTitle(tr("desks.dispatch.delivery_dialog_title", order_num=ord_num))
        self.setStyleSheet("QDialog { background-color: #FFFFFF; color: #0F172A; }")

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background-color: #F8FAFC; border: 1px solid {BORDER_SUBTLE}; border-radius: 8px; }}"
            "QLabel { border: none; background: transparent; }"
        )
        form = QFormLayout(card)
        form.setContentsMargins(14, 14, 14, 14)
        form.setSpacing(10)

        d_mode = str(self.order_data.get("Delivery_Mode") or "WITHOUT_DELIVERY").upper()
        is_with_deliv = (d_mode == "WITH_DELIVERY")
        d_payer = str(self.order_data.get("Delivery_Cost_Payer") or "").upper()
        d_sched = str(self.order_data.get("Delivery_Schedule_Type") or "").upper()
        d_req = str(self.order_data.get("Delivery_Requested_At") or "").strip()[:16]
        d_addr = str(self.order_data.get("Delivery_Address") or "").strip() if is_with_deliv else ""
        d_phone = str(self.order_data.get("Delivery_Phone") or "").strip()
        d_notes = str(self.order_data.get("Delivery_Notes") or "").strip()

        c_name = str(self.order_data.get("Client_Name") or tr("desks.dispatch.client_walkin")).strip()
        c_phone = str(self.order_data.get("Client_Phone") or "").strip()
        client_val = f"{c_name} ({c_phone})" if c_phone else c_name

        mode_val = tr("desks.dispatch.deliv_yes") if is_with_deliv else tr("desks.dispatch.deliv_no")
        addr_val = (d_addr or "—") if is_with_deliv else tr("desks.dispatch.sans_livraison")
        if is_with_deliv and d_phone and d_phone not in addr_val:
            addr_val = f"{addr_val} • {d_phone}" if addr_val != "—" else d_phone

        if is_with_deliv:
            payer_val = (
                tr("desks.order.delivery_payer_magasin")
                if d_payer == "MAGASIN"
                else (tr("desks.order.delivery_payer_client") if d_payer == "CLIENT" else "—")
            )
            on_call_val = (
                tr("desks.dispatch.deliv_on_call_yes")
                if d_sched == "ON_CALL"
                else (
                    tr("desks.dispatch.deliv_on_store_call_yes")
                    if d_sched == "ON_STORE_CALL"
                    else (tr("desks.dispatch.deliv_on_call_no") if d_sched == "DATETIME" else "—")
                )
            )
            if d_sched == "ON_CALL":
                time_val = tr("desks.order.delivery_on_call_short")
            elif d_sched == "ON_STORE_CALL":
                time_val = tr("desks.order.delivery_on_store_call_short")
            else:
                time_val = d_req or "—"
        else:
            payer_val = "—"
            on_call_val = "—"
            time_val = "—"

        rows = [
            (tr("desks.dispatch.deliv_lbl_client"), client_val, "#0F172A"),
            (tr("desks.dispatch.deliv_lbl_agreed"), mode_val, "#065F5B" if is_with_deliv else "#64748B"),
            (tr("desks.dispatch.deliv_lbl_address"), addr_val, "#0F172A"),
            (tr("desks.dispatch.deliv_lbl_payer"), payer_val, "#0F172A"),
            (tr("desks.dispatch.deliv_lbl_on_call"), on_call_val, "#0F172A"),
            (tr("desks.dispatch.deliv_lbl_time"), time_val, "#0F172A"),
            (tr("desks.dispatch.deliv_lbl_notes"), d_notes or "—", "#475569"),
        ]
        for lbl_txt, val_txt, color in rows:
            k_lbl = QLabel(lbl_txt)
            k_lbl.setStyleSheet("font-size: 12.5px; font-weight: 700; color: #475569;")
            v_lbl = QLabel(val_txt)
            v_lbl.setWordWrap(True)
            v_lbl.setStyleSheet(f"font-size: 12.5px; font-weight: 700; color: {color};")
            form.addRow(k_lbl, v_lbl)

        # Inline Transporter selector inside dialog (eliminates permanent table-row QComboBox clutter)
        self.cbo_transporter = QComboBox()
        self.cbo_transporter.setFixedHeight(32)
        self.cbo_transporter.setStyleSheet(INPUT_QSS)
        self.cbo_transporter.addItem(tr("desks.dispatch_scan.transporter_none"), None)
        cur_tid = self.order_data.get("Transporter_ID")
        cur_tname = str(self.order_data.get("Transporter_Name") or "").strip()
        cur_tphone = str(self.order_data.get("Transporter_Phone") or "").strip()
        matched_idx = 0
        for t_row in self._transporters_cache:
            t_lbl = str(t_row.get("Full_Name") or "").strip()
            t_ph = str(t_row.get("Phone") or "").strip()
            if t_ph:
                t_lbl = f"{t_lbl} ({t_ph})"
            self.cbo_transporter.addItem(t_lbl, t_row)
            idx = self.cbo_transporter.count() - 1
            if cur_tid and t_row.get("Transporter_ID") == cur_tid:
                matched_idx = idx
            elif not matched_idx and cur_tname and str(t_row.get("Full_Name") or "").strip().lower() == cur_tname.lower():
                matched_idx = idx
        if matched_idx == 0 and cur_tname:
            fb_lbl = f"{cur_tname} ({cur_tphone})" if cur_tphone else cur_tname
            self.cbo_transporter.addItem(fb_lbl, {"Transporter_ID": cur_tid, "Full_Name": cur_tname, "Phone": cur_tphone})
            matched_idx = self.cbo_transporter.count() - 1
        self.cbo_transporter.setCurrentIndex(matched_idx)

        k_tr = QLabel(tr("desks.dispatch.deliv_lbl_transporter"))
        k_tr.setStyleSheet("font-size: 12.5px; font-weight: 700; color: #475569;")
        form.addRow(k_tr, self.cbo_transporter)

        root.addWidget(card)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        if self.data_manager is not None and hasattr(self.data_manager, "bonds"):
            self.btn_save_transporter = QPushButton(tr("desks.dispatch.btn_save_transporter"))
            self.btn_save_transporter.setFixedHeight(34)
            self.btn_save_transporter.setCursor(Qt.PointingHandCursor)
            self.btn_save_transporter.setStyleSheet(PRIMARY_CTA_QSS)
            self.btn_save_transporter.clicked.connect(self._save_and_close)
            btn_row.addWidget(self.btn_save_transporter)
        btn_close = QPushButton(tr("desks.order_bons.btn_close"))
        btn_close.setFixedHeight(34)
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.setStyleSheet(SLATE_OUTLINE_QSS if (self.data_manager is not None and hasattr(self.data_manager, "bonds")) else PRIMARY_CTA_QSS)
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_close)
        root.addLayout(btn_row)

    def _save_and_close(self) -> None:
        order_id = self.order_data.get("Order_ID")
        sel = self.cbo_transporter.currentData() if hasattr(self, "cbo_transporter") else None
        t_id = sel.get("Transporter_ID") if isinstance(sel, dict) else None
        t_name = str(sel.get("Full_Name") or "").strip() if isinstance(sel, dict) else None
        t_phone = str(sel.get("Phone") or "").strip() if isinstance(sel, dict) else None
        if order_id and self.data_manager and hasattr(self.data_manager, "bonds") and hasattr(self.data_manager.bonds, "assign_transporter_to_bon"):
            try:
                uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                self.data_manager.bonds.assign_transporter_to_bon(
                    order_id=int(order_id),
                    transporter_id=t_id,
                    transporter_name=t_name,
                    transporter_phone=t_phone,
                    user_id=uid,
                    exit_bond_id=self.order_data.get("Exit_Bond_ID"),
                    allow_clear=True,
                )
                self.transporter_updated = True
            except Exception as err:
                QMessageBox.warning(self, tr("common.error"), str(err))
                return
        self.accept()
