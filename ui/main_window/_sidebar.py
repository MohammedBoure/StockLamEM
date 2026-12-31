# -*- coding: utf-8 -*-
"""Sidebar, header, and retranslation mixin for MainWindow."""

import os
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QButtonGroup, QScrollArea,
)
from PySide6.QtCore import Qt, QSize, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QPixmap
import qtawesome as qta
from ..icons import get_colored_tile_icon, get_duotone_icon
from i18n import is_rtl, tr
from branding import APP_VERSION, get_app_build, get_app_name, get_logo_path

class MainWindowSidebarMixin:
    """Sidebar construction, responsive header, collapse animation, and dynamic retranslation."""

    def _setup_sidebar(self):
        self.sidebar_container = QFrame()
        self.sidebar_container.setObjectName("sidebar_container")
        self.sidebar_container.setProperty("state", "expanded")
        self.sidebar_container.setFixedWidth(self.sidebar_full_width)

        sidebar_layout = QVBoxLayout(self.sidebar_container)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(6)

        self.header_container = QWidget()
        self.header_container.setObjectName("header_container")
        self.header_container.setFixedHeight(80)

        self.logo_label = QLabel()
        logo_path = get_logo_path()
        if os.path.exists(logo_path):
            self.logo_pixmap = QPixmap(logo_path)
        else:
            self.logo_pixmap = qta.icon('fa5s.heartbeat', color='#007572').pixmap(QSize(64, 64))
        self.logo_label.setPixmap(self.logo_pixmap.scaled(35, 35, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.logo_label.setFixedSize(35, 35)

        self.text_container = QWidget()
        text_layout = QVBoxLayout(self.text_container)
        text_layout.setContentsMargins(0, 2, 0, 2)
        text_layout.setSpacing(0)
        lbl_title = QLabel(get_app_name())
        lbl_title.setStyleSheet("font-family: 'Cairo', 'Segoe UI', sans-serif; font-size: 17px; font-weight: 900; color: #0F172A; letter-spacing: 0.2px;")
        self.lbl_sub = QLabel(tr("nav.subtitle"))
        self.lbl_sub.setStyleSheet("font-size: 10px; font-weight: 700; color: #0D9488; letter-spacing: 0.8px;")
        self.lbl_version_tag = QLabel(f"v{APP_VERSION}  •  b{get_app_build()}")
        self.lbl_version_tag.setObjectName("LblSidebarVersion")
        self.lbl_version_tag.setStyleSheet("font-size: 9.5px; font-weight: 700; color: #64748B; letter-spacing: 0.4px;")
        text_layout.addWidget(lbl_title)
        text_layout.addWidget(self.lbl_sub)
        text_layout.addWidget(self.lbl_version_tag)

        self.btn_toggle = QPushButton()
        self.btn_toggle.setObjectName("btn_sidebar_toggle")
        self.btn_toggle.setIcon(get_duotone_icon("collapse", size=18))
        self.btn_toggle.setIconSize(QSize(18, 18))
        self.btn_toggle.setFixedSize(34, 34)
        self.btn_toggle.setCursor(Qt.PointingHandCursor)
        self.btn_toggle.setToolTip(tr("nav.collapse_sidebar"))
        self.btn_toggle.clicked.connect(self.toggle_sidebar_compact)

        self.update_header_layout(compact=False)
        sidebar_layout.addWidget(self.header_container)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("background-color: #E2E8F0; margin: 0px 14px;")
        line.setFixedHeight(1)
        sidebar_layout.addWidget(line)
        sidebar_layout.addSpacing(8)

        self.nav_group = QButtonGroup(self)
        self.nav_group.idClicked.connect(self.switch_page)

        buttons_info = [
            (0, tr("nav.dashboard"), "dashboard"),
            (1, tr("nav.master_data"), "master_data"),
            (16, tr("nav.clients"), "clients"),
            (2, tr("nav.procurement"), "procurement"),
            (3, tr("nav.inventory"), "inventory"),
            (14, tr("nav.bureaux"), "barcode_scan"),
            (22, tr("main_window.nav_facilite"), "debts"),
            (23, "الفوترة والوثائق" if is_rtl() else "Facturation", "doc_file"),
            (17, tr("nav.bons"), "kpi_wallet"),
            (19, tr("nav.treasury"), "treasury"),
            (20, tr("nav.decharges"), "return_arrow"),
            (15, tr("nav.sav"), "wrench_sav"),
            (7, tr("nav.history"), "history"),
            (5, tr("nav.users"), "users"),
            (24, "النقاط والمكافآت" if is_rtl() else "Points & Primes", "kpi_wallet"),
            (25, "الموارد البشرية والبصمة" if is_rtl() else "DRH & Pointeuse", "users"),
            (4, tr("nav.settings"), "settings"),
        ]

        nav_scroll = QScrollArea()
        nav_scroll.setObjectName("sidebar_scroll")
        nav_scroll.setFrameShape(QFrame.NoFrame)
        nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        nav_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        nav_scroll.setWidgetResizable(True)
        nav_scroll.setStyleSheet("QScrollArea#sidebar_scroll { background: transparent; border: none; }")

        nav_widget = QWidget()
        nav_widget.setObjectName("sidebar_nav_widget")
        nav_widget.setStyleSheet("QWidget#sidebar_nav_widget { background: transparent; border: none; }")
        nav_layout = QVBoxLayout(nav_widget)
        nav_layout.setContentsMargins(0, 2, 0, 2)
        nav_layout.setSpacing(3)

        # Modern SaaS colored-tile icon palette (rounded badge + crisp white glyph)
        _nav_tile_colors = {
            0: "#2563EB",   # Dashboard — Royal Blue
            1: "#4F46E5",   # Master Data — Indigo
            16: "#0891B2",  # Clients — Cyan
            2: "#D97706",   # Procurement — Amber
            3: "#0284C7",   # Stock / Inventory — Sky Blue (requested!)
            14: "#0F766E",  # Bureaux — Brand Teal
            22: "#0369A1",  # Facilité CCP — Deep Azure
            23: "#0E7490",  # Facturation — Cyan Teal
            17: "#059669",  # Bons — Emerald
            19: "#7C3AED",  # Trésorerie — Violet
            20: "#EA580C",  # Décharges — Orange
            15: "#E11D48",  # SAV — Rose
            7: "#475569",   # History — Slate
            5: "#9333EA",   # Users — Purple
            24: "#B45309",  # Points & Primes — Amber Gold
            25: "#0F766E",  # DRH & Pointeuse — Brand Teal
            4: "#334155",   # Settings — Deep Slate
        }

        for btn_id, text, icon_key in buttons_info:
            tile_bg = _nav_tile_colors.get(btn_id, "#0F766E")
            icon = get_colored_tile_icon(icon_key, bg_hex=tile_bg, size=64, fg_hex="#FFFFFF")
            btn = QPushButton(text)
            btn.setIcon(icon)
            btn.setIconSize(QSize(26, 26))
            btn.setCheckable(True)
            btn.setMinimumHeight(42)
            btn.setProperty("class", "nav_button")
            btn.setCursor(Qt.PointingHandCursor)
            self.button_texts[btn] = text
            if btn_id in self.button_tooltips:
                btn.setToolTip(self.button_tooltips[btn_id])
            self.nav_group.addButton(btn, btn_id)
            nav_layout.addWidget(btn)

        # Admin-only shortcut to the live Carrier GPS Tracking Map
        _cur_role = str(
            (self.current_user or {}).get("Role")
            or (self.current_user or {}).get("role")
            or ""
        ).strip().lower()
        if _cur_role in ("admin", "superadmin", "administrator"):
            self.btn_money_audit = QPushButton(tr("main_window.btn_money_audit"))
            self.btn_money_audit.setIcon(get_colored_tile_icon("shield", bg_hex="#B91C1C", size=64, fg_hex="#FFFFFF"))
            self.btn_money_audit.setIconSize(QSize(26, 26))
            self.btn_money_audit.setMinimumHeight(42)
            self.btn_money_audit.setProperty("class", "nav_button")
            self.btn_money_audit.setCursor(Qt.PointingHandCursor)
            self.btn_money_audit.setToolTip(tr("main_window.btn_money_audit_tip"))
            self.btn_money_audit.clicked.connect(self._open_money_audit)
            self.button_texts[self.btn_money_audit] = tr("main_window.btn_money_audit")
            nav_layout.addWidget(self.btn_money_audit)
        nav_layout.addStretch()
        nav_scroll.setWidget(nav_widget)
        sidebar_layout.addWidget(nav_scroll, 1)

        self.btn_logout = QPushButton(tr("nav.logout"))
        self.btn_logout.setIcon(get_colored_tile_icon("logout", bg_hex="#DC2626", size=64, fg_hex="#FFFFFF"))
        self.btn_logout.setIconSize(QSize(24, 24))
        self.btn_logout.setProperty("class", "logout_button")
        self.btn_logout.setCursor(Qt.PointingHandCursor)
        self.btn_logout.clicked.connect(self.logout)
        self.button_texts[self.btn_logout] = tr("nav.logout")
        sidebar_layout.addWidget(self.btn_logout)

        self.main_layout.addWidget(self.sidebar_container)

    def update_header_layout(self, compact):
        if self.header_container.layout():
            old_layout = self.header_container.layout()
            old_layout.removeWidget(self.btn_toggle)
            old_layout.removeWidget(self.logo_label)
            old_layout.removeWidget(self.text_container)
            self.btn_toggle.setParent(self.header_container)
            self.logo_label.setParent(self.header_container)
            self.text_container.setParent(self.header_container)
            QWidget().setLayout(old_layout)

        if compact:
            layout = QVBoxLayout(self.header_container)
            layout.setContentsMargins(0, 8, 0, 6)
            layout.setSpacing(6)
            self.header_container.setFixedHeight(84)
            layout.addWidget(self.btn_toggle, alignment=Qt.AlignHCenter)
            layout.addWidget(self.logo_label, alignment=Qt.AlignHCenter)
            self.text_container.hide()
            self.btn_toggle.show()
            self.logo_label.show()
        else:
            layout = QHBoxLayout(self.header_container)
            layout.setContentsMargins(14, 8, 12, 8)
            layout.setSpacing(10)
            self.header_container.setFixedHeight(68)
            layout.addWidget(self.logo_label)
            layout.addWidget(self.text_container)
            layout.addStretch()
            layout.addWidget(self.btn_toggle)
            self.text_container.show()
            self.btn_toggle.show()
            self.logo_label.show()

    def toggle_sidebar_compact(self):
        if self.sidebar_container.width() == 0:
            return
        target_width = self.sidebar_compact_width if self.is_sidebar_expanded else self.sidebar_full_width
        self.anim = QPropertyAnimation(self.sidebar_container, b"minimumWidth")
        self.anim.setDuration(250)
        self.anim.setStartValue(self.sidebar_container.width())
        self.anim.setEndValue(target_width)
        self.anim.setEasingCurve(QEasingCurve.InOutQuad)
        self.anim.start()
        self.anim_max = QPropertyAnimation(self.sidebar_container, b"maximumWidth")
        self.anim_max.setDuration(250)
        self.anim_max.setStartValue(self.sidebar_container.width())
        self.anim_max.setEndValue(target_width)
        self.anim_max.start()

        if self.is_sidebar_expanded:
            self.sidebar_container.setProperty("state", "compact")
            self.update_header_layout(compact=True)
            self.btn_toggle.setIcon(get_duotone_icon("expand", size=18))
            self.btn_toggle.setToolTip(tr("nav.expand_sidebar"))
            for btn in self.nav_group.buttons() + [self.btn_logout]:
                btn.setText("")
                btn_id = self.nav_group.id(btn)
                if btn_id in self.button_tooltips:
                    btn.setToolTip(self.button_tooltips[btn_id])
                else:
                    btn.setToolTip(self.button_texts.get(btn, "").replace("&&", "&"))
        else:
            self.sidebar_container.setProperty("state", "expanded")
            self.update_header_layout(compact=False)
            self.btn_toggle.setIcon(get_duotone_icon("collapse", size=18))
            self.btn_toggle.setToolTip(tr("nav.collapse_sidebar"))
            for btn in self.nav_group.buttons() + [self.btn_logout]:
                btn.setText(self.button_texts[btn])
                btn_id = self.nav_group.id(btn)
                if btn_id in self.button_tooltips:
                    btn.setToolTip(self.button_tooltips[btn_id])
                else:
                    btn.setToolTip("")

        self.is_sidebar_expanded = not self.is_sidebar_expanded
        self.sidebar_container.style().unpolish(self.sidebar_container)
        self.sidebar_container.style().polish(self.sidebar_container)

    def retranslate_ui(self):
        """Met à jour dynamiquement la direction RTL/LTR et les textes de la fenêtre principale."""
        rtl_flag = is_rtl()
        direction = Qt.LayoutDirection.RightToLeft if rtl_flag else Qt.LayoutDirection.LeftToRight
        self.setLayoutDirection(direction)
        self.setProperty("rtl", rtl_flag)
        self.sidebar_container.setProperty("rtl", rtl_flag)

        full_name = (
            self.current_user.get('Full_Name') or tr("nav.default_user")
            if self.current_user else tr("nav.guest")
        )
        self.setWindowTitle(f"{get_app_name()} | {full_name}")

        if hasattr(self, "lbl_sub"):
            self.lbl_sub.setText(tr("nav.subtitle"))

        self.button_tooltips = {
            btn_id: tr(key) for btn_id, key in self.nav_tooltip_keys.items()
        }

        for btn_id, key in self.nav_text_keys.items():
            btn = self.nav_group.button(btn_id)
            if btn:
                text = tr(key)
                self.button_texts[btn] = text
                if self.is_sidebar_expanded:
                    btn.setText(text)
                    btn.setToolTip(self.button_tooltips.get(btn_id, ""))
                else:
                    btn.setText("")
                    btn.setToolTip(self.button_tooltips.get(btn_id, text.replace("&&", "&")))

        if hasattr(self, "btn_money_audit"):
            audit_text = tr("main_window.btn_money_audit")
            self.button_texts[self.btn_money_audit] = audit_text
            if self.is_sidebar_expanded:
                self.btn_money_audit.setText(audit_text)
                self.btn_money_audit.setToolTip(tr("main_window.btn_money_audit_tip"))
            else:
                self.btn_money_audit.setText("")
                self.btn_money_audit.setToolTip(tr("main_window.btn_money_audit_tip"))

        if hasattr(self, "backup_status_btn"):
            self.backup_status_btn.setText(tr("main_window.backup.pill_loading"))
            if hasattr(self, "refresh_backup_status_pill"):
                self.refresh_backup_status_pill()

        logout_text = tr("nav.logout")
        self.button_texts[self.btn_logout] = logout_text
        if self.is_sidebar_expanded:
            self.btn_logout.setText(logout_text)
            self.btn_logout.setToolTip("")
        else:
            self.btn_logout.setText("")
            self.btn_logout.setToolTip(logout_text)

        self.btn_toggle.setToolTip(
            tr("nav.collapse_sidebar") if self.is_sidebar_expanded else tr("nav.expand_sidebar")
        )

        # Mettre à jour les titres des onglets des pages chargées (0, 1, 2, 3, 4)
        self._retranslate_loaded_page_tabs()

        for w in (self, self.sidebar_container):
            w.style().unpolish(w)
            w.style().polish(w)

    def _retranslate_loaded_page_tabs(self):
        """Met à jour dynamiquement les titres des sous-onglets des pages déjà chargées."""
        page_tab_mappings = {
            0: (
                ("page_overview", "tabs_main.dashboard.overview"),
                ("page_monthly_profit", "tabs_main.dashboard.monthly_profit"),
                ("page_alerts", "tabs_main.dashboard.alerts"),
            ),
            1: (
                ("tab_products", "tabs_main.master_data.products"),
                ("tab_families", "tabs_main.master_data.families"),
                ("tab_suppliers", "tabs_main.master_data.suppliers"),
                ("tab_manufacturers", "tabs_main.master_data.manufacturers"),
                ("tab_decharge_types", "tabs_main.master_data.decharge_types"),
                ("tab_transporters", "tabs_main.master_data.transporters"),
            ),
            2: (
                ("history_tab", "tabs_main.procurement.reception"),
                ("reclamation_tab", "tabs_main.procurement.reclamation"),
            ),
            3: (
                ("batches_tab", "tabs_main.inventory.batches"),
            ),
            4: (
                ("tab_updates", "main_window.lan_updates_tab"),
            ),
        }

        for page_id in (0, 1, 2, 3, 4):
            widget = self.loaded_pages.get(page_id)
            if widget is None:
                continue
            if hasattr(widget, "retranslate_tab_titles"):
                widget.retranslate_tab_titles()
            if page_id in page_tab_mappings and hasattr(widget, "tabs"):
                for attr_name, i18n_key in page_tab_mappings[page_id]:
                    sub_tab = getattr(widget, attr_name, None)
                    if sub_tab is not None:
                        idx = widget.tabs.indexOf(sub_tab)
                        if idx != -1:
                            widget.tabs.setTabText(idx, tr(i18n_key))
