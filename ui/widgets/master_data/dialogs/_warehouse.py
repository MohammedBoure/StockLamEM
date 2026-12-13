# ui/widgets/master_data/dialogs/_warehouse.py

import logging
from PySide6.QtCore import QDate, QEvent, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from database.client_manager import generate_unique_client_code
from database.product_manager import generate_random_barcode_candidate
from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money
from ui.icons import get_duotone_icon


from ._base import BaseDialog


class LocationTypeInputDialog(BaseDialog):
    def __init__(self, parent=None, data=None):
        super().__init__("master_data.dialogs.location_type.title", parent)
        self.resize(350, 150)
        self.data = data
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QFormLayout(self.form_widget)
        self.name_input = QLineEdit()
        self._add_form_row(layout, "master_data.dialogs.location_type.lbl_name", self.name_input)

        if self.data:
            self.name_input.setText(self.data.get('Type_Name', ''))

    def retranslate_ui(self):
        self.retranslate_base_ui()
        self.name_input.setPlaceholderText(tr("master_data.dialogs.location_type.placeholder"))

    def get_data(self):
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.location_type.err_required"))
            return None
        return {"Type_Name": name}


class LocationDialog(BaseDialog):
    def __init__(self, location_types, parent=None, data=None, parent_name=None):
        title_key = "master_data.dialogs.location.title_new"
        title_kwargs = {}
        if data:
            title_key = "master_data.dialogs.location.title_edit"
        elif parent_name:
            title_key = "master_data.dialogs.location.title_add_under"
            title_kwargs = {"parent_name": parent_name}
            
        super().__init__(title_key, parent, title_kwargs=title_kwargs)
        self.resize(450, 250)
        self.data = data
        self.location_types = location_types
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QFormLayout(self.form_widget)
        
        self.name_input = QLineEdit()
        
        self.type_combo = QComboBox()
        self.type_combo.addItem("", None)
        for t in self.location_types:
            self.type_combo.addItem(t['Type_Name'], t['Type_ID'])
            
        # الحل: ربط النص بالقيمة الإنجليزية التي تقبلها قاعدة البيانات
        self.zone_combo = QComboBox()
        self.zone_combo.addItem("", "Room Temp")
        self.zone_combo.addItem("", "Refrigerated 2-8")
        self.zone_combo.addItem("", "Frozen -20")
        self.zone_combo.addItem("", "Deep Freeze -80")
        
        # Visibilité (Privé vs Public)
        self.visibility_combo = QComboBox()
        self.visibility_combo.addItem("", "Private")
        self.visibility_combo.addItem("", "Public")

        # Autorisation POS
        self.allow_pos_cb = QCheckBox()
        self.allow_pos_cb.setEnabled(False)

        self.visibility_combo.currentIndexChanged.connect(self._on_visibility_changed)

        self._add_form_row(layout, "master_data.dialogs.location.lbl_name", self.name_input)
        self._add_form_row(layout, "master_data.dialogs.location.lbl_type", self.type_combo)
        self._add_form_row(layout, "master_data.dialogs.location.lbl_zone", self.zone_combo)
        self._add_form_row(layout, "master_data.dialogs.location.lbl_visibility", self.visibility_combo)
        self._add_form_row(layout, "master_data.dialogs.location.lbl_pos", self.allow_pos_cb)

        if self.data:
            self.name_input.setText(self.data.get('Location_Name', ''))
            
            current_zone = self.data.get('Temperature_Zone', 'Room Temp')
            idx_zone = self.zone_combo.findData(current_zone)
            if idx_zone >= 0:
                self.zone_combo.setCurrentIndex(idx_zone)
            
            current_type_id = self.data.get('Type_ID')
            if current_type_id:
                idx_type = self.type_combo.findData(current_type_id)
                if idx_type >= 0:
                    self.type_combo.setCurrentIndex(idx_type)

            vis = self.data.get('Visibility', 'Private')
            idx_v = self.visibility_combo.findData(vis)
            if idx_v >= 0:
                self.visibility_combo.setCurrentIndex(idx_v)
            self._on_visibility_changed()
            if self.allow_pos_cb.isEnabled():
                self.allow_pos_cb.setChecked(bool(self.data.get('Allow_POS_Sales', False)))

    def retranslate_ui(self):
        self.retranslate_base_ui()
        self.name_input.setPlaceholderText(tr("master_data.dialogs.location.name_placeholder"))
        if self.type_combo.count() > 0 and self.type_combo.itemData(0) is None:
            self.type_combo.setItemText(0, tr("master_data.dialogs.location.select_type"))
        zone_labels = {
            "Room Temp": tr("master_data.dialogs.location.zone_room"),
            "Refrigerated 2-8": tr("master_data.dialogs.location.zone_fridge"),
            "Frozen -20": tr("master_data.dialogs.location.zone_frozen"),
            "Deep Freeze -80": tr("master_data.dialogs.location.zone_deep"),
        }
        for i in range(self.zone_combo.count()):
            code = self.zone_combo.itemData(i)
            if code in zone_labels:
                self.zone_combo.setItemText(i, zone_labels[code])
        vis_labels = {
            "Private": tr("master_data.dialogs.location.vis_private"),
            "Public": tr("master_data.dialogs.location.vis_public"),
        }
        for i in range(self.visibility_combo.count()):
            code = self.visibility_combo.itemData(i)
            if code in vis_labels:
                self.visibility_combo.setItemText(i, vis_labels[code])
        self.allow_pos_cb.setText(tr("master_data.dialogs.location.chk_allow_pos"))
        self.allow_pos_cb.setToolTip(tr("master_data.dialogs.location.chk_allow_pos_tip"))

    def _on_visibility_changed(self):
        is_public = self.visibility_combo.currentData() == "Public"
        self.allow_pos_cb.setEnabled(is_public)
        if not is_public:
            self.allow_pos_cb.setChecked(False)

    def get_data(self):
        name = self.name_input.text().strip()
        type_id = self.type_combo.currentData()
        zone_db_value = self.zone_combo.currentData()
        visibility = self.visibility_combo.currentData() or "Private"
        allow_pos = self.allow_pos_cb.isChecked()
        
        if not name:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.location.err_name_required"))
            return None
        
        if not type_id:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.location.err_type_required"))
            return None

        # Validation Rule: Allow_POS_Sales cannot be checked if Visibility is 'Private'
        if visibility == "Private" and allow_pos:
            QMessageBox.warning(
                self, 
                tr("master_data.dialogs.location.title_business_rule"), 
                tr("master_data.dialogs.location.err_private_pos")
            )
            return None

        return {
            "Location_Name": name,
            "Type_ID": type_id,
            "Temperature_Zone": zone_db_value,
            "Visibility": visibility,
            "Allow_POS_Sales": allow_pos
        }


class WasteReasonDialog(BaseDialog):
    def __init__(self, parent=None, data=None):
        super().__init__("master_data.dialogs.waste_reason.title", parent)
        self.data = data
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QFormLayout(self.form_widget)
        self.reason_input = QLineEdit()
        self.is_active_chk = QCheckBox()
        self.is_active_chk.setChecked(True)

        self._add_form_row(layout, "master_data.dialogs.waste_reason.lbl_reason", self.reason_input)
        self._add_form_row(layout, "", self.is_active_chk)

        if self.data:
            self.reason_input.setText(self.data.get('Reason_Name', ''))
            self.is_active_chk.setChecked(bool(self.data.get('Is_Active', True)))

    def retranslate_ui(self):
        self.retranslate_base_ui()
        self.is_active_chk.setText(tr("master_data.dialogs.waste_reason.chk_active"))

    def get_data(self):
        reason = self.reason_input.text().strip()
        if not reason:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.waste_reason.err_reason_required"))
            return None
        return {
            "Reason_Name": reason,
            "Is_Active": self.is_active_chk.isChecked()
        }


