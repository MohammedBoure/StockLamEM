# ui/widgets/inventory/tabs_batches/_permissions.py
"""
إدارة الصلاحيات: إخفاء/إظهار العناصر حسب دور المستخدم
"""

import logging
from ._table import _can_view_financials

def apply_role_permissions(self, role=None):
    """إخفاء البيانات المالية تماماً لمن لا يملك صلاحية tab_inv_financials الصريحة."""
    hide_fin = not _can_view_financials(self)

    self.table.setColumnHidden(3, True)  # Prix U. HT toujours masqué
    self.table.setColumnHidden(23, True) # Groupe Vente supprimé
    for col in (4, 5, 6, 19, 20, 21):
        self.table.setColumnHidden(col, hide_fin)

    if hasattr(self, 'lbl_total_value'):
        self.lbl_total_value.setVisible(not hide_fin)

    if hasattr(self, 'btn_sales_price'):
        self.btn_sales_price.setVisible(not hide_fin)

    logging.info(
        f"BatchesTab: Visibility set dynamically based on permissions. "
        f"Financials Hidden: {hide_fin}"
    )
