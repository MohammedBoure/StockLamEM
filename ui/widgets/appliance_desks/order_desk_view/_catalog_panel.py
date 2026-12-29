# -*- coding: utf-8 -*-
"""Catalog table panel, bottom summary metrics bar, delivery bar, and column sizing."""

from typing import Any, Dict, Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QDialog, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
    QLabel, QPushButton, QTableWidget, QVBoxLayout, QWidget,
)

from i18n import is_rtl, tr
from ui.formatting import format_money, format_quantity
from ui.icons import get_duotone_icon

from ._constants import TABLE_STYLE
from ._delegates import _OrderCellTextDelegate, _OrderStockBadgeDelegate
from ._dialogs import OrderDeliveryDetailsDialog


class _OrderCatalogPanelMixin:
    """Catalog table panel, bottom summary metrics bar, delivery bar, and column sizing."""

    def _create_catalog_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("OrderCatalogPanel")
        panel.setStyleSheet("""
            QFrame#OrderCatalogPanel {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }
            QLabel {
                border: none;
                background: transparent;
                color: #1E293B;
            }
        """)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Pane-scoped Search & Filter Bar mounted strictly inside the Catalog card
        self.filter_bar = self._create_top_filter_bar()
        layout.addWidget(self.filter_bar)

        # Retain lbl_cat_title for backend metrics and test compatibility
        self.lbl_cat_title = QLabel(tr("desks.order.cat_title_empty"))
        self.lbl_cat_title.setVisible(False)

        self.table = QTableWidget(0, 9)
        self.table.setObjectName("OrderCatalogTable")
        self.table.setHorizontalHeaderLabels([
            tr("desks.order.col_mark"),
            tr("desks.order.col_designation"),
            tr("desks.order.col_category"),
            tr("desks.order.col_ref"),
            tr("desks.order.col_barcode"),
            tr("desks.order.col_phys"),
            tr("desks.order.col_avail"),
            tr("desks.order.col_price_ttc"),
            tr("desks.order.col_add"),
        ])
        self.table.setStyleSheet(
            TABLE_STYLE
            + """
            QTableWidget#OrderCatalogTable {
                border: none;
                border-bottom: 1px solid #E2E8F0;
                border-radius: 0px;
            }
            QTableWidget#OrderCatalogTable::item {
                padding: 0px;
                border-bottom: 1px solid #F1F5F9;
            }
            QTableWidget#OrderCatalogTable::item:selected {
                background-color: #E6F4F1;
                color: #0F172A;
            }
            """
        )
        self.table.setItemDelegate(_OrderCellTextDelegate(self.table))
        self.table.setItemDelegateForColumn(6, _OrderStockBadgeDelegate(self.table))
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(52)
        self.table.horizontalHeader().setFixedHeight(40)
        self.table.horizontalHeader().setMinimumSectionSize(46)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)

        self.table.horizontalHeaderItem(0).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.horizontalHeaderItem(1).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.horizontalHeaderItem(2).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.horizontalHeaderItem(3).setTextAlignment(Qt.AlignCenter)
        self.table.horizontalHeaderItem(4).setTextAlignment(Qt.AlignCenter)
        self.table.horizontalHeaderItem(5).setTextAlignment(Qt.AlignCenter)
        self.table.horizontalHeaderItem(6).setTextAlignment(Qt.AlignCenter)
        self.table.horizontalHeaderItem(7).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.table.horizontalHeaderItem(8).setTextAlignment(Qt.AlignCenter)

        # Automatic horizontal scrollbar as needed to prevent any clipping
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)

        h = self.table.horizontalHeader()
        h.setStretchLastSection(False)
        h.setSectionResizeMode(0, QHeaderView.Interactive)
        self.table.setColumnWidth(0, 74)
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        h.setSectionResizeMode(2, QHeaderView.Interactive)
        self.table.setColumnWidth(2, 92)
        h.setSectionResizeMode(3, QHeaderView.Interactive)
        self.table.setColumnWidth(3, 84)
        h.setSectionResizeMode(4, QHeaderView.Interactive)
        self.table.setColumnWidth(4, 100)
        # Hide duplicate Barcode column visually (barcode stays searchable, in col 4 data, and in col 3 fallback/tooltip)
        self.table.setColumnHidden(4, True)
        h.setSectionResizeMode(5, QHeaderView.Fixed)
        self.table.setColumnWidth(5, 42)
        h.setSectionResizeMode(6, QHeaderView.Fixed)
        self.table.setColumnWidth(6, 48)
        h.setSectionResizeMode(7, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(8, QHeaderView.Fixed)
        self.table.setColumnWidth(8, 42)

        self.table.setMinimumHeight(180)
        self.table.cellClicked.connect(self._on_catalog_cell_clicked)
        self.table.cellDoubleClicked.connect(self._on_catalog_cell_double_clicked)
        self.table.installEventFilter(self)

        # Connect scroll listener for professional lazy loading
        self.table.verticalScrollBar().valueChanged.connect(self._on_catalog_scroll)

        # Empty State when search/filters return 0 matching products
        self.catalog_empty_state = QFrame()
        self.catalog_empty_state.setObjectName("CatalogEmptyState")
        self.catalog_empty_state.setStyleSheet("""
            QFrame#CatalogEmptyState {
                background-color: #FFFFFF;
                border: none;
            }
            QFrame#CatalogEmptyState QLabel {
                border: none;
                background: transparent;
            }
        """)
        empty_lay = QVBoxLayout(self.catalog_empty_state)
        empty_lay.setAlignment(Qt.AlignCenter)
        empty_lay.setSpacing(10)

        empty_icon = QLabel()
        empty_icon.setAlignment(Qt.AlignCenter)
        empty_icon.setPixmap(get_duotone_icon("search", 40).pixmap(40, 40))
        empty_lay.addWidget(empty_icon)

        self.empty_title = QLabel(tr("desks.order.empty_title"))
        empty_title = self.empty_title
        empty_title.setAlignment(Qt.AlignCenter)
        empty_title.setStyleSheet("font-size: 14px; font-weight: 800; color: #1E293B;")
        empty_lay.addWidget(empty_title)

        self.empty_desc = QLabel(tr("desks.order.empty_desc"))
        empty_desc = self.empty_desc
        empty_desc.setAlignment(Qt.AlignCenter)
        empty_desc.setWordWrap(True)
        empty_desc.setStyleSheet("font-size: 12px; color: #64748B;")
        empty_lay.addWidget(empty_desc)

        self.btn_empty_reset = QPushButton(tr("desks.order.btn_empty_reset"))
        self.btn_empty_reset.setObjectName("BtnCatalogEmptyReset")
        self.btn_empty_reset.setIcon(get_duotone_icon("refresh", 16))
        self.btn_empty_reset.setIconSize(QSize(16, 16))
        self.btn_empty_reset.setFixedHeight(34)
        self.btn_empty_reset.setCursor(Qt.PointingHandCursor)
        self.btn_empty_reset.setStyleSheet("""
            QPushButton#BtnCatalogEmptyReset {
                background-color: #FFFFFF;
                color: #007572;
                border: 1.5px solid #007572;
                border-radius: 6px;
                padding: 0 16px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton#BtnCatalogEmptyReset:hover {
                background-color: #E6F4F1;
            }
        """)
        layout.addWidget(self.table, 1)

        self.btn_empty_reset.clicked.connect(self._reset_filters)
        empty_lay.addWidget(self.btn_empty_reset, alignment=Qt.AlignCenter)

        self.catalog_empty_state.setVisible(False)
        layout.addWidget(self.catalog_empty_state, 1)

        # Large, eye-friendly ⭐ Top Ventes card grid placed BELOW the catalog table
        self.top_ventes_section = QFrame()
        self.top_ventes_section.setObjectName("OrderTopVentesSection")
        self.top_ventes_section.setStyleSheet("""
            QFrame#OrderTopVentesSection {
                background-color: #F8FAFC;
                border: none;
                border-top: 1px solid #E2E8F0;
            }
            QFrame#OrderTopVentesSection QLabel {
                border: none;
                background: transparent;
            }
        """)
        tv_sec_lay = QVBoxLayout(self.top_ventes_section)
        tv_sec_lay.setContentsMargins(10, 5, 10, 6)
        tv_sec_lay.setSpacing(4)

        tv_hdr = QHBoxLayout()
        tv_hdr.setContentsMargins(0, 0, 0, 0)
        tv_hdr.setSpacing(6)

        self.btn_tactile_back = QPushButton("⬅ رجوع" if is_rtl() else "← Retour")
        self.btn_tactile_back.setCursor(Qt.PointingHandCursor)
        self.btn_tactile_back.setFixedHeight(26)
        self.btn_tactile_back.setStyleSheet(
            "QPushButton { background:#F1F5F9; color:#0F172A; border:1px solid #CBD5E1; "
            "border-radius:6px; padding:0 10px; font-size:11px; font-weight:800; }"
            "QPushButton:hover { background:#E2E8F0; }"
        )
        self.btn_tactile_back.clicked.connect(self._tactile_go_back)
        self.btn_tactile_back.setVisible(False)
        tv_hdr.addWidget(self.btn_tactile_back)

        self.btn_tactile_home = QPushButton("🏠 الفئات" if is_rtl() else "🏠 Catégories")
        self.btn_tactile_home.setCursor(Qt.PointingHandCursor)
        self.btn_tactile_home.setFixedHeight(26)
        self.btn_tactile_home.setStyleSheet(
            "QPushButton { background:#F0FDFA; color:#0F766E; border:1px solid #99F6E4; "
            "border-radius:6px; padding:0 10px; font-size:11px; font-weight:800; }"
            "QPushButton:hover { background:#CCFBF1; }"
        )
        self.btn_tactile_home.clicked.connect(self._tactile_go_home)
        self.btn_tactile_home.setVisible(False)
        tv_hdr.addWidget(self.btn_tactile_home)

        self.lbl_tv_title = QLabel(
            "⭐ البيع السريع باللمس — الفئات"
            if is_rtl()
            else "⭐ Vente rapide tactile — Catégories"
        )
        self.lbl_tv_title.setStyleSheet("font-size: 12px; font-weight: 800; color: #0F172A;")
        tv_hdr.addWidget(self.lbl_tv_title)
        tv_hdr.addStretch(1)
        self.lbl_tv_hint = QLabel(
            "اضغط على الفئة ← العلامة ← الموديل"
            if is_rtl()
            else "Catégorie → Marque → Modèle"
        )
        self.lbl_tv_hint.setStyleSheet("font-size: 10.5px; font-weight: 600; color: #64748B;")
        tv_hdr.addWidget(self.lbl_tv_hint)

        self._top_ventes_expanded = True
        self.btn_toggle_top_ventes = QPushButton(
            "▾ إخفاء" if is_rtl() else "▾ Masquer"
        )
        self.btn_toggle_top_ventes.setCursor(Qt.PointingHandCursor)
        self.btn_toggle_top_ventes.setFixedHeight(22)
        self.btn_toggle_top_ventes.setStyleSheet(
            "QPushButton { background:#FFFFFF; color:#475569; border:1px solid #CBD5E1; "
            "border-radius:5px; padding:0 8px; font-size:10.5px; font-weight:700; }"
            "QPushButton:hover { background:#F0FDFA; border-color:#0E7471; color:#0E7471; }"
        )
        self.btn_toggle_top_ventes.clicked.connect(self._toggle_top_ventes_section)
        tv_hdr.addWidget(self.btn_toggle_top_ventes)
        tv_sec_lay.addLayout(tv_hdr)

        self._tactile_level: str = "categories"
        self._tactile_category: str = ""
        self._tactile_brand: str = ""

        self._top_ventes_container = QWidget()
        self._top_ventes_container.setStyleSheet("background: transparent;")
        self._top_ventes_grid = QGridLayout(self._top_ventes_container)
        self._top_ventes_grid.setContentsMargins(0, 0, 0, 0)
        self._top_ventes_grid.setSpacing(5)
        tv_sec_lay.addWidget(self._top_ventes_container)
        layout.addWidget(self.top_ventes_section)

        # Bottom summary information bar matching Stock & Magasin -> Stock Actuel
        self.catalog_bottom_bar = self._create_catalog_bottom_bar()
        layout.addWidget(self.catalog_bottom_bar)

        return panel

    def _create_catalog_delivery_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("OrderCatalogDeliveryBar")
        bar.setStyleSheet("""
            QFrame#OrderCatalogDeliveryBar {
                background-color: #F8FAFC;
                border: 1px solid #E2E8F0;
                border-radius: 7px;
            }
            QPushButton#BtnOrderWithDelivery, QPushButton#BtnOrderWithoutDelivery {
                background-color: #FFFFFF;
                color: #1E293B;
                border: 1.5px solid #CBD5E1;
                border-radius: 7px;
                padding: 2px 10px;
                font-size: 12px;
                font-weight: 800;
            }
            QPushButton#BtnOrderWithDelivery:checked, QPushButton#BtnOrderWithoutDelivery:checked {
                background-color: #007572;
                color: #FFFFFF;
                border-color: #007572;
            }
        """)
        outer = QVBoxLayout(bar)
        outer.setContentsMargins(8, 6, 8, 6)
        outer.setSpacing(5)

        lay = QHBoxLayout()
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        self.lbl_delivery_bar_title = QLabel(tr("desks.order.delivery_bar_title"))
        self.lbl_delivery_bar_title.setStyleSheet("font-size: 12px; font-weight: 800; color: #0F172A; border: none; background: transparent;")
        lay.addWidget(self.lbl_delivery_bar_title)

        self.delivery_mode_group = QButtonGroup(self)
        self.delivery_mode_group.setExclusive(True)

        self.btn_with_delivery = QPushButton(tr("desks.order.btn_with_delivery"))
        self.btn_with_delivery.setObjectName("BtnOrderWithDelivery")
        self.btn_with_delivery.setCheckable(True)
        self.btn_with_delivery.setCursor(Qt.PointingHandCursor)
        self.btn_with_delivery.setFixedHeight(34)
        self.delivery_mode_group.addButton(self.btn_with_delivery, 1)
        lay.addWidget(self.btn_with_delivery, 1)

        self.btn_without_delivery = QPushButton(tr("desks.order.btn_without_delivery"))
        self.btn_without_delivery.setObjectName("BtnOrderWithoutDelivery")
        self.btn_without_delivery.setCheckable(True)
        self.btn_without_delivery.setChecked(True)
        self.btn_without_delivery.setCursor(Qt.PointingHandCursor)
        self.btn_without_delivery.setFixedHeight(34)
        self.delivery_mode_group.addButton(self.btn_without_delivery, 0)
        lay.addWidget(self.btn_without_delivery, 1)
        outer.addLayout(lay)

        summary_row = QHBoxLayout()
        summary_row.setContentsMargins(0, 0, 0, 0)
        summary_row.setSpacing(6)

        self.lbl_delivery_summary = QLabel("")
        self.lbl_delivery_summary.setWordWrap(True)
        self.lbl_delivery_summary.setStyleSheet(
            "font-size: 12.5px; font-weight: 700; color: #0F766E; "
            "background-color: #CCFBF1; border: 1.5px solid #5EEAD4; "
            "border-radius: 6px; padding: 5px 10px;"
        )
        self.lbl_delivery_summary.setVisible(False)
        summary_row.addWidget(self.lbl_delivery_summary, 1)

        self.btn_edit_delivery_details = QPushButton(tr("desks.order.btn_edit_delivery"))
        self.btn_edit_delivery_details.setCursor(Qt.PointingHandCursor)
        self.btn_edit_delivery_details.setFixedHeight(34)
        self.btn_edit_delivery_details.setStyleSheet(
            "QPushButton { background: #FFFFFF; color: #0F766E; border: 1.5px solid #5EEAD4; border-radius: 6px; padding: 2px 12px; font-size: 12px; font-weight: 700; }"
            "QPushButton:hover { background: #F0FDFA; }"
        )
        self.btn_edit_delivery_details.setVisible(False)
        self.btn_edit_delivery_details.clicked.connect(lambda: self._open_delivery_details_dialog(force_reopen=True))
        summary_row.addWidget(self.btn_edit_delivery_details)
        outer.addLayout(summary_row)

        self.btn_with_delivery.clicked.connect(lambda: self._on_delivery_mode_selected(True))
        self.btn_without_delivery.clicked.connect(lambda: self._on_delivery_mode_selected(False))
        return bar

    def _on_delivery_mode_selected(self, with_delivery: bool) -> None:
        sdata = self._sessions.get(self._active_session_id)
        if not sdata:
            return
        if with_delivery:
            self._open_delivery_details_dialog(force_reopen=False)
        else:
            sdata["delivery_details"] = None
            if sdata.get("source") != "mobile":
                sdata["delivery_address"] = ""
            self._sync_delivery_bar_from_session(self._active_session_id)

    def _get_session_client_dossier_address(self, sdata: Dict[str, Any]) -> str:
        cid = sdata.get("client_id")
        if cid is not None:
            for c in getattr(self, "_clients_cache", []):
                if int(c.get("Client_ID") or 0) == int(cid):
                    addr = str(c.get("Address") or "").strip()
                    if addr:
                        return addr
        return str(sdata.get("client_address") or "").strip()

    def _open_delivery_details_dialog(self, force_reopen: bool = False) -> None:
        sdata = self._sessions.get(self._active_session_id)
        if not sdata:
            return
        existing = sdata.get("delivery_details")
        dlg = OrderDeliveryDetailsDialog(
            existing_details=existing,
            client_address=self._get_session_client_dossier_address(sdata),
            existing_delivery_address=str(sdata.get("delivery_address") or "").strip(),
            existing_delivery_phone=str((existing or {}).get("delivery_phone") or "").strip(),
            client_phone=str(sdata.get("client_phone") or "").strip(),
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted:
            details = dlg.get_details()
            sdata["delivery_details"] = details
            if details.get("delivery_address"):
                sdata["delivery_address"] = details["delivery_address"]
            if details.get("delivery_phone"):
                sdata["delivery_phone"] = details["delivery_phone"]
        elif not existing and not force_reopen:
            sdata["delivery_details"] = None
        self._sync_delivery_bar_from_session(self._active_session_id)

    def _sync_delivery_bar_from_session(self, sid: Optional[str] = None) -> None:
        if not hasattr(self, "btn_with_delivery") or not hasattr(self, "btn_without_delivery"):
            return
        target_sid = sid or getattr(self, "_active_session_id", None)
        sdata = self._sessions.get(target_sid) if target_sid else None
        details = (sdata or {}).get("delivery_details")
        self.btn_with_delivery.blockSignals(True)
        self.btn_without_delivery.blockSignals(True)
        if isinstance(details, dict) and details.get("delivery_mode") == "WITH_DELIVERY":
            self.btn_with_delivery.setChecked(True)
            payer_lbl = (
                tr("desks.order.delivery_payer_client")
                if details.get("delivery_cost_payer") == "CLIENT"
                else tr("desks.order.delivery_payer_magasin")
            )
            sched_type = str(details.get("delivery_schedule_type") or "").upper()
            sched_lbl = (
                tr("desks.order.delivery_on_call_short")
                if sched_type == "ON_CALL"
                else (
                    tr("desks.order.delivery_on_store_call_short")
                    if sched_type == "ON_STORE_CALL"
                    else str(details.get("delivery_requested_display") or "")
                )
            )
            summary = f"{payer_lbl} • {sched_lbl}".strip(" •")
            self.lbl_delivery_summary.setText(summary)
            self.lbl_delivery_summary.setVisible(True)
            self.btn_edit_delivery_details.setVisible(True)
        else:
            self.btn_without_delivery.setChecked(True)
            self.lbl_delivery_summary.clear()
            self.lbl_delivery_summary.setVisible(False)
            self.btn_edit_delivery_details.setVisible(False)
        self.btn_with_delivery.blockSignals(False)
        self.btn_without_delivery.blockSignals(False)

    def _refresh_session_delivery_badge(self, sid: Optional[str] = None) -> None:
        """Displays client phone, client location, and order delivery location distinctly on the Order Desk cart header."""
        if not hasattr(self, "lbl_cart_delivery_badge") or self.lbl_cart_delivery_badge is None:
            return
        target_sid = sid or getattr(self, "_active_session_id", None)
        sdata = self._sessions.get(target_sid) if target_sid else None
        if not sdata:
            self.lbl_cart_delivery_badge.setVisible(False)
            return
        cname = str(sdata.get("client_name") or "").strip()
        cphone = str(sdata.get("client_phone") or "").strip()
        caddr = str(sdata.get("client_address") or "").strip()
        daddr = str(sdata.get("delivery_address") or "").strip()
        parts = []
        if cname:
            parts.append(f"👤 {cname}")
        if cphone:
            parts.append(f"📞 {cphone}")
        if caddr:
            parts.append(f"🏠 {caddr}")
        if daddr:
            parts.append(f"🚚 {daddr}")
        if parts:
            self.lbl_cart_delivery_badge.setText("   •   ".join(parts))
            self.lbl_cart_delivery_badge.setVisible(True)
        else:
            self.lbl_cart_delivery_badge.clear()
            self.lbl_cart_delivery_badge.setVisible(False)

    def _create_catalog_bottom_bar(self) -> QWidget:
        """
        Builds the bottom summary information bar:
        - Valeur Totale (TTC) of filtered items (clean typography, no boxed container)
        - Stock disponible affiché (clean typography, no boxed container)
        - Loaded count vs total filtered items (slate text)
        """
        bottom_frame = QFrame()
        self.bottom_frame = bottom_frame
        bottom_frame.setObjectName("CatalogBottomBar")
        bottom_frame.setFixedHeight(38)
        bottom_frame.setStyleSheet("""
            QFrame#CatalogBottomBar {
                background-color: #FAFAFA;
                border-top: 1px solid #E2E8F0;
                border-bottom: none;
                border-left: none;
                border-right: none;
                border-radius: 0px;
            }
            QLabel {
                font-size: 11px;
                font-weight: 700;
                background: transparent;
                border: none;
            }
        """)
        bar_layout = QHBoxLayout(bottom_frame)
        bar_layout.setContentsMargins(12, 4, 12, 4)
        bar_layout.setSpacing(12)

        # 1. Total Value badge (TTC) - de-containerized clean typography (Task #7)
        self.lbl_total_value = QLabel(tr("desks.order.total_value_label", amount="0,00"))
        self.lbl_total_value.setObjectName("LblCatalogTotalValue")
        self.lbl_total_value.setStyleSheet("""
            QLabel#LblCatalogTotalValue {
                color: #007572;
                font-weight: 800;
                font-size: 11px;
                background: transparent;
                border: none;
                padding: 0px;
            }
        """)
        bar_layout.addWidget(self.lbl_total_value)
        self.lbl_total_value.setVisible(False)

        sep1 = QLabel("•")
        sep1.setStyleSheet("color: #CBD5E1; font-weight: bold; font-size: 10px; background: transparent; border: none;")
        sep1.setVisible(False)
        bar_layout.addWidget(sep1)

        # 2. Total Quantity available badge - de-containerized clean typography (Task #7)
        self.lbl_total_quantity = QLabel(tr("desks.order.total_qty_label", qty=0))
        self.lbl_total_quantity.setObjectName("LblCatalogTotalQuantity")
        self.lbl_total_quantity.setStyleSheet("""
            QLabel#LblCatalogTotalQuantity {
                color: #166534;
                font-weight: 800;
                font-size: 11px;
                background: transparent;
                border: none;
                padding: 0px;
            }
        """)
        bar_layout.addWidget(self.lbl_total_quantity)

        sep2 = QLabel("•")
        sep2.setStyleSheet("color: #CBD5E1; font-weight: bold; font-size: 10px; background: transparent; border: none;")
        bar_layout.addWidget(sep2)

        # 3. Count Info: Displayed / Total
        self.lbl_count_info = QLabel(tr("desks.order.count_info_label", loaded=0, total=0))
        self.lbl_count_info.setObjectName("LblCatalogCountInfo")
        self.lbl_count_info.setStyleSheet("""
            QLabel#LblCatalogCountInfo {
                color: #64748B;
                font-weight: 700;
                font-size: 11px;
                background: transparent;
                border: none;
                padding: 0px;
            }
        """)
        bar_layout.addWidget(self.lbl_count_info)

        bar_layout.addStretch()

        return bottom_frame

    def _update_catalog_filter_metrics(self) -> None:
        """Updates the filter summary labels and badges matching Stock & Magasin -> Stock Actuel."""
        total_items = len(self._catalog_filtered_items) if hasattr(self, "_catalog_filtered_items") else 0
        loaded_count = getattr(self, "_catalog_loaded_count", 0)

        total_available_qty = 0
        total_value_ttc = 0.0

        if hasattr(self, "_catalog_filtered_items") and self._catalog_filtered_items:
            for it in self._catalog_filtered_items:
                qty = max(0, int(it.get("Available_Theoretical_Qty") or 0))
                price = float(it.get("Unit_Price_TTC") or it.get("Price_1_TTC") or 0.0)
                total_available_qty += qty
                total_value_ttc += (qty * price)

        # Update Bottom Bar labels (matching Stock Actuel)
        if hasattr(self, "lbl_total_value") and self.lbl_total_value:
            self.lbl_total_value.setText(tr("desks.order.total_value_label", amount=format_money(total_value_ttc)))
            self.lbl_total_value.setToolTip(tr("desks.order.total_value_tooltip", count=total_items))

        if hasattr(self, "lbl_total_quantity") and self.lbl_total_quantity:
            self.lbl_total_quantity.setText(tr("desks.order.total_qty_label", qty=format_quantity(total_available_qty)))
            self.lbl_total_quantity.setToolTip(tr("desks.order.total_qty_tooltip"))

        if hasattr(self, "lbl_count_info") and self.lbl_count_info:
            self.lbl_count_info.setText(tr("desks.order.count_info_label", loaded=loaded_count, total=total_items))
            self.lbl_count_info.setToolTip(tr("desks.order.count_info_tooltip", loaded=loaded_count, total=total_items))

        # Update Top KPI count badge
        if hasattr(self, "lbl_catalog_count_badge") and self.lbl_catalog_count_badge:
            if total_items == 1:
                self.lbl_catalog_count_badge.setText(
                    tr("desks.order.badge_one", qty=format_quantity(total_available_qty))
                )
                self.lbl_catalog_count_badge.setStyleSheet("""
                    QLabel {
                        background-color: #E6F4F1;
                        color: #007572;
                        font-size: 11px;
                        font-weight: 800;
                        border: 1px solid #A7F3D0;
                        border-radius: 13px;
                        padding: 2px 10px;
                    }
                """)
            elif total_items > 1:
                self.lbl_catalog_count_badge.setText(
                    tr("desks.order.badge_many", count=total_items, qty=format_quantity(total_available_qty))
                )
                self.lbl_catalog_count_badge.setStyleSheet("""
                    QLabel {
                        background-color: #E6F4F1;
                        color: #007572;
                        font-size: 11px;
                        font-weight: 800;
                        border: 1px solid #A7F3D0;
                        border-radius: 13px;
                        padding: 2px 10px;
                    }
                """)
            else:
                self.lbl_catalog_count_badge.setText(tr("desks.order.badge_zero"))
                self.lbl_catalog_count_badge.setStyleSheet("""
                    QLabel {
                        background-color: #F8FAFC;
                        color: #94A3B8;
                        font-size: 11px;
                        font-weight: 700;
                        border: 1px solid #E2E8F0;
                        border-radius: 13px;
                        padding: 2px 10px;
                    }
                """)
            self.lbl_catalog_count_badge.setToolTip(
                tr(
                    "desks.order.badge_tooltip",
                    count=total_items,
                    qty=format_quantity(total_available_qty),
                    amount=format_money(total_value_ttc),
                )
            )

    def _adjust_catalog_column_widths(self) -> None:
        """
        Ensures 'Désignation Produit' (col 1) uses Stretch mode normally and keeps
        a readable minimum width if column 1 is ever switched to Interactive mode.
        """
        if getattr(self, "_is_adjusting_columns", False):
            return
        if not hasattr(self, "table") or self.table is None:
            return
        h = self.table.horizontalHeader()
        if h.sectionResizeMode(1) == QHeaderView.Stretch:
            return

        self._is_adjusting_columns = True
        try:
            viewport_w = self.table.viewport().width()
            if viewport_w <= 0:
                if self.table.columnWidth(1) < 280:
                    self.table.setColumnWidth(1, 280)
                return

            other_widths = sum(self.table.columnWidth(c) for c in range(self.table.columnCount()) if c != 1)
            min_desig_width = 280
            avail = viewport_w - other_widths
            target = max(min_desig_width, avail)

            if self.table.columnWidth(1) != target:
                self.table.setColumnWidth(1, target)
        finally:
            self._is_adjusting_columns = False

    def _on_catalog_header_section_resized(self, logical_index: int, old_size: int, new_size: int) -> None:
        """Ensures designation column does not shrink below readable threshold and updates layout."""
        if getattr(self, "_is_adjusting_columns", False):
            return
        if logical_index == 1:
            if new_size < 260:
                self.table.setColumnWidth(1, 260)
        else:
            self._adjust_catalog_column_widths()
