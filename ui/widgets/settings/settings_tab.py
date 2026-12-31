# ui/widgets/settings/settings_tab.py

import os
import logging
try:
    import win32print
except ImportError:
    win32print = None
import shiboken6
from PySide6.QtWidgets import (
                               QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QGroupBox, QFormLayout, QSpinBox, QMessageBox, QTabWidget,
                               QComboBox, QTextEdit, QFrame,
)
from PySide6.QtCore import Qt, QTimer
import sys
from dotenv import dotenv_values

from i18n import (
    DEFAULT_LANGUAGE,
    get_available_languages,
    get_language,
    get_translator,
    is_rtl,
    save_startup_language,
    set_language,
    tr,
)
from ui.async_loader import (
    attach_loading_bar,
    is_sync_test_mode,
    run_async,
    set_loading,
)

from .local_settings import LocalSettingsStore
from .lab_info_tab import LabInfoTab
from .auto_backup_tab import AutoBackupTab


class _LazyTabHost(QWidget):
    """Lightweight placeholder container that imports & builds its real tab on first display or attribute access."""

    def __init__(self, factory, parent=None):
        super().__init__(parent)
        self._factory = factory
        self._child = None
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)

    @property
    def is_built(self) -> bool:
        return self._child is not None

    def ensure_built(self):
        if self._child is None:
            child = self._factory()
            self._child = child
            self._layout.addWidget(child)
        return self._child

    def showEvent(self, event):
        super().showEvent(event)
        self.ensure_built()

    def __getattr__(self, name):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        child = self.ensure_built()
        return getattr(child, name)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[logging.StreamHandler(sys.stdout)]
)

def get_external_path(filename):
    """توحيد مسار الحفظ ليتطابق بنسبة 100% مع مسارات البرنامج الرئيسية"""
    if hasattr(sys, '_MEIPASS'):
        base_path = os.path.dirname(sys.executable)
    else:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, filename)

ENV_FILE = get_external_path(".env")

class SettingsTab(QWidget):
    def __init__(self, data_manager, current_user=None, can_manage_stamps=None, local_store=None):
        super().__init__()
        self.data_manager = data_manager
        self.current_user = current_user or getattr(data_manager, "current_user", None)
        self.can_manage_stamps = (
            bool(can_manage_stamps)
            if can_manage_stamps is not None
            else bool(getattr(data_manager, "can_manage_stamps", False))
        )
        self.local_store = local_store or LocalSettingsStore(self.current_user)
        self.config_file = self.local_store.general_path
        self.pdf_config_dialog = None

        # Paramètres par défaut
        self.settings = {
            "language": get_language(),
            "lab_name": "Laboratoire Algérie",
            "lab_address": "Alger, Algérie",
            "expiry_warning_days": 30,
            "low_stock_threshold": 5,

            # --- Auto Backup Settings ---
            "auto_backup_enabled": False,
            "auto_backup_interval": 60.0,
            "auto_backup_password": "",
            "backup_paths": [],

            "db_host": "127.0.0.1",
            "db_port": 3306,
            "db_user": "root",
            "db_password": "root",
            "db_name": "Lab_Inventory_Enterprise_DB",

            "flask_env": "development",
            "secret_key": "change_me_key",
            "max_content_length": 16777216,

            "selected_printer": "",
            "selected_receipt_printer": "",
            "label_width": 50,
            "label_height": 30,
            "gap": 2
        }

        self.load_settings()
        self.load_database_settings_from_env()
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        main_layout = QVBoxLayout(self)

        # --- Barre supérieure de sélection de langue (accessible à tout utilisateur Paramètres) ---
        self.lang_bar = QFrame()
        self.lang_bar.setObjectName("LanguageSelectorBar")
        self.lang_bar.setStyleSheet(
            "QFrame#LanguageSelectorBar { background-color: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 8px; }"
            "QFrame#LanguageSelectorBar QLabel { border: none; background: transparent; }"
        )
        lang_layout = QHBoxLayout(self.lang_bar)
        lang_layout.setContentsMargins(14, 8, 14, 8)
        lang_layout.setSpacing(10)

        self.lbl_language_bar = QLabel()
        self.lbl_language_bar.setStyleSheet("font-weight: 700; color: #0F172A;")
        self.combo_language = QComboBox()
        self.combo_language.setMinimumWidth(180)
        self.combo_language.setMinimumHeight(34)

        self.lbl_language_hint = QLabel()
        self.lbl_language_hint.setStyleSheet("color: #64748B; font-size: 12px;")

        lang_layout.addWidget(self.lbl_language_bar)
        lang_layout.addWidget(self.combo_language)
        lang_layout.addWidget(self.lbl_language_hint)
        lang_layout.addStretch()
        main_layout.addWidget(self.lang_bar)

        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(self._on_settings_tab_changed)
        self._form_label_bindings = []

        # Lightweight active/immediate tabs
        self.tab_lab_info = LabInfoTab(self.settings, self)
        self.tab_auto_backup = AutoBackupTab(self.settings, self.data_manager, self.local_store, self)
        self.tab_general = self.tab_lab_info  # Compatibilité ascendante

        # Hidden inline tabs are empty shells built lazily on first display or attribute access.
        self.tab_db = QWidget()
        self._db_tab_built = False

        self.tab_printer = QWidget()
        self._printer_tab_built = False
        self._printers_loaded = False
        self._printers_loading = False
        self._printer_enum_failed = False

        self.tab_system = QWidget()
        self._system_tab_built = False

        # Heavy hidden sub-tabs are lazy-hosted so SettingsTab.__init__ never imports
        # PIL/python-barcode/MCP/updater or fires DB queries while those tabs are hidden.
        self.tab_barcode_config = _LazyTabHost(self._build_barcode_editor_tab, self)
        self.tab_receipt_config = _LazyTabHost(self._build_receipt_editor_tab, self)

        self.tab_pdf_config = QWidget()
        self._pdf_tab_built = False
        self._pdf_prefs_loaded = False

        self.tab_system_logs = _LazyTabHost(self._build_system_logs_tab, self)
        self.tab_mcp = _LazyTabHost(self._build_mcp_tab, self)
        self.tab_updates = _LazyTabHost(self._build_updates_tab, self)

        self._populate_language_combos()
        self.combo_language.currentIndexChanged.connect(self._on_top_language_changed)

        main_layout.addWidget(self.tabs)

        # Bottom buttons setup
        btn_layout = QHBoxLayout()
        self.btn_save = QPushButton()
        self.btn_save.setMinimumHeight(38)
        self.btn_save.setStyleSheet("background-color: #007572; color: white; padding: 8px 16px; border: none; border-radius: 6px; font-weight: bold;")
        self.btn_save.clicked.connect(self.save_settings)

        self.btn_export_env = QPushButton()
        self.btn_export_env.setMinimumHeight(38)
        self.btn_export_env.setStyleSheet("background-color: #FFFFFF; color: #334155; border: 1px solid #CBD5E1; border-radius: 6px; padding: 8px 14px;")
        self.btn_export_env.clicked.connect(self.export_to_env_file)

        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_export_env)
        btn_layout.addWidget(self.btn_save)

        main_layout.addLayout(btn_layout)

    def _build_barcode_editor_tab(self):
        if hasattr(self, "data_manager") and self.data_manager:
            from .barcode_visual_editor import BarcodeVisualEditor
            return BarcodeVisualEditor(self.data_manager)
        return QWidget()

    def _build_receipt_editor_tab(self):
        if hasattr(self, "data_manager") and self.data_manager:
            from .receipt_visual_editor import ReceiptVisualEditor
            return ReceiptVisualEditor(self.data_manager)
        return QWidget()

    def _build_system_logs_tab(self):
        if self.data_manager:
            from .system_logs_tab import SystemLogsTab
            return SystemLogsTab(self.data_manager)
        return QWidget()

    def _build_mcp_tab(self):
        from .mcp_settings_tab import McpSettingsTab
        return McpSettingsTab(parent=self)

    def _build_updates_tab(self):
        from .updates_tab import UpdatesTab
        return UpdatesTab(self.data_manager, current_user=self.current_user, parent=self)

    @staticmethod
    def _is_tab_materialized(tab_widget) -> bool:
        if tab_widget is None:
            return False
        if isinstance(tab_widget, _LazyTabHost):
            return tab_widget.is_built
        return True

    def showEvent(self, event):
        super().showEvent(event)
        self._activate_tab_widget(self.tabs.currentWidget())

    def _on_settings_tab_changed(self, idx: int):
        if not self.isVisible():
            return
        self._activate_tab_widget(self.tabs.widget(idx))

    _DB_TAB_ATTRS = frozenset({
        "grp_conn", "form_conn", "txt_db_host", "spin_db_port", "txt_db_user",
        "txt_db_pass", "txt_db_name", "btn_test_db", "grp_connection_error", "txt_connection_error",
    })
    _PRINTER_TAB_ATTRS = frozenset({
        "grp_barcode", "form_barcode", "combo_printers", "spin_width", "spin_height", "spin_gap",
        "grp_receipt", "form_receipt", "combo_receipt_printers", "btn_test_print", "_printer_loading_bar",
    })
    _SYSTEM_TAB_ATTRS = frozenset({
        "grp_sys_lang", "form_sys_lang", "combo_sys_language", "lbl_sys_lang_hint",
        "grp_sys", "form_sys", "combo_env", "txt_secret", "spin_max_len",
    })
    _PDF_TAB_ATTRS = frozenset({
        "lbl_pdf_title", "lbl_pdf_desc", "card_pdf_doc_prefs", "lbl_pdf_prefs_title",
        "lbl_pdf_prefs_desc", "form_pdf_doc_prefs", "combo_pdf_paper_size",
        "combo_pdf_doc_language", "lbl_pdf_doc_lang_hint", "btn_save_pdf_prefs",
        "btn_open_pdf_config", "lbl_pdf_hint", "_pdf_loading_bar",
    })

    def __getattr__(self, name):
        if name in self._DB_TAB_ATTRS:
            self._ensure_db_tab()
            return object.__getattribute__(self, name)
        if name in self._PRINTER_TAB_ATTRS:
            self._ensure_printer_tab()
            return object.__getattribute__(self, name)
        if name in self._SYSTEM_TAB_ATTRS:
            self._ensure_system_tab()
            return object.__getattribute__(self, name)
        if name in self._PDF_TAB_ATTRS:
            self._ensure_pdf_tab()
            return object.__getattribute__(self, name)
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {name!r}")

    def _ensure_db_tab(self) -> None:
        if self._db_tab_built:
            return
        self._db_tab_built = True
        self._setup_database_tab()
        self._retranslate_db_tab()

    def _ensure_printer_tab(self) -> None:
        if self._printer_tab_built:
            return
        self._printer_tab_built = True
        self._setup_printer_tab()
        self._retranslate_printer_tab()

    def _ensure_system_tab(self) -> None:
        if self._system_tab_built:
            return
        self._system_tab_built = True
        self._setup_system_tab()
        self._populate_language_combos()
        self._retranslate_system_tab()

    def _ensure_pdf_tab(self) -> None:
        if self._pdf_tab_built:
            return
        self._pdf_tab_built = True
        self._setup_pdf_launcher()
        self._retranslate_pdf_tab()

    def _activate_tab_widget(self, w) -> None:
        if w is None:
            return
        if isinstance(w, _LazyTabHost):
            w.ensure_built()
        elif w is self.tab_db:
            self._ensure_db_tab()
        elif w is self.tab_printer:
            self._ensure_printer_tab()
            if not self._printers_loaded and not self._printers_loading:
                QTimer.singleShot(0, self._deferred_refresh_printers)
        elif w is self.tab_system:
            self._ensure_system_tab()
        elif w is self.tab_pdf_config:
            self._ensure_pdf_tab()
            if not self._pdf_prefs_loaded:
                QTimer.singleShot(0, self._deferred_load_pdf_prefs)

    def _deferred_refresh_printers(self) -> None:
        if shiboken6.isValid(self) and not self._printers_loaded and not self._printers_loading:
            self.refresh_printers_async()

    def _deferred_load_pdf_prefs(self) -> None:
        if shiboken6.isValid(self) and not self._pdf_prefs_loaded:
            self._load_pdf_doc_prefs_async()

    def _populate_language_combos(self):
        active_lang = str(self.settings.get("language") or get_language() or DEFAULT_LANGUAGE).strip().lower()
        langs = get_available_languages()
        combos = [self.combo_language]
        if getattr(self, "_system_tab_built", False):
            combos.append(self.combo_sys_language)
        for combo in combos:
            if combo is None:
                continue
            combo.blockSignals(True)
            combo.clear()
            for lang in langs:
                combo.addItem(f"{lang['name']} ({lang['code'].upper()})", lang["code"])
            idx = combo.findData(active_lang)
            if idx >= 0:
                combo.setCurrentIndex(idx)
            combo.blockSignals(False)

    def _on_top_language_changed(self):
        code = self.combo_language.currentData()
        if code:
            self._apply_language_selection(code)

    def _on_sys_language_changed(self):
        if getattr(self, "_system_tab_built", False):
            code = self.combo_sys_language.currentData()
            if code:
                self._apply_language_selection(code)

    def _apply_language_selection(self, lang_code: str):
        code = str(lang_code or DEFAULT_LANGUAGE).strip().lower()
        self.settings["language"] = code
        combos = [self.combo_language]
        if getattr(self, "_system_tab_built", False):
            combos.append(self.combo_sys_language)
        for combo in combos:
            if combo is not None:
                combo.blockSignals(True)
                idx = combo.findData(code)
                if idx >= 0:
                    combo.setCurrentIndex(idx)
                combo.blockSignals(False)
        save_startup_language(code, self.local_store)
        set_language(code, apply_qt=True)


    # --- Accesseurs de compatibilité pour Informations du Laboratoire ---
    @property
    def txt_lab_name(self):
        return self.tab_lab_info.txt_lab_name

    @property
    def txt_lab_address(self):
        return self.tab_lab_info.txt_lab_address

    @property
    def txt_lab_nif(self):
        return self.tab_lab_info.txt_lab_nif

    @property
    def txt_lab_rc(self):
        return self.tab_lab_info.txt_lab_rc

    # --- Accesseurs de compatibilité pour Sauvegarde Automatique ---
    @property
    def chk_auto_backup(self):
        return self.tab_auto_backup.chk_auto_backup

    @property
    def spin_auto_interval(self):
        return self.tab_auto_backup.spin_auto_interval

    @property
    def txt_auto_pwd(self):
        return self.tab_auto_backup.txt_auto_pwd

    @property
    def spin_max_backups(self):
        return self.tab_auto_backup.spin_max_backups

    @property
    def list_backup_paths(self):
        return self.tab_auto_backup.list_backup_paths

    def _setup_database_tab(self):
        layout = QVBoxLayout(self.tab_db)
        self.grp_conn = QGroupBox()
        self.form_conn = QFormLayout()

        self.txt_db_host = QLineEdit(str(self.settings.get("db_host", "")))
        self.spin_db_port = QSpinBox()
        self.spin_db_port.setRange(1, 65535)
        self.spin_db_port.setValue(int(self.settings.get("db_port", 3306)))
        self.txt_db_user = QLineEdit(str(self.settings.get("db_user", "")))
        self.txt_db_pass = QLineEdit(str(self.settings.get("db_password", "")))
        self.txt_db_pass.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_db_name = QLineEdit(str(self.settings.get("db_name", "")))

        for field, key in (
            (self.txt_db_host, "settings.database.host_label"),
            (self.spin_db_port, "settings.database.port_label"),
            (self.txt_db_user, "settings.database.user_label"),
            (self.txt_db_pass, "settings.database.password_label"),
            (self.txt_db_name, "settings.database.db_name_label"),
        ):
            lbl = QLabel()
            self.form_conn.addRow(lbl, field)
            self._form_label_bindings.append((lbl, key))
        self.grp_conn.setLayout(self.form_conn)
        layout.addWidget(self.grp_conn)

        self.btn_test_db = QPushButton()
        self.btn_test_db.clicked.connect(self.test_db_connection)
        layout.addWidget(self.btn_test_db)

        self.grp_connection_error = QGroupBox()
        error_layout = QVBoxLayout(self.grp_connection_error)
        self.txt_connection_error = QTextEdit()
        self.txt_connection_error.setReadOnly(True)
        self.txt_connection_error.setMinimumHeight(130)
        error_layout.addWidget(self.txt_connection_error)
        self.grp_connection_error.setVisible(False)
        layout.addWidget(self.grp_connection_error)

        layout.addStretch()

    def _setup_printer_tab(self):
        layout = QVBoxLayout(self.tab_printer)
        self._printer_loading_bar = attach_loading_bar(self.tab_printer)

        # === 1. Section: Imprimante Code-Barres ===
        self.grp_barcode = QGroupBox()
        self.form_barcode = QFormLayout()

        self.combo_printers = QComboBox()
        current_p = str(self.settings.get("selected_printer", "") or "").strip()
        if current_p:
            self.combo_printers.addItem(current_p)
            self.combo_printers.setCurrentIndex(0)

        self.spin_width = QSpinBox()
        self.spin_width.setRange(10, 200)
        self.spin_width.setValue(int(self.settings.get("label_width", 50)))

        self.spin_height = QSpinBox()
        self.spin_height.setRange(10, 200)
        self.spin_height.setValue(int(self.settings.get("label_height", 30)))

        self.spin_gap = QSpinBox()
        self.spin_gap.setRange(0, 10)
        self.spin_gap.setValue(int(self.settings.get("gap", 2)))

        for field, key in (
            (self.combo_printers, "settings.printer.printer_label"),
            (self.spin_width, "settings.printer.width_label"),
            (self.spin_height, "settings.printer.height_label"),
            (self.spin_gap, "settings.printer.gap_label"),
        ):
            lbl = QLabel()
            self.form_barcode.addRow(lbl, field)
            self._form_label_bindings.append((lbl, key))
        self.grp_barcode.setLayout(self.form_barcode)
        layout.addWidget(self.grp_barcode)

        # === 2. Section: Imprimante Fiches/Tickets ===
        self.grp_receipt = QGroupBox()
        self.form_receipt = QFormLayout()

        self.combo_receipt_printers = QComboBox()
        current_rp = str(self.settings.get("selected_receipt_printer", "") or "").strip()
        if current_rp:
            self.combo_receipt_printers.addItem(current_rp)
            self.combo_receipt_printers.setCurrentIndex(0)

        lbl_rp = QLabel()
        self.form_receipt.addRow(lbl_rp, self.combo_receipt_printers)
        self._form_label_bindings.append((lbl_rp, "settings.printer.printer_label"))
        self.grp_receipt.setLayout(self.form_receipt)
        layout.addWidget(self.grp_receipt)

        self.btn_test_print = QPushButton()
        self.btn_test_print.clicked.connect(self.test_print_label)
        layout.addWidget(self.btn_test_print)
        layout.addStretch()

    def refresh_printers_async(self, force: bool = False):
        """Enumerate Windows printers on a background worker thread so offline LAN printers never freeze UI."""
        if not force and (self._printers_loaded or self._printers_loading):
            return
        self._printers_loading = True

        saved_p = str(self.combo_printers.currentText() or self.settings.get("selected_printer", "") or "").strip()
        saved_rp = str(
            self.combo_receipt_printers.currentText() or self.settings.get("selected_receipt_printer", "") or ""
        ).strip()
        err_placeholder = tr("settings.printer.list_error")
        if saved_p == err_placeholder:
            saved_p = str(self.settings.get("selected_printer", "") or "").strip()
        if saved_rp == err_placeholder:
            saved_rp = str(self.settings.get("selected_receipt_printer", "") or "").strip()

        def _fetch_printers():
            if win32print is None:
                return [], True
            try:
                printers = win32print.EnumPrinters(
                    win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
                )
                return [p[2] for p in printers], False
            except Exception:
                return [], True

        def _apply_printers(payload):
            printer_names, failed = payload
            self._printers_loading = False
            self._printers_loaded = True
            self._printer_enum_failed = bool(failed)

            for combo, target_name in (
                (self.combo_printers, saved_p),
                (self.combo_receipt_printers, saved_rp),
            ):
                combo.blockSignals(True)
                try:
                    combo.clear()
                    if failed:
                        if target_name:
                            combo.addItem(target_name)
                        else:
                            combo.addItem(tr("settings.printer.list_error"))
                    else:
                        if printer_names:
                            combo.addItems(printer_names)
                        if target_name:
                            idx = combo.findText(target_name)
                            if idx >= 0:
                                combo.setCurrentIndex(idx)
                            else:
                                combo.insertItem(0, target_name)
                                combo.setCurrentIndex(0)
                finally:
                    combo.blockSignals(False)

        def _on_error(_exc):
            self._printers_loading = False
            self._printer_enum_failed = True

        run_async(
            self,
            "enum_printers",
            _fetch_printers,
            _apply_printers,
            on_error=_on_error,
            on_loading=lambda active: set_loading(getattr(self, "_printer_loading_bar", None), active),
        )

    def _setup_pdf_launcher(self):
        layout = QVBoxLayout(self.tab_pdf_config)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        self.lbl_pdf_title = QLabel()
        self.lbl_pdf_desc = QLabel()
        self.lbl_pdf_desc.setWordWrap(True)
        self.lbl_pdf_desc.setStyleSheet("color: #475569; font-size: 12.5px;")

        # Dedicated independent Document Paper Size & Language Card
        self.card_pdf_doc_prefs = QFrame()
        self.card_pdf_doc_prefs.setObjectName("PdfDocPrefsCard")
        self.card_pdf_doc_prefs.setStyleSheet(
            """
            QFrame#PdfDocPrefsCard {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }
            QFrame#PdfDocPrefsCard QLabel { border: none; background: transparent; }
            """
        )
        pref_lay = QVBoxLayout(self.card_pdf_doc_prefs)
        pref_lay.setContentsMargins(18, 14, 18, 14)
        pref_lay.setSpacing(10)

        self.lbl_pdf_prefs_title = QLabel()
        self.lbl_pdf_prefs_title.setStyleSheet("font-size: 14px; font-weight: 800; color: #0F172A;")
        self.lbl_pdf_prefs_desc = QLabel()
        self.lbl_pdf_prefs_desc.setWordWrap(True)
        self.lbl_pdf_prefs_desc.setStyleSheet("font-size: 12px; color: #64748B;")
        pref_lay.addWidget(self.lbl_pdf_prefs_title)
        pref_lay.addWidget(self.lbl_pdf_prefs_desc)

        self.form_pdf_doc_prefs = QFormLayout()
        self.form_pdf_doc_prefs.setSpacing(10)

        self.combo_pdf_paper_size = QComboBox()
        self.combo_pdf_paper_size.setMinimumWidth(220)
        self.combo_pdf_paper_size.setMinimumHeight(36)
        self.combo_pdf_paper_size.addItem("A4", "A4")
        self.combo_pdf_paper_size.addItem("A5", "A5")

        self.combo_pdf_doc_language = QComboBox()
        self.combo_pdf_doc_language.setMinimumWidth(220)
        self.combo_pdf_doc_language.setMinimumHeight(36)
        self.combo_pdf_doc_language.addItem("FR", "fr")
        self.combo_pdf_doc_language.addItem("AR", "ar")

        lbl_ps = QLabel()
        self.form_pdf_doc_prefs.addRow(lbl_ps, self.combo_pdf_paper_size)
        self._form_label_bindings.append((lbl_ps, "settings.pdf.paper_size_label"))

        lbl_dl = QLabel()
        self.form_pdf_doc_prefs.addRow(lbl_dl, self.combo_pdf_doc_language)
        self._form_label_bindings.append((lbl_dl, "settings.pdf.doc_lang_label"))
        pref_lay.addLayout(self.form_pdf_doc_prefs)

        self.lbl_pdf_doc_lang_hint = QLabel()
        self.lbl_pdf_doc_lang_hint.setWordWrap(True)
        self.lbl_pdf_doc_lang_hint.setStyleSheet("font-size: 11.5px; color: #0E7471; font-weight: 600;")
        pref_lay.addWidget(self.lbl_pdf_doc_lang_hint)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self.btn_save_pdf_prefs = QPushButton()
        self.btn_save_pdf_prefs.setMinimumHeight(40)
        self.btn_save_pdf_prefs.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save_pdf_prefs.setStyleSheet(
            "QPushButton { background-color: #0E7471; color: #FFFFFF; border: none; border-radius: 6px; font-size: 13px; font-weight: 700; padding: 6px 18px; }"
            "QPushButton:hover { background-color: #0A5C59; }"
        )
        self.btn_save_pdf_prefs.clicked.connect(self.save_pdf_doc_preferences)

        self.btn_open_pdf_config = QPushButton()
        self.btn_open_pdf_config.setMinimumHeight(40)
        self.btn_open_pdf_config.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_pdf_config.setStyleSheet(
            "QPushButton { background-color: #FFFFFF; color: #0E7471; border: 1.5px solid #0E7471; border-radius: 6px; font-size: 13px; font-weight: 700; padding: 6px 18px; }"
            "QPushButton:hover { background-color: #F0FDFA; }"
        )
        self.btn_open_pdf_config.clicked.connect(self.open_pdf_config_dialog)

        btn_row.addWidget(self.btn_save_pdf_prefs)
        btn_row.addWidget(self.btn_open_pdf_config)
        btn_row.addStretch()
        pref_lay.addLayout(btn_row)

        self.lbl_pdf_hint = QLabel()
        self.lbl_pdf_hint.setWordWrap(True)
        self.lbl_pdf_hint.setStyleSheet("color: #64748B; font-size: 12px;")

        layout.addWidget(self.lbl_pdf_title)
        layout.addWidget(self.lbl_pdf_desc)
        layout.addWidget(self.card_pdf_doc_prefs)
        layout.addWidget(self.lbl_pdf_hint)
        layout.addStretch()
        self._pdf_loading_bar = attach_loading_bar(self.tab_pdf_config)
        if is_sync_test_mode():
            self._load_pdf_doc_prefs()

    def _apply_pdf_doc_prefs(self, pdf_cfg):
        pdf_cfg = pdf_cfg or {}
        paper = str(pdf_cfg.get("document_paper_size") or "A4").strip().upper()
        if paper not in ("A4", "A5"):
            paper = "A4"
        doc_lang = str(pdf_cfg.get("document_language") or "fr").strip().lower()
        if doc_lang not in ("fr", "ar"):
            doc_lang = "fr"
        idx_p = self.combo_pdf_paper_size.findData(paper)
        if idx_p >= 0:
            self.combo_pdf_paper_size.setCurrentIndex(idx_p)
        idx_l = self.combo_pdf_doc_language.findData(doc_lang)
        if idx_l >= 0:
            self.combo_pdf_doc_language.setCurrentIndex(idx_l)
        self._pdf_prefs_loaded = True

    def _load_pdf_doc_prefs(self):
        self._apply_pdf_doc_prefs(self.local_store.load_pdf() or {})

    def _load_pdf_doc_prefs_async(self):
        store = self.local_store

        def _fetch():
            return store.load_pdf() or {}

        run_async(
            self,
            "pdf_doc_prefs",
            _fetch,
            self._apply_pdf_doc_prefs,
            on_loading=lambda active: set_loading(getattr(self, "_pdf_loading_bar", None), active),
        )

    def save_pdf_doc_preferences(self):
        paper = self.combo_pdf_paper_size.currentData() or "A4"
        doc_lang = self.combo_pdf_doc_language.currentData() or "fr"
        pdf_cfg = self.local_store.load_pdf() or {}
        pdf_cfg["document_paper_size"] = paper
        pdf_cfg["document_language"] = doc_lang
        self.local_store.save_pdf(pdf_cfg)
        self._pdf_prefs_loaded = True
        QMessageBox.information(
            self,
            tr("common.success"),
            tr("settings.pdf.doc_prefs_saved", paper=paper, lang=doc_lang.upper()),
        )

    def open_pdf_config_dialog(self):
        from .pdf.pdf_config_dialog import PdfConfigDialog

        # Flush unsaved dropdown selections into local store before opening visual editor
        if self._pdf_prefs_loaded:
            paper = self.combo_pdf_paper_size.currentData() or "A4"
            doc_lang = self.combo_pdf_doc_language.currentData() or "fr"
            pdf_cfg = self.local_store.load_pdf() or {}
            if pdf_cfg.get("document_paper_size") != paper or pdf_cfg.get("document_language") != doc_lang:
                pdf_cfg["document_paper_size"] = paper
                pdf_cfg["document_language"] = doc_lang
                self.local_store.save_pdf(pdf_cfg)
        dialog = PdfConfigDialog(
            self.data_manager,
            current_user=self.current_user,
            can_manage_stamps=self.can_manage_stamps,
            local_store=self.local_store,
            parent=self,
        )
        dialog.exec()
        self._load_pdf_doc_prefs()
        self.settings.update(self.local_store.load_general(self.settings))
        if hasattr(self, "tab_lab_info"):
            self.tab_lab_info.load_settings(self.settings)

    def _setup_system_tab(self):
        layout = QVBoxLayout(self.tab_system)

        self.grp_sys_lang = QGroupBox()
        self.form_sys_lang = QFormLayout()
        self.combo_sys_language = QComboBox()
        self.combo_sys_language.setMinimumWidth(200)
        self.combo_sys_language.currentIndexChanged.connect(self._on_sys_language_changed)
        self.lbl_sys_lang_hint = QLabel()
        self.lbl_sys_lang_hint.setStyleSheet("color: #64748B; font-size: 12px;")
        lbl_sys_lang = QLabel()
        self.form_sys_lang.addRow(lbl_sys_lang, self.combo_sys_language)
        self._form_label_bindings.append((lbl_sys_lang, "settings.system.language_label"))
        self.form_sys_lang.addRow("", self.lbl_sys_lang_hint)
        self.grp_sys_lang.setLayout(self.form_sys_lang)
        layout.addWidget(self.grp_sys_lang)

        self.grp_sys = QGroupBox()
        self.form_sys = QFormLayout()

        self.combo_env = QComboBox()
        self.combo_env.addItems(["development", "production"])
        self.combo_env.setCurrentText(self.settings.get("flask_env", "development"))
        self.txt_secret = QLineEdit(str(self.settings.get("secret_key", "")))
        self.spin_max_len = QSpinBox()
        self.spin_max_len.setRange(1024, 99999999)
        self.spin_max_len.setValue(int(self.settings.get("max_content_length", 16777216)))

        for field, key in (
            (self.combo_env, "settings.system.flask_env_label"),
            (self.txt_secret, "settings.system.secret_key_label"),
            (self.spin_max_len, "settings.system.max_len_label"),
        ):
            lbl = QLabel()
            self.form_sys.addRow(lbl, field)
            self._form_label_bindings.append((lbl, key))
        self.grp_sys.setLayout(self.form_sys)
        layout.addWidget(self.grp_sys)
        layout.addStretch()

    def retranslate_tab_titles(self):
        tab_keys = (
            (getattr(self, "tab_lab_info", None), "settings.tabs.lab_info"),
            (getattr(self, "tab_auto_backup", None), "settings.tabs.auto_backup"),
            (getattr(self, "tab_db", None), "settings.tabs.database"),
            (getattr(self, "tab_printer", None), "settings.tabs.printer"),
            (getattr(self, "tab_barcode_config", None), "settings.tabs.barcode_editor"),
            (getattr(self, "tab_receipt_config", None), "settings.tabs.receipt_editor"),
            (getattr(self, "tab_system", None), "settings.tabs.system"),
            (getattr(self, "tab_system_logs", None), "settings.tabs.system_logs"),
            (getattr(self, "tab_pdf_config", None), "settings.tabs.pdf_config"),
            (getattr(self, "tab_mcp", None), "settings.tabs.mcp"),
        )
        for widget, key in tab_keys:
            if widget is not None:
                idx = self.tabs.indexOf(widget)
                if idx != -1:
                    self.tabs.setTabText(idx, tr(key).replace("&&", "&").replace("&", "&&"))
        if hasattr(self, "tab_updates") and self.tab_updates is not None:
            idx_u = self.tabs.indexOf(self.tab_updates)
            if idx_u != -1:
                self.tabs.setTabText(idx_u, tr("settings.tabs.updates_lan"))

    def _retranslate_db_tab(self):
        self.grp_conn.setTitle(tr("settings.database.group_conn"))
        self.grp_connection_error.setTitle(tr("settings.database.group_error"))
        self.btn_test_db.setText(tr("settings.database.btn_test"))
        for lbl, key in self._form_label_bindings:
            lbl.setText(tr(key))

    def _retranslate_printer_tab(self):
        self.grp_barcode.setTitle(tr("settings.printer.group_barcode"))
        self.grp_receipt.setTitle(tr("settings.printer.group_receipt"))
        self.btn_test_print.setText(tr("settings.printer.btn_test_print"))
        for lbl, key in self._form_label_bindings:
            lbl.setText(tr(key))

    def _retranslate_pdf_tab(self):
        self.lbl_pdf_title.setText(tr("settings.pdf.launcher_title"))
        self.lbl_pdf_desc.setText(tr("settings.pdf.launcher_desc"))
        self.lbl_pdf_prefs_title.setText(tr("settings.pdf.doc_prefs_card_title"))
        self.lbl_pdf_prefs_desc.setText(tr("settings.pdf.doc_prefs_card_desc"))
        self.lbl_pdf_doc_lang_hint.setText(tr("settings.pdf.doc_lang_hint"))
        self.combo_pdf_paper_size.setItemText(0, tr("settings.pdf.paper_a4"))
        self.combo_pdf_paper_size.setItemText(1, tr("settings.pdf.paper_a5"))
        self.combo_pdf_doc_language.setItemText(0, tr("settings.pdf.doc_lang_fr"))
        self.combo_pdf_doc_language.setItemText(1, tr("settings.pdf.doc_lang_ar"))
        self.btn_save_pdf_prefs.setText(tr("settings.pdf.btn_save_doc_prefs"))
        self.btn_open_pdf_config.setText(tr("settings.pdf.launcher_btn"))
        self.lbl_pdf_hint.setText(tr("settings.pdf.launcher_hint"))
        for lbl, key in self._form_label_bindings:
            lbl.setText(tr(key))

    def _retranslate_system_tab(self):
        self.grp_sys_lang.setTitle(tr("settings.system.group_lang"))
        self.lbl_sys_lang_hint.setText(tr("settings.system.language_hint"))
        self.grp_sys.setTitle(tr("settings.system.group_env"))
        for lbl, key in self._form_label_bindings:
            lbl.setText(tr(key))

    def retranslate_ui(self):
        direction = Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
        self.setLayoutDirection(direction)

        self.lbl_language_bar.setText(tr("settings.language.bar_label"))
        self.lbl_language_hint.setText(tr("settings.language.bar_hint"))

        self.btn_save.setText(tr("settings.buttons.save_program"))
        self.btn_save.setToolTip(tr("settings.buttons.save_program_tooltip"))
        self.btn_export_env.setText(tr("settings.buttons.export_env"))

        if getattr(self, "_db_tab_built", False):
            self._retranslate_db_tab()
        if getattr(self, "_printer_tab_built", False):
            self._retranslate_printer_tab()
        if getattr(self, "_pdf_tab_built", False):
            self._retranslate_pdf_tab()
        if getattr(self, "_system_tab_built", False):
            self._retranslate_system_tab()

        self.retranslate_tab_titles()

    # --- Fonctions Auto-Backup (Délégation) ---
    def add_backup_path(self):
        if hasattr(self, 'tab_auto_backup'):
            return self.tab_auto_backup.add_backup_path()

    def remove_backup_path(self):
        if hasattr(self, 'tab_auto_backup'):
            return self.tab_auto_backup.remove_backup_path()

    def force_manual_backup(self):
        if hasattr(self, 'tab_auto_backup'):
            return self.tab_auto_backup.force_manual_backup()

    # --- Fonctions Générales (Save & Load) ---
    def load_settings(self):
        """Load this user's general settings from the local store."""
        logging.info(f"Reading local settings: {self.config_file}")
        self.settings.update(self.local_store.load_general(self.settings))
        if hasattr(self, 'tab_lab_info'):
            self.tab_lab_info.load_settings(self.settings)
        if hasattr(self, 'tab_auto_backup'):
            self.tab_auto_backup.load_settings(self.settings)

    def load_database_settings_from_env(self):
        if not os.path.exists(ENV_FILE):
            return
        try:
            env_values = dotenv_values(ENV_FILE)
            env_mapping = {
                "DB_HOST": "db_host",
                "DB_USER": "db_user",
                "DB_PASSWORD": "db_password",
                "DB_NAME": "db_name",
            }
            for env_key, setting_key in env_mapping.items():
                if env_values.get(env_key) is not None:
                    self.settings[setting_key] = env_values[env_key]

            if env_values.get("DB_PORT") is not None:
                self.settings["db_port"] = int(env_values["DB_PORT"])
        except Exception as e:
            logging.warning(f"Impossible de lire les parametres DB depuis .env: {e}")

    def save_settings(self):
        """Save general settings for this user without touching PDF settings."""
        # Read the laboratory settings from tab_lab_info
        if hasattr(self, 'tab_lab_info'):
            self.settings.update(self.tab_lab_info.get_settings())
        if self._is_tab_materialized(getattr(self, 'tab_mcp', None)):
            try:
                self.tab_mcp.save_and_apply()
            except Exception as mcp_err:
                logging.warning(f"Could not save MCP settings: {mcp_err}")

        if getattr(self, "_db_tab_built", False):
            self.settings["db_host"] = self.txt_db_host.text()
            self.settings["db_port"] = self.spin_db_port.value()
            self.settings["db_user"] = self.txt_db_user.text()
            self.settings["db_password"] = self.txt_db_pass.text()
            self.settings["db_name"] = self.txt_db_name.text()

        if getattr(self, "_printer_tab_built", False):
            err_printer_lbl = tr("settings.printer.list_error")
            sel_p = self.combo_printers.currentText()
            if (self._printers_loaded or sel_p) and sel_p != err_printer_lbl:
                self.settings["selected_printer"] = sel_p
            if hasattr(self, 'combo_receipt_printers'):
                sel_rp = self.combo_receipt_printers.currentText()
                if (self._printers_loaded or sel_rp) and sel_rp != err_printer_lbl:
                    self.settings["selected_receipt_printer"] = sel_rp
            self.settings["label_width"] = self.spin_width.value()
            self.settings["label_height"] = self.spin_height.value()
            self.settings["gap"] = self.spin_gap.value()

        self.settings["language"] = self.combo_language.currentData() or get_language()
        if getattr(self, "_system_tab_built", False):
            self.settings["flask_env"] = self.combo_env.currentText()
            self.settings["secret_key"] = self.txt_secret.text()
            self.settings["max_content_length"] = self.spin_max_len.value()

        # --- Réglages de sauvegarde ---
        if hasattr(self, 'tab_auto_backup'):
            self.settings.update(self.tab_auto_backup.get_settings())

        # --- Synchroniser l'éditeur visuel de code-barres (modèle actif + réglages) ---
        if (
            self._is_tab_materialized(getattr(self, 'tab_barcode_config', None))
            and hasattr(self.tab_barcode_config, 'label_config')
        ):
            import copy
            bc_ed = self.tab_barcode_config
            active_tpl = bc_ed.cmb_template.currentText() if hasattr(bc_ed, 'cmb_template') and bc_ed.cmb_template.currentText() else self.settings.get("active_label_template", "Standard")
            self.settings["active_label_template"] = active_tpl
            self.settings["label_settings"] = copy.deepcopy(bc_ed.label_config)
            if hasattr(bc_ed, 'tpl_mgr') and active_tpl:
                try:
                    bc_ed.tpl_mgr.save_template('label', active_tpl, bc_ed.label_config)
                except Exception as tpl_err:
                    logging.warning(f"Could not sync barcode template to DB on save: {tpl_err}")

        # Persist independent document paper size & print language into pdf.json as well
        if self._pdf_prefs_loaded and hasattr(self, "combo_pdf_paper_size") and hasattr(self, "combo_pdf_doc_language"):
            pdf_cfg = self.local_store.load_pdf() or {}
            pdf_cfg["document_paper_size"] = self.combo_pdf_paper_size.currentData() or "A4"
            pdf_cfg["document_language"] = self.combo_pdf_doc_language.currentData() or "fr"
            self.local_store.save_pdf(pdf_cfg)

        try:
            logging.info(f"💾 Sauvegarde vers : {self.config_file}")
            self.local_store.save_general(self.settings)
            save_startup_language(self.settings["language"], self.local_store)
            cs_mgr = getattr(self.data_manager, "company_settings", None)
            if cs_mgr is not None and hasattr(cs_mgr, "get_settings") and hasattr(cs_mgr, "update_settings"):
                try:
                    existing_cs = cs_mgr.get_settings()
                    if isinstance(existing_cs, dict):
                        merged_cs = dict(existing_cs)
                        for k in (
                            "lab_name",
                            "lab_address",
                            "lab_nif",
                            "lab_rc",
                            "lab_nic",
                            "lab_phone_1",
                            "lab_phone_2",
                            "lab_phone_3",
                            "lab_phone_4",
                            "lab_phone",
                            "lab_phones",
                        ):
                            if k in self.settings:
                                merged_cs[k] = self.settings[k]
                        cs_mgr.update_settings(merged_cs)
                except Exception as cs_err:
                    logging.warning(f"Could not sync store identity to company_settings: {cs_err}")

            if hasattr(self.data_manager, 'printer'):
                if hasattr(self.data_manager.printer, "set_local_settings"):
                    self.data_manager.printer.set_local_settings(self.local_store)
                else:
                    self.data_manager.printer.reload_settings()

            # إعادة تشغيل مؤقت الحفظ التلقائي في الخلفية بالإعدادات الجديدة
            try:
                main_window = self.window()
                auto_backup_thread = getattr(main_window, 'auto_backup_thread', None)
                if auto_backup_thread:
                    auto_backup_thread.stop()
                    auto_backup_thread.wait(500)
                    auto_backup_thread.start()
            except Exception as thread_err:
                logging.error(f"Erreur thread: {thread_err}")

            msg = tr(
                "settings.messages.save_success",
                config_file=self.config_file,
                language=self.settings.get("language", "fr"),
                auto_backup_enabled=self.settings.get("auto_backup_enabled", False),
                auto_backup_interval=self.settings.get("auto_backup_interval", 60.0),
                backup_count=len(self.settings.get("backup_paths", [])),
            )
            QMessageBox.information(self, tr("common.success"), msg)

        except Exception as e:
            logging.error(f"❌ Échec de la sauvegarde: {e}")
            QMessageBox.critical(self, tr("common.error"), tr("settings.messages.save_error", error=e))

    # Rest of the functions remain the same
    def export_to_env_file(self):
        try:
            preserved_lines = []
            managed_keys = {
                "FLASK_ENV", "SECRET_KEY", "MAX_CONTENT_LENGTH",
                "DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD", "DB_NAME",
                "DB_SCHEMA_CHECK_ON_STARTUP",
            }
            schema_check = "false"
            if os.path.exists(ENV_FILE):
                with open(ENV_FILE, 'r', encoding='utf-8') as existing_env:
                    for line in existing_env:
                        stripped = line.strip()
                        if stripped.startswith("DB_SCHEMA_CHECK_ON_STARTUP="):
                            schema_check = stripped.split("=", 1)[1] or "false"
                        elif stripped and not stripped.startswith("#") and "=" in stripped:
                            k = stripped.split("=", 1)[0].strip()
                            if k not in managed_keys:
                                preserved_lines.append(line.rstrip("\r\n"))

            with open(ENV_FILE, 'w', encoding='utf-8') as f:
                f.write(f"FLASK_ENV={self.combo_env.currentText()}\n")
                f.write(f"SECRET_KEY={self.txt_secret.text()}\n")
                f.write(f"MAX_CONTENT_LENGTH={self.spin_max_len.value()}\n\n")
                f.write(f"DB_HOST={self.txt_db_host.text()}\n")
                f.write(f"DB_PORT={self.spin_db_port.value()}\n")
                f.write(f"DB_USER={self.txt_db_user.text()}\n")
                f.write(f"DB_PASSWORD={self.txt_db_pass.text()}\n")
                f.write(f"DB_NAME={self.txt_db_name.text()}\n")
                f.write(f"DB_SCHEMA_CHECK_ON_STARTUP={schema_check}\n")
                if preserved_lines:
                    f.write("\n" + "\n".join(preserved_lines) + "\n")
            QMessageBox.information(self, tr("common.success"), tr("settings.messages.env_export_success"))
        except Exception as e:
            QMessageBox.critical(self, tr("common.error"), str(e))

    def set_connection_error(self, error_text):
        self._ensure_db_tab()
        self.txt_connection_error.setPlainText(str(error_text))
        self.grp_connection_error.setVisible(True)

    def test_db_connection(self):
        import mysql.connector
        logging.info(f"🚀 Tentative de connexion à {self.txt_db_host.text()}...")
        try:
            conn = mysql.connector.connect(
                host=self.txt_db_host.text(),
                port=self.spin_db_port.value(),
                user=self.txt_db_user.text(),
                password=self.txt_db_pass.text(),
                database=self.txt_db_name.text(),
                use_pure=True,
                auth_plugin='mysql_native_password',
                connection_timeout=5
            )
            if conn.is_connected():
                cursor = conn.cursor()
                cursor.execute("SELECT VERSION()")
                version = cursor.fetchone()[0]
                msg = tr("settings.database.test_success", version=version)
                logging.info(msg)
                QMessageBox.information(self, tr("common.success"), msg)
                conn.close()
        except mysql.connector.Error as err:
            error_msg = tr("settings.database.test_db_error", msg=err.msg, errno=err.errno)
            logging.error(error_msg)
            self.set_connection_error(error_msg)
            QMessageBox.critical(self, tr("common.failed"), error_msg)
        except Exception as e:
            error_msg = tr("settings.database.test_unexpected_error", error=str(e))
            logging.error(error_msg)
            self.set_connection_error(error_msg)
            QMessageBox.critical(self, tr("common.failed"), error_msg)

    def perform_backup(self):
        if hasattr(self, 'tab_auto_backup'):
            return self.tab_auto_backup.perform_backup()

    def perform_restore(self):
        if hasattr(self, 'tab_auto_backup'):
            return self.tab_auto_backup.perform_restore()

    def test_print_label(self):
        self.save_settings()
        if hasattr(self.data_manager, 'printer'):
            success, msg = self.data_manager.printer.print_label(
                tr("settings.printer.test_item_name"), "1234567890", copies=1, ref_code="REF-TEST-01"
            )
            if success: QMessageBox.information(self, tr("common.success"), msg)
            else: QMessageBox.warning(self, tr("common.error"), msg)
