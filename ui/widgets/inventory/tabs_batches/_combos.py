# ui/widgets/inventory/tabs_batches/_combos.py
"""
تعبئة القوائم المنسدلة: العائلات، الماركات، الأتمتة، الموردين
"""

import logging

from i18n import tr
from ui.async_loader import run_async
from ui.icons import get_duotone_icon


def _adjust_combo_view_width(combo):
    """توسيع قائمة العرض لتلائم أطول نص"""
    width = combo.width()
    fm    = combo.fontMetrics()
    for i in range(combo.count()):
        text_width = fm.horizontalAdvance(combo.itemText(i)) + 52
        if text_width > width:
            width = text_width
    combo.view().setMinimumWidth(width)


def _fetch_suppliers_list(manager):
    """Pure-Python fetch of active suppliers safe for worker threads."""
    rows = []
    if hasattr(manager, "db") and hasattr(manager.db, "get_raw_connection"):
        conn = None
        cursor = None
        try:
            conn = manager.db.get_raw_connection()
            cursor = conn.cursor(dictionary=True)
            cursor.execute(
                "SELECT Supplier_ID, Supplier_Name FROM Suppliers WHERE Deleted_At IS NULL ORDER BY Supplier_Name"
            )
            fetched = cursor.fetchall()
            if isinstance(fetched, list):
                rows = fetched
        except Exception as e:
            logging.error(f"Error loading suppliers: {e}")
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
    if not rows and hasattr(manager, "suppliers") and hasattr(manager.suppliers, "get_all_suppliers"):
        try:
            sup_rows = manager.suppliers.get_all_suppliers()
            if isinstance(sup_rows, list):
                rows = sup_rows
        except Exception:
            pass
    return rows


def fetch_filter_combos_data(manager, include_automates: bool = False) -> dict:
    """Pure-Python worker helper fetching all filter dropdown rows off the main UI thread."""
    families = []
    manufacturers = []
    automates = None
    suppliers = []

    try:
        if hasattr(manager, "families"):
            families = list(manager.families.get_all_families() or [])
    except Exception:
        families = []

    try:
        if hasattr(manager, "manufacturers"):
            manufacturers = list(manager.manufacturers.get_all_manufacturers() or [])
    except Exception:
        manufacturers = []

    if include_automates:
        automates = []
        try:
            if hasattr(manager, "automates"):
                automates = list(manager.automates.get_all_automates() or [])
        except Exception:
            automates = []

    suppliers = _fetch_suppliers_list(manager)

    return {
        "families": families,
        "manufacturers": manufacturers,
        "automates": automates,
        "suppliers": suppliers,
    }


def _apply_combo_rows(combo, icon_name: str, all_key: str, rows, name_key: str, id_key: str):
    if combo is None:
        return
    prev_data = combo.currentData()
    combo.blockSignals(True)
    try:
        combo.clear()
        combo.addItem(get_duotone_icon(icon_name, 15), tr(all_key), None)
        for item in rows or []:
            if isinstance(item, dict) and name_key in item and id_key in item:
                combo.addItem(item[name_key], item[id_key])
        _adjust_combo_view_width(combo)
        if prev_data is not None:
            idx = combo.findData(prev_data)
            if idx >= 0:
                combo.setCurrentIndex(idx)
    finally:
        combo.blockSignals(False)


def apply_filter_combos_data(self, combos_data: dict):
    """Apply pre-fetched combo payloads on the main GUI thread preserving active selections."""
    if not isinstance(combos_data, dict):
        return
    _apply_combo_rows(
        getattr(self, "combo_family", None),
        "tag_family",
        "inventory.batches.filters.all_families",
        combos_data.get("families"),
        "Family_Name",
        "Family_ID",
    )
    _apply_combo_rows(
        getattr(self, "combo_manuf", None),
        "brand_badge",
        "inventory.batches.filters.all_manufs",
        combos_data.get("manufacturers"),
        "Manuf_Name",
        "Manuf_ID",
    )
    if combos_data.get("automates") is not None:
        _apply_combo_rows(
            getattr(self, "combo_automate", None),
            "cpu_automate",
            "inventory.batches.filters.all_automates",
            combos_data.get("automates"),
            "Automate_Name",
            "Automate_ID",
        )
    _apply_combo_rows(
        getattr(self, "combo_supplier", None),
        "supplier",
        "inventory.batches.filters.all_suppliers",
        combos_data.get("suppliers"),
        "Supplier_Name",
        "Supplier_ID",
    )


def populate_families(self):
    self.combo_family.clear()
    self.combo_family.addItem(get_duotone_icon("tag_family", 15), tr("inventory.batches.filters.all_families"), None)
    try:
        if hasattr(self.manager, 'families'):
            for f in self.manager.families.get_all_families():
                self.combo_family.addItem(f['Family_Name'], f['Family_ID'])
        _adjust_combo_view_width(self.combo_family)
    except Exception:
        pass


def populate_manufacturers(self):
    self.combo_manuf.clear()
    self.combo_manuf.addItem(get_duotone_icon("brand_badge", 15), tr("inventory.batches.filters.all_manufs"), None)
    try:
        if hasattr(self.manager, 'manufacturers'):
            for m in self.manager.manufacturers.get_all_manufacturers():
                self.combo_manuf.addItem(m['Manuf_Name'], m['Manuf_ID'])
        _adjust_combo_view_width(self.combo_manuf)
    except Exception:
        pass


def populate_automates(self):
    self.combo_automate.clear()
    self.combo_automate.addItem(get_duotone_icon("cpu_automate", 15), tr("inventory.batches.filters.all_automates"), None)
    try:
        if hasattr(self.manager, 'automates'):
            for a in self.manager.automates.get_all_automates():
                self.combo_automate.addItem(a['Automate_Name'], a['Automate_ID'])
        _adjust_combo_view_width(self.combo_automate)
    except Exception:
        pass


def populate_suppliers(self):
    if not hasattr(self, 'combo_supplier'):
        return
    self.combo_supplier.clear()
    self.combo_supplier.addItem(get_duotone_icon("supplier", 15), tr("inventory.batches.filters.all_suppliers"), None)
    try:
        for row in _fetch_suppliers_list(self.manager):
            self.combo_supplier.addItem(row['Supplier_Name'], row['Supplier_ID'])
        _adjust_combo_view_width(self.combo_supplier)
    except Exception as e:
        logging.error(f"Error loading suppliers: {e}")


def refresh_filter_combos(self):
    """إعادة تعبئة فلاتر العائلات والعلامات والموردين بشكل غير متزامن دون فقدان الاختيار الحالي."""
    include_automates = hasattr(self, "combo_automate") and not self.combo_automate.isHidden()
    mgr = self.manager
    run_async(
        self,
        "batches_filter_combos",
        lambda: fetch_filter_combos_data(mgr, include_automates=include_automates),
        lambda payload: apply_filter_combos_data(self, payload),
    )


