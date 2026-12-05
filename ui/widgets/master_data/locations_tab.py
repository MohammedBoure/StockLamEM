# ui/widgets/master_data/locations_tab.py

import logging
import os
import qtawesome as qta
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTreeWidget, 
                               QTreeWidgetItem, QSplitter, QLabel, QPushButton, 
                               QFrame, QFormLayout, QMenu, QMessageBox, QLineEdit, 
                               QHeaderView, QTreeWidgetItemIterator)
from PySide6.QtCore import Qt, QSize, QTimer 
from PySide6.QtGui import QAction, QFont, QColor, QBrush, QIcon

from i18n import get_translator, is_rtl, tr
from .dialogs import LocationDialog
from .location_types_manager import LocationTypesManagerDialog

class LocationsTab(QWidget):
    def __init__(self, location_manager):
        super().__init__()
        self.manager = location_manager
        self._initialized = False
        self.init_ui()
        self.retranslate_ui()
        self._initialized = True
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.load_tree_data()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(15)

        # --- 1. Header Toolbar ---
        toolbar = QHBoxLayout()
        
        self.search_input = QLineEdit()
        self.search_input.textChanged.connect(self.filter_tree)
        self.search_input.setFixedHeight(36)

        # زر إدارة الأنواع مع أيقونة Tags
        self.btn_manage_types = QPushButton()
        self.btn_manage_types.setIcon(qta.icon('fa5s.tags', color='#2c3e50'))
        self.btn_manage_types.setCursor(Qt.PointingHandCursor)
        self.btn_manage_types.setFixedHeight(36)
        self.btn_manage_types.clicked.connect(self.open_types_manager)

        # زر التحديث مع أيقونة Sync
        self.btn_refresh = QPushButton()
        self.btn_refresh.setIcon(qta.icon('fa5s.sync-alt', color='#2c3e50'))
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.setFixedHeight(36)
        self.btn_refresh.clicked.connect(self.load_tree_data)
        
        # زر الإضافة الرئيسي مع أيقونة Plus بيضاء
        self.btn_add_root = QPushButton()
        self.btn_add_root.setIcon(qta.icon('fa5s.plus', color='white'))
        self.btn_add_root.setCursor(Qt.PointingHandCursor)
        self.btn_add_root.setFixedHeight(36)
        self.btn_add_root.setProperty("class", "primary") 
        self.btn_add_root.clicked.connect(self.add_root_location)

        toolbar.addWidget(self.search_input, 1)
        toolbar.addWidget(self.btn_manage_types)
        toolbar.addWidget(self.btn_refresh)
        toolbar.addWidget(self.btn_add_root)
        
        main_layout.addLayout(toolbar)

        # --- 2. Main Content (Splitter) ---
        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(2)

        # === A. The Tree Widget ===
        self.tree = QTreeWidget()
        self.tree.setColumnCount(5)
        self.tree.setColumnWidth(0, 320)
        self.tree.setColumnWidth(1, 120)
        self.tree.setColumnWidth(2, 100)
        self.tree.setColumnWidth(3, 90)
        self.tree.setColumnWidth(4, 80)
        self.tree.setIndentation(25)
        self.tree.setDragDropMode(QTreeWidget.InternalMove)
        self.tree.itemClicked.connect(self.on_item_clicked)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.open_context_menu)

        # === B. Details Panel ===
        self.details_panel = QFrame()
        self.details_panel.setProperty("class", "card")
        self.details_layout = QVBoxLayout(self.details_panel)
        self.details_layout.setContentsMargins(20, 20, 20, 20)
        self.setup_details_panel()

        splitter.addWidget(self.tree)
        splitter.addWidget(self.details_panel)
        splitter.setStretchFactor(0, 65) 
        splitter.setStretchFactor(1, 35)
        main_layout.addWidget(splitter)

    def setup_details_panel(self):
        self.lbl_info_header = QLabel()
        self.lbl_info_header.setProperty("class", "header")
        self.details_layout.addWidget(self.lbl_info_header)
        
        self.lbl_selected_name = QLabel()
        self.lbl_selected_name.setWordWrap(True)
        self.details_layout.addWidget(self.lbl_selected_name)
        
        from ui.theme_tokens import (
            PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, DANGER_OUTLINE_QSS, BRAND_TEAL, SUBTLE_BG, BORDER_HAIRLINE,
            scoped_card_qss, set_enabled_with_reason,
        )
        info_frame = QFrame()
        info_frame.setObjectName("LocationInfoCard")
        info_frame.setStyleSheet(scoped_card_qss("LocationInfoCard", bg=SUBTLE_BG, border=BORDER_HAIRLINE, radius=6))
        info_layout = QFormLayout(info_frame)
        self.lbl_id = QLabel("-")
        self.lbl_type = QLabel("-")
        self.lbl_zone = QLabel("-")
        self.lbl_parent = QLabel("-")
        self.lbl_visibility = QLabel("-")
        self.lbl_allow_pos = QLabel("-")

        self.lbl_title_id = QLabel()
        self.lbl_title_type = QLabel()
        self.lbl_title_zone = QLabel()
        self.lbl_title_parent = QLabel()
        self.lbl_title_visibility = QLabel()
        self.lbl_title_allow_pos = QLabel()

        info_layout.addRow(self.lbl_title_id, self.lbl_id)
        info_layout.addRow(self.lbl_title_type, self.lbl_type)
        info_layout.addRow(self.lbl_title_zone, self.lbl_zone)
        info_layout.addRow(self.lbl_title_parent, self.lbl_parent)
        info_layout.addRow(self.lbl_title_visibility, self.lbl_visibility)
        info_layout.addRow(self.lbl_title_allow_pos, self.lbl_allow_pos)
        self.details_layout.addWidget(info_frame)
        self.details_layout.addStretch()

        self.lbl_actions_header = QLabel()
        self.lbl_actions_header.setProperty("class", "header")
        self.details_layout.addWidget(self.lbl_actions_header)

        btn_layout = QVBoxLayout()
        btn_layout.setSpacing(10)

        # أزرار الإجراءات مع أيقونات qta
        self.btn_add_child = QPushButton()
        self.btn_add_child.setMinimumHeight(34)
        self.btn_add_child.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_add_child.setIcon(qta.icon('fa5s.plus-circle', color='#2c3e50'))
        
        self.btn_edit = QPushButton()
        self.btn_edit.setMinimumHeight(34)
        self.btn_edit.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_edit.setIcon(qta.icon('fa5s.edit', color='#2c3e50'))
        
        self.btn_delete = QPushButton()
        self.btn_delete.setMinimumHeight(34)
        self.btn_delete.setIcon(qta.icon('fa5s.trash-alt', color='#DC2626'))
        self.btn_delete.setStyleSheet(DANGER_OUTLINE_QSS)

        self.btn_add_child.clicked.connect(self.add_child_location)
        self.btn_edit.clicked.connect(self.edit_location)
        self.btn_delete.clicked.connect(self.delete_location)

        btn_layout.addWidget(self.btn_add_child)
        btn_layout.addWidget(self.btn_edit)
        btn_layout.addWidget(self.btn_delete)
        self.details_layout.addLayout(btn_layout)
        self.set_actions_enabled(False)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.search_input.setPlaceholderText(tr("master_data.locations.search_placeholder"))
        self.btn_manage_types.setText(tr("master_data.locations.btn_manage_types"))
        self.btn_refresh.setText(tr("master_data.locations.btn_refresh"))
        self.btn_add_root.setText(tr("master_data.locations.btn_add_root"))
        self.tree.setHeaderLabels([
            tr("master_data.locations.headers.hierarchy"),
            tr("master_data.locations.headers.type"),
            tr("master_data.locations.headers.conditions"),
            tr("master_data.locations.headers.visibility"),
            tr("master_data.locations.headers.pos"),
        ])
        self.lbl_info_header.setText(tr("master_data.locations.info_header"))
        self.lbl_title_id.setText(tr("master_data.locations.lbl_id"))
        self.lbl_title_type.setText(tr("master_data.locations.lbl_type"))
        self.lbl_title_zone.setText(tr("master_data.locations.lbl_zone"))
        self.lbl_title_parent.setText(tr("master_data.locations.lbl_parent"))
        self.lbl_title_visibility.setText(tr("master_data.locations.lbl_visibility"))
        self.lbl_title_allow_pos.setText(tr("master_data.locations.lbl_allow_pos"))
        self.lbl_actions_header.setText(tr("master_data.locations.actions_header"))
        self.btn_add_child.setText(tr("master_data.locations.btn_add_child"))
        self.btn_edit.setText(tr("master_data.locations.btn_edit"))
        self.btn_delete.setText(tr("master_data.locations.btn_delete"))

        current_item = self.tree.currentItem()
        if current_item:
            self.on_item_clicked(current_item, 0)
        else:
            self.set_actions_enabled(False)
            self.lbl_selected_name.setText(tr("master_data.locations.select_prompt"))

        if self._initialized:
            self.load_tree_data()

    def populate_tree_recursive(self, parent_widget, data_list):
        for item_data in data_list:
            item = QTreeWidgetItem(parent_widget)
            loc_type = item_data.get('Type_Name') or "N/A"
            
            # تحديد الأيقونة بناءً على النوع بلون Teal
            icon_name = 'fa5s.box'
            if loc_type == "Bâtiment": icon_name = 'fa5s.building'
            elif loc_type == "Salle": icon_name = 'fa5s.door-open'
            elif loc_type == "Réfrigérateur": icon_name = 'fa5s.snowflake'
            elif loc_type == "Congélateur": icon_name = 'fa5s.snowflake'
            elif loc_type == "Étagère": icon_name = 'fa5s.layer-group'
            
            item.setIcon(0, qta.icon(icon_name, color='#007572'))
            item.setText(0, item_data['Location_Name'])
            item.setText(1, loc_type)
            item.setText(2, item_data['Temperature_Zone'])
            vis = item_data.get('Visibility', 'Private')
            item.setText(3, tr("master_data.locations.vis_public") if vis == 'Public' else tr("master_data.locations.vis_private"))
            item.setText(4, tr("master_data.locations.pos_yes") if item_data.get('Allow_POS_Sales') else tr("master_data.locations.pos_no"))
            item.setData(0, Qt.UserRole, item_data)

            if item_data.get('children'):
                self.populate_tree_recursive(item, item_data['children'])

    # ... (باقي الدوال CRUD و Filter و DragDrop تظل كما هي في المصدر الأصلي) ...
    def open_types_manager(self):
        dialog = LocationTypesManagerDialog(self.manager, self)
        dialog.exec()
        self.load_tree_data()

    def load_tree_data(self):
        self.tree.clear()
        try:
            hierarchy = self.manager.get_location_hierarchy()
            self.populate_tree_recursive(self.tree, hierarchy)
            self.tree.expandAll()
        except Exception as e:
            logging.error(f"Error loading tree: {e}")

    def on_item_clicked(self, item, column):
        data = item.data(0, Qt.UserRole)
        if not data: return
        self.lbl_id.setText(str(data['Location_ID']))
        self.lbl_selected_name.setText(data['Location_Name'])
        self.lbl_type.setText(data.get('Type_Name', tr("master_data.locations.val_undefined")))
        self.lbl_zone.setText(data['Temperature_Zone'])
        vis = data.get('Visibility', 'Private')
        self.lbl_visibility.setText(tr("master_data.locations.vis_public_detail") if vis == 'Public' else tr("master_data.locations.vis_private_depot"))
        self.lbl_allow_pos.setText(tr("master_data.locations.val_yes") if data.get('Allow_POS_Sales') else tr("master_data.locations.val_no"))
        parent_item = item.parent()
        self.lbl_parent.setText(parent_item.text(0) if parent_item else tr("master_data.locations.val_root_none"))
        self.set_actions_enabled(True)

    def set_actions_enabled(self, enabled):
        from ui.theme_tokens import set_enabled_with_reason
        reason = tr("master_data.locations.tooltip_disabled_reason")
        set_enabled_with_reason(self.btn_add_child, enabled, reason, tr("master_data.locations.tooltip_add_child"))
        set_enabled_with_reason(self.btn_edit, enabled, reason, tr("master_data.locations.tooltip_edit"))
        set_enabled_with_reason(self.btn_delete, enabled, reason, tr("master_data.locations.tooltip_delete"))
        if not enabled:
            self.lbl_selected_name.setText(tr("master_data.locations.none_selected"))
            self.lbl_id.setText("-")
            self.lbl_type.setText("-")
            self.lbl_zone.setText("-")
            self.lbl_parent.setText("-")
            self.lbl_visibility.setText("-")
            self.lbl_allow_pos.setText("-")

    def _get_types_for_dialog(self):
        return self.manager.get_all_location_types()

    def open_context_menu(self, position):
        item = self.tree.itemAt(position)
        if not item: return
        from ui.icons import get_duotone_icon
        menu = QMenu()
        menu.setStyleSheet("QMenu::item:selected { background-color: #007572; color: white; }")
        act_add = QAction(get_duotone_icon("plus_teal", 16), tr("master_data.locations.ctx_add_child"), self)
        act_edit = QAction(get_duotone_icon("edit", 16), tr("master_data.locations.ctx_edit"), self)
        act_del = QAction(get_duotone_icon("trash", 16), tr("master_data.locations.ctx_delete"), self)
        act_add.triggered.connect(self.add_child_location)
        act_edit.triggered.connect(self.edit_location)
        act_del.triggered.connect(self.delete_location)
        menu.addAction(act_add)
        menu.addAction(act_edit)
        menu.addSeparator()
        menu.addAction(act_del)
        menu.exec(self.tree.viewport().mapToGlobal(position))

    def add_root_location(self):
        types = self._get_types_for_dialog()
        dialog = LocationDialog(location_types=types, parent=self)
        if dialog.exec():
            data = dialog.get_data()
            if data:
                self.manager.add_location(
                    data['Location_Name'], 
                    data['Type_ID'], 
                    data['Temperature_Zone'], 
                    None,
                    visibility=data.get('Visibility', 'Private'),
                    allow_pos_sales=data.get('Allow_POS_Sales', False)
                )
                self.load_tree_data()

    def add_child_location(self):
        current_item = self.tree.currentItem()
        if not current_item: return
        parent_data = current_item.data(0, Qt.UserRole)
        types = self._get_types_for_dialog()
        dialog = LocationDialog(location_types=types, parent=self, parent_name=parent_data['Location_Name'])
        if dialog.exec():
            data = dialog.get_data()
            if data:
                self.manager.add_location(
                    data['Location_Name'], 
                    data['Type_ID'], 
                    data['Temperature_Zone'], 
                    parent_data['Location_ID'],
                    visibility=data.get('Visibility', 'Private'),
                    allow_pos_sales=data.get('Allow_POS_Sales', False)
                )
                self.load_tree_data()

    def edit_location(self):
        current_item = self.tree.currentItem()
        if not current_item: return
        data = current_item.data(0, Qt.UserRole)
        types = self._get_types_for_dialog()
        dialog = LocationDialog(location_types=types, parent=self, data=data)
        if dialog.exec():
            new_data = dialog.get_data()
            if new_data:
                self.manager.update_location(
                    data['Location_ID'], 
                    new_data['Location_Name'], 
                    new_data['Type_ID'], 
                    new_data['Temperature_Zone'], 
                    data.get('Parent_Location_ID'),
                    visibility=new_data.get('Visibility', 'Private'),
                    allow_pos_sales=new_data.get('Allow_POS_Sales', False)
                )
                self.load_tree_data()

    def delete_location(self):
        current_item = self.tree.currentItem()
        if not current_item: return
        data = current_item.data(0, Qt.UserRole)
        if current_item.childCount() > 0:
            QMessageBox.warning(self, tr("master_data.locations.title_warning"), tr("master_data.locations.msg_has_children"))
            return
        if self.manager.delete_location(data['Location_ID']):
            self.load_tree_data()
            self.set_actions_enabled(False)
        else:
            QMessageBox.warning(self, tr("master_data.locations.title_error"), tr("master_data.locations.msg_delete_error"))

    def filter_tree(self, text):
        it = QTreeWidgetItemIterator(self.tree)
        while it.value():
            item = it.value()
            match = text.lower() in item.text(0).lower()
            item.setHidden(not match)
            if match:
                p = item.parent()
                while p: 
                    p.setHidden(False)
                    p.setExpanded(True)
                    p = p.parent()
            it += 1

    def dropEvent(self, event):
        source_item = self.tree.currentItem()
        destination_item = self.tree.itemAt(event.position().toPoint())
        success = False
        if source_item and destination_item and source_item != destination_item:
            source_data = source_item.data(0, Qt.UserRole)
            dest_data = destination_item.data(0, Qt.UserRole)
            success = self.manager.update_location(source_data['Location_ID'], source_data['Location_Name'], source_data['Type_ID'], source_data['Temperature_Zone'], dest_data['Location_ID'])
        elif source_item and not destination_item:
             source_data = source_item.data(0, Qt.UserRole)
             success = self.manager.update_location(source_data['Location_ID'], source_data['Location_Name'], source_data['Type_ID'], source_data['Temperature_Zone'], None)
        if success:
            event.accept()
            QTimer.singleShot(0, self.load_tree_data)
        else:
            event.ignore()