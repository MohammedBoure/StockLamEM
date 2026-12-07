# ui/widgets/master_data/master_data_tabs.py

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QTabWidget)
from i18n import get_translator, is_rtl, tr

from .products_tab import ProductsTab
from .suppliers_tab import SuppliersTab
from .manufacturers_tab import ManufacturersTab
from .locations_tab import LocationsTab
from .waste_reasons_tab import WasteReasonsTab
from .product_families_tab import ProductFamiliesTab
from .external_partners_tab import ExternalPartnersTab 
from .decharge_types_tab import DechargeTypesTab

class MasterDataTabs(QWidget):
    def __init__(self, data_manager):
        super().__init__()
        self.data_manager = data_manager
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 8)
        layout.setSpacing(6)
        self.tabs = QTabWidget()
        self.tabs.setUsesScrollButtons(True)
        self.tabs.tabBar().setExpanding(False)
        
        # 1. تهيئة الواجهات فقط
        self.tab_products = ProductsTab(self.data_manager)
        self.tab_families = ProductFamiliesTab(self.data_manager)
        dm = self.data_manager
        self.tab_suppliers = SuppliersTab(getattr(dm, "suppliers", None))
        self.tab_manufacturers = ManufacturersTab(getattr(dm, "manufacturers", None))
        self.tab_locations = LocationsTab(getattr(dm, "locations", None))
        self.tab_waste = WasteReasonsTab(getattr(dm, "waste_reasons", None))
        self.tab_partners = ExternalPartnersTab(getattr(dm, "partners", None))
        self.tab_clients = None  # Migré vers un espace de travail dédié dans la barre de navigation
        self.tab_decharge_types = DechargeTypesTab(self.data_manager)

        layout.addWidget(self.tabs)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        tab_key_map = {
            self.tab_products: "master_data.tabs.products",
            self.tab_families: "master_data.tabs.families",
            self.tab_suppliers: "master_data.tabs.suppliers",
            self.tab_manufacturers: "master_data.tabs.manufacturers",
            self.tab_partners: "master_data.tabs.partners",
            self.tab_locations: "master_data.tabs.locations",
            self.tab_waste: "master_data.tabs.waste",
            self.tab_decharge_types: "master_data.tabs.decharge_types",
        }
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            key = tab_key_map.get(w)
            if key:
                self.tabs.setTabText(i, tr(key))
