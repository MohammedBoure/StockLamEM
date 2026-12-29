# -*- coding: utf-8 -*-
"""Inventory dialogs package (`ui.widgets.inventory.dialogs`)."""

from ._auth_return import AdminStockAuthDialog, DirectBonRetourDialog
from ._base_widgets import BarcodeLineEdit, NumericSpinBox, _retranslate_base_dialog_buttons
from ._pricing import ModifySalesPricesDialog, PriceHistoryDialog
from ._stock_ops import AdjustmentDialog, BatchDetailsDialog, WasteDialog
from ._unpack_transfer import UnpackTransferDialog

__all__ = [
    "BarcodeLineEdit",
    "NumericSpinBox",
    "_retranslate_base_dialog_buttons",
    "WasteDialog",
    "AdjustmentDialog",
    "BatchDetailsDialog",
    "UnpackTransferDialog",
    "PriceHistoryDialog",
    "ModifySalesPricesDialog",
    "AdminStockAuthDialog",
    "DirectBonRetourDialog",
]
