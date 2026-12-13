# ui/widgets/settings/lab_info_tab.py

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QGroupBox, QFormLayout,
                               QLabel, QLineEdit)
from i18n import get_translator, is_rtl, tr


class LabInfoTab(QWidget):
    """Onglet dédié aux informations du laboratoire."""

    def __init__(self, settings=None, parent=None):
        super().__init__(parent)
        self.settings = settings or {}
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _groupbox_qss(self):
        side = "right: 12px;" if is_rtl() else "left: 12px;"
        return f"""
            QGroupBox {{
                font-weight: bold;
                font-size: 13px;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
                margin-top: 10px;
                padding-top: 14px;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                {side}
                padding: 0 5px;
                color: #007572;
            }}
        """

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        self.grp_info = QGroupBox()
        self.grp_info.setStyleSheet(self._groupbox_qss())

        self.form_info = QFormLayout()
        self.form_info.setSpacing(12)

        self.txt_lab_name = QLineEdit(str(self.settings.get("lab_name", "")))
        self.txt_lab_address = QLineEdit(str(self.settings.get("lab_address", "")))
        self.txt_lab_nif = QLineEdit(str(self.settings.get("lab_nif", "")))
        self.txt_lab_rc = QLineEdit(str(self.settings.get("lab_rc", "")))
        self.txt_lab_nic = QLineEdit(str(self.settings.get("lab_nic", "")))
        self.txt_lab_phone_1 = QLineEdit(str(self.settings.get("lab_phone_1") or self.settings.get("lab_phone", "")))
        self.txt_lab_phone_2 = QLineEdit(str(self.settings.get("lab_phone_2", "")))
        self.txt_lab_phone_3 = QLineEdit(str(self.settings.get("lab_phone_3", "")))
        self.txt_lab_phone_4 = QLineEdit(str(self.settings.get("lab_phone_4", "")))
        for p_txt in (self.txt_lab_phone_1, self.txt_lab_phone_2, self.txt_lab_phone_3, self.txt_lab_phone_4):
            p_txt.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            p_txt.setAlignment(Qt.AlignLeading | Qt.AlignVCenter)

        self._label_bindings = []
        for field, key in (
            (self.txt_lab_name, "settings.lab_info.name_label"),
            (self.txt_lab_address, "settings.lab_info.address_label"),
            (self.txt_lab_nif, "settings.lab_info.nif_label"),
            (self.txt_lab_rc, "settings.lab_info.rc_label"),
            (self.txt_lab_nic, "settings.lab_info.nic_label"),
            (self.txt_lab_phone_1, "settings.lab_info.phone_1_label"),
            (self.txt_lab_phone_2, "settings.lab_info.phone_2_label"),
            (self.txt_lab_phone_3, "settings.lab_info.phone_3_label"),
            (self.txt_lab_phone_4, "settings.lab_info.phone_4_label"),
        ):
            lbl = QLabel()
            self.form_info.addRow(lbl, field)
            self._label_bindings.append((lbl, key))

        self.grp_info.setLayout(self.form_info)
        layout.addWidget(self.grp_info)
        layout.addStretch()

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.grp_info.setTitle(tr("settings.lab_info.group_title"))
        self.grp_info.setStyleSheet(self._groupbox_qss())

        self.txt_lab_name.setPlaceholderText(tr("settings.lab_info.name_placeholder"))
        self.txt_lab_address.setPlaceholderText(tr("settings.lab_info.address_placeholder"))
        self.txt_lab_nif.setPlaceholderText(tr("settings.lab_info.nif_placeholder"))
        self.txt_lab_rc.setPlaceholderText(tr("settings.lab_info.rc_placeholder"))
        self.txt_lab_nic.setPlaceholderText(tr("settings.lab_info.nic_placeholder"))
        for i, txt in enumerate(
            (self.txt_lab_phone_1, self.txt_lab_phone_2, self.txt_lab_phone_3, self.txt_lab_phone_4),
            start=1,
        ):
            txt.setPlaceholderText(tr("settings.lab_info.phone_placeholder", n=i))

        for lbl, key in self._label_bindings:
            lbl.setText(tr(key))

    def load_settings(self, settings):
        """Met à jour les champs avec le dictionnaire de réglages fourni."""
        self.settings = settings or {}
        self.txt_lab_name.setText(str(self.settings.get("lab_name", "")))
        self.txt_lab_address.setText(str(self.settings.get("lab_address", "")))
        self.txt_lab_nif.setText(str(self.settings.get("lab_nif", "")))
        self.txt_lab_rc.setText(str(self.settings.get("lab_rc", "")))
        self.txt_lab_nic.setText(str(self.settings.get("lab_nic", "")))
        self.txt_lab_phone_1.setText(str(self.settings.get("lab_phone_1") or self.settings.get("lab_phone", "")))
        self.txt_lab_phone_2.setText(str(self.settings.get("lab_phone_2", "")))
        self.txt_lab_phone_3.setText(str(self.settings.get("lab_phone_3", "")))
        self.txt_lab_phone_4.setText(str(self.settings.get("lab_phone_4", "")))

    def get_settings(self):
        """Retourne les paramètres saisis sous forme de dictionnaire."""
        p1 = self.txt_lab_phone_1.text().strip()
        p2 = self.txt_lab_phone_2.text().strip()
        p3 = self.txt_lab_phone_3.text().strip()
        p4 = self.txt_lab_phone_4.text().strip()
        phones = [p for p in (p1, p2, p3, p4) if p]
        return {
            "lab_name": self.txt_lab_name.text().strip(),
            "lab_address": self.txt_lab_address.text().strip(),
            "lab_nif": self.txt_lab_nif.text().strip(),
            "lab_rc": self.txt_lab_rc.text().strip(),
            "lab_nic": self.txt_lab_nic.text().strip(),
            "lab_phone_1": p1,
            "lab_phone_2": p2,
            "lab_phone_3": p3,
            "lab_phone_4": p4,
            "lab_phone": phones[0] if phones else "",
            "lab_phones": phones,
        }
