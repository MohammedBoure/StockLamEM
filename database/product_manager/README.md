# Product Manager (`database/product_manager`)

Manages the `Products_Master` catalog, barcodes, references, split pairs, and zero-price linked companion bundles.

## Files and Purpose

- **`__init__.py`** : Composes `ProductManager` (decorated with `@log_methods()`) and re-exports barcode/SQL helpers.
- **`_helpers.py`** : Shared SQL reference fragments, `generate_random_barcode_candidate`, and `ensure_non_unique_barcode_location_index`.
- **`_crud.py`** : Core product CRUD, barcode generation, barcode lookup (`get_product_by_barcode`), references, and search (`ProductCrudMixin`).
- **`_split_pairs.py`** : Split-pair column checks, resolution, healing, and stock details (`ProductSplitPairsMixin`).
- **`_companions.py`** : Linked companion table setup and bundle lookup queries (`ProductCompanionsMixin`).
