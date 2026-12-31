# -*- coding: utf-8 -*-
"""Main OrderDeskWidget composing Order Desk UI, catalog, cart, session, scanner, and submission mixins."""

from typing import Any, Dict, List, Optional

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QScrollArea, QSplitter, QVBoxLayout, QWidget
import shiboken6

from i18n import get_translator, is_rtl, tr
from ui.async_loader import attach_loading_bar, is_sync_test_mode, run_async, set_loading
from ui.hardware.raw_input_filter import MultiScannerHIDManager
from ._catalog_filters import _OrderCatalogFiltersMixin
from ._catalog_panel import _OrderCatalogPanelMixin
from ._catalog import _OrderCatalogMixin
from ._top_ventes import _OrderTopVentesMixin
from ._cart import _OrderCartMixin
from ._sessions import _OrderSessionsMixin
from ._scanner_pricing import _OrderScannerPricingMixin
from ._mobile_sessions import _OrderMobileSessionsMixin
from ._submit import _OrderSubmitMixin


class OrderDeskWidget(
    _OrderCatalogFiltersMixin,
    _OrderCatalogPanelMixin,
    _OrderCatalogMixin,
    _OrderTopVentesMixin,
    _OrderCartMixin,
    _OrderSessionsMixin,
    _OrderScannerPricingMixin,
    _OrderMobileSessionsMixin,
    _OrderSubmitMixin,
    QWidget,
):
    """Order Desk workstation supporting Multi-Scanner / Multi-Session and Theoretical Orders."""

    bonCGenerated = Signal(dict)
    bonCreditRequested = Signal(dict)
    bonLivraisonGenerated = Signal(dict)
    scanDispatched = Signal(str, str)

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
        self._defer_until_visible: bool = bool(defer_until_visible)
        self._initial_load_done: bool = False
        self._loading_bar = None

        self._session_counter = 1
        default_s1 = tr("desks.order.session_default", n=1)
        self._sessions: Dict[str, Dict[str, Any]] = {
            "SESSION_1": {
                "label": default_s1,
                "default_label": default_s1,
                "session_num": 1,
                "has_custom_label": False,
                "scanner_id": None,
                "client_id": None,
                "client_name": "",
                "client_phone": "",
                "client_address": "",
                "delivery_address": "",
                "cart": [],
            },
        }
        self._active_session_id = "SESSION_1"
        self._clients_cache: List[Dict[str, Any]] = []
        self._catalog_cache: List[Dict[str, Any]] = []
        self._catalog_filtered_items: List[Dict[str, Any]] = []
        self._catalog_loaded_count: int = 0
        self._catalog_chunk_size: int = 35
        self._is_loading_chunk: bool = False

        # Connect global listener to automatically route all hardware scanner inputs
        self.scanDispatched.connect(self._process_scanned_barcode)
        self.hid_manager.register_global_callback(self._on_any_scanner_input)

        self._init_ui()
        self._loading_bar = attach_loading_bar(self)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        if is_sync_test_mode():
            self._load_initial_data()
        elif not self._defer_until_visible:
            QTimer.singleShot(0, self.ensure_initial_loaded)

    def ensure_initial_loaded(self) -> None:
        """Trigger initial async load once (clients, filter combos, and catalog)."""
        if not shiboken6.isValid(self) or self._initial_load_done:
            return
        self._load_initial_data()

    def _load_initial_data(self) -> None:
        """Load clients, manufacturers, families, and catalog asynchronously."""
        self._initial_load_done = True

        def _fetch_meta() -> Dict[str, Any]:
            return {
                "clients": self._fetch_clients_raw(),
                "manufacturers": self._fetch_manufacturers_raw(),
                "families": self._fetch_families_raw(),
            }

        def _apply_meta(payload: Dict[str, Any]) -> None:
            self._apply_clients_cache(payload.get("clients"))
            self._apply_manufacturers_to_combo(payload.get("manufacturers") or [])
            self._apply_families_to_combo(payload.get("families") or [])

        run_async(
            self,
            "order_init_meta",
            _fetch_meta,
            _apply_meta,
        )
        self.refresh_catalog()

    def _init_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 0. Automatic Horizontal Scroll Area ensuring responsive horizontal adaptability
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("OrderDeskScrollArea")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        content_widget = QWidget()
        content_widget.setObjectName("OrderDeskContentWidget")
        content_widget.setMinimumWidth(720)
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(10, 8, 10, 10)
        content_layout.setSpacing(8)

        # 1. Unified Top Session Bar (Session tabs + New Session + Today's Bons)
        session_bar = self._create_session_tabs_bar()
        content_layout.addWidget(session_bar)

        # 2. Main 2-Column Workspace: Catalog Card (with its own pane-scoped filter bar) + Spacious Cart Card
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setObjectName("OrderDeskMainSplitter")
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(8)
        self.catalog_panel = self._create_catalog_panel()
        self.cart_panel = self._create_cart_panel()
        self.catalog_panel.setMinimumWidth(460)
        self.cart_panel.setMinimumWidth(400)
        self.splitter.addWidget(self.catalog_panel)
        self.splitter.addWidget(self.cart_panel)
        self.splitter.setCollapsible(0, False)
        self.splitter.setCollapsible(1, False)
        self.splitter.setStretchFactor(0, 58)
        self.splitter.setStretchFactor(1, 42)
        self._restore_splitter_state()
        self.splitter.splitterMoved.connect(self._save_splitter_state)
        self.splitter.splitterMoved.connect(lambda: self._adjust_catalog_column_widths())
        self.splitter.splitterMoved.connect(lambda: self._adjust_cart_column_widths())
        self.splitter.setStyleSheet("""
            QSplitter#OrderDeskMainSplitter::handle {
                background-color: transparent;
                width: 8px;
                margin: 8px 1px;
                border-radius: 3px;
            }
            QSplitter#OrderDeskMainSplitter::handle:hover {
                background-color: #CBD5E1;
            }
        """)
        content_layout.addWidget(self.splitter, 1)

        self.scroll_area.setWidget(content_widget)
        self.scroll_area.setStyleSheet("""
            QScrollArea#OrderDeskScrollArea {
                background: #F8FAFC;
                border: none;
            }
            QWidget#OrderDeskContentWidget {
                background-color: #F8FAFC;
            }
        """)
        root_layout.addWidget(self.scroll_area)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is getattr(self, "table", None) and event.type() == QEvent.Resize:
            self._adjust_catalog_column_widths()
        elif watched is getattr(self, "cart_table", None) and event.type() == QEvent.Resize:
            self._adjust_cart_column_widths()
        return super().eventFilter(watched, event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._adjust_catalog_column_widths()
        self._adjust_cart_column_widths()
        if not getattr(self, "_initial_load_done", False):
            if is_sync_test_mode():
                self.ensure_initial_loaded()
            else:
                QTimer.singleShot(0, self.ensure_initial_loaded)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._adjust_catalog_column_widths()
        self._adjust_cart_column_widths()

    def retranslate_ui(self) -> None:
        """Updates all UI strings and layout direction for live language switching."""
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)

        # Session tabs bar
        self._apply_session_bar_style()
        if hasattr(self, "btn_new_session"):
            self.btn_new_session.setText(tr("desks.order.btn_new_session"))
        if hasattr(self, "btn_quick_comptoir"):
            self.btn_quick_comptoir.setText(tr("desks.order.btn_quick_comptoir"))
            self.btn_quick_comptoir.setToolTip(tr("desks.order.btn_quick_comptoir_tip"))
        if hasattr(self, "btn_tactile_back"):
            self.btn_tactile_back.setText(tr("desks.order.tactile_back"))
        if hasattr(self, "btn_tactile_home"):
            self.btn_tactile_home.setText(tr("desks.order.tactile_home"))
        if hasattr(self, "btn_toggle_top_ventes"):
            self.btn_toggle_top_ventes.setText(
                tr("desks.order.tactile_hide")
                if getattr(self, "_top_ventes_expanded", True)
                else tr("desks.order.tactile_show")
            )
        if hasattr(self, "_refresh_quick_sale_strip"):
            self._refresh_quick_sale_strip()
        self._update_tab_close_buttons()
        if hasattr(self, "lbl_cart_count_pill") and self._active_session_id in self._sessions:
            self._refresh_cart_ui()

        for sid, sdata in self._sessions.items():
            if not sdata.get("has_custom_label") and not sdata.get("edit_order") and not sdata.get("client_name"):
                s_num = sdata.get("session_num")
                if s_num:
                    default_lbl = tr("desks.order.session_default", n=s_num)
                    sdata["default_label"] = default_lbl
                    sdata["label"] = default_lbl
            self._update_tab_label(sid)

        # Top filter bar
        if hasattr(self, "lbl_filter_icon"):
            self.lbl_filter_icon.setToolTip(tr("desks.order.filter_tooltip"))
        if hasattr(self, "lbl_mark_filter"):
            self.lbl_mark_filter.setText(tr("desks.order.lbl_mark"))
        if hasattr(self, "lbl_category_filter"):
            self.lbl_category_filter.setText(tr("desks.order.lbl_category"))
        if hasattr(self, "lbl_color_filter"):
            self.lbl_color_filter.setText(tr("desks.order.lbl_color"))
        for cbo, check_none in (
            (getattr(self, "cbo_mark", None), True),
            (getattr(self, "cbo_category", None), True),
            (getattr(self, "cbo_color", None), False),
        ):
            if cbo and cbo.count() > 0 and (not check_none or cbo.itemData(0) is None):
                cbo.blockSignals(True)
                cbo.setItemText(0, tr("desks.order.filter_all"))
                cbo.blockSignals(False)
        self._update_color_filter_swatch()

        if hasattr(self, "chk_available_only"):
            self.chk_available_only.setText(tr("desks.order.chk_in_stock"))
            self.chk_available_only.setToolTip(tr("desks.order.chk_in_stock_tooltip"))
        if hasattr(self, "txt_search"):
            self.txt_search.setPlaceholderText(tr("desks.order.search_placeholder"))
        if hasattr(self, "btn_reset"):
            self.btn_reset.setToolTip(tr("desks.order.btn_reset_tooltip"))
        if hasattr(self, "btn_refresh"):
            self.btn_refresh.setToolTip(tr("desks.order.btn_refresh_tooltip"))

        # Catalog panel
        if hasattr(self, "table"):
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
        if hasattr(self, "empty_title"):
            self.empty_title.setText(tr("desks.order.empty_title"))
        if hasattr(self, "empty_desc"):
            self.empty_desc.setText(tr("desks.order.empty_desc"))
        if hasattr(self, "btn_empty_reset"):
            self.btn_empty_reset.setText(tr("desks.order.btn_empty_reset"))

        total_filtered = len(getattr(self, "_catalog_filtered_items", []))
        loaded_count = getattr(self, "_catalog_loaded_count", 0)
        if hasattr(self, "lbl_cat_title"):
            if total_filtered > 0:
                self.lbl_cat_title.setText(
                    tr("desks.order.cat_title_count", loaded=loaded_count, total=total_filtered)
                )
            else:
                self.lbl_cat_title.setText(tr("desks.order.cat_title_empty"))
        self._update_catalog_filter_metrics()

        # Cart panel
        active_sdata = self._sessions.get(self._active_session_id, {})
        if hasattr(self, "lbl_cart_header"):
            self.lbl_cart_header.setText(tr("desks.order.cart_header", label=active_sdata.get("label", "")))
        if hasattr(self, "lbl_scanner_status") and self.lbl_scanner_status.text():
            edit_meta = active_sdata.get("edit_order")
            if edit_meta:
                self.lbl_scanner_status.setText(
                    tr(
                        "desks.order.status_edit_mode",
                        order_num=edit_meta.get("order_number") or tr("desks.order.bon_fallback"),
                    )
                )
            elif active_sdata.get("scanner_id"):
                self.lbl_scanner_status.setText(
                    tr("desks.order.status_scanner_active", scanner_id=active_sdata["scanner_id"])
                )
            else:
                self.lbl_scanner_status.setText(tr("desks.order.status_ready"))

        if hasattr(self, "btn_daily_bons"):
            self.btn_daily_bons.setText(tr("desks.order.btn_daily_bons"))
            self.btn_daily_bons.setToolTip(tr("desks.order.btn_daily_bons_tooltip"))
        if hasattr(self, "btn_clear_cart"):
            self.btn_clear_cart.setText(tr("desks.order.btn_clear_cart"))
        if hasattr(self, "cart_table"):
            self.cart_table.setHorizontalHeaderLabels([
                tr("desks.order.cart_col_designation"),
                tr("desks.order.cart_col_ref"),
                tr("desks.order.cart_col_barcode"),
                tr("desks.order.cart_col_qty"),
                tr("desks.order.cart_col_unit_price"),
                tr("desks.order.cart_col_total_ttc"),
                tr("desks.order.cart_col_remove"),
            ])
            if self.cart_table.horizontalHeaderItem(4):
                self.cart_table.horizontalHeaderItem(4).setToolTip(tr("desks.order.cart_col_unit_price_tooltip"))
            if self.cart_table.horizontalHeaderItem(6):
                self.cart_table.horizontalHeaderItem(6).setToolTip(tr("desks.order.cart_col_remove_tooltip"))
            if self.cart_table.rowCount() > 0:
                self._refresh_cart_ui()

        if hasattr(self, "btn_select_client"):
            self.btn_select_client.setText(tr("desks.order.btn_select_client"))
        if hasattr(self, "lbl_cart_empty_title"):
            self.lbl_cart_empty_title.setText(tr("desks.order.cart_empty_title"))
        if hasattr(self, "lbl_cart_empty_desc"):
            self.lbl_cart_empty_desc.setText(tr("desks.order.cart_empty_desc"))
        self._refresh_session_client_strip()

        if hasattr(self, "lbl_tot_tag"):
            self.lbl_tot_tag.setText(tr("desks.order.lbl_total_order_ttc"))
        if hasattr(self, "btn_bon_c"):
            self.btn_bon_c.setText(tr("desks.order.btn_bon_c"))
        if hasattr(self, "btn_credit"):
            self.btn_credit.setText(tr("desks.order.btn_credit"))
        if hasattr(self, "btn_livraison"):
            self.btn_livraison.setText(tr("desks.order.btn_livraison"))
        if hasattr(self, "btn_versement"):
            self.btn_versement.setText(tr("desks.order.btn_versement"))
            self.btn_versement.setToolTip(tr("desks.order.btn_versement_tooltip"))
        if hasattr(self, "btn_confirm_order"):
            self.btn_confirm_order.setText(tr("desks.order.btn_confirm_order"))
        self._sync_bond_type_from_session(self._active_session_id)
        if hasattr(self, "lbl_delivery_bar_title"):
            self.lbl_delivery_bar_title.setText(tr("desks.order.delivery_bar_title"))
        if hasattr(self, "btn_with_delivery"):
            self.btn_with_delivery.setText(tr("desks.order.btn_with_delivery"))
        if hasattr(self, "btn_without_delivery"):
            self.btn_without_delivery.setText(tr("desks.order.btn_without_delivery"))
        if hasattr(self, "btn_edit_delivery_details"):
            self.btn_edit_delivery_details.setText(tr("desks.order.btn_edit_delivery"))
        self._sync_delivery_bar_from_session(self._active_session_id)
