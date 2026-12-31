# ui/widgets/settings/pdf/pdf_config_tab.py
"""
Configuration PDF modulaire pour StockLamEM :
- Paramètres généraux (format A4/A5, langue FR/AR, couleur thème, bannière, cachet magasin)
- Programmation indépendante de chaque type de bon PDF :
  PC (BON_C), PL (BON_LIVRAISON), CR (BON_CREDIT), VER (BON_VERSEMENT),
  BS (BON_SORTIE), BRG (BON_ROUGE), SAV (SAV).
"""

import copy
import os

import shiboken6
from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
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

from i18n import get_translator, is_rtl, tr
from ui.async_loader import (
    attach_loading_bar,
    is_sync_test_mode,
    run_async,
    set_loading,
)
from ui.navigation_permissions import has_permission
from ..local_settings import LocalSettingsStore
from .pdf_document_service import (
    PDF_DOC_TYPE_SPECS,
    default_doc_type_config,
    normalize_doc_language,
    normalize_paper_size,
)


class PdfConfigWidget(QWidget):
    """Panneau de configuration PDF sans champs obsolètes, avec personnalisation par type de document."""

    def __init__(self, data_manager, current_user=None, can_manage_stamps=None, local_store=None, parent=None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.current_user = current_user or getattr(data_manager, "current_user", None)
        self.local_store = local_store or LocalSettingsStore(self.current_user)
        if can_manage_stamps is None:
            self.can_manage_stamps = has_permission(self.current_user, "tab_config") or has_permission(
                self.current_user, "tab_set_pdf"
            )
        else:
            self.can_manage_stamps = bool(can_manage_stamps)

        self.clear_banner_on_save = False
        self.banner_pixmap = QPixmap()
        self.stamps = []
        self.current_stamp_id = None
        self._active_doc_type = "BON_C"
        self._loading_type_fields = False
        self._async_assets_loaded = False
        self._async_load_scheduled = False

        self.settings = self.load_settings()

        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        if is_sync_test_mode():
            self._async_load_scheduled = True
            self._load_async_assets()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._async_assets_loaded and not self._async_load_scheduled:
            self._async_load_scheduled = True
            if is_sync_test_mode():
                self._load_async_assets()
            else:
                QTimer.singleShot(0, self._deferred_load_assets)

    def _deferred_load_assets(self):
        if shiboken6.isValid(self) and not self._async_assets_loaded:
            self._load_async_assets()

    def _load_async_assets(self):
        """Load banner image bytes from disk, stamps, and DB identity fields off the GUI thread."""
        store = self.local_store
        settings_snapshot = copy.deepcopy(self.settings)
        stamp_mgr = self._shared_stamp_manager()
        cs_mgr = getattr(self.data_manager, "company_settings", None)

        def _fetch():
            img_bytes = None
            try:
                img_bytes = store.load_banner_bytes(settings_snapshot)
            except Exception:
                img_bytes = None

            stamps = []
            if stamp_mgr is not None:
                try:
                    rows = stamp_mgr.get_stamps() or []
                    if rows:
                        store.save_stamps(rows)
                        stamps = rows
                except Exception:
                    stamps = []
            if not stamps:
                try:
                    stamps = store.load_stamps() or []
                except Exception:
                    stamps = []

            general_cfg = {}
            try:
                general_cfg = store.load_general() or {}
            except Exception:
                general_cfg = {}

            db_cfg = {}
            if cs_mgr is not None and hasattr(cs_mgr, "get_settings"):
                try:
                    res = cs_mgr.get_settings() or {}
                    if isinstance(res, dict):
                        db_cfg = res
                except Exception:
                    db_cfg = {}

            return {
                "img_bytes": img_bytes,
                "stamps": stamps,
                "general_cfg": general_cfg,
                "db_cfg": db_cfg,
            }

        def _on_success(payload):
            self._async_assets_loaded = True
            img_bytes = payload.get("img_bytes")
            if img_bytes and not self.clear_banner_on_save:
                pm = QPixmap()
                pm.loadFromData(img_bytes)
                if not pm.isNull():
                    self.banner_pixmap = pm
            self.lbl_path.setText(
                tr("settings.pdf.identity.local_image_loaded")
                if not self.banner_pixmap.isNull()
                else tr("settings.pdf.identity.no_image")
            )
            self.stamps = list(payload.get("stamps") or [])
            self.refresh_stamps_combo()
            self._apply_identity_configs(payload.get("general_cfg") or {}, payload.get("db_cfg") or {})
            self.preview_widget.update()

        run_async(
            self,
            "pdf_config_assets",
            _fetch,
            _on_success,
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )

    def get_default_settings(self):
        doc_types = {k: default_doc_type_config(k) for k in PDF_DOC_TYPE_SPECS.keys()}
        return {
            "document_paper_size": "A4",
            "document_language": "fr",
            "theme_color": "#007572",
            "banner_height_cm": 3.5,
            "banner_path": "",
            "banner_placement": "header_opposite",
            "banner_img_x_cm": 0.0,
            "banner_img_y_cm": 0.0,
            "banner_img_w_cm": 4.5,
            "banner_img_h_cm": 2.2,
            "footer_y_offset_cm": 1.2,
            "footer_height_cm": 2.2,
            "footer_left_x_cm": 1.0,
            "footer_right_x_cm": 12.0,
            "footer_stamp_gap_cm": 0.3,
            "footer_stamp_area_w_cm": 5.5,
            "footer_stamp_area_h_cm": 3.0,
            "doc_types": doc_types,
        }

    def _normalize_settings(self, raw):
        cfg = self.get_default_settings()
        if isinstance(raw, dict):
            for k, v in raw.items():
                if k == "doc_types" and isinstance(v, dict):
                    for dt_key, dt_val in v.items():
                        uk = str(dt_key or "").strip().upper()
                        if uk in cfg["doc_types"] and isinstance(dt_val, dict):
                            cfg["doc_types"][uk].update(dt_val)
                elif k in cfg:
                    cfg[k] = v
        cfg["document_paper_size"] = normalize_paper_size(cfg.get("document_paper_size"))
        cfg["document_language"] = normalize_doc_language(cfg.get("document_language"))
        return cfg

    def load_settings(self):
        return self._normalize_settings(self.local_store.load_pdf(self.get_default_settings()))

    def load_stamps(self):
        manager = self._shared_stamp_manager()
        if manager is not None:
            try:
                rows = manager.get_stamps() or []
                if rows:
                    self.local_store.save_stamps(rows)
                    return rows
            except Exception:
                pass
        return self.local_store.load_stamps()

    def _shared_stamp_manager(self):
        manager = getattr(self.data_manager, "company_settings", None)
        if manager is not None and hasattr(manager, "get_stamps"):
            return manager
        return None

    @staticmethod
    def _stamp_is_active(stamp):
        return bool(stamp.get("Is_Active") or stamp.get("is_active"))

    def load_from_database(self):
        manager = getattr(self.data_manager, "company_settings", None)
        if manager is None or not hasattr(manager, "get_settings"):
            return False

        row = manager.get_settings()
        if not row:
            return False

        raw_cfg = row.get("PDF_Config_JSON")
        parsed = {}
        if isinstance(raw_cfg, dict):
            parsed = raw_cfg
        elif isinstance(raw_cfg, str) and raw_cfg.strip():
            import json
            try:
                parsed = json.loads(raw_cfg)
            except Exception:
                parsed = {}

        self.settings = self._normalize_settings(parsed)
        self.clear_banner_on_save = False
        self.banner_pixmap = QPixmap()
        raw_banner = row.get("PDF_Banner_Image")
        if raw_banner:
            banner_bytes = bytes(raw_banner)
            self.banner_pixmap.loadFromData(banner_bytes)
            self.local_store.save_banner_bytes(banner_bytes, self.settings)
        else:
            img_bytes = self.local_store.load_banner_bytes(self.settings)
            if img_bytes:
                self.banner_pixmap.loadFromData(img_bytes)

        self.stamps = self.load_stamps()
        self.apply_settings_to_ui()
        self.refresh_stamps_combo()
        self.sync_settings()
        return True

    def save_settings_to_database(self):
        manager = getattr(self.data_manager, "company_settings", None)
        if manager is None or not hasattr(manager, "update_settings"):
            raise Exception("Enregistrement en base indisponible.")
        self.sync_settings()
        payload = copy.deepcopy(self.settings)
        payload.update(self._collect_identity_payload())
        banner_bytes = None if self.clear_banner_on_save else self.local_store.load_banner_bytes(self.settings)
        if not manager.update_settings(
            payload,
            bytes(banner_bytes) if banner_bytes else None,
            clear_banner=self.clear_banner_on_save,
        ):
            raise Exception("Échec de l'enregistrement des paramètres PDF dans la base de données.")

    def init_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setSpacing(14)

        control_panel = QWidget()
        control_panel.setMinimumWidth(360)
        vbox = QVBoxLayout(control_panel)

        self.tabs = QTabWidget()
        self.tabs.tabBar().hide()
        self._form_label_bindings = []

        # ------------------------------------------------------------------
        # TAB 1 : IDENTITÉ, FORMAT, BANNIÈRE & CACHET
        # ------------------------------------------------------------------
        self._tab_branding = QScrollArea()
        self._tab_branding.setWidgetResizable(True)
        branding_content = QWidget()
        self._branding_form = QFormLayout(branding_content)

        self.cbo_paper_size = QComboBox()
        self.cbo_paper_size.setMinimumHeight(34)
        self.cbo_paper_size.addItem("A4", "A4")
        self.cbo_paper_size.addItem("A5", "A5")
        self.cbo_paper_size.currentIndexChanged.connect(self.sync_settings)

        self.cbo_doc_lang = QComboBox()
        self.cbo_doc_lang.setMinimumHeight(34)
        self.cbo_doc_lang.addItem("FR", "fr")
        self.cbo_doc_lang.addItem("AR", "ar")
        self.cbo_doc_lang.currentIndexChanged.connect(self.sync_settings)

        self._add_i18n_row(self._branding_form, self.cbo_paper_size, "settings.pdf.paper_size_label")
        self._add_i18n_row(self._branding_form, self.cbo_doc_lang, "settings.pdf.doc_lang_label")

        # Identité / Localisation / Téléphones du magasin directement modifiables ici
        self.edit_lab_name = QLineEdit()
        self.edit_lab_address = QLineEdit()
        self.edit_lab_phones = []
        self._add_i18n_row(self._branding_form, self.edit_lab_name, "settings.pdf.identity.store_name_label")
        self._add_i18n_row(self._branding_form, self.edit_lab_address, "settings.pdf.identity.store_address_label")
        for slot_idx in range(1, 5):
            p_edit = QLineEdit()
            p_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            p_edit.setAlignment(Qt.AlignLeading | Qt.AlignVCenter)
            p_edit.textChanged.connect(self._on_identity_text_changed)
            self.edit_lab_phones.append(p_edit)
            lbl_p = QLabel()
            self._branding_form.addRow(lbl_p, p_edit)
            self._form_label_bindings.append((lbl_p, f"settings.lab_info.phone_{slot_idx}_label"))
        self.edit_lab_name.textChanged.connect(self._on_identity_text_changed)
        self.edit_lab_address.textChanged.connect(self._on_identity_text_changed)

        self.btn_color = QPushButton()
        self.btn_color.clicked.connect(self.choose_color)
        self.color_preview = QFrame()
        self.color_preview.setFixedSize(56, 22)
        self._add_i18n_row(self._branding_form, self.btn_color, "settings.pdf.identity.color_label")
        self._add_i18n_row(self._branding_form, self.color_preview, "settings.pdf.identity.color_preview")

        self.btn_banner = QPushButton()
        self.btn_banner.clicked.connect(self.upload_banner)
        self.btn_clear_banner = QPushButton()
        self.btn_clear_banner.clicked.connect(self.clear_banner)
        banner_btns = QHBoxLayout()
        banner_btns.addWidget(self.btn_banner, 1)
        banner_btns.addWidget(self.btn_clear_banner)
        self.lbl_path = QLabel()
        self.lbl_path.setStyleSheet("color: #475569; font-weight: 600; font-size: 11px;")

        self.cbo_banner_placement = QComboBox()
        self.cbo_banner_placement.setMinimumHeight(32)
        self.cbo_banner_placement.addItem("", "header_opposite")
        self.cbo_banner_placement.addItem("", "top")
        self.cbo_banner_placement.currentIndexChanged.connect(self.sync_settings)

        self.sp_banner_total_h = self._create_spin(1.0, 12.0, self.settings.get("banner_height_cm", 3.5))
        self.sp_img_x = self._create_spin(-5.0, 21.0, self.settings.get("banner_img_x_cm", 0.0))
        self.sp_img_y = self._create_spin(-5.0, 10.0, self.settings.get("banner_img_y_cm", 0.0))
        self.sp_img_w = self._create_spin(0.5, 21.0, self.settings.get("banner_img_w_cm", 4.5), step=0.2)
        self.sp_img_h = self._create_spin(0.5, 12.0, self.settings.get("banner_img_h_cm", 2.2), step=0.2)

        self._add_i18n_row(self._branding_form, banner_btns, "settings.pdf.identity.banner_image_label")
        self._branding_form.addRow("", self.lbl_path)
        self._add_i18n_row(self._branding_form, self.cbo_banner_placement, "settings.pdf.identity.banner_placement_label")
        self._add_i18n_row(self._branding_form, self.sp_img_w, "settings.pdf.identity.img_w_label")
        self._add_i18n_row(self._branding_form, self.sp_img_h, "settings.pdf.identity.img_h_label")
        self._add_i18n_row(self._branding_form, self.sp_banner_total_h, "settings.pdf.identity.banner_height_label")
        self._add_i18n_row(self._branding_form, self.sp_img_x, "settings.pdf.identity.img_x_label")
        self._add_i18n_row(self._branding_form, self.sp_img_y, "settings.pdf.identity.img_y_label")

        # Cachet magasin
        self.cbo_stamps = QComboBox()
        self.cbo_stamps.setMinimumHeight(32)
        self.btn_add_stamp = QPushButton()
        self.btn_add_stamp.clicked.connect(self.add_stamp_flow)
        self.btn_activate_stamp = QPushButton()
        self.btn_activate_stamp.clicked.connect(self.activate_selected_stamp)
        self.btn_del_stamp = QPushButton()
        self.btn_del_stamp.clicked.connect(self.delete_selected_stamp)

        stamp_btns = QHBoxLayout()
        stamp_btns.addWidget(self.btn_add_stamp)
        stamp_btns.addWidget(self.btn_activate_stamp)
        stamp_btns.addWidget(self.btn_del_stamp)

        self._add_i18n_row(self._branding_form, self.cbo_stamps, "settings.pdf.stamps.saved_label")
        self._branding_form.addRow("", stamp_btns)
        for btn in (self.btn_add_stamp, self.btn_activate_stamp, self.btn_del_stamp):
            btn.setEnabled(self.can_manage_stamps)

        self._tab_branding.setWidget(branding_content)
        self.tabs.addTab(self._tab_branding, "")

        # ------------------------------------------------------------------
        # TAB 2 : PROGRAMMATION PAR TYPE DE BON (PC, PL, CR, VER, BS, BRG, SAV)
        # ------------------------------------------------------------------
        self._tab_types = QScrollArea()
        self._tab_types.setWidgetResizable(True)
        types_content = QWidget()
        self._types_form = QFormLayout(types_content)

        self.cbo_doc_type = QComboBox()
        self.cbo_doc_type.setMinimumHeight(36)
        for dt_key in PDF_DOC_TYPE_SPECS.keys():
            self.cbo_doc_type.addItem(dt_key, dt_key)
        self.cbo_doc_type.currentIndexChanged.connect(self._on_doc_type_changed)

        self.edit_type_title = QLineEdit()
        self.sp_type_title_size = QSpinBox()
        self.sp_type_title_size.setRange(7, 36)
        self.sp_type_title_size.setValue(12)
        self.sp_type_title_size.setSuffix(" pt")

        self.edit_type_badge = QLineEdit()
        self.edit_type_badge.setMaxLength(8)

        self.sp_type_badge_size = QSpinBox()
        self.sp_type_badge_size.setRange(10, 48)
        self.sp_type_badge_size.setValue(23)
        self.sp_type_badge_size.setSuffix(" pt")

        self.sp_type_reste_size = QSpinBox()
        self.sp_type_reste_size.setRange(10, 40)
        self.sp_type_reste_size.setValue(21)
        self.sp_type_reste_size.setSuffix(" pt")

        self.btn_type_color = QPushButton()
        self.btn_type_color.clicked.connect(self._choose_type_color)
        self.type_color_preview = QFrame()
        self.type_color_preview.setFixedSize(56, 22)
        type_color_row = QHBoxLayout()
        type_color_row.addWidget(self.type_color_preview)
        type_color_row.addWidget(self.btn_type_color, 1)

        self.cbo_type_paper = QComboBox()
        self.cbo_type_paper.addItem("", "")
        self.cbo_type_paper.addItem("A4", "A4")
        self.cbo_type_paper.addItem("A5", "A5")

        self.cbo_type_lang = QComboBox()
        self.cbo_type_lang.addItem("", "")
        self.cbo_type_lang.addItem("FR", "fr")
        self.cbo_type_lang.addItem("AR", "ar")

        self.chk_type_barcode = QCheckBox()
        self.chk_type_barcode_text = QCheckBox()
        self.chk_type_phone = QCheckBox()
        self.chk_type_phone.setChecked(False)
        self.chk_type_phone.setVisible(False)
        self.chk_type_addr = QCheckBox()
        self.chk_type_reste = QCheckBox()
        self.chk_type_store_stamp = QCheckBox()
        self.chk_type_client_sig = QCheckBox()
        self.edit_type_store_sig = QLineEdit()

        self.chk_phone_slots = []
        phone_slots_row = QHBoxLayout()
        for slot_idx in range(1, 5):
            chk = QCheckBox(str(slot_idx))
            chk.setChecked(True)
            chk.stateChanged.connect(self._on_type_field_changed)
            self.chk_phone_slots.append(chk)
            phone_slots_row.addWidget(chk)
        phone_slots_row.addStretch()

        self._add_i18n_row(self._types_form, self.cbo_doc_type, "settings.pdf.types.select_type")
        self._add_i18n_row(self._types_form, self.edit_type_badge, "settings.pdf.types.badge_code")
        self._add_i18n_row(self._types_form, self.sp_type_badge_size, "settings.pdf.types.badge_font_size")
        self._add_i18n_row(self._types_form, self.edit_type_title, "settings.pdf.types.custom_title")
        self._add_i18n_row(self._types_form, self.sp_type_title_size, "settings.pdf.types.title_font_size")
        self._add_i18n_row(self._types_form, type_color_row, "settings.pdf.types.accent_color")
        self._add_i18n_row(self._types_form, self.cbo_type_paper, "settings.pdf.types.paper_override")
        self._add_i18n_row(self._types_form, self.cbo_type_lang, "settings.pdf.types.lang_override")
        self._types_form.addRow(self.chk_type_barcode)
        self._types_form.addRow(self.chk_type_barcode_text)
        self._types_form.addRow(self.chk_type_addr)
        self._types_form.addRow(self.chk_type_reste)
        self._add_i18n_row(self._types_form, self.sp_type_reste_size, "settings.pdf.types.reste_font_size")
        self._types_form.addRow(self.chk_type_store_stamp)
        self._types_form.addRow(self.chk_type_client_sig)
        self._add_i18n_row(self._types_form, self.edit_type_store_sig, "settings.pdf.types.store_sig_label")
        self._add_i18n_row(self._types_form, phone_slots_row, "settings.pdf.types.company_phones_label")

        for w in (self.edit_type_title, self.edit_type_badge, self.edit_type_store_sig):
            w.textChanged.connect(self._on_type_field_changed)
        for sp in (self.sp_type_badge_size, self.sp_type_title_size, self.sp_type_reste_size):
            sp.valueChanged.connect(self._on_type_field_changed)
        for cbo in (self.cbo_type_paper, self.cbo_type_lang):
            cbo.currentIndexChanged.connect(self._on_type_field_changed)
        for chk in (
            self.chk_type_barcode,
            self.chk_type_barcode_text,
            self.chk_type_phone,
            self.chk_type_addr,
            self.chk_type_reste,
            self.chk_type_store_stamp,
            self.chk_type_client_sig,
        ):
            chk.stateChanged.connect(self._on_type_field_changed)

        self._tab_types.setWidget(types_content)
        self.tabs.addTab(self._tab_types, "")

        vbox.addWidget(self.tabs)

        # Save button (shown when embedded directly inside SettingsTab)
        self.btn_save = QPushButton()
        self.btn_save.setMinimumHeight(40)
        self.btn_save.setStyleSheet(
            "background-color: #007572; color: white; font-weight: bold; border-radius: 6px;"
        )
        self.btn_save.clicked.connect(self.save_settings)
        vbox.addWidget(self.btn_save)

        # Live Preview
        preview_panel = QWidget()
        prev_layout = QVBoxLayout(preview_panel)
        self.lbl_preview_title = QLabel()
        self.lbl_preview_title.setAlignment(Qt.AlignCenter)
        self.lbl_preview_title.setStyleSheet("font-weight: bold; font-size: 13px; color: #0F172A;")
        self.preview_widget = PdfPreviewWidget(self)
        prev_layout.addWidget(self.lbl_preview_title)
        prev_layout.addWidget(self.preview_widget, 1)

        main_layout.addWidget(control_panel, 2)
        main_layout.addWidget(preview_panel, 3)
        self._loading_bar = attach_loading_bar(self)

        self.apply_settings_to_ui(include_db=False)
        self.refresh_stamps_combo()
        self._load_doc_type_fields(self._active_doc_type)


    def _add_i18n_row(self, form_layout, field_or_layout, label_key):
        lbl = QLabel()
        form_layout.addRow(lbl, field_or_layout)
        self._form_label_bindings.append((lbl, label_key))
        return lbl

    def _create_spin(self, min_val, max_val, default_val, step=0.2):
        sp = QDoubleSpinBox()
        sp.setRange(min_val, max_val)
        sp.setSingleStep(step)
        sp.setValue(float(default_val))
        sp.valueChanged.connect(self.sync_settings)
        return sp

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.tabs.setTabText(0, tr("settings.pdf.tabs.identity"))
        self.tabs.setTabText(1, tr("settings.pdf.tabs.doc_types"))
        self.btn_save.setText(tr("common.save"))
        self.lbl_preview_title.setText(tr("settings.pdf.preview_title"))

        for lbl, key in self._form_label_bindings:
            lbl.setText(tr(key))

        self.edit_lab_name.setPlaceholderText(tr("settings.pdf.identity.store_name_placeholder"))
        self.edit_lab_address.setPlaceholderText(tr("settings.pdf.identity.store_address_placeholder"))
        for p_edit in self.edit_lab_phones:
            p_edit.setPlaceholderText(tr("settings.pdf.identity.store_phone_placeholder"))

        self.btn_color.setText(tr("settings.pdf.identity.btn_choose_color"))
        self.btn_banner.setText(tr("settings.pdf.identity.btn_upload_banner"))
        self.btn_clear_banner.setText(tr("settings.pdf.identity.btn_clear_banner"))
        self.lbl_path.setText(
            tr("settings.pdf.identity.local_image_loaded")
            if not self.banner_pixmap.isNull()
            else tr("settings.pdf.identity.no_image")
        )
        self.cbo_banner_placement.setItemText(0, tr("settings.pdf.identity.banner_placement_header_opposite"))
        self.cbo_banner_placement.setItemText(1, tr("settings.pdf.identity.banner_placement_top"))

        self.btn_add_stamp.setText(tr("settings.pdf.stamps.btn_add"))
        self.btn_activate_stamp.setText(tr("settings.pdf.stamps.btn_activate"))
        self.btn_del_stamp.setText(tr("settings.pdf.stamps.btn_delete"))

        # Translate document type selector labels
        self.cbo_doc_type.blockSignals(True)
        for i in range(self.cbo_doc_type.count()):
            dt_key = self.cbo_doc_type.itemData(i)
            badge = PDF_DOC_TYPE_SPECS.get(dt_key, {}).get("badge", dt_key)
            self.cbo_doc_type.setItemText(i, f"[{badge}]  {tr(f'settings.pdf.types.name_{dt_key}')}")
        self.cbo_doc_type.blockSignals(False)

        self.cbo_type_paper.setItemText(0, tr("settings.pdf.types.inherit_global"))
        self.cbo_type_lang.setItemText(0, tr("settings.pdf.types.inherit_global"))
        self.btn_type_color.setText(tr("settings.pdf.identity.btn_choose_color"))

        self.chk_type_barcode.setText(tr("settings.pdf.types.chk_barcode"))
        self.chk_type_barcode_text.setText(tr("settings.pdf.types.chk_barcode_text"))
        self.chk_type_phone.setText(tr("settings.pdf.types.chk_phone"))
        self.chk_type_addr.setText(tr("settings.pdf.types.chk_addr"))
        self.chk_type_reste.setText(tr("settings.pdf.types.chk_reste"))
        self.chk_type_store_stamp.setText(tr("settings.pdf.types.chk_store_stamp"))
        self.chk_type_client_sig.setText(tr("settings.pdf.types.chk_client_sig"))
        self.edit_type_title.setPlaceholderText(tr("settings.pdf.types.title_placeholder"))
        self.edit_type_store_sig.setPlaceholderText(tr("settings.pdf.types.store_sig_placeholder"))

    def apply_settings_to_ui(self, include_db: bool = True):
        idx_p = self.cbo_paper_size.findData(normalize_paper_size(self.settings.get("document_paper_size")))
        if idx_p >= 0:
            self.cbo_paper_size.blockSignals(True)
            self.cbo_paper_size.setCurrentIndex(idx_p)
            self.cbo_paper_size.blockSignals(False)

        idx_d = self.cbo_doc_lang.findData(normalize_doc_language(self.settings.get("document_language")))
        if idx_d >= 0:
            self.cbo_doc_lang.blockSignals(True)
            self.cbo_doc_lang.setCurrentIndex(idx_d)
            self.cbo_doc_lang.blockSignals(False)

        idx_bp = self.cbo_banner_placement.findData(str(self.settings.get("banner_placement") or "header_opposite"))
        if idx_bp >= 0:
            self.cbo_banner_placement.blockSignals(True)
            self.cbo_banner_placement.setCurrentIndex(idx_bp)
            self.cbo_banner_placement.blockSignals(False)

        t_col = str(self.settings.get("theme_color") or "#007572")
        self.color_preview.setStyleSheet(f"background-color: {t_col}; border: 1px solid #94A3B8;")

        for sp, key in (
            (self.sp_banner_total_h, "banner_height_cm"),
            (self.sp_img_x, "banner_img_x_cm"),
            (self.sp_img_y, "banner_img_y_cm"),
            (self.sp_img_w, "banner_img_w_cm"),
            (self.sp_img_h, "banner_img_h_cm"),
        ):
            sp.blockSignals(True)
            sp.setValue(float(self.settings.get(key) or 0.0))
            sp.blockSignals(False)

        self._load_doc_type_fields(self._active_doc_type)
        if include_db:
            self._load_identity_fields()
        else:
            general_cfg = self.local_store.load_general() or {}
            self._apply_identity_configs(general_cfg, {})

    def _apply_identity_configs(self, general_cfg: dict, db_cfg: dict):
        lab_name = str(
            general_cfg.get("lab_name")
            or db_cfg.get("Company_Name")
            or db_cfg.get("lab_name")
            or ""
        ).strip()
        lab_addr = str(
            general_cfg.get("lab_address")
            or db_cfg.get("Address")
            or db_cfg.get("lab_address")
            or ""
        ).strip()

        self._loading_type_fields = True
        try:
            self.edit_lab_name.setText(lab_name)
            self.edit_lab_address.setText(lab_addr)
            for idx, p_edit in enumerate(self.edit_lab_phones, start=1):
                val = str(
                    general_cfg.get(f"lab_phone_{idx}")
                    or (general_cfg.get("lab_phone") if idx == 1 else "")
                    or db_cfg.get(f"lab_phone_{idx}")
                    or db_cfg.get(f"Phone_{idx}")
                    or (db_cfg.get("Phone") if idx == 1 else "")
                    or ""
                ).strip()
                p_edit.setText(val)
        finally:
            self._loading_type_fields = False
        self._refresh_phone_slot_labels()

    def _load_identity_fields(self):
        general_cfg = self.local_store.load_general() or {}
        db_cfg = {}
        manager = getattr(self.data_manager, "company_settings", None)
        if manager is not None and hasattr(manager, "get_settings"):
            try:
                res = manager.get_settings() or {}
                if isinstance(res, dict):
                    db_cfg = res
            except Exception:
                db_cfg = {}
        self._apply_identity_configs(general_cfg, db_cfg)

    def _collect_identity_payload(self) -> dict:
        p1, p2, p3, p4 = [e.text().strip() for e in self.edit_lab_phones]
        phones = [p for p in (p1, p2, p3, p4) if p]
        return {
            "lab_name": self.edit_lab_name.text().strip(),
            "lab_address": self.edit_lab_address.text().strip(),
            "lab_phone_1": p1,
            "lab_phone_2": p2,
            "lab_phone_3": p3,
            "lab_phone_4": p4,
            "lab_phone": phones[0] if phones else "",
            "lab_phones": phones,
        }

    def _refresh_phone_slot_labels(self):
        for idx, chk in enumerate(self.chk_phone_slots, start=1):
            p_val = self.edit_lab_phones[idx - 1].text().strip() if idx - 1 < len(self.edit_lab_phones) else ""
            chk.setText(f"{idx}" + (f" ({p_val})" if p_val else ""))

    def _on_identity_text_changed(self):
        if self._loading_type_fields:
            return
        self._refresh_phone_slot_labels()
        self.settings.update(self._collect_identity_payload())
        self.preview_widget.update()

    def _on_doc_type_changed(self):
        dt_key = self.cbo_doc_type.currentData()
        if dt_key:
            self._active_doc_type = dt_key
            self._load_doc_type_fields(dt_key)
            self.preview_widget.update()

    def _load_doc_type_fields(self, dt_key):
        self._loading_type_fields = True
        try:
            cfg = self.settings.get("doc_types", {}).get(dt_key) or default_doc_type_config(dt_key)
            self.edit_type_title.setText(str(cfg.get("title") or ""))
            self.sp_type_title_size.setValue(int(cfg.get("title_font_size") or 12))
            self.edit_type_badge.setText(str(cfg.get("badge_code") or PDF_DOC_TYPE_SPECS.get(dt_key, {}).get("badge", "")))
            self.sp_type_badge_size.setValue(int(cfg.get("badge_font_size") or 23))
            self.sp_type_reste_size.setValue(int(cfg.get("reste_font_size") or 21))
            col = str(cfg.get("accent_color") or self.settings.get("theme_color") or "#007572")
            self.type_color_preview.setStyleSheet(f"background-color: {col}; border: 1px solid #94A3B8;")

            idx_p = self.cbo_type_paper.findData(str(cfg.get("paper_size") or ""))
            self.cbo_type_paper.setCurrentIndex(max(0, idx_p))
            idx_l = self.cbo_type_lang.findData(str(cfg.get("doc_language") or ""))
            self.cbo_type_lang.setCurrentIndex(max(0, idx_l))

            self.chk_type_barcode.setChecked(bool(cfg.get("show_barcode", True)))
            self.chk_type_barcode_text.setChecked(bool(cfg.get("show_barcode_text", False)))
            self.chk_type_phone.setChecked(False)
            self.chk_type_addr.setChecked(bool(cfg.get("show_delivery_address", True)))
            self.chk_type_reste.setChecked(bool(cfg.get("show_reste_prominent", True)))
            self.chk_type_store_stamp.setChecked(bool(cfg.get("show_store_stamp", True)))
            self.chk_type_client_sig.setChecked(bool(cfg.get("show_client_signature", False)))
            self.edit_type_store_sig.setText(str(cfg.get("store_sign_label") or ""))
            slots = cfg.get("company_phone_slots")
            if not isinstance(slots, list):
                slots = [1, 2, 3, 4]
            for idx, chk in enumerate(self.chk_phone_slots, start=1):
                chk.setChecked(idx in slots)
            self._refresh_phone_slot_labels()
        finally:
            self._loading_type_fields = False

    def _on_type_field_changed(self):
        if self._loading_type_fields:
            return
        dt_key = self._active_doc_type
        dt_map = self.settings.setdefault("doc_types", {})
        cur = dt_map.setdefault(dt_key, default_doc_type_config(dt_key))
        cur["title"] = self.edit_type_title.text().strip()
        cur["title_font_size"] = self.sp_type_title_size.value()
        cur["badge_code"] = self.edit_type_badge.text().strip().upper() or PDF_DOC_TYPE_SPECS.get(dt_key, {}).get(
            "badge", ""
        )
        cur["badge_font_size"] = self.sp_type_badge_size.value()
        cur["reste_font_size"] = self.sp_type_reste_size.value()
        cur["paper_size"] = str(self.cbo_type_paper.currentData() or "")
        cur["doc_language"] = str(self.cbo_type_lang.currentData() or "")
        cur["show_barcode"] = self.chk_type_barcode.isChecked()
        cur["show_barcode_text"] = self.chk_type_barcode_text.isChecked()
        cur["show_client_phone"] = False
        cur["show_delivery_address"] = self.chk_type_addr.isChecked()
        cur["show_reste_prominent"] = self.chk_type_reste.isChecked()
        cur["show_store_stamp"] = self.chk_type_store_stamp.isChecked()
        cur["show_client_signature"] = self.chk_type_client_sig.isChecked()
        cur["store_sign_label"] = self.edit_type_store_sig.text().strip()
        cur["company_phone_slots"] = [
            idx for idx, chk in enumerate(self.chk_phone_slots, start=1) if chk.isChecked()
        ]
        self.preview_widget.update()

    def _choose_type_color(self):
        dt_key = self._active_doc_type
        cur = self.settings.get("doc_types", {}).get(dt_key, {}).get("accent_color") or self.settings.get("theme_color", "#007572")
        color = QColorDialog.getColor(QColor(cur), self)
        if color.isValid():
            hex_c = color.name()
            self.settings.setdefault("doc_types", {}).setdefault(dt_key, default_doc_type_config(dt_key))["accent_color"] = hex_c
            self.type_color_preview.setStyleSheet(f"background-color: {hex_c}; border: 1px solid #94A3B8;")
            self.preview_widget.update()

    def choose_color(self):
        color = QColorDialog.getColor(QColor(self.settings.get("theme_color", "#007572")), self)
        if color.isValid():
            self.settings["theme_color"] = color.name()
            self.color_preview.setStyleSheet(f"background-color: {color.name()}; border: 1px solid #94A3B8;")
            self.preview_widget.update()

    def upload_banner(self):
        path, _ = QFileDialog.getOpenFileName(
            self, tr("settings.pdf.identity.choose_banner_title"), "", "Images (*.png *.jpg *.jpeg *.bmp)"
        )
        if path:
            self.settings["banner_path"] = path
            self.clear_banner_on_save = False
            self.banner_pixmap.load(path)
            self.lbl_path.setText(os.path.basename(path))
            self.preview_widget.update()

    def clear_banner(self):
        self.settings["banner_path"] = ""
        self.clear_banner_on_save = True
        self.banner_pixmap = QPixmap()
        self.lbl_path.setText(tr("settings.pdf.identity.no_image"))
        self.preview_widget.update()

    def refresh_stamps_combo(self):
        self.cbo_stamps.clear()
        for s in self.stamps:
            sid = s.get("Stamp_ID") or s.get("id")
            name = s.get("Stamp_Name") or s.get("name") or f"Cachet #{sid}"
            active = " ✓" if self._stamp_is_active(s) else ""
            self.cbo_stamps.addItem(f"{name}{active}", sid)

    def add_stamp_flow(self):
        if not self.can_manage_stamps:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, tr("settings.pdf.stamps.choose_title"), "", "Images (*.png *.jpg *.jpeg *.bmp)"
        )
        if not path:
            return
        name, ok = QInputDialog.getText(
            self, tr("settings.pdf.stamps.name_title"), tr("settings.pdf.stamps.name_prompt"), text=os.path.splitext(os.path.basename(path))[0]
        )
        if not ok or not name.strip():
            return
        with open(path, "rb") as f:
            raw = f.read()
        manager = self._shared_stamp_manager()
        if manager is not None and hasattr(manager, "add_stamp"):
            manager.add_stamp(name.strip(), raw, make_active=True)
        else:
            self.local_store.add_stamp(name.strip(), raw, make_active=True)
        self.stamps = self.load_stamps()
        self.refresh_stamps_combo()
        self.preview_widget.update()

    def activate_selected_stamp(self):
        sid = self.cbo_stamps.currentData()
        if sid is None:
            return
        manager = self._shared_stamp_manager()
        if manager is not None and hasattr(manager, "set_active_stamp"):
            manager.set_active_stamp(sid)
        else:
            self.local_store.set_active_stamp(sid)
        self.stamps = self.load_stamps()
        self.refresh_stamps_combo()
        self.preview_widget.update()

    def delete_selected_stamp(self):
        sid = self.cbo_stamps.currentData()
        if sid is None:
            return
        manager = self._shared_stamp_manager()
        if manager is not None and hasattr(manager, "delete_stamp"):
            manager.delete_stamp(sid)
        else:
            self.local_store.delete_stamp(sid)
        self.stamps = self.load_stamps()
        self.refresh_stamps_combo()
        self.preview_widget.update()

    def sync_settings(self):
        self.settings["document_paper_size"] = normalize_paper_size(self.cbo_paper_size.currentData())
        self.settings["document_language"] = normalize_doc_language(self.cbo_doc_lang.currentData())
        self.settings["banner_placement"] = str(self.cbo_banner_placement.currentData() or "header_opposite")
        self.settings["banner_height_cm"] = self.sp_banner_total_h.value()
        self.settings["banner_img_x_cm"] = self.sp_img_x.value()
        self.settings["banner_img_y_cm"] = self.sp_img_y.value()
        self.settings["banner_img_w_cm"] = self.sp_img_w.value()
        self.settings["banner_img_h_cm"] = self.sp_img_h.value()
        if hasattr(self, "edit_lab_name"):
            self.settings.update(self._collect_identity_payload())
        self._on_type_field_changed()
        self.preview_widget.update()

    def save_settings(self):
        self.sync_settings()
        identity = self._collect_identity_payload()
        general_cfg = self.local_store.load_general() or {}
        general_cfg.update(identity)
        self.local_store.save_general(general_cfg)

        banner_bytes = None
        banner_path = self.settings.get("banner_path") or ""
        if (
            not self.clear_banner_on_save
            and banner_path
            and os.path.exists(banner_path)
            and os.path.abspath(banner_path) != os.path.abspath(self.local_store.banner_path)
        ):
            try:
                with open(banner_path, "rb") as handle:
                    banner_bytes = handle.read()
            except OSError:
                banner_bytes = None
        self.local_store.save_pdf(
            self.settings,
            banner_bytes=banner_bytes,
            clear_banner=self.clear_banner_on_save,
        )
        self.clear_banner_on_save = False
        try:
            if getattr(self.data_manager, "company_settings", None) is not None:
                self.save_settings_to_database()
        except Exception:
            pass
        if isinstance(self.parent(), QWidget) and self.parent().__class__.__name__ == "SettingsTab":
            QMessageBox.information(self, tr("common.success"), tr("settings.pdf.saved_ok"))


