# -*- coding: utf-8 -*-
"""Cart panel layout, column sizing, inline price validation, and cart line mutations."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
    QPushButton, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from i18n import is_rtl, tr
from ui.formatting import format_money
from ui.icons import get_duotone_icon, get_trash_icon

from ._constants import TABLE_STYLE, _fmt_order_money
from ._delegates import _CartProductCellDelegate, _OrderCellTextDelegate
from ._widgets import CartPriceEditor, CartQtyStepper, CartRemoveCellWidget


class _OrderCartMixin:
    """Cart panel layout, column sizing, inline price validation, and cart line mutations."""

    def _create_cart_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("OrderCartPanel")
        panel.setMinimumWidth(400)
        panel.setStyleSheet("""
            QFrame#OrderCartPanel {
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
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        # 1. Cart Header Row: Title + Live Items Count Badge + Clear Button
        header_row = QHBoxLayout()
        header_row.setSpacing(8)
        c_icon = QLabel()
        c_icon.setPixmap(get_duotone_icon("pos", 18).pixmap(18, 18))
        header_row.addWidget(c_icon)

        self.lbl_cart_header = QLabel(
            tr("desks.order.cart_header", label=self._sessions[self._active_session_id]["label"])
        )
        self.lbl_cart_header.setStyleSheet("font-size: 13.5px; font-weight: 800; color: #0F172A;")
        header_row.addWidget(self.lbl_cart_header)

        self.lbl_cart_count_pill = QLabel(tr("desks.order.cart_items_empty_badge"))
        self.lbl_cart_count_pill.setObjectName("CartCountPill")
        self.lbl_cart_count_pill.setStyleSheet("""
            QLabel#CartCountPill {
                background-color: #F0FDFA;
                color: #0E7471;
                border: 1px solid #99F6E4;
                border-radius: 10px;
                padding: 2px 9px;
                font-size: 11px;
                font-weight: 700;
            }
        """)
        header_row.addWidget(self.lbl_cart_count_pill)
        header_row.addStretch()

        self.btn_clear_cart = QPushButton(tr("desks.order.btn_clear_cart"))
        btn_clear = self.btn_clear_cart
        btn_clear.setObjectName("BtnClearOrderCart")
        btn_clear.setIcon(get_trash_icon(14))
        btn_clear.setIconSize(QSize(14, 14))
        btn_clear.setCursor(Qt.PointingHandCursor)
        btn_clear.setFixedHeight(30)
        btn_clear.setStyleSheet("""
            QPushButton#BtnClearOrderCart {
                background-color: #FFFFFF;
                color: #DC2626;
                border: 1px solid #FECACA;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 11.5px;
                font-weight: 700;
            }
            QPushButton#BtnClearOrderCart:hover {
                background-color: #FEF2F2;
                border-color: #DC2626;
            }
        """)
        btn_clear.clicked.connect(self._clear_current_cart)
        header_row.addWidget(btn_clear)
        layout.addLayout(header_row)

        # 2. Inline Active Client Context Bar (visible before checkout!)
        self.client_context_bar = QFrame()
        self.client_context_bar.setObjectName("CartClientContextBar")
        self.client_context_bar.setStyleSheet("""
            QFrame#CartClientContextBar {
                background-color: #F8FAFC;
                border: 1px solid #E2E8F0;
                border-radius: 7px;
            }
            QFrame#CartClientContextBar QLabel {
                border: none;
                background: transparent;
            }
        """)
        cc_lay = QHBoxLayout(self.client_context_bar)
        cc_lay.setContentsMargins(8, 5, 8, 5)
        cc_lay.setSpacing(5)

        cli_icon = QLabel()
        cli_icon.setPixmap(get_duotone_icon("clients", 15).pixmap(15, 15))
        cc_lay.addWidget(cli_icon)

        self.lbl_cart_client = QLabel(tr("desks.order.cart_client_walkin"))
        self.lbl_cart_client.setMinimumWidth(0)
        self.lbl_cart_client.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #334155;")
        cc_lay.addWidget(self.lbl_cart_client, 1)

        self.btn_select_client = QPushButton(tr("desks.order.btn_select_client"))
        self.btn_select_client.setObjectName("BtnCartSelectClient")
        self.btn_select_client.setCursor(Qt.PointingHandCursor)
        self.btn_select_client.setFixedHeight(26)
        self.btn_select_client.setStyleSheet("""
            QPushButton#BtnCartSelectClient {
                background-color: #FFFFFF;
                color: #0E7471;
                border: 1px solid #99F6E4;
                border-radius: 5px;
                padding: 0 7px;
                font-size: 11px;
                font-weight: 700;
            }
            QPushButton#BtnCartSelectClient:hover {
                background-color: #F0FDFA;
                border-color: #0E7471;
            }
        """)
        self.btn_select_client.clicked.connect(self._on_pick_session_client)
        cc_lay.addWidget(self.btn_select_client)

        self.btn_quick_comptoir = QPushButton(tr("desks.order.btn_quick_comptoir"))
        self.btn_quick_comptoir.setObjectName("BtnQuickComptoir")
        self.btn_quick_comptoir.setCursor(Qt.PointingHandCursor)
        self.btn_quick_comptoir.setFixedHeight(26)
        self.btn_quick_comptoir.setToolTip(tr("desks.order.btn_quick_comptoir_tip"))
        self.btn_quick_comptoir.setStyleSheet("""
            QPushButton#BtnQuickComptoir {
                background-color: #ECFDF5;
                color: #065F46;
                border: 1px solid #6EE7B7;
                border-radius: 5px;
                padding: 0 7px;
                font-size: 11px;
                font-weight: 800;
            }
            QPushButton#BtnQuickComptoir:hover {
                background-color: #D1FAE5;
                border-color: #059669;
            }
        """)
        self.btn_quick_comptoir.clicked.connect(self._set_session_quick_comptoir)
        cc_lay.addWidget(self.btn_quick_comptoir)
        layout.addWidget(self.client_context_bar)

        # Compact delivery / client badge shown when mobile or session specifies a delivery location
        self.lbl_cart_delivery_badge = QLabel()
        self.lbl_cart_delivery_badge.setObjectName("OrderCartDeliveryBadge")
        self.lbl_cart_delivery_badge.setWordWrap(True)
        self.lbl_cart_delivery_badge.setStyleSheet(
            "background-color: #E8F8F5; color: #005A57; border: 1px solid #99F6E4; "
            "border-radius: 6px; padding: 4px 10px; font-size: 11px; font-weight: 700;"
        )
        self.lbl_cart_delivery_badge.setVisible(False)
        layout.addWidget(self.lbl_cart_delivery_badge)

        # 3. Cart Stack (Page 0: Clean Zero-Horizontal-Scroll Cart Table | Page 1: Empty State)
        self.cart_stack = QStackedWidget()

        # Cart Items Table (7 logical cols; cols 1 & 2 hidden visually and shown neatly as subtitle in col 0)
        self.cart_table = QTableWidget(0, 7)
        self.cart_table.setObjectName("OrderCartTable")
        self.cart_table.setHorizontalHeaderLabels([
            tr("desks.order.cart_col_designation"),
            tr("desks.order.cart_col_ref"),
            tr("desks.order.cart_col_barcode"),
            tr("desks.order.cart_col_qty"),
            tr("desks.order.cart_col_unit_price"),
            tr("desks.order.cart_col_total_ttc"),
            tr("desks.order.cart_col_remove"),
        ])
        self.cart_table.setStyleSheet(
            TABLE_STYLE
            + """
            QTableWidget#OrderCartTable {
                border: 1px solid #E2E8F0;
                border-radius: 7px;
            }
            QTableWidget#OrderCartTable QHeaderView::section {
                font-size: 11px;
                padding: 5px 3px;
            }
            QTableWidget#OrderCartTable::item {
                padding: 0px;
                border-bottom: 1px solid #F1F5F9;
            }
            """
        )
        self.cart_table.setItemDelegate(_OrderCellTextDelegate(self.cart_table))
        self.cart_table.setItemDelegateForColumn(0, _CartProductCellDelegate(self.cart_table))
        self.cart_table.verticalHeader().setVisible(False)
        self.cart_table.verticalHeader().setDefaultSectionSize(50)
        self.cart_table.horizontalHeader().setFixedHeight(36)
        self.cart_table.horizontalHeader().setMinimumSectionSize(34)
        self.cart_table.setShowGrid(False)
        self.cart_table.setAlternatingRowColors(True)
        self.cart_table.setWordWrap(False)
        self.cart_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.cart_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.cart_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.cart_table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.cart_table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.cart_table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.cart_table.installEventFilter(self)
        self.cart_table.setMinimumHeight(110)

        ch = self.cart_table.horizontalHeader()
        ch.setSectionResizeMode(0, QHeaderView.Interactive)
        self.cart_table.setColumnWidth(0, 135)
        ch.setSectionResizeMode(1, QHeaderView.Interactive)
        self.cart_table.setColumnWidth(1, 80)
        ch.setSectionResizeMode(2, QHeaderView.Interactive)
        self.cart_table.setColumnWidth(2, 90)
        # Hide redundant Ref & Barcode columns visually (rendered neatly as muted line-2 subtitle in Col 0)
        self.cart_table.setColumnHidden(1, True)
        self.cart_table.setColumnHidden(2, True)
        ch.setSectionResizeMode(3, QHeaderView.Fixed)
        self.cart_table.setColumnWidth(3, 84)
        ch.setSectionResizeMode(4, QHeaderView.Fixed)
        self.cart_table.setColumnWidth(4, 74)
        ch.setSectionResizeMode(5, QHeaderView.Fixed)
        self.cart_table.setColumnWidth(5, 84)
        ch.setSectionResizeMode(6, QHeaderView.Fixed)
        self.cart_table.setColumnWidth(6, 38)

        self.cart_table.horizontalHeaderItem(0).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.cart_table.horizontalHeaderItem(1).setTextAlignment(Qt.AlignCenter)
        self.cart_table.horizontalHeaderItem(2).setTextAlignment(Qt.AlignCenter)
        self.cart_table.horizontalHeaderItem(3).setTextAlignment(Qt.AlignCenter)
        self.cart_table.horizontalHeaderItem(4).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.cart_table.horizontalHeaderItem(4).setToolTip(tr("desks.order.cart_col_unit_price_tooltip"))
        self.cart_table.horizontalHeaderItem(5).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.cart_table.horizontalHeaderItem(6).setTextAlignment(Qt.AlignCenter)
        self.cart_table.horizontalHeaderItem(6).setToolTip(tr("desks.order.cart_col_remove_tooltip"))
        ch.sectionResized.connect(self._on_cart_header_section_resized)

        # Clean Empty Cart State
        self.cart_empty_state = QFrame()
        self.cart_empty_state.setObjectName("CartEmptyState")
        self.cart_empty_state.setStyleSheet("""
            QFrame#CartEmptyState {
                background-color: #F8FAFC;
                border: 1px dashed #CBD5E1;
                border-radius: 8px;
            }
            QFrame#CartEmptyState QLabel { border: none; background: transparent; }
        """)
        ce_lay = QVBoxLayout(self.cart_empty_state)
        ce_lay.setAlignment(Qt.AlignCenter)
        ce_lay.setSpacing(4)
        ce_lay.setContentsMargins(12, 10, 12, 10)

        ce_icon = QLabel()
        ce_icon.setAlignment(Qt.AlignCenter)
        ce_icon.setPixmap(get_duotone_icon("pos", 30).pixmap(30, 30))
        ce_lay.addWidget(ce_icon)

        self.lbl_cart_empty_title = QLabel(tr("desks.order.cart_empty_title"))
        self.lbl_cart_empty_title.setAlignment(Qt.AlignCenter)
        self.lbl_cart_empty_title.setStyleSheet("font-size: 12.5px; font-weight: 800; color: #334155;")
        ce_lay.addWidget(self.lbl_cart_empty_title)

        self.lbl_cart_empty_desc = QLabel(tr("desks.order.cart_empty_desc"))
        self.lbl_cart_empty_desc.setAlignment(Qt.AlignCenter)
        self.lbl_cart_empty_desc.setWordWrap(True)
        self.lbl_cart_empty_desc.setStyleSheet("font-size: 11px; color: #64748B;")
        ce_lay.addWidget(self.lbl_cart_empty_desc)

        self.cart_stack.addWidget(self.cart_table)
        self.cart_stack.addWidget(self.cart_empty_state)
        self.cart_stack.setCurrentWidget(self.cart_empty_state)
        layout.addWidget(self.cart_stack, 1)

        self.lbl_cart_price_error = QLabel("")
        self.lbl_cart_price_error.setWordWrap(True)
        self.lbl_cart_price_error.setVisible(False)
        self.lbl_cart_price_error.setStyleSheet("""
            QLabel {
                background-color: #FEF2F2;
                color: #B91C1C;
                border: 1px solid #FCA5A5;
                border-radius: 6px;
                padding: 5px 8px;
                font-size: 11px;
                font-weight: 600;
            }
        """)
        layout.addWidget(self.lbl_cart_price_error)

        # 4. Hero Summary Total Card
        total_box = QFrame()
        total_box.setObjectName("CartTotalBox")
        total_box.setFixedHeight(40)
        total_box.setStyleSheet("""
            QFrame#CartTotalBox {
                background-color: #F0FDFA;
                border: 1px solid #99F6E4;
                border-radius: 8px;
            }
            QFrame#CartTotalBox QLabel {
                border: none;
                background: transparent;
            }
        """)
        tot_layout = QHBoxLayout(total_box)
        tot_layout.setContentsMargins(12, 0, 12, 0)
        self.lbl_tot_tag = QLabel(tr("desks.order.lbl_total_order_ttc"))
        self.lbl_tot_tag.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #0F766E;")
        tot_layout.addWidget(self.lbl_tot_tag)
        tot_layout.addStretch()
        self.lbl_total = QLabel(_fmt_order_money(0.0, "DA"))
        self.lbl_total.setStyleSheet("font-size: 16px; font-weight: 800; color: #0E7471;")
        tot_layout.addWidget(self.lbl_total)
        layout.addWidget(total_box)

        # Delivery selector relocated into the cart panel directly above payment modes
        self.catalog_delivery_bar = self._create_catalog_delivery_bar()
        layout.addWidget(self.catalog_delivery_bar)

        # 5. Two-Step Checkout: Selectable Bon Type + Primary Confirm CTA
        mode_btn_qss = """
            QPushButton {
                background-color: #FFFFFF;
                color: #334155;
                border: 1.5px solid #CBD5E1;
                border-radius: 7px;
                padding: 0 8px;
                font-size: 11.5px;
                font-weight: 700;
            }
            QPushButton:hover {
                background-color: #F0FDFA;
                border-color: #0E7471;
                color: #0E7471;
            }
            QPushButton:checked {
                background-color: #CCFBF1;
                border-color: #0E7471;
                color: #065F5B;
                font-weight: 800;
            }
        """

        self.bond_type_group = QButtonGroup(self)
        self.bond_type_group.setExclusive(True)

        mode_grid = QGridLayout()
        mode_grid.setSpacing(6)

        self.btn_bon_c = QPushButton(tr("desks.order.btn_bon_c"))
        self.btn_bon_c.setIcon(get_duotone_icon("payment", 14))
        self.btn_bon_c.setIconSize(QSize(14, 14))
        self.btn_bon_c.setCursor(Qt.PointingHandCursor)
        self.btn_bon_c.setFixedHeight(34)
        self.btn_bon_c.setCheckable(True)
        self.btn_bon_c.setChecked(True)
        self.btn_bon_c.setStyleSheet(mode_btn_qss)
        self.btn_bon_c.clicked.connect(lambda: self._on_bond_type_selected("BON_C"))
        self.bond_type_group.addButton(self.btn_bon_c)
        mode_grid.addWidget(self.btn_bon_c, 0, 0)

        self.btn_credit = QPushButton(tr("desks.order.btn_credit"))
        self.btn_credit.setIcon(get_duotone_icon("shield_admin", 14))
        self.btn_credit.setIconSize(QSize(14, 14))
        self.btn_credit.setCursor(Qt.PointingHandCursor)
        self.btn_credit.setFixedHeight(34)
        self.btn_credit.setCheckable(True)
        self.btn_credit.setStyleSheet(mode_btn_qss)
        self.btn_credit.clicked.connect(lambda: self._on_bond_type_selected("BON_CREDIT"))
        self.bond_type_group.addButton(self.btn_credit)
        mode_grid.addWidget(self.btn_credit, 0, 1)

        self.btn_livraison = QPushButton(tr("desks.order.btn_livraison"))
        self.btn_livraison.setIcon(get_duotone_icon("truck_delivery", 14))
        self.btn_livraison.setIconSize(QSize(14, 14))
        self.btn_livraison.setCursor(Qt.PointingHandCursor)
        self.btn_livraison.setFixedHeight(34)
        self.btn_livraison.setCheckable(True)
        self.btn_livraison.setStyleSheet(mode_btn_qss)
        self.btn_livraison.clicked.connect(lambda: self._on_bond_type_selected("BON_LIVRAISON"))
        self.bond_type_group.addButton(self.btn_livraison)
        mode_grid.addWidget(self.btn_livraison, 1, 0)

        self.btn_versement = QPushButton(tr("desks.order.btn_versement"))
        self.btn_versement.setIcon(get_duotone_icon("kpi_wallet", 14))
        self.btn_versement.setIconSize(QSize(14, 14))
        self.btn_versement.setCursor(Qt.PointingHandCursor)
        self.btn_versement.setFixedHeight(34)
        self.btn_versement.setCheckable(True)
        self.btn_versement.setToolTip(tr("desks.order.btn_versement_tooltip"))
        self.btn_versement.setStyleSheet(mode_btn_qss)
        self.btn_versement.clicked.connect(lambda: self._on_bond_type_selected("BON_VERSEMENT"))
        self.bond_type_group.addButton(self.btn_versement)
        mode_grid.addWidget(self.btn_versement, 1, 1)

        layout.addLayout(mode_grid)

        self.btn_confirm_order = QPushButton(tr("desks.order.btn_confirm_order"))
        self.btn_confirm_order.setObjectName("BtnOrderPrimaryPay")
        self.btn_confirm_order.setIcon(get_duotone_icon("payment_white", 16))
        self.btn_confirm_order.setIconSize(QSize(16, 16))
        self.btn_confirm_order.setCursor(Qt.PointingHandCursor)
        self.btn_confirm_order.setFixedHeight(36)
        self.btn_confirm_order.setStyleSheet("""
            QPushButton#BtnOrderPrimaryPay {
                background-color: #0E7471;
                color: #FFFFFF;
                font-weight: 800;
                font-size: 13px;
                border: none;
                border-radius: 8px;
                padding: 0 14px;
            }
            QPushButton#BtnOrderPrimaryPay:hover { background-color: #0A5C59; }
            QPushButton#BtnOrderPrimaryPay:pressed { background-color: #084846; }
            QPushButton#BtnOrderPrimaryPay:disabled {
                background-color: #CBD5E1;
                color: #64748B;
            }
        """)
        self.btn_confirm_order.setEnabled(False)
        self.btn_confirm_order.setToolTip(tr("desks.order.msg_empty_cart_body"))
        self.btn_confirm_order.clicked.connect(self._confirm_active_order)
        layout.addWidget(self.btn_confirm_order)
        return panel

    def _adjust_cart_column_widths(self) -> None:
        """Keeps Col 0 (Designation + Ref subtitle) stretching cleanly across all remaining width."""
        if getattr(self, "_is_adjusting_cart_columns", False):
            return
        if not hasattr(self, "cart_table") or self.cart_table is None:
            return
        self._is_adjusting_cart_columns = True
        try:
            viewport_w = self.cart_table.viewport().width()
            if viewport_w <= 0:
                if self.cart_table.columnWidth(0) < 135:
                    self.cart_table.setColumnWidth(0, 135)
                return
            other_widths = sum(
                self.cart_table.columnWidth(c)
                for c in range(self.cart_table.columnCount())
                if c != 0 and not self.cart_table.isColumnHidden(c)
            )
            avail = viewport_w - other_widths
            target = avail if avail >= 120 else 120
            if self.cart_table.columnWidth(0) != target:
                self.cart_table.setColumnWidth(0, target)
        finally:
            self._is_adjusting_cart_columns = False

    def _on_cart_header_section_resized(self, logical_index: int, old_size: int, new_size: int) -> None:
        """Ensures cart designation column does not shrink below readable threshold."""
        if getattr(self, "_is_adjusting_cart_columns", False):
            return
        if logical_index == 0:
            if new_size < 120:
                self.cart_table.setColumnWidth(0, 120)
        else:
            self._adjust_cart_column_widths()

    def _show_cart_price_error(self, message: str) -> None:
        if hasattr(self, "lbl_cart_price_error") and self.lbl_cart_price_error is not None:
            self.lbl_cart_price_error.setText(message)
            self.lbl_cart_price_error.setVisible(True)
        if hasattr(self, "lbl_scanner_status") and self.lbl_scanner_status is not None:
            self.lbl_scanner_status.setText(message)

    def _clear_cart_price_error(self) -> None:
        if hasattr(self, "lbl_cart_price_error") and self.lbl_cart_price_error is not None:
            self.lbl_cart_price_error.clear()
            self.lbl_cart_price_error.setVisible(False)

    def _on_cart_price_live_validation(self, is_valid: bool, attempted: float, floor: float) -> None:
        if is_valid:
            self._clear_cart_price_error()
            return
        if attempted <= 0:
            self._show_cart_price_error(tr("desks.order.err_price_zero"))
        else:
            self._show_cart_price_error(
                tr(
                    "desks.order.err_price_below_cost",
                    attempted=format_money(attempted),
                    floor=format_money(floor),
                )
            )

    def _on_cart_price_rejected(self, attempted: float, floor: float) -> None:
        if attempted <= 0:
            self._show_cart_price_error(tr("desks.order.err_price_zero_reverted"))
        else:
            self._show_cart_price_error(
                tr(
                    "desks.order.err_price_below_cost_reverted",
                    attempted=format_money(attempted),
                    floor=format_money(floor),
                )
            )

    def _update_line_price(self, index: int, new_price: float, *, clear_error: bool = True) -> bool:
        if self._active_session_id not in self._sessions:
            return False
        cart = self._sessions[self._active_session_id]["cart"]
        if not (0 <= index < len(cart)):
            return False

        item = cart[index]
        floor = float(item.get("purchase_price") or 0.0)
        price_val = round(float(new_price or 0.0), 2)
        if price_val <= 0 or (floor > 0 and price_val + 1e-6 < floor):
            self._on_cart_price_rejected(price_val, floor)
            return False

        item["unit_price_ttc"] = price_val
        line_tot = price_val * int(item["quantity"])
        it_tot = self.cart_table.item(index, 5)
        if it_tot:
            it_tot.setText(_fmt_order_money(line_tot, "DA"))
            it_tot.setToolTip(
                tr(
                    "desks.order.line_total_tooltip",
                    unit_price=format_money(price_val),
                    line_total=format_money(line_tot),
                )
            )

        total_ttc = sum(float(it["unit_price_ttc"]) * int(it["quantity"]) for it in cart)
        self.lbl_total.setText(_fmt_order_money(total_ttc, "DA"))
        self._update_tab_label(self._active_session_id)
        if clear_error:
            self._clear_cart_price_error()
        return True

    def _refresh_cart_ui(self) -> None:
        cart = self._sessions[self._active_session_id]["cart"]
        self.cart_table.setRowCount(0)
        self._clear_cart_price_error()
        total_ttc = 0.0
        total_qty = 0

        for idx, item in enumerate(cart):
            row = self.cart_table.rowCount()
            self.cart_table.insertRow(row)
            qty_i = int(item["quantity"])
            total_qty += qty_i
            line_tot = item["unit_price_ttc"] * qty_i
            total_ttc += line_tot

            ref_val = str(
                item.get("ref")
                or item.get("Primary_Ref")
                or item.get("Manuf_Cat_No")
                or item.get("Barcode")
                or item.get("barcode")
                or "---"
            )
            bc_val = str(item.get("barcode") or item.get("Barcode") or "---").strip() or "---"

            # Col 0: Désignation Produit + subtle Ref/Barcode subtitle on line 2
            prod_title = f"{item.get('mark', '')} {item.get('name', '')}".strip()
            sub_parts = []
            if ref_val and ref_val not in ("---", "—"):
                sub_parts.append(ref_val)
            if bc_val and bc_val not in ("---", "—") and bc_val != ref_val:
                sub_parts.append(bc_val)
            it_name = QTableWidgetItem(prod_title)
            it_name.setData(Qt.UserRole + 2, " • ".join(sub_parts))
            it_name.setToolTip(f"{prod_title}\n{' • '.join(sub_parts)}" if sub_parts else prod_title)
            self.cart_table.setItem(row, 0, it_name)

            # Col 1: Réf du produit (kept in logical column for data/test access)
            it_ref = QTableWidgetItem(ref_val)
            it_ref.setTextAlignment(Qt.AlignCenter)
            it_ref.setToolTip(tr("desks.order.ref_tooltip", refs=ref_val))
            self.cart_table.setItem(row, 1, it_ref)

            # Col 2: Code-barres (kept in logical column for data/test access)
            it_bc = QTableWidgetItem(bc_val)
            it_bc.setTextAlignment(Qt.AlignCenter)
            it_bc.setFont(QFont("Consolas", 9, QFont.Bold))
            it_bc.setToolTip(tr("desks.order.barcode_tooltip", barcode=bc_val))
            self.cart_table.setItem(row, 2, it_bc)

            # Col 3: Quantité (Stepper with - / qty / +)
            raw_max = int(item.get("max_avail") or 0)
            stepper = CartQtyStepper(
                qty=qty_i,
                max_qty=raw_max if raw_max > 0 else max(99, qty_i),
            )
            stepper.qtyChanged.connect(lambda val, i=idx: self._update_line_qty(i, val))
            self.cart_table.setCellWidget(row, 3, stepper)

            # Col 4: Prix Unitaire TTC modifiable manuellement + Validation marge
            price_editor = CartPriceEditor(
                unit_price=float(item.get("unit_price_ttc") or 0.0),
                purchase_price=float(item.get("purchase_price") or 0.0),
            )
            price_editor.liveValidationChanged.connect(self._on_cart_price_live_validation)
            price_editor.priceRejected.connect(self._on_cart_price_rejected)
            price_editor.priceLiveUpdated.connect(lambda val, i=idx: self._update_line_price(i, val, clear_error=True))
            price_editor.priceCommitted.connect(lambda val, i=idx: self._update_line_price(i, val, clear_error=True))
            self.cart_table.setCellWidget(row, 4, price_editor)

            # Col 5: Total TTC (Bold teal font, right aligned, RTL-safe)
            it_tot = QTableWidgetItem(_fmt_order_money(line_tot, "DA"))
            it_tot.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_tot.setFont(QFont("Segoe UI", 9, QFont.Bold))
            it_tot.setForeground(QColor("#0E7471"))
            it_tot.setToolTip(
                tr(
                    "desks.order.line_total_tooltip",
                    unit_price=format_money(item["unit_price_ttc"]),
                    line_total=format_money(line_tot),
                )
            )
            self.cart_table.setItem(row, 5, it_tot)

            # Col 6: Action Supprimer (Dedicated remove button with vector trash icon)
            del_widget = CartRemoveCellWidget(on_remove=lambda i=idx: self._remove_cart_line(i))
            self.cart_table.setCellWidget(row, 6, del_widget)

        self.lbl_total.setText(_fmt_order_money(total_ttc, "DA"))
        if hasattr(self, "lbl_cart_count_pill"):
            if cart:
                self.lbl_cart_count_pill.setText(tr("desks.order.cart_items_badge", lines=len(cart), qty=total_qty))
            else:
                self.lbl_cart_count_pill.setText(tr("desks.order.cart_items_empty_badge"))
        if hasattr(self, "cart_stack"):
            self.cart_stack.setCurrentWidget(self.cart_table if cart else self.cart_empty_state)
        if hasattr(self, "btn_confirm_order"):
            has_cart = bool(cart)
            self.btn_confirm_order.setEnabled(has_cart)
            self.btn_confirm_order.setToolTip("" if has_cart else tr("desks.order.msg_empty_cart_body"))
        self._refresh_session_client_strip()
        self._adjust_cart_column_widths()

    def _remove_cart_line(self, index: int) -> None:
        """Removes a specific line item (and any auto-linked companions) from the active session cart."""
        if self._active_session_id in self._sessions:
            cart = self._sessions[self._active_session_id]["cart"]
            if 0 <= index < len(cart):
                removed_pid = int(cart[index].get("product_id") or 0)
                del cart[index]
                # Remove linked companion rows tied to this main product
                cart[:] = [
                    it for it in cart
                    if int(it.get("linked_main_product_id") or 0) != removed_pid
                ]
                self._refresh_cart_ui()
                self._update_tab_label(self._active_session_id)

    def _update_line_qty(self, index: int, new_qty: int) -> None:
        cart = self._sessions[self._active_session_id]["cart"]
        if 0 <= index < len(cart):
            target_pid = int(cart[index].get("product_id") or 0)
            if new_qty <= 0:
                self._remove_cart_line(index)
                return
            cart[index]["quantity"] = int(new_qty)
            synced_companion = False
            for comp in cart:
                if int(comp.get("linked_main_product_id") or 0) == target_pid:
                    qpu = max(1, int(comp.get("linked_qty_per_unit") or 1))
                    comp["quantity"] = min(int(comp.get("max_avail") or (int(new_qty) * qpu)), int(new_qty) * qpu)
                    synced_companion = True
            if synced_companion:
                self._refresh_cart_ui()
                self._update_tab_label(self._active_session_id)
                return
            line_tot = cart[index]["unit_price_ttc"] * cart[index]["quantity"]
            it_tot = self.cart_table.item(index, 5)
            if it_tot:
                it_tot.setText(_fmt_order_money(line_tot, "DA"))
                it_tot.setToolTip(
                    tr(
                        "desks.order.line_total_tooltip",
                        unit_price=format_money(cart[index]["unit_price_ttc"]),
                        line_total=format_money(line_tot),
                    )
                )
            total_ttc = sum(it["unit_price_ttc"] * it["quantity"] for it in cart)
            total_qty = sum(int(it["quantity"]) for it in cart)
            self.lbl_total.setText(_fmt_order_money(total_ttc, "DA"))
            if hasattr(self, "lbl_cart_count_pill"):
                self.lbl_cart_count_pill.setText(tr("desks.order.cart_items_badge", lines=len(cart), qty=total_qty))
            if hasattr(self, "btn_confirm_order"):
                has_cart = bool(cart)
                self.btn_confirm_order.setEnabled(has_cart)
                self.btn_confirm_order.setToolTip("" if has_cart else tr("desks.order.msg_empty_cart_body"))
            self._update_tab_label(self._active_session_id)

    def _clear_current_cart(self) -> None:
        if self._active_session_id in self._sessions:
            sdata = self._sessions[self._active_session_id]
            sdata["cart"] = []
            sdata["selected_bond_type"] = "BON_C"
            if not sdata.get("edit_order"):
                sdata["client_id"] = None
                sdata["client_name"] = ""
                sdata["client_phone"] = ""
                sdata["client_address"] = ""
                sdata["delivery_address"] = ""
                sdata["delivery_details"] = None
                sdata["source"] = "desktop"
                sdata["created_by"] = ""
                sdata["client_confirmed"] = False
                if not sdata.get("has_custom_label"):
                    s_num = sdata.get("session_num")
                    sdata["label"] = sdata.get("default_label") or (
                        tr("desks.order.session_default", n=s_num) if s_num else self._active_session_id
                    )
            else:
                sdata["delivery_address"] = ""
                sdata["delivery_details"] = None
            if hasattr(self, "lbl_cart_header"):
                self.lbl_cart_header.setText(tr("desks.order.cart_header", label=sdata["label"]))
        self._clear_cart_price_error()
        self._update_tab_label(self._active_session_id)
        self._refresh_cart_ui()
        self._refresh_session_delivery_badge(self._active_session_id)
        self._sync_delivery_bar_from_session(self._active_session_id)
        self._sync_bond_type_from_session(self._active_session_id)
