# Master Data Dialogs (`ui/widgets/master_data/dialogs/`)

Modular CRUD dialog package used by the **Données de Base** workspace (`ui/widgets/master_data/`).

## Files and Purpose

- **`__init__.py`**: Public facade exporting `BaseDialog`, `LocationTypeInputDialog`, `ProductDialog`, `ManufacturerDialog`, `SupplierDialog`, `LocationDialog`, `WasteReasonDialog`, `ProductFamilyDialog`, `PackagingUnitDialog`, and `ClientDialog`.
- **`_base.py`**: Shared `BaseDialog` base class and common dialog helpers.
- **`_catalog_entities.py`**: `ManufacturerDialog`, `PackagingUnitDialog`, and `ProductFamilyDialog`.
- **`_commercial.py`**: `ClientDialog` and `SupplierDialog`.
- **`_product.py`**: `ProductDialog` for catalog product creation and editing.
- **`_warehouse.py`**: `LocationDialog`, `LocationTypeInputDialog`, and `WasteReasonDialog`.
