# Inventory Batch Manager (`database/inventory_batch_manager`)

Manages stock batches, barcode generation, direct/order receptions, pricing, and stock operations.

## Files and Purpose

- **`__init__.py`** : Composes `InventoryBatchManager` from all batch mixins.
- **`_barcode.py`** : Internal BR/EAN-13 barcode generation and collision checks (`BatchBarcodeMixin`).
- **`_queries_pricing.py`** : Batch inventory listings, cost/selling price queries, and lookup helpers (`BatchQueriesPricingMixin`).
- **`_reception.py`** : Direct batch insertion and reception validation (`BatchReceptionMixin`).
- **`_stock_ops.py`** : Atomic stock adjustments, retail extraction, and unpack/transfer operations (`BatchStockOpsMixin`).
