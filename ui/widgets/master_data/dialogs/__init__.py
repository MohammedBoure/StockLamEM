# ui/widgets/master_data/dialogs/__init__.py
"""
Master Data Dialogs package.
Organizes CRUD dialogs cleanly into base, product, catalog entities, commercial partners/clients, and warehouse.
"""

from ._base import BaseDialog
from ._catalog_entities import ManufacturerDialog, PackagingUnitDialog, ProductFamilyDialog
from ._commercial import ClientDialog, PartnerDialog, SupplierDialog
from ._product import ProductDialog
from ._warehouse import LocationDialog, LocationTypeInputDialog, WasteReasonDialog

__all__ = [
    "BaseDialog",
    "LocationTypeInputDialog",
    "ProductDialog",
    "ManufacturerDialog",
    "SupplierDialog",
    "LocationDialog",
    "WasteReasonDialog",
    "ProductFamilyDialog",
    "PackagingUnitDialog",
    "PartnerDialog",
    "ClientDialog",
]
