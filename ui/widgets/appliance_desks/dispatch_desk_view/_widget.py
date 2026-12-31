# -*- coding: utf-8 -*-

"""Main DispatchDeskWidget composing UI, polling, filtering, table, and action mixins."""

from typing import Any, Dict, List, Optional
from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QWidget
import shiboken6
from i18n import get_translator
from ui.async_loader import attach_loading_bar, is_sync_test_mode
from ui.hardware.raw_input_filter import MultiScannerHIDManager
from ui.widgets.appliance_desks.dispatch_bon_scan_dialog import DispatchBonScanDialog
import logging
from ._actions import _DispatchActionsMixin
from ._filters import _DispatchFiltersMixin
from ._table import _DispatchTableMixin
from ._target_pc import _DispatchTargetPcMixin
from ._ui import _DispatchDeskUiMixin

logger = logging.getLogger("StockLam.UI.DispatchDesk")


class DispatchDeskWidget(
    _DispatchDeskUiMixin,
    _DispatchTargetPcMixin,
    _DispatchFiltersMixin,
    _DispatchTableMixin,
    _DispatchActionsMixin,
    QWidget,
):
    """
    Sortie Magasin workspace listing pending and completed Bons with filters
    and launching the large DispatchBonScanDialog for fresh scanning & Bon de Sortie / Bon Rouge confirmation.
    """

    stockDispatched = Signal(str, list)
    queueUpdated = Signal()

    def __init__(
        self,
        data_manager=None,
        hid_manager: Optional[MultiScannerHIDManager] = None,
        parent=None,
        defer_until_visible: bool = False,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.hid_manager = hid_manager or MultiScannerHIDManager()
        self.hid_manager.bind_scanner_to_session("SCANNER_DISPATCH", "DISPATCH_DESK_SESSION")
        self.hid_manager.register_session_callback(
            "DISPATCH_DESK_SESSION",
            lambda dev_id, code: self.process_scanned_barcode(code),
        )

        self._defer_until_visible: bool = bool(defer_until_visible)
        self._initial_load_done: bool = False
        self._loading_bar = None
        self._transporters_cache: List[Dict[str, Any]] = []
        self._returns_by_oid: Optional[Dict[int, float]] = None
        self._cached_be_slips: Optional[List[Dict[str, Any]]] = None
        self._pending_be_count: Optional[int] = None
        self._entry_traces_count: int = 0
        self._all_dispatch_orders: List[Dict[str, Any]] = []
        self._dispatch_orders: List[Dict[str, Any]] = []
        self._last_interacted_order_id: Optional[int] = None
        self._active_dialog: Optional[DispatchBonScanDialog] = None
        self._sync_managed_by_parent: bool = False
        self._last_sync_sig: Optional[str] = None
        self._cached_target_device: Optional[Dict[str, str]] = None
        self._target_device_loaded: bool = False
        self._init_ui()
        self._loading_bar = attach_loading_bar(self)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        if is_sync_test_mode():
            self.ensure_initial_loaded()
        elif not self._defer_until_visible:
            QTimer.singleShot(0, self.ensure_initial_loaded)

        # Lightweight standalone cross-PC change poll (skipped if ApplianceWorkflowTab coordinates sync)
        self._bring_up_poll_timer = QTimer(self)
        self._bring_up_poll_timer.setInterval(10_000)
        self._bring_up_poll_timer.timeout.connect(self._poll_bring_up_updates)
        self._bring_up_poll_timer.start()

        # Repeat bring-up sound reminder every 15s ONLY when [MONTER_MAGASIN] is pending
        self._bring_up_reminder_timer = QTimer(self)
        self._bring_up_reminder_timer.setInterval(15_000)
        self._bring_up_reminder_timer.timeout.connect(self._check_bring_up_reminder)
        self._bring_up_reminder_timer.start()

        # Repeat urgent sortie sound reminder every 5 minutes (300_000 ms) ONLY when [URGENT] is pending
        self._urgent_reminder_timer = QTimer(self)
        self._urgent_reminder_timer.setInterval(300_000)
        self._urgent_reminder_timer.timeout.connect(self._check_urgent_reminder)
        self._urgent_reminder_timer.start()

        # Live voice/task notification poller for basement Magasinier (async every 20s)
        self._wt_poll_timer = QTimer(self)
        self._wt_poll_timer.setInterval(20_000)
        self._wt_poll_timer.timeout.connect(self._refresh_warehouse_tasks_banner)
        self._wt_poll_timer.start()
        if not self._defer_until_visible and not is_sync_test_mode():
            QTimer.singleShot(1200, self._refresh_warehouse_tasks_banner)

    def ensure_initial_loaded(self) -> None:
        """Triggers initial async queue, transporters, target-PC, and banner loads once."""
        if not shiboken6.isValid(self) or self._initial_load_done:
            return
        self._initial_load_done = True
        self.refresh_dispatch_queue()
        if not is_sync_test_mode():
            QTimer.singleShot(250, self._refresh_warehouse_tasks_banner)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._initial_load_done:
            if is_sync_test_mode():
                self.ensure_initial_loaded()
            else:
                QTimer.singleShot(0, self.ensure_initial_loaded)
        QTimer.singleShot(0, self._focus_primary_input)

    def _focus_primary_input(self) -> None:
        if hasattr(self, "txt_order_search"):
            self.txt_order_search.setFocus()