class PdfPreviewWidget(QWidget):
    """Aperçu en direct du type de bon PDF sélectionné (bannière pleine largeur, grand badge type, Reste géant)."""

    def __init__(self, parent_tab: PdfConfigWidget):
        super().__init__(parent_tab)
        self.parent_tab = parent_tab
        self.setMinimumSize(420, 560)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        s = self.parent_tab.settings
        dt_key = self.parent_tab._active_doc_type
        dt_cfg = s.get("doc_types", {}).get(dt_key) or default_doc_type_config(dt_key)
        paper = normalize_paper_size(dt_cfg.get("paper_size") or s.get("document_paper_size"))
        lang = normalize_doc_language(dt_cfg.get("doc_language") or s.get("document_language"))
        accent = QColor(str(dt_cfg.get("accent_color") or s.get("theme_color") or "#007572"))

        page_w_cm, page_h_cm = (14.8, 21.0) if paper == "A5" else (21.0, 29.7)
        margin_px = 18
        avail_w = max(100, self.width() - 2 * margin_px)
        avail_h = max(100, self.height() - 2 * margin_px)
        scale = min(avail_w / page_w_cm, avail_h / page_h_cm)

        pw = page_w_cm * scale
        ph = page_h_cm * scale
        px0 = (self.width() - pw) / 2.0
        py0 = (self.height() - ph) / 2.0

        # Page shadow & sheet
        painter.fillRect(QRectF(px0 + 4, py0 + 4, pw, ph), QColor("#CBD5E1"))
        painter.fillRect(QRectF(px0, py0, pw, ph), Qt.white)
        painter.setPen(QPen(QColor("#94A3B8"), 1))
        painter.drawRect(QRectF(px0, py0, pw, ph))

        inner_pad = 0.7 * scale
        cx = px0 + inner_pad
        cy = py0 + inner_pad
        cw = pw - 2 * inner_pad

        # Optional banner placement: "top" above header vs "header_opposite" inside header opposite title
        banner_placement = str(s.get("banner_placement") or "header_opposite").strip().lower()
        has_img = not self.parent_tab.banner_pixmap.isNull()
        if has_img and banner_placement == "top":
            bh = min(float(s.get("banner_height_cm", 3.5)) * scale, ph * 0.22)
            scaled_top = self.parent_tab.banner_pixmap.scaled(
                max(10, int(pw)), max(10, int(bh)), Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            tx_img = px0 + max(0.0, (pw - scaled_top.width()) / 2.0)
            painter.drawPixmap(int(tx_img), int(py0), scaled_top)
            cy = py0 + scaled_top.height() + 0.3 * scale

        # Big Type Badge & Title sizes (measure before drawing header so frame grows cleanly)
        badge = str(dt_cfg.get("badge_code") or PDF_DOC_TYPE_SPECS.get(dt_key, {}).get("badge", "PC")).upper()
        badge_pt = int(dt_cfg.get("badge_font_size") or 23)
        badge_font = QFont("Arial", max(8, int(badge_pt * 0.48 * (scale / 25.0))), QFont.Bold)
        badge_fm = QFontMetricsF(badge_font)
        badge_w = max(cw * 0.16, min(cw * 0.40, badge_fm.horizontalAdvance(badge) + 14))

        title_pt = int(dt_cfg.get("title_font_size") or 12)
        title_font = QFont("Arial", max(6, int(title_pt * 0.55 * (scale / 25.0))), QFont.Bold)
        title_fm = QFontMetricsF(title_font)
        badge_h = max(1.15 * scale, badge_fm.height() + 8, title_fm.height() + 8)

        opp_max_w = min(cw * 0.44, max(0.8 * scale, float(s.get("banner_img_w_cm", 4.5) or 4.5) * scale))
        opp_max_h = min(ph * 0.16, max(0.6 * scale, float(s.get("banner_img_h_cm", 2.2) or 2.2) * scale))
        opp_scaled = QPixmap()
        if has_img and banner_placement != "top":
            opp_scaled = self.parent_tab.banner_pixmap.scaled(
                max(10, int(opp_max_w)), max(10, int(opp_max_h)), Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
        opp_h = opp_scaled.height() if not opp_scaled.isNull() else opp_max_h

        bc_h = 1.1 * scale
        min_hdr_h = (badge_h + 12 + bc_h + 6) if dt_cfg.get("show_barcode", True) else (badge_h + 16)
        if not opp_scaled.isNull():
            min_hdr_h = max(min_hdr_h, opp_h + 14)
        hdr_h = max(3.2 * scale, min_hdr_h)

        # Full-width top header box
        painter.fillRect(QRectF(cx, cy, cw, hdr_h), Qt.white)
        painter.setPen(QPen(QColor("#CBD5E1"), 1))
        painter.drawRect(QRectF(cx, cy, cw, hdr_h))
        painter.fillRect(QRectF(cx, cy, cw, 3), accent)

        # Opposite-side bon image inside header (when placement != 'top') preserving aspect ratio
        if not opp_scaled.isNull():
            ox = (cx + cw - opp_scaled.width() - 6) if lang == "ar" else (cx + 6)
            oy = cy + 8
            painter.drawPixmap(int(ox), int(oy), opp_scaled)

        bx = cx + 4 if lang == "ar" else cx + cw - badge_w - 4
        painter.fillRect(QRectF(bx, cy + 6, badge_w, badge_h), QColor("#F8FAFC"))
        painter.setPen(QPen(accent, 1.5))
        painter.drawRect(QRectF(bx, cy + 6, badge_w, badge_h))
        painter.setFont(badge_font)
        painter.drawText(QRectF(bx + 2, cy + 6, badge_w - 4, badge_h), Qt.AlignCenter, badge)

        # Title bar (shrinks gracefully if badge_w grew)
        title_w = max(cw * 0.16, cw * 0.50 - badge_w - 2)
        tx = bx + badge_w + 2 if lang == "ar" else bx - title_w - 2
        title_txt = str(dt_cfg.get("title") or "").strip() or badge
        painter.fillRect(QRectF(tx, cy + 6, title_w, badge_h), accent)
        painter.setPen(Qt.white)
        painter.setFont(title_font)
        painter.drawText(QRectF(tx + 3, cy + 6, title_w - 6, badge_h), Qt.AlignCenter | Qt.TextWordWrap, title_txt)

        # Clean Barcode (no N° bon under barcode unless show_barcode_text)
        if dt_cfg.get("show_barcode", True):
            bc_x = cx + 8 if lang == "ar" else cx + cw * 0.54
            bc_y = cy + badge_h + 12
            bc_w = cw * 0.42
            painter.setPen(QPen(QColor("#0F172A"), 1.2))
            for i in range(18):
                bar_x = bc_x + (i * (bc_w / 18.0))
                painter.drawLine(int(bar_x), int(bc_y), int(bar_x), int(bc_y + bc_h * 0.72))
            if dt_cfg.get("show_barcode_text", False):
                painter.setFont(QFont("Arial", 7))
                painter.drawText(QRectF(bc_x, bc_y + bc_h * 0.72, bc_w, 12), Qt.AlignCenter, "3-PL-2600001")

        # Articles table placeholder
        tbl_y = cy + hdr_h + 0.5 * scale
        tbl_h = ph * 0.28
        painter.fillRect(QRectF(cx, tbl_y, cw, 0.7 * scale), accent)
        painter.setPen(QPen(QColor("#CBD5E1"), 1))
        painter.drawRect(QRectF(cx, tbl_y, cw, tbl_h))

        # Big RESTE À PAYER box - expand frame to fit enlarged font cleanly
        cur_y = tbl_y + tbl_h + 0.5 * scale
        if dt_cfg.get("show_reste_prominent", True):
            reste_pt = int(dt_cfg.get("reste_font_size") or 21)
            reste_font = QFont("Arial", max(8, int(reste_pt * 0.45 * (scale / 25.0))), QFont.Bold)
            reste_fm = QFontMetricsF(reste_font)
            reste_lbl = "الباقي للدفع : 45 000,00 دج" if lang == "ar" else "RESTE À PAYER : 45 000,00 DA"
            needed_w = reste_fm.horizontalAdvance(reste_lbl) + 20
            reste_w = min(cw, max(cw * 0.68, needed_w))
            reste_flags = Qt.AlignCenter | (Qt.TextWordWrap if needed_w > cw else 0)
            text_bounds = reste_fm.boundingRect(QRectF(0, 0, max(20.0, reste_w - 14), 1000), reste_flags, reste_lbl)
            reste_h = max(1.45 * scale, text_bounds.height() + 14)
            reste_x = cx if lang == "ar" else cx + cw - reste_w
            painter.fillRect(QRectF(reste_x, cur_y, reste_w, reste_h), QColor("#FEF2F2"))
            painter.setPen(QPen(QColor("#DC2626"), 1.5))
            painter.drawRect(QRectF(reste_x, cur_y, reste_w, reste_h))
            painter.setFont(reste_font)
            painter.drawText(QRectF(reste_x + 7, cur_y + 4, reste_w - 14, reste_h - 8), reste_flags, reste_lbl)
            cur_y += reste_h + 0.5 * scale

        # Store signature ONLY (no client signature by default)
        if dt_cfg.get("show_store_stamp", True):
            sig_lbl = str(dt_cfg.get("store_sign_label") or "").strip() or (
                "ختم وتوقيع المحل" if lang == "ar" else "Cachet & Signature Magasin"
            )
            painter.setPen(QColor("#0F172A"))
            painter.setFont(QFont("Arial", 8, QFont.Bold))
            sx = cx + cw * 0.55 if lang == "ar" else cx + 6
            painter.drawText(QRectF(sx, cur_y, cw * 0.42, 18), Qt.AlignCenter, sig_lbl)
