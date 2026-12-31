# -*- coding: utf-8 -*-
"""Multi-session tab bar, splitter state persistence, and scanner session bindings."""

from typing import Dict, Optional, Tuple

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout, QInputDialog, QLabel, QMenu, QMessageBox, QPushButton, QTabBar, QWidget,
)

from i18n import is_rtl, tr
from ui.icons import get_duotone_icon

from ._constants import logger, qta


class _OrderSessionsMixin:
    """Multi-session tab bar, splitter state persistence, and scanner session bindings."""

    def _apply_session_bar_style(self) -> None:
        if not hasattr(self, "_session_bar") or self._session_bar is None:
            return
        rtl = is_rtl()
        tab_pad = "4px 12px 4px 32px" if rtl else "4px 32px 4px 12px"
        self._session_bar.setStyleSheet(f"""
            QWidget#SessionTabsBar {{
                background: transparent;
                border: none;
            }}
            QTabBar#SessionTabBar {{
                border-bottom: 1.5px solid #DCDFE6;
            }}
            QTabBar#SessionTabBar::tab {{
                background-color: #F8FAFC;
                color: #495057;
                font-weight: bold;
                font-size: 11px;
                padding: {tab_pad};
                margin-right: 0px;
                border-top-left-radius: 5px;
                border-top-right-radius: 5px;
                border: 1px solid #CED4DA;
                border-bottom: none;
                height: 24px;
                min-height: 24px;
                max-height: 24px;
            }}
            QTabBar#SessionTabBar::tab:selected {{
                background-color: #007572;
                color: #FFFFFF;
                border: 1px solid #007572;
                border-bottom: 2px solid #007572;
            }}
            QTabBar#SessionTabBar::tab:hover:!selected {{
                background-color: #E9ECEF;
                color: #212529;
                border-color: #ADB5BD;
            }}
        """)

    def _create_session_tabs_bar(self) -> QWidget:
        session_bar = QWidget()
        session_bar.setObjectName("SessionTabsBar")
        session_bar.setFixedHeight(28)
        self._session_bar = session_bar
        self._apply_session_bar_style()
        sb_layout = QHBoxLayout(session_bar)
        sb_layout.setContentsMargins(0, 0, 0, 0)
        sb_layout.setSpacing(6)

        # Specialized Connected Session Tabs (Ultra-compact low profile)
        self.session_tab_bar = QTabBar()
        self.session_tab_bar.setObjectName("SessionTabBar")
        self.session_tab_bar.setDrawBase(False)
        self.session_tab_bar.setUsesScrollButtons(True)
        self.session_tab_bar.setTabsClosable(False)  # Managed via custom sleek close buttons
        self.session_tab_bar.setCursor(Qt.PointingHandCursor)
        self.session_tab_bar.setContextMenuPolicy(Qt.CustomContextMenu)
        self.session_tab_bar.customContextMenuRequested.connect(self._on_session_tab_context_menu)
        self.session_tab_bar.currentChanged.connect(self._on_session_tab_switched)

        self._sync_session_tabs()
        sb_layout.addWidget(self.session_tab_bar)

        # "+ Nouvelle Session" Button (Clean text without duplicate '+' icon)
        self.btn_new_session = QPushButton(tr("desks.order.btn_new_session"))
        btn_new_sess = self.btn_new_session
        btn_new_sess.setCursor(Qt.PointingHandCursor)
        btn_new_sess.setFixedHeight(24)
        btn_new_sess.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #007572;
                font-weight: bold;
                font-size: 11px;
                border: 1px solid #CED4DA;
                border-radius: 5px;
                padding: 0 10px;
            }
            QPushButton:hover {
                background-color: #E8F8F5;
                border-color: #007572;
            }
            QPushButton:pressed {
                background-color: #CCEBE5;
            }
        """)
        btn_new_sess.clicked.connect(lambda: self._create_new_session())
        sb_layout.addWidget(btn_new_sess)

        sb_layout.addStretch()

        self.btn_daily_bons = QPushButton(tr("desks.order.btn_daily_bons"))
        self.btn_daily_bons.setObjectName("BtnOrderDailyBons")
        self.btn_daily_bons.setIcon(get_duotone_icon("statement", 14))
        self.btn_daily_bons.setIconSize(QSize(14, 14))
        self.btn_daily_bons.setCursor(Qt.PointingHandCursor)
        self.btn_daily_bons.setFixedHeight(26)
        self.btn_daily_bons.setStyleSheet("""
            QPushButton#BtnOrderDailyBons {
                background-color: #FFFFFF;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 5px;
                padding: 0 12px;
                font-size: 11.5px;
                font-weight: 700;
            }
            QPushButton#BtnOrderDailyBons:hover {
                background-color: #F0FDFA;
                border-color: #0E7471;
                color: #0E7471;
            }
        """)
        self.btn_daily_bons.setToolTip(tr("desks.order.btn_daily_bons_tooltip"))
        self.btn_daily_bons.clicked.connect(self._open_daily_bons_dialog)
        sb_layout.addWidget(self.btn_daily_bons)

        # Invisible label placeholder to retain programmatic compatibility without displaying unwanted text
        self.lbl_scanner_status = QLabel("")
        self.lbl_scanner_status.setVisible(False)
        sb_layout.addWidget(self.lbl_scanner_status)

        return session_bar

    def _format_session_tab_text(self, sid: str) -> str:
        sdata = self._sessions.get(sid)
        if not sdata:
            return sid
        cart_count = len(sdata.get("cart", []))
        count_tag = f" ({cart_count})" if cart_count > 0 else ""
        display_name = str(sdata.get("client_name") or sdata.get("label") or sid).strip()
        if sdata.get("edit_order"):
            return tr("desks.order.session_edit_tab", label=display_name, count_tag=count_tag)
        return f"{display_name}{count_tag}"

    def _get_session_tab_icon(self, sid: str):
        sdata = self._sessions.get(sid, {})
        has_event = bool(sdata.get("has_event"))
        if sdata.get("edit_order"):
            color = "#D97706" if has_event else "#007572"
            if qta:
                return qta.icon("fa5s.edit", color=color)
            return get_duotone_icon("edit", 14)
        color = "#D97706" if has_event else ("#007572" if sdata.get("scanner_id") else "#64748B")
        if qta:
            icon_name = "fa5s.barcode" if sdata.get("scanner_id") else "fa5s.search"
            return qta.icon(icon_name, color=color)
        return get_duotone_icon("barcode_scan" if sdata.get("scanner_id") else "pos", 14)

    def _apply_session_tab_visuals(self, idx: int, sid: str) -> None:
        if not hasattr(self, "session_tab_bar") or idx < 0:
            return
        sdata = self._sessions.get(sid, {})
        has_event = bool(sdata.get("has_event"))
        self.session_tab_bar.setTabText(idx, self._format_session_tab_text(sid))
        self.session_tab_bar.setTabIcon(idx, self._get_session_tab_icon(sid))
        if has_event:
            self.session_tab_bar.setTabTextColor(idx, QColor("#D97706"))
        else:
            self.session_tab_bar.setTabTextColor(idx, QColor("#495057"))

    def _mark_session_event(self, sid: str) -> None:
        """Highlights the session tab button color when an event occurs in that session."""
        if sid not in self._sessions:
            return
        self._sessions[sid]["has_event"] = True
        if hasattr(self, "session_tab_bar"):
            for idx in range(self.session_tab_bar.count()):
                if self.session_tab_bar.tabData(idx) == sid:
                    self._apply_session_tab_visuals(idx, sid)
                    break

    def _update_tab_label(self, sid: str) -> None:
        if not hasattr(self, "session_tab_bar"):
            return
        if sid not in self._sessions:
            return

        for idx in range(self.session_tab_bar.count()):
            if self.session_tab_bar.tabData(idx) == sid:
                self._apply_session_tab_visuals(idx, sid)
                break
        self._update_tab_close_buttons()

    def _save_splitter_state(self, *args) -> None:
        """Persists the movable separator state between catalog and cart across sessions."""
        try:
            from . import QSettings as _OrderDeskQSettings
            settings = _OrderDeskQSettings("StockLam", "OrderDesk")
            settings.setValue("main_splitter_state_v3", self.splitter.saveState())
            settings.setValue("main_splitter_sizes", self.splitter.sizes())
        except Exception as err:
            logger.debug(f"Could not persist splitter state: {err}")

    def _restore_splitter_state(self) -> None:
        """Restores the user's separator position while ensuring a comfortable 58/42 Catalog/Cart split."""
        try:
            from . import QSettings as _OrderDeskQSettings
            settings = _OrderDeskQSettings("StockLam", "OrderDesk")
            saved_state = settings.value("main_splitter_state_v3")
            if saved_state:
                self.splitter.restoreState(saved_state)
                sizes = self.splitter.sizes()
                if len(sizes) == 2:
                    total = sum(sizes)
                    if total >= 950 and sizes[1] < 430:
                        self.splitter.setSizes([max(460, total - 442), 442])
            else:
                self.splitter.setSizes([565, 440])
        except Exception as err:
            logger.debug(f"Could not restore splitter state: {err}")
            self.splitter.setSizes([565, 440])

    def _update_tab_close_buttons(self) -> None:
        """Attaches sleek, human-crafted close buttons to all tabs with proper color contrast."""
        if not hasattr(self, "session_tab_bar"):
            return
        total_tabs = self.session_tab_bar.count()
        for idx in range(total_tabs):
            sid = self.session_tab_bar.tabData(idx)
            is_active = (sid == getattr(self, "_active_session_id", None))

            btn = QPushButton("×")
            btn.setObjectName(f"TabCloseBtn_{sid}")
            btn.setFixedSize(16, 16)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(
                tr("desks.order.session_close_tooltip")
                if total_tabs > 1
                else tr("desks.order.session_reset_tooltip")
            )

            close_color = "#FFFFFF" if is_active else "#64748B"
            hover_bg = "rgba(255, 255, 255, 0.24)" if is_active else "#FEE2E2"
            hover_fg = "#FFFFFF" if is_active else "#DC2626"
            pressed_bg = "rgba(255, 255, 255, 0.36)" if is_active else "#FECACA"
            btn.setStyleSheet(f"""
                QPushButton#{btn.objectName()} {{
                    border: none;
                    background-color: transparent;
                    color: {close_color};
                    font-size: 13px;
                    font-weight: 700;
                    padding: 0px;
                    margin: 0px;
                    min-width: 0px;
                    min-height: 0px;
                    border-radius: 8px;
                    text-align: center;
                }}
                QPushButton#{btn.objectName()}:hover {{
                    background-color: {hover_bg};
                    color: {hover_fg};
                }}
                QPushButton#{btn.objectName()}:pressed {{
                    background-color: {pressed_bg};
                    color: {hover_fg};
                }}
            """)
            btn.clicked.connect(lambda checked=False, target_sid=sid: self._close_session_by_id(target_sid))
            self.session_tab_bar.setTabButton(idx, QTabBar.RightSide, btn)

    def _close_session_by_id(self, sid: str, force: bool = False) -> None:
        """Closes session corresponding to the provided ID after user confirmation unless forced."""
        if not hasattr(self, "session_tab_bar"):
            return
        for idx in range(self.session_tab_bar.count()):
            if self.session_tab_bar.tabData(idx) == sid:
                self._on_session_tab_close_requested(idx, force=force)
                break

    def _clear_session_cart(self, sid: str) -> None:
        """Empties cart items and resets transient customer details for a given session ID."""
        if sid in self._sessions:
            sdata = self._sessions[sid]
            sdata["cart"] = []
            if not sdata.get("edit_order"):
                sdata["client_id"] = None
                sdata["client_name"] = ""
                sdata["client_phone"] = ""
                sdata["client_address"] = ""
                sdata["delivery_address"] = ""
                sdata["source"] = "desktop"
                sdata["created_by"] = ""
                sdata["client_confirmed"] = False
                if not sdata.get("has_custom_label"):
                    s_num = sdata.get("session_num")
                    sdata["label"] = sdata.get("default_label") or (
                        tr("desks.order.session_default", n=s_num) if s_num else sid
                    )
            else:
                sdata["delivery_address"] = ""
            self._update_tab_label(sid)
            if sid == self._active_session_id:
                self.lbl_cart_header.setText(tr("desks.order.cart_header", label=sdata["label"]))
                self._refresh_session_delivery_badge(sid)
                self._refresh_cart_ui()

    def _on_session_tab_context_menu(self, pos) -> None:
        """Right-click context menu on session tabs for rapid session management."""
        tab_idx = self.session_tab_bar.tabAt(pos)
        if tab_idx < 0:
            return
        sid = self.session_tab_bar.tabData(tab_idx)
        sdata = self._sessions.get(sid, {})
        menu = QMenu(self)

        act_bind = menu.addAction(get_duotone_icon("barcode_scan", 13), tr("desks.order.ctx_bind_scanner"))
        act_bind.triggered.connect(lambda: self._prompt_scanner_binding(sid))

        if sdata.get("scanner_id"):
            act_unbind = menu.addAction(get_duotone_icon("return_arrow", 13), tr("desks.order.ctx_unbind_scanner"))
            act_unbind.triggered.connect(lambda: self.unbind_scanner_from_session(sid))

        menu.addSeparator()

        act_clear = menu.addAction(tr("desks.order.ctx_clear_cart", count=len(sdata.get("cart", []))))
        act_clear.triggered.connect(lambda: self._clear_session_cart(sid))

        if self.session_tab_bar.count() > 1:
            act_close = menu.addAction(tr("desks.order.ctx_close_session", label=sdata.get("label", sid)))
            act_close.triggered.connect(lambda: self._close_session_by_id(sid))

        menu.exec(self.session_tab_bar.mapToGlobal(pos))

    def _sync_session_tabs(self) -> None:
        """Synchronizes the session tab bar with the active sessions dictionary."""
        if not hasattr(self, "session_tab_bar"):
            return
        self.session_tab_bar.blockSignals(True)
        while self.session_tab_bar.count() > 0:
            self.session_tab_bar.removeTab(0)
        target_idx = 0
        for idx, (sid, sdata) in enumerate(self._sessions.items()):
            tab_pos = self.session_tab_bar.addTab(
                self._get_session_tab_icon(sid),
                self._format_session_tab_text(sid),
            )
            self.session_tab_bar.setTabData(tab_pos, sid)
            self._apply_session_tab_visuals(tab_pos, sid)
            if sid == self._active_session_id:
                target_idx = tab_pos
        self.session_tab_bar.setCurrentIndex(target_idx)
        self.session_tab_bar.blockSignals(False)
        self._update_tab_close_buttons()

    def _on_session_tab_switched(self, idx: int) -> None:
        if idx < 0 or not hasattr(self, "session_tab_bar") or idx >= self.session_tab_bar.count():
            return
        sid = self.session_tab_bar.tabData(idx)
        if not sid or sid not in self._sessions:
            return

        self._active_session_id = sid
        sdata = self._sessions[sid]
        sdata["has_event"] = False
        self._apply_session_tab_visuals(idx, sid)
        self.lbl_cart_header.setText(tr("desks.order.cart_header", label=sdata["label"]))
        self._refresh_session_client_strip()
        self._refresh_session_delivery_badge(sid)
        self._sync_delivery_bar_from_session(sid)
        self._sync_bond_type_from_session(sid)
        if hasattr(self, "lbl_scanner_status"):
            edit_meta = sdata.get("edit_order")
            if edit_meta:
                self.lbl_scanner_status.setText(
                    tr(
                        "desks.order.status_edit_mode",
                        order_num=edit_meta.get("order_number") or tr("desks.order.bon_fallback"),
                    )
                )
            elif sdata.get("scanner_id"):
                self.lbl_scanner_status.setText(
                    tr("desks.order.status_scanner_active", scanner_id=sdata["scanner_id"])
                )
            else:
                self.lbl_scanner_status.setText(tr("desks.order.status_ready"))

        self._refresh_cart_ui()
        self._update_tab_close_buttons()

    def _on_session_tab_close_requested(self, index: int, force: bool = False) -> None:
        sid = self.session_tab_bar.tabData(index)
        sdata = self._sessions.get(sid)
        if not sdata:
            return

        # If it is the last remaining session, clear/reset it rather than destroying the desk
        if self.session_tab_bar.count() <= 1:
            if sdata.get("cart") and not force:
                reply = QMessageBox.question(
                    self,
                    tr("desks.order.msg_reset_session_title"),
                    tr("desks.order.msg_reset_session_body", label=sdata["label"]),
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                if reply != QMessageBox.Yes:
                    return
            self._clear_session_cart(sid)
            self._update_tab_close_buttons()
            return

        if sdata.get("cart") and not force:
            reply = QMessageBox.question(
                self,
                tr("desks.order.msg_close_session_title"),
                tr("desks.order.msg_close_session_body", label=sdata["label"]),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return

        if sdata.get("scanner_id"):
            self.hid_manager.unbind_scanner(sdata["scanner_id"])
        del self._sessions[sid]

        self.session_tab_bar.blockSignals(True)
        self.session_tab_bar.removeTab(index)
        self.session_tab_bar.blockSignals(False)

        new_idx = min(index, self.session_tab_bar.count() - 1)
        self.session_tab_bar.setCurrentIndex(new_idx)
        self._on_session_tab_switched(new_idx)
        self._update_tab_close_buttons()

    def get_bound_scanners(self, exclude_sid: Optional[str] = None) -> Dict[str, str]:
        """Returns a mapping of scanner_id -> session_id for all scanners already assigned on this device."""
        bound: Dict[str, str] = {}
        for s_id, sdata in self._sessions.items():
            if exclude_sid and s_id == exclude_sid:
                continue
            sc_id = sdata.get("scanner_id")
            if sc_id:
                bound[str(sc_id).strip()] = s_id
        return bound

    def bind_scanner_to_session(self, sid: str, scanner_id: str) -> Tuple[bool, str]:
        """Binds a barcode scanner to a session if not already bound to another session on the same device."""
        if sid not in self._sessions:
            return False, tr("desks.order.err_session_not_found")
        clean_dev = str(scanner_id or "").strip()
        if not clean_dev:
            return False, tr("desks.order.err_invalid_scanner")

        bound = self.get_bound_scanners(exclude_sid=sid)
        if clean_dev in bound:
            other_sid = bound[clean_dev]
            other_label = self._sessions.get(other_sid, {}).get("label", other_sid)
            return False, tr("desks.order.err_scanner_already_bound", scanner_id=clean_dev, other_label=other_label)

        old_dev = self._sessions[sid].get("scanner_id")
        if old_dev and old_dev != clean_dev:
            self.hid_manager.unbind_scanner(old_dev)

        self._sessions[sid]["scanner_id"] = clean_dev
        self.hid_manager.bind_scanner_to_session(clean_dev, sid)
        self._update_tab_label(sid)
        if hasattr(self, "lbl_scanner_status"):
            self.lbl_scanner_status.setText(
                tr("desks.order.status_scanner_bound", scanner_id=clean_dev, label=self._sessions[sid]["label"])
            )
        return True, "OK"

    def unbind_scanner_from_session(self, sid: str) -> None:
        """Unbinds any scanner from the given session, returning it to direct search mode."""
        if sid not in self._sessions:
            return
        old_dev = self._sessions[sid].get("scanner_id")
        if old_dev:
            self.hid_manager.unbind_scanner(old_dev)
        self._sessions[sid]["scanner_id"] = None
        self._update_tab_label(sid)

    def _create_new_session(
        self,
        scanner_id: Optional[str] = None,
        switch_to_tab: bool = True,
        custom_label: Optional[str] = None,
        client_id: Optional[int] = None,
        created_by: Optional[str] = None,
        client_name: Optional[str] = None,
        client_phone: Optional[str] = None,
        client_address: Optional[str] = None,
        delivery_address: Optional[str] = None,
    ) -> str:
        clean_sc = str(scanner_id).strip() if scanner_id else None
        if clean_sc:
            bound = self.get_bound_scanners()
            if clean_sc in bound:
                return bound[clean_sc]

        self._session_counter += 1
        sid = f"SESSION_{self._session_counter}"
        while sid in self._sessions:
            self._session_counter += 1
            sid = f"SESSION_{self._session_counter}"

        clean_label = str(custom_label or "").strip()
        clean_cname = str(client_name or "").strip()
        clean_cphone = str(client_phone or "").strip()
        clean_caddr = str(client_address or "").strip()
        clean_addr = str(delivery_address or "").strip()
        parsed_cid = int(client_id) if client_id else None
        if not clean_cname and parsed_cid is not None:
            resolved_name = self._resolve_session_client_name(parsed_cid)
            if resolved_name and resolved_name.lower() not in ("client divers", "client comptoir", "client standard"):
                clean_cname = resolved_name
        if not clean_caddr and parsed_cid is not None:
            clean_caddr = self._resolve_session_client_address(parsed_cid)

        default_label = tr("desks.order.session_default", n=self._session_counter)
        label = clean_label or clean_cname or default_label
        self._sessions[sid] = {
            "label": label,
            "default_label": default_label,
            "session_num": self._session_counter,
            "has_custom_label": bool(clean_label),
            "scanner_id": clean_sc,
            "client_id": parsed_cid,
            "client_name": clean_cname,
            "client_phone": clean_cphone,
            "client_address": clean_caddr,
            "delivery_address": clean_addr,
            "cart": [],
            "has_event": False,
            "edit_order": None,
            "created_by": str(created_by or "").strip(),
        }
        if clean_sc:
            self.hid_manager.bind_scanner_to_session(clean_sc, sid)

        if hasattr(self, "session_tab_bar"):
            tab_idx = self.session_tab_bar.addTab(
                self._get_session_tab_icon(sid),
                self._format_session_tab_text(sid),
            )
            self.session_tab_bar.setTabData(tab_idx, sid)
            self._apply_session_tab_visuals(tab_idx, sid)
            if clean_sc is None and switch_to_tab:
                self.session_tab_bar.setCurrentIndex(tab_idx)
            self._update_tab_close_buttons()

        return sid

    def _prompt_scanner_binding(self, target_sid: Optional[str] = None) -> None:
        sid = target_sid or self._active_session_id
        sdata = self._sessions.get(sid)
        if not sdata:
            return
        curr_dev = sdata.get("scanner_id") or ""
        text, ok = QInputDialog.getText(
            self,
            tr("desks.order.prompt_scanner_title"),
            tr("desks.order.prompt_scanner_body", label=sdata["label"]),
            text=curr_dev,
        )
        if ok and text.strip():
            success, msg = self.bind_scanner_to_session(sid, text.strip())
            if not success:
                QMessageBox.warning(self, tr("desks.order.msg_scanner_assigned_title"), msg)

    @property
    def cbo_session(self):
        """Compatibility adapter property providing legacy combobox interface to session tabs."""
        outer = self

        class _CboSessionAdapter:
            def currentIndex(self):
                return outer.session_tab_bar.currentIndex() if hasattr(outer, "session_tab_bar") else 0

            def itemData(self, idx):
                return outer.session_tab_bar.tabData(idx) if hasattr(outer, "session_tab_bar") else None

            def count(self):
                return outer.session_tab_bar.count() if hasattr(outer, "session_tab_bar") else 0

            def setCurrentIndex(self, idx):
                if hasattr(outer, "session_tab_bar"):
                    outer.session_tab_bar.setCurrentIndex(idx)

            def addItem(self, text, sid):
                if hasattr(outer, "session_tab_bar"):
                    t_idx = outer.session_tab_bar.addTab(get_duotone_icon("barcode_scan", 14), text)
                    outer.session_tab_bar.setTabData(t_idx, sid)

            def setItemText(self, idx, text):
                if hasattr(outer, "session_tab_bar") and 0 <= idx < outer.session_tab_bar.count():
                    outer.session_tab_bar.setTabText(idx, text)

        return _CboSessionAdapter()
