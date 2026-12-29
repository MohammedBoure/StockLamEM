# -*- coding: utf-8 -*-

"""Main DispatchDeskWidget composing UI, polling, filtering, table, and action mixins."""

from typing import Any, Dict, List, Optional
from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QWidget
from i18n import get_translator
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

    def __init__(
        self,
        data_manager=None,
        hid_manager: Optional[MultiScannerHIDManager] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.hid_manager = hid_manager or MultiScannerHIDManager()
        self.hid_manager.bind_scanner_to_session("SCANNER_DISPATCH", "DISPATCH_DESK_SESSION")
        self.hid_manager.register_session_callback(
            "DISPATCH_DESK_SESSION",
            lambda dev_id, code: self.process_scanned_barcode(code),
        )

        self._all_dispatch_orders: List[Dict[str, Any]] = []
        self._dispatch_orders: List[Dict[str, Any]] = []
        self._last_interacted_order_id: Optional[int] = None
        self._active_dialog: Optional[DispatchBonScanDialog] = None
        self._sync_managed_by_parent: bool = False
        self._last_sync_sig: Optional[str] = None
        self._cached_target_device: Optional[Dict[str, str]] = None
        self._target_device_loaded: bool = False
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.refresh_dispatch_queue()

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

        # Live voice/task notification poller for basement Magasinier (every 10s)
        self._wt_poll_timer = QTimer(self)
        self._wt_poll_timer.setInterval(20_000)
        self._wt_poll_timer.timeout.connect(self._refresh_warehouse_tasks_banner)
        self._wt_poll_timer.start()
        QTimer.singleShot(1200, self._refresh_warehouse_tasks_banner)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self._focus_primary_input)

    def _focus_primary_input(self) -> None:
        if hasattr(self, "txt_order_search"):
            self.txt_order_search.setFocus()
