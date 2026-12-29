# Inventory Count Manager (`database/inventory_count_manager`)

Manages physical inventory count sessions, scanning, variance reconciliation, and conflict resolution.

## Files and Purpose

- **`__init__.py`** : Composes `InventoryCountManager` from all count mixins.
- **`_base.py`** : Schema checks, normalization, and status constants (`CountBaseMixin`).
- **`_sessions.py`** : Count session lifecycle CRUD (`CountSessionsMixin`).
- **`_counting.py`** : Barcode scan recording, variance computation, and reconciliation (`CountCountingMixin`).
