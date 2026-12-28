# -*- coding: utf-8 -*-
"""
Full Bon & Products Editor Dialog for the Versement workspace.
Allows users to manually search and add new products, adjust quantities and unit prices,
or remove products from any Bon de Versement, automatically recalculating totals,
theoretical stock reservations, and remaining balances.
"""

import logging
from decimal import Decimal
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractSpinBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money, format_money_ltr
from ui.icons import get_duotone_icon
from ui.theme_tokens import fit_dialog_to_screen
from ui.widgets.flow_layout import FlowLayout
from .bon_payments_dialogs import _resolve_bonds_manager

logger = logging.getLogger("StockLam.UI.BonProductsEditDialog")


class BonProductsEditDialog(QDialog):
    """
    Large dialog enabling complete manual editing of products inside a Bon:
    - Left pane: manual catalog search to find & add products by name, Réf, barcode, brand, or color.
    - Right pane: current Bon lines with editable quantity, unit price TTC, and row removal.
    """

    def __init__(
        self,
        data_manager: Any,
        bon_data: Dict[str, Any],
        current_user: Optional[Dict[str, Any]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self._bonds_mgr = _resolve_bonds_manager(data_manager)
        self.bon_data = dict(bon_data or {})
        self.current_user = current_user or {}
        self.order_id = int(self.bon_data.get("Order_ID") or 0)
        self.has_changes = False

        self._order_full: Dict[str, Any] = {}
        self._catalog_items: List[Dict[str, Any]] = []
        self._filtered_catalog: List[Dict[str, Any]] = []
        self._bon_lines: List[Dict[str, Any]] = []
        self._already_paid = float(
            self.bon_data.get("Total_Paid")
            if self.bon_data.get("Total_Paid") is not None
            else (self.bon_data.get("Amount_Paid_So_Far") or 0.0)
        )

        self._ord_num = str(self.bon_data.get("Order_Number") or f"#{self.order_id}")
        self.setModal(True)
        self.resize(1120, 680)
        self.setMinimumSize(680, 440)

        self._load_initial_data()
        status_up = str(self._order_full.get("Status") or self.bon_data.get("Status") or "").upper()
        self._already_paid = max(
            self._already_paid,
            float(self._order_full.get("Amount_Paid_So_Far") or 0.0),
        )
        self._is_paid_readonly = (status_up == "CANCELLED")
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self._filter_catalog()
        self._rebuild_lines_table()
        fit_dialog_to_screen(self, center=True)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        fit_dialog_to_screen(self, center=True)

    def _load_initial_data(self) -> None:
        # 1. Load full order & lines
        if self._bonds_mgr and hasattr(self._bonds_mgr, "get_order_by_id") and self.order_id:
            try:
                fetched = self._bonds_mgr.get_order_by_id(self.order_id)
                if isinstance(fetched, dict):
                    self._order_full = fetched
            except Exception as err:
                logger.error(f"Error loading order #{self.order_id}: {err}")

        if not self._order_full:
            self._order_full = dict(self.bon_data)

        raw_lines = self._order_full.get("lines") or []
        if not raw_lines and self._bonds_mgr and hasattr(self._bonds_mgr, "get_order_lines") and self.order_id:
            try:
                raw_lines = self._bonds_mgr.get_order_lines(self.order_id) or []
            except Exception:
                raw_lines = []

        self._bon_lines = []
        for ln in raw_lines:
            self._bon_lines.append(
                {
                    "product_id": int(ln.get("Product_ID") or 0),
                    "name": str(ln.get("Product_Name") or f"Produit #{ln.get('Product_ID', '')}"),
                    "brand": str(ln.get("Brand_Mark") or ""),
                    "color": str(ln.get("Color_Finish") or ln.get("Requested_Color") or ""),
                    "barcode": str(ln.get("Barcode") or ""),
                    "quantity": max(1, int(ln.get("Quantity_Ordered") or 1)),
                    "unit_price_ttc": float(ln.get("Unit_Price_TTC") or 0.0),
                }
            )

        # 2. Load catalog products for manual search
        catalog: List[Dict[str, Any]] = []
        if self.data_manager is not None:
            if hasattr(self.data_manager, "serials") and hasattr(
                self.data_manager.serials, "get_catalog_with_theoretical_stock"
            ):
                try:
                    catalog = (
                        self.data_manager.serials.get_catalog_with_theoretical_stock(only_available=False) or []
                    )
                except Exception as err:
                    logger.warning(f"Catalog load via serials failed: {err}")
            if not catalog and hasattr(self.data_manager, "products") and hasattr(
                self.data_manager.products, "get_all_products"
            ):
                try:
                    catalog = self.data_manager.products.get_all_products() or []
                except Exception as err:
                    logger.warning(f"Catalog load via products failed: {err}")

        self._catalog_items = [dict(p) for p in catalog]

    def _init_ui(self) -> None:
        self.setObjectName("BonProductsEditDialog")
        self.setStyleSheet(
            """
            QDialog#BonProductsEditDialog { background-color: #F8FAFC; }
            QFrame#BonEditCard {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }
            QFrame#BonEditCard QLabel { border: none; background: transparent; }
            QLineEdit#BonCatalogSearch {
                background-color: #FFFFFF;
                border: 1.5px solid #CBD5E1;
                border-radius: 6px;
                padding: 6px 12px;
                min-height: 26px;
                max-height: 40px;
                font-size: 13px;
                color: #0F172A;
            }
            QLineEdit#BonCatalogSearch:focus { border: 1.5px solid #0E7471; }
            QDialog#BonProductsEditDialog QSpinBox,
            QDialog#BonProductsEditDialog QDoubleSpinBox,
            QDialog#BonProductsEditDialog QTableWidget#BonLinesTable QSpinBox,
            QDialog#BonProductsEditDialog QTableWidget#BonLinesTable QDoubleSpinBox {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 5px;
                padding: 2px 6px;
                margin: 0px;
                min-height: 28px;
                max-height: 32px;
                font-size: 12px;
                font-weight: 600;
                color: #0F172A;
            }
            QDialog#BonProductsEditDialog QSpinBox:focus,
            QDialog#BonProductsEditDialog QDoubleSpinBox:focus,
            QDialog#BonProductsEditDialog QTableWidget#BonLinesTable QSpinBox:focus,
            QDialog#BonProductsEditDialog QTableWidget#BonLinesTable QDoubleSpinBox:focus {
                border: 1.5px solid #0E7471;
                background-color: #FFFFFF;
            }
            QTableWidget#BonCatalogTable,
            QTableWidget#BonLinesTable {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
                gridline-color: #F1F5F9;
                font-size: 12px;
                color: #0F172A;
                alternate-background-color: #F8FAFC;
                selection-background-color: #E6F4F1;
                selection-color: #0F172A;
            }
            QTableWidget#BonCatalogTable::item,
            QTableWidget#BonLinesTable::item {
                padding: 4px 8px;
            }
            QTableWidget#BonCatalogTable QHeaderView::section,
            QTableWidget#BonLinesTable QHeaderView::section {
                background-color: #F8FAFC;
                color: #334155;
                font-weight: 700;
                font-size: 11.5px;
                border: none;
                border-bottom: 2px solid #0E7471;
                padding: 6px 8px;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        # Header Summary Card (responsive FlowLayout avoids clipping on compact screens)
        hdr = QFrame()
        hdr.setObjectName("BonEditCard")
        hdr_outer = QVBoxLayout(hdr)
        hdr_outer.setContentsMargins(14, 10, 14, 10)
        hdr_outer.setSpacing(6)
        h_lay = FlowLayout(margin=0, h_spacing=16, v_spacing=8)

        ord_num = str(self._order_full.get("Order_Number") or self.bon_data.get("Order_Number") or f"#{self.order_id}")
        client_name = str(self._order_full.get("Client_Name") or self.bon_data.get("Client_Name") or "Client")
        self._ord_num = ord_num
        self._client_name = client_name

        self.lbl_info = QLabel()
        self.lbl_info.setStyleSheet("font-size: 13px; color: #0F172A; padding: 3px 0px;")
        h_lay.addWidget(self.lbl_info)

        self.lbl_paid_info = QLabel()
        self.lbl_paid_info.setStyleSheet("font-size: 12.5px; font-weight: 700; color: #0E7471; padding: 3px 0px;")
        h_lay.addWidget(self.lbl_paid_info)

        self.lbl_new_total = QLabel()
        self.lbl_new_total.setStyleSheet(
            "font-size: 13px; font-weight: 800; color: #0F172A; "
            "background-color: #CCFBF1; border-radius: 6px; padding: 5px 12px;"
        )
        h_lay.addWidget(self.lbl_new_total)

        self.lbl_new_rem = QLabel()
        self.lbl_new_rem.setStyleSheet("font-size: 12.5px; font-weight: 700; color: #B45309; padding: 3px 0px;")
        h_lay.addWidget(self.lbl_new_rem)
        hdr_outer.addLayout(h_lay)
        root.addWidget(hdr)

        self.lbl_readonly_banner = QLabel(tr("versement.products_dialog.readonly_paid_notice"))
        self.lbl_readonly_banner.setObjectName("BonProductsReadonlyBanner")
        self.lbl_readonly_banner.setWordWrap(True)
        self.lbl_readonly_banner.setStyleSheet(
            "background-color: #FEF3C7; color: #92400E; border: 1px solid #FDE68A; "
            "border-radius: 6px; padding: 7px 12px; font-size: 12px; font-weight: 700;"
        )
        self.lbl_readonly_banner.setVisible(self._is_paid_readonly)
        root.addWidget(self.lbl_readonly_banner)

        # Split Pane: Left = Manual Product Catalog Search | Right = Bon Products Editor
        splitter = QSplitter(Qt.Horizontal)
        splitter.setChildrenCollapsible(False)

        # Left Pane: Catalog Search
        left_card = QFrame()
        left_card.setObjectName("BonEditCard")
        left_card.setMinimumWidth(330)
        l_lay = QVBoxLayout(left_card)
        l_lay.setContentsMargins(12, 12, 12, 12)
        l_lay.setSpacing(10)

        self.lbl_cat = QLabel()
        self.lbl_cat.setStyleSheet("font-size: 13px; font-weight: 700; color: #0F172A;")
        l_lay.addWidget(self.lbl_cat)

        self.txt_cat_search = QLineEdit()
        self.txt_cat_search.setObjectName("BonCatalogSearch")
        self.txt_cat_search.setFixedHeight(40)
        self.txt_cat_search.setClearButtonEnabled(True)
        self.txt_cat_search.textChanged.connect(self._filter_catalog)
        l_lay.addWidget(self.txt_cat_search)

        self.cat_table = QTableWidget(0, 5)
        self.cat_table.setObjectName("BonCatalogTable")
        self.cat_table.setHorizontalHeaderLabels(["Produit", "Réf / Code", "Stock", "Prix TTC", ""])
        self.cat_table.verticalHeader().setVisible(False)
        self.cat_table.verticalHeader().setDefaultSectionSize(46)
        self.cat_table.horizontalHeader().setFixedHeight(40)
        self.cat_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.cat_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.cat_table.setAlternatingRowColors(True)
        self.cat_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.cat_table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.cat_table.doubleClicked.connect(self._on_catalog_double_click)
        ch = self.cat_table.horizontalHeader()
        ch.setSectionResizeMode(0, QHeaderView.Stretch)
        ch.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        ch.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        ch.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        ch.setSectionResizeMode(4, QHeaderView.Fixed)
        self.cat_table.setColumnWidth(4, 94)
        l_lay.addWidget(self.cat_table, 1)

        splitter.addWidget(left_card)

        # Right Pane: Current Bon Products
        right_card = QFrame()
        right_card.setObjectName("BonEditCard")
        right_card.setMinimumWidth(330)
        r_lay = QVBoxLayout(right_card)
        r_lay.setContentsMargins(12, 12, 12, 12)
        r_lay.setSpacing(10)

        self.lbl_lines = QLabel()
        self.lbl_lines.setStyleSheet("font-size: 13px; font-weight: 700; color: #0F172A;")
        r_lay.addWidget(self.lbl_lines)

        self.lines_table = QTableWidget(0, 5)
        self.lines_table.setObjectName("BonLinesTable")
        self.lines_table.setHorizontalHeaderLabels(["Produit", "Qté", "Prix Unit. TTC", "Total TTC", "Suppr."])
        self.lines_table.verticalHeader().setVisible(False)
        self.lines_table.verticalHeader().setDefaultSectionSize(48)
        self.lines_table.horizontalHeader().setFixedHeight(40)
        self.lines_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.lines_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.lines_table.setAlternatingRowColors(True)
        self.lines_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.lines_table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        lh = self.lines_table.horizontalHeader()
        lh.setSectionResizeMode(0, QHeaderView.Stretch)
        lh.setSectionResizeMode(1, QHeaderView.Fixed)
        lh.setSectionResizeMode(2, QHeaderView.Fixed)
        lh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        lh.setSectionResizeMode(4, QHeaderView.Fixed)
        self.lines_table.setColumnWidth(1, 86)
        self.lines_table.setColumnWidth(2, 138)
        self.lines_table.setColumnWidth(4, 70)
        r_lay.addWidget(self.lines_table, 1)

        self.lbl_validation_err = QLabel("")
        self.lbl_validation_err.setWordWrap(True)
        self.lbl_validation_err.setStyleSheet("font-size: 12px; font-weight: 700; color: #DC2626;")
        self.lbl_validation_err.setVisible(False)
        r_lay.addWidget(self.lbl_validation_err)

        splitter.addWidget(right_card)
        splitter.setSizes([540, 560])
        root.addWidget(splitter, 1)

        # Footer Buttons
        footer = QHBoxLayout()
        footer.setSpacing(10)

        self.btn_cancel = QPushButton()
        self.btn_cancel.setIcon(get_duotone_icon("close_slate", 15))
        self.btn_cancel.setIconSize(QSize(15, 15))
        self.btn_cancel.setFixedHeight(38)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setStyleSheet(
            "QPushButton { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:6px; "
            "color:#334155; font-weight:600; padding:0px 18px; }"
            "QPushButton:hover { background:#F8FAFC; }"
        )
        self.btn_cancel.clicked.connect(self.reject)
        footer.addWidget(self.btn_cancel)
        footer.addStretch(1)

        self.btn_save = QPushButton()
        self.btn_save.setIcon(get_duotone_icon("save_white", 16))
        self.btn_save.setIconSize(QSize(16, 16))
        self.btn_save.setFixedHeight(40)
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.setStyleSheet(
            "QPushButton { background:#0E7471; border:none; border-radius:6px; "
            "color:#FFFFFF; font-size:13px; font-weight:700; padding:0px 22px; }"
            "QPushButton:hover { background:#0A5C59; }"
            "QPushButton:disabled { background:#CBD5E1; color:#64748B; }"
        )
        self.btn_save.clicked.connect(self._save_changes)
        footer.addWidget(self.btn_save)
        root.addLayout(footer)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("versement.products_dialog.window_title", ord_num=self._ord_num))
        self.lbl_info.setText(
            tr("versement.products_dialog.header_info", ord_num=f"\u2066{self._ord_num}\u2069", client=self._client_name)
        )
        if hasattr(self, "lbl_readonly_banner"):
            self.lbl_readonly_banner.setText(tr("versement.products_dialog.readonly_paid_notice"))
        self.lbl_paid_info.setText(tr("versement.products_dialog.lbl_paid", amount=format_money_ltr(self._already_paid)))
        self.lbl_cat.setText(tr("versement.products_dialog.lbl_catalog_step"))
        self.txt_cat_search.setPlaceholderText(tr("versement.products_dialog.catalog_search_placeholder"))
        self.cat_table.setHorizontalHeaderLabels([
            tr("versement.products_dialog.cat_col_product"),
            tr("versement.products_dialog.cat_col_ref"),
            tr("versement.products_dialog.cat_col_stock"),
            tr("versement.products_dialog.cat_col_price"),
            "",
        ])
        self.lbl_lines.setText(tr("versement.products_dialog.lbl_lines_step"))
        self.lines_table.setHorizontalHeaderLabels([
            tr("versement.products_dialog.lines_col_product"),
            tr("versement.products_dialog.lines_col_qty"),
            tr("versement.products_dialog.lines_col_unit_price"),
            tr("versement.products_dialog.lines_col_total_ttc"),
            tr("versement.products_dialog.lines_col_remove"),
        ])
        self.btn_cancel.setText(tr("versement.products_dialog.btn_cancel"))
        self.btn_save.setText(tr("versement.products_dialog.btn_save"))
        if hasattr(self, "_filtered_catalog"):
            self._populate_catalog_table()
        if hasattr(self, "_bon_lines"):
            self._rebuild_lines_table()

    def _resolve_product_price_ttc(self, prod: Dict[str, Any]) -> float:
        for key in ("Selling_Price_TTC", "Prix_1_TTC", "Price_1_TTC"):
            if prod.get(key) is not None and float(prod.get(key) or 0) > 0:
                return float(prod[key])
        ht = float(prod.get("Default_Selling_Price_HT") or prod.get("Selling_Price_HT") or 0.0)
        tva = float(prod.get("Selling_TVA_Percent") or 0.0)
        return round(ht * (1.0 + tva / 100.0), 2)

    def _filter_catalog(self) -> None:
        q = self.txt_cat_search.text().strip().lower()
        filtered: List[Dict[str, Any]] = []
        for p in self._catalog_items:
            if q:
                hay = " ".join(
                    str(p.get(k) or "")
                    for k in ("Product_Name", "Brand_Mark", "Color_Finish", "Barcode", "Manuf_Cat_No", "Primary_Ref", "Ref_Code")
                ).lower()
                if q not in hay:
                    continue
            filtered.append(p)
        self._filtered_catalog = filtered[:120]
        self._populate_catalog_table()

    def _populate_catalog_table(self) -> None:
        self.cat_table.setRowCount(0)
        bold = QFont("Segoe UI", 9, QFont.Bold)
        for row_idx, p in enumerate(self._filtered_catalog):
            self.cat_table.insertRow(row_idx)
            name = str(p.get("Product_Name") or "")
            brand = str(p.get("Brand_Mark") or "").strip()
            disp_name = f"{brand} — {name}" if brand and brand.lower() not in name.lower() else name

            it_name = QTableWidgetItem(disp_name)
            it_name.setFont(bold)
            self.cat_table.setItem(row_idx, 0, it_name)

            ref_code = str(p.get("Manuf_Cat_No") or p.get("Primary_Ref") or p.get("Barcode") or "—")
            it_ref = QTableWidgetItem(ref_code)
            it_ref.setTextAlignment(Qt.AlignCenter)
            self.cat_table.setItem(row_idx, 1, it_ref)

            avail = int(p.get("Available_Theoretical_Qty") if p.get("Available_Theoretical_Qty") is not None else (p.get("Physical_Stock_Qty") or 0))
            phys_q = int(p.get("Physical_Stock_Qty") or 0)
            it_stk = QTableWidgetItem(str(avail))
            it_stk.setTextAlignment(Qt.AlignCenter)
            it_stk.setForeground(QColor("#15803D" if avail > 0 else ("#D97706" if phys_q > 0 else "#DC2626")))
            self.cat_table.setItem(row_idx, 2, it_stk)

            price_ttc = self._resolve_product_price_ttc(p)
            it_pr = QTableWidgetItem(format_money_ltr(price_ttc, currency="DA"))
            it_pr.setTextAlignment((Qt.AlignLeft if is_rtl() else Qt.AlignRight) | Qt.AlignVCenter)
            self.cat_table.setItem(row_idx, 3, it_pr)

            btn_add = QPushButton(tr("versement.products_dialog.btn_add_product"))
            btn_add.setObjectName("BtnBonCatalogAdd")
            btn_add.setFixedHeight(32)
            btn_add.setCursor(Qt.PointingHandCursor)
            can_add = (avail > 0 or phys_q > 0) and (not self._is_paid_readonly)
            btn_add.setEnabled(can_add)
            if self._is_paid_readonly:
                btn_add.setToolTip(tr("versement.products_dialog.readonly_paid_notice"))
            elif avail <= 0 and phys_q <= 0:
                btn_add.setToolTip(tr("versement.products_dialog.out_of_stock_tip"))
            btn_add.setStyleSheet(
                "QPushButton#BtnBonCatalogAdd { background:#CCFBF1; color:#0F766E; border:1px solid #99F6E4; "
                "border-radius:5px; font-size:11.5px; font-weight:700; padding:0px 10px; margin:0px; "
                "min-height:28px; max-height:32px; }"
                "QPushButton#BtnBonCatalogAdd:hover:enabled { background:#0F766E; color:#FFFFFF; border-color:#0F766E; }"
                "QPushButton#BtnBonCatalogAdd:disabled { background:#F1F5F9; color:#94A3B8; border-color:#CBD5E1; }"
            )
            btn_add.clicked.connect(lambda _=False, prod=p: self._add_product_to_bon(prod))
            add_wrap = QWidget()
            add_wrap.setStyleSheet("background: transparent;")
            add_lay = QHBoxLayout(add_wrap)
            add_lay.setContentsMargins(6, 4, 6, 4)
            add_lay.setAlignment(Qt.AlignCenter)
            add_lay.addWidget(btn_add)
            self.cat_table.setCellWidget(row_idx, 4, add_wrap)

    def _on_catalog_double_click(self, index) -> None:
        if self._is_paid_readonly:
            return
        r = index.row()
        if 0 <= r < len(self._filtered_catalog):
            self._add_product_to_bon(self._filtered_catalog[r])

    def _add_product_to_bon(self, prod: Dict[str, Any]) -> None:
        if self._is_paid_readonly:
            return
        avail = int(
            prod.get("Available_Theoretical_Qty")
            if prod.get("Available_Theoretical_Qty") is not None
            else (prod.get("Physical_Stock_Qty") or 0)
        )
        phys_q = int(prod.get("Physical_Stock_Qty") or 0)
        if avail <= 0 and phys_q <= 0:
            return
        pid = int(prod.get("Product_ID") or 0)
        if pid <= 0:
            return
        for ln in self._bon_lines:
            if ln["product_id"] == pid:
                ln["quantity"] += 1
                self._rebuild_lines_table()
                return

        self._bon_lines.append(
            {
                "product_id": pid,
                "name": str(prod.get("Product_Name") or f"Produit #{pid}"),
                "brand": str(prod.get("Brand_Mark") or ""),
                "color": str(prod.get("Color_Finish") or ""),
                "barcode": str(prod.get("Barcode") or ""),
                "quantity": 1,
                "unit_price_ttc": self._resolve_product_price_ttc(prod),
            }
        )
        self._rebuild_lines_table()

    def _rebuild_lines_table(self) -> None:
        self.lines_table.setRowCount(0)
        bold = QFont("Segoe UI", 9, QFont.Bold)
        for idx, ln in enumerate(self._bon_lines):
            self.lines_table.insertRow(idx)

            it_name = QTableWidgetItem(ln["name"])
            it_name.setFont(bold)
            self.lines_table.setItem(idx, 0, it_name)

            sp_qty = QSpinBox()
            sp_qty.setButtonSymbols(QAbstractSpinBox.NoButtons)
            sp_qty.setAlignment(Qt.AlignCenter)
            sp_qty.setLayoutDirection(Qt.LeftToRight)
            sp_qty.setRange(1, 9999)
            sp_qty.setValue(int(ln["quantity"]))
            sp_qty.setFixedHeight(32)
            sp_qty.setEnabled(not self._is_paid_readonly)
            sp_qty.valueChanged.connect(lambda val, i=idx: self._on_line_qty_changed(i, val))
            qty_wrap = QWidget()
            qty_wrap.setStyleSheet("background: transparent;")
            ql = QHBoxLayout(qty_wrap)
            ql.setContentsMargins(4, 4, 4, 4)
            ql.addWidget(sp_qty)
            self.lines_table.setCellWidget(idx, 1, qty_wrap)

            sp_price = QDoubleSpinBox()
            sp_price.setButtonSymbols(QAbstractSpinBox.NoButtons)
            sp_price.setAlignment(Qt.AlignCenter)
            sp_price.setLayoutDirection(Qt.LeftToRight)
            sp_price.setRange(0.0, 99999999.0)
            sp_price.setDecimals(2)
            sp_price.setSingleStep(100.0)
            sp_price.setValue(float(ln["unit_price_ttc"]))
            sp_price.setFixedHeight(32)
            sp_price.setEnabled(not self._is_paid_readonly)
            sp_price.valueChanged.connect(lambda val, i=idx: self._on_line_price_changed(i, val))
            pr_wrap = QWidget()
            pr_wrap.setStyleSheet("background: transparent;")
            pl = QHBoxLayout(pr_wrap)
            pl.setContentsMargins(4, 4, 4, 4)
            pl.addWidget(sp_price)
            self.lines_table.setCellWidget(idx, 2, pr_wrap)

            line_tot = float(ln["quantity"]) * float(ln["unit_price_ttc"])
            it_tot = QTableWidgetItem(format_money_ltr(line_tot, currency="DA"))
            it_tot.setTextAlignment((Qt.AlignLeft if is_rtl() else Qt.AlignRight) | Qt.AlignVCenter)
            it_tot.setFont(bold)
            self.lines_table.setItem(idx, 3, it_tot)

            btn_del = QPushButton()
            btn_del.setObjectName("BtnBonLineDelete")
            btn_del.setFixedSize(30, 30)
            btn_del.setEnabled(not self._is_paid_readonly)
            btn_del.setIcon(get_duotone_icon("trash", 14))
            btn_del.setIconSize(QSize(14, 14))
            btn_del.setCursor(Qt.PointingHandCursor)
            btn_del.setToolTip(tr("versement.products_dialog.btn_remove_line_tip"))
            btn_del.setStyleSheet(
                "QPushButton#BtnBonLineDelete { background:#FEF2F2; border:1px solid #FECACA; "
                "border-radius:5px; padding:0px; margin:0px; "
                "min-width:28px; max-width:30px; min-height:28px; max-height:30px; }"
                "QPushButton#BtnBonLineDelete:hover { background:#FEE2E2; border-color:#EF4444; }"
            )
            btn_del.clicked.connect(lambda _=False, i=idx: self._remove_line(i))
            wrap = QWidget()
            wl = QHBoxLayout(wrap)
            wl.setContentsMargins(0, 0, 0, 0)
            wl.setAlignment(Qt.AlignCenter)
            wl.addWidget(btn_del)
            self.lines_table.setCellWidget(idx, 4, wrap)

        self._recalculate_totals()

    def _on_line_qty_changed(self, idx: int, val: int) -> None:
        if 0 <= idx < len(self._bon_lines):
            self._bon_lines[idx]["quantity"] = int(val)
            self._update_line_total_cell(idx)
            self._recalculate_totals()

    def _on_line_price_changed(self, idx: int, val: float) -> None:
        if 0 <= idx < len(self._bon_lines):
            self._bon_lines[idx]["unit_price_ttc"] = float(val)
            self._update_line_total_cell(idx)
            self._recalculate_totals()

    def _update_line_total_cell(self, idx: int) -> None:
        ln = self._bon_lines[idx]
        line_tot = float(ln["quantity"]) * float(ln["unit_price_ttc"])
        it = self.lines_table.item(idx, 3)
        if it:
            it.setText(format_money_ltr(line_tot, currency="DA"))

    def _remove_line(self, idx: int) -> None:
        if 0 <= idx < len(self._bon_lines):
            self._bon_lines.pop(idx)
            self._rebuild_lines_table()

    def _recalculate_totals(self) -> None:
        new_total = sum(float(ln["quantity"]) * float(ln["unit_price_ttc"]) for ln in self._bon_lines)
        new_rem = max(0.0, new_total - self._already_paid)
        new_surplus = max(0.0, self._already_paid - new_total)

        self.lbl_new_total.setText(tr("versement.products_dialog.lbl_new_total", amount=format_money_ltr(new_total)))
        if new_surplus > 0.01:
            self.lbl_new_rem.setText(tr("desks.caisse.unified.lbl_surplus_preview", amount=format_money_ltr(new_surplus)))
            self.lbl_new_rem.setStyleSheet("font-size: 12.5px; font-weight: 800; color: #15803D; padding: 3px 0px;")
        else:
            self.lbl_new_rem.setText(tr("versement.products_dialog.lbl_new_rem", amount=format_money_ltr(new_rem)))
            self.lbl_new_rem.setStyleSheet("font-size: 12.5px; font-weight: 700; color: #B45309; padding: 3px 0px;")

        err = ""
        if not self._bon_lines:
            err = tr("versement.products_dialog.err_empty_lines")

        self.lbl_validation_err.setText(err)
        self.lbl_validation_err.setVisible(bool(err))
        if self._is_paid_readonly:
            self.btn_save.setEnabled(False)
            self.btn_save.setToolTip(tr("versement.products_dialog.readonly_paid_notice"))
        else:
            self.btn_save.setEnabled(not bool(err))
            self.btn_save.setToolTip(err if err else tr("versement.products_dialog.save_tip"))

    def _save_changes(self) -> None:
        if not self._bon_lines:
            return
        if not self._bonds_mgr or not hasattr(self._bonds_mgr, "update_sales_order_draft"):
            QMessageBox.warning(
                self,
                tr("versement.products_dialog.msg_err_title"),
                tr("versement.products_dialog.msg_no_mgr"),
            )
            return

        client_id = int(self._order_full.get("Client_ID") or self.bon_data.get("Client_ID") or 1)
        bond_type = str(self._order_full.get("Bond_Type") or self.bon_data.get("Bond_Type") or "BON_C")
        deliv_addr = self._order_full.get("Delivery_Address") if self._order_full.get("Delivery_Address") is not None else self.bon_data.get("Delivery_Address")
        deliv_mode = self._order_full.get("Delivery_Mode") or self.bon_data.get("Delivery_Mode")
        deliv_payer = self._order_full.get("Delivery_Cost_Payer") or self.bon_data.get("Delivery_Cost_Payer")
        deliv_sched = self._order_full.get("Delivery_Schedule_Type") or self.bon_data.get("Delivery_Schedule_Type")
        deliv_req = self._order_full.get("Delivery_Requested_At") or self.bon_data.get("Delivery_Requested_At")
        deliv_notes = self._order_full.get("Delivery_Notes") or self.bon_data.get("Delivery_Notes")
        deliv_phone = self._order_full.get("Delivery_Phone") or self.bon_data.get("Delivery_Phone")
        uid = int(self.current_user.get("User_ID") or 1)

        items_payload = [
            {
                "product_id": int(ln["product_id"]),
                "quantity": int(ln["quantity"]),
                "unit_price_ttc": Decimal(str(ln["unit_price_ttc"])).quantize(Decimal("0.01")),
                "color": ln.get("color") or None,
            }
            for ln in self._bon_lines
        ]

        try:
            res = self._bonds_mgr.update_sales_order_draft(
                order_id=self.order_id,
                client_id=client_id,
                bond_type=bond_type,
                items=items_payload,
                delivery_address=deliv_addr,
                user_id=uid,
                delivery_mode=deliv_mode,
                delivery_cost_payer=deliv_payer,
                delivery_schedule_type=deliv_sched,
                delivery_requested_at=deliv_req,
                delivery_notes=deliv_notes,
                delivery_phone=deliv_phone,
            )
            surplus = float((res or {}).get("surplus") or 0.0)
            if surplus > 0.01 and hasattr(self._bonds_mgr, "record_bon_money_adjustment"):
                from .bon_money_choice_dialog import BonMoneyChoiceDialog

                choice_dlg = BonMoneyChoiceDialog(
                    order_number=self._ord_num,
                    amount=surplus,
                    context_mode="SURPLUS",
                    client_name=getattr(self, "_client_name", ""),
                    parent=self,
                )
                if choice_dlg.exec() == QDialog.Accepted and choice_dlg.chosen_action in ("REFUND_CAISSE", "CLIENT_AVOIR"):
                    self._bonds_mgr.record_bon_money_adjustment(
                        order_id=self.order_id,
                        user_id=uid,
                        action=choice_dlg.chosen_action,
                        amount=Decimal(str(surplus)).quantize(Decimal("0.01")),
                        payment_method=getattr(choice_dlg, "refund_method", "Cash") or "Cash",
                        reason=choice_dlg.reason_text or f"Surplus modif {self._ord_num}",
                    )
            self.has_changes = True
            self.accept()
        except Exception as err:
            QMessageBox.critical(self, tr("versement.products_dialog.msg_save_err_title"), str(err))
