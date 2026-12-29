# -*- coding: utf-8 -*-
"""Top Ventes tactile quick-sale strip, category/brand drilldown, and icon customization."""

import os
from typing import Any, Dict, List

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu, QPushButton,
    QVBoxLayout,
)

from i18n import is_rtl
from ui.formatting import format_money

from ._constants import qta


class _OrderTopVentesMixin:
    """Top Ventes tactile quick-sale strip, category/brand drilldown, and icon customization."""

    _TOP_VENTES_ICON_GALLERY = [
        ("تبريد / مكيف / ثلاجة", "fa5s.snowflake", "#0284C7", "#E0F2FE"),
        ("مكنسة / شفاط / تهوية", "fa5s.wind", "#0E7471", "#E6F4F1"),
        ("غسالة / ملابس", "fa5s.tshirt", "#6D28D9", "#F3E8FF"),
        ("مطبخ / غسالة صحون", "fa5s.utensils", "#B45309", "#FEF3C7"),
        ("مكواة / تدفئة / فرن", "fa5s.fire", "#DC2626", "#FEE2E2"),
        ("تلفزيون / شاشة", "fa5s.tv", "#1D4ED8", "#DBEAFE"),
        ("هاتف / أجهزة ذكية", "fa5s.mobile-alt", "#0F766E", "#CCFBF1"),
        ("قهوة / أجهزة صغيرة", "fa5s.coffee", "#92400E", "#FEF3C7"),
        ("كهرباء / إضاءة", "fa5s.bolt", "#CA8A04", "#FEF9C3"),
        ("منزل / أثاث", "fa5s.home", "#4338CA", "#E0E7FF"),
        ("مميز / عرض خاص", "fa5s.star", "#B45309", "#FEF3C7"),
        ("صندوق افتراضي", "fa5s.box-open", "#475569", "#F1F5F9"),
    ]

    @staticmethod
    def _pick_category_icon_style(category: str, name: str):
        hay = f"{category} {name}".lower()
        if any(k in hay for k in ("climat", "split", "btu", "congel", "réfrig", "refrig", "frigo")):
            return "fa5s.snowflake", "#0284C7", "#E0F2FE"
        if any(k in hay for k in ("aspirat", "hotte")):
            return "fa5s.wind", "#0E7471", "#E6F4F1"
        if any(k in hay for k in ("lave-linge", "machine", "sèche", "seche")):
            return "fa5s.tshirt", "#6D28D9", "#F3E8FF"
        if any(k in hay for k in ("lave-vaiss", "micro", "robot", "mixeur", "plaque", "cuisin", "four")):
            return "fa5s.utensils", "#B45309", "#FEF3C7"
        if any(k in hay for k in ("fer ", "chauff", "radiat")):
            return "fa5s.fire", "#DC2626", "#FEE2E2"
        return "fa5s.box-open", "#0E7471", "#E6F4F1"

    def _top_ventes_settings(self):
        from PySide6.QtCore import QSettings
        return QSettings("StockLam", "TopVentesIcons")

    def _get_cached_product_pixmap(self, path: str, size: int) -> QPixmap:
        cache = getattr(self, "_product_pixmap_cache", None)
        if cache is None:
            cache = {}
            self._product_pixmap_cache = cache
        key = (path, int(size))
        pm = cache.get(key)
        if pm is not None:
            return pm
        raw = QPixmap(path)
        scaled = (
            raw.scaled(int(size), int(size), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            if not raw.isNull()
            else raw
        )
        cache[key] = scaled
        return scaled

    def _get_top_vente_visual(self, product_id: int, category: str, name: str):
        s = self._top_ventes_settings()
        img_path = str(s.value(f"prod_{product_id}/image", "") or "").strip()
        if img_path and os.path.isfile(img_path):
            return ("image", img_path, "#FFFFFF", "#F8FAFC")
        icon_name = str(s.value(f"prod_{product_id}/icon", "") or "").strip()
        if icon_name:
            fg = str(s.value(f"prod_{product_id}/fg", "#0E7471") or "#0E7471")
            bg = str(s.value(f"prod_{product_id}/bg", "#E6F4F1") or "#E6F4F1")
            return ("icon", icon_name, fg, bg)
        icon_name, fg, bg = self._pick_category_icon_style(category, name)
        return ("icon", icon_name, fg, bg)

    def _open_top_vente_icon_menu(self, global_pos, prod: Dict[str, Any], slot_idx: int = -1) -> None:
        from PySide6.QtWidgets import QDialog, QFileDialog, QListWidget, QListWidgetItem, QMenu
        pid = int(prod.get("Product_ID") or 0)
        if not pid:
            return
        menu = QMenu(self)
        s = self._top_ventes_settings()

        if slot_idx >= 0:
            act_swap = menu.addAction("تغيير المنتوج في هذا المربع...")
            if qta:
                act_swap.setIcon(qta.icon("fa5s.exchange-alt", color="#0E7471"))

            def _pick_product() -> None:
                all_prods: List[Dict[str, Any]] = []
                seen_ids = set()
                for it in (getattr(self, "_catalog_cache", None) or []):
                    p_id = int(it.get("Product_ID") or 0)
                    if p_id and p_id not in seen_ids:
                        all_prods.append(it)
                        seen_ids.add(p_id)
                if self.data_manager and hasattr(self.data_manager, "products"):
                    try:
                        for row in (self.data_manager.products.get_all_products() or []):
                            p_id = int(row.get("Product_ID") or 0)
                            if p_id and p_id not in seen_ids:
                                all_prods.append(row)
                                seen_ids.add(p_id)
                    except Exception:
                        pass
                if not all_prods:
                    return
                all_prods.sort(key=lambda x: str(x.get("Product_Name") or "").lower())

                dlg = QDialog(self)
                dlg.setWindowTitle(f"اختيار المنتوج للمربع رقم {slot_idx + 1}")
                dlg.setMinimumSize(460, 420)
                dl = QVBoxLayout(dlg)
                dl.setContentsMargins(14, 14, 14, 14)
                dl.setSpacing(8)
                search = QLineEdit()
                search.setPlaceholderText("ابحث باسم المنتوج أو المرجع أو الباركود...")
                search.setFixedHeight(38)
                dl.addWidget(search)
                lst = QListWidget()
                dl.addWidget(lst, 1)

                def _populate(q: str = "") -> None:
                    ql = q.strip().lower()
                    lst.clear()
                    for it in all_prods:
                        nm = str(it.get("Product_Name") or "").strip()
                        ref = str(it.get("Primary_Ref") or it.get("Manuf_Cat_No") or "").strip()
                        bc = str(it.get("Barcode") or "").strip()
                        if ql and ql not in nm.lower() and ql not in ref.lower() and ql not in bc.lower():
                            continue
                        price = float(it.get("Unit_Price_TTC") or it.get("Selling_Price_1") or 0.0)
                        qty = int(it.get("Available_Theoretical_Qty") or it.get("Physical_Qty") or 0)
                        li = QListWidgetItem(f"{nm}   •   {format_money(price)} DA   ({qty})")
                        li.setData(Qt.UserRole, int(it["Product_ID"]))
                        lst.addItem(li)

                _populate("")
                search.textChanged.connect(_populate)
                lst.itemDoubleClicked.connect(lambda _it: dlg.accept())
                btn_ok = QPushButton("تثبيت في هذا المربع")
                btn_ok.setFixedHeight(38)
                btn_ok.setCursor(Qt.PointingHandCursor)
                btn_ok.setStyleSheet(
                    "QPushButton { background:#0E7471; color:#FFFFFF; border:none; border-radius:8px; font-weight:800; }"
                )
                btn_ok.clicked.connect(dlg.accept)
                dl.addWidget(btn_ok)

                if dlg.exec() == QDialog.Accepted and lst.currentItem() is not None:
                    chosen_pid = int(lst.currentItem().data(Qt.UserRole) or 0)
                    if chosen_pid:
                        s.setValue(f"slot_{slot_idx}/product_id", chosen_pid)
                        self._refresh_quick_sale_strip()

            act_swap.triggered.connect(_pick_product)
            menu.addSeparator()

        icon_sub = menu.addMenu("تغيير الأيقونة")

        for label, icon_name, fg, bg in self._TOP_VENTES_ICON_GALLERY:
            act = icon_sub.addAction(label)
            if qta:
                act.setIcon(qta.icon(icon_name, color=fg))
            act.triggered.connect(
                lambda _=False, p=pid, ic=icon_name, f=fg, b=bg: (
                    s.remove(f"prod_{p}/image"),
                    s.setValue(f"prod_{p}/icon", ic),
                    s.setValue(f"prod_{p}/fg", f),
                    s.setValue(f"prod_{p}/bg", b),
                    self._refresh_quick_sale_strip(),
                )
            )

        act_img = menu.addAction("اختيار صورة مخصصة...")
        if qta:
            act_img.setIcon(qta.icon("fa5s.image", color="#0E7471"))
        def _pick_image() -> None:
            path, _ = QFileDialog.getOpenFileName(
                self,
                "اختيار صورة للمنتج",
                "",
                "Images (*.png *.jpg *.jpeg *.webp *.bmp)",
            )
            if path:
                s.setValue(f"prod_{pid}/image", path)
                self._refresh_quick_sale_strip()
        act_img.triggered.connect(_pick_image)

        act_price = menu.addAction("تحديد سعر ثابت لهذا المربع...")
        if qta:
            act_price.setIcon(qta.icon("fa5s.tag", color="#B45309"))

        def _pick_fixed_price() -> None:
            from PySide6.QtWidgets import QInputDialog
            cur_raw = s.value(f"prod_{pid}/fixed_price", None)
            cur_val = float(cur_raw) if cur_raw not in (None, "", "None") else float(prod.get("Unit_Price_TTC") or prod.get("Selling_Price_1") or 0.0)
            val, ok = QInputDialog.getInt(
                self,
                "تحديد سعر ثابت",
                f"أدخل السعر الثابت (DA) لـ:\n{str(prod.get('Product_Name') or '')}",
                int(round(cur_val)),
                0,
                100_000_000,
                100,
            )
            if ok:
                s.setValue(f"prod_{pid}/fixed_price", int(val))
                self._refresh_quick_sale_strip()

        act_price.triggered.connect(_pick_fixed_price)

        menu.addSeparator()
        act_reset = menu.addAction("إعادة الضبط للافتراضي")
        if qta:
            act_reset.setIcon(qta.icon("fa5s.undo", color="#64748B"))
        act_reset.triggered.connect(
            lambda _=False, p=pid, sl=slot_idx: (
                s.remove(f"prod_{p}"),
                s.remove(f"slot_{sl}") if sl >= 0 else None,
                self._refresh_quick_sale_strip(),
            )
        )
        menu.exec(global_pos)

    def _on_top_vente_card_press(self, event, prod: Dict[str, Any], slot_idx: int = -1) -> None:
        if event.button() == Qt.RightButton:
            self._open_top_vente_icon_menu(event.globalPosition().toPoint(), prod, slot_idx=slot_idx)
            return
        if event.button() == Qt.LeftButton:
            pid_val = int(prod.get("Product_ID") or 0)
            raw_fp = self._top_ventes_settings().value(f"prod_{pid_val}/fixed_price", None)
            if raw_fp not in (None, "", "None"):
                prod_copy = dict(prod)
                prod_copy["Unit_Price_TTC"] = float(raw_fp)
                self._add_product_to_session(self._active_session_id, prod_copy)
            else:
                self._add_product_to_session(self._active_session_id, prod)

    def _clear_grid_widgets(self, grid: QGridLayout) -> None:
        while grid.count():
            item = grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _tactile_catalog_items(self) -> List[Dict[str, Any]]:
        """Return catalog items suitable for touchscreen quick-sale (exclude standalone split EXT units)."""
        catalog = list(getattr(self, "_catalog_cache", None) or getattr(self, "_catalog_filtered_items", None) or [])
        out: List[Dict[str, Any]] = []
        for it in catalog:
            if str(it.get("Split_Role") or "").upper() == "EXT":
                continue
            pname_up = str(it.get("Product_Name") or "").upper()
            if pname_up.endswith(" EXT") or " SPLIT EXT" in pname_up:
                continue
            out.append(it)
        return out

    def _tactile_cat_of(self, item: Dict[str, Any]) -> str:
        return str(item.get("Category_Name") or item.get("Family_Name") or "أخرى").strip() or "أخرى"

    def _tactile_brand_of(self, item: Dict[str, Any]) -> str:
        return str(item.get("Brand_Mark") or item.get("Manuf_Name") or "عام").strip() or "عام"

    def _tactile_go_home(self) -> None:
        self._tactile_level = "categories"
        self._tactile_category = ""
        self._tactile_brand = ""
        self._refresh_quick_sale_strip()

    def _toggle_top_ventes_section(self) -> None:
        self._top_ventes_expanded = not getattr(self, "_top_ventes_expanded", True)
        if hasattr(self, "_top_ventes_container"):
            self._top_ventes_container.setVisible(self._top_ventes_expanded)
        if hasattr(self, "lbl_tv_hint"):
            self.lbl_tv_hint.setVisible(self._top_ventes_expanded)
        if hasattr(self, "btn_toggle_top_ventes"):
            if self._top_ventes_expanded:
                self.btn_toggle_top_ventes.setText("▾ إخفاء" if is_rtl() else "▾ Masquer")
            else:
                self.btn_toggle_top_ventes.setText("▸ إظهار" if is_rtl() else "▸ Afficher")

    def _tactile_go_back(self) -> None:
        if self._tactile_level == "models":
            items = [it for it in self._tactile_catalog_items() if self._tactile_cat_of(it) == self._tactile_category]
            brands = {self._tactile_brand_of(it) for it in items}
            if len(brands) > 1:
                self._tactile_level = "brands"
                self._tactile_brand = ""
            else:
                self._tactile_level = "categories"
                self._tactile_category = ""
                self._tactile_brand = ""
        else:
            self._tactile_level = "categories"
            self._tactile_category = ""
            self._tactile_brand = ""
        self._refresh_quick_sale_strip()

    def _tactile_select_category(self, category: str) -> None:
        self._tactile_category = category
        items = [it for it in self._tactile_catalog_items() if self._tactile_cat_of(it) == category]
        brands = sorted({self._tactile_brand_of(it) for it in items})
        if len(brands) == 1:
            self._tactile_select_brand(brands[0])
            return
        self._tactile_brand = ""
        self._tactile_level = "brands"
        self._refresh_quick_sale_strip()

    def _tactile_select_brand(self, brand: str) -> None:
        self._tactile_brand = brand
        items = [
            it for it in self._tactile_catalog_items()
            if self._tactile_cat_of(it) == self._tactile_category
            and (brand == "__ALL__" or self._tactile_brand_of(it) == brand)
        ]
        if len(items) == 1:
            self._add_product_to_session(self._active_session_id, items[0])
            return
        self._tactile_level = "models"
        self._refresh_quick_sale_strip()

    def _refresh_quick_sale_strip(self) -> None:
        if not hasattr(self, "_top_ventes_grid"):
            return
        all_items = self._tactile_catalog_items()
        if not all_items:
            if hasattr(self, "top_ventes_section"):
                self.top_ventes_section.setVisible(False)
            return
        if hasattr(self, "top_ventes_section"):
            self.top_ventes_section.setVisible(True)

        level = getattr(self, "_tactile_level", "categories")
        cat_sel = getattr(self, "_tactile_category", "")
        brand_sel = getattr(self, "_tactile_brand", "")

        if hasattr(self, "btn_tactile_back"):
            self.btn_tactile_back.setVisible(level != "categories")
        if hasattr(self, "btn_tactile_home"):
            self.btn_tactile_home.setVisible(level != "categories")

        self._clear_grid_widgets(self._top_ventes_grid)
        cols = 4

        # --- STEP 1: CATEGORIES (compact bilingual tactile cards) ---
        if level == "categories":
            if hasattr(self, "lbl_tv_title"):
                self.lbl_tv_title.setText(
                    "⭐ البيع السريع باللمس — الفئات"
                    if is_rtl()
                    else "⭐ Vente rapide tactile — Catégories"
                )
            if hasattr(self, "lbl_tv_hint"):
                self.lbl_tv_hint.setText(
                    "اضغط على الفئة ← العلامة ← الموديل"
                    if is_rtl()
                    else "Catégorie → Marque → Modèle"
                )

            by_cat: Dict[str, List[Dict[str, Any]]] = {}
            for it in all_items:
                by_cat.setdefault(self._tactile_cat_of(it), []).append(it)

            cat_entries = []
            for cname, clist in by_cat.items():
                tot_stock = sum(max(0, int(x.get("Available_Theoretical_Qty") or x.get("Physical_Qty") or 0)) for x in clist)
                sample_name = str(clist[0].get("Product_Name") or "")
                cat_entries.append((cname, len(clist), tot_stock, sample_name))
            cat_entries.sort(key=lambda t: (-t[2], -t[1], t[0]))

            for idx, (cname, mod_cnt, tot_stock, sample_name) in enumerate(cat_entries[:8]):
                vis_kind, vis_val, fg_col, bg_col = self._get_top_vente_visual(0, cname, sample_name)
                card = QFrame()
                card.setObjectName("TopVenteCard")
                card.setCursor(Qt.PointingHandCursor)
                card.setMinimumHeight(66)
                card.setStyleSheet("""
                    QFrame#TopVenteCard {
                        background-color: #FFFFFF;
                        border: 1.5px solid #E2E8F0;
                        border-radius: 9px;
                    }
                    QFrame#TopVenteCard:hover {
                        background-color: #F0FDFA;
                        border: 1.5px solid #0E7471;
                    }
                    QFrame#TopVenteCard QLabel { border: none; background: transparent; }
                """)
                cl = QVBoxLayout(card)
                cl.setContentsMargins(8, 4, 8, 4)
                cl.setSpacing(2)

                top_row = QHBoxLayout()
                top_row.setSpacing(4)
                ic_lbl = QLabel()
                ic_lbl.setFixedSize(28, 28)
                ic_lbl.setAlignment(Qt.AlignCenter)
                ic_lbl.setStyleSheet(f"background-color: {bg_col}; border-radius: 7px; border: 1px solid #E2E8F0;")
                if vis_kind == "image":
                    pm = self._get_cached_product_pixmap(vis_val, 26)
                    if not pm.isNull():
                        ic_lbl.setPixmap(pm)
                elif qta:
                    ic_lbl.setPixmap(qta.icon(vis_val, color=fg_col).pixmap(16, 16))
                top_row.addWidget(ic_lbl)
                top_row.addStretch(1)

                badge_col = "#ECFDF5" if tot_stock > 0 else "#FEF2F2"
                badge_fg = "#047857" if tot_stock > 0 else "#DC2626"
                badge_bd = "#A7F3D0" if tot_stock > 0 else "#FCA5A5"
                cnt_lbl = QLabel(f"{tot_stock}")
                cnt_lbl.setAlignment(Qt.AlignCenter)
                cnt_lbl.setStyleSheet(
                    f"background-color:{badge_col}; color:{badge_fg}; border:1px solid {badge_bd}; "
                    "border-radius:7px; padding:1px 6px; font-size:11px; font-weight:900;"
                )
                top_row.addWidget(cnt_lbl)
                cl.addLayout(top_row)

                name_lbl = QLabel(cname)
                name_lbl.setWordWrap(False)
                name_lbl.setStyleSheet("font-size: 11px; font-weight: 800; color: #0F172A;")
                name_lbl.setToolTip(cname)
                cl.addWidget(name_lbl, 1)

                sub_lbl = QLabel(
                    f"{mod_cnt} موديل ◂" if is_rtl() else f"{mod_cnt} mod. ▸"
                )
                sub_lbl.setStyleSheet("font-size: 10px; font-weight: 700; color: #0E7471;")
                cl.addWidget(sub_lbl)

                card.mousePressEvent = lambda ev, c=cname: (
                    self._tactile_select_category(c) if ev.button() == Qt.LeftButton else None
                )
                self._top_ventes_grid.addWidget(card, idx // cols, idx % cols)
            return

        # --- STEP 2: BRANDS (compact bilingual tactile buttons) ---
        if level == "brands":
            if hasattr(self, "lbl_tv_title"):
                self.lbl_tv_title.setText(
                    f"الفئات  ›  {cat_sel}  —  اختر العلامة"
                    if is_rtl()
                    else f"Catégories  ›  {cat_sel}  —  Marque"
                )
            if hasattr(self, "lbl_tv_hint"):
                self.lbl_tv_hint.setText(
                    "المس العلامة لعرض كل الموديلات والقياسات"
                    if is_rtl()
                    else "Touchez une marque pour voir les modèles"
                )

            cat_items = [it for it in all_items if self._tactile_cat_of(it) == cat_sel]
            by_brand: Dict[str, List[Dict[str, Any]]] = {}
            for it in cat_items:
                by_brand.setdefault(self._tactile_brand_of(it), []).append(it)

            brand_entries = [
                (
                    bname,
                    len(blist),
                    sum(max(0, int(x.get("Available_Theoretical_Qty") or x.get("Physical_Qty") or 0)) for x in blist),
                )
                for bname, blist in by_brand.items()
            ]
            brand_entries.sort(key=lambda t: (-t[2], -t[1], t[0]))
            brand_entries.append(("__ALL__", len(cat_items), sum(t[2] for t in brand_entries)))

            for idx, (bname, bcnt, bstock) in enumerate(brand_entries[:8]):
                display_b = (
                    ("🌐 عرض كل العلامات" if is_rtl() else "🌐 Toutes marques")
                    if bname == "__ALL__"
                    else bname
                )
                btn_bg = "#F0FDFA" if bname == "__ALL__" else "#FFFFFF"
                btn_bd = "#0E7471" if bname == "__ALL__" else "#CBD5E1"
                card = QFrame()
                card.setObjectName("TopVenteBrand")
                card.setCursor(Qt.PointingHandCursor)
                card.setMinimumHeight(60)
                card.setStyleSheet(f"""
                    QFrame#TopVenteBrand {{
                        background-color: {btn_bg};
                        border: 1.5px solid {btn_bd};
                        border-radius: 9px;
                    }}
                    QFrame#TopVenteBrand:hover {{
                        background-color: #CCFBF1;
                        border: 1.5px solid #0E7471;
                    }}
                    QFrame#TopVenteBrand QLabel {{ border: none; background: transparent; }}
                """)
                cl = QVBoxLayout(card)
                cl.setContentsMargins(8, 5, 8, 5)
                cl.setSpacing(2)
                l_name = QLabel(display_b)
                l_name.setAlignment(Qt.AlignCenter)
                l_name.setStyleSheet("font-size: 13px; font-weight: 900; color: #0F172A;")
                cl.addWidget(l_name, 1)
                l_meta = QLabel(
                    f"{bcnt} موديل  •  متوفر: {bstock}"
                    if is_rtl()
                    else f"{bcnt} mod.  •  Dispo: {bstock}"
                )
                l_meta.setAlignment(Qt.AlignCenter)
                l_meta.setStyleSheet("font-size: 10.5px; font-weight: 700; color: #0E7471;")
                cl.addWidget(l_meta)
                card.mousePressEvent = lambda ev, b=bname: (
                    self._tactile_select_brand(b) if ev.button() == Qt.LeftButton else None
                )
                self._top_ventes_grid.addWidget(card, idx // cols, idx % cols)
            return

        # --- STEP 3: MODELS / SIZES (compact bold cards, in-stock first) ---
        brand_title = ("الكل" if is_rtl() else "Toutes") if brand_sel == "__ALL__" else brand_sel
        if hasattr(self, "lbl_tv_title"):
            self.lbl_tv_title.setText(
                f"الفئات  ›  {cat_sel}  ›  {brand_title}"
                if is_rtl()
                else f"Catégories  ›  {cat_sel}  ›  {brand_title}"
            )
        if hasattr(self, "lbl_tv_hint"):
            self.lbl_tv_hint.setText(
                "المس الموديل لإضافته فوراً إلى السلة"
                if is_rtl()
                else "Touchez un modèle pour l'ajouter au panier"
            )

        picks = [
            it for it in all_items
            if self._tactile_cat_of(it) == cat_sel
            and (brand_sel == "__ALL__" or self._tactile_brand_of(it) == brand_sel)
        ]
        picks.sort(
            key=lambda x: (
                0 if int(x.get("Available_Theoretical_Qty") or x.get("Physical_Qty") or 0) > 0 else 1,
                -int(x.get("Available_Theoretical_Qty") or x.get("Physical_Qty") or 0),
                str(x.get("Product_Name") or ""),
            )
        )
        s_icons = self._top_ventes_settings()

        for idx, prod in enumerate(picks[:8]):
            pid_val = int(prod.get("Product_ID") or 0)
            pname = str(prod.get("Product_Name") or "").strip()
            pcat = self._tactile_cat_of(prod)
            raw_fp = s_icons.value(f"prod_{pid_val}/fixed_price", None)
            has_fixed_price = raw_fp not in (None, "", "None")
            price = float(raw_fp) if has_fixed_price else float(prod.get("Unit_Price_TTC") or prod.get("Selling_Price_1") or 0.0)
            avail = int(prod.get("Available_Theoretical_Qty") or prod.get("Physical_Qty") or 0)
            vis_kind, vis_val, fg_col, bg_col = self._get_top_vente_visual(pid_val, pcat, pname)

            card = QFrame()
            card.setObjectName("TopVenteCard")
            card.setCursor(Qt.PointingHandCursor)
            card.setMinimumHeight(74)
            card.setToolTip(f"{pname}\nPrix : {format_money(price)} DA\nDispo : {avail}")
            card.setStyleSheet("""
                QFrame#TopVenteCard {
                    background-color: #FFFFFF;
                    border: 1.5px solid #E2E8F0;
                    border-radius: 9px;
                }
                QFrame#TopVenteCard:hover {
                    background-color: #F0FDFA;
                    border: 1.5px solid #0E7471;
                }
                QFrame#TopVenteCard QLabel { border: none; background: transparent; }
            """)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(6, 4, 6, 4)
            cl.setSpacing(2)

            top_row = QHBoxLayout()
            ic_lbl = QLabel()
            ic_lbl.setFixedSize(26, 26)
            ic_lbl.setAlignment(Qt.AlignCenter)
            ic_lbl.setStyleSheet(f"background-color: {bg_col}; border-radius: 6px; border: 1px solid #E2E8F0;")
            if vis_kind == "image":
                pm = self._get_cached_product_pixmap(vis_val, 24)
                if not pm.isNull():
                    ic_lbl.setPixmap(pm)
            elif qta:
                ic_lbl.setPixmap(qta.icon(vis_val, color=fg_col).pixmap(15, 15))
            top_row.addWidget(ic_lbl)
            top_row.addStretch(1)

            stock_lbl = QLabel(f"{avail}")
            stock_lbl.setAlignment(Qt.AlignCenter)
            if avail > 0:
                stock_lbl.setStyleSheet(
                    "background-color: #ECFDF5; color: #047857; border: 1px solid #A7F3D0; "
                    "border-radius: 7px; padding: 1px 6px; font-size: 11px; font-weight: 900;"
                )
            else:
                stock_lbl.setStyleSheet(
                    "background-color: #FEF2F2; color: #DC2626; border: 1px solid #FCA5A5; "
                    "border-radius: 7px; padding: 1px 6px; font-size: 11px; font-weight: 900;"
                )
            top_row.addWidget(stock_lbl)
            cl.addLayout(top_row)

            name_lbl = QLabel(pname)
            name_lbl.setWordWrap(True)
            name_lbl.setAlignment(Qt.AlignLeading | Qt.AlignTop)
            name_lbl.setStyleSheet("font-size: 11px; font-weight: 800; color: #0F172A;")
            name_lbl.setMinimumHeight(20)
            name_lbl.setMaximumHeight(30)
            cl.addWidget(name_lbl, 1)

            price_txt = f"{format_money(price)} DA  📌" if has_fixed_price else f"{format_money(price)} DA"
            price_lbl = QLabel(price_txt)
            price_lbl.setStyleSheet(
                f"font-size: 12.5px; font-weight: 900; color: {'#B45309' if has_fixed_price else '#0E7471'};"
            )
            cl.addWidget(price_lbl)

            card.mousePressEvent = (
                lambda ev, p=prod, sl=idx: self._on_top_vente_card_press(ev, p, slot_idx=sl)
            )
            self._top_ventes_grid.addWidget(card, idx // cols, idx % cols)
