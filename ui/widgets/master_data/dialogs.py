# ui/widgets/master_data/dialogs.py

from PySide6.QtWidgets import (QDialog, QVBoxLayout, QFormLayout, QGroupBox, QScrollArea,QLabel,QHBoxLayout,
                               QLineEdit, QComboBox, QDialogButtonBox, QDateEdit, QMessageBox, QGridLayout,
                               QTabWidget, QWidget, QCheckBox, QSpinBox, QDoubleSpinBox, QFrame, QPushButton)
from PySide6.QtCore import QDate, Qt, QEvent, QTimer
from PySide6.QtGui import QGuiApplication
import logging
from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money
from ui.icons import get_duotone_icon
from database.client_manager import generate_unique_client_code
from database.product_manager import generate_random_barcode_candidate

class BaseDialog(QDialog):
    """Fenêtre de dialogue de base unifiée avec thème blanc épuré"""
    def __init__(self, title_key, parent=None, title_kwargs=None):
        super().__init__(parent)
        self._title_key = title_key
        self._title_kwargs = title_kwargs or {}
        self._form_label_bindings = []
        self.setObjectName("MasterBaseDialog")
        self.setModal(True)
        from ui.theme_tokens import PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, CARD_BG, TEXT_PRIMARY
        self.setStyleSheet(f"""
            QDialog#MasterBaseDialog {{
                background-color: {CARD_BG};
            }}
            QDialog#MasterBaseDialog QLabel {{
                color: {TEXT_PRIMARY};
                border: none;
                background: transparent;
            }}
        """)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(12, 12, 12, 12)
        self.layout.setSpacing(10)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setStyleSheet("QScrollArea { background-color: #ffffff; border: none; }")
        self.form_widget = QWidget()
        self.form_widget.setStyleSheet("background-color: #ffffff;")
        self.scroll_area.setWidget(self.form_widget)
        self.layout.addWidget(self.scroll_area, 1)
        
        # Boutons Enregistrer et Annuler (traduits et stylisés au thème de l'application)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.buttons.setStyleSheet("background-color: #ffffff;")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.layout.addWidget(self.buttons)

        self.save_btn = self.buttons.button(QDialogButtonBox.Save)
        if self.save_btn:
            self.save_btn.setCursor(Qt.PointingHandCursor)
            self.save_btn.setMinimumHeight(34)
            self.save_btn.setMinimumWidth(100)
            self.save_btn.setStyleSheet(PRIMARY_CTA_QSS)

        self.cancel_btn = self.buttons.button(QDialogButtonBox.Cancel)
        if self.cancel_btn:
            self.cancel_btn.setCursor(Qt.PointingHandCursor)
            self.cancel_btn.setMinimumHeight(34)
            self.cancel_btn.setMinimumWidth(100)
            self.cancel_btn.setStyleSheet(SLATE_OUTLINE_QSS)

    def _add_form_row(self, layout: QFormLayout, key: str, field) -> QLabel:
        lbl = QLabel(tr(key) if key else "")
        layout.addRow(lbl, field)
        if key:
            self._form_label_bindings.append((lbl, key))
        return lbl

    def _bind_label(self, key: str) -> QLabel:
        lbl = QLabel(tr(key))
        self._form_label_bindings.append((lbl, key))
        return lbl

    def _groupbox_qss(self, color: str) -> str:
        side = "right: 10px;" if is_rtl() else "left: 10px;"
        return f"""
            QGroupBox {{
                font-weight: 700; border: 1px solid #E2E8F0;
                border-radius: 8px; margin-top: 10px; padding-top: 12px;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin; {side} padding: 0 6px; color: {color};
            }}
        """

    def retranslate_base_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        if self._title_key:
            self.setWindowTitle(tr(self._title_key, **self._title_kwargs))
        if self.save_btn:
            self.save_btn.setText(tr("master_data.dialogs.btn_save"))
        if self.cancel_btn:
            self.cancel_btn.setText(tr("master_data.dialogs.btn_cancel"))
        for lbl, key in self._form_label_bindings:
            lbl.setText(tr(key))

    def retranslate_ui(self):
        self.retranslate_base_ui()

    def make_combo_searchable(self, combo):
        """Rendre un QComboBox filtrable par recherche"""
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.NoInsert)
        combo.completer().setFilterMode(Qt.MatchContains)
        combo.completer().setCaseSensitivity(Qt.CaseInsensitive)


