# ui/widgets/inventory/tabs_batches/_combos.py
"""
تعبئة القوائم المنسدلة: العائلات، الماركات، الأتمتة
"""


from i18n import tr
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
        conn = self.manager.db.get_raw_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT Supplier_ID, Supplier_Name FROM Suppliers WHERE Deleted_At IS NULL ORDER BY Supplier_Name")
        for row in cursor.fetchall():
            self.combo_supplier.addItem(row['Supplier_Name'], row['Supplier_ID'])
        conn.close()
        _adjust_combo_view_width(self.combo_supplier)
    except Exception as e:
        print(f"Error loading suppliers: {e}")


def refresh_filter_combos(self):
    """إعادة تعبئة فلاتر العائلات والعلامات والموردين دون فقدان الاختيار الحالي."""
    combos_and_loaders = (
        ("combo_family", populate_families),
        ("combo_manuf", populate_manufacturers),
        ("combo_automate", populate_automates),
        ("combo_supplier", populate_suppliers),
    )
    for attr, loader in combos_and_loaders:
        combo = getattr(self, attr, None)
        if combo is None:
            continue
        prev_data = combo.currentData()
        combo.blockSignals(True)
        try:
            loader(self)
            if prev_data is not None:
                idx = combo.findData(prev_data)
                if idx >= 0:
                    combo.setCurrentIndex(idx)
        finally:
            combo.blockSignals(False)


