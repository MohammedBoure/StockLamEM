# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/appliance_workflow_tab.py
====================================================
Unified Multi-Desk Operational Workflow Hub:
1. Bureau des Commandes (Order Desk) - Theoretical orders & Multi-Scanner / Multi-Session
2. Bureau Caisse (Caisse Desk) - Bon C, Bon Crédit (Admin Auth), Bon de Livraison, Versement, Bon de Retour
3. Bureau de Sortie (Dispatch Desk) - Physical barcode & N° de Série scanning -> Bon de Sortie
4. Service Après-Vente (SAV / Réparation) - 4-stage pipeline & Irreparable Versement Virtuel
5. Lots & N° de Série (Batches & Serials) - Mark, Name, Categorie, Coloure, Batch Serials
"""

import logging
import threading
from typing import Optional, Set

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from i18n import get_translator, is_rtl, tr
from ui.hardware.raw_input_filter import MultiScannerHIDManager
from ui.icons import get_duotone_icon
from ui.widgets.appliance_desks._theme import (
    BORDER_CONTROL,
    BORDER_SUBTLE,
    BRAND_TEAL,
    CANVAS_BG,
    CARD_BG,
    SLATE_OUTLINE_QSS,
    SUBTLE_BG,
    TEXT_BODY,
    TEXT_PRIMARY,
)
from ui.widgets.appliance_desks.cashier_desk_view import CashierDeskWidget
from ui.widgets.appliance_desks.dispatch_desk_view import DispatchDeskWidget
from ui.widgets.appliance_desks.facilite_desk_view import FaciliteDeskWidget
from ui.widgets.appliance_desks.order_desk_view import OrderDeskWidget
from ui.widgets.sav.sav_kanban_view import SAVKanbanWidget

logger = logging.getLogger(__name__)


class ApplianceWorkflowTab(QWidget):
    """
    Main Operational Workflow Container connecting Order Desk, Caisse, Dispatch Desk,
    SAV 4-Stage Pipeline, and Product/Batch Serial Registry with RBAC enforcement
    and Multi-Scanner HID routing.
    """

    _sync_sig_fetched = Signal(str)

    def __init__(
        self,
        db_manager=None,
        data_manager=None,
        user_manager=None,
        current_user_id: int = 1,
        user_permissions: Optional[Set[str]] = None,
        hid_manager: Optional[MultiScannerHIDManager] = None,
        parent: Optional[QWidget] = None,
        include_sav: bool = False,
        include_facilite: bool = False,
    ):
        super().__init__(parent)
        self.include_sav = include_sav
        self.include_facilite = include_facilite
        self.data_manager = data_manager or db_manager
        self.db_manager = self.data_manager
        self.user_manager = user_manager or getattr(self.data_manager, "users", None)
        self.current_user_id = current_user_id
        self.user_permissions = user_permissions
        self.hid_manager = hid_manager or MultiScannerHIDManager()

        self._last_sync_sig: Optional[str] = None
        self._sync_poll_in_flight: bool = False
        self._sync_sig_fetched.connect(self._on_sync_sig_fetched)
        self.setObjectName("ApplianceWorkflowTab")
        self.setStyleSheet(f"QWidget#ApplianceWorkflowTab {{ background-color: {CANVAS_BG}; }}")
        self._build_ui()
        self._connect_cross_desk_signals()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.apply_rbac_permissions(self.user_permissions)

        # Lightweight cross-PC live sync watcher across Commandes, Caisse, and Sortie Magasin
        self._cross_pc_sync_timer = QTimer(self)
        self._cross_pc_sync_timer.setInterval(8_000)
        self._cross_pc_sync_timer.timeout.connect(self._poll_cross_pc_sync)
        self._cross_pc_sync_timer.start()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(0)

        # Minimalist underline sub-desk tabs with generous touch-friendly hit area
        self.desk_tabs = QTabWidget(self)
        self.desk_tabs.setDocumentMode(True)
        self.desk_tabs.setIconSize(QSize(16, 16))
        self.desk_tabs.setStyleSheet(f"""
            QTabWidget::pane {{
                border: none;
                border-top: 1px solid {BORDER_SUBTLE};
                background: {CANVAS_BG};
                top: -1px;
                padding-top: 8px;
            }}
            QTabBar::tab {{
                background: transparent;
                color: {TEXT_BODY};
                border: none;
                border-bottom: 2px solid transparent;
                padding: 10px 18px;
                margin-right: 4px;
                font-size: 13px;
                font-weight: 600;
                min-height: 22px;
            }}
            QTabBar::tab:selected {{
                background: transparent;
                color: {BRAND_TEAL};
                font-weight: 700;
                border-bottom: 2.5px solid {BRAND_TEAL};
            }}
            QTabBar::tab:hover:!selected {{
                background: {SUBTLE_BG};
                color: {TEXT_PRIMARY};
                border-radius: 6px 6px 0 0;
            }}
        """)

        self.corner_frame = QWidget(self.desk_tabs)
        corner_frame = self.corner_frame
        corner_frame.setObjectName("WorkflowCornerWidget")
        corner_frame.setStyleSheet("QWidget#WorkflowCornerWidget { background: transparent; border: none; }")
        corner_layout = QHBoxLayout(corner_frame)
        corner_layout.setContentsMargins(0, 0, 2, 6)
        corner_layout.setSpacing(6)

        self.refresh_all_btn = QPushButton("Actualiser")
        self.refresh_all_btn.setIcon(get_duotone_icon("refresh", 16))
        self.refresh_all_btn.setIconSize(QSize(16, 16))
        self.refresh_all_btn.setCursor(Qt.PointingHandCursor)
        self.refresh_all_btn.setFixedHeight(34)
        self.refresh_all_btn.setToolTip("Actualiser tous les bureaux (Commandes, Caisse, Sortie Magasin)")
        self.refresh_all_btn.setStyleSheet(SLATE_OUTLINE_QSS + "QPushButton { padding: 0 14px; font-size: 12px; }")
        self.refresh_all_btn.clicked.connect(self.refresh_all_desks)
        corner_layout.addWidget(self.refresh_all_btn)
        self.desk_tabs.setCornerWidget(corner_frame, Qt.TopLeftCorner if is_rtl() else Qt.TopRightCorner)

        self.order_desk = OrderDeskWidget(
            data_manager=self.data_manager,
            hid_manager=self.hid_manager,
            parent=self,
        )
        self.cashier_desk = CashierDeskWidget(
            data_manager=self.data_manager,
            parent=self,
        )
        self.dispatch_desk = DispatchDeskWidget(
            data_manager=self.data_manager,
            hid_manager=self.hid_manager,
            parent=self,
        )
        self.dispatch_desk._sync_managed_by_parent = True
        self.batch_registry_desk = None

        self.desk_tabs.addTab(
            self.order_desk,
            get_duotone_icon("pos", 18),
            "1. Commandes",
        )
        self.desk_tabs.addTab(
            self.cashier_desk,
            get_duotone_icon("payment", 18),
            "2. Caisse",
        )
        self.desk_tabs.addTab(
            self.dispatch_desk,
            get_duotone_icon("barcode_scan", 18),
            "3. Gestion Magasin",
        )
        if getattr(self, "include_facilite", False):
            self.facilite_desk = FaciliteDeskWidget(
                data_manager=self.data_manager,
                parent=self,
            )
            self.desk_tabs.addTab(
                self.facilite_desk,
                get_duotone_icon("debts", 18),
                "4. التقسيط CCP",
            )
        else:
            self.facilite_desk = None
        if getattr(self, "include_sav", False):
            self.sav_desk = SAVKanbanWidget(
                data_manager=self.data_manager,
                parent=self,
            )
            self.desk_tabs.addTab(
                self.sav_desk,
                get_duotone_icon("wrench_sav", 18),
                "4. Service Après-Vente (SAV)",
            )
        else:
            self.sav_desk = None

        layout.addWidget(self.desk_tabs, 1)

    def _connect_cross_desk_signals(self) -> None:
        """Connect operational lifecycle transitions across desks in real time."""
        self.order_desk.bonCGenerated.connect(self._on_order_created)
        self.order_desk.bonCreditRequested.connect(self._on_order_created)
        self.order_desk.bonLivraisonGenerated.connect(self._on_order_created)
        self.cashier_desk.orderSettled.connect(self._on_caisse_settled)
        if hasattr(self.cashier_desk, "queueUpdated"):
            self.cashier_desk.queueUpdated.connect(self._sync_desk_tab_badges)
        self.dispatch_desk.stockDispatched.connect(self._on_dispatch_completed)
        self.desk_tabs.currentChanged.connect(self._on_desk_tab_changed)

    def _on_desk_tab_changed(self, idx: int) -> None:
        w = self.desk_tabs.widget(idx)
        if w is self.cashier_desk:
            self._sync_desk_tab_badges()
            if hasattr(self.cashier_desk, "txt_scan_bon"):
                self.cashier_desk.txt_scan_bon.setFocus()
        elif w is self.order_desk:
            self._sync_desk_tab_badges()
        elif w is self.dispatch_desk:
            self._sync_desk_tab_badges()
            if hasattr(self.dispatch_desk, "_focus_primary_input"):
                self.dispatch_desk._focus_primary_input()
            elif hasattr(self.dispatch_desk, "txt_order_search"):
                self.dispatch_desk.txt_order_search.setFocus()

    def retranslate_ui(self) -> None:
        rtl = is_rtl()
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
        if hasattr(self, "corner_frame") and self.corner_frame is not None:
            target_corner = Qt.TopLeftCorner if rtl else Qt.TopRightCorner
            other_corner = Qt.TopRightCorner if rtl else Qt.TopLeftCorner
            if self.desk_tabs.cornerWidget(target_corner) is not self.corner_frame:
                if self.desk_tabs.cornerWidget(other_corner) is self.corner_frame:
                    self.desk_tabs.setCornerWidget(None, other_corner)
                self.desk_tabs.setCornerWidget(self.corner_frame, target_corner)
        self.refresh_all_btn.setText(tr("desks.workflow.btn_refresh_all"))
        self.refresh_all_btn.setToolTip(tr("desks.workflow.btn_refresh_all_tooltip"))
        o_idx = self.desk_tabs.indexOf(self.order_desk)
        if o_idx >= 0:
            self.desk_tabs.setTabText(o_idx, tr("desks.workflow.tab_orders"))
        if getattr(self, "facilite_desk", None) is not None:
            f_idx = self.desk_tabs.indexOf(self.facilite_desk)
            if f_idx >= 0:
                self.desk_tabs.setTabText(f_idx, "4. التقسيط CCP" if rtl else "4. Facilité CCP")
        if getattr(self, "sav_desk", None) is not None:
            s_idx = self.desk_tabs.indexOf(self.sav_desk)
            if s_idx >= 0:
                sav_lbl = tr("desks.workflow.tab_sav")
                if getattr(self, "facilite_desk", None) is not None and sav_lbl.startswith("4."):
                    sav_lbl = "5." + sav_lbl[2:]
                self.desk_tabs.setTabText(s_idx, sav_lbl)
        self._sync_desk_tab_badges()

    def _sync_desk_tab_badges(self) -> None:
        """Displays live pending counts directly on Caisse and Sortie Magasin tab labels."""
        if not hasattr(self, "desk_tabs"):
            return
        c_count = len(getattr(self.cashier_desk, "_orders_queue", []) or [])
        c_idx = self.desk_tabs.indexOf(self.cashier_desk)
        if c_idx >= 0:
            c_base = tr("desks.workflow.tab_caisse")
            self.desk_tabs.setTabText(c_idx, f"{c_base} ({c_count})" if c_count > 0 else c_base)

        all_disp = getattr(self.dispatch_desk, "_all_dispatch_orders", getattr(self.dispatch_desk, "_dispatch_orders", [])) or []
        d_count = sum(
            1
            for o in all_disp
            if not (o.get("Is_Completed") or str(o.get("Status") or "").upper() in ("COMPLETED", "DISPATCHED_PENDING_COD"))
        )
        d_idx = self.desk_tabs.indexOf(self.dispatch_desk)
        if d_idx >= 0:
            d_base = tr("desks.workflow.tab_dispatch")
            self.desk_tabs.setTabText(d_idx, f"{d_base} ({d_count})" if d_count > 0 else d_base)

    def _on_order_created(self, payload: dict) -> None:
        self.cashier_desk.refresh_queue()
        if self.batch_registry_desk:
            self.batch_registry_desk.refresh_products()
        self._sync_desk_tab_badges()

    def _on_caisse_settled(self, order_num: str, bond_type: str) -> None:
        self.dispatch_desk.refresh_dispatch_queue()
        self.order_desk.refresh_catalog()
        self._sync_desk_tab_badges()

    def _on_dispatch_completed(self, order_num: str, serials_list: list) -> None:
        self.order_desk.refresh_catalog()
        if self.batch_registry_desk:
            self.batch_registry_desk.refresh_products()
            if hasattr(self.batch_registry_desk, "refresh_traceability"):
                self.batch_registry_desk.refresh_traceability()
        self._sync_desk_tab_badges()

    def _on_catalog_updated(self) -> None:
        self.order_desk.refresh_catalog()
        if self.batch_registry_desk and hasattr(self.batch_registry_desk, "refresh_traceability"):
            self.batch_registry_desk.refresh_traceability()

    def _poll_cross_pc_sync(self) -> None:
        """Fetch lightweight DB sync signature off the UI thread to prevent micro-stutters."""
        from PySide6.QtWidgets import QApplication
        if self._sync_poll_in_flight:
            return
        if QApplication.activeModalWidget() is not None:
            return
        if not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        get_sig = getattr(self.data_manager.bonds, "get_sync_signature", None)
        if not callable(get_sig):
            return

        self._sync_poll_in_flight = True

        def _worker() -> None:
            sig_val = ""
            try:
                res = get_sig()
                if isinstance(res, str):
                    sig_val = res
            except Exception as err:
                logger.debug(f"Background sync poll error: {err}")
            finally:
                try:
                    self._sync_sig_fetched.emit(sig_val)
                except RuntimeError:
                    pass

        threading.Thread(target=_worker, name="stocklam-sync-poll", daemon=True).start()

    def _on_sync_sig_fetched(self, sig: str) -> None:
        """Apply sync updates safely on the Qt main thread only when DB signature changed."""
        self._sync_poll_in_flight = False
        if not sig:
            return
        if self._last_sync_sig is None:
            self._last_sync_sig = sig
            return
        if sig == self._last_sync_sig:
            return
        self._last_sync_sig = sig

        from PySide6.QtWidgets import QApplication
        if QApplication.activeModalWidget() is not None:
            return

        # Keep Caisse synchronized only when idle (not typing scan code or cash amount)
        if hasattr(self.cashier_desk, "refresh_queue"):
            scan_txt = getattr(self.cashier_desk, "txt_scan_bon", None)
            cash_txt = getattr(self.cashier_desk, "txt_cash", None)
            caisse_busy = self.cashier_desk.isVisible() and (
                (scan_txt is not None and bool(scan_txt.text().strip()))
                or (cash_txt is not None and cash_txt.hasFocus())
            )
            if not caisse_busy:
                self.cashier_desk.refresh_queue()

        # Keep Sortie Magasin & basement [MONTER_MAGASIN] sound alerts synchronized even when hidden
        if hasattr(self.dispatch_desk, "refresh_dispatch_queue"):
            d_active = getattr(self.dispatch_desk, "_active_dialog", None)
            d_search = getattr(self.dispatch_desk, "txt_order_search", None)
            if d_active is None and not (self.dispatch_desk.isVisible() and d_search is not None and d_search.text().strip()):
                if hasattr(self.dispatch_desk, "_refresh_target_pc_state"):
                    self.dispatch_desk._refresh_target_pc_state()
                self.dispatch_desk.refresh_dispatch_queue()

        self._sync_desk_tab_badges()

    def refresh_all_desks(self) -> None:
        self.order_desk.refresh_catalog()
        self.cashier_desk.refresh_queue()
        self.dispatch_desk.refresh_dispatch_queue()
        if getattr(self, "facilite_desk", None) is not None and hasattr(self.facilite_desk, "refresh_data"):
            self.facilite_desk.refresh_data()
        if getattr(self, "sav_desk", None) is not None:
            self.sav_desk.refresh_tickets()
        if self.batch_registry_desk:
            self.batch_registry_desk.refresh_products()
            if hasattr(self.batch_registry_desk, "refresh_traceability"):
                self.batch_registry_desk.refresh_traceability()
        self._sync_desk_tab_badges()

    def apply_rbac_permissions(self, permissions: Optional[Set[str]] = None) -> None:
        """
        Restrict access to each desk tab according to the user's tab permissions
        (tab_desk_order, tab_desk_caisse, tab_desk_dispatch, tab_desk_facilite, tab_desk_sav).
        """
        if permissions is None:
            return
        self.user_permissions = set(permissions)

        if "admin" in self.user_permissions or "*" in self.user_permissions:
            for idx in range(self.desk_tabs.count()):
                self.desk_tabs.setTabEnabled(idx, True)
                self.desk_tabs.setTabVisible(idx, True)
            return

        desk_perm_rules = []
        for widget, allowed_set in (
            (getattr(self, "order_desk", None), {"tab_desk_order"}),
            (getattr(self, "cashier_desk", None), {"tab_desk_caisse"}),
            (getattr(self, "dispatch_desk", None), {"tab_desk_dispatch"}),
            (getattr(self, "facilite_desk", None), {"tab_desk_facilite"}),
            (
                getattr(self, "sav_desk", None) if getattr(self, "include_sav", False) else None,
                {"tab_desk_sav", "nav_sav"},
            ),
        ):
            if widget is None:
                continue
            tab_idx = self.desk_tabs.indexOf(widget)
            if tab_idx >= 0:
                desk_perm_rules.append((tab_idx, allowed_set))

        first_enabled = None
        for tab_idx, allowed_set in desk_perm_rules:
            allowed = bool(self.user_permissions & allowed_set)
            self.desk_tabs.setTabEnabled(tab_idx, allowed)
            self.desk_tabs.setTabVisible(tab_idx, allowed)
            if allowed and first_enabled is None:
                first_enabled = tab_idx

        if first_enabled is not None and not self.desk_tabs.isTabEnabled(self.desk_tabs.currentIndex()):
            self.desk_tabs.setCurrentIndex(first_enabled)
