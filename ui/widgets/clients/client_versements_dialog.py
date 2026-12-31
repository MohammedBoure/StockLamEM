# -*- coding: utf-8 -*-
"""
Minimalist, container-free dialog displaying a client's past Versements and current wallet balance.
"""

import logging
from typing import Any, Dict, List, Optional

import shiboken6
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QCompleter,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from i18n import get_translator, is_rtl, tr
from ui.async_loader import (
    attach_loading_bar,
    cancel_async,
    is_sync_test_mode,
    run_async,
    set_loading,
)
from ui.formatting import format_money
from ui.icons import get_duotone_icon

logger = logging.getLogger(__name__)


TX_TYPE_KEYS = (
    "REAL_CASH_VERSEMENT",
    "RETURN_VIRTUAL_CREDIT",
    "SAV_IRREPARABLE_COMPENSATION",
    "SALES_PURCHASE_DEBIT",
    "ADMIN_ADJUSTMENT",
    "CASH_DISBURSEMENT_REFUND",
)


class ClientVersementsDialog(QDialog):
    """Sleek, clutter-free dialog showing past Versement operations and current client balance."""

    clientChanged = Signal(int)

    def __init__(
        self,
        data_manager: Any,
        client_id: Optional[int] = None,
        parent: Optional[QWidget] = None,
        embedded: bool = False,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.default_client_id = client_id
        self._embedded = bool(embedded)
        self._bonds_mgr = getattr(data_manager, "bonds", None)
        if self._bonds_mgr is None and hasattr(data_manager, "db") and data_manager.db:
            try:
                from database.bond_lifecycle_manager import BondLifecycleManager

                self._bonds_mgr = BondLifecycleManager(data_manager.db)
            except Exception:
                self._bonds_mgr = None

        self._initialized = False
        self._clients_loaded = False
        self._clients_loading = False
        self._cached_wallet: Dict[str, Any] = {}
        self._cached_txs: List[Dict[str, Any]] = []
        if self._embedded:
            self.setWindowFlags(Qt.Widget)
        else:
            self.resize(680, 440)
        self._init_ui()
        if self._embedded:
            self.btn_close.setVisible(False)
        self.retranslate_ui()
        self._initialized = True
        get_translator().connect_retranslate(self, self.retranslate_ui)
        if not self._embedded:
            if is_sync_test_mode():
                self._load_clients()
            else:
                QTimer.singleShot(0, self._deferred_initial_load)

    def _deferred_initial_load(self) -> None:
        if shiboken6.isValid(self) and not self._clients_loaded and not self._clients_loading:
            self._load_clients()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._clients_loaded and not self._clients_loading:
            if is_sync_test_mode():
                self._load_clients()
            else:
                QTimer.singleShot(0, self._deferred_initial_load)

    def set_client(self, client_id: Optional[int]) -> None:
        """Select the given client in the embedded Versements tab and refresh wallet data asynchronously."""
        self.default_client_id = int(client_id) if client_id is not None else None
        if client_id is None:
            return
        idx = self.cbo_client.findData(int(client_id))
        if idx >= 0:
            self.cbo_client.blockSignals(True)
            self.cbo_client.setCurrentIndex(idx)
            self.cbo_client.blockSignals(False)
            self.refresh_wallet_data()
        else:
            self._load_clients()

    def _init_ui(self) -> None:
        self.setStyleSheet("""
            QDialog { background-color: #FFFFFF; color: #1E293B; }
            QLabel { border: none; background: transparent; color: #1E293B; }
            QComboBox {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 5px;
                padding: 4px 10px;
                font-size: 12px;
                font-weight: 600;
                color: #0F172A;
            }
            QComboBox:focus { border: 1.5px solid #007572; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(12)

        # Single clean top row: Client Selector + Inline Balance Metrics (no extra containers)
        top_row = QHBoxLayout()
        top_row.setSpacing(12)

        self.cbo_client = QComboBox()
        self.cbo_client.setEditable(True)
        self.cbo_client.setFixedHeight(36)
        self.cbo_client.setMinimumWidth(230)
        self.cbo_client.currentIndexChanged.connect(self.refresh_wallet_data)
        top_row.addWidget(self.cbo_client, 1)

        self.lbl_balance_summary = QLabel()
        self.lbl_balance_summary.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.lbl_balance_summary.setStyleSheet(
            "font-size: 15px; font-weight: 800; color: #0F172A; "
            "background-color: #F0FDFA; border: 1.5px solid #99F6E4; "
            "border-radius: 8px; padding: 6px 14px;"
        )
        top_row.addWidget(self.lbl_balance_summary)

        self.btn_new_deposit = QPushButton()
        self.btn_new_deposit.setObjectName("BtnClientWalletDeposit")
        self.btn_new_deposit.setIcon(get_duotone_icon("kpi_wallet", 15))
        self.btn_new_deposit.setIconSize(QSize(15, 15))
        self.btn_new_deposit.setFixedHeight(36)
        self.btn_new_deposit.setCursor(Qt.PointingHandCursor)
        self.btn_new_deposit.setStyleSheet("""
            QPushButton#BtnClientWalletDeposit {
                background-color: #007572;
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 0 14px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton#BtnClientWalletDeposit:hover { background-color: #005A57; }
        """)
        self.btn_new_deposit.clicked.connect(self._open_new_deposit_dialog)
        top_row.addWidget(self.btn_new_deposit)

        layout.addLayout(top_row)

        # Clean single Table for Versements history
        self.table = QTableWidget(0, 4)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setStyleSheet("""
            QTableWidget {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 5px;
                gridline-color: #F1F5F9;
                selection-background-color: #E6F4F1;
                selection-color: #0F172A;
                alternate-background-color: #F8FAFC;
            }
            QHeaderView::section {
                background-color: #F8FAFC;
                color: #0F172A;
                font-weight: 700;
                font-size: 12px;
                padding: 7px 10px;
                border: none;
                border-bottom: 2px solid #007572;
            }
        """)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        layout.addWidget(self.table, 1)

        # Clean minimal footer
        footer = QHBoxLayout()
        self.lbl_count = QLabel()
        self.lbl_count.setStyleSheet("font-size: 11px; color: #64748B;")
        footer.addWidget(self.lbl_count)
        footer.addStretch()

        self.btn_close = QPushButton()
        self.btn_close.setFixedHeight(36)
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setStyleSheet("""
            QPushButton {
                background-color: #007572;
                color: #FFFFFF;
                font-weight: 700;
                font-size: 12px;
                padding: 0 20px;
                border-radius: 5px;
                border: none;
            }
            QPushButton:hover { background-color: #005A57; }
        """)
        self.btn_close.clicked.connect(self.accept)
        footer.addWidget(self.btn_close)
        layout.addLayout(footer)
        self._loading_bar = attach_loading_bar(self)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("clients.versements.title"))
        if self.cbo_client.lineEdit():
            self.cbo_client.lineEdit().setPlaceholderText(tr("clients.versements.select_placeholder"))
        self.table.setHorizontalHeaderLabels([
            tr("clients.versements.headers.date"),
            tr("clients.versements.headers.operation"),
            tr("clients.versements.headers.amount"),
            tr("clients.versements.headers.balance_after"),
        ])
        self.btn_close.setText(tr("clients.versements.btn_close"))
        if hasattr(self, "btn_new_deposit"):
            self.btn_new_deposit.setText(tr("desks.caisse.desk.btn_new_wallet_versement"))
            self.btn_new_deposit.setToolTip(tr("desks.caisse.desk.btn_new_wallet_versement_tip"))
        if self._initialized:
            self._render_wallet_data()
        else:
            self.lbl_balance_summary.setText(tr("clients.versements.balance_empty"))
            self.lbl_count.setText(tr("clients.versements.count_label", count=0))

    def _load_clients(self) -> None:
        client_mgr = getattr(self.data_manager, "clients", None)
        self._clients_loading = True

        def _fetch():
            if client_mgr and hasattr(client_mgr, "get_all_clients"):
                return client_mgr.get_all_clients() or []
            return []

        def _on_success(clients):
            self._clients_loaded = True
            self._clients_loading = False
            self.cbo_client.blockSignals(True)
            self.cbo_client.clear()

            sel_idx = 0
            for idx, c in enumerate(clients or []):
                cid = int(c.get("Client_ID") or 0)
                cname = str(c.get("Client_Name") or tr("clients.versements.client_fallback", id=cid)).strip()
                phone = str(c.get("Phone") or "").strip()
                label = f"{cname} — {phone}" if phone else cname
                self.cbo_client.addItem(label, cid)
                if self.default_client_id is not None and cid == int(self.default_client_id):
                    sel_idx = idx

            completer = QCompleter(self.cbo_client.model(), self.cbo_client)
            completer.setFilterMode(Qt.MatchContains)
            completer.setCaseSensitivity(Qt.CaseInsensitive)
            self.cbo_client.setCompleter(completer)

            if self.cbo_client.count() > 0:
                self.cbo_client.setCurrentIndex(sel_idx)
            self.cbo_client.blockSignals(False)
            self.refresh_wallet_data()

        def _on_error(err):
            self._clients_loading = False
            logger.debug(f"Could not load clients in ClientVersementsDialog: {err}")

        run_async(
            self,
            "versements_clients",
            _fetch,
            _on_success,
            on_error=_on_error,
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )

    def _open_new_deposit_dialog(self) -> None:
        from ui.widgets.appliance_desks.cashier_desk_view import VersementDialog

        cid_default = self.cbo_client.currentData()
        dlg = VersementDialog(
            self.data_manager,
            default_client_id=int(cid_default) if cid_default else None,
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted:
            self.refresh_wallet_data()

    def refresh_wallet_data(self) -> None:
        cid = self.cbo_client.currentData()
        if cid:
            self.clientChanged.emit(int(cid))
        if not cid or not self._bonds_mgr:
            cancel_async(self, "wallet_data")
            self._cached_wallet = {}
            self._cached_txs = []
            self.lbl_balance_summary.setText(tr("clients.versements.balance_empty"))
            self.table.setRowCount(0)
            self.lbl_count.setText(tr("clients.versements.count_label", count=0))
            return

        client_id = int(cid)
        bonds_mgr = self._bonds_mgr

        def _fetch():
            wallet = bonds_mgr.get_client_wallet(client_id) or {}
            txs = bonds_mgr.get_client_wallet_transactions(client_id, limit=100) or []
            return wallet, txs

        def _on_success(payload):
            wallet, txs = payload
            self._cached_wallet = dict(wallet or {})
            self._cached_txs = list(txs or [])
            self._render_wallet_data()

        def _on_error(err):
            logger.debug(f"Could not refresh wallet data for client {client_id}: {err}")

        run_async(
            self,
            "wallet_data",
            _fetch,
            _on_success,
            on_error=_on_error,
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )

    def _render_wallet_data(self) -> None:
        if not self.cbo_client.currentData() or not self._bonds_mgr:
            self.lbl_balance_summary.setText(tr("clients.versements.balance_empty"))
            self.table.setRowCount(0)
            self.lbl_count.setText(tr("clients.versements.count_label", count=0))
            return

        wallet = self._cached_wallet
        txs = self._cached_txs

        cur_bal = float(wallet.get("current_balance") or 0.0)
        real_bal = float(wallet.get("real_deposit_balance") or 0.0)
        virt_bal = float(wallet.get("virtual_credit_balance") or 0.0)
        currency = tr("clients.tab.currency")

        self.lbl_balance_summary.setText(
            tr(
                "clients.versements.balance_summary",
                current=f"\u2066{format_money(cur_bal)}\u2069",
                real=f"\u2066{format_money(real_bal)}\u2069",
                virtual=f"\u2066{format_money(virt_bal)}\u2069",
            )
        )

        self.table.verticalHeader().setDefaultSectionSize(42)
        amt_font = QFont("Segoe UI", 12, QFont.Bold)
        self.table.setRowCount(0)
        for row, tx in enumerate(txs):
            self.table.insertRow(row)
            dt_str = str(tx.get("Created_At") or "")[:16]
            it_dt = QTableWidgetItem(f"\u2066{dt_str}\u2069")
            it_dt.setFont(QFont("Segoe UI", 10))
            self.table.setItem(row, 0, it_dt)

            raw_type = str(tx.get("Transaction_Type") or "")
            label = tr(f"clients.versements.tx_types.{raw_type}") if raw_type in TX_TYPE_KEYS else raw_type
            notes = str(tx.get("Transaction_Notes") or "").strip()
            op_txt = f"{label} — {notes}" if notes and notes.lower() != label.lower() else label
            self.table.setItem(row, 1, QTableWidgetItem(op_txt))

            amt = float(tx.get("Amount") or 0.0)
            is_debit = raw_type in ("SALES_PURCHASE_DEBIT", "CASH_DISBURSEMENT_REFUND")
            sign = "-" if is_debit else "+"
            it_amt = QTableWidgetItem(f"\u2066{sign} {format_money(amt)} {currency}\u2069")
            it_amt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_amt.setFont(amt_font)
            it_amt.setForeground(QColor("#DC2626" if is_debit else "#15803D"))
            self.table.setItem(row, 2, it_amt)

            bal_after = float(tx.get("Balance_After") or 0.0)
            it_after = QTableWidgetItem(f"\u2066{format_money(bal_after)} {currency}\u2069")
            it_after.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_after.setFont(amt_font)
            it_after.setForeground(QColor("#0F172A"))
            self.table.setItem(row, 3, it_after)

        self.lbl_count.setText(tr("clients.versements.count_label", count=len(txs)))
