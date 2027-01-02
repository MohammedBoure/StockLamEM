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
from typing import Optional, Set

import shiboken6
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout, QPushButton, QTabWidget, QVBoxLayout, QWidget,
)

from i18n import get_translator, is_rtl, tr
from ui.async_loader import is_sync_test_mode, run_async
from ui.hardware.raw_input_filter import MultiScannerHIDManager
from ui.icons import get_duotone_icon
from ui.widgets.appliance_desks._theme import (
    BORDER_SUBTLE, BRAND_TEAL, CANVAS_BG, SLATE_OUTLINE_QSS, SUBTLE_BG, TEXT_BODY, TEXT_PRIMARY,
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

        self._cashier_desk: Optional[CashierDeskWidget] = None
        self._dispatch_desk: Optional[DispatchDeskWidget] = None
        self._cached_caisse_count: int = 0
        self._cached_dispatch_count: int = 0
        self._badge_fetch_in_flight: bool = False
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
        if not is_sync_test_mode():
            QTimer.singleShot(0, self._ensure_current_desk_loaded)
            QTimer.singleShot(200, self._refresh_tab_badges_async)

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

        self.refresh_all_btn = QPushButton()
        self.refresh_all_btn.setIcon(get_duotone_icon("refresh", 16))
        self.refresh_all_btn.setIconSize(QSize(16, 16))
        self.refresh_all_btn.setCursor(Qt.PointingHandCursor)
        self.refresh_all_btn.setFixedHeight(34)
        self.refresh_all_btn.setStyleSheet(SLATE_OUTLINE_QSS + "QPushButton { padding: 0 14px; font-size: 12px; }")
        self.refresh_all_btn.clicked.connect(self.refresh_all_desks)
        corner_layout.addWidget(self.refresh_all_btn)
        self.desk_tabs.setCornerWidget(corner_frame, Qt.TopLeftCorner if is_rtl() else Qt.TopRightCorner)

        self.order_desk = OrderDeskWidget(
            data_manager=self.data_manager,
            hid_manager=self.hid_manager,
            parent=self,
            defer_until_visible=True,
        )
        # Lazy-mount heavy secondary desks (Caisse & Sortie Magasin) on first tab click
        # or attribute access so Page 14 enters instantly without polishing 2 hidden desks!
        self._caisse_slot = QWidget(self)
        self._caisse_slot_layout = QVBoxLayout(self._caisse_slot)
        self._caisse_slot_layout.setContentsMargins(0, 0, 0, 0)
        self._caisse_slot_layout.setSpacing(0)

        self._dispatch_slot = QWidget(self)
        self._dispatch_slot_layout = QVBoxLayout(self._dispatch_slot)
        self._dispatch_slot_layout.setContentsMargins(0, 0, 0, 0)
        self._dispatch_slot_layout.setSpacing(0)

        self.batch_registry_desk = None

        self.desk_tabs.addTab(
            self.order_desk,
            get_duotone_icon("pos", 18),
            tr("desks.workflow.tab_orders"),
        )
        self.desk_tabs.addTab(
            self._caisse_slot,
            get_duotone_icon("payment", 18),
            tr("desks.workflow.tab_caisse"),
        )
        self.desk_tabs.addTab(
            self._dispatch_slot,
            get_duotone_icon("barcode_scan", 18),
            tr("desks.workflow.tab_dispatch"),
        )
        if getattr(self, "include_facilite", False):
            self.facilite_desk = FaciliteDeskWidget(
                data_manager=self.data_manager,
                parent=self,
            )
            self.desk_tabs.addTab(
                self.facilite_desk,
                get_duotone_icon("debts", 18),
                tr("desks.workflow.tab_facilite"),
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
                tr("desks.workflow.tab_sav"),
            )
        else:
            self.sav_desk = None

        layout.addWidget(self.desk_tabs, 1)

    @property
    def cashier_desk(self) -> CashierDeskWidget:
        if self._cashier_desk is None:
            desk = CashierDeskWidget(
                data_manager=self.data_manager,
                parent=self._caisse_slot,
                defer_until_visible=True,
            )
            self._cashier_desk = desk
            self._caisse_slot_layout.addWidget(desk, 1)
            desk.orderSettled.connect(self._on_caisse_settled)
            if hasattr(desk, "queueUpdated"):
                desk.queueUpdated.connect(self._sync_desk_tab_badges)
        return self._cashier_desk

    @cashier_desk.setter
    def cashier_desk(self, value: Optional[CashierDeskWidget]) -> None:
        self._cashier_desk = value

    @property
    def dispatch_desk(self) -> DispatchDeskWidget:
        if self._dispatch_desk is None:
            desk = DispatchDeskWidget(
                data_manager=self.data_manager,
                hid_manager=self.hid_manager,
                parent=self._dispatch_slot,
                defer_until_visible=True,
            )
            desk._sync_managed_by_parent = True
            self._dispatch_desk = desk
            self._dispatch_slot_layout.addWidget(desk, 1)
            if hasattr(desk, "queueUpdated"):
                desk.queueUpdated.connect(self._sync_desk_tab_badges)
            desk.stockDispatched.connect(self._on_dispatch_completed)
        return self._dispatch_desk

    @dispatch_desk.setter
    def dispatch_desk(self, value: Optional[DispatchDeskWidget]) -> None:
        self._dispatch_desk = value

    def _connect_cross_desk_signals(self) -> None:
        """Connect operational lifecycle transitions across desks in real time."""
        self.order_desk.bonCGenerated.connect(self._on_order_created)
        self.order_desk.bonCreditRequested.connect(self._on_order_created)
        self.order_desk.bonLivraisonGenerated.connect(self._on_order_created)
        if is_sync_test_mode():
            # Keep eager construction in sync unit tests that assert signal wiring immediately
            _ = self.cashier_desk
            _ = self.dispatch_desk
        self.desk_tabs.currentChanged.connect(self._on_desk_tab_changed)

    def _ensure_desk_loaded(self, widget: Optional[QWidget]) -> None:
        if widget is None or not shiboken6.isValid(widget):
            return
        if widget is self._caisse_slot:
            widget = self.cashier_desk
        elif widget is self._dispatch_slot:
            widget = self.dispatch_desk
        if hasattr(widget, "ensure_initial_loaded") and not getattr(widget, "_initial_load_done", False):
            widget.ensure_initial_loaded()

    def _ensure_current_desk_loaded(self) -> None:
        if not shiboken6.isValid(self) or not hasattr(self, "desk_tabs"):
            return
        self._ensure_desk_loaded(self.desk_tabs.currentWidget())

    def _on_desk_tab_changed(self, idx: int) -> None:
        w = self.desk_tabs.widget(idx)
        # Let Qt paint the tab switch immediately, then lazily load/focus on the next tick.
        if w is self._caisse_slot:
            def _load_caisse():
                if not shiboken6.isValid(self):
                    return
                desk = self.cashier_desk
                self._ensure_desk_loaded(desk)
                self._sync_desk_tab_badges()
                if hasattr(desk, "txt_scan_bon"):
                    desk.txt_scan_bon.setFocus()
            QTimer.singleShot(0, _load_caisse)
        elif w is self.order_desk:
            def _load_order():
                if not shiboken6.isValid(self):
                    return
                self._ensure_desk_loaded(w)
                self._sync_desk_tab_badges()
            QTimer.singleShot(0, _load_order)
        elif w is self._dispatch_slot:
            def _load_dispatch():
                if not shiboken6.isValid(self):
                    return
                desk = self.dispatch_desk
                self._ensure_desk_loaded(desk)
                self._sync_desk_tab_badges()
                if hasattr(desk, "_focus_primary_input"):
                    desk._focus_primary_input()
                elif hasattr(desk, "txt_order_search"):
                    desk.txt_order_search.setFocus()
            QTimer.singleShot(0, _load_dispatch)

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
                self.desk_tabs.setTabText(f_idx, tr("desks.workflow.tab_facilite"))
        if getattr(self, "sav_desk", None) is not None:
            s_idx = self.desk_tabs.indexOf(self.sav_desk)
            if s_idx >= 0:
                sav_lbl = tr("desks.workflow.tab_sav")
                if getattr(self, "facilite_desk", None) is not None and sav_lbl.startswith("4."):
                    sav_lbl = "5." + sav_lbl[2:]
                self.desk_tabs.setTabText(s_idx, sav_lbl)
        self._sync_desk_tab_badges()

    def _refresh_tab_badges_async(self) -> None:
        """Fetch live pending Caisse & Sortie Magasin counts off the UI thread (zero lag)."""
        if self._badge_fetch_in_flight or is_sync_test_mode():
            return
        db = getattr(self.data_manager, "db", None)
        if db is None:
            return
        self._badge_fetch_in_flight = True

        def _query_counts():
            c_cnt = 0
            d_cnt = 0
            with db.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                try:
                    cur.execute(
                        "SELECT "
                        "SUM(CASE WHEN Status = 'CONFIRMED_PENDING_PAYMENT' THEN 1 ELSE 0 END) AS c_cnt, "
                        "SUM(CASE WHEN Status IN ('PAID_PENDING_DISPATCH', 'APPROVED_CREDIT_PENDING_DISPATCH', "
                        "'APPROVED_LIVRAISON_PENDING_DISPATCH', 'PARTIALLY_DISPATCHED') THEN 1 ELSE 0 END) AS d_cnt "
                        "FROM Sales_Orders_Theoretical"
                    )
                    row = cur.fetchone() or {}
                    c_cnt = int(row.get("c_cnt") or 0)
                    d_cnt = int(row.get("d_cnt") or 0)
                finally:
                    cur.close()
            return (c_cnt, d_cnt)

        def _apply(res) -> None:
            self._badge_fetch_in_flight = False
            if isinstance(res, tuple) and len(res) == 2:
                self._cached_caisse_count = int(res[0] or 0)
                self._cached_dispatch_count = int(res[1] or 0)
                self._sync_desk_tab_badges()

        run_async(
            self,
            "workflow_badge_counts",
            _query_counts,
            _apply,
            on_error=lambda _e: setattr(self, "_badge_fetch_in_flight", False),
        )

    def _sync_desk_tab_badges(self) -> None:
        """Displays live pending counts directly on Caisse and Sortie Magasin tab labels."""
        if not hasattr(self, "desk_tabs"):
            return
        c_desk = getattr(self, "_cashier_desk", None)
        if c_desk is not None and getattr(c_desk, "_initial_load_done", False):
            c_count = len(getattr(c_desk, "_orders_queue", []) or [])
            self._cached_caisse_count = c_count
        else:
            c_count = int(getattr(self, "_cached_caisse_count", 0) or 0)
        c_idx = self.desk_tabs.indexOf(self._caisse_slot)
        if c_idx >= 0:
            c_base = tr("desks.workflow.tab_caisse")
            c_txt = f"{c_base} ({c_count})" if c_count > 0 else c_base
            if self.desk_tabs.tabText(c_idx) != c_txt:
                self.desk_tabs.setTabText(c_idx, c_txt)

        d_desk = getattr(self, "_dispatch_desk", None)
        if d_desk is not None and getattr(d_desk, "_initial_load_done", False):
            all_disp = getattr(d_desk, "_all_dispatch_orders", getattr(d_desk, "_dispatch_orders", [])) or []
            d_count = sum(
                1
                for o in all_disp
                if not (o.get("Is_Completed") or str(o.get("Status") or "").upper() in ("COMPLETED", "DISPATCHED_PENDING_COD"))
            )
            self._cached_dispatch_count = d_count
        else:
            d_count = int(getattr(self, "_cached_dispatch_count", 0) or 0)
        d_idx = self.desk_tabs.indexOf(self._dispatch_slot)
        if d_idx >= 0:
            d_base = tr("desks.workflow.tab_dispatch")
            d_txt = f"{d_base} ({d_count})" if d_count > 0 else d_base
            if self.desk_tabs.tabText(d_idx) != d_txt:
                self.desk_tabs.setTabText(d_idx, d_txt)

    def _on_order_created(self, payload: dict) -> None:
        if self._cashier_desk is not None:
            self._cashier_desk.refresh_queue()
        if self.batch_registry_desk:
            self.batch_registry_desk.refresh_products()
        self._sync_desk_tab_badges()
        self._refresh_tab_badges_async()

    def _on_caisse_settled(self, order_num: str, bond_type: str) -> None:
        if self._dispatch_desk is not None:
            self._dispatch_desk.refresh_dispatch_queue()
        self.order_desk.refresh_catalog()
        self._sync_desk_tab_badges()
        self._refresh_tab_badges_async()

    def _on_dispatch_completed(self, order_num: str, serials_list: list) -> None:
        self.order_desk.refresh_catalog()
        if self.batch_registry_desk:
            self.batch_registry_desk.refresh_products()
            if hasattr(self.batch_registry_desk, "refresh_traceability"):
                self.batch_registry_desk.refresh_traceability()
        self._sync_desk_tab_badges()
        self._refresh_tab_badges_async()

    def _on_catalog_updated(self) -> None:
        self.order_desk.refresh_catalog()
        if self.batch_registry_desk and hasattr(self.batch_registry_desk, "refresh_traceability"):
            self.batch_registry_desk.refresh_traceability()

    def _poll_cross_pc_sync(self) -> None:
        """Fetch lightweight DB sync signature off the UI thread via shared async loader."""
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

        def _fetch_sig() -> str:
            try:
                res = get_sig()
                return res if isinstance(res, str) else ""
            except Exception as err:
                logger.debug(f"Background sync poll error: {err}")
                return ""

        run_async(
            self,
            "workflow_cross_pc_sync",
            _fetch_sig,
            self._on_sync_sig_fetched,
            on_error=lambda _e: setattr(self, "_sync_poll_in_flight", False),
        )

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

        # Keep Caisse synchronized only when instantiated and idle (not typing scan code or cash amount)
        c_desk = getattr(self, "_cashier_desk", None)
        if c_desk is not None and hasattr(c_desk, "refresh_queue"):
            scan_txt = getattr(c_desk, "txt_scan_bon", None)
            cash_txt = getattr(c_desk, "txt_cash", None)
            caisse_busy = c_desk.isVisible() and (
                (scan_txt is not None and bool(scan_txt.text().strip()))
                or (cash_txt is not None and cash_txt.hasFocus())
            )
            if not caisse_busy:
                c_desk.refresh_queue()

        # Keep Sortie Magasin & basement [MONTER_MAGASIN] sound alerts synchronized when instantiated
        d_desk = getattr(self, "_dispatch_desk", None)
        if d_desk is not None and hasattr(d_desk, "refresh_dispatch_queue"):
            d_active = getattr(d_desk, "_active_dialog", None)
            d_search = getattr(d_desk, "txt_order_search", None)
            if d_active is None and not (d_desk.isVisible() and d_search is not None and d_search.text().strip()):
                if hasattr(d_desk, "_refresh_target_pc_state"):
                    d_desk._refresh_target_pc_state()
                d_desk.refresh_dispatch_queue()

        self._sync_desk_tab_badges()
        self._refresh_tab_badges_async()

    def refresh_all_desks(self) -> None:
        self.order_desk.refresh_catalog()
        if self._cashier_desk is not None:
            self._cashier_desk.refresh_queue()
        if self._dispatch_desk is not None:
            self._dispatch_desk.refresh_dispatch_queue()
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
            (getattr(self, "_caisse_slot", None), {"tab_desk_caisse"}),
            (getattr(self, "_dispatch_slot", None), {"tab_desk_dispatch"}),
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
