# ui/widgets/location_picker_dialog.py

from PySide6.QtWidgets import (QDialog, QVBoxLayout, QTreeView, QPushButton, 
                               QHBoxLayout, QLabel, QLineEdit)
from PySide6.QtGui import QStandardItemModel, QStandardItem
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QStyle
from i18n import get_translator, is_rtl, tr
from ui.theme_tokens import PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, INPUT_QSS, scoped_dialog_qss

class LocationPickerDialog(QDialog):
    """
    نافذة اختيار الموقع (شجرة + بحث).
    """
    def __init__(self, location_manager, parent=None):
        super().__init__(parent)
        self.setObjectName("LocationPickerDialog")
        self.resize(600, 700)
        self.setStyleSheet(scoped_dialog_qss("LocationPickerDialog"))
        self.manager = location_manager
        self.selected_id = None
        self.selected_name = None
        
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.load_data()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        
        search_layout = QHBoxLayout()
        self.lbl_search = QLabel()
        self.lbl_search.setStyleSheet("font-weight: 600;")
        self.search_input = QLineEdit()
        self.search_input.setStyleSheet(INPUT_QSS)
        self.search_input.textChanged.connect(self.filter_tree) # ربط البحث
        
        search_layout.addWidget(self.lbl_search)
        search_layout.addWidget(self.search_input)
        layout.addLayout(search_layout)

        self.tree_view = QTreeView()
        self.tree_view.setHeaderHidden(True)
        self.tree_view.setEditTriggers(QTreeView.NoEditTriggers)
        self.tree_view.doubleClicked.connect(self.accept_selection)
        
        self.model = QStandardItemModel()
        self.tree_view.setModel(self.model)
        
        layout.addWidget(self.tree_view)

        btn_layout = QHBoxLayout()
        
        self.btn_clear = QPushButton()
        self.btn_clear.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_clear.setMinimumHeight(34)
        self.btn_clear.clicked.connect(self.clear_selection)
        
        self.btn_cancel = QPushButton()
        self.btn_cancel.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_cancel.setMinimumHeight(34)
        self.btn_cancel.clicked.connect(self.reject)
        
        self.btn_select = QPushButton()
        self.btn_select.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_select.setMinimumHeight(34)
        self.btn_select.clicked.connect(self.accept_selection)

        btn_layout.addWidget(self.btn_clear)
        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_cancel)
        btn_layout.addWidget(self.btn_select)
        
        layout.addLayout(btn_layout)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("inventory.location_picker.title"))
        self.lbl_search.setText(tr("inventory.location_picker.search_label"))
        self.search_input.setPlaceholderText(tr("inventory.location_picker.search_placeholder"))
        self.btn_clear.setText(tr("inventory.location_picker.btn_clear"))
        self.btn_cancel.setText(tr("common.cancel"))
        self.btn_select.setText(tr("inventory.location_picker.btn_select"))

    def load_data(self):
        try:
            hierarchy = self.manager.get_location_hierarchy()
            root = self.model.invisibleRootItem()
            self._populate_tree(root, hierarchy)
            self.tree_view.expandAll()
        except Exception as e:
            print(f"Error loading tree: {e}")

    def _populate_tree(self, parent_item, children_list):
        for node in children_list:
            item = QStandardItem(node['Location_Name'])
            item.setData(node['Location_ID'], Qt.UserRole)
            item.setEditable(False)
            
            has_children = len(node.get('children', [])) > 0
            if has_children:
                item.setIcon(self.style().standardIcon(QStyle.SP_DirIcon))
            else:
                item.setIcon(self.style().standardIcon(QStyle.SP_FileIcon))
            
            parent_item.appendRow(item)
            
            if has_children:
                self._populate_tree(item, node['children'])

    # --- منطق البحث والفلترة ---
    def filter_tree(self, text):
        """إخفاء العناصر التي لا تطابق البحث مع الحفاظ على الهيكلية"""
        search_text = text.lower().strip()
        root = self.model.invisibleRootItem()
        
        if not search_text:
            # إظهار الكل
            self._set_visible_recursive(root, True)
            self.tree_view.expandAll()
            return

        # إخفاء الكل أولاً، ثم إظهار المطابق
        self._set_visible_recursive(root, False)
        
        # البحث عن المطابق وإظهاره مع الآباء
        self._match_and_show(root, search_text)

    def _set_visible_recursive(self, item, visible):
        """تعيين الرؤية (الإخفاء) لجميع العناصر"""
        for row in range(item.rowCount()):
            child = item.child(row)
            self.tree_view.setRowHidden(row, item.index(), not visible)
            self._set_visible_recursive(child, visible)

    def _match_and_show(self, item, text):
        """دالة تكرارية للبحث وإظهار النتائج ومسارها"""
        match_found_in_branch = False
        
        for row in range(item.rowCount()):
            child = item.child(row)
            child_text = child.text().lower()
            
            # هل هذا العنصر يطابق؟
            is_match = text in child_text
            
            # هل يوجد تطابق في الأبناء؟
            child_has_match = self._match_and_show(child, text)
            
            if is_match or child_has_match:
                self.tree_view.setRowHidden(row, item.index(), False) # إظهار
                self.tree_view.setExpanded(item.index(), True) # توسيع الأب
                match_found_in_branch = True
                
        return match_found_in_branch

    def clear_selection(self):
        self.selected_id = None
        self.selected_name = tr("inventory.location_picker.all_locations")
        self.accept()

    def accept_selection(self):
        index = self.tree_view.currentIndex()
        if index.isValid():
            item = self.model.itemFromIndex(index)
            self.selected_id = item.data(Qt.UserRole)
            self.selected_name = item.text()
        else:
            if self.selected_id is None:
                self.selected_name = tr("inventory.location_picker.all_locations")
        
        self.accept()

    def get_selected_location(self):
        return self.selected_id, self.selected_name