# -*- coding: utf-8 -*-

"""
Large modal dialog package for Sortie Magasin (Dispatch Desk) verification,
transporter assignment, delivery info editing, and admin forced exit override.
"""

from PySide6.QtWidgets import QMessageBox

from ._constants import BON_ROUGE_CTA_QSS, _FORCE_AUTH_PERM_KEYS
from ._dialogs import (
    DispatchAdminForceModal,
    OrderDeliveryInfoDialog,
    QuickTransporterDialog,
)
from ._scan_dialog import DispatchBonScanDialog

__all__ = [
    "BON_ROUGE_CTA_QSS",
    "_FORCE_AUTH_PERM_KEYS",
    "DispatchAdminForceModal",
    "QuickTransporterDialog",
    "OrderDeliveryInfoDialog",
    "DispatchBonScanDialog",
    "QMessageBox",
]
