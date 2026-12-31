# -*- coding: utf-8 -*-
"""VersementDialog for recording real client wallet deposits at Caisse."""

from decimal import Decimal
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QCompleter, QDialog, QDoubleSpinBox, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money
from ui.icons import get_duotone_icon
from ._constants import _resolve_active_cash_session_id, logger

class VersementDialog(QDialog):
    """Dialogue modal d'enregistrement d'un versement espèces client (Caisse physique)."""

    def __init__(
        self,
        data_manager: Any = None,
        default_client_id: Optional[int] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.default_client_id = default_client_id
        self.result_data: Optional[Dict[str, Any]] = None
        self._wallet_info: Dict[str, Any] = {
            "current_balance": 0.0,
            "real_deposit_balance": 0.0,
            "virtual_credit_balance": 0.0,
        }
        self.resize(560, 640)
        self.setMinimumSize(460, 600)
        self._unpaid_bons: List[Dict[str, Any]] = []
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self._load_clients()

    def _init_ui(self) -> None:
        self.setStyleSheet("""
            QDialog {
                background-color: #FFFFFF;
                color: #1E293B;
            }
            QLabel {
                border: none;
                background: transparent;
                font-family: 'Segoe UI', -apple-system, sans-serif;
            }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(8)

        self.lbl_hdr_title = QLabel()
        self.lbl_hdr_title.setStyleSheet("font-size: 15px; font-weight: 800; color: #007572;")
        layout.addWidget(self.lbl_hdr_title)

        # Client Selection Box
        self.lbl_client_title = QLabel()
        self.lbl_client_title.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        layout.addWidget(self.lbl_client_title)

        self.cbo_client = QComboBox()
        self.cbo_client.setEditable(True)
        self.cbo_client.setFixedHeight(36)
        self.cbo_client.setStyleSheet("""
            QComboBox {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 5px;
                padding: 4px 10px;
                font-size: 12px;
                color: #1E293B;
            }
            QComboBox:focus {
                border-color: #007572;
            }
        """)
        self.cbo_client.currentIndexChanged.connect(self._on_client_changed)
        client_row = QHBoxLayout()
        client_row.setContentsMargins(0, 0, 0, 0)
        client_row.setSpacing(6)
        client_row.addWidget(self.cbo_client, 1)

        self.btn_quick_add_client = QPushButton(tr("desks.caisse.versement_dialog.btn_quick_add_client"))
        self.btn_quick_add_client.setCursor(Qt.PointingHandCursor)
        self.btn_quick_add_client.setFixedHeight(36)
        self.btn_quick_add_client.setToolTip(tr("desks.caisse.versement_dialog.btn_quick_add_client_tip"))
        self.btn_quick_add_client.setStyleSheet(
            "QPushButton { background:#F0FDFA; color:#0F766E; border:1.5px solid #5EEAD4; "
            "border-radius:6px; padding:0 12px; font-size:12px; font-weight:800; }"
            "QPushButton:hover { background:#CCFBF1; border-color:#14B8A6; }"
        )
        self.btn_quick_add_client.clicked.connect(self._open_quick_add_client)
        client_row.addWidget(self.btn_quick_add_client)
        layout.addLayout(client_row)

        self.lbl_no_client_warn = QLabel()
        self.lbl_no_client_warn.setStyleSheet("font-size: 11px; color: #DC2626; font-weight: 600;")
        self.lbl_no_client_warn.setVisible(False)
        layout.addWidget(self.lbl_no_client_warn)

        # Current Client Wallet Balance Card (scoped by objectName)
        self.wallet_card = QFrame()
        self.wallet_card.setObjectName("VersementWalletCard")
        self.wallet_card.setStyleSheet("""
            QFrame#VersementWalletCard {
                background-color: #F0FDFA;
                border: 1px solid #BCE3DC;
                border-radius: 6px;
            }
            QFrame#VersementWalletCard QLabel { border: none; background: transparent; }
        """)
        w_layout = QVBoxLayout(self.wallet_card)
        w_layout.setContentsMargins(12, 8, 12, 8)
        w_layout.setSpacing(2)

        self.lbl_current_bal = QLabel()
        self.lbl_current_bal.setStyleSheet("font-size: 12px; font-weight: 700; color: #007572;")
        self.lbl_sub_bal = QLabel()
        self.lbl_sub_bal.setStyleSheet("font-size: 11px; color: #64748B;")
        w_layout.addWidget(self.lbl_current_bal)
        w_layout.addWidget(self.lbl_sub_bal)
        layout.addWidget(self.wallet_card)

        # Amount Input
        self.lbl_amt_title = QLabel()
        self.lbl_amt_title.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        layout.addWidget(self.lbl_amt_title)

        self.spin_amount = QDoubleSpinBox()
        self.spin_amount.setRange(1.0, 100000000.0)
        self.spin_amount.setDecimals(2)
        self.spin_amount.setValue(10000.0)
        self.spin_amount.setSingleStep(1000.0)
        self.spin_amount.setFixedHeight(38)
        self.spin_amount.setGroupSeparatorShown(True)
        self.spin_amount.setStyleSheet("""
            QDoubleSpinBox {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 5px;
                padding: 4px 10px;
                font-size: 15px;
                font-weight: 800;
                color: #007572;
            }
            QDoubleSpinBox:focus {
                border-color: #007572;
            }
        """)
        self.spin_amount.valueChanged.connect(self._recalc_projected)
        layout.addWidget(self.spin_amount)

        # Payment Method Selector (Cash / BaridiMob / CIB / CCP / Bank / Chèque)
        self.lbl_meth = QLabel(tr("desks.caisse.versement_dialog.lbl_pay_method"))
        self.lbl_meth.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        layout.addWidget(self.lbl_meth)

        self.cmb_method = QComboBox()
        self.cmb_method.setFixedHeight(36)
        _icon_map = {
            "cash": "pay_cash",
            "baridimob": "pay_baridimob",
            "tpe": "pay_tpe",
            "cib": "pay_tpe",
            "ccp": "pay_ccp",
            "bank": "treasury",
            "cheque": "statement",
        }
        _loaded_treasury = False
        try:
            db_obj = getattr(self.data_manager, "db", None) if self.data_manager else None
            if db_obj and hasattr(db_obj, "get_db_connection"):
                with db_obj.get_db_connection() as _conn:
                    _cur = _conn.cursor(dictionary=True)
                    _cur.execute(
                        "SELECT Account_Code, Account_Type, Account_Name "
                        "FROM treasury_accounts WHERE Is_Active = 1 "
                        "ORDER BY Sort_Order ASC, Account_ID ASC"
                    )
                    _accs = _cur.fetchall() or []
                    _cur.close()
                for _a in _accs:
                    _atype = str(_a.get("Account_Type") or _a.get("Account_Code") or "").strip().lower()
                    _aname = str(_a.get("Account_Name") or _a.get("Account_Code") or "").strip()
                    _ico_name = _icon_map.get(_atype, "pay_tpe")
                    _val = "CASH" if _atype == "cash" else _aname
                    if _aname:
                        self.cmb_method.addItem(get_duotone_icon(_ico_name, 16), _aname, _val)
                _loaded_treasury = self.cmb_method.count() > 0
        except Exception:
            _loaded_treasury = False
        if not _loaded_treasury:
            for _ico_name, _lbl, _code in (
                ("pay_cash", "Cash (Espèces)", "CASH"),
                ("pay_baridimob", "BaridiMob", "BaridiMob"),
                ("pay_tpe", "TPE", "TPE"),
                ("pay_ccp", "CCP", "CCP"),
            ):
                self.cmb_method.addItem(get_duotone_icon(_ico_name, 16), _lbl, _code)
        self.cmb_method.setStyleSheet(
            "QComboBox { background:#FFFFFF; border:1.5px solid #CBD5E1; border-radius:6px; "
            "padding:0 10px; font-size:12.5px; font-weight:700; color:#0F172A; }"
            "QComboBox:focus { border-color:#007572; }"
        )
        layout.addWidget(self.cmb_method)

        # Single unified allocation choice: Keep in Portefeuille OR allocate to an unpaid Bon
        alloc_card = QFrame()
        alloc_card.setObjectName("VersementAllocCard")
        alloc_card.setMinimumHeight(76)
        alloc_card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        alloc_card.setStyleSheet("""
            QFrame#VersementAllocCard {
                background-color: #F8FAFC;
                border: 1.5px solid #CBD5E1;
                border-radius: 7px;
            }
            QFrame#VersementAllocCard QLabel { border: none; background: transparent; }
        """)
        al_lay = QVBoxLayout(alloc_card)
        al_lay.setContentsMargins(10, 8, 10, 10)
        al_lay.setSpacing(6)

        self.lbl_alloc_title = QLabel()
        self.lbl_alloc_title.setStyleSheet("font-size: 12px; font-weight: 800; color: #0F172A;")
        al_lay.addWidget(self.lbl_alloc_title)

        self.cmb_alloc_bon = QComboBox()
        self.cmb_alloc_bon.setObjectName("CmbVersementAllocBon")
        self.cmb_alloc_bon.setFixedHeight(36)
        self.cmb_alloc_bon.setStyleSheet(
            "QComboBox#CmbVersementAllocBon { background:#FFFFFF; border:1.5px solid #94A3B8; border-radius:6px; "
            "padding:0 10px; font-size:12px; font-weight:700; color:#0F172A; }"
            "QComboBox#CmbVersementAllocBon:focus { border-color:#007572; }"
        )
        self.cmb_alloc_bon.currentIndexChanged.connect(self._recalc_projected)
        al_lay.addWidget(self.cmb_alloc_bon)
        layout.addWidget(alloc_card)

        # Notes / Reference
        self.lbl_notes_title = QLabel()
        self.lbl_notes_title.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        layout.addWidget(self.lbl_notes_title)

        self.txt_notes = QLineEdit(tr("desks.caisse.versement_dialog.default_notes"))
        self.txt_notes.setFixedHeight(34)
        self.txt_notes.setStyleSheet("""
            QLineEdit {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 5px;
                padding: 4px 10px;
                font-size: 12px;
                color: #1E293B;
            }
            QLineEdit:focus {
                border-color: #007572;
            }
        """)
        layout.addWidget(self.txt_notes)

        # Projected Balance Preview
        self.lbl_projected = QLabel()
        self.lbl_projected.setStyleSheet("""
            font-size: 12px;
            font-weight: 700;
            color: #0F766E;
            padding: 4px 0;
        """)
        layout.addWidget(self.lbl_projected)

        self.chk_print_receipt = QCheckBox()
        self.chk_print_receipt.setChecked(True)
        self.chk_print_receipt.setCursor(Qt.PointingHandCursor)
        self.chk_print_receipt.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #334155;")
        layout.addWidget(self.chk_print_receipt)

        layout.addStretch()

        # Action Buttons
        btn_box = QHBoxLayout()
        btn_box.setSpacing(10)

        self.btn_cancel = QPushButton()
        self.btn_cancel.setFixedHeight(40)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #64748B;
                border: 1px solid #CBD5E1;
                border-radius: 5px;
                font-weight: 700;
                font-size: 12px;
                padding: 0 16px;
            }
            QPushButton:hover { background-color: #F1F5F9; }
        """)
        self.btn_cancel.clicked.connect(self.reject)
        btn_box.addWidget(self.btn_cancel)

        self.btn_confirm = QPushButton()
        self.btn_confirm.setFixedHeight(40)
        self.btn_confirm.setCursor(Qt.PointingHandCursor)
        self.btn_confirm.setStyleSheet("""
            QPushButton {
                background-color: #007572;
                color: #FFFFFF;
                border: none;
                border-radius: 5px;
                font-weight: 800;
                font-size: 13px;
                padding: 0 20px;
            }
            QPushButton:hover { background-color: #005F5C; }
            QPushButton:disabled { background-color: #CBD5E1; color: #94A3B8; }
        """)
        self.btn_confirm.clicked.connect(self._on_confirm_versement)
        btn_box.addWidget(self.btn_confirm, 1)

        layout.addLayout(btn_box)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.caisse.versement_dialog.window_title"))
        self.lbl_hdr_title.setText(tr("desks.caisse.versement_dialog.header_title"))
        self.lbl_client_title.setText(tr("desks.caisse.versement_dialog.lbl_client"))
        if hasattr(self, "btn_quick_add_client"):
            self.btn_quick_add_client.setText(tr("desks.caisse.versement_dialog.btn_quick_add_client"))
            self.btn_quick_add_client.setToolTip(tr("desks.caisse.versement_dialog.btn_quick_add_client_tip"))
        if hasattr(self, "lbl_meth"):
            self.lbl_meth.setText(tr("desks.caisse.versement_dialog.lbl_pay_method"))
        if hasattr(self, "lbl_alloc_title"):
            self.lbl_alloc_title.setText(tr("desks.caisse.versement_dialog.lbl_alloc_title"))
        if hasattr(self, "chk_print_receipt"):
            self.chk_print_receipt.setText(tr("desks.caisse.versement_dialog.chk_print_receipt"))
        if hasattr(self, "cmb_alloc_bon") and self.cmb_alloc_bon.count() > 0 and self.cmb_alloc_bon.itemData(0) is None:
            self.cmb_alloc_bon.setItemText(0, tr("desks.caisse.versement_dialog.alloc_free_option"))
        self.lbl_no_client_warn.setText(tr("desks.caisse.versement_dialog.lbl_no_client_warn"))
        self.lbl_amt_title.setText(tr("desks.caisse.versement_dialog.lbl_amount"))
        self.spin_amount.setSuffix(tr("desks.caisse.versement_dialog.suffix_da"))
        self.lbl_notes_title.setText(tr("desks.caisse.versement_dialog.lbl_notes"))
        self.btn_cancel.setText(tr("desks.caisse.versement_dialog.btn_cancel"))
        self.btn_confirm.setText(tr("desks.caisse.versement_dialog.btn_confirm"))
        cur_tot = float(self._wallet_info.get("current_balance") or 0.0)
        cur_real = float(self._wallet_info.get("real_deposit_balance") or 0.0)
        cur_virt = float(self._wallet_info.get("virtual_credit_balance") or 0.0)
        self.lbl_current_bal.setText(
            tr("desks.caisse.versement_dialog.lbl_current_bal", amount=format_money(cur_tot))
        )
        self.lbl_sub_bal.setText(
            tr(
                "desks.caisse.versement_dialog.lbl_sub_bal",
                real=format_money(cur_real),
                virt=format_money(cur_virt),
            )
        )
        self._recalc_projected()

    def _load_clients(self) -> None:
        clients = []
        if self.data_manager and hasattr(self.data_manager, "clients"):
            try:
                if hasattr(self.data_manager.clients, "get_all_clients"):
                    clients = self.data_manager.clients.get_all_clients() or []
                elif hasattr(self.data_manager.clients, "get_all_clients_with_balances"):
                    clients = self.data_manager.clients.get_all_clients_with_balances() or []
            except Exception as err:
                logger.error(f"Error loading clients for versement: {err}")

        self.cbo_client.blockSignals(True)
        self.cbo_client.clear()

        if not clients:
            self.lbl_no_client_warn.setVisible(True)
            self.btn_confirm.setEnabled(False)
            self.cbo_client.blockSignals(False)
            return

        self.lbl_no_client_warn.setVisible(False)
        self.btn_confirm.setEnabled(True)

        target_idx = 0
        added_idx = 0
        for c in clients:
            cid = c.get("Client_ID") or c.get("id")
            if cid is None:
                continue
            name = str(c.get("Client_Name") or f"Client #{cid}")
            _nlow = name.strip().lower()
            if any(tok in _nlow for tok in ("comptoir", "passager", "عابر")):
                continue
            phone = c.get("Phone") or c.get("Phone_Number") or ""
            disp = f"{name} (ID: {cid})" + (f" - {phone}" if phone else "")
            self.cbo_client.addItem(disp, int(cid))
            if self.default_client_id and int(cid) == int(self.default_client_id):
                target_idx = added_idx
            added_idx += 1

        if added_idx == 0:
            self.lbl_no_client_warn.setVisible(True)
            self.btn_confirm.setEnabled(False)

        completer = QCompleter(self.cbo_client.model(), self.cbo_client)
        completer.setFilterMode(Qt.MatchContains)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.cbo_client.setCompleter(completer)

        if self.cbo_client.count() > 0:
            self.cbo_client.setCurrentIndex(target_idx)
        self.cbo_client.blockSignals(False)

        self._on_client_changed()

    def _open_quick_add_client(self) -> None:
        from ..quick_client_dialog import QuickClientDialog
        dlg = QuickClientDialog(data_manager=self.data_manager, parent=self)
        if dlg.exec() == QDialog.Accepted and getattr(dlg, "created_client", None):
            new_cid = int(dlg.created_client.get("Client_ID") or 0)
            self._load_clients()
            if new_cid > 0:
                idx = self.cbo_client.findData(new_cid)
                if idx >= 0:
                    self.cbo_client.setCurrentIndex(idx)
                    self._on_client_changed()

    def _on_client_changed(self) -> None:
        cid = self.cbo_client.currentData()
        if not cid:
            self._wallet_info = {"current_balance": 0.0, "real_deposit_balance": 0.0, "virtual_credit_balance": 0.0}
            self.lbl_current_bal.setText(
                tr("desks.caisse.versement_dialog.lbl_current_bal", amount=format_money(0.0))
            )
            self.lbl_sub_bal.setText(
                tr(
                    "desks.caisse.versement_dialog.lbl_sub_bal",
                    real=format_money(0.0),
                    virt=format_money(0.0),
                )
            )
            self._recalc_projected()
            return

        if self.data_manager and hasattr(self.data_manager, "bonds"):
            try:
                self._wallet_info = self.data_manager.bonds.get_client_wallet(int(cid)) or {}
            except Exception as err:
                logger.error(f"Error fetching wallet for client #{cid}: {err}")
                self._wallet_info = {"current_balance": 0.0, "real_deposit_balance": 0.0, "virtual_credit_balance": 0.0}

        cur_tot = float(self._wallet_info.get("current_balance") or 0.0)
        cur_real = float(self._wallet_info.get("real_deposit_balance") or 0.0)
        cur_virt = float(self._wallet_info.get("virtual_credit_balance") or 0.0)

        self.lbl_current_bal.setText(
            tr("desks.caisse.versement_dialog.lbl_current_bal", amount=format_money(cur_tot))
        )
        self.lbl_sub_bal.setText(
            tr(
                "desks.caisse.versement_dialog.lbl_sub_bal",
                real=format_money(cur_real),
                virt=format_money(cur_virt),
            )
        )
        self._load_unpaid_bons_for_client(int(cid))
        self._recalc_projected()

    def _load_unpaid_bons_for_client(self, client_id: int) -> None:
        self._unpaid_bons = []
        if not hasattr(self, "cmb_alloc_bon"):
            return
        self.cmb_alloc_bon.blockSignals(True)
        self.cmb_alloc_bon.clear()
        self.cmb_alloc_bon.addItem(tr("desks.caisse.versement_dialog.alloc_free_option"), None)
        try:
            if (
                self.data_manager
                and hasattr(self.data_manager, "bonds")
                and hasattr(self.data_manager.bonds, "get_caisse_recent_bons")
            ):
                all_b = self.data_manager.bonds.get_caisse_recent_bons(limit=200) or []
                for b in all_b:
                    if int(b.get("Client_ID") or 0) != int(client_id):
                        continue
                    rem = float(b.get("Amount_Remaining_Credit") or 0.0)
                    st = str(b.get("Status") or "").upper()
                    if st == "CANCELLED" or rem <= 0.01:
                        continue
                    self._unpaid_bons.append(b)
                    b_num = str(b.get("Order_Number") or f"#{b.get('Order_ID')}")
                    self.cmb_alloc_bon.addItem(
                        tr(
                            "desks.caisse.versement_dialog.alloc_bon_option",
                            order_num=b_num,
                            remaining=format_money(rem),
                        ),
                        int(b.get("Order_ID") or 0),
                    )
        except Exception as err:
            logger.debug(f"Could not load client unpaid bons: {err}")
        self.cmb_alloc_bon.blockSignals(False)

    def _recalc_projected(self) -> None:
        amt = float(self.spin_amount.value())
        cur_tot = float(self._wallet_info.get("current_balance") or 0.0)
        sel_oid = self.cmb_alloc_bon.currentData() if hasattr(self, "cmb_alloc_bon") else None
        if sel_oid:
            bon = next((b for b in self._unpaid_bons if int(b.get("Order_ID") or 0) == int(sel_oid)), None)
            if bon is not None:
                rem = max(0.0, float(bon.get("Amount_Remaining_Credit") or 0.0))
                b_num = str(bon.get("Order_Number") or f"#{sel_oid}")
                pay_to_bon = min(amt, rem)
                surplus = max(0.0, amt - rem)
                self.lbl_projected.setText(
                    tr(
                        "desks.caisse.versement_dialog.lbl_projected_alloc",
                        paid=format_money(pay_to_bon),
                        order_num=b_num,
                        surplus=format_money(surplus),
                    )
                )
                return
        proj = cur_tot + amt
        self.lbl_projected.setText(
            tr("desks.caisse.versement_dialog.lbl_projected", amount=format_money(proj))
        )

    def _on_confirm_versement(self) -> None:
        cid = self.cbo_client.currentData()
        if not cid:
            QMessageBox.warning(
                self,
                tr("desks.caisse.versement_dialog.msg_client_req_title"),
                tr("desks.caisse.versement_dialog.msg_client_req_body"),
            )
            return

        _sel_txt = str(self.cbo_client.currentText() or "").strip().lower()
        if any(tok in _sel_txt for tok in ("comptoir", "passager", "عابر")):
            QMessageBox.warning(
                self,
                tr("desks.caisse.versement_dialog.blocked_comptoir_title"),
                tr("desks.caisse.versement_dialog.blocked_comptoir_deposit_body"),
            )
            return

        amt = Decimal(str(self.spin_amount.value())).quantize(Decimal("0.01"))
        if amt <= Decimal("0.00"):
            QMessageBox.warning(
                self,
                tr("desks.caisse.versement_dialog.msg_invalid_amt_title"),
                tr("desks.caisse.versement_dialog.msg_invalid_amt_body"),
            )
            return

        notes = self.txt_notes.text().strip() or tr("desks.caisse.versement_dialog.default_notes")

        pay_method = str(self.cmb_method.currentData() or "CASH") if hasattr(self, "cmb_method") else "CASH"
        try:
            if self.data_manager and hasattr(self.data_manager, "bonds"):
                uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                res = self.data_manager.bonds.record_real_versement(
                    client_id=int(cid),
                    amount_cash=amt,
                    cashier_user_id=uid,
                    cash_session_id=_resolve_active_cash_session_id(self.data_manager, uid),
                    notes=notes,
                    payment_method=pay_method,
                )
                sel_oid = self.cmb_alloc_bon.currentData() if hasattr(self, "cmb_alloc_bon") else None
                if sel_oid and hasattr(self.data_manager.bonds, "add_payment_to_bon"):
                    bon = next((b for b in self._unpaid_bons if int(b.get("Order_ID") or 0) == int(sel_oid)), None)
                    rem_dec = Decimal(str((bon or {}).get("Amount_Remaining_Credit") or amt)).quantize(Decimal("0.01"))
                    alloc_amt = min(amt, rem_dec) if rem_dec > Decimal("0.00") else amt
                    if alloc_amt > Decimal("0.00"):
                        self.data_manager.bonds.add_payment_to_bon(
                            order_id=int(sel_oid),
                            amount=alloc_amt,
                            payment_method=pay_method,
                            notes=f"[Portefeuille] {notes}",
                            user_id=uid,
                            cash_session_id=_resolve_active_cash_session_id(self.data_manager, uid),
                        )
                        res["allocated_order_id"] = int(sel_oid)
                        res["allocated_amount"] = float(alloc_amt)
                try:
                    from database.money_audit_manager import log_money_event
                    log_money_event(
                        "VERSEMENT",
                        f"إيداع محفظة زبون ({self.cmb_method.currentText() if hasattr(self, 'cmb_method') else pay_method})",
                        severity="INFO",
                        ref_doc=f"CLIENT#{cid}",
                        client_or_entity=self.cbo_client.currentText(),
                        amount_after=float(amt),
                        details=notes,
                        user_id=uid,
                    )
                except Exception:
                    pass
            else:
                cur_tot = float(self._wallet_info.get("current_balance") or 0.0)
                res = {
                    "success": True,
                    "client_id": int(cid),
                    "deposit_amount": float(amt),
                    "new_wallet_balance": cur_tot + float(amt),
                }

            if hasattr(self, "chk_print_receipt") and self.chk_print_receipt.isChecked():
                try:
                    from ui.widgets.appliance_desks.versement_receipt_pdf import export_versement_receipt_pdf
                    sel_oid = res.get("allocated_order_id")
                    alloc_num = ""
                    if sel_oid:
                        bon = next((b for b in self._unpaid_bons if int(b.get("Order_ID") or 0) == int(sel_oid)), None)
                        alloc_num = str((bon or {}).get("Order_Number") or f"#{sel_oid}")
                    prev_bal = float(self._wallet_info.get("current_balance") or 0.0)
                    new_bal = float(res.get("new_wallet_balance") or (prev_bal + float(amt)))
                    export_versement_receipt_pdf(
                        client_name=self.cbo_client.currentText(),
                        client_id=int(cid),
                        amount=float(amt),
                        payment_method=pay_method,
                        prev_balance=prev_bal,
                        new_balance=new_bal,
                        notes=notes,
                        allocated_order_num=alloc_num,
                        allocated_amount=float(res.get("allocated_amount") or 0.0),
                        open_after=True,
                    )
                except Exception as pr_err:
                    logger.warning(f"Versement receipt PDF failed: {pr_err}")

            self.result_data = res
            self.accept()
        except Exception as err:
            logger.error(f"Error in versement dialog: {err}")
            QMessageBox.critical(self, tr("desks.caisse.versement_dialog.msg_error_title"), str(err))
