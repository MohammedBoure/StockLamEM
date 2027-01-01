# ui/widgets/settings/auto_backup_tab.py

import os
import logging
from datetime import datetime
import shiboken6
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QGroupBox, QFormLayout,
                               QSpinBox, QMessageBox, QFileDialog, QCheckBox,
                               QDoubleSpinBox, QListWidget, QInputDialog)
from PySide6.QtCore import Qt, QTimer
from i18n import get_translator, is_rtl, tr
from ui.async_loader import attach_loading_bar, is_sync_test_mode, run_async, set_loading


class AutoBackupTab(QWidget):
    """Onglet dédié à la sauvegarde automatique en arrière-plan et aux sauvegardes manuelles."""

    def __init__(self, settings=None, data_manager=None, local_store=None, parent=None):
        super().__init__(parent)
        self.settings = settings or {}
        self.data_manager = data_manager
        self.local_store = local_store
        self._readiness_checked = False
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def showEvent(self, event):
        super().showEvent(event)
        if not self._readiness_checked:
            if is_sync_test_mode():
                self._update_readiness_banner()
            else:
                QTimer.singleShot(0, self._deferred_readiness_check)

    def _deferred_readiness_check(self):
        if shiboken6.isValid(self) and not self._readiness_checked:
            self._update_readiness_banner()

    def _groupbox_qss(self, obj_name):
        from ui.theme_tokens import CARD_BG, BORDER_HAIRLINE, BRAND_TEAL
        side = "right: 15px;" if is_rtl() else "left: 15px;"
        return f"""
            QGroupBox#{obj_name} {{
                background-color: {CARD_BG};
                font-weight: 700;
                font-size: 13.5px;
                color: {BRAND_TEAL};
                border: 1px solid {BORDER_HAIRLINE};
                border-radius: 8px;
                margin-top: 10px;
                padding-top: 15px;
            }}
            QGroupBox#{obj_name}::title {{
                subcontrol-origin: margin;
                {side}
                padding: 0 6px;
            }}
        """

    def _open_fiscal_years_dialog(self):
        from ui.widgets.settings.fiscal_years_dialog import FiscalYearsDialog
        dlg = FiscalYearsDialog(self.data_manager, parent=self)
        dlg.exec()

    def init_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(20)

        left_col = QVBoxLayout()
        right_col = QVBoxLayout()

        from ui.theme_tokens import (
            PRIMARY_CTA_QSS, SECONDARY_OUTLINE_QSS, SLATE_OUTLINE_QSS, DANGER_OUTLINE_QSS,
            TEXT_MUTED,
        )
        # =========================================================================
        # 1. Sauvegarde Automatique (Arrière-plan)
        # =========================================================================
        self.grp_auto_backup = QGroupBox()
        self.grp_auto_backup.setObjectName("AutoBackupGroup")
        self.grp_auto_backup.setStyleSheet(self._groupbox_qss("AutoBackupGroup"))
        auto_backup_layout = QVBoxLayout()
        auto_backup_layout.setSpacing(10)

        self.form_auto = QFormLayout()
        self.form_auto.setSpacing(10)

        self.chk_auto_backup = QCheckBox()
        self.chk_auto_backup.setChecked(bool(self.settings.get("auto_backup_enabled", False)))
        self.chk_auto_backup.toggled.connect(lambda _c: self._update_readiness_banner())

        self.lbl_readiness_banner = QLabel()
        self.lbl_readiness_banner.setObjectName("AutoBackupReadinessBanner")
        self.lbl_readiness_banner.setWordWrap(True)
        auto_backup_layout.addWidget(self.lbl_readiness_banner)

        self.btn_fiscal_years = QPushButton("📅 السنوات المالية والأرشيف (Clôture Annuelle)")
        self.btn_fiscal_years.setCursor(Qt.PointingHandCursor)
        self.btn_fiscal_years.setStyleSheet(SECONDARY_OUTLINE_QSS)
        self.btn_fiscal_years.clicked.connect(self._open_fiscal_years_dialog)
        auto_backup_layout.addWidget(self.btn_fiscal_years)

        self.spin_auto_interval = QDoubleSpinBox()
        self.spin_auto_interval.setRange(0.1, 1440.0)
        self.spin_auto_interval.setValue(float(self.settings.get("auto_backup_interval", 60.0)))

        self.txt_auto_pwd = QLineEdit(str(self.settings.get("auto_backup_password", "")))
        self.txt_auto_pwd.setEchoMode(QLineEdit.EchoMode.Password)

        self.spin_max_backups = QSpinBox()
        self.spin_max_backups.setRange(1, 100)
        self.spin_max_backups.setValue(int(self.settings.get("auto_backup_max_files", 5)))

        self.form_auto.addRow("", self.chk_auto_backup)
        self._auto_label_bindings = []
        for field, key in (
            (self.spin_auto_interval, "settings.auto_backup.interval_label"),
            (self.txt_auto_pwd, "settings.auto_backup.password_label"),
            (self.spin_max_backups, "settings.auto_backup.max_files_label"),
        ):
            lbl = QLabel()
            self.form_auto.addRow(lbl, field)
            self._auto_label_bindings.append((lbl, key))
        auto_backup_layout.addLayout(self.form_auto)

        self.lbl_dest_folders = QLabel()
        auto_backup_layout.addWidget(self.lbl_dest_folders)
        self.list_backup_paths = QListWidget()

        paths = self.settings.get("backup_paths", [])
        if not paths and self.settings.get("backup_path"):
            paths = [self.settings.get("backup_path")]
        for p in paths:
            self.list_backup_paths.addItem(str(p))

        path_btns_layout = QHBoxLayout()
        self.btn_add_path = QPushButton()
        self.btn_add_path.setMinimumHeight(32)
        self.btn_add_path.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_add_path.clicked.connect(self.add_backup_path)
        self.btn_rem_path = QPushButton()
        self.btn_rem_path.setMinimumHeight(32)
        self.btn_rem_path.setStyleSheet(DANGER_OUTLINE_QSS)
        self.btn_rem_path.clicked.connect(self.remove_backup_path)
        path_btns_layout.addWidget(self.btn_add_path)
        path_btns_layout.addWidget(self.btn_rem_path)

        auto_backup_layout.addWidget(self.list_backup_paths)
        auto_backup_layout.addLayout(path_btns_layout)

        self.btn_force_auto = QPushButton()
        self.btn_force_auto.setMinimumHeight(38)
        self.btn_force_auto.setStyleSheet(SECONDARY_OUTLINE_QSS)
        self.btn_force_auto.clicked.connect(self.force_manual_backup)
        auto_backup_layout.addWidget(self.btn_force_auto)

        self.grp_auto_backup.setLayout(auto_backup_layout)
        left_col.addWidget(self.grp_auto_backup)
        left_col.addStretch()

        # =========================================================================
        # 2. Sauvegarde & Restauration Manuelle
        # =========================================================================
        self.grp_manual = QGroupBox()
        self.grp_manual.setObjectName("ManualBackupGroup")
        self.grp_manual.setStyleSheet(self._groupbox_qss("ManualBackupGroup"))
        manual_layout = QVBoxLayout()
        manual_layout.setSpacing(12)

        self.lbl_manual_desc = QLabel()
        self.lbl_manual_desc.setWordWrap(True)
        self.lbl_manual_desc.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px; margin-bottom: 5px;")
        manual_layout.addWidget(self.lbl_manual_desc)

        self.btn_backup = QPushButton()
        self.btn_backup.setMinimumHeight(40)
        self.btn_backup.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_backup.clicked.connect(self.perform_backup)
        manual_layout.addWidget(self.btn_backup)

        self.btn_restore = QPushButton()
        self.btn_restore.setMinimumHeight(40)
        self.btn_restore.setStyleSheet(DANGER_OUTLINE_QSS)
        self.btn_restore.clicked.connect(self.perform_restore)
        manual_layout.addWidget(self.btn_restore)

        manual_layout.addStretch()
        self.grp_manual.setLayout(manual_layout)
        right_col.addWidget(self.grp_manual)
        right_col.addStretch()

        main_layout.addLayout(left_col, 60)
        main_layout.addLayout(right_col, 40)
        self._loading_bar = attach_loading_bar(self)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.grp_auto_backup.setTitle(tr("settings.auto_backup.group_auto"))
        self.grp_auto_backup.setStyleSheet(self._groupbox_qss("AutoBackupGroup"))
        self.grp_manual.setTitle(tr("settings.auto_backup.group_manual"))
        self.grp_manual.setStyleSheet(self._groupbox_qss("ManualBackupGroup"))

        self.chk_auto_backup.setText(tr("settings.auto_backup.enable_chk"))
        self.spin_auto_interval.setSuffix(tr("settings.auto_backup.interval_suffix"))
        self.txt_auto_pwd.setPlaceholderText(tr("settings.auto_backup.password_placeholder"))

        for lbl, key in self._auto_label_bindings:
            lbl.setText(tr(key))

        self.lbl_dest_folders.setText(tr("settings.auto_backup.dest_folders_label"))
        self.btn_add_path.setText(tr("settings.auto_backup.btn_add_folder"))
        self.btn_rem_path.setText(tr("settings.auto_backup.btn_remove_folder"))
        self.btn_force_auto.setText(tr("settings.auto_backup.btn_force_backup"))

        self.lbl_manual_desc.setText(tr("settings.auto_backup.manual_desc"))
        self.btn_backup.setText(tr("settings.auto_backup.btn_backup_excel"))
        self.btn_restore.setText(tr("settings.auto_backup.btn_restore"))
        if is_sync_test_mode() or self.isVisible() or self._readiness_checked:
            self._update_readiness_banner()

    def _apply_readiness_banner(self, enabled: bool, paths: list, missing: list):
        self._readiness_checked = True
        rtl = is_rtl()
        if not enabled:
            msg = tr("settings.auto_backup.banner_disabled")
            qss = "background:#FFFBEB; color:#B45309; border:1px solid #FCD34D; border-radius:6px; padding:8px 10px; font-weight:700;"
        elif not paths:
            msg = tr("settings.auto_backup.banner_no_folders")
            qss = "background:#FEF2F2; color:#B91C1C; border:1px solid #FCA5A5; border-radius:6px; padding:8px 10px; font-weight:700;"
        elif missing:
            joined = "، ".join(missing) if rtl else ", ".join(missing)
            msg = tr("settings.auto_backup.banner_missing_folders", paths=joined)
            qss = "background:#FEF2F2; color:#B91C1C; border:1px solid #FCA5A5; border-radius:6px; padding:8px 10px; font-weight:700;"
        else:
            msg = tr("settings.auto_backup.banner_ready", count=len(paths))
            qss = "background:#ECFDF5; color:#047857; border:1px solid #6EE7B7; border-radius:6px; padding:8px 10px; font-weight:700;"
        self.lbl_readiness_banner.setText(msg)
        self.lbl_readiness_banner.setStyleSheet(qss)

    def _update_readiness_banner(self):
        if not hasattr(self, "lbl_readiness_banner"):
            return
        enabled = self.chk_auto_backup.isChecked()
        paths = [self.list_backup_paths.item(i).text().strip() for i in range(self.list_backup_paths.count())]
        if not enabled or not paths:
            self._apply_readiness_banner(enabled, paths, [])
            return

        paths_snapshot = list(paths)

        def _check_dirs():
            return [p for p in paths_snapshot if p and not os.path.isdir(p)]

        run_async(
            self,
            "auto_backup_paths_check",
            _check_dirs,
            lambda missing: self._apply_readiness_banner(enabled, paths_snapshot, list(missing or [])),
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )

    # --- Actions Auto-Backup ---
    def add_backup_path(self):
        folder_path = QFileDialog.getExistingDirectory(self, tr("settings.auto_backup.select_folder_title"))
        if folder_path:
            existing_paths = [self.list_backup_paths.item(i).text() for i in range(self.list_backup_paths.count())]
            if folder_path not in existing_paths:
                self.list_backup_paths.addItem(folder_path)
                self._update_readiness_banner()

    def remove_backup_path(self):
        selected_items = self.list_backup_paths.selectedItems()
        if not selected_items:
            return
        for item in selected_items:
            self.list_backup_paths.takeItem(self.list_backup_paths.row(item))
        self._update_readiness_banner()

    def force_manual_backup(self):
        paths = [self.list_backup_paths.item(i).text() for i in range(self.list_backup_paths.count())]
        if not paths:
            QMessageBox.warning(self, tr("common.warning"), tr("settings.auto_backup.missing_folder_warn"))
            return

        password = self.txt_auto_pwd.text()

        if self.data_manager and hasattr(self.data_manager, 'db') and hasattr(self.data_manager.db, 'create_multi_backup'):
            success, msg = self.data_manager.db.create_multi_backup(paths, password, is_auto=False)
            if success:
                QMessageBox.information(self, tr("common.success"), tr("settings.auto_backup.force_success", msg=msg))
            else:
                QMessageBox.critical(self, tr("common.error"), tr("settings.auto_backup.force_error", msg=msg))
        else:
            QMessageBox.critical(self, tr("common.error"), tr("settings.auto_backup.multi_backup_missing"))

    # --- Actions Sauvegarde & Restauration Manuelle ---
    def perform_backup(self):
        filename = f"sauvegarde_excel_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip"
        path, _ = QFileDialog.getSaveFileName(
            self, tr("settings.auto_backup.save_excel_title"), filename, tr("settings.auto_backup.zip_filter")
        )
        if path:
            if self.data_manager and hasattr(self.data_manager, 'db') and hasattr(self.data_manager.db, 'backup_database_excel'):
                success, msg = self.data_manager.db.backup_database_excel(path)
                if success:
                    QMessageBox.information(self, tr("common.done"), tr("settings.auto_backup.excel_success"))
                else:
                    QMessageBox.critical(self, tr("common.error"), msg)
            else:
                QMessageBox.critical(self, tr("common.error"), tr("settings.auto_backup.excel_missing"))

    def perform_restore(self):
        confirm = QMessageBox.warning(
            self,
            tr("settings.auto_backup.restore_title"),
            tr("settings.auto_backup.restore_confirm"),
            QMessageBox.Yes | QMessageBox.No
        )
        if confirm == QMessageBox.Yes:
            path, _ = QFileDialog.getOpenFileName(
                self, tr("settings.auto_backup.restore_select_title"), "", tr("settings.auto_backup.zip_filter")
            )
            if path:
                if not self.data_manager or not hasattr(self.data_manager, 'db'):
                    QMessageBox.critical(self, tr("common.error"), tr("settings.auto_backup.db_manager_missing"))
                    return

                db_ref = self.data_manager.db
                password = None

                try:
                    if hasattr(db_ref, 'backup_zip_requires_password') and db_ref.backup_zip_requires_password(path):
                        password, ok = QInputDialog.getText(
                            self,
                            tr("settings.auto_backup.zip_pwd_title"),
                            tr("settings.auto_backup.zip_pwd_prompt"),
                            QLineEdit.EchoMode.Password,
                            str(self.settings.get("auto_backup_password", ""))
                        )
                        if not ok:
                            return
                except Exception as e:
                    logging.warning(f"Impossible de vérifier le mot de passe de sauvegarde: {e}")

                if hasattr(db_ref, 'restore_database_backup'):
                    success, msg = db_ref.restore_database_backup(path, password=password)
                    if not success and str(msg).startswith("BACKUP_PASSWORD_REQUIRED"):
                        QMessageBox.warning(
                            self,
                            tr("settings.auto_backup.zip_pwd_required_title"),
                            tr("settings.auto_backup.zip_pwd_required_msg"),
                        )
                        return
                    if not success and str(msg).startswith("BACKUP_BAD_PASSWORD"):
                        QMessageBox.critical(
                            self,
                            tr("settings.auto_backup.zip_pwd_bad_title"),
                            tr("settings.auto_backup.zip_pwd_bad_msg"),
                        )
                        return
                    if success:
                        QMessageBox.information(self, tr("common.done"), tr("settings.auto_backup.restore_success"))
                    else:
                        QMessageBox.critical(self, tr("common.failed"), msg)
                elif hasattr(db_ref, 'restore_database_excel'):
                    success, msg = db_ref.restore_database_excel(path, password=password)
                    if success:
                        QMessageBox.information(self, tr("common.done"), tr("settings.auto_backup.restore_success"))
                    else:
                        QMessageBox.critical(self, tr("common.failed"), msg)
                else:
                    QMessageBox.critical(self, tr("common.error"), tr("settings.auto_backup.restore_missing"))

    # --- Synchronisation des réglages ---
    def load_settings(self, settings):
        """Met à jour les contrôles avec le dictionnaire de réglages fourni."""
        self.settings = settings or {}
        self.chk_auto_backup.setChecked(bool(self.settings.get("auto_backup_enabled", False)))
        self.spin_auto_interval.setValue(float(self.settings.get("auto_backup_interval", 60.0)))
        self.txt_auto_pwd.setText(str(self.settings.get("auto_backup_password", "")))
        self.spin_max_backups.setValue(int(self.settings.get("auto_backup_max_files", 5)))

        self.list_backup_paths.clear()
        paths = self.settings.get("backup_paths", [])
        if not paths and self.settings.get("backup_path"):
            paths = [self.settings.get("backup_path")]
        for p in paths:
            self.list_backup_paths.addItem(str(p))

    def get_settings(self):
        """Retourne les paramètres de sauvegarde saisis sous forme de dictionnaire."""
        return {
            "auto_backup_enabled": self.chk_auto_backup.isChecked(),
            "auto_backup_interval": self.spin_auto_interval.value(),
            "auto_backup_password": self.txt_auto_pwd.text(),
            "auto_backup_max_files": self.spin_max_backups.value(),
            "backup_paths": [self.list_backup_paths.item(i).text() for i in range(self.list_backup_paths.count())],
        }
