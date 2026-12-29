# Inventory Count Manager Tests (`test/test_inventory_count_manager/`)

Unit tests for `database.inventory_count_manager`, split into focused modules (<= 1,000 lines each) with 67 total tests.

## Files

- **`__init__.py`**: Re-exports shared test fakes and composite `InventoryCountManagerHelperTests`.
- **`_fakes.py`**: Lightweight DB/cursor/movement-log fakes and optional dependency stubs.
- **`test_sessions_and_scan.py`**: Session creation, barcode lookup, scanning, and query tests (26 tests).
- **`test_apply_and_conflicts.py`**: Review, cancel, snapshot conflict detection/resolution, and stock apply tests (23 tests).
- **`test_export_and_errors.py`**: Excel export, exception handling, and edge-case tests (18 tests).
