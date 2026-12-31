# ui/widgets/master_data/master_data_tabs.py

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget, QVBoxLayout, QTabWidget
from i18n import get_translator, is_rtl, tr

from .products_tab import ProductsTab


class _LazyMasterDataTab(QWidget):
    """Lightweight placeholder tab that constructs the real Master Data tab on first show/access."""

    def __init__(self, factory, parent=None):
        super().__init__(parent)
        self._factory = factory
        self._inner = None
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)

    @property
    def _has_loaded(self) -> bool:
        return bool(self._inner is not None and getattr(self._inner, "_has_loaded", False))

    def ensure_built(self):
        if self._inner is None:
            self._inner = self._factory()
            self._layout.addWidget(self._inner)
        return self._inner

    def ensure_loaded(self, force: bool = False):
        inner = self.ensure_built()
        if hasattr(inner, "ensure_loaded"):
            inner.ensure_loaded(force=force)

    def showEvent(self, event):
        super().showEvent(event)
        self.ensure_loaded()

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        if self._inner is not None and hasattr(self._inner, "retranslate_ui"):
            self._inner.retranslate_ui()

    def __getattr__(self, name):
        inner = self.ensure_built()
        return getattr(inner, name)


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

        # 1. تهيئة التبويب الافتراضي (المنتجات) فقط، وتأجيل بناء وتحميل باقي التبويبات حتى أول فتح
        dm = self.data_manager
        self.tab_products = ProductsTab(dm, defer_initial_load=True)

        def _make_families():
            from .product_families_tab import ProductFamiliesTab
            return ProductFamiliesTab(dm, defer_initial_load=True)

        def _make_suppliers():
            from .suppliers_tab import SuppliersTab
            return SuppliersTab(getattr(dm, "suppliers", None), defer_initial_load=True)

        def _make_manufacturers():
            from .manufacturers_tab import ManufacturersTab
            return ManufacturersTab(getattr(dm, "manufacturers", None), defer_initial_load=True)

        def _make_decharge_types():
            from .decharge_types_tab import DechargeTypesTab
            return DechargeTypesTab(dm, defer_initial_load=True)

        def _make_transporters():
            from .transporters_tab import TransportersTab
            return TransportersTab(dm, defer_initial_load=True)

        self.tab_families = _LazyMasterDataTab(_make_families)
        self.tab_suppliers = _LazyMasterDataTab(_make_suppliers)
        self.tab_manufacturers = _LazyMasterDataTab(_make_manufacturers)
        self.tab_clients = None  # Migré vers un espace de travail dédié dans la barre de navigation
        self.tab_decharge_types = _LazyMasterDataTab(_make_decharge_types)
        self.tab_transporters = _LazyMasterDataTab(_make_transporters)

        self.tabs.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(self.tabs)

    def _on_tab_changed(self, idx: int):
        if not self.isVisible():
            return
        w = self.tabs.widget(idx)
        if w is not None and hasattr(w, "ensure_loaded"):
            w.ensure_loaded()

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        tab_key_map = {
            self.tab_products: "master_data.tabs.products",
            self.tab_families: "master_data.tabs.families",
            self.tab_suppliers: "master_data.tabs.suppliers",
            self.tab_manufacturers: "master_data.tabs.manufacturers",
            self.tab_decharge_types: "master_data.tabs.decharge_types",
            self.tab_transporters: "master_data.tabs.transporters",
        }
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            key = tab_key_map.get(w)
            if key:
                self.tabs.setTabText(i, tr(key))
