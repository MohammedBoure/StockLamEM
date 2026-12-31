# ui/widgets/location_tree_combo.py

import logging
import shiboken6
from PySide6.QtWidgets import QComboBox, QTreeView, QFrame
from PySide6.QtGui import QStandardItemModel, QStandardItem
from PySide6.QtCore import Qt, QTimer
from i18n import get_translator, is_rtl, tr
from ui.async_loader import is_sync_test_mode, run_async


def _qta_icon(icon_name: str, color: str = '#007572'):
    """Lazy qtawesome icon helper so hidden LocationTreeComboBox avoids eager FontAwesome load."""
    try:
        import qtawesome as qta
        return qta.icon(icon_name, color=color)
    except Exception:
        return None

class LocationTreeComboBox(QComboBox):
    """
    مكون مخصص يظهر المواقع بشكل شجري هرمي مع أيقونات احترافية.
    """
    def __init__(self, location_manager, parent=None, defer_load: bool = False):
        super().__init__(parent)
        self.manager = location_manager
        self._defer_load = bool(defer_load)
        self._locations_loaded = False
        self._pending_location_id = None
        self._init_timer = QTimer(self)
        self._init_timer.setSingleShot(True)
        self._init_timer.timeout.connect(self._on_scheduled_refresh)

        # إعداد العرض ليكون شجرياً
        self.tree_view = QTreeView()
        self.tree_view.setFrameShape(QFrame.NoFrame)
        self.tree_view.setEditTriggers(QTreeView.NoEditTriggers)
        self.tree_view.setSelectionBehavior(QTreeView.SelectRows)
        self.tree_view.setHeaderHidden(True)
        self.tree_view.setExpandsOnDoubleClick(True)
        self.tree_view.setAnimated(True)
        # زيادة المسافة البادئة قليلاً لتوضيح الهرمية
        self.tree_view.setIndentation(20)

        self.setView(self.tree_view)
        self.setModel(QStandardItemModel(self))

        # إدراج العنصر الافتراضي فوراً بدون استعلام قاعدة البيانات (وتأجيل qtawesome إذا كان مخفياً)
        self._reset_model_with_root(with_icon=not self._defer_load)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

        if not self._defer_load:
            if is_sync_test_mode():
                self.refresh_locations()
            else:
                self._init_timer.start(0)

    def _reset_model_with_root(self, with_icon: bool = True):
        model = self.model()
        model.clear()
        root_item = QStandardItem(f" {tr('inventory.location_tree.all_locations')}")
        root_item.setData(None, Qt.UserRole)
        if with_icon:
            ic = _qta_icon('fa5s.map-marked-alt', color='#007572')
            if ic is not None:
                root_item.setIcon(ic)
        model.appendRow(root_item)
        return model

    def _on_scheduled_refresh(self):
        if shiboken6.isValid(self):
            self.refresh_locations()

    def showEvent(self, event):
        super().showEvent(event)
        if self._defer_load and not self._locations_loaded:
            if is_sync_test_mode():
                self.refresh_locations()
            elif not self._init_timer.isActive():
                self._init_timer.start(0)

    def retranslate_ui(self):
        direction = Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
        self.setLayoutDirection(direction)
        self.tree_view.setLayoutDirection(direction)
        model = self.model()
        if model and model.rowCount() > 0:
            root_item = model.item(0)
            if root_item is not None and root_item.data(Qt.UserRole) is None:
                root_item.setText(f" {tr('inventory.location_tree.all_locations')}")

    def refresh_locations(self):
        if self._init_timer.isActive():
            self._init_timer.stop()

        prev_loc_id = (
            self._pending_location_id
            if self._pending_location_id is not None
            else self.currentData(Qt.UserRole)
        )
        mgr = self.manager

        def _fetch():
            if mgr is None:
                return ("empty", [])
            if hasattr(mgr, 'get_location_hierarchy'):
                return ("hierarchy", mgr.get_location_hierarchy() or [])
            return ("flat", mgr.get_all_locations_flat() or [])

        def _on_success(payload):
            kind, data = payload
            self.blockSignals(True)
            try:
                model = self._reset_model_with_root()
                if kind == "hierarchy":
                    self._populate_tree(model.invisibleRootItem(), data)
                elif kind == "flat":
                    box_icon = _qta_icon('fa5s.box', color='#007572')
                    for loc in data:
                        item = QStandardItem(loc['Location_Name'])
                        item.setData(loc['Location_ID'], Qt.UserRole)
                        if box_icon is not None:
                            item.setIcon(box_icon)
                        model.appendRow(item)
                self.tree_view.expandAll()
                self._locations_loaded = True
                target_id = self._pending_location_id if self._pending_location_id is not None else prev_loc_id
                self._pending_location_id = None
                if target_id is not None:
                    self.select_location_id(target_id)
                else:
                    self.setCurrentIndex(0)
            finally:
                self.blockSignals(False)

        def _on_error(e):
            logging.error(f"Error loading location tree: {e}")

        run_async(
            self,
            "location_tree_refresh",
            _fetch,
            _on_success,
            on_error=_on_error,
        )

    def _populate_tree(self, parent_item, children_list):
        """دالة تكرارية لبناء الشجرة مع توزيع الأيقونات حسب النوع"""
        for node in children_list:
            item = QStandardItem(node['Location_Name'])
            item.setData(node['Location_ID'], Qt.UserRole)
            
            # تحديد نوع الموقع لاختيار الأيقونة المناسبة (نفس المنطق المتبع في LocationsTab)
            loc_type = node.get('Type_Name', "")
            has_children = len(node.get('children', [])) > 0
            
            # منطق اختيار الأيقونة
            icon_name = 'fa5s.box' # الافتراضي: علبة/موقع تخزين
            if loc_type == "Bâtiment": 
                icon_name = 'fa5s.building'
            elif loc_type == "Salle": 
                icon_name = 'fa5s.door-open'
            elif loc_type in ["Réfrigérateur", "Congélateur"]: 
                icon_name = 'fa5s.snowflake'
            elif loc_type == "Étagère": 
                icon_name = 'fa5s.layer-group'
            elif has_children:
                # إذا كان مجلداً عادياً أو نوعاً غير محدد وله أبناء
                icon_name = 'fa5s.folder-open'
            
            # تعيين الأيقونة بلون Teal الموحد للبرنامج
            ic = _qta_icon(icon_name, color='#007572')
            if ic is not None:
                item.setIcon(ic)
            parent_item.appendRow(item)
            
            # التكرار للأبناء
            if has_children:
                self._populate_tree(item, node['children'])

    def get_current_location_id(self):
        """إرجاع المعرف المحدد حالياً"""
        cur = self.currentData(Qt.UserRole)
        if cur is None and not self._locations_loaded and self._pending_location_id is not None:
            return self._pending_location_id
        return cur

    def select_location_id(self, location_id):
        """تحديد موقع برمجياً (يمكن تطويره للبحث العميق في الشجرة)"""
        if location_id is None:
            self._pending_location_id = None
            self.setCurrentIndex(0)
            return

        model = self.model()
        indexes = model.match(model.index(0, 0), Qt.UserRole, location_id, 1, Qt.MatchRecursive)
        if indexes:
            self._pending_location_id = None
            idx = indexes[0]
            self.tree_view.setCurrentIndex(idx)
            # For QComboBox with tree view, to force the display text update:
            self.setRootModelIndex(idx.parent())
            self.setCurrentIndex(idx.row())
            self.setRootModelIndex(model.index(-1, -1)) # Reset root model index for popup
        elif not self._locations_loaded:
            self._pending_location_id = location_id
