# -*- coding: utf-8 -*-
"""ClientStatementDialog main class composing UI, ledger, and PDF mixins."""

import shiboken6
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog

from i18n import get_translator
from ui.async_loader import is_sync_test_mode
from ._statement_ledger import _ClientStatementLedgerMixin
from ._statement_pdf import _ClientStatementPdfMixin
from ._statement_ui import _ClientStatementUIMixin


class ClientStatementDialog(
    _ClientStatementUIMixin,
    _ClientStatementLedgerMixin,
    _ClientStatementPdfMixin,
    QDialog,
):
    """
    Dialogue de Relevé de Compte Client (Customer Account Statement).
    Affiche l'historique financier complet (Factures, Règlements, Avoirs),
    calcule le solde initial, les mouvements et le solde progressif,
    et permet l'exportation PDF A4 formaté.
    """

    def __init__(self, data_manager, client_id=None, parent=None, embedded: bool = False):
        super().__init__(parent)
        self.data_manager = data_manager
        self.client_id = client_id
        self._embedded = bool(embedded)
        self.client_manager = data_manager.clients
        self.ledger_data = {}
        self._open_detail_dialogs = []
        self._initialized = False

        if self._embedded:
            self.setWindowFlags(Qt.Widget)
        else:
            self.setWindowFlags(Qt.Window | Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint)
            self.resize(1100, 700)
            self.setMinimumSize(680, 440)

        self.init_ui()
        if self._embedded and hasattr(self, "btn_top_close"):
            self.btn_top_close.setVisible(False)
        self.retranslate_ui()
        self._initialized = True
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self._set_preset_dates("this_month")
        if self.client_id is not None:
            if is_sync_test_mode():
                self.load_ledger()
            else:
                QTimer.singleShot(0, self._deferred_initial_load)

    def _deferred_initial_load(self) -> None:
        if shiboken6.isValid(self) and self.client_id is not None:
            self.load_ledger()

    def showEvent(self, event):
        super().showEvent(event)
        if not getattr(self, "_embedded", False):
            self.showMaximized()

    def set_client(self, client_id) -> None:
        """Switch the displayed ledger to `client_id` asynchronously without blocking."""
        if client_id is None:
            self.client_id = None
            self.load_ledger()
            return
        self.client_id = int(client_id)
        self.load_ledger()
