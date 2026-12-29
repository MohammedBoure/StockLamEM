# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/order_desk_view
==========================================
Order Desk UI package (Bureau des Commandes - مكتب الطلبات).

Re-exports the complete public API of the former monolithic
``order_desk_view.py`` module (including ``QSettings`` for existing test patches).
"""

from PySide6.QtCore import QSettings

from ._constants import (
    COLOR_PALETTE,
    DANGER_BTN_STYLE,
    OUTLINE_BTN_STYLE,
    PRIMARY_BTN_STYLE,
    SLATE_OUTLINE_BTN_STYLE,
    TABLE_STYLE,
    _fmt_order_money,
    get_color_hex,
    logger,
    qta,
)
from ._delegates import (
    _CartProductCellDelegate,
    _OrderCellTextDelegate,
    _OrderStockBadgeDelegate,
)
from ._dialogs import DeliveryHourPickerDialog, OrderDeliveryDetailsDialog
from ._view import OrderDeskWidget
from ._widgets import (
    AddActionCellWidget,
    CartPriceEditor,
    CartQtyStepper,
    CartRemoveCellWidget,
    ColorBadgeWidget,
    ColorFilterBadge,
    ProductPriceWidget,
)

__all__ = [
    "AddActionCellWidget",
    "COLOR_PALETTE",
    "CartPriceEditor",
    "CartQtyStepper",
    "CartRemoveCellWidget",
    "ColorBadgeWidget",
    "ColorFilterBadge",
    "DANGER_BTN_STYLE",
    "DeliveryHourPickerDialog",
    "OUTLINE_BTN_STYLE",
    "OrderDeliveryDetailsDialog",
    "OrderDeskWidget",
    "PRIMARY_BTN_STYLE",
    "ProductPriceWidget",
    "QSettings",
    "SLATE_OUTLINE_BTN_STYLE",
    "TABLE_STYLE",
    "get_color_hex",
    "logger",
    "qta",
]
