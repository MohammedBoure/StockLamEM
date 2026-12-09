# ui/widgets/master_data/location_types_manager.py

from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QListWidget, 
                               QListWidgetItem, QPushButton, QMessageBox, QLabel)
from PySide6.QtCore import Qt
from i18n import get_translator, is_rtl, tr
from .dialogs import LocationTypeInputDialog

class LocationTypesManagerDialog(QDialog):
    """
    نافذة لإدارة قائمة أنواع المواقع (إضافة، تعديل، حذف).
    """
    def __init__(self, manager, parent=None):
        super().__init__(parent)
        self.resize(400, 500)
        self.manager = manager # LocationManager
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.load_types()

    def init_ui(self):
        layout = QVBoxLayout(self)

        # Header
        from ui.theme_tokens import PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, DANGER_OUTLINE_QSS, TEXT_MUTED
        self.lbl_info = QLabel()
        self.lbl_info.setWordWrap(True)
        self.lbl_info.setStyleSheet(f"color: {TEXT_MUTED}; font-style: italic; margin-bottom: 10px;")
        layout.addWidget(self.lbl_info)

        # List
        self.types_list = QListWidget()
        self.types_list.setAlternatingRowColors(True)
        layout.addWidget(self.types_list)

        # Buttons
        btn_layout = QHBoxLayout()
        
        self.btn_add = QPushButton()
        self.btn_add.setMinimumHeight(34)
        self.btn_add.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_edit = QPushButton()
        self.btn_edit.setMinimumHeight(34)
        self.btn_edit.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_delete = QPushButton()
        self.btn_delete.setMinimumHeight(34)
        self.btn_delete.setStyleSheet(DANGER_OUTLINE_QSS)
        
        self.btn_add.clicked.connect(self.add_type)
        self.btn_edit.clicked.connect(self.edit_type)
        self.btn_delete.clicked.connect(self.delete_type)
        
        btn_layout.addWidget(self.btn_add)
        btn_layout.addWidget(self.btn_edit)
        btn_layout.addWidget(self.btn_delete)
        
        layout.addLayout(btn_layout)
        
        # Close Button
        self.btn_close = QPushButton()
        self.btn_close.clicked.connect(self.accept)
        layout.addWidget(self.btn_close)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("master_data.location_types.title"))
        self.lbl_info.setText(tr("master_data.location_types.info"))
        self.btn_add.setText(tr("master_data.location_types.btn_add"))
        self.btn_edit.setText(tr("master_data.location_types.btn_edit"))
        self.btn_delete.setText(tr("master_data.location_types.btn_delete"))
        self.btn_close.setText(tr("master_data.location_types.btn_close"))

    def load_types(self):
        self.types_list.clear()
        types = self.manager.get_all_location_types()
        for t in types:
            item = QListWidgetItem(t['Type_Name'])
            item.setData(Qt.UserRole, t) # تخزين الكائن بالكامل
            self.types_list.addItem(item)

    def add_type(self):
        dialog = LocationTypeInputDialog(self)
        if dialog.exec():
            data = dialog.get_data()
            if data:
                if self.manager.add_location_type(data['Type_Name']):
                    self.load_types()
                else:
                    QMessageBox.warning(self, tr("master_data.location_types.title_error"), tr("master_data.location_types.msg_add_error"))

    def edit_type(self):
        item = self.types_list.currentItem()
        if not item: return
        data = item.data(Qt.UserRole)
        
        dialog = LocationTypeInputDialog(self, data=data)
        if dialog.exec():
            new_data = dialog.get_data()
            if new_data:
                if self.manager.update_location_type(data['Type_ID'], new_data['Type_Name']):
                    self.load_types()
                else:
                    QMessageBox.warning(self, tr("master_data.location_types.title_error"), tr("master_data.location_types.msg_edit_error"))

    def delete_type(self):
        item = self.types_list.currentItem()
        if not item: return
        data = item.data(Qt.UserRole)
        
        if QMessageBox.question(self, tr("master_data.location_types.title_confirm"), tr("master_data.location_types.msg_delete_confirm", name=data['Type_Name'])) == QMessageBox.Yes:
            if self.manager.delete_location_type(data['Type_ID']):
                self.load_types()
            else:
                QMessageBox.warning(self, tr("master_data.location_types.title_impossible"), tr("master_data.location_types.msg_delete_in_use"))