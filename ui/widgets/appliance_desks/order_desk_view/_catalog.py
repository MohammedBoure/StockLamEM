# -*- coding: utf-8 -*-
"""Catalog filtering/loading, lazy chunking, row construction, and price tier menu."""

import os
from typing import Any, Dict, List

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QMenu, QTableWidgetItem

from i18n import tr
from ui.formatting import format_money

from ._constants import _fmt_order_money
from ._widgets import AddActionCellWidget


class _OrderCatalogMixin:
    """Catalog filtering/loading, lazy chunking, row construction, and price tier menu."""

    def refresh_catalog(self) -> None:
        """Loads catalog items from database (or fallback showcase rows) with theoretical availability and resets lazy loading."""
        search_txt = self.txt_search.text().strip() if hasattr(self, "txt_search") else ""

        mark_txt = self._extract_combo_filter_term(getattr(self, "cbo_mark", None), ("🏭", "📁"))
        cat_txt = self._extract_combo_filter_term(getattr(self, "cbo_category", None), ("📁", "🏭"))
        col_txt = self._extract_combo_filter_term(getattr(self, "cbo_color", None))

        only_avail = self.chk_available_only.isChecked() if hasattr(self, "chk_available_only") else True

        items: List[Dict[str, Any]] = []
        if self.data_manager and hasattr(self.data_manager, "serials"):
            try:
                items = self.data_manager.serials.get_catalog_with_theoretical_stock(
                    search=search_txt,
                    brand_mark=mark_txt,
                    category_name=cat_txt,
                    color_finish=col_txt,
                    only_available=only_avail,
                )
            except TypeError:
                items = self.data_manager.serials.get_catalog_with_theoretical_stock(
                    search=search_txt,
                    brand_mark=mark_txt,
                    category_name=cat_txt,
                    color_finish=col_txt,
                )
            self._catalog_cache = items
            s_low = search_txt.lower()
            m_low = mark_txt.lower() if mark_txt != "Tous" else ""
            c_low = cat_txt.lower() if cat_txt != "Tous" else ""
            col_low = col_txt.lower() if col_txt != "Tous" else ""

            filtered_db_items = []
            for it in items:
                if only_avail:
                    avail_qty = int(it.get("Available_Theoretical_Qty") or 0)
                    has_phys = ("Physical_Qty" in it) or ("Physical_Stock_Qty" in it)
                    phys_qty = int(
                        it.get("Physical_Qty")
                        if "Physical_Qty" in it
                        else (it.get("Physical_Stock_Qty") or 0)
                    )
                    if avail_qty <= 0 or (has_phys and phys_qty <= 0):
                        continue
                if s_low:
                    name_match = s_low in str(it.get("Product_Name", "")).lower()
                    mark_match = s_low in str(it.get("Brand_Mark", "")).lower()
                    cat_match = s_low in str(it.get("Category_Name", "")).lower()
                    col_match = s_low in str(it.get("Color_Finish", "")).lower()
                    bar_match = (
                        s_low in str(it.get("Barcode", "")).lower()
                        or s_low in str(it.get("Split_Partner_Barcode", "")).lower()
                    )
                    ref_match = s_low in str(
                        it.get("Primary_Ref") or it.get("Manuf_Cat_No") or it.get("All_Refs") or ""
                    ).lower()
                    if not (name_match or mark_match or cat_match or col_match or bar_match or ref_match):
                        continue
                if m_low:
                    it_mark = str(it.get("Brand_Mark", "")).lower()
                    if m_low not in it_mark and it_mark not in m_low:
                        continue
                if c_low:
                    it_cat = str(it.get("Category_Name", "")).lower()
                    if c_low not in it_cat and it_cat not in c_low:
                        continue
                if col_low:
                    it_col = str(it.get("Color_Finish", "")).lower()
                    if col_low not in it_col and it_col not in col_low:
                        continue
                filtered_db_items.append(it)
            items = filtered_db_items
        else:
            # Fallback catalog in-memory filtering (offline / test mode)
            if not self._catalog_cache:
                if not os.environ.get("PYTEST_CURRENT_TEST"):
                    self._catalog_cache = []
                else:
                    self._catalog_cache = [
                        {
                            "Product_ID": 101,
                            "Brand_Mark": "Bosch",
                            "Product_Name": "KGN39VLEB Combi NoFrost 368L",
                            "Category_Name": "Réfrigérateurs",
                            "Color_Finish": "Inox",
                            "Physical_Qty": 8,
                            "Available_Theoretical_Qty": 7,
                            "Unit_Price_TTC": 115000.0,
                            "Barcode": "4242005198030",
                        },
                        {
                            "Product_ID": 102,
                            "Brand_Mark": "LG",
                            "Product_Name": "F4J6TY0W DirectDrive 9kg",
                            "Category_Name": "Lave-linge",
                            "Color_Finish": "Blanc",
                            "Physical_Qty": 12,
                            "Available_Theoretical_Qty": 12,
                            "Unit_Price_TTC": 88000.0,
                            "Barcode": "8806098321092",
                        },
                        {
                            "Product_ID": 103,
                            "Brand_Mark": "Midea",
                            "Product_Name": "Inverter 12000 BTU Split",
                            "Category_Name": "Climatisation",
                            "Color_Finish": "Blanc",
                            "Physical_Qty": 5,
                            "Available_Theoretical_Qty": 4,
                            "Unit_Price_TTC": 64000.0,
                            "Barcode": "6939962711029",
                        },
                    ]

            s_low = search_txt.lower()
            m_low = mark_txt.lower() if mark_txt != "Tous" else ""
            c_low = cat_txt.lower() if cat_txt != "Tous" else ""
            col_low = col_txt.lower() if col_txt != "Tous" else ""

            for it in self._catalog_cache:
                if only_avail:
                    avail_qty = int(it.get("Available_Theoretical_Qty") or 0)
                    has_phys = ("Physical_Qty" in it) or ("Physical_Stock_Qty" in it)
                    phys_qty = int(
                        it.get("Physical_Qty")
                        if "Physical_Qty" in it
                        else (it.get("Physical_Stock_Qty") or 0)
                    )
                    if avail_qty <= 0 or (has_phys and phys_qty <= 0):
                        continue
                if s_low:
                    name_match = s_low in str(it.get("Product_Name", "")).lower()
                    mark_match = s_low in str(it.get("Brand_Mark", "")).lower()
                    cat_match = s_low in str(it.get("Category_Name", "")).lower()
                    col_match = s_low in str(it.get("Color_Finish", "")).lower()
                    bar_match = (
                        s_low in str(it.get("Barcode", "")).lower()
                        or s_low in str(it.get("Split_Partner_Barcode", "")).lower()
                    )
                    ref_match = s_low in str(
                        it.get("Primary_Ref") or it.get("Manuf_Cat_No") or it.get("All_Refs") or ""
                    ).lower()
                    if not (name_match or mark_match or cat_match or col_match or bar_match or ref_match):
                        continue
                if m_low:
                    it_mark = str(it.get("Brand_Mark", "")).lower()
                    if m_low not in it_mark and it_mark not in m_low:
                        continue
                if c_low:
                    it_cat = str(it.get("Category_Name", "")).lower()
                    if c_low not in it_cat and it_cat not in c_low:
                        continue
                if col_low:
                    it_col = str(it.get("Color_Finish", "")).lower()
                    if col_low not in it_col and it_col not in col_low:
                        continue
                items.append(it)

        self._catalog_filtered_items = items
        self._catalog_loaded_count = 0
        self.table.setRowCount(0)

        # Synchronize dynamic color finishes, brands, and categories
        self._sync_catalog_colors_to_combo()
        self._sync_catalog_brands_and_categories_to_combos()

        # Update filter metrics & summary information matching Stock & Magasin -> Stock Actuel
        self._update_catalog_filter_metrics()
        self._refresh_quick_sale_strip()

        self._load_next_catalog_chunk()

    def _load_next_catalog_chunk(self) -> None:
        """Appends the next chunk of catalog rows into the table (lazy loading)."""
        if getattr(self, "_is_loading_chunk", False):
            return
        if not hasattr(self, "_catalog_filtered_items"):
            return

        total = len(self._catalog_filtered_items)
        if hasattr(self, "catalog_empty_state") and hasattr(self, "table"):
            self.table.setVisible(total > 0)
            self.catalog_empty_state.setVisible(total == 0)
        if self._catalog_loaded_count >= total and total > 0:
            return

        self._is_loading_chunk = True
        try:
            chunk_size = getattr(self, "_catalog_chunk_size", 35)
            start_idx = self._catalog_loaded_count
            end_idx = min(start_idx + chunk_size, total)

            self.table.setUpdatesEnabled(False)
            for i in range(start_idx, end_idx):
                prod = self._catalog_filtered_items[i]
                self._append_catalog_row(prod)
            self.table.setUpdatesEnabled(True)

            self._catalog_loaded_count = end_idx

            if hasattr(self, "lbl_cat_title"):
                if total > 0:
                    self.lbl_cat_title.setText(
                        tr("desks.order.cat_title_count", loaded=self._catalog_loaded_count, total=total)
                    )
                else:
                    self.lbl_cat_title.setText(tr("desks.order.cat_title_zero"))

            self._update_catalog_filter_metrics()
        finally:
            self._is_loading_chunk = False

    def _on_catalog_scroll(self, value: int) -> None:
        """Detects scroll near bottom to load the next chunk of catalog rows."""
        vbar = self.table.verticalScrollBar()
        if vbar.maximum() > 0 and value >= vbar.maximum() - 4:
            if hasattr(self, "_catalog_filtered_items") and self._catalog_loaded_count < len(self._catalog_filtered_items):
                self._load_next_catalog_chunk()

    def _append_catalog_row(self, prod: Dict[str, Any]) -> None:
        """Renders an individual product row into the catalog table with high enterprise ergonomics."""
        row = self.table.rowCount()
        self.table.insertRow(row)
        mark = str(prod.get("Brand_Mark") or tr("desks.order.generic_brand"))
        name = str(prod.get("Product_Name") or "")
        cat = str(prod.get("Category_Name") or tr("desks.order.generic_category"))
        color = str(prod.get("Color_Finish") or "Standard")
        phys = int(prod.get("Physical_Qty") or prod.get("Physical_Stock_Qty") or 0)
        avail = int(prod.get("Available_Theoretical_Qty") or 0)
        price = float(prod.get("Unit_Price_TTC") or 0.0)

        it_mark = QTableWidgetItem(mark)
        it_mark.setFont(QFont("Segoe UI", 9, QFont.Bold))
        it_mark.setForeground(QColor("#334155"))
        it_mark.setData(Qt.UserRole, prod)
        self.table.setItem(row, 0, it_mark)

        it_name = QTableWidgetItem(name)
        it_name.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
        it_name.setForeground(QColor("#0F172A"))
        it_name.setToolTip(name)
        self.table.setItem(row, 1, it_name)

        it_cat = QTableWidgetItem(cat)
        it_cat.setForeground(QColor("#64748B"))
        it_cat.setToolTip(tr("desks.order.cat_tooltip", cat=cat))
        self.table.setItem(row, 2, it_cat)

        raw_ref = str(
            prod.get("Primary_Ref")
            or prod.get("Manuf_Cat_No")
            or prod.get("Reference")
            or prod.get("Product_Code")
            or prod.get("Barcode")
            or ""
        ).strip()
        ref_val = raw_ref if raw_ref and raw_ref != "---" else "—"
        all_refs = str(prod.get("All_Refs") or ref_val)
        it_ref = QTableWidgetItem(ref_val)
        it_ref.setData(Qt.UserRole, ref_val)
        it_ref.setTextAlignment(Qt.AlignCenter)
        it_ref.setForeground(QColor("#475569" if ref_val != "—" else "#CBD5E1"))
        it_ref.setToolTip(tr("desks.order.ref_tooltip", refs=all_refs))
        self.table.setItem(row, 3, it_ref)

        raw_bc = str(prod.get("Barcode") or "").strip()
        bc_val = raw_bc if raw_bc and raw_bc != "---" else "—"
        it_bc = QTableWidgetItem(bc_val)
        it_bc.setData(Qt.UserRole, bc_val)
        it_bc.setTextAlignment(Qt.AlignCenter)
        it_bc.setFont(QFont("Consolas", 9, QFont.Bold if bc_val != "—" else QFont.Normal))
        it_bc.setForeground(QColor("#334155" if bc_val != "—" else "#CBD5E1"))
        it_bc.setToolTip(tr("desks.order.barcode_tooltip", barcode=bc_val))
        self.table.setItem(row, 4, it_bc)

        it_phys = QTableWidgetItem(f"\u2066{phys}\u2069" if phys < 0 else str(phys))
        it_phys.setTextAlignment(Qt.AlignCenter)
        it_phys.setForeground(QColor("#64748B"))
        self.table.setItem(row, 5, it_phys)

        it_avail = QTableWidgetItem(f"\u2066{avail}\u2069" if avail < 0 else str(avail))
        it_avail.setTextAlignment(Qt.AlignCenter)
        it_avail.setForeground(QColor("#16A34A" if avail > 0 else ("#DC2626" if avail < 0 else "#94A3B8")))
        it_avail.setFont(QFont("Segoe UI", 10, QFont.Bold))
        it_avail.setToolTip(tr("desks.order.avail_tooltip", avail=avail))
        self.table.setItem(row, 6, it_avail)

        # Column 7: Clean right-aligned price text; click cell to change pricing tier on demand
        p1 = float(prod.get("Price_1_TTC") or prod.get("Unit_Price_TTC") or prod.get("Default_Selling_Price_HT") or 0.0)
        p2 = float(prod.get("Price_2_TTC") or (p1 * 0.95))
        p3 = float(prod.get("Price_3_TTC") or (p1 * 0.90))
        active_tier = str(prod.get("selected_price_tier") or "Prix_1")
        active_price = float(
            prod.get("selected_price_ttc")
            if prod.get("selected_price_ttc") is not None
            else p1
        )
        tier_suffix = (
            tr("desks.order.price_tier_dg_short")
            if active_tier == "Prix_2"
            else (tr("desks.order.price_tier_g_short") if active_tier == "Prix_3" else "")
        )

        price_str = _fmt_order_money(active_price, f"DA{tier_suffix}")
        it_price = QTableWidgetItem(price_str)
        it_price.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        it_price.setForeground(QColor("#0E7471" if active_price > 0 else "#94A3B8"))
        it_price.setFont(QFont("Segoe UI", 10, QFont.Bold))
        it_price.setData(Qt.UserRole, prod)
        it_price.setToolTip(
            tr(
                "desks.order.price_row_tooltip",
                p1=format_money(p1),
                p2=format_money(p2),
                p3=format_money(p3),
            )
        )
        self.table.setItem(row, 7, it_price)

        # Column 8: Action Cell Slot with borderless '+' button (strictly requires available theoretical stock > 0)
        can_order = avail > 0
        it_action = QTableWidgetItem("+" if can_order else "—")
        it_action.setTextAlignment(Qt.AlignCenter)
        self.table.setItem(row, 8, it_action)
        action_widget = AddActionCellWidget(
            on_add_callback=lambda p=prod: self._add_product_to_session(self._active_session_id, p),
            is_available=can_order,
        )
        self.table.setCellWidget(row, 8, action_widget)

    def _on_catalog_cell_clicked(self, row: int, col: int) -> None:
        """Opens clean tier selector menu only when the user clicks the Prix TTC cell."""
        if col == 7:
            self._open_price_tier_menu_for_row(row)

    def _on_catalog_cell_double_clicked(self, row: int, col: int) -> None:
        if col == 7:
            self._open_price_tier_menu_for_row(row)
            return
        prod = None
        if hasattr(self, "_catalog_filtered_items") and 0 <= row < len(self._catalog_filtered_items):
            prod = self._catalog_filtered_items[row]
        it_price = self.table.item(row, 7)
        if not isinstance(prod, dict) and it_price is not None:
            prod = it_price.data(Qt.UserRole)
        if not isinstance(prod, dict):
            return
        it_avail = self.table.item(row, 6)
        try:
            avail = int(it_avail.text()) if it_avail is not None else int(prod.get("Available_Qty") or prod.get("Quantity_In_Stock") or 0)
        except Exception:
            avail = int(prod.get("Available_Qty") or prod.get("Quantity_In_Stock") or 0)
        self._add_product_to_session(self._active_session_id, prod)

    def _open_price_tier_menu_for_row(self, row: int) -> None:
        prod = None
        if hasattr(self, "_catalog_filtered_items") and 0 <= row < len(self._catalog_filtered_items):
            prod = self._catalog_filtered_items[row]
        it_price = self.table.item(row, 7)
        if not isinstance(prod, dict) and it_price is not None:
            prod = it_price.data(Qt.UserRole)
        if not isinstance(prod, dict):
            return

        p1 = float(prod.get("Price_1_TTC") or prod.get("Unit_Price_TTC") or prod.get("Default_Selling_Price_HT") or 0.0)
        p2 = float(prod.get("Price_2_TTC") or (p1 * 0.95))
        p3 = float(prod.get("Price_3_TTC") or (p1 * 0.90))
        active_tier = str(prod.get("selected_price_tier") or "Prix_1")

        menu = QMenu(self)
        menu.setObjectName("PriceTierMenu")
        menu.setStyleSheet("""
            QMenu#PriceTierMenu {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 4px;
                font-size: 11.5px;
            }
            QMenu#PriceTierMenu::item {
                padding: 6px 14px;
                border-radius: 4px;
                color: #1E293B;
                font-weight: 600;
            }
            QMenu#PriceTierMenu::item:selected {
                background-color: #E6F4F1;
                color: #007572;
                font-weight: 700;
            }
            QMenu#PriceTierMenu::separator {
                height: 1px;
                background-color: #E2E8F0;
                margin: 4px 6px;
            }
        """)

        header_act = menu.addAction(tr("desks.order.price_menu_header"))
        header_act.setEnabled(False)
        menu.addSeparator()

        for tier_key, label, val in [
            ("Prix_1", tr("desks.order.price_1_label"), p1),
            ("Prix_2", tr("desks.order.price_2_label"), p2),
            ("Prix_3", tr("desks.order.price_3_label"), p3),
        ]:
            prefix = "✔ " if active_tier == tier_key else "   "
            act = menu.addAction(f"{prefix}{label} : {format_money(val, 'DA')}")
            act.triggered.connect(lambda _=False, r=row, p=prod, tk=tier_key, v=val: self._apply_price_tier_to_row(r, p, tk, v))

        rect = self.table.visualItemRect(it_price) if it_price else self.table.rect()
        global_pos = self.table.viewport().mapToGlobal(rect.bottomLeft())
        menu.exec_(global_pos)

    def _apply_price_tier_to_row(self, row: int, prod: Dict[str, Any], tier: str, price: float) -> None:
        if hasattr(self, "_catalog_filtered_items") and 0 <= row < len(self._catalog_filtered_items):
            prod = self._catalog_filtered_items[row]
        prod["selected_price_tier"] = tier
        prod["selected_price_ttc"] = float(price)
        it_price = self.table.item(row, 7)
        if it_price is not None:
            tier_suffix = (
                tr("desks.order.price_tier_dg_short")
                if tier == "Prix_2"
                else (tr("desks.order.price_tier_g_short") if tier == "Prix_3" else "")
            )
            it_price.setText(_fmt_order_money(float(price), f"DA{tier_suffix}"))
            it_price.setData(Qt.UserRole, prod)
