# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/quick_client_dialog.py
=================================================
Fast modal dialog to register new retail or wholesale clients on-the-fly directly
from the Order Desk (Bureau des Commandes) without navigating away.
Aligned with the StockLam #007572 visual theme and design standards.
"""

from typing import Any, Dict, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from i18n import get_translator, is_rtl, tr
from ui.icons import get_duotone_icon
from .jijel_locations import JijelLocationPicker


class QuickClientDialog(QDialog):
    """Sleek modal dialog for creating a client in seconds directly from Order Desk."""

    def __init__(self, data_manager=None, parent=None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.created_client: Optional[Dict[str, Any]] = None
        self.setMinimumWidth(340)
        self.resize(440, 320)
        self.setModal(True)
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _init_ui(self) -> None:
        self.setObjectName("QuickClientDialog")
        self.setStyleSheet("""
            QDialog#QuickClientDialog {
                background-color: #FFFFFF;
            }
            QDialog#QuickClientDialog QLabel {
                font-size: 12px;
                font-weight: 600;
                color: #2C3E50;
                border: none;
                background: transparent;
            }
            QDialog#QuickClientDialog QLineEdit,
            QDialog#QuickClientDialog QComboBox {
                background-color: #FFFFFF;
                border: 1px solid #CED4DA;
                border-radius: 4px;
                padding: 4px 10px;
                font-size: 12px;
                color: #2C3E50;
                min-height: 28px;
            }
            QLineEdit:focus, QComboBox:focus {
                border: 1.5px solid #007572;
                background-color: #FFFFFF;
            }
            QPushButton#SaveBtn {
                background-color: #007572;
                color: #FFFFFF;
                font-weight: 700;
                font-size: 12px;
                border: none;
                border-radius: 4px;
                padding: 6px 18px;
                min-height: 32px;
            }
            QPushButton#SaveBtn:hover {
                background-color: #005A57;
            }
            QPushButton#SaveBtn:pressed {
                background-color: #003D3A;
            }
            QPushButton#CancelBtn {
                background-color: #FFFFFF;
                color: #495057;
                font-weight: 600;
                font-size: 12px;
                border: 1px solid #CED4DA;
                border-radius: 4px;
                padding: 6px 16px;
                min-height: 32px;
            }
            QPushButton#CancelBtn:hover {
                background-color: #F8FAFC;
                border-color: #ADB5BD;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        # Header with icon
        header_layout = QHBoxLayout()
        header_layout.setSpacing(8)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(get_duotone_icon("users", 20).pixmap(20, 20))
        header_layout.addWidget(icon_lbl)

        self.title_lbl = QLabel()
        self.title_lbl.setStyleSheet("font-size: 14px; font-weight: 800; color: #007572;")
        header_layout.addWidget(self.title_lbl)
        header_layout.addStretch()
        layout.addLayout(header_layout)

        # Form fields grid
        form_grid = QGridLayout()
        form_grid.setVerticalSpacing(10)
        form_grid.setHorizontalSpacing(10)

        # 1. Nom
        self.lbl_name = QLabel()
        form_grid.addWidget(self.lbl_name, 0, 0)
        self.txt_name = QLineEdit()
        form_grid.addWidget(self.txt_name, 0, 1)

        # 2. Téléphone 1
        self.lbl_phone = QLabel()
        form_grid.addWidget(self.lbl_phone, 1, 0)
        self.txt_phone = QLineEdit()
        self.txt_phone.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.txt_phone.setAlignment(Qt.AlignLeading | Qt.AlignVCenter)
        form_grid.addWidget(self.txt_phone, 1, 1)

        # 2b. Téléphone 2 (optionnel)
        self.lbl_phone_2 = QLabel()
        form_grid.addWidget(self.lbl_phone_2, 2, 0)
        self.txt_phone_2 = QLineEdit()
        self.txt_phone_2.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.txt_phone_2.setAlignment(Qt.AlignLeading | Qt.AlignVCenter)
        self.txt_phone_2.setPlaceholderText("05 / 06 / 07 ...")
        form_grid.addWidget(self.txt_phone_2, 2, 1)

        # 3. Commune du client (Commune uniquement)
        self.lbl_address = QLabel()
        form_grid.addWidget(self.lbl_address, 3, 0)
        self.address_picker = JijelLocationPicker(self, commune_only=True)
        self.txt_address = self.address_picker.line_edit
        form_grid.addWidget(self.address_picker, 3, 1)

        # 4. Catégorie Tarifaire
        self.lbl_tier = QLabel()
        form_grid.addWidget(self.lbl_tier, 4, 0)
        self.cbo_tier = QComboBox()
        self.cbo_tier.addItem("", "Prix_1")
        self.cbo_tier.addItem("", "Prix_2")
        self.cbo_tier.addItem("", "Prix_3")
        self.cbo_tier.addItem("", "Prix_4")
        form_grid.addWidget(self.cbo_tier, 4, 1)

        layout.addLayout(form_grid)

        # Action Buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.btn_cancel = QPushButton()
        self.btn_cancel.setObjectName("CancelBtn")
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.reject)
        btn_layout.addWidget(self.btn_cancel)

        self.btn_save = QPushButton()
        self.btn_save.setObjectName("SaveBtn")
        self.btn_save.setIcon(get_duotone_icon("users", 14))
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.clicked.connect(self._on_save)
        btn_layout.addWidget(self.btn_save)

        layout.addLayout(btn_layout)

        # Enter in inputs triggers save
        self.txt_name.returnPressed.connect(self._on_save)
        self.txt_phone.returnPressed.connect(self._on_save)
        self.txt_address.returnPressed.connect(self._on_save)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.quick_client.window_title"))
        self.title_lbl.setText(tr("desks.quick_client.header_title"))
        self.lbl_name.setText(tr("desks.quick_client.lbl_name"))
        self.txt_name.setPlaceholderText(tr("desks.quick_client.name_placeholder"))
        self.lbl_phone.setText(tr("desks.quick_client.lbl_phone"))
        self.txt_phone.setPlaceholderText(tr("desks.quick_client.phone_placeholder"))
        self.lbl_phone_2.setText(tr("desks.quick_client.lbl_phone_2"))
        self.lbl_address.setText(tr("desks.quick_client.lbl_address"))
        self.txt_address.setPlaceholderText(tr("desks.quick_client.address_placeholder"))
        self.lbl_tier.setText(tr("desks.quick_client.lbl_tier"))
        tier_keys = [
            "desks.quick_client.tier_1",
            "desks.quick_client.tier_2",
            "desks.quick_client.tier_3",
            "desks.quick_client.tier_4",
        ]
        for idx, key in enumerate(tier_keys):
            if idx < self.cbo_tier.count():
                self.cbo_tier.setItemText(idx, tr(key))
        self.btn_cancel.setText(tr("desks.quick_client.btn_cancel"))
        self.btn_save.setText(tr("desks.quick_client.btn_save"))

    def _on_save(self) -> None:
        name = self.txt_name.text().strip()
        if not name:
            QMessageBox.warning(
                self,
                tr("desks.quick_client.msg_required_title"),
                tr("desks.quick_client.msg_required_body"),
            )
            self.txt_name.setFocus()
            return

        phone = self.txt_phone.text().strip()
        phone_2 = self.txt_phone_2.text().strip()
        # Prevent duplicate client accounts across BOTH Phone and Phone_2 + smart bilingual name match
        from database.name_search_utils import normalize_phone, matches_bilingual_query
        new_digits = [d for d in (normalize_phone(phone), normalize_phone(phone_2)) if len(d) >= 8]
        try:
            from database.base.database import Database
            with Database().get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                cur.execute(
                    "SELECT Client_ID, Client_Name, Phone, Phone_2, Address, City, Price_Tier "
                    "FROM Clients WHERE Deleted_At IS NULL"
                )
                all_clients = cur.fetchall() or []
                for ex in all_clients:
                    ex_digits = {
                        d for d in (normalize_phone(ex.get("Phone")), normalize_phone(ex.get("Phone_2")))
                        if len(d) >= 8
                    }
                    if any(d in ex_digits for d in new_digits):
                        QMessageBox.warning(
                            self,
                            tr("desks.quick_client.dup_phone_title"),
                            tr(
                                "desks.quick_client.dup_phone_body",
                                name=ex.get("Client_Name"),
                                phone=ex.get("Phone") or ex.get("Phone_2"),
                            ),
                        )
                        return

                # Bilingual name collision check -> offer 1-click attach as Phone_2
                if name and phone:
                    same_name = next(
                        (
                            ex for ex in all_clients
                            if ex.get("Client_Name")
                            and matches_bilingual_query(name, ex.get("Client_Name"))
                            and matches_bilingual_query(str(ex.get("Client_Name")), name)
                        ),
                        None,
                    )
                    if same_name:
                        ans = QMessageBox.question(
                            self,
                            tr("desks.quick_client.dup_name_title"),
                            tr(
                                "desks.quick_client.dup_name_body",
                                existing_name=same_name.get("Client_Name"),
                                existing_phone=same_name.get("Phone") or "—",
                                new_phone=phone,
                            ),
                            QMessageBox.Yes | QMessageBox.No,
                            QMessageBox.Yes,
                        )
                        if ans == QMessageBox.Yes:
                            cur.execute(
                                "UPDATE Clients SET Phone_2 = %s WHERE Client_ID = %s",
                                (phone, int(same_name["Client_ID"])),
                            )
                            conn.commit()
                            self.created_client = {
                                "Client_ID": int(same_name["Client_ID"]),
                                "Client_Name": str(same_name.get("Client_Name") or ""),
                                "Phone": str(same_name.get("Phone") or ""),
                                "Phone_2": phone,
                                "Address": str(same_name.get("Address") or ""),
                                "City": str(same_name.get("City") or ""),
                                "Price_Tier": str(same_name.get("Price_Tier") or "Prix_1"),
                            }
                            self.accept()
                            return
        except Exception:
            pass
        address = self.txt_address.text().strip()
        tier = self.cbo_tier.currentData() or "Prix_1"

        client_id = None
        if self.data_manager and hasattr(self.data_manager, "clients"):
            try:
                client_id = self.data_manager.clients.add_client(
                    name=name,
                    phone=phone or None,
                    address=address or None,
                    city=address or None,
                    price_tier=tier,
                )
                if client_id and phone_2:
                    from database.base.database import Database
                    with Database().get_db_connection() as conn:
                        cur = conn.cursor()
                        cur.execute(
                            "UPDATE Clients SET Phone_2 = %s WHERE Client_ID = %s",
                            (phone_2, int(client_id)),
                        )
                        conn.commit()
            except Exception as err:
                QMessageBox.critical(
                    self,
                    tr("desks.quick_client.msg_db_error_title"),
                    tr("desks.quick_client.msg_db_error_body", err=err),
                )
                return

        self.created_client = {
            "Client_ID": client_id,
            "Client_Name": name,
            "Phone": phone,
            "Phone_2": phone_2,
            "Address": address,
            "City": address,
            "Price_Tier": tier,
        }
        self.accept()
