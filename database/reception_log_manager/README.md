# Reception Log Manager (`database/reception_log_manager`)

Manages reception headers (`Reception_Log`), line items, reception barcode allocation, and reception queries.

## Files and Purpose

- **`__init__.py`** : Composes `ReceptionLogManager` from all reception mixins.
- **`_helpers.py`** : Shared column checks, default location resolution, and atomic BR barcode allocation (`ReceptionHelpersMixin`).
- **`_headers.py`** : Reception header creation, discounts, and validation (`ReceptionHeadersMixin`).
- **`_lines.py`** : Reception line creation, updates, and product attribute sync (`ReceptionLinesMixin`).
- **`_queries.py`** : Reception list and detail lookup queries (`ReceptionQueriesMixin`).
