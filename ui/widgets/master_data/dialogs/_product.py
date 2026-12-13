# ui/widgets/master_data/dialogs/_product.py

import logging
from PySide6.QtCore import QDate, QEvent, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from database.client_manager import generate_unique_client_code
from database.product_manager import generate_random_barcode_candidate
from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money
from ui.icons import get_duotone_icon


from ._base import BaseDialog


def _resolve_pkg_attr(name: str):
    from ui.widgets.master_data import dialogs as _pkg
    return getattr(_pkg, name)


class ProductDialog(BaseDialog):
    def __init__(
        self,
        manufacturers,
        automates,
        families,
        packaging_units,
        parent=None,
        data=None,
        barcode_generator=None,
        data_manager=None,
        family_creator=None,
        manufacturer_creator=None,
    ):
        super().__init__("master_data.dialogs.product.title", parent)

        self.manufacturers = list(manufacturers or [])
        self.automates = list(automates or [])
        self.families = list(families or [])
        self.packaging_units = list(packaging_units or [])
        self.data = data
        self._barcode_generator = barcode_generator
        self.data_manager = data_manager
        self._family_creator = family_creator
        self._manufacturer_creator = manufacturer_creator

        self.adjust_dialog_size()
        self.init_ui()
        self._apply_auto_select_to_all_inputs()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def adjust_dialog_size(self):
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is not None:
            screen_geo = screen.availableGeometry()
            width = min(900, max(540, int(screen_geo.width() * 0.72)))
            height = min(560, max(380, int(screen_geo.height() * 0.75)))
            self.setMinimumSize(min(600, screen_geo.width() - 32), min(380, screen_geo.height() - 32))
            self.resize(width, height)
        else:
            self.setMinimumSize(600, 380)
            self.resize(820, 520)

    def init_ui(self):
        # استخدام تخطيط BaseDialog الموجود داخل QScrollArea
        main_grid = QGridLayout(self.form_widget)
        main_grid.setSpacing(16)
        main_grid.setContentsMargins(16, 16, 16, 16)

        # ---------------------------------------------------------
        # Groupe 1 : Informations de Base
        # ---------------------------------------------------------
        self.basic_group = QGroupBox()
        basic_layout = QFormLayout(self.basic_group)
        basic_layout.setSpacing(15)
        
        self.name_input = QLineEdit()

        self.ref_input = QLineEdit()
        self.ref_input.setMaxLength(100)

        self.barcode_input = QLineEdit()
        self.barcode_input.setMaxLength(50)
        self.btn_regen_barcode = QPushButton()
        self.btn_regen_barcode.setIcon(get_duotone_icon("refresh", 14))
        self.btn_regen_barcode.setFixedSize(40, 40)
        self.btn_regen_barcode.setCursor(Qt.PointingHandCursor)
        self.btn_regen_barcode.clicked.connect(self._regenerate_barcode)
        barcode_row = QWidget()
        barcode_row_lay = QHBoxLayout(barcode_row)
        barcode_row_lay.setContentsMargins(0, 0, 0, 0)
        barcode_row_lay.setSpacing(6)
        barcode_row_lay.addWidget(self.barcode_input, 1)
        barcode_row_lay.addWidget(self.btn_regen_barcode)
        
        self.family_combo = QComboBox()
        self.btn_add_family = self._make_inline_plus_button(
            "BtnAddProductFamilyInline",
            self._on_add_family_clicked,
        )
        family_row = self._wrap_field_with_action(self.family_combo, self.btn_add_family)

        self.manuf_combo = QComboBox()
        self.btn_add_manuf = self._make_inline_plus_button(
            "BtnAddProductBrandInline",
            self._on_add_manufacturer_clicked,
        )
        manuf_row = self._wrap_field_with_action(self.manuf_combo, self.btn_add_manuf)

        self._add_form_row(basic_layout, "master_data.dialogs.product.lbl_name", self.name_input)
        self._add_form_row(basic_layout, "master_data.dialogs.product.lbl_ref", self.ref_input)
        self._add_form_row(basic_layout, "master_data.dialogs.product.lbl_barcode", barcode_row)
        self._add_form_row(basic_layout, "master_data.dialogs.product.lbl_family", family_row)
        self._add_form_row(basic_layout, "master_data.dialogs.product.lbl_brand", manuf_row)

        # ---------------------------------------------------------
        # Groupe 2 : Stockage & Alertes
        # ---------------------------------------------------------
        self.storage_group = QGroupBox()
        storage_layout = QFormLayout(self.storage_group)
        storage_layout.setSpacing(15)

        self.min_stock_spin = QSpinBox()
        self.min_stock_spin.setRange(0, 10000)
        self.min_stock_spin.setValue(1)

        self._add_form_row(storage_layout, "master_data.dialogs.product.lbl_min_stock", self.min_stock_spin)

        # إضافة المجموعات للشبكة الرئيسية
        main_grid.addWidget(self.basic_group, 0, 0)
        main_grid.addWidget(self.storage_group, 0, 1)

        self.split_preview_banner = QLabel()
        self.split_preview_banner.setWordWrap(True)
        self.split_preview_banner.setVisible(False)
        self.split_preview_banner.setStyleSheet(
            "QLabel {"
            " background-color: #E6F4F1; color: #007572; border: 1.5px solid #007572;"
            " border-radius: 6px; padding: 8px 12px; font-weight: 700; font-size: 12px; }"
        )
        main_grid.addWidget(self.split_preview_banner, 1, 0, 1, 2)

        # Uniformisation de la hauteur des champs
        for widget in self.form_widget.findChildren(QWidget):
            if isinstance(widget, (QLineEdit, QSpinBox)):
                widget.setMinimumHeight(40)
                # محاذاة النص والـ SpinBox
                if isinstance(widget, QLineEdit):
                    widget.setAlignment(Qt.AlignLeading | Qt.AlignVCenter)
                
                widget.setStyleSheet("""
                    QLineEdit, QSpinBox {
                        padding-top: 0px;
                        padding-bottom: 0px;
                        margin: 0px;
                    }
                """)
            
            elif isinstance(widget, QComboBox):
                widget.setMinimumHeight(40)
                if widget.isEditable():
                    widget.lineEdit().setAlignment(Qt.AlignLeading | Qt.AlignVCenter)
                    widget.lineEdit().setStyleSheet("padding-top: 0px; padding-bottom: 0px;")

        self._initialize_combos_data()
        self.family_combo.currentIndexChanged.connect(self._update_split_preview)
        self.name_input.textChanged.connect(self._update_split_preview)

        if self.data:
            self.populate_data()
        else:
            self._regenerate_barcode()
        self._update_split_preview()

    @staticmethod
    def _is_truthy_flag(value) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return int(value) != 0
        return str(value or "").strip().lower() not in ("", "0", "false", "no", "non", "none", "null")

    def _is_selected_family_split(self) -> bool:
        fam_id = self.family_combo.currentData()
        if fam_id is None:
            return False
        for fam in (self.families or []):
            if fam.get("Family_ID") == fam_id or str(fam.get("Family_ID")) == str(fam_id):
                return self._is_truthy_flag(fam.get("Is_Split"))
        return False

    def _update_split_preview(self) -> None:
        if not hasattr(self, "split_preview_banner"):
            return
        if self.data or not self._is_selected_family_split():
            self.split_preview_banner.setVisible(False)
            return
        base_name = self.name_input.text().strip() or "..."
        self.split_preview_banner.setText(
            tr(
                "master_data.dialogs.product.split_preview",
                int_name=f"{base_name} INT",
                ext_name=f"{base_name} EXT",
            )
        )
        self.split_preview_banner.setVisible(True)

    def _regenerate_barcode(self):
        code = None
        if callable(self._barcode_generator):
            try:
                code = self._barcode_generator()
            except Exception:
                code = None
        if not code:
            code = generate_random_barcode_candidate(6)
        self.barcode_input.setText(str(code).strip())

    def retranslate_ui(self):
        self.retranslate_base_ui()
        self.basic_group.setTitle(tr("master_data.dialogs.product.grp_basic"))
        self.storage_group.setTitle(tr("master_data.dialogs.product.grp_storage"))
        self.name_input.setPlaceholderText(tr("master_data.dialogs.product.name_placeholder"))
        self.ref_input.setPlaceholderText(tr("master_data.dialogs.product.ref_placeholder"))
        self.barcode_input.setPlaceholderText(tr("master_data.dialogs.product.barcode_placeholder"))
        self.btn_regen_barcode.setToolTip(tr("master_data.dialogs.product.btn_regen_barcode_tip"))
        self.btn_add_family.setToolTip(tr("master_data.dialogs.product.btn_add_family_tip"))
        self.btn_add_manuf.setToolTip(tr("master_data.dialogs.product.btn_add_brand_tip"))
        self._update_split_preview()

    def _apply_auto_select_to_all_inputs(self):
        for widget in self.findChildren(QWidget):
            target = None
            if isinstance(widget, QLineEdit):
                target = widget
            elif isinstance(widget, (QSpinBox, QComboBox)):
                if hasattr(widget, 'lineEdit') and widget.lineEdit():
                    target = widget.lineEdit()
            if target:
                target.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.FocusIn:
            QTimer.singleShot(0, obj.selectAll)
        return super().eventFilter(obj, event)

    @staticmethod
    def _wrap_field_with_action(field: QWidget, action_btn: QPushButton) -> QWidget:
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lay.addWidget(field, 1)
        lay.addWidget(action_btn)
        return row

    @staticmethod
    def _make_inline_plus_button(object_name: str, callback) -> QPushButton:
        btn = QPushButton("+")
        btn.setObjectName(object_name)
        btn.setFixedSize(40, 40)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setStyleSheet(
            f"QPushButton#{object_name} {{"
            " background-color: #FFFFFF; color: #007572; border: 1.5px solid #007572;"
            " border-radius: 6px; padding: 0px; font-size: 18px; font-weight: 800; }"
            f"QPushButton#{object_name}:hover {{ background-color: #E6F4F1; }}"
            f"QPushButton#{object_name}:pressed {{ background-color: #CCFBF1; }}"
        )
        btn.clicked.connect(callback)
        return btn

    def _initialize_combos_data(self):
        self._setup_filterable_combo(self.family_combo, "families", 'Family_Name', 'Family_ID')
        self._setup_filterable_combo(self.manuf_combo, "manufacturers", 'Manuf_Name', 'Manuf_ID')

    def _populate_combo_items(self, combo, items_list, name_key, id_key, select_id=None):
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("", None)
        for item in items_list:
            combo.addItem(item.get(name_key), item.get(id_key))
        if select_id is not None:
            idx = combo.findData(select_id)
            if idx >= 0:
                combo.setCurrentIndex(idx)
        combo.blockSignals(False)

    def _setup_filterable_combo(self, combo, items_attr, name_key, id_key):
        self._populate_combo_items(combo, getattr(self, items_attr, []), name_key, id_key)
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.NoInsert)
        combo.lineEdit().textEdited.connect(
            lambda text, c=combo, attr=items_attr, nk=name_key, ik=id_key: self._filter_combo(
                c, getattr(self, attr, []), nk, ik, text
            )
        )

    def _filter_combo(self, combo, items_list, name_key, id_key, text):
        combo.blockSignals(True)
        current_text = combo.lineEdit().text()
        combo.clear()
        combo.addItem("", None)
        text_lower = text.lower()
        for item in items_list:
            if text_lower in str(item.get(name_key) or '').lower():
                combo.addItem(item.get(name_key), item.get(id_key))
        combo.lineEdit().setText(current_text)
        combo.blockSignals(False)

    def _quick_add_lookup_entity(
        self,
        *,
        combo: QComboBox,
        items_attr: str,
        id_key: str,
        name_key: str,
        dialog_cls,
        creator_fn,
        manager_attr: str,
        add_fn,
        fetch_fn,
        fail_msg_key: str,
    ) -> None:
        dlg = dialog_cls(parent=self)
        if combo.currentData() is None:
            typed_name = (combo.currentText() or "").strip()
            if typed_name and hasattr(dlg, "name_input"):
                dlg.name_input.setText(typed_name)
        if not dlg.exec():
            return
        payload = dlg.get_data()
        if not payload:
            return
        new_name = str(payload.get(name_key) or "").strip()
        if not new_name:
            return

        current_items = list(getattr(self, items_attr, []) or [])
        for existing in current_items:
            if str(existing.get(name_key) or "").strip().lower() == new_name.lower():
                self._populate_combo_items(combo, current_items, name_key, id_key, select_id=existing.get(id_key))
                return

        new_id = None
        mgr = getattr(self.data_manager, manager_attr, None) if self.data_manager is not None else None
        try:
            if callable(creator_fn):
                new_id = creator_fn(payload)
            elif mgr is not None:
                new_id = add_fn(mgr, payload)
            else:
                # Fallback in-memory entry when dialog is tested without a DB manager
                existing_ids = [int(it.get(id_key) or 0) for it in current_items if str(it.get(id_key) or "").isdigit()]
                new_id = (max(existing_ids) + 1) if existing_ids else 1
        except Exception as err:
            QMessageBox.critical(self, tr("master_data.dialogs.title_error"), str(err))
            return

        if not new_id:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr(fail_msg_key, name=new_name))
            return

        refreshed_items = None
        if mgr is not None and callable(fetch_fn):
            try:
                refreshed_items = fetch_fn(mgr)
            except Exception:
                refreshed_items = None
        if isinstance(refreshed_items, list) and refreshed_items:
            updated_items = refreshed_items
        else:
            new_item = dict(payload)
            new_item[id_key] = new_id
            new_item[name_key] = new_name
            updated_items = current_items + [new_item]
            updated_items.sort(key=lambda r: str(r.get(name_key) or "").lower())

        setattr(self, items_attr, updated_items)
        self._populate_combo_items(combo, updated_items, name_key, id_key, select_id=new_id)
        self._update_split_preview()

    @staticmethod
    def _invoke_add_family(mgr, data: dict):
        is_split = bool(data.get("Is_Split", False))
        try:
            return mgr.add_family(data["Family_Name"], is_split=is_split)
        except TypeError:
            return mgr.add_family(data["Family_Name"])

    def _on_add_family_clicked(self) -> None:
        self._quick_add_lookup_entity(
            combo=self.family_combo,
            items_attr="families",
            id_key="Family_ID",
            name_key="Family_Name",
            dialog_cls=_resolve_pkg_attr("ProductFamilyDialog"),
            creator_fn=self._family_creator,
            manager_attr="families",
            add_fn=self._invoke_add_family,
            fetch_fn=lambda mgr: mgr.get_all_families(),
            fail_msg_key="master_data.dialogs.product.err_family_add_fail",
        )

    def _on_add_manufacturer_clicked(self) -> None:
        self._quick_add_lookup_entity(
            combo=self.manuf_combo,
            items_attr="manufacturers",
            id_key="Manuf_ID",
            name_key="Manuf_Name",
            dialog_cls=_resolve_pkg_attr("ManufacturerDialog"),
            creator_fn=self._manufacturer_creator,
            manager_attr="manufacturers",
            add_fn=lambda mgr, data: mgr.add_manufacturer(
                name=data["Manuf_Name"],
                country_of_origin=data.get("Country_of_Origin"),
                website=data.get("Website"),
            ),
            fetch_fn=lambda mgr: mgr.get_all_manufacturers(),
            fail_msg_key="master_data.dialogs.product.err_brand_add_fail",
        )

    def populate_data(self):
        """تعبئة البيانات عند التعديل"""
        d = self.data
        self.name_input.setText(d.get('Product_Name', ''))
        self.ref_input.setText(str(d.get('Manuf_Cat_No') or d.get('Primary_Ref') or '').strip())
        self.barcode_input.setText(str(d.get('Barcode') or '').strip())
        
        # تعبئة القوائم المنسدلة المرتبطة بـ ID
        for combo, key in [(self.family_combo, 'Family_ID'), (self.manuf_combo, 'Manuf_ID')]:
            idx = combo.findData(d.get(key))
            if idx >= 0:
                combo.setCurrentIndex(idx)

        self.min_stock_spin.setValue(int(d.get('Minimum_Stock_Level', 1)))

    @staticmethod
    def _resolve_combo_id(combo, items_list, name_key: str, id_key: str):
        val = combo.currentData()
        if val is not None:
            return val
        typed = (combo.currentText() or "").strip().lower()
        if typed:
            for item in (items_list or []):
                if str(item.get(name_key) or "").strip().lower() == typed:
                    return item.get(id_key)
        return None

    def accept(self):
        """Validate required fields (Name, Family, Brand) before closing on Save."""
        if not self.name_input.text().strip():
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.product.err_name_required"))
            self.name_input.setFocus()
            return
        fam_id = self._resolve_combo_id(self.family_combo, getattr(self, "families", []), "Family_Name", "Family_ID")
        if fam_id is None:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.product.err_family_required"))
            self.family_combo.setFocus()
            return
        manuf_id = self._resolve_combo_id(self.manuf_combo, getattr(self, "manufacturers", []), "Manuf_Name", "Manuf_ID")
        if manuf_id is None:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.product.err_brand_required"))
            self.manuf_combo.setFocus()
            return
        super().accept()

    def get_data(self):
        """استرجاع البيانات من الواجهة لإرسالها للداتابيس"""
        product_name = self.name_input.text().strip()
        if not product_name:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.product.err_name_required"))
            return None

        family_id = self._resolve_combo_id(self.family_combo, getattr(self, "families", []), "Family_Name", "Family_ID")
        manuf_id = self._resolve_combo_id(self.manuf_combo, getattr(self, "manufacturers", []), "Manuf_Name", "Manuf_ID")

        d = self.data or {}
        try:
            usage_qty = int(float(d.get('Usage_Qty_Per_Stock_Unit') or 1))
        except (ValueError, TypeError):
            usage_qty = 1

        return {
            "Product_Name": product_name,
            "Barcode": self.barcode_input.text().strip() or None,
            "Manuf_Cat_No": self.ref_input.text().strip() or None,
            "Family_ID": family_id,
            "Manuf_ID": manuf_id,
            "Is_Billable": bool(d.get('Is_Billable', False)),
            "Show_In_Alerts": bool(d.get('Show_In_Alerts', False)),
            "Ordering_Unit": str(d.get('Ordering_Unit') or 'U').strip() or 'U',
            "Stock_Unit": str(d.get('Stock_Unit') or 'U').strip() or 'U',
            "Stock_Qty_Per_Order_Unit": int(d.get('Stock_Qty_Per_Order_Unit') or 1),
            "Usage_Unit": str(d.get('Usage_Unit') or 'U').strip() or 'U',
            "Usage_Qty_Per_Stock_Unit": usage_qty,
            "Minimum_Stock_Level": self.min_stock_spin.value(),
            "Alert_Before_Expiry_Days": int(d.get('Alert_Before_Expiry_Days') or 30),
            "Storage_Temp_Req": str(d.get('Storage_Temp_Req') or 'Sec'),
            "Preferred_Automate_ID": d.get('Preferred_Automate_ID', None),
            "Is_Split_Family": (not bool(self.data)) and self._is_selected_family_split(),
        }


