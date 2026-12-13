# ui/widgets/master_data/dialogs/_catalog_entities.py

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
from ._product import ProductDialog


class ManufacturerDialog(BaseDialog):
    def __init__(self, parent=None, data=None):
        super().__init__("master_data.dialogs.manufacturer.title", parent)
        self.data = data
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        outer_layout = QVBoxLayout(self.form_widget)
        outer_layout.setContentsMargins(5, 5, 5, 5)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        
        container = QWidget()
        main_grid = QGridLayout(container)
        main_grid.setSpacing(20)
        main_grid.setContentsMargins(20, 20, 20, 20)

        # Informations de Base
        self.basic_group = QGroupBox()
        basic_layout = QFormLayout(self.basic_group)
        basic_layout.setSpacing(12)
        
        self.name_input = QLineEdit()
        self.country_input = QLineEdit()
        self.website_input = QLineEdit()
        
        self._add_form_row(basic_layout, "master_data.dialogs.manufacturer.lbl_name", self.name_input)
        self._add_form_row(basic_layout, "master_data.dialogs.manufacturer.lbl_country", self.country_input)
        self._add_form_row(basic_layout, "master_data.dialogs.manufacturer.lbl_website", self.website_input)

        main_grid.addWidget(self.basic_group, 0, 0, 1, 2)

        # Uniformisation de la hauteur
        for widget in container.findChildren(QWidget):
            if isinstance(widget, (QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox)):
                widget.setMinimumHeight(38)

        scroll.setWidget(container)
        outer_layout.addWidget(scroll)

        if self.data:
            self.name_input.setText(self.data.get('Manuf_Name', ''))
            self.country_input.setText(self.data.get('Country_of_Origin', ''))
            self.website_input.setText(self.data.get('Website', ''))

    def retranslate_ui(self):
        self.retranslate_base_ui()
        self.basic_group.setTitle(tr("master_data.dialogs.manufacturer.grp_basic"))
        self.name_input.setPlaceholderText(tr("master_data.dialogs.manufacturer.name_placeholder"))

    def get_data(self):
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.manufacturer.err_name_required"))
            return None
        return {
            "Manuf_Name": name,
            "Country_of_Origin": self.country_input.text().strip() or None,
            "Website": self.website_input.text().strip() or None
        }


class ProductFamilyDialog(BaseDialog):
    def __init__(self, parent=None, data=None):
        super().__init__("master_data.dialogs.family.title", parent)
        self.data = data
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QFormLayout(self.form_widget)
        self.name_input = QLineEdit()
        self.desc_input = QLineEdit()
        self.split_chk = QCheckBox()
        
        self._add_form_row(layout, "master_data.dialogs.family.lbl_name", self.name_input)
        self._add_form_row(layout, "master_data.dialogs.family.lbl_desc", self.desc_input)
        self._add_form_row(layout, "master_data.dialogs.family.lbl_split", self.split_chk)

        if self.data:
            self.name_input.setText(self.data.get('Family_Name', ''))
            self.desc_input.setText(self.data.get('Description') or '')
            self.split_chk.setChecked(ProductDialog._is_truthy_flag(self.data.get('Is_Split')))

    def retranslate_ui(self):
        self.retranslate_base_ui()
        self.split_chk.setText(tr("master_data.dialogs.family.chk_split"))
        self.split_chk.setToolTip(tr("master_data.dialogs.family.chk_split_tip"))

    def get_data(self):
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.family.err_name_required"))
            return None
        return {
            "Family_Name": name,
            "Description": self.desc_input.text().strip() or None,
            "Is_Split": bool(self.split_chk.isChecked()),
        }


class PackagingUnitDialog(BaseDialog):
    def __init__(self, parent=None, data=None):
        super().__init__("master_data.dialogs.unit.title", parent)
        self.data = data
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QFormLayout(self.form_widget)
        self.name_input = QLineEdit()
        self.desc_input = QLineEdit()
        
        self._add_form_row(layout, "master_data.dialogs.unit.lbl_name", self.name_input)
        self._add_form_row(layout, "master_data.dialogs.unit.lbl_desc", self.desc_input)

        if self.data:
            self.name_input.setText(self.data.get('Unit_Name', ''))
            self.desc_input.setText(self.data.get('Description', ''))

    def retranslate_ui(self):
        self.retranslate_base_ui()
        self.name_input.setPlaceholderText(tr("master_data.dialogs.unit.name_placeholder"))

    def get_data(self):
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.unit.err_name_required"))
            return None
        return {
            "Unit_Name": name,
            "Description": self.desc_input.text().strip() or None
        }


