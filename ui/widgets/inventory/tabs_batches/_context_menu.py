# ui/widgets/inventory/tabs_batches/_context_menu.py
"""
قائمة السياق (Right-Click) مع قواعد الصلاحيات
"""

from PySide6.QtWidgets import QMenu
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction

from i18n import is_rtl, tr
from ui.icons import get_duotone_icon
from ui.navigation_permissions import has_permission
from ._table import get_widget_user


def show_context_menu(self, pos):
    index = self.table.indexAt(pos)
    if not index.isValid():
        return

    item = self.table.item(index.row(), 0)
    batch_data = item.data(Qt.UserRole) if item else None
    if not batch_data:
        return

    user = get_widget_user(self)

    menu = QMenu(self)
    menu.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
    menu.setStyleSheet("""
        QMenu {
            background-color: #FFFFFF;
            border: 1px solid #CBD5E1;
            padding: 4px;
            border-radius: 6px;
        }
        QMenu::item {
            padding: 6px 20px 6px 10px;
            border-radius: 4px;
            font-size: 12px;
            color: #1E293B;
        }
        QMenu::item:selected {
            background-color: #E6F4F1;
            color: #0E7471;
        }
        QMenu::separator {
            height: 1px;
            background: #E2E8F0;
            margin: 4px 6px;
        }
    """)

    # --- عرض تفاصيل المنتوج والدفعة ---
    _add_action(menu, tr("inventory.batches.context.batch_details"), lambda: self.show_batch_details(), "statement")
    if batch_data.get('Is_Split') or batch_data.get('Split_Partner_ID'):
        _add_action(
            menu,
            tr("inventory.batches.context.view_split_items"),
            lambda: self.show_split_products_dialog(batch_data),
            "package_unit",
        )
    menu.addSeparator()

    # --- سجل الباركود حسب صلاحية التتبع (nav_history) ---
    if has_permission(user, "nav_history"):
        search_term = (
            batch_data.get('Internal_Barcode')
            or batch_data.get('Barcode')
            or batch_data.get('Product_Name')
        )
        _add_action(menu, tr("inventory.batches.context.view_history"),
                    lambda: self.go_to_history(search_term), "barcode_scan")

    # --- تعديل الشكوى ---
    _add_action(menu, tr("inventory.batches.context.edit_reclamation"), lambda: self.edit_reclamation(batch_data), "reclamations")

    # --- تعديل أسعار البيع وسجل الأسعار حسب صلاحية القيم المالية (tab_inv_financials) ---
    if has_permission(user, "tab_inv_financials"):
        _add_action(menu, tr("inventory.batches.context.modify_prices"), lambda: self.open_modify_sales_prices(batch_data), "valuation")
        _add_action(menu, tr("inventory.batches.context.price_history"), lambda: self.open_price_history(batch_data), "history")

    # --- وصول الاستلام حسب صلاحيات المشتريات ---
    if batch_data.get('Product_ID') and has_permission(user, "tab_proc_reception"):
        _add_action(
            menu, tr("inventory.batches.context.view_product_receptions"),
            lambda: self.go_to_product_receptions(
                batch_data['Product_ID'], batch_data.get('Product_Name', '')
            ),
            "receipt_in",
        )

    menu.addSeparator()

    # --- طباعة (للجميع) ---
    _add_action(menu, tr("inventory.batches.context.print_label"), self.print_batch_label, "label_tag")

    menu.exec(self.table.viewport().mapToGlobal(pos))


def _add_action(menu, label, slot, icon_name=None):
    action = QAction(label, menu)
    if icon_name:
        action.setIcon(get_duotone_icon(icon_name, 16))
    action.triggered.connect(slot)
    menu.addAction(action)
