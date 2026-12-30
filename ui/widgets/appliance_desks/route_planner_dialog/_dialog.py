# -*- coding: utf-8 -*-

"""Main RoutePlannerDialog with live sync polling and route mixin composition."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QWidget
from i18n import get_translator, is_rtl, tr
from ._actions import _RoutePlannerActionsMixin
from ._cards import _RoutePlannerCardsMixin
from ._ui import _RoutePlannerUiMixin

class RoutePlannerDialog(
    _RoutePlannerUiMixin,
    _RoutePlannerCardsMixin,
    _RoutePlannerActionsMixin,
    QDialog,
):
    """Suggests best grouped Harbin routes per driver from Taher Centre Ville."""

    def __init__(
        self,
        orders: List[Dict[str, Any]],
        data_manager: Any,
        transporters: Optional[List[Dict[str, Any]]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._orders = list(orders or [])
        self.data_manager = data_manager
        self._transporters = list(transporters or [])
        self.any_assigned = False
        self._last_sync_hms: Optional[str] = None

        self.setObjectName("RoutePlannerDialog")
        self.setWindowTitle(tr("desks.route_planner.window_title"))
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
        )
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint | Qt.WindowMinimizeButtonHint)
        self.setMinimumSize(900, 520)
        try:
            scr = parent.screen() if parent is not None else None
            if scr is None:
                from PySide6.QtGui import QGuiApplication
                scr = QGuiApplication.primaryScreen()
            avail = scr.availableGeometry() if scr is not None else None
            _aw = int(avail.width()) if avail else 1280
            _ah = int(avail.height()) if avail else 700
            _pw = int(parent.window().width()) if (parent is not None and parent.window() is not None) else _aw
            _ph = int(parent.window().height()) if (parent is not None and parent.window() is not None) else _ah
            _w = min(_aw - 24, max(960, min(1240, _pw - 32)))
            _h = min(_ah - 32, max(560, min(650, _ph - 36)))
            self.resize(_w, _h)
        except Exception:
            self.resize(1220, 640)
        self.setStyleSheet(
            "QDialog#RoutePlannerDialog { background:#F1F5F9; "
            "font-family:'Cairo','Tajawal','Segoe UI Variable','Segoe UI','Tahoma',sans-serif; }"
            "QDialog#RoutePlannerDialog QWidget { "
            "font-family:'Cairo','Tajawal','Segoe UI Variable','Segoe UI','Tahoma',sans-serif; }"
            "QLabel { color:#0F172A; }"
            "QComboBox { min-height:36px; border:1.5px solid #CBD5E1; border-radius:8px; "
            "padding:0 12px; background:#FFFFFF; color:#0F172A; font-size:13px; font-weight:700; }"
            "QComboBox:hover { border-color:#0F766E; }"
            "QTableWidget { background:#FFFFFF; border:1px solid #E2E8F0; border-radius:10px; "
            "gridline-color:#F1F5F9; font-size:12.5px; }"
            "QTableWidget::item { padding:5px 8px; border-bottom:1px solid #F1F5F9; }"
            "QTableWidget::item:selected { background:#F0FDFA; color:#0F172A; }"
            "QHeaderView::section { background:#F8FAFC; color:#475569; font-weight:800; "
            "font-size:12px; padding:7px 6px; border:none; border-bottom:2px solid #E2E8F0; }"
        )
        self._init_ui()
        self._last_sync_fingerprint: Optional[str] = self._compute_sync_fingerprint()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self._sync_timer = QTimer(self)
        self._sync_timer.setInterval(5000)
        self._sync_timer.timeout.connect(self._poll_live_sync)
        self._sync_timer.start()

    def _compute_sync_fingerprint(self) -> Optional[str]:
        """Lightweight DB signature covering orders, bond types, delivery modes, routes & slips."""
        db_obj = getattr(self.data_manager, "db", None) if self.data_manager is not None else None
        if db_obj is None or not hasattr(db_obj, "get_db_connection"):
            return None
        try:
            with db_obj.get_db_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT COUNT(*),
                           COALESCE(MAX(Updated_At), ''),
                           COALESCE(SUM(Total_Amount_TTC), 0),
                           COALESCE(SUM(CASE WHEN Delivery_Mode = 'WITH_DELIVERY' THEN 1 ELSE 0 END), 0),
                           COALESCE(SUM(CASE WHEN Bond_Type = 'BON_LIVRAISON' THEN 1 ELSE 0 END), 0),
                           COALESCE(SUM(CASE WHEN Bond_Type = 'BON_C' THEN 1 ELSE 0 END), 0),
                           COALESCE(SUM(CASE WHEN Status = 'CANCELLED' THEN 1 ELSE 0 END), 0)
                    FROM Sales_Orders_Theoretical
                    """
                )
                r1 = cur.fetchone()
                r2 = ()
                try:
                    cur.execute(
                        "SELECT COUNT(*), COALESCE(SUM(Stops_Count), 0), "
                        "COALESCE(MAX(Claimed_At), ''), COALESCE(MAX(Published_At), ''), "
                        "COALESCE(SUM(CASE WHEN Status = 'CLAIMED' THEN 1 ELSE 0 END), 0), "
                        "COALESCE(SUM(CASE WHEN Status = 'CANCELLED' THEN 1 ELSE 0 END), 0) "
                        "FROM Driver_Routes_Board"
                    )
                    r2 = cur.fetchone() or ()
                except Exception:
                    r2 = ()
                return f"{r1}|{r2}"
        except Exception:
            return None

    def _poll_live_sync(self) -> None:
        fp = self._compute_sync_fingerprint()
        if not fp or fp == self._last_sync_fingerprint:
            return
        self._last_sync_fingerprint = fp
        bonds_mgr = getattr(self.data_manager, "bonds", None) if self.data_manager is not None else None
        if bonds_mgr is not None and hasattr(bonds_mgr, "get_dispatch_order_queue"):
            try:
                fresh = bonds_mgr.get_dispatch_order_queue(include_completed=True) or []
            except TypeError:
                fresh = bonds_mgr.get_dispatch_order_queue() or []
            except Exception:
                fresh = None
            if fresh is not None:
                self._orders = list(fresh)
        self._rebuild_routes()
        if hasattr(self, "lbl_live_sync"):
            self._last_sync_hms = datetime.now().strftime("%H:%M:%S")
            self.lbl_live_sync.setText(
                tr("desks.route_planner.live_sync_time", time=self._last_sync_hms)
            )

    def closeEvent(self, event) -> None:
        if hasattr(self, "_sync_timer") and self._sync_timer is not None:
            self._sync_timer.stop()
        super().closeEvent(event)

    def done(self, result: int) -> None:
        if hasattr(self, "_sync_timer") and self._sync_timer is not None:
            self._sync_timer.stop()
        super().done(result)
