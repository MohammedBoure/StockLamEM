# ui/widgets/master_data/external_partners_tab.py

import logging
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QTableWidget, QHeaderView, QPushButton, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QTableWidgetItem, QComboBox,
    QStyle, QMessageBox, QAbstractItemView
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont

from i18n import get_translator, is_rtl, tr
from .dialogs import PartnerDialog


class ExternalPartnersTab(QWidget):
    def __init__(self, partners_manager):
        super().__init__()
        self.manager = partners_manager
        self.all_data = []
        self._initialized = False
        self.init_ui()
        self.retranslate_ui()
        self._initialized = True
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.load_data()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(5)
        layout.setContentsMargins(5, 5, 5, 5)

        # --- Recherche & Filtres ---
        from ui.theme_tokens import (
            PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, DANGER_OUTLINE_QSS,
            CLEAN_TABLE_QSS, set_enabled_with_reason,
        )
        self.filter_group = QGroupBox()
        filter_layout = QHBoxLayout(self.filter_group)

        self.search_input = QLineEdit()
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self.apply_filters_local)

        self.combo_type = QComboBox()
        self.combo_type.addItem("", None)
        self.combo_type.addItem("", "Laboratory")
        self.combo_type.addItem("", "Doctor")
        self.combo_type.addItem("", "Hospital")
        self.combo_type.addItem("", "Pharmacy")
        self.combo_type.addItem("", "CareRoom")
        self.combo_type.addItem("", "Clinic")
        self.combo_type.addItem("", "Other")
        self.combo_type.currentIndexChanged.connect(self.apply_filters_local)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setIcon(self.style().standardIcon(QStyle.SP_BrowserReload))
        self.btn_refresh.clicked.connect(self.load_data)

        filter_layout.addWidget(self.search_input, 3)
        filter_layout.addWidget(self.combo_type)
        filter_layout.addWidget(self.btn_refresh)
        layout.addWidget(self.filter_group)

        # --- Table ---
        self.table = QTableWidget()
        self.table.setStyleSheet(CLEAN_TABLE_QSS)
        self.table.setColumnCount(8)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for i in range(1, 8):
            header.setSectionResizeMode(i, QHeaderView.ResizeToContents)

        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.doubleClicked.connect(self.edit_partner)

        layout.addWidget(self.table)

        # --- Actions ---
        actions = QHBoxLayout()

        self.btn_add = QPushButton()
        self.btn_add.setMinimumHeight(34)
        self.btn_add.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_add.clicked.connect(self.add_partner)

        self.btn_edit = QPushButton()
        self.btn_edit.setMinimumHeight(34)
        self.btn_edit.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_edit.clicked.connect(self.edit_partner)

        self.btn_delete = QPushButton()
        self.btn_delete.setMinimumHeight(34)
        self.btn_delete.setStyleSheet(DANGER_OUTLINE_QSS)
        self.btn_delete.clicked.connect(self.delete_partner)

        actions.addWidget(self.btn_add)
        actions.addWidget(self.btn_edit)
        actions.addWidget(self.btn_delete)
        actions.addStretch()

        layout.addLayout(actions)

        self.table.selectionModel().selectionChanged.connect(self.update_action_buttons_state)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.filter_group.setTitle(tr("master_data.partners.filter_group"))
        self.search_input.setPlaceholderText(tr("master_data.partners.search_placeholder"))
        type_labels = {
            None: tr("master_data.partners.type_all"),
            "Laboratory": tr("master_data.partners.types.Laboratory"),
            "Doctor": tr("master_data.partners.types.Doctor"),
            "Hospital": tr("master_data.partners.types.Hospital"),
            "Pharmacy": tr("master_data.partners.types.Pharmacy"),
            "CareRoom": tr("master_data.partners.types.CareRoom"),
            "Clinic": tr("master_data.partners.types.Clinic"),
            "Other": tr("master_data.partners.types.Other"),
        }
        self.combo_type.blockSignals(True)
        for i in range(self.combo_type.count()):
            code = self.combo_type.itemData(i)
            if code in type_labels:
                self.combo_type.setItemText(i, type_labels[code])
        self.combo_type.blockSignals(False)

        self.table.setHorizontalHeaderLabels([
            tr("master_data.partners.headers.name"),
            tr("master_data.partners.headers.type"),
            tr("master_data.partners.headers.agrement"),
            tr("master_data.partners.headers.contact"),
            tr("master_data.partners.headers.phone"),
            tr("master_data.partners.headers.email"),
            tr("master_data.partners.headers.city"),
            tr("master_data.partners.headers.address"),
        ])
        self.btn_add.setText(tr("master_data.partners.btn_add"))
        self.btn_edit.setText(tr("master_data.partners.btn_edit"))
        self.btn_delete.setText(tr("master_data.partners.btn_delete"))
        self.update_action_buttons_state()
        if self._initialized:
            self.apply_filters_local()

    # ------------------------------------------------------------------
    # Data
    # ------------------------------------------------------------------
    def load_data(self):
        try:
            self.all_data = self.manager.get_all_partners()
            self.apply_filters_local()
        except Exception as e:
            logging.error(e)
            QMessageBox.critical(self, tr("master_data.partners.title_error"), tr("master_data.partners.msg_load_error"))

    def apply_filters_local(self):
        search = self.search_input.text().lower().strip()
        ptype = self.combo_type.currentData()

        filtered = []
        for p in self.all_data:
            text = f"{p.get('Partner_Name','')} {p.get('Agrement_Number','')} {p.get('City','')}".lower()
            if search and search not in text:
                continue
            if ptype and p.get('Partner_Type') != ptype:
                continue
            filtered.append(p)

        self.populate_table(filtered)

    def populate_table(self, data):
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)

        for row, partner in enumerate(data):
            self.table.insertRow(row)

            # Col 0 (store full data)
            item_name = QTableWidgetItem(partner.get('Partner_Name', '---'))
            item_name.setData(Qt.UserRole, partner)
            item_name.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.table.setItem(row, 0, item_name)

            type_map = {
                "Laboratory": tr("master_data.partners.types.Laboratory"),
                "Doctor": tr("master_data.partners.types.Doctor"),
                "Hospital": tr("master_data.partners.types.Hospital"),
                "Pharmacy": tr("master_data.partners.types.Pharmacy"),
                "CareRoom": tr("master_data.partners.types.CareRoom"),
                "Clinic": tr("master_data.partners.types.Clinic"),
                "Other": tr("master_data.partners.types.Other"),
            }
            self.table.setItem(row, 1, QTableWidgetItem(type_map.get(partner.get('Partner_Type'), '---')))
            self.table.setItem(row, 2, QTableWidgetItem(partner.get('Agrement_Number', '---')))
            self.table.setItem(row, 3, QTableWidgetItem(partner.get('Contact_Person', '---')))
            self.table.setItem(row, 4, QTableWidgetItem(partner.get('Phone', '---')))
            self.table.setItem(row, 5, QTableWidgetItem(partner.get('Email', '---')))
            self.table.setItem(row, 6, QTableWidgetItem(partner.get('City', '---')))
            self.table.setItem(row, 7, QTableWidgetItem(partner.get('Address_Line1', '---')))

        self.table.setSortingEnabled(True)
        self.update_action_buttons_state()

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def update_action_buttons_state(self):
        from ui.theme_tokens import set_enabled_with_reason
        selected = self.table.currentRow() >= 0
        set_enabled_with_reason(
            self.btn_edit, selected,
            tr("master_data.partners.tooltip_edit_disabled"),
            tr("master_data.partners.tooltip_edit_enabled"),
        )
        set_enabled_with_reason(
            self.btn_delete, selected,
            tr("master_data.partners.tooltip_delete_disabled"),
            tr("master_data.partners.tooltip_delete_enabled"),
        )

    def add_partner(self):
        dialog = PartnerDialog(self)
        if dialog.exec():
            data = dialog.get_data()
            if data and self.manager.add_partner(data):
                self.load_data()

    def edit_partner(self):
        row = self.table.currentRow()
        if row < 0:
            return

        item = self.table.item(row, 0)
        partner = item.data(Qt.UserRole)
        if not partner:
            return

        dialog = PartnerDialog(self, partner)
        if dialog.exec():
            new_data = dialog.get_data()
            if new_data:
                if self.manager.update_partner(partner["Partner_ID"], new_data):
                    self.load_data()

    def delete_partner(self):
        row = self.table.currentRow()
        if row < 0:
            return

        item = self.table.item(row, 0)
        partner = item.data(Qt.UserRole)

        reply = QMessageBox.question(
            self,
            tr("master_data.partners.title_confirm"),
            tr("master_data.partners.msg_delete_confirm", name=partner.get('Partner_Name')),
            QMessageBox.Yes | QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            if self.manager.delete_partner(partner["Partner_ID"]):
                self.load_data()