# ---------------------------------------------------------
# Location Type Input Dialog
# ---------------------------------------------------------
class LocationTypeInputDialog(BaseDialog):
    def __init__(self, parent=None, data=None):
        super().__init__("master_data.dialogs.location_type.title", parent)
        self.resize(350, 150)
        self.data = data
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QFormLayout(self.form_widget)
        self.name_input = QLineEdit()
        self._add_form_row(layout, "master_data.dialogs.location_type.lbl_name", self.name_input)

        if self.data:
            self.name_input.setText(self.data.get('Type_Name', ''))

    def retranslate_ui(self):
        self.retranslate_base_ui()
        self.name_input.setPlaceholderText(tr("master_data.dialogs.location_type.placeholder"))

    def get_data(self):
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.location_type.err_required"))
            return None
        return {"Type_Name": name}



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
            dialog_cls=ProductFamilyDialog,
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
            dialog_cls=ManufacturerDialog,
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

        self.min_stock_spin.setValue(int(d.get('Minimum_Stock_Level', 5)))

    def get_data(self):
        """استرجاع البيانات من الواجهة لإرسالها للداتابيس"""
        product_name = self.name_input.text().strip()
        if not product_name:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.product.err_name_required"))
            return None

        d = self.data or {}
        try:
            usage_qty = int(float(d.get('Usage_Qty_Per_Stock_Unit') or 1))
        except (ValueError, TypeError):
            usage_qty = 1

        return {
            "Product_Name": product_name,
            "Barcode": self.barcode_input.text().strip() or None,
            "Manuf_Cat_No": self.ref_input.text().strip() or None,
            "Family_ID": self.family_combo.currentData(),
            "Manuf_ID": self.manuf_combo.currentData(),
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
# ---------------------------------------------------------
# 2. Manufacturer Dialog
# ---------------------------------------------------------
class ManufacturerDialog(BaseDialog):
    def __init__(self, parent=None, data=None):
        super().__init__("master_data.dialogs.manufacturer.title", parent)
        self.data = data
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        outer_layout = QVBoxLayout(self.form_widget)
        outer_layout.setContentsMargins(5, 5, 5, 5)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        
        container = QWidget()
        main_grid = QGridLayout(container)
        main_grid.setSpacing(20)
        main_grid.setContentsMargins(20, 20, 20, 20)

        # Informations de Base
        self.basic_group = QGroupBox()
        basic_layout = QFormLayout(self.basic_group)
        basic_layout.setSpacing(12)
        
        self.name_input = QLineEdit()
        self.country_input = QLineEdit()
        self.website_input = QLineEdit()
        
        self._add_form_row(basic_layout, "master_data.dialogs.manufacturer.lbl_name", self.name_input)
        self._add_form_row(basic_layout, "master_data.dialogs.manufacturer.lbl_country", self.country_input)
        self._add_form_row(basic_layout, "master_data.dialogs.manufacturer.lbl_website", self.website_input)

        main_grid.addWidget(self.basic_group, 0, 0, 1, 2)

        # Uniformisation de la hauteur
        for widget in container.findChildren(QWidget):
            if isinstance(widget, (QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox)):
                widget.setMinimumHeight(38)

        scroll.setWidget(container)
        outer_layout.addWidget(scroll)

        if self.data:
            self.name_input.setText(self.data.get('Manuf_Name', ''))
            self.country_input.setText(self.data.get('Country_of_Origin', ''))
            self.website_input.setText(self.data.get('Website', ''))

    def retranslate_ui(self):
        self.retranslate_base_ui()
        self.basic_group.setTitle(tr("master_data.dialogs.manufacturer.grp_basic"))
        self.name_input.setPlaceholderText(tr("master_data.dialogs.manufacturer.name_placeholder"))

    def get_data(self):
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.manufacturer.err_name_required"))
            return None
        return {
            "Manuf_Name": name,
            "Country_of_Origin": self.country_input.text().strip() or None,
            "Website": self.website_input.text().strip() or None
        }


# ---------------------------------------------------------
# 3. Supplier Dialog
# ---------------------------------------------------------
class SupplierDialog(BaseDialog):
    """
    Dialog pour Ajouter/Modifier un fournisseur.
    Affiche TOUTES les informations sur une seule page bien organisée, sans onglets.
    """
    def __init__(self, parent=None, data=None):
        self.data = data
        self._group_bindings = []
        title_key = "master_data.dialogs.supplier.title_edit" if self.data else "master_data.dialogs.supplier.title_add"
        super().__init__(title_key, parent)
        
        # حجم مناسب لاستيعاب كافة الحقول براحة مع التكيف مع الشاشات الصغيرة
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            self.resize(min(960, max(540, avail.width() - 40)), min(580, max(400, avail.height() - 40)))
        else:
            self.resize(900, 560)
        self.init_ui()
        
        if self.data:
            self.populate_form()

        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        main_layout = QVBoxLayout(self.form_widget)
        main_layout.setSpacing(15)
        main_layout.setContentsMargins(15, 15, 15, 15)

        # ---------------------------------------------------------
        # ZONE 1: Général & Fiscalité (المنطقة العلوية)
        # ---------------------------------------------------------
        row1_layout = QHBoxLayout()
        
        # --- Groupe: Général ---
        grp_gen = self._create_group("master_data.dialogs.supplier.grp_general", "#2c3e50")
        grid_gen = QGridLayout(grp_gen)
        
        self.inp_name = QLineEdit()
        self.inp_contact = QLineEdit()
        
        grid_gen.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_name"), 0, 0)
        grid_gen.addWidget(self.inp_name, 0, 1)
        grid_gen.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_contact"), 1, 0)
        grid_gen.addWidget(self.inp_contact, 1, 1)
        
        row1_layout.addWidget(grp_gen, stretch=1)

        # --- Groupe: Fiscalité ---
        grp_fisc = self._create_group("master_data.dialogs.supplier.grp_fiscal", "#8e44ad")
        grid_fisc = QGridLayout(grp_fisc)
        
        self.inp_tax_id = QLineEdit()
        self.inp_rc = QLineEdit()
        
        grid_fisc.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_tax_id"), 0, 0)
        grid_fisc.addWidget(self.inp_tax_id, 0, 1)
        grid_fisc.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_rc"), 1, 0)
        grid_fisc.addWidget(self.inp_rc, 1, 1)
        
        row1_layout.addWidget(grp_fisc, stretch=1)
        main_layout.addLayout(row1_layout)

        # ---------------------------------------------------------
        # ZONE 2: Contact & Adresse (المنطقة الوسطى)
        # ---------------------------------------------------------
        row2_layout = QHBoxLayout()

        # --- Groupe: Contact ---
        grp_contact = self._create_group("master_data.dialogs.supplier.grp_contact", "#2980b9")
        grid_contact = QGridLayout(grp_contact)
        
        self.inp_phone = QLineEdit()
        self.inp_email = QLineEdit()
        self.inp_website = QLineEdit()

        grid_contact.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_phone"), 0, 0)
        grid_contact.addWidget(self.inp_phone, 0, 1)
        grid_contact.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_email"), 1, 0)
        grid_contact.addWidget(self.inp_email, 1, 1)
        grid_contact.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_website"), 2, 0)
        grid_contact.addWidget(self.inp_website, 2, 1)

        row2_layout.addWidget(grp_contact, stretch=1)

        # --- Groupe: Adresse ---
        grp_address = self._create_group("master_data.dialogs.supplier.grp_address", "#27ae60")
        grid_addr = QGridLayout(grp_address)
        
        self.inp_addr1 = QLineEdit()
        self.inp_addr2 = QLineEdit()
        self.inp_city = QLineEdit()
        self.inp_postal = QLineEdit()

        grid_addr.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_addr1"), 0, 0)
        grid_addr.addWidget(self.inp_addr1, 0, 1, 1, 3)
        grid_addr.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_addr2"), 1, 0)
        grid_addr.addWidget(self.inp_addr2, 1, 1, 1, 3)
        grid_addr.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_city"), 2, 0)
        grid_addr.addWidget(self.inp_city, 2, 1)
        grid_addr.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_postal"), 2, 2)
        grid_addr.addWidget(self.inp_postal, 2, 3)

        row2_layout.addWidget(grp_address, stretch=1)
        main_layout.addLayout(row2_layout)

        # ---------------------------------------------------------
        # ZONE 3: Banque (المنطقة السفلية)
        # ---------------------------------------------------------
        grp_bank = self._create_group("master_data.dialogs.supplier.grp_bank", "#c0392b")
        hbox_bank = QHBoxLayout(grp_bank)
        
        self.inp_bank_name = QLineEdit()
        self.inp_iban = QLineEdit()
        
        hbox_bank.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_bank_name"))
        hbox_bank.addWidget(self.inp_bank_name, 1)
        hbox_bank.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_iban"))
        hbox_bank.addWidget(self.inp_iban, 2)
        
        main_layout.addWidget(grp_bank)
        
        # دفع جميع العناصر للأعلى لتجنب التمدد العشوائي
        main_layout.addStretch()

    def _create_group(self, title_key, color):
        """دالة مساعدة لإنشاء QGroupBox بتنسيق موحد"""
        gb = QGroupBox(tr(title_key))
        gb.setStyleSheet(self._groupbox_qss(color))
        self._group_bindings.append((gb, title_key, color))
        return gb

    def retranslate_ui(self):
        self.retranslate_base_ui()
        for gb, key, color in self._group_bindings:
            gb.setTitle(tr(key))
            gb.setStyleSheet(self._groupbox_qss(color))

    def populate_form(self):
        """تعبئة الحقول بالبيانات في حالة التعديل"""
        d = self.data
        if not d: return

        self.inp_name.setText(d.get('Supplier_Name') or "")
        self.inp_contact.setText(d.get('Contact_Person') or "")
        self.inp_phone.setText(d.get('Phone') or "")
        self.inp_email.setText(d.get('Email') or "")
        self.inp_website.setText(d.get('Website') or "")
        
        self.inp_addr1.setText(d.get('Address_Line1') or "")
        self.inp_addr2.setText(d.get('Address_Line2') or "")
        self.inp_city.setText(d.get('City') or "")
        self.inp_postal.setText(str(d.get('Postal_Code') or ""))
        
        self.inp_tax_id.setText(str(d.get('Tax_ID_Number') or ""))
        self.inp_rc.setText(str(d.get('Commercial_Reg_No') or ""))
        
        self.inp_bank_name.setText(d.get('Bank_Name') or "")
        self.inp_iban.setText(d.get('Bank_Account_IBAN') or "")

    def get_data(self):
        """تجهيز البيانات للإرسال إلى قاعدة البيانات"""
        name = self.inp_name.text().strip()
        if not name:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.supplier.err_name_required"))
            return None

        # تحويل النصوص الفارغة إلى None
        def val(txt): return txt.strip() if txt.strip() else None

        return {
            "Supplier_Name": name,
            "Contact_Person": val(self.inp_contact.text()),
            "Phone": val(self.inp_phone.text()),
            "Email": val(self.inp_email.text()),
            "Website": val(self.inp_website.text()),
            
            "Address_Line1": val(self.inp_addr1.text()),
            "Address_Line2": val(self.inp_addr2.text()),
            "City": val(self.inp_city.text()),
            "Postal_Code": val(self.inp_postal.text()),
            
            "Tax_ID_Number": val(self.inp_tax_id.text()),
            "Commercial_Reg_No": val(self.inp_rc.text()),
            
            "Bank_Name": val(self.inp_bank_name.text()),
            "Bank_Account_IBAN": val(self.inp_iban.text())
        }

# ---------------------------------------------------------
# 4. Automate Dialog
# ---------------------------------------------------------
class AutomateDialog(BaseDialog):
    def __init__(self, locations_list, parent=None, data=None):
        super().__init__("master_data.dialogs.automate.title", parent)
        self.locations_list = locations_list
        self.data = data
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QFormLayout(self.form_widget)
        
        self.name_input = QLineEdit()
        self.model_input = QLineEdit()
        self.serial_input = QLineEdit()
        self.purchase_date = QDateEdit()
        self.purchase_date.setDisplayFormat("yyyy-MM-dd")
        self.purchase_date.setCalendarPopup(True)
        self.purchase_date.setDate(QDate.currentDate())
        
        self.location_combo = QComboBox()
        self.make_combo_searchable(self.location_combo)
        
        self.location_combo.addItem(tr("master_data.dialogs.automate.no_location"), None)
        for loc in self.locations_list:
            self.location_combo.addItem(loc.get('Location_Name', tr("master_data.dialogs.automate.unknown_location")), loc.get('Location_ID'))

        self._add_form_row(layout, "master_data.dialogs.automate.lbl_name", self.name_input)
        self._add_form_row(layout, "master_data.dialogs.automate.lbl_model", self.model_input)
        self._add_form_row(layout, "master_data.dialogs.automate.lbl_serial", self.serial_input)
        self._add_form_row(layout, "master_data.dialogs.automate.lbl_purchase_date", self.purchase_date)
        self._add_form_row(layout, "master_data.dialogs.automate.lbl_location", self.location_combo)

        if self.data:
            self.name_input.setText(self.data.get('Automate_Name', ''))
            self.model_input.setText(self.data.get('Model_Number', ''))
            self.serial_input.setText(self.data.get('Serial_Number', ''))
            
            d = self.data.get('Date_of_Purchase')
            if d:
                try:
                    date_obj = QDate.fromString(str(d)[:10], "yyyy-MM-dd")
                    self.purchase_date.setDate(date_obj)
                except:
                    pass

            loc_id = self.data.get('Location_ID')
            if loc_id:
                idx = self.location_combo.findData(loc_id)
                if idx >= 0:
                    self.location_combo.setCurrentIndex(idx)

    def retranslate_ui(self):
        self.retranslate_base_ui()
        if self.location_combo.count() > 0 and self.location_combo.itemData(0) is None:
            self.location_combo.setItemText(0, tr("master_data.dialogs.automate.no_location"))

    def get_data(self):
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.automate.err_name_required"))
            return None
        return {
            "Automate_Name": name,
            "Model_Number": self.model_input.text().strip() or None,
            "Serial_Number": self.serial_input.text().strip() or None,
            "Date_of_Purchase": self.purchase_date.date().toString("yyyy-MM-dd"),
            "Location_ID": self.location_combo.currentData()
        }


# ---------------------------------------------------------
# 5. Location Dialog
# ---------------------------------------------------------
class LocationDialog(BaseDialog):
    def __init__(self, location_types, parent=None, data=None, parent_name=None):
        title_key = "master_data.dialogs.location.title_new"
        title_kwargs = {}
        if data:
            title_key = "master_data.dialogs.location.title_edit"
        elif parent_name:
            title_key = "master_data.dialogs.location.title_add_under"
            title_kwargs = {"parent_name": parent_name}
            
        super().__init__(title_key, parent, title_kwargs=title_kwargs)
        self.resize(450, 250)
        self.data = data
        self.location_types = location_types
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QFormLayout(self.form_widget)
        
        self.name_input = QLineEdit()
        
        self.type_combo = QComboBox()
        self.type_combo.addItem("", None)
        for t in self.location_types:
            self.type_combo.addItem(t['Type_Name'], t['Type_ID'])
            
        # الحل: ربط النص بالقيمة الإنجليزية التي تقبلها قاعدة البيانات
        self.zone_combo = QComboBox()
        self.zone_combo.addItem("", "Room Temp")
        self.zone_combo.addItem("", "Refrigerated 2-8")
        self.zone_combo.addItem("", "Frozen -20")
        self.zone_combo.addItem("", "Deep Freeze -80")
        
        # Visibilité (Privé vs Public)
        self.visibility_combo = QComboBox()
        self.visibility_combo.addItem("", "Private")
        self.visibility_combo.addItem("", "Public")

        # Autorisation POS
        self.allow_pos_cb = QCheckBox()
        self.allow_pos_cb.setEnabled(False)

        self.visibility_combo.currentIndexChanged.connect(self._on_visibility_changed)

        self._add_form_row(layout, "master_data.dialogs.location.lbl_name", self.name_input)
        self._add_form_row(layout, "master_data.dialogs.location.lbl_type", self.type_combo)
        self._add_form_row(layout, "master_data.dialogs.location.lbl_zone", self.zone_combo)
        self._add_form_row(layout, "master_data.dialogs.location.lbl_visibility", self.visibility_combo)
        self._add_form_row(layout, "master_data.dialogs.location.lbl_pos", self.allow_pos_cb)

        if self.data:
            self.name_input.setText(self.data.get('Location_Name', ''))
            
            current_zone = self.data.get('Temperature_Zone', 'Room Temp')
            idx_zone = self.zone_combo.findData(current_zone)
            if idx_zone >= 0:
                self.zone_combo.setCurrentIndex(idx_zone)
            
            current_type_id = self.data.get('Type_ID')
            if current_type_id:
                idx_type = self.type_combo.findData(current_type_id)
                if idx_type >= 0:
                    self.type_combo.setCurrentIndex(idx_type)

            vis = self.data.get('Visibility', 'Private')
            idx_v = self.visibility_combo.findData(vis)
            if idx_v >= 0:
                self.visibility_combo.setCurrentIndex(idx_v)
            self._on_visibility_changed()
            if self.allow_pos_cb.isEnabled():
                self.allow_pos_cb.setChecked(bool(self.data.get('Allow_POS_Sales', False)))

    def retranslate_ui(self):
        self.retranslate_base_ui()
        self.name_input.setPlaceholderText(tr("master_data.dialogs.location.name_placeholder"))
        if self.type_combo.count() > 0 and self.type_combo.itemData(0) is None:
            self.type_combo.setItemText(0, tr("master_data.dialogs.location.select_type"))
        zone_labels = {
            "Room Temp": tr("master_data.dialogs.location.zone_room"),
            "Refrigerated 2-8": tr("master_data.dialogs.location.zone_fridge"),
            "Frozen -20": tr("master_data.dialogs.location.zone_frozen"),
            "Deep Freeze -80": tr("master_data.dialogs.location.zone_deep"),
        }
        for i in range(self.zone_combo.count()):
            code = self.zone_combo.itemData(i)
            if code in zone_labels:
                self.zone_combo.setItemText(i, zone_labels[code])
        vis_labels = {
            "Private": tr("master_data.dialogs.location.vis_private"),
            "Public": tr("master_data.dialogs.location.vis_public"),
        }
        for i in range(self.visibility_combo.count()):
            code = self.visibility_combo.itemData(i)
            if code in vis_labels:
                self.visibility_combo.setItemText(i, vis_labels[code])
        self.allow_pos_cb.setText(tr("master_data.dialogs.location.chk_allow_pos"))
        self.allow_pos_cb.setToolTip(tr("master_data.dialogs.location.chk_allow_pos_tip"))

    def _on_visibility_changed(self):
        is_public = self.visibility_combo.currentData() == "Public"
        self.allow_pos_cb.setEnabled(is_public)
        if not is_public:
            self.allow_pos_cb.setChecked(False)

    def get_data(self):
        name = self.name_input.text().strip()
        type_id = self.type_combo.currentData()
        zone_db_value = self.zone_combo.currentData()
        visibility = self.visibility_combo.currentData() or "Private"
        allow_pos = self.allow_pos_cb.isChecked()
        
        if not name:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.location.err_name_required"))
            return None
        
        if not type_id:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.location.err_type_required"))
            return None

        # Validation Rule: Allow_POS_Sales cannot be checked if Visibility is 'Private'
        if visibility == "Private" and allow_pos:
            QMessageBox.warning(
                self, 
                tr("master_data.dialogs.location.title_business_rule"), 
                tr("master_data.dialogs.location.err_private_pos")
            )
            return None

        return {
            "Location_Name": name,
            "Type_ID": type_id,
            "Temperature_Zone": zone_db_value,
            "Visibility": visibility,
            "Allow_POS_Sales": allow_pos
        }


# ---------------------------------------------------------
# 6. Waste Reason Dialog
# ---------------------------------------------------------
class WasteReasonDialog(BaseDialog):
    def __init__(self, parent=None, data=None):
        super().__init__("master_data.dialogs.waste_reason.title", parent)
        self.data = data
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QFormLayout(self.form_widget)
        self.reason_input = QLineEdit()
        self.is_active_chk = QCheckBox()
        self.is_active_chk.setChecked(True)

        self._add_form_row(layout, "master_data.dialogs.waste_reason.lbl_reason", self.reason_input)
        self._add_form_row(layout, "", self.is_active_chk)

        if self.data:
            self.reason_input.setText(self.data.get('Reason_Name', ''))
            self.is_active_chk.setChecked(bool(self.data.get('Is_Active', True)))

    def retranslate_ui(self):
        self.retranslate_base_ui()
        self.is_active_chk.setText(tr("master_data.dialogs.waste_reason.chk_active"))

    def get_data(self):
        reason = self.reason_input.text().strip()
        if not reason:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.waste_reason.err_reason_required"))
            return None
        return {
            "Reason_Name": reason,
            "Is_Active": self.is_active_chk.isChecked()
        }


# ---------------------------------------------------------
# 7. Product Family Dialog
# ---------------------------------------------------------
class ProductFamilyDialog(BaseDialog):
    def __init__(self, parent=None, data=None):
        super().__init__("master_data.dialogs.family.title", parent)
        self.data = data
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QFormLayout(self.form_widget)
        self.name_input = QLineEdit()
        self.desc_input = QLineEdit()
        self.split_chk = QCheckBox()
        
        self._add_form_row(layout, "master_data.dialogs.family.lbl_name", self.name_input)
        self._add_form_row(layout, "master_data.dialogs.family.lbl_desc", self.desc_input)
        self._add_form_row(layout, "master_data.dialogs.family.lbl_split", self.split_chk)

        if self.data:
            self.name_input.setText(self.data.get('Family_Name', ''))
            self.desc_input.setText(self.data.get('Description') or '')
            self.split_chk.setChecked(ProductDialog._is_truthy_flag(self.data.get('Is_Split')))

    def retranslate_ui(self):
        self.retranslate_base_ui()
        self.split_chk.setText(tr("master_data.dialogs.family.chk_split"))
        self.split_chk.setToolTip(tr("master_data.dialogs.family.chk_split_tip"))

    def get_data(self):
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.family.err_name_required"))
            return None
        return {
            "Family_Name": name,
            "Description": self.desc_input.text().strip() or None,
            "Is_Split": bool(self.split_chk.isChecked()),
        }


# ---------------------------------------------------------
# 8. Packaging Unit Dialog
# ---------------------------------------------------------
class PackagingUnitDialog(BaseDialog):
    def __init__(self, parent=None, data=None):
        super().__init__("master_data.dialogs.unit.title", parent)
        self.data = data
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QFormLayout(self.form_widget)
        self.name_input = QLineEdit()
        self.desc_input = QLineEdit()
        
        self._add_form_row(layout, "master_data.dialogs.unit.lbl_name", self.name_input)
        self._add_form_row(layout, "master_data.dialogs.unit.lbl_desc", self.desc_input)

        if self.data:
            self.name_input.setText(self.data.get('Unit_Name', ''))
            self.desc_input.setText(self.data.get('Description', ''))

    def retranslate_ui(self):
        self.retranslate_base_ui()
        self.name_input.setPlaceholderText(tr("master_data.dialogs.unit.name_placeholder"))

    def get_data(self):
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.unit.err_name_required"))
            return None
        return {
            "Unit_Name": name,
            "Description": self.desc_input.text().strip() or None
        }
    
class PartnerDialog(BaseDialog):
    """
    Dialog pour Ajouter/Modifier un partenaire.
    Affiche TOUTES les informations disponibles.
    """
    def __init__(self, parent=None, data=None):
        self.data = data # البيانات القادمة من الجدول (Dictionary)
        self._group_bindings = []
        
        title_key = "master_data.dialogs.partner.title_edit" if self.data else "master_data.dialogs.partner.title_add"
        super().__init__(title_key, parent)
        
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            self.resize(min(980, max(560, avail.width() - 40)), min(620, max(420, avail.height() - 40)))
        else:
            self.resize(960, 600)
        self.init_ui()
        
        # تعبئة البيانات إذا كنا في وضع التعديل
        if self.data:
            self.populate_form()

        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        main_layout = QVBoxLayout(self.form_widget)
        self.tabs = QTabWidget()
        main_layout.addWidget(self.tabs)
        
        self.tab_info = QWidget()
        info_layout = QVBoxLayout(self.tab_info)
        info_layout.setSpacing(15)
        info_layout.setContentsMargins(15, 15, 15, 15)
        
        # This variable points to info_layout so the rest of the code works as is
        main_layout = info_layout

        # ---------------------------------------------------------
        # ZONE 1: Identité & Fiscalité (أعلى)
        # ---------------------------------------------------------
        row1_layout = QHBoxLayout()
        
        # --- Groupe: Identité ---
        grp_identity = self._create_group("master_data.dialogs.partner.grp_identity", "#2c3e50")
        grid_id = QGridLayout(grp_identity)
        
        self.inp_name = QLineEdit()
        self.cb_type = QComboBox()
        self.cb_type.addItems(["", "", "", "", "", "", ""])
        self.cb_type.setItemData(0, "Laboratory")
        self.cb_type.setItemData(1, "Doctor")
        self.cb_type.setItemData(2, "Hospital")
        self.cb_type.setItemData(3, "Pharmacy")
        self.cb_type.setItemData(4, "CareRoom")
        self.cb_type.setItemData(5, "Clinic")
        self.cb_type.setItemData(6, "Other")
        
        self.inp_agrement = QLineEdit()

        grid_id.addWidget(self._bind_label("master_data.dialogs.partner.lbl_name"), 0, 0)
        grid_id.addWidget(self.inp_name, 0, 1, 1, 3)
        grid_id.addWidget(self._bind_label("master_data.dialogs.partner.lbl_type"), 1, 0)
        grid_id.addWidget(self.cb_type, 1, 1)
        grid_id.addWidget(self._bind_label("master_data.dialogs.partner.lbl_agrement"), 1, 2)
        grid_id.addWidget(self.inp_agrement, 1, 3)
        
        row1_layout.addWidget(grp_identity, stretch=3)

        # --- Groupe: Fiscalité ---
        grp_fiscal = self._create_group("master_data.dialogs.partner.grp_fiscal", "#8e44ad")
        grid_fiscal = QGridLayout(grp_fiscal)
        
        self.inp_tax_id = QLineEdit() # NIF
        self.inp_rc = QLineEdit()     # RC
        
        grid_fiscal.addWidget(self._bind_label("master_data.dialogs.partner.lbl_tax_id"), 0, 0)
        grid_fiscal.addWidget(self.inp_tax_id, 0, 1)
        grid_fiscal.addWidget(self._bind_label("master_data.dialogs.partner.lbl_rc"), 1, 0)
        grid_fiscal.addWidget(self.inp_rc, 1, 1)
        
        row1_layout.addWidget(grp_fiscal, stretch=2)
        main_layout.addLayout(row1_layout)

        # ---------------------------------------------------------
        # ZONE 2: Contact & Adresse (وسط)
        # ---------------------------------------------------------
        row2_layout = QHBoxLayout()

        # --- Groupe: Contact ---
        grp_contact = self._create_group("master_data.dialogs.partner.grp_contact", "#2980b9")
        grid_contact = QGridLayout(grp_contact)
        
        self.inp_contact_person = QLineEdit()
        self.inp_phone = QLineEdit()
        self.inp_email = QLineEdit()
        self.inp_website = QLineEdit()

        grid_contact.addWidget(self._bind_label("master_data.dialogs.partner.lbl_contact"), 0, 0)
        grid_contact.addWidget(self.inp_contact_person, 0, 1)
        grid_contact.addWidget(self._bind_label("master_data.dialogs.partner.lbl_phone"), 1, 0)
        grid_contact.addWidget(self.inp_phone, 1, 1)
        grid_contact.addWidget(self._bind_label("master_data.dialogs.partner.lbl_email"), 2, 0)
        grid_contact.addWidget(self.inp_email, 2, 1)
        grid_contact.addWidget(self._bind_label("master_data.dialogs.partner.lbl_website"), 3, 0)
        grid_contact.addWidget(self.inp_website, 3, 1)

        row2_layout.addWidget(grp_contact, stretch=1)

        # --- Groupe: Adresse ---
        grp_address = self._create_group("master_data.dialogs.partner.grp_address", "#27ae60")
        grid_addr = QGridLayout(grp_address)
        
        self.inp_address1 = QLineEdit()
        self.inp_address2 = QLineEdit()
        self.inp_city = QLineEdit()
        self.inp_postal_code = QLineEdit()

        grid_addr.addWidget(self._bind_label("master_data.dialogs.partner.lbl_addr1"), 0, 0)
        grid_addr.addWidget(self.inp_address1, 0, 1, 1, 3)
        grid_addr.addWidget(self._bind_label("master_data.dialogs.partner.lbl_addr2"), 1, 0)
        grid_addr.addWidget(self.inp_address2, 1, 1, 1, 3)
        grid_addr.addWidget(self._bind_label("master_data.dialogs.partner.lbl_city"), 2, 0)
        grid_addr.addWidget(self.inp_city, 2, 1)
        grid_addr.addWidget(self._bind_label("master_data.dialogs.partner.lbl_postal"), 2, 2)
        grid_addr.addWidget(self.inp_postal_code, 2, 3)

        row2_layout.addWidget(grp_address, stretch=2)
        main_layout.addLayout(row2_layout)

        # ---------------------------------------------------------
        # ZONE 3: Banque (أسفل)
        # ---------------------------------------------------------
        grp_bank = self._create_group("master_data.dialogs.partner.grp_bank", "#c0392b")
        hbox_bank = QHBoxLayout(grp_bank)
        
        self.inp_bank_name = QLineEdit()
        self.inp_iban = QLineEdit()
        
        hbox_bank.addWidget(self._bind_label("master_data.dialogs.partner.lbl_bank_name"))
        hbox_bank.addWidget(self.inp_bank_name, 1)
        hbox_bank.addWidget(self._bind_label("master_data.dialogs.partner.lbl_iban"))
        hbox_bank.addWidget(self.inp_iban, 2)
        
        main_layout.addWidget(grp_bank)
        main_layout.addStretch()
        
        self.tabs.addTab(self.tab_info, tr("master_data.dialogs.partner.tab_info"))
        
        if self.data:
            self.tab_bl = QWidget()
            self.tab_br = QWidget()
            self.tabs.addTab(self.tab_bl, tr("master_data.dialogs.partner.tab_bl"))
            self.tabs.addTab(self.tab_br, tr("master_data.dialogs.partner.tab_br"))
            self.init_transfers_tabs()

    def init_transfers_tabs(self):
        from PySide6.QtWidgets import QTableWidget, QHeaderView, QTableWidgetItem
        from PySide6.QtCore import Qt
        
        # BL
        bl_layout = QVBoxLayout(self.tab_bl)
        self.table_bl = QTableWidget(0, 3)
        self.table_bl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table_bl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table_bl.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table_bl.setAlternatingRowColors(True)
        bl_layout.addWidget(self.table_bl)
        
        # BR
        br_layout = QVBoxLayout(self.tab_br)
        self.table_br = QTableWidget(0, 3)
        self.table_br.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table_br.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table_br.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table_br.setAlternatingRowColors(True)
        br_layout.addWidget(self.table_br)
        
        try:
            manager = self.parent().manager
            with manager.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute("SELECT Transaction_Date, Total_Amount, Status, Transfer_Type FROM External_Transfer_Log WHERE Partner_ID = %s ORDER BY Transaction_Date DESC", (self.data['Partner_ID'],))
                transfers = cursor.fetchall()
            
            for t in transfers:
                raw_dt = t.get('Transaction_Date')
                date_str = raw_dt.strftime("%Y-%m-%d %H:%M") if hasattr(raw_dt, 'strftime') else str(raw_dt or "")[:16]
                amt_val = float(t.get('Total_Amount') or 0)
                row_data = [
                    date_str,
                    format_money(amt_val, 'DA'),
                    str(t.get('Status', ''))
                ]
                ttype = t.get('Transfer_Type') or 'Outbound'
                target_table = self.table_br if ttype == 'Return' else self.table_bl
                
                r = target_table.rowCount()
                target_table.insertRow(r)
                for c, val in enumerate(row_data):
                    item = QTableWidgetItem(val)
                    item.setTextAlignment(Qt.AlignCenter if c != 1 else (Qt.AlignRight | Qt.AlignVCenter))
                    if ttype == 'Return':
                        item.setForeground(Qt.magenta)
                    target_table.setItem(r, c, item)
        except Exception as e:
            import logging
            logging.error(f"Error loading transfers in dialog: {e}")

    def _create_group(self, title_key, color):
        gb = QGroupBox(tr(title_key))
        gb.setStyleSheet(self._groupbox_qss(color))
        self._group_bindings.append((gb, title_key, color))
        return gb

    def retranslate_ui(self):
        self.retranslate_base_ui()
        for gb, key, color in self._group_bindings:
            gb.setTitle(tr(key))
            gb.setStyleSheet(self._groupbox_qss(color))
        type_labels = {
            "Laboratory": tr("master_data.partners.types.Laboratory"),
            "Doctor": tr("master_data.partners.types.Doctor"),
            "Hospital": tr("master_data.partners.types.Hospital"),
            "Pharmacy": tr("master_data.partners.types.Pharmacy"),
            "CareRoom": tr("master_data.partners.types.CareRoom"),
            "Clinic": tr("master_data.partners.types.Clinic"),
            "Other": tr("master_data.partners.types.Other"),
        }
        for i in range(self.cb_type.count()):
            code = self.cb_type.itemData(i)
            if code in type_labels:
                self.cb_type.setItemText(i, type_labels[code])
        self.inp_agrement.setPlaceholderText(tr("master_data.dialogs.partner.agrement_placeholder"))
        self.tabs.setTabText(0, tr("master_data.dialogs.partner.tab_info"))
        if hasattr(self, "tab_bl"):
            idx_bl = self.tabs.indexOf(self.tab_bl)
            if idx_bl >= 0:
                self.tabs.setTabText(idx_bl, tr("master_data.dialogs.partner.tab_bl"))
        if hasattr(self, "tab_br"):
            idx_br = self.tabs.indexOf(self.tab_br)
            if idx_br >= 0:
                self.tabs.setTabText(idx_br, tr("master_data.dialogs.partner.tab_br"))
        transfer_headers = [
            tr("master_data.dialogs.partner.transfer_headers.date"),
            tr("master_data.dialogs.partner.transfer_headers.total"),
            tr("master_data.dialogs.partner.transfer_headers.status"),
        ]
        if hasattr(self, "table_bl"):
            self.table_bl.setHorizontalHeaderLabels(transfer_headers)
        if hasattr(self, "table_br"):
            self.table_br.setHorizontalHeaderLabels(transfer_headers)

    def populate_form(self):
        """
        تعبئة جميع الحقول. 
        يتم استخدام .get() مع قيمة افتراضية "" لتجنب الأخطاء إذا كانت القيمة None.
        """
        d = self.data
        if not d: return

        # 1. Identité
        self.inp_name.setText(d.get('Partner_Name') or "")
        
        # البحث عن النوع في القائمة المنسدلة
        type_code = d.get('Partner_Type', 'Laboratory')
        idx = self.cb_type.findData(type_code)
        if idx >= 0: 
            self.cb_type.setCurrentIndex(idx)
        else:
            self.cb_type.setCurrentIndex(0)

        self.inp_agrement.setText(str(d.get('Agrement_Number') or ""))

        # 2. Fiscalité
        self.inp_tax_id.setText(str(d.get('Tax_ID_Number') or ""))
        self.inp_rc.setText(str(d.get('Commercial_Reg_No') or ""))

        # 3. Contact
        self.inp_contact_person.setText(d.get('Contact_Person') or "")
        self.inp_phone.setText(d.get('Phone') or "")
        self.inp_email.setText(d.get('Email') or "")
        self.inp_website.setText(d.get('Website') or "")

        # 4. Adresse
        self.inp_address1.setText(d.get('Address_Line1') or "")
        self.inp_address2.setText(d.get('Address_Line2') or "")
        self.inp_city.setText(d.get('City') or "")
        self.inp_postal_code.setText(str(d.get('Postal_Code') or ""))

        # 5. Banque
        self.inp_bank_name.setText(d.get('Bank_Name') or "")
        self.inp_iban.setText(d.get('Bank_Account_IBAN') or "")

    def get_data(self):
        """تجهيز البيانات للإرسال إلى قاعدة البيانات"""
        name = self.inp_name.text().strip()
        if not name:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.partner.err_name_required"))
            return None

        # دالة مساعدة لتحويل النصوص الفارغة إلى None (اختياري، حسب تصميم الـ DB)
        def val(txt): return txt.strip() if txt.strip() else None

        return {
            'Partner_Name': name,
            'Partner_Type': self.cb_type.currentData(),
            'Agrement_Number': val(self.inp_agrement.text()),
            
            'Tax_ID_Number': val(self.inp_tax_id.text()),
            'Commercial_Reg_No': val(self.inp_rc.text()),
            
            'Contact_Person': val(self.inp_contact_person.text()),
            'Phone': val(self.inp_phone.text()),
            'Email': val(self.inp_email.text()),
            'Website': val(self.inp_website.text()),
            
            'Address_Line1': val(self.inp_address1.text()),
            'Address_Line2': val(self.inp_address2.text()),
            'City': val(self.inp_city.text()),
            'Postal_Code': val(self.inp_postal_code.text()),
            
            'Bank_Name': val(self.inp_bank_name.text()),
            'Bank_Account_IBAN': val(self.inp_iban.text())
        }


class ClientDialog(BaseDialog):
    """Fenêtre pour ajouter ou modifier un client."""
    def __init__(self, parent=None, data=None):
        title_key = "master_data.dialogs.client.title_edit" if data else "master_data.dialogs.client.title_add"
        super().__init__(title_key, parent)
        self.resize(500, 480)
        self.data = data
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QFormLayout(self.form_widget)

        # Badge / affichage du N° Client unique (>= 4 chiffres)
        code_row_widget = QWidget()
        code_row_layout = QHBoxLayout(code_row_widget)
        code_row_layout.setContentsMargins(0, 0, 0, 0)
        code_row_layout.setSpacing(8)

        self.lbl_client_code = QLabel()
        self.lbl_client_code.setFixedHeight(30)
        self.btn_copy_code = None
        if self.data:
            cid_val = self.data.get('Client_ID')
            c_code = self.data.get('Client_Code') or (
                generate_unique_client_code(int(cid_val)) if cid_val and int(cid_val) >= 1 else "—"
            )
            self.lbl_client_code.setText(str(c_code))
            self.lbl_client_code.setStyleSheet("""
                QLabel {
                    background-color: #E6F4F1;
                    color: #007572;
                    border: 1px solid #BCE3DC;
                    border-radius: 5px;
                    padding: 0 12px;
                    font-family: 'Consolas', monospace;
                    font-size: 13px;
                    font-weight: 800;
                }
            """)
            code_row_layout.addWidget(self.lbl_client_code)

            self.btn_copy_code = QPushButton()
            self.btn_copy_code.setFixedHeight(30)
            self.btn_copy_code.setCursor(Qt.PointingHandCursor)
            self.btn_copy_code.setStyleSheet("""
                QPushButton {
                    background-color: #F8FAFC;
                    color: #334155;
                    border: 1px solid #CBD5E1;
                    border-radius: 4px;
                    padding: 0 10px;
                    font-size: 11px;
                    font-weight: 700;
                }
                QPushButton:hover { background-color: #E2E8F0; }
            """)
            self.btn_copy_code.clicked.connect(
                lambda: QGuiApplication.clipboard().setText(self.lbl_client_code.text())
            )
            code_row_layout.addWidget(self.btn_copy_code)
            code_row_layout.addStretch()
        else:
            self.lbl_client_code.setStyleSheet("""
                QLabel {
                    background-color: #F8FAFC;
                    color: #64748B;
                    border: 1px dashed #CBD5E1;
                    border-radius: 5px;
                    padding: 0 10px;
                    font-size: 11px;
                    font-weight: 600;
                }
            """)
            code_row_layout.addWidget(self.lbl_client_code, 1)

        self._add_form_row(layout, "master_data.dialogs.client.lbl_client_code", code_row_widget)

        self.name_input = QLineEdit()
        self.contact_input = QLineEdit()
        self.phone_input = QLineEdit()
        self.email_input = QLineEdit()
        self.address_input = QLineEdit()
        self.city_input = QLineEdit()
        self.tax_id_input = QLineEdit()
        self.commercial_reg_input = QLineEdit()

        self.price_tier_combo = QComboBox()
        self.price_tier_combo.addItem("", "Prix_1")
        self.price_tier_combo.addItem("", "Prix_2")
        self.price_tier_combo.addItem("", "Prix_3")
        self.price_tier_combo.addItem("", "Prix_4")

        self.credit_limit_spin = QDoubleSpinBox()
        self.credit_limit_spin.setRange(0.0, 999999999.0)
        self.credit_limit_spin.setDecimals(2)
        self.credit_limit_spin.setSingleStep(1000.0)

        self._add_form_row(layout, "master_data.dialogs.client.lbl_name", self.name_input)
        self._add_form_row(layout, "master_data.dialogs.client.lbl_contact", self.contact_input)
        self._add_form_row(layout, "master_data.dialogs.client.lbl_phone", self.phone_input)
        self._add_form_row(layout, "master_data.dialogs.client.lbl_email", self.email_input)
        self._add_form_row(layout, "master_data.dialogs.client.lbl_address", self.address_input)
        self._add_form_row(layout, "master_data.dialogs.client.lbl_city", self.city_input)
        self._add_form_row(layout, "master_data.dialogs.client.lbl_tax_id", self.tax_id_input)
        self._add_form_row(layout, "master_data.dialogs.client.lbl_rc", self.commercial_reg_input)
        self._add_form_row(layout, "master_data.dialogs.client.lbl_price_tier", self.price_tier_combo)
        self._add_form_row(layout, "master_data.dialogs.client.lbl_credit_limit", self.credit_limit_spin)

        if self.data:
            self.name_input.setText(self.data.get('Client_Name', ''))
            self.contact_input.setText(self.data.get('Contact_Person', ''))
            self.phone_input.setText(self.data.get('Phone', ''))
            self.email_input.setText(self.data.get('Email', ''))
            self.address_input.setText(self.data.get('Address', ''))
            self.city_input.setText(self.data.get('City', ''))
            self.tax_id_input.setText(self.data.get('Tax_ID_Number', ''))
            self.commercial_reg_input.setText(self.data.get('Commercial_Reg_No', ''))
            pt = self.data.get('Price_Tier', 'Prix_1')
            idx_pt = self.price_tier_combo.findData(pt)
            if idx_pt >= 0:
                self.price_tier_combo.setCurrentIndex(idx_pt)
            self.credit_limit_spin.setValue(float(self.data.get('Credit_Limit') or 0.0))

    def retranslate_ui(self):
        self.retranslate_base_ui()
        if self.btn_copy_code is not None:
            self.btn_copy_code.setText(tr("master_data.dialogs.client.btn_copy"))
        else:
            self.lbl_client_code.setText(tr("master_data.dialogs.client.auto_code_hint"))
        self.name_input.setPlaceholderText(tr("master_data.dialogs.client.name_placeholder"))
        self.contact_input.setPlaceholderText(tr("master_data.dialogs.client.contact_placeholder"))
        self.phone_input.setPlaceholderText(tr("master_data.dialogs.client.phone_placeholder"))
        self.email_input.setPlaceholderText(tr("master_data.dialogs.client.email_placeholder"))
        self.address_input.setPlaceholderText(tr("master_data.dialogs.client.address_placeholder"))
        self.city_input.setPlaceholderText(tr("master_data.dialogs.client.city_placeholder"))
        self.tax_id_input.setPlaceholderText(tr("master_data.dialogs.client.tax_id_placeholder"))
        self.commercial_reg_input.setPlaceholderText(tr("master_data.dialogs.client.rc_placeholder"))
        tier_labels = {
            "Prix_1": tr("master_data.dialogs.client.tier_1"),
            "Prix_2": tr("master_data.dialogs.client.tier_2"),
            "Prix_3": tr("master_data.dialogs.client.tier_3"),
            "Prix_4": tr("master_data.dialogs.client.tier_4"),
        }
        for i in range(self.price_tier_combo.count()):
            code = self.price_tier_combo.itemData(i)
            if code in tier_labels:
                self.price_tier_combo.setItemText(i, tier_labels[code])
        self.credit_limit_spin.setSuffix(tr("master_data.dialogs.client.currency_suffix"))

    def get_data(self):
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.client.err_name_required"))
            return None
            
        return {
            'name': name,
            'contact_person': self.contact_input.text().strip(),
            'phone': self.phone_input.text().strip(),
            'email': self.email_input.text().strip(),
            'address': self.address_input.text().strip(),
            'city': self.city_input.text().strip(),
            'tax_id': self.tax_id_input.text().strip(),
            'commercial_reg': self.commercial_reg_input.text().strip(),
            'price_tier': self.price_tier_combo.currentData() or 'Prix_1',
            'credit_limit': self.credit_limit_spin.value()
        }


class CaisseDialog(BaseDialog):
    """Fenêtre pour ajouter ou modifier une caisse / terminal de vente."""

    def __init__(self, parent=None, data=None):
        title_key = "master_data.dialogs.caisse.title_edit" if data else "master_data.dialogs.caisse.title_add"
        super().__init__(title_key, parent)
        self.resize(460, 260)
        self.data = data
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QFormLayout(self.form_widget)
        layout.setSpacing(12)

        self.code_input = QLineEdit()
        self.code_input.setMinimumHeight(35)

        self.name_input = QLineEdit()
        self.name_input.setMinimumHeight(35)

        self.active_cb = QCheckBox()
        self.active_cb.setChecked(True)

        self._add_form_row(layout, "master_data.dialogs.caisse.lbl_code", self.code_input)
        self._add_form_row(layout, "master_data.dialogs.caisse.lbl_name", self.name_input)
        self._add_form_row(layout, "master_data.dialogs.caisse.lbl_status", self.active_cb)

        if self.data:
            self.code_input.setText(str(self.data.get('Terminal_Code', '')))
            self.name_input.setText(str(self.data.get('Terminal_Name', '')))
            self.active_cb.setChecked(bool(self.data.get('Is_Active', True)))

    def retranslate_ui(self):
        self.retranslate_base_ui()
        self.code_input.setPlaceholderText(tr("master_data.dialogs.caisse.code_placeholder"))
        self.name_input.setPlaceholderText(tr("master_data.dialogs.caisse.name_placeholder"))
        self.active_cb.setText(tr("master_data.dialogs.caisse.chk_active"))

    def get_data(self):
        code = self.code_input.text().strip().upper()
        name = self.name_input.text().strip()
        if not code or not name:
            QMessageBox.warning(self, tr("master_data.dialogs.caisse.title_required"), tr("master_data.dialogs.caisse.err_required"))
            return None

        return {
            'terminal_code': code,
            'terminal_name': name,
            'is_active': self.active_cb.isChecked()
        }

