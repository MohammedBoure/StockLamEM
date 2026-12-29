"""Split unit test package for `database.inventory_count_manager` (67 tests)."""

from ._fakes import (
    ErrorDb,
    FakeConnection,
    FakeCursor,
    FakeDb,
    FakeStockMovementLog,
    HAS_EXCEL_LIB,
    InventoryCountManager,
    make_manager,
    mysql,
)
from .test_apply_and_conflicts import InventoryCountManagerApplyConflictTests
from .test_export_and_errors import InventoryCountManagerExportErrorTests
from .test_sessions_and_scan import InventoryCountManagerSessionsScanTests


class InventoryCountManagerHelperTests(
    InventoryCountManagerSessionsScanTests,
    InventoryCountManagerApplyConflictTests,
    InventoryCountManagerExportErrorTests,
):
    """Compatibility composite class combining all split test mixins."""


__all__ = [
    "ErrorDb",
    "FakeConnection",
    "FakeCursor",
    "FakeDb",
    "FakeStockMovementLog",
    "HAS_EXCEL_LIB",
    "InventoryCountManager",
    "InventoryCountManagerApplyConflictTests",
    "InventoryCountManagerExportErrorTests",
    "InventoryCountManagerHelperTests",
    "InventoryCountManagerSessionsScanTests",
    "make_manager",
    "mysql",
]
