# ui/widgets/inventory/inventory_view.py

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QTabWidget)
from i18n import get_translator, is_rtl, tr
from .tabs_batches import BatchesTab
from ..history import MovementHistoryTab
from .tabs_dispatch import DispatchTab
import logging

class InventoryTab(QWidget):
    def __init__(self, data_manager):
        super().__init__()
        self.data_manager = data_manager
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        
        # تهيئة الواجهتين الخاصتين بالمخزون فقط
        self.batches_tab = BatchesTab(self.data_manager)
        self.dispatch_tab = DispatchTab(self.data_manager)
        
        # ❌ حذفنا self.history_tab من هنا
        
        # ربط الإشارات الضرورية
        self.dispatch_tab.data_changed.connect(self.batches_tab.load_data)
        self.batches_tab.data_changed.connect(self.dispatch_tab.load_inventory_data)
        
        layout.addWidget(self.tabs)

    def retranslate_tab_titles(self):
        if not hasattr(self, "tabs"):
            return
        for widget, key in (
            (getattr(self, "batches_tab", None), "inventory.tabs.stock_actuel"),
            (getattr(self, "dispatch_tab", None), "inventory.tabs.transfer_consumption"),
        ):
            if widget is not None:
                idx = self.tabs.indexOf(widget)
                if idx != -1:
                    self.tabs.setTabText(idx, tr(key))

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.retranslate_tab_titles()

    def showEvent(self, event):
        super().showEvent(event)
        self.retranslate_tab_titles()

    def apply_role_permissions(self, role=None):
        """
        تحكم الصلاحيات يتم ديناميكياً عبر مفاتيح Permissions في main_window.py وBatchesTab
        دون الاعتماد على اسم الدور (Role).
        """
        if hasattr(self.batches_tab, 'apply_role_permissions'):
            self.batches_tab.apply_role_permissions()