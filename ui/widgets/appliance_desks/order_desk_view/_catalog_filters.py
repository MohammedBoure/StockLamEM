# -*- coding: utf-8 -*-
"""Catalog top filter bar, dynamic brand/category/color combos, and filter helpers."""

from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QWidget,
)

from i18n import tr
from ui.async_loader import is_sync_test_mode, run_async
from ui.icons import get_duotone_icon

from ._constants import get_color_hex, logger, qta
from ._widgets import ColorFilterBadge


class _OrderCatalogFiltersMixin:
    """Catalog top filter bar, dynamic brand/category/color combos, and filter helpers."""

    def _create_top_filter_bar(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("OrderTopFilterBar")
        panel.setFixedHeight(52)
        panel.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        panel.setStyleSheet("""
            QFrame#OrderTopFilterBar {
                background-color: #FFFFFF;
                border: none;
                border-bottom: 1px solid #E2E8F0;
                border-top-left-radius: 10px;
                border-top-right-radius: 10px;
            }
            QFrame#OrderTopFilterBar QLabel {
                border: none;
                background: transparent;
                font-size: 11.5px;
                color: #475569;
            }
            QFrame#OrderTopFilterBar QComboBox {
                background-color: #F8FAFC;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 2px 8px;
                min-height: 32px;
                height: 32px;
                font-size: 11.5px;
                font-weight: 600;
                color: #1E293B;
            }
            QFrame#OrderTopFilterBar QComboBox:hover {
                border-color: #0E7471;
                background-color: #FFFFFF;
            }
            QFrame#OrderTopFilterBar QComboBox:focus {
                border: 1.5px solid #0E7471;
                background-color: #FFFFFF;
            }
            QFrame#OrderTopFilterBar QComboBox::drop-down {
                border: none;
                width: 18px;
            }
            QFrame#OrderTopFilterBar QComboBox QAbstractItemView {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                selection-background-color: #E6F4F1;
                selection-color: #0E7471;
                padding: 4px;
                font-size: 12px;
                color: #1E293B;
            }
            QFrame#OrderTopFilterBar QLineEdit {
                background-color: #F8FAFC;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 2px 10px;
                min-height: 32px;
                height: 32px;
                font-size: 12px;
                color: #0F172A;
            }
            QFrame#OrderTopFilterBar QLineEdit:hover {
                border-color: #94A3B8;
                background-color: #FFFFFF;
            }
            QFrame#OrderTopFilterBar QLineEdit:focus {
                border: 1.5px solid #0E7471;
                background-color: #FFFFFF;
            }
        """)
        layout = QHBoxLayout(panel)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        # Hidden filter_icon & filter_badge kept for compatibility
        self.lbl_filter_icon = QLabel()
        self.lbl_filter_icon.setVisible(False)
        self.filter_badge = QFrame()
        self.filter_badge.setVisible(False)

        # 1. Search Bar FIRST with generous expanding space (no truncated placeholder!)
        self.txt_search = QLineEdit()
        self.txt_search.setFixedHeight(36)
        self.txt_search.setMinimumWidth(140)
        self.txt_search.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.txt_search.setPlaceholderText(tr("desks.order.search_placeholder"))
        self.txt_search.setClearButtonEnabled(True)
        self.txt_search.addAction(get_duotone_icon("search", 14), QLineEdit.LeadingPosition)
        self._catalog_search_timer = QTimer(self)
        self._catalog_search_timer.setSingleShot(True)
        self._catalog_search_timer.setInterval(150)
        self._catalog_search_timer.timeout.connect(self.refresh_catalog)
        self.txt_search.textChanged.connect(self._on_catalog_search_text_changed)
        self.txt_search.returnPressed.connect(self._on_search_return_pressed)
        layout.addWidget(self.txt_search, 3)

        def make_filter_lbl(txt: str) -> QWidget:
            lbl = QLabel(txt)
            lbl.setStyleSheet("font-size: 11px; font-weight: 700; color: #64748B; background: transparent; border: none;")
            return lbl

        def _pair_widget(lbl: QWidget, ctrl: QWidget) -> QWidget:
            w = QWidget()
            w.setStyleSheet("background: transparent;")
            hl = QHBoxLayout(w)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(3)
            hl.addWidget(lbl)
            hl.addWidget(ctrl)
            return w

        # 2. Marque Filter (compact capped width — populated asynchronously after shell render)
        self.lbl_mark_filter = make_filter_lbl(tr("desks.order.lbl_mark"))
        self.cbo_mark = QComboBox()
        self.cbo_mark.setFixedHeight(36)
        self.cbo_mark.setMinimumWidth(76)
        self.cbo_mark.setMaximumWidth(104)
        self.cbo_mark.addItem(tr("desks.order.filter_all"), None)
        self.cbo_mark.currentIndexChanged.connect(self.refresh_catalog)
        layout.addWidget(_pair_widget(self.lbl_mark_filter, self.cbo_mark))

        # 3. Catégorie Filter (compact capped width — populated asynchronously after shell render)
        self.lbl_category_filter = make_filter_lbl(tr("desks.order.lbl_category"))
        self.cbo_category = QComboBox()
        self.cbo_category.setFixedHeight(36)
        self.cbo_category.setMinimumWidth(82)
        self.cbo_category.setMaximumWidth(112)
        self.cbo_category.addItem(tr("desks.order.filter_all"), None)
        self.cbo_category.currentIndexChanged.connect(self.refresh_catalog)
        layout.addWidget(_pair_widget(self.lbl_category_filter, self.cbo_category))

        # 4. Couleur Filter (masqué — conservé en mémoire pour compatibilité)
        self.lbl_color_filter = make_filter_lbl(tr("desks.order.lbl_color"))
        self.cbo_color = QComboBox()
        self.cbo_color.setFixedHeight(34)
        self.cbo_color.setFixedWidth(92)
        self.cbo_color.setIconSize(QSize(13, 13))
        self._load_colors_into_combo()
        self.cbo_color.currentIndexChanged.connect(self._on_color_filter_changed)
        self._color_filter_pair = _pair_widget(self.lbl_color_filter, self.cbo_color)
        self._color_filter_pair.setVisible(False)
        layout.addWidget(self._color_filter_pair)

        # Hidden color_preview_badge kept for backend and test compatibility
        self.color_preview_badge = ColorFilterBadge()
        self.color_preview_badge.setVisible(False)
        self.color_preview_badge.clicked.connect(self._on_color_badge_clicked)
        self._update_color_filter_swatch()

        # Hidden available_only checkbox kept for compatibility
        self.chk_available_only = QCheckBox(tr("desks.order.chk_in_stock"))
        self.chk_available_only.setObjectName("ChkAvailableOnly")
        self.chk_available_only.setChecked(True)
        self.chk_available_only.setVisible(False)
        self.chk_available_only.toggled.connect(self._on_available_only_toggled)
        self.btn_available_only = self.chk_available_only
        layout.addWidget(self.chk_available_only)

        # Hidden lbl_catalog_count_badge kept for test compatibility
        self.lbl_catalog_count_badge = QLabel(tr("desks.order.badge_zero"))
        self.lbl_catalog_count_badge.setVisible(False)

        # 5. Compact Reset & Refresh icon buttons
        btn_reset = QPushButton("")
        btn_reset.setObjectName("BtnResetFilter")
        btn_reset.setIcon(get_duotone_icon("return_arrow", 14))
        btn_reset.setIconSize(QSize(13, 13))
        btn_reset.setCursor(Qt.PointingHandCursor)
        btn_reset.setFixedSize(40, 40)
        btn_reset.setStyleSheet("""
            QPushButton#BtnResetFilter {
                background-color: #FFFFFF;
                color: #475569;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0px;
            }
            QPushButton#BtnResetFilter:hover {
                background-color: #F1F5F9;
                border-color: #94A3B8;
            }
            QPushButton#BtnResetFilter:pressed { background-color: #E2E8F0; }
        """)
        btn_reset.setToolTip(tr("desks.order.btn_reset_tooltip"))
        btn_reset.clicked.connect(self._reset_filters)
        self.btn_reset = btn_reset
        layout.addWidget(btn_reset)

        btn_refresh = QPushButton("")
        btn_refresh.setObjectName("BtnRefreshCatalog")
        btn_refresh.setIcon(get_duotone_icon("refresh", 14))
        btn_refresh.setIconSize(QSize(13, 13))
        btn_refresh.setCursor(Qt.PointingHandCursor)
        btn_refresh.setFixedSize(34, 34)
        btn_refresh.setStyleSheet("""
            QPushButton#BtnRefreshCatalog {
                background-color: #FFFFFF;
                color: #475569;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0px;
            }
            QPushButton#BtnRefreshCatalog:hover {
                background-color: #F1F5F9;
                border-color: #94A3B8;
            }
            QPushButton#BtnRefreshCatalog:pressed { background-color: #E2E8F0; }
        """)
        btn_refresh.setToolTip(tr("desks.order.btn_refresh_tooltip"))
        btn_refresh.clicked.connect(self.refresh_catalog)
        self.btn_refresh = btn_refresh
        btn_refresh.setVisible(False)  # Avoid duplicate refresh CTA alongside tab-corner refresh
        layout.addWidget(btn_refresh)

        return panel

    def _adjust_combo_view_width(self, combo: QComboBox) -> None:
        """Expands dropdown popup width to comfortably fit the longest item without truncation."""
        if not combo:
            return
        width = combo.width()
        fm = combo.fontMetrics()
        for i in range(combo.count()):
            text_width = fm.horizontalAdvance(combo.itemText(i)) + 35
            if text_width > width:
                width = text_width
        if combo.view():
            combo.view().setMinimumWidth(max(width, combo.minimumWidth()))

    def _on_catalog_search_text_changed(self, _text: str = "") -> None:
        if is_sync_test_mode():
            self.refresh_catalog()
        elif hasattr(self, "_catalog_search_timer"):
            self._catalog_search_timer.start()
        else:
            self.refresh_catalog()

    def _fetch_manufacturers_raw(self) -> List[Dict[str, Any]]:
        """Pure-Python DB read of manufacturers (safe to run on a background thread)."""
        dm = getattr(self, "data_manager", None)
        if dm and hasattr(dm, "manufacturers"):
            try:
                return list(dm.manufacturers.get_all_manufacturers() or [])
            except Exception as e:
                logger.debug(f"Could not load manufacturers from manager: {e}")
        return []

    def _apply_manufacturers_to_combo(self, raw_rows: List[Dict[str, Any]]) -> None:
        """Populates cbo_mark on the main UI thread from fetched rows + catalog cache."""
        if not hasattr(self, "cbo_mark") or not self.cbo_mark:
            return
        curr_text = self.cbo_mark.currentText()
        self.cbo_mark.blockSignals(True)
        self.cbo_mark.clear()
        self.cbo_mark.addItem(tr("desks.order.filter_all"), None)

        marques = set()
        for m in raw_rows or []:
            m_name = (m.get("Manuf_Name") or "").strip() if isinstance(m, dict) else ""
            if m_name:
                marques.add(m_name)

        if hasattr(self, "_catalog_cache") and self._catalog_cache:
            skip_marks = {"générique", "generique", "tous", "all", "الكل", tr("desks.order.filter_all").strip().lower()}
            for item in self._catalog_cache:
                m_name = (item.get("Brand_Mark") or "").strip()
                if m_name and m_name.lower() not in skip_marks:
                    marques.add(m_name)

        if not marques:
            marques.update(["Bosch", "Samsung", "LG", "Brandt", "Condor", "Cristor", "Midea", "Moulinex"])

        for m_name in sorted(list(marques), key=lambda s: s.lower()):
            self.cbo_mark.addItem(m_name, m_name)

        idx = self.cbo_mark.findText(curr_text)
        if idx >= 0:
            self.cbo_mark.setCurrentIndex(idx)
        else:
            self.cbo_mark.setCurrentIndex(0)

        self._adjust_combo_view_width(self.cbo_mark)
        self.cbo_mark.blockSignals(False)

    def populate_manufacturers(self) -> None:
        """Populates the Marque combobox asynchronously from database manufacturers and catalog items."""
        if not hasattr(self, "cbo_mark") or not self.cbo_mark:
            return
        run_async(
            self,
            "order_manufacturers",
            self._fetch_manufacturers_raw,
            self._apply_manufacturers_to_combo,
        )

    def _fetch_families_raw(self) -> List[Dict[str, Any]]:
        """Pure-Python DB read of product families (safe to run on a background thread)."""
        dm = getattr(self, "data_manager", None)
        if dm and hasattr(dm, "families"):
            try:
                return list(dm.families.get_all_families() or [])
            except Exception as e:
                logger.debug(f"Could not load families from manager: {e}")
        return []

    def _apply_families_to_combo(self, raw_rows: List[Dict[str, Any]]) -> None:
        """Populates cbo_category on the main UI thread from fetched rows + catalog cache."""
        if not hasattr(self, "cbo_category") or not self.cbo_category:
            return
        curr_text = self.cbo_category.currentText()
        self.cbo_category.blockSignals(True)
        self.cbo_category.clear()
        self.cbo_category.addItem(tr("desks.order.filter_all"), None)

        families = set()
        for f in raw_rows or []:
            f_name = (f.get("Family_Name") or "").strip() if isinstance(f, dict) else ""
            if f_name:
                families.add(f_name)

        if hasattr(self, "_catalog_cache") and self._catalog_cache:
            skip_cats = {"électroménager", "electromenager", "tous", "all", "الكل", tr("desks.order.filter_all").strip().lower()}
            for item in self._catalog_cache:
                c_name = (item.get("Category_Name") or "").strip()
                if c_name and c_name.lower() not in skip_cats:
                    families.add(c_name)

        if not families:
            families.update([
                "Gros Électroménager",
                "Petit Électroménager",
                "Réfrigérateurs",
                "Lave-linge",
                "Climatisation",
                "Téléviseurs & Multimédia",
                "Cuisson & Fours",
            ])

        for f_name in sorted(list(families), key=lambda s: s.lower()):
            self.cbo_category.addItem(f_name, f_name)

        idx = self.cbo_category.findText(curr_text)
        if idx >= 0:
            self.cbo_category.setCurrentIndex(idx)
        else:
            self.cbo_category.setCurrentIndex(0)

        self._adjust_combo_view_width(self.cbo_category)
        self.cbo_category.blockSignals(False)

    def populate_families(self) -> None:
        """Populates the Catégorie / Famille combobox asynchronously from database families and catalog items."""
        if not hasattr(self, "cbo_category") or not self.cbo_category:
            return
        run_async(
            self,
            "order_families",
            self._fetch_families_raw,
            self._apply_families_to_combo,
        )

    def _sync_catalog_brands_and_categories_to_combos(self) -> None:
        """
        Ensures any distinct manufacturers or categories in the loaded catalog cache
        are present in cbo_mark and cbo_category without resetting the active selection.
        """
        if not hasattr(self, "_catalog_cache") or not self._catalog_cache:
            return

        # 1. Sync Brands
        skip_sync_marks = {"générique", "generique", "tous", "all", "الكل", tr("desks.order.filter_all").strip().lower()}
        if hasattr(self, "cbo_mark") and self.cbo_mark:
            existing_marks = {self.cbo_mark.itemText(i).strip().lower() for i in range(self.cbo_mark.count())}
            self.cbo_mark.blockSignals(True)
            for it in self._catalog_cache:
                m = str(it.get("Brand_Mark") or "").strip()
                if m and m.lower() not in existing_marks and m.lower() not in skip_sync_marks:
                    existing_marks.add(m.lower())
                    self.cbo_mark.addItem(m, m)
            self._adjust_combo_view_width(self.cbo_mark)
            self.cbo_mark.blockSignals(False)

        # 2. Sync Categories
        skip_sync_cats = {"électroménager", "electromenager", "tous", "all", "الكل", tr("desks.order.filter_all").strip().lower()}
        if hasattr(self, "cbo_category") and self.cbo_category:
            existing_cats = {self.cbo_category.itemText(i).strip().lower() for i in range(self.cbo_category.count())}
            self.cbo_category.blockSignals(True)
            for it in self._catalog_cache:
                c = str(it.get("Category_Name") or "").strip()
                if c and c.lower() not in existing_cats and c.lower() not in skip_sync_cats:
                    existing_cats.add(c.lower())
                    self.cbo_category.addItem(c, c)
            self._adjust_combo_view_width(self.cbo_category)
            self.cbo_category.blockSignals(False)

    def _load_colors_into_combo(self) -> None:
        """Loads available product colors with real visual swatches into the filter combobox."""
        if not hasattr(self, "cbo_color") or not self.cbo_color:
            return

        current_selected = ""
        c_data = self.cbo_color.currentData()
        if isinstance(c_data, dict):
            current_selected = c_data.get("Color_Name", "")
        elif isinstance(c_data, str):
            current_selected = c_data
        if not current_selected:
            current_selected = self.cbo_color.currentText()

        self.cbo_color.blockSignals(True)
        self.cbo_color.clear()

        # 1. "Tous" option (clean, without redundant palette icon)
        self.cbo_color.addItem(tr("desks.order.filter_all"), {"Color_Name": "Tous", "Color_Code": ""})

        # 2. Default appliance color finishes
        colors_list: List[Dict[str, Any]] = [
            {"Color_Name": "Inox", "Color_Code": "#8A9EA7", "Description": "Finition acier inoxydable brossé"},
            {"Color_Name": "Blanc", "Color_Code": "#FFFFFF", "Description": "Finition émail blanc standard"},
            {"Color_Name": "Noir", "Color_Code": "#1E293B", "Description": "Finition noir mat / laqué"},
            {"Color_Name": "Silver", "Color_Code": "#CBD5E1", "Description": "Finition gris argent métallisé"},
            {"Color_Name": "Gris Anthracite", "Color_Code": "#475569", "Description": "Finition gris foncé contemporain"},
            {"Color_Name": "Beige", "Color_Code": "#F5F5DC", "Description": "Finition crème / ivoire"},
            {"Color_Name": "Rouge", "Color_Code": "#DC2626", "Description": "Finition rouge brillant"},
            {"Color_Name": "Marron", "Color_Code": "#78350F", "Description": "Finition brun / aspect bois"},
        ]

        seen_names = {"tous"}
        for c in colors_list:
            name = str(c.get("Color_Name") or "").strip()
            if name:
                seen_names.add(name.lower())

        # Also merge colors from catalog cache if available
        if hasattr(self, "_catalog_cache") and self._catalog_cache:
            for item in self._catalog_cache:
                c_fin = str(item.get("Color_Finish") or "").strip()
                if c_fin and c_fin.lower() not in seen_names and c_fin.lower() != "standard":
                    seen_names.add(c_fin.lower())
                    colors_list.append({
                        "Color_Name": c_fin,
                        "Color_Code": get_color_hex(c_fin),
                        "Description": tr("desks.order.color_finish_desc", name=c_fin),
                    })

        # 3. Add each color with high-res circular swatch icon
        select_index = 0
        for idx, c in enumerate(colors_list, start=1):
            name = str(c.get("Color_Name") or "").strip()
            code = str(c.get("Color_Code") or get_color_hex(name)).strip()
            if not name:
                continue

            pixmap = QPixmap(14, 14)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setBrush(QBrush(QColor(code)))
            border_qcol = QColor("#94A3B8" if code.upper() in ("#FFFFFF", "#FDFBF7", "#F5F5DC") else "rgba(0,0,0,0.3)")
            painter.setPen(QPen(border_qcol, 1.2))
            painter.drawEllipse(1, 1, 12, 12)
            painter.end()

            self.cbo_color.addItem(QIcon(pixmap), name, {"Color_Name": name, "Color_Code": code})

            if current_selected and name.lower() == current_selected.lower():
                select_index = idx

        self.cbo_color.setCurrentIndex(select_index)
        self.cbo_color.blockSignals(False)

        # Update the live swatch badge
        self._update_color_filter_swatch()

    def _sync_catalog_colors_to_combo(self) -> None:
        """Ensures any distinct color finishes present in loaded catalog items exist in the combobox."""
        if not hasattr(self, "cbo_color") or not self.cbo_color:
            return
        if not hasattr(self, "_catalog_cache") or not self._catalog_cache:
            return

        existing_names = set()
        for i in range(self.cbo_color.count()):
            d = self.cbo_color.itemData(i)
            c_name = d.get("Color_Name") if isinstance(d, dict) else self.cbo_color.itemText(i)
            if c_name:
                existing_names.add(str(c_name).strip().lower())

        added_any = False
        for item in self._catalog_cache:
            c_fin = str(item.get("Color_Finish") or "").strip()
            if c_fin and c_fin.lower() not in existing_names and c_fin.lower() != "standard":
                existing_names.add(c_fin.lower())
                code = get_color_hex(c_fin)

                pixmap = QPixmap(14, 14)
                pixmap.fill(Qt.transparent)
                painter = QPainter(pixmap)
                painter.setRenderHint(QPainter.Antialiasing)
                painter.setBrush(QBrush(QColor(code)))
                border_qcol = QColor("#94A3B8" if code.upper() in ("#FFFFFF", "#FDFBF7", "#F5F5DC") else "rgba(0,0,0,0.3)")
                painter.setPen(QPen(border_qcol, 1.2))
                painter.drawEllipse(1, 1, 12, 12)
                painter.end()

                self.cbo_color.blockSignals(True)
                self.cbo_color.addItem(QIcon(pixmap), c_fin, {"Color_Name": c_fin, "Color_Code": code})
                self.cbo_color.blockSignals(False)
                added_any = True

    def _on_color_filter_changed(self) -> None:
        self._update_color_filter_swatch()
        self.refresh_catalog()

    def _update_color_filter_swatch(self) -> None:
        """Updates the live color badge widget next to the color combobox."""
        if not hasattr(self, "color_preview_badge") or not self.color_preview_badge:
            return

        name = "Tous"
        code = ""
        if hasattr(self, "cbo_color") and self.cbo_color:
            c_data = self.cbo_color.currentData()
            if isinstance(c_data, dict):
                name = c_data.get("Color_Name") or "Tous"
                code = c_data.get("Color_Code") or ""
            elif isinstance(c_data, str) and c_data:
                name = c_data
                code = get_color_hex(name)
            else:
                name = self.cbo_color.currentText() or "Tous"
                code = get_color_hex(name)

        self.color_preview_badge.update_color(name, code)

    def _on_color_badge_clicked(self) -> None:
        if hasattr(self, "cbo_color") and self.cbo_color:
            if self.cbo_color.currentIndex() != 0:
                self.cbo_color.setCurrentIndex(0)
            else:
                self.cbo_color.showPopup()

    def _on_available_only_toggled(self, checked: bool) -> None:
        """Refreshes catalog when availability filter is toggled."""
        self.refresh_catalog()

    def _reset_filters(self) -> None:
        if hasattr(self, "cbo_mark") and self.cbo_mark:
            self.cbo_mark.setCurrentIndex(0)
        if hasattr(self, "cbo_category") and self.cbo_category:
            self.cbo_category.setCurrentIndex(0)
        if hasattr(self, "cbo_color") and self.cbo_color:
            self.cbo_color.setCurrentIndex(0)
        if hasattr(self, "txt_search") and self.txt_search:
            self.txt_search.clear()
        if hasattr(self, "chk_available_only") and self.chk_available_only:
            self.chk_available_only.setChecked(True)
        self._update_color_filter_swatch()
        self.refresh_catalog()

    @staticmethod
    def _filter_wildcards() -> set:
        return {
            "tous", "all", "toutes", "none", "marques", "familles", "catégories",
            "toutes les marques", "toutes les familles",
            "الكل", "جميع", "جميع العلامات", "جميع الفئات", "جميع الألوان",
            tr("desks.order.filter_all").strip().lower(),
            "",
        }

    def _extract_combo_filter_term(self, combo: Optional[QComboBox], icons_to_strip: Tuple[str, ...] = ()) -> str:
        if not combo:
            return "Tous"
        wildcards = self._filter_wildcards()
        c_data = combo.currentData()
        if c_data is None and combo.currentIndex() == 0:
            return "Tous"
        if isinstance(c_data, dict):
            raw = str(c_data.get("Color_Name") or combo.currentText() or "").strip()
            return "Tous" if raw.lower() in wildcards else raw
        if c_data and str(c_data).strip().lower() not in wildcards:
            return str(c_data).strip()
        txt = combo.currentText().strip()
        for ch in icons_to_strip:
            txt = txt.replace(ch, "")
        clean = txt.strip()
        return "Tous" if clean.lower() in wildcards else clean
