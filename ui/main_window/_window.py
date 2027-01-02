# -*- coding: utf-8 -*-
"""Main application window assembling sidebar, navigation, updater, and backup status."""

import os
import logging
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QStackedWidget, QPushButton, QMessageBox, QApplication,
)
from PySide6.QtCore import Qt, QSize, QFile, QTextStream, QTimer
from PySide6.QtGui import QIcon
import qtawesome as qta
from ..widgets.settings.local_settings import LocalSettingsStore
from database.auto_backup_worker import get_backup_status_summary
from database import active_user_id
from i18n import get_translator, is_rtl, set_language as set_app_language, tr
from branding import (
    get_app_name, get_logo_path, get_organization_name,
    get_resource_path as get_brand_resource_path, get_settings_app_name, load_stylesheet_content,
)

from ._navigation import MainWindowNavigationMixin
from ._sidebar import MainWindowSidebarMixin
from ..async_loader import reset_async_loader, run_async, shutdown_async_loader

class MainWindow(MainWindowSidebarMixin, MainWindowNavigationMixin, QMainWindow):
    def __init__(self, data_manager, current_user, connection_error=None):
        super().__init__()
        reset_async_loader()
        self.data_manager = data_manager
        self.current_user = current_user
        self.connection_error = connection_error
        self.local_settings = LocalSettingsStore(current_user)
        saved_user_lang = self.local_settings.load_general({}).get("language")
        if saved_user_lang:
            set_app_language(saved_user_lang)
        if self.data_manager is not None:
            self.data_manager.current_user = current_user
            self.data_manager.local_settings = self.local_settings
            self.data_manager.can_manage_stamps = self.has_permission("act_manage_stamps")
            if hasattr(self.data_manager, "printer") and hasattr(self.data_manager.printer, "set_local_settings"):
                self.data_manager.printer.set_local_settings(self.local_settings)

        if self.current_user:
            # نستخدم get للبحث عن User_ID أو id لتجنب أخطاء المفاتيح
            u_id = self.current_user.get('User_ID') or self.current_user.get('id')
            if u_id:
                active_user_id.set(u_id)
        try:
            from tools.mcp_control import get_mcp_controller
            get_mcp_controller().attach_window(self, data_manager=self.data_manager)
        except Exception:
            pass
        # ---------------------

        # --- تحسين: تخزين الصفحات التي تم تحميلها فقط ---
        self.loaded_pages = {}

        # --- حالة الشريط الجانبي ---
        self.is_sidebar_expanded = True
        self.sidebar_full_width = 240
        self.sidebar_compact_width = 70
        self.button_texts = {}
        self.nav_text_keys = {
            0: "nav.dashboard",
            1: "nav.master_data",
            16: "nav.clients",
            2: "nav.procurement",
            3: "nav.inventory",
            14: "nav.bureaux",
            22: "main_window.nav_facilite",
            17: "nav.bons",
            19: "nav.treasury",
            20: "nav.decharges",
            15: "nav.sav",
            7: "nav.history",
            5: "nav.users",
            4: "nav.settings",
        }
        self.nav_tooltip_keys = {
            14: "nav.tooltip_bureaux",
            15: "nav.tooltip_sav",
            17: "nav.tooltip_bons",
            19: "nav.tooltip_treasury",
            22: "main_window.tooltip_facilite",
        }
        self.button_tooltips = {
            btn_id: tr(key) for btn_id, key in self.nav_tooltip_keys.items()
        }

        full_name = (
            self.current_user.get('Full_Name') or tr("nav.default_user")
            if self.current_user else tr("nav.guest")
        )
        self.setWindowTitle(f"{get_app_name()} | {full_name}")

        logo_path = get_logo_path()
        if os.path.exists(logo_path):
            self.setWindowIcon(QIcon(logo_path))
        else:
            self.setWindowIcon(qta.icon('fa5s.heartbeat', color='#007572'))
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            self.setMinimumSize(QSize(min(760, max(560, avail.width() - 24)), min(500, max(400, avail.height() - 24))))
            self.resize(min(1366, avail.width()), min(768, avail.height()))
        else:
            self.setMinimumSize(QSize(760, 500))

        from ..theme_tokens import install_dialog_screen_fit_filter
        install_dialog_screen_fit_filter()

        self.main_widget = QWidget()
        self.setCentralWidget(self.main_widget)
        self.main_layout = QHBoxLayout(self.main_widget)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)

        self._setup_sidebar()

        self.content_area = QStackedWidget()
        self.main_layout.addWidget(self.content_area)

        # تهيئة الـ StackedWidget بعناصر فارغة
        self._init_placeholders()
        self.load_stylesheet()

        self.apply_permissions()

        if connection_error:
            self.switch_page(4)
        else:
            # خريطة الصفحات مرتبطة بصلاحياتها
            mapping = {
                0: "nav_dashboard",
                1: "nav_data",
                16: "nav_clients",
                2: "nav_procurement",
                3: "nav_inventory",
                7: "nav_history",
                14: "nav_appliance_workflow",
                22: "nav_facilite",
                17: "nav_bons",
                19: "nav_treasury",
                20: "nav_decharges",
                15: "nav_sav",
                5: "tab_users",
                4: "nav_settings"
            }

            first_permitted_page = None

            # المرور على الصفحات بالترتيب والتحقق من الصلاحية برمجياً
            for page_id in sorted(mapping.keys()):
                perm_key = mapping[page_id]
                if self.has_navigation_permission(perm_key):
                    first_permitted_page = page_id
                    break

            # فتح أول صفحة يملك المستخدم صلاحيتها
            if first_permitted_page is not None:
                self.switch_page(first_permitted_page)
                if self.nav_group.button(first_permitted_page):
                    self.nav_group.button(first_permitted_page).setChecked(True)
            else:
                logging.warning("User has no permitted pages to display.")
        self.auto_backup_thread = None
        if self.data_manager and not self.connection_error:
            import ui.main_window as _main_window_pkg
            self.auto_backup_thread = _main_window_pkg.AutoBackupWorker(self.data_manager)
            self.auto_backup_thread.start()
            # Silent automatic Year-End Closing / Rollover (zero-downtime, idempotent, runs off UI thread)
            try:
                import threading as _threading
                from database.fiscal_year_manager import ensure_auto_year_rollover as _auto_fy
                _fy_db = getattr(self.data_manager, "db", None)
                if _fy_db is not None:
                    _threading.Thread(
                        target=lambda: _auto_fy(_fy_db),
                        name="AutoFiscalYearRollover",
                        daemon=True,
                    ).start()
            except Exception as _fy_err:
                logging.warning(f"Auto fiscal year rollover skipped: {_fy_err}")

        self._setup_backup_status_pill()
        self._setup_client_updater()

        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _prewarm_bureaux_if_allowed(self):
        """Disabled: Bureaux loads lazily on navigation (or via ensure_order_desk_loaded) to keep startup responsive."""
        return

    def _setup_client_updater(self):
        """Silent updater controller (writes health flag on post-update startup; zero in-app UI clutter)."""
        self.update_controller = None
        if not self.data_manager or self.connection_error:
            return
        try:
            from updater.client_updater import ClientUpdateController
            self.update_controller = ClientUpdateController(self.data_manager, parent=self)
            self.update_controller.start()
        except Exception as exc:
            logging.warning(f"ClientUpdateController skipped: {exc}")

    def _setup_backup_status_pill(self):
        """Compact always-visible backup health indicator in the bottom status bar."""
        self.backup_status_btn = QPushButton(tr("main_window.backup.pill_loading"))
        self.backup_status_btn.setCursor(Qt.PointingHandCursor)
        self.backup_status_btn.setFixedHeight(22)
        self.backup_status_btn.clicked.connect(self._on_backup_status_clicked)
        self.statusBar().addPermanentWidget(self.backup_status_btn)
        self.refresh_backup_status_pill()
        self._backup_status_timer = QTimer(self)
        self._backup_status_timer.setInterval(5 * 60 * 1000)
        self._backup_status_timer.timeout.connect(self.refresh_backup_status_pill)
        self._backup_status_timer.start()

    @staticmethod
    def _format_backup_status_texts(info):
        """Format backup status pill label and detail summary in the active UI language."""
        paths = list(info.get("paths") or [])
        if "existing_paths" in info and info.get("existing_paths") is not None:
            existing_paths = [str(p) for p in info["existing_paths"] if p]
        else:
            existing_paths = [str(p) for p in paths if p and os.path.isdir(str(p))]
        if not paths:
            return tr("main_window.backup.not_configured_short"), tr("main_window.backup.not_configured_detail")
        if not existing_paths:
            return (
                tr("main_window.backup.dir_missing_short"),
                tr("main_window.backup.dir_missing_detail", paths="\n".join(str(p) for p in paths)),
            )
        latest_file = info.get("latest_file")
        if not latest_file:
            return tr("main_window.backup.no_backup_short"), tr("main_window.backup.no_backup_detail")

        age_hours = float(info.get("age_hours") or 0.0)
        if age_hours < 1:
            age_txt = tr("main_window.backup.age_lt_hour")
        elif age_hours < 24:
            age_txt = tr("main_window.backup.age_hours", count=int(age_hours))
        else:
            age_txt = tr("main_window.backup.age_days", count=int(age_hours // 24))

        level = info.get("level")
        if level == "ok":
            short = tr("main_window.backup.status_ok_short", age=age_txt)
        elif level == "warn":
            short = tr("main_window.backup.status_warn_short", age=age_txt)
        else:
            short = tr("main_window.backup.status_old_short", age=age_txt)

        mode_txt = tr("main_window.backup.mode_auto_on") if info.get("enabled") else tr("main_window.backup.mode_auto_off")
        dt = info.get("latest_time")
        dt_str = dt.strftime("%Y-%m-%d %H:%M") if dt is not None else "—"
        detail = tr(
            "main_window.backup.detail_fmt",
            mode=mode_txt,
            file=os.path.basename(str(latest_file)),
            date=dt_str,
            age=age_txt,
            folders=", ".join(existing_paths),
        )
        return short, detail

    def _apply_backup_status_info(self, info):
        if not isinstance(info, dict) or not hasattr(self, "backup_status_btn"):
            return
        self._last_backup_status_info = info
        short_label, detail = self._format_backup_status_texts(info)
        self.backup_status_btn.setText(short_label)
        self.backup_status_btn.setToolTip(detail)
        from ..icons import get_duotone_icon
        from PySide6.QtCore import QSize as _QSize
        icon_name = "cloud_backup" if info.get("level") == "ok" else "alert_warning"
        self.backup_status_btn.setIcon(get_duotone_icon(icon_name, 14))
        self.backup_status_btn.setIconSize(_QSize(14, 14))
        palette = {
            "ok": ("#ECFDF5", "#065F46", "#6EE7B7"),
            "warn": ("#FFFBEB", "#92400E", "#FCD34D"),
            "danger": ("#FEF2F2", "#991B1B", "#FCA5A5"),
        }
        bg, fg, br = palette.get(info.get("level"), palette["warn"])
        self.backup_status_btn.setStyleSheet(
            f"QPushButton {{ background:{bg}; color:{fg}; border:1px solid {br}; "
            f"border-radius:10px; padding:0 10px; font-size:11px; font-weight:700; }}"
            f"QPushButton:hover {{ border-width:1.5px; }}"
        )

    def refresh_backup_status_pill(self):
        if not hasattr(self, "backup_status_btn") or not self.data_manager:
            return
        dm = self.data_manager

        def _fetch():
            info = get_backup_status_summary(dm)
            if isinstance(info, dict):
                paths = list(info.get("paths") or [])
                existing_paths = [str(p) for p in paths if p and os.path.isdir(str(p))]
                info = dict(info, existing_paths=existing_paths)
            return info

        def _on_error(exc):
            logging.debug(f"Backup status check skipped: {exc}")

        run_async(
            self,
            "backup_status_pill",
            _fetch,
            self._apply_backup_status_info,
            on_error=_on_error,
        )

    def _on_backup_status_clicked(self):
        if not self.data_manager:
            return
        info = get_backup_status_summary(self.data_manager)
        _short_label, detail = self._format_backup_status_texts(info)
        box = QMessageBox(self)
        box.setWindowTitle(tr("main_window.backup.dialog_title"))
        box.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        box.setText(detail)
        btn_now = None
        if info["paths"] and getattr(self.data_manager, "db", None):
            btn_now = box.addButton(tr("main_window.backup.btn_now"), QMessageBox.ActionRole)
        btn_close = box.addButton(tr("common.close"), QMessageBox.RejectRole)
        box.setDefaultButton(btn_close)
        box.exec()
        if btn_now and box.clickedButton() == btn_now:
            try:
                from ui.widgets.settings.local_settings import get_local_settings_store
                cfg = get_local_settings_store(self.data_manager).load_general()
                ok, msg = self.data_manager.db.create_multi_backup(
                    info["paths"],
                    cfg.get("auto_backup_password", ""),
                    is_auto=False,
                    max_auto_backups=int(cfg.get("auto_backup_max_files", 5)),
                )
                if ok:
                    QMessageBox.information(self, tr("main_window.backup.success_title"), tr("main_window.backup.success_msg", path=msg))
                else:
                    QMessageBox.warning(self, tr("main_window.backup.fail_title"), str(msg))
            except Exception as exc:
                QMessageBox.warning(self, tr("common.error"), str(exc))
            self.refresh_backup_status_pill()

    def load_stylesheet(self):
        try:
            content = load_stylesheet_content("ui/styles.qss")
            if not content:
                style_path = get_brand_resource_path("ui/styles.qss")
                style_file = QFile(style_path)
                if style_file.open(QFile.ReadOnly | QFile.Text):
                    stream = QTextStream(style_file)
                    content = stream.readAll()
                    style_file.close()
            if content:
                app = QApplication.instance()
                if app:
                    # Apply ONCE at QApplication level; duplicating it on MainWindow doubles Qt style-cascade/repolish cost!
                    if app.styleSheet() != content:
                        app.setStyleSheet(content)
                else:
                    self.setStyleSheet(content)
        except Exception as e:
            logging.error(f"Error loading stylesheet: {e}")

    def _stop_background_workers(self):
        """Stop timers, background threads, and UI async loader tasks cleanly."""
        timer = getattr(self, "_backup_status_timer", None)
        if timer is not None:
            try:
                timer.stop()
            except Exception:
                pass
        if self.auto_backup_thread and self.auto_backup_thread.isRunning():
            logging.info("Stopping auto-backup thread...")
            self.auto_backup_thread.stop()
        if getattr(self, "update_controller", None):
            self.update_controller.stop()
        shutdown_async_loader()
        if getattr(self, "want_logout", False):
            # Re-arm after draining so the subsequent login session can run async loads.
            reset_async_loader()

    def closeEvent(self, event):
        """تأكيد الخروج وإيقاف المهام الخلفية قبل إغلاق التطبيق."""
        if getattr(self, "_skip_close_confirm", False):
            self._stop_background_workers()
            event.accept()
            return
        # إظهار رسالة تأكيد باللغة الفرنسية (لتطابق باقي النظام)
        reply = QMessageBox.question(
            self,
            tr("nav.exit_title"),
            tr("nav.exit_confirm"),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        # إذا وافق المستخدم على الخروج
        if reply == QMessageBox.Yes:
            self._stop_background_workers()

            # قبول حدث الإغلاق (يتم إغلاق البرنامج)
            event.accept()
        else:
            # تجاهل حدث الإغلاق (يبقى البرنامج مفتوحاً)
            event.ignore()

    def logout(self):
        """تسجيل الخروج مع طلب التأكيد"""
        ans = QMessageBox.question(
            self,
            tr("common.confirm"),
            tr("nav.logout_confirm"),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if ans == QMessageBox.Yes:
            self.want_logout = True

            from PySide6.QtCore import QSettings
            settings = QSettings(get_organization_name(), get_settings_app_name())

            self.close()
