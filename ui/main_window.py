# ui\main_window.py

import os
import logging
from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                               QStackedWidget, QLabel, QPushButton, QFrame, QButtonGroup,
                               QTabWidget, QMessageBox, QApplication, QScrollArea, QProgressBar)
from PySide6.QtCore import Qt, QSize, QFile, QTextStream, QPropertyAnimation, QEasingCurve, QParallelAnimationGroup, QTimer
from PySide6.QtGui import QPixmap, QIcon
import qtawesome as qta
import json
from .icons import get_colored_tile_icon, get_duotone_icon

from .widgets.master_data.suppliers_tab import SuppliersTab
from .widgets.master_data.products_tab import ProductsTab
from .widgets.dashboard.dashboard_view import DashboardTab
from .widgets.procurement.procurement_tabs import ProcurementTab
from .widgets.inventory.inventory_tabs import InventoryTab
from .widgets.master_data.manufacturers_tab import ManufacturersTab
from .widgets.settings.settings_tab import SettingsTab
from .widgets.settings.local_settings import LocalSettingsStore
from .widgets.master_data.product_families_tab import ProductFamiliesTab
from .widgets.users import UserManagementTab
from .widgets.history import MovementHistoryTab
from .widgets.appliance_desks import ApplianceWorkflowTab
from .hardware.raw_input_filter import MultiScannerHIDManager, WindowsRawInputFilter
from .navigation_permissions import (
    can_view_purchase_price,
    has_permission as check_permission,
    has_navigation_permission as check_navigation_permission,
)
from database.auto_backup_worker import AutoBackupWorker, get_backup_status_summary
from database import active_user_id
from i18n import get_translator, is_rtl, set_language as set_app_language, tr
from branding import (
    get_app_name,
    get_logo_path,
    get_organization_name,
    get_resource_path as get_brand_resource_path,
    get_settings_app_name,
    load_stylesheet_content,
)

class MainWindow(QMainWindow):
    def __init__(self, data_manager, current_user, connection_error=None):
        super().__init__()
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

        from .theme_tokens import install_dialog_screen_fit_filter
        install_dialog_screen_fit_filter()

        self.main_widget = QWidget()
        self.setCentralWidget(self.main_widget)
        self.main_layout = QHBoxLayout(self.main_widget)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)

        self._setup_sidebar()

        self._right_container = QWidget()
        self._right_layout = QVBoxLayout(self._right_container)
        self._right_layout.setContentsMargins(0, 0, 0, 0)
        self._right_layout.setSpacing(0)

        self._setup_update_banner()
        self._right_layout.addWidget(self.update_banner)

        self.content_area = QStackedWidget()
        self._right_layout.addWidget(self.content_area, 1)
        self.main_layout.addWidget(self._right_container)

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
            self.auto_backup_thread = AutoBackupWorker(self.data_manager)
            self.auto_backup_thread.start()

        self._setup_backup_status_pill()
        self._setup_client_updater()

        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        QTimer.singleShot(900, self._prewarm_bureaux_if_allowed)

    def _prewarm_bureaux_if_allowed(self):
        """Silently pre-build Bureaux (Order/Caisse/Dispatch) after startup so first click is instant."""
        try:
            if getattr(self, "connection_error", None) or getattr(self, "data_manager", None) is None:
                return
            if 14 in self.loaded_pages:
                return
            if not self.has_navigation_permission("nav_appliance_workflow"):
                return
            self._load_page(14)
        except Exception as exc:
            logging.debug(f"Bureaux prewarm skipped: {exc}")

    def _setup_update_banner(self):
        """Sleek hidden-by-default banner shown only when a LAN update is downloading or ready."""
        self.update_banner = QFrame()
        self.update_banner.setObjectName("LanUpdateBanner")
        self.update_banner.setVisible(False)
        self.update_banner.setStyleSheet(
            "QFrame#LanUpdateBanner { background:#0F766E; border-bottom:2px solid #064E3B; }"
            "QLabel { color:#FFFFFF; font-size:12.5px; font-weight:800; border:none; background:transparent; }"
        )
        bl = QHBoxLayout(self.update_banner)
        bl.setContentsMargins(14, 6, 14, 6)
        bl.setSpacing(10)

        self.lbl_update_banner = QLabel("")
        bl.addWidget(self.lbl_update_banner, 1)

        self.pb_update_banner = QProgressBar()
        self.pb_update_banner.setRange(0, 100)
        self.pb_update_banner.setFixedSize(160, 14)
        self.pb_update_banner.setTextVisible(False)
        self.pb_update_banner.setVisible(False)
        bl.addWidget(self.pb_update_banner)

        self.btn_update_apply_now = QPushButton("🔄 تحديث وإعادة تشغيل الآن")
        self.btn_update_apply_now.setCursor(Qt.PointingHandCursor)
        self.btn_update_apply_now.setFixedHeight(28)
        self.btn_update_apply_now.setVisible(False)
        self.btn_update_apply_now.setStyleSheet(
            "QPushButton { background:#FFFFFF; color:#0F766E; border:none; border-radius:6px; padding:0 12px; font-weight:900; }"
            "QPushButton:hover { background:#CCFBF1; }"
        )
        self.btn_update_apply_now.clicked.connect(self._on_apply_update_clicked)
        bl.addWidget(self.btn_update_apply_now)

        self.btn_update_later = QPushButton("لاحقاً")
        self.btn_update_later.setCursor(Qt.PointingHandCursor)
        self.btn_update_later.setFixedHeight(28)
        self.btn_update_later.setStyleSheet(
            "QPushButton { background:transparent; color:#FFFFFF; border:1px solid #99F6E4; border-radius:6px; padding:0 10px; font-weight:700; }"
            "QPushButton:hover { background:rgba(255,255,255,0.15); }"
        )
        self.btn_update_later.clicked.connect(self._on_update_later_clicked)
        bl.addWidget(self.btn_update_later)

        self._force_countdown_sec = 0
        self._force_postponed_once = False
        self._force_countdown_timer = QTimer(self)
        self._force_countdown_timer.setInterval(1000)
        self._force_countdown_timer.timeout.connect(self._tick_force_update_countdown)

    def _setup_client_updater(self):
        self.update_controller = None
        if not self.data_manager or self.connection_error:
            return
        try:
            from updater.client_updater import ClientUpdateController
            self.update_controller = ClientUpdateController(self.data_manager, parent=self)
            self.update_controller.status_changed.connect(self._on_updater_status)
            self.update_controller.update_ready.connect(self._on_updater_ready)
            self.update_controller.update_failed.connect(self._on_updater_failed)
            self.update_controller.start()
        except Exception as exc:
            logging.warning(f"ClientUpdateController skipped: {exc}")

    def _on_updater_status(self, state: str, pct: int, message: str):
        if state == "DOWNLOADING":
            self.lbl_update_banner.setText(f"⬇️ {message}")
            self.pb_update_banner.setValue(int(pct))
            self.pb_update_banner.setVisible(True)
            self.btn_update_apply_now.setVisible(False)
            self.update_banner.setVisible(True)
        elif state in ("UP_TO_DATE", "IDLE"):
            if not self.btn_update_apply_now.isVisible():
                self.update_banner.setVisible(False)
        # Keep Settings -> Updates tab label synced if loaded
        st_page = self.loaded_pages.get(4)
        if st_page is not None and hasattr(st_page, "tab_updates") and hasattr(st_page.tab_updates, "lbl_client_status"):
            st_page.tab_updates.lbl_client_status.setText(message)

    def _on_updater_ready(self, manifest: dict, _extracted_dir: str):
        ver = str(manifest.get("version") or "")
        bld = int(manifest.get("build_number") or 0)
        ver_label = f"{ver} (b{bld})" if bld > 0 else ver
        is_forced = bool(manifest.get("force_update") or manifest.get("is_mandatory"))
        self.pb_update_banner.setVisible(False)
        self.btn_update_apply_now.setVisible(True)
        self.update_banner.setVisible(True)
        if is_forced:
            self.update_banner.setStyleSheet(
                "QFrame#LanUpdateBanner { background:#B91C1C; border-bottom:2px solid #7F1D1D; }"
                "QLabel { color:#FFFFFF; font-size:12.5px; font-weight:800; border:none; background:transparent; }"
            )
            self._force_countdown_sec = 60
            self.btn_update_later.setVisible(not self._force_postponed_once)
            self.btn_update_later.setText("تأجيل 60ث (مرة واحدة)")
            self.lbl_update_banner.setText(f"🚀 تحديث إجباري {ver_label} جاهز — إعادة التشغيل خلال {self._force_countdown_sec} ثانية")
            self._force_countdown_timer.start()
        else:
            self.btn_update_later.setVisible(True)
            self.btn_update_later.setText("لاحقاً")
            self.lbl_update_banner.setText(f"✅ الإصدار الجديد {ver_label} جاهز بعد التحقق — اضغط للتحديث بعد إنهاء عملك")

    def _tick_force_update_countdown(self):
        self._force_countdown_sec -= 1
        if self._force_countdown_sec <= 0:
            self._force_countdown_timer.stop()
            self._on_apply_update_clicked(skip_confirm=True)
            return
        self.lbl_update_banner.setText(
            f"🚀 تحديث إجباري جاهز — إعادة التشغيل التلقائية خلال {self._force_countdown_sec} ثانية"
        )

    def _on_update_later_clicked(self):
        if self._force_countdown_timer.isActive():
            if not self._force_postponed_once:
                self._force_postponed_once = True
                self._force_countdown_sec = 60
                self.btn_update_later.setVisible(False)
                self.lbl_update_banner.setText("⏳ تم تأجيل التحديث 60 ثانية (آخر مهلة)...")
            return
        self.update_banner.setVisible(False)

    def _on_updater_failed(self, err: str):
        self.pb_update_banner.setVisible(False)
        if not self.btn_update_apply_now.isVisible():
            self.update_banner.setVisible(False)
        logging.warning(f"LAN update notice: {err}")

    def _on_apply_update_clicked(self, skip_confirm: bool = False):
        if not getattr(self, "update_controller", None):
            return
        self._force_countdown_timer.stop()
        if not skip_confirm:
            reply = QMessageBox.question(
                self,
                "تأكيد التحديث",
                "سيتم إغلاق البرنامج الآن، استبدال الملف التنفيذي ومجلد _internal بالكامل، ثم إعادة التشغيل تلقائياً.\n"
                "(ملف .env وجميع بياناتك محفوظة ولن تُلمس.)\n\nهل تريد المتابعة؟",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if reply != QMessageBox.Yes:
                return
        ok, msg = self.update_controller.apply_ready_update()
        if not ok:
            QMessageBox.warning(self, "تحديث", msg)
            return
        # Stop background workers and quit cleanly so the external updater can swap files immediately
        if self.auto_backup_thread and self.auto_backup_thread.isRunning():
            self.auto_backup_thread.stop()
        self.update_controller.stop()
        self._skip_close_confirm = True
        QApplication.quit()

    def _setup_backup_status_pill(self):
        """Compact always-visible backup health indicator in the bottom status bar."""
        self.backup_status_btn = QPushButton("💾 النسخ الاحتياطي...")
        self.backup_status_btn.setCursor(Qt.PointingHandCursor)
        self.backup_status_btn.setFixedHeight(22)
        self.backup_status_btn.clicked.connect(self._on_backup_status_clicked)
        self.statusBar().addPermanentWidget(self.backup_status_btn)
        self.refresh_backup_status_pill()
        self._backup_status_timer = QTimer(self)
        self._backup_status_timer.setInterval(5 * 60 * 1000)
        self._backup_status_timer.timeout.connect(self.refresh_backup_status_pill)
        self._backup_status_timer.start()

    def refresh_backup_status_pill(self):
        if not hasattr(self, "backup_status_btn") or not self.data_manager:
            return
        try:
            info = get_backup_status_summary(self.data_manager)
        except Exception as exc:
            logging.debug(f"Backup status check skipped: {exc}")
            return
        self.backup_status_btn.setText(info["short_label"])
        self.backup_status_btn.setToolTip(info["detail"])
        palette = {
            "ok": ("#ECFDF5", "#065F46", "#6EE7B7"),
            "warn": ("#FFFBEB", "#92400E", "#FCD34D"),
            "danger": ("#FEF2F2", "#991B1B", "#FCA5A5"),
        }
        bg, fg, br = palette.get(info["level"], palette["warn"])
        self.backup_status_btn.setStyleSheet(
            f"QPushButton {{ background:{bg}; color:{fg}; border:1px solid {br}; "
            f"border-radius:10px; padding:0 10px; font-size:11px; font-weight:700; }}"
            f"QPushButton:hover {{ border-width:1.5px; }}"
        )

    def _on_backup_status_clicked(self):
        if not self.data_manager:
            return
        info = get_backup_status_summary(self.data_manager)
        box = QMessageBox(self)
        box.setWindowTitle("حالة النسخ الاحتياطي (حماية البيانات)")
        box.setLayoutDirection(Qt.RightToLeft)
        box.setText(info["detail"])
        btn_now = None
        if info["paths"] and getattr(self.data_manager, "db", None):
            btn_now = box.addButton("💾 نسخ احتياطي الآن", QMessageBox.ActionRole)
        btn_close = box.addButton("إغلاق", QMessageBox.RejectRole)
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
                    QMessageBox.information(self, "تم النسخ الاحتياطي", f"✅ تم حفظ نسخة احتياطية جديدة بنجاح:\n{msg}")
                else:
                    QMessageBox.warning(self, "فشل النسخ الاحتياطي", str(msg))
            except Exception as exc:
                QMessageBox.warning(self, "خطأ", str(exc))
            self.refresh_backup_status_pill()




    def open_product_history(self, search_text):
        """تستقبل طلب البحث من صفحة المخزون وتفتح السجل"""
        # 1. الانتقال لصفحة السجل (رقم 7)
        self.switch_page(7)

        # 2. تحديث الزر الجانبي ليظهر كمحدد
        if self.nav_group.button(7):
            self.nav_group.button(7).setChecked(True)

        # 3. الوصول للكائن الخاص بصفحة السجل
        history_widget = self.loaded_pages.get(7)

        if history_widget:
            # 4. وضع النص في مربع البحث (نفترض أن اسمه search_input)
            if hasattr(history_widget, 'search_input'):
                history_widget.search_input.setText(search_text)

                # 5. تشغيل عملية البحث/الفلترة
                # نحاول استدعاء دوال التحديث المعتادة
                if hasattr(history_widget, 'filter_data'):
                    history_widget.filter_data()
                elif hasattr(history_widget, 'load_data'):
                    history_widget.load_data()
                if hasattr(history_widget, 'on_search_changed'): # احتمال آخر
                     history_widget.on_search_changed(search_text)

    def open_product_receptions(self, product_id: int, product_name: str = ""):
        """فتح تبويب وصول الاستلام مفلترة لعرض الوصولات التي تحتوي على المنتوج المحدد."""
        if not (self.has_navigation_permission("nav_procurement") and self.has_permission("tab_proc_reception")):
            return
        self.switch_page(2)
        if self.nav_group.button(2):
            self.nav_group.button(2).setChecked(True)
        proc_widget = self.loaded_pages.get(2)
        if proc_widget and hasattr(proc_widget, 'history_tab'):
            if hasattr(proc_widget, 'tabs'):
                idx = proc_widget.tabs.indexOf(proc_widget.history_tab)
                if idx != -1:
                    proc_widget.tabs.setCurrentIndex(idx)
            proc_widget.history_tab.show_history_for_product(product_id, product_name)

    def load_stylesheet(self):
        try:
            content = load_stylesheet_content("ui/styles.qss")
            if content:
                self.setStyleSheet(content)
                app = QApplication.instance()
                if app:
                    app.setStyleSheet(content)
            else:
                style_path = get_brand_resource_path("ui/styles.qss")
                style_file = QFile(style_path)
                if style_file.open(QFile.ReadOnly | QFile.Text):
                    stream = QTextStream(style_file)
                    content = stream.readAll()
                    self.setStyleSheet(content)
                    app = QApplication.instance()
                    if app:
                        app.setStyleSheet(content)
                    style_file.close()
        except Exception as e:
            logging.error(f"Error loading stylesheet: {e}")

    def update_header_layout(self, compact):
        if self.header_container.layout():
            old_layout = self.header_container.layout()
            old_layout.removeWidget(self.btn_toggle)
            old_layout.removeWidget(self.logo_label)
            old_layout.removeWidget(self.text_container)
            self.btn_toggle.setParent(self.header_container)
            self.logo_label.setParent(self.header_container)
            self.text_container.setParent(self.header_container)
            QWidget().setLayout(old_layout)

        if compact:
            layout = QVBoxLayout(self.header_container)
            layout.setContentsMargins(0, 8, 0, 6)
            layout.setSpacing(6)
            self.header_container.setFixedHeight(84)
            layout.addWidget(self.btn_toggle, alignment=Qt.AlignHCenter)
            layout.addWidget(self.logo_label, alignment=Qt.AlignHCenter)
            self.text_container.hide()
            self.btn_toggle.show()
            self.logo_label.show()
        else:
            layout = QHBoxLayout(self.header_container)
            layout.setContentsMargins(14, 8, 12, 8)
            layout.setSpacing(10)
            self.header_container.setFixedHeight(68)
            layout.addWidget(self.logo_label)
            layout.addWidget(self.text_container)
            layout.addStretch()
            layout.addWidget(self.btn_toggle)
            self.text_container.show()
            self.btn_toggle.show()
            self.logo_label.show()

    def _setup_sidebar(self):
        self.sidebar_container = QFrame()
        self.sidebar_container.setObjectName("sidebar_container")
        self.sidebar_container.setProperty("state", "expanded")
        self.sidebar_container.setFixedWidth(self.sidebar_full_width)

        sidebar_layout = QVBoxLayout(self.sidebar_container)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(6)

        self.header_container = QWidget()
        self.header_container.setObjectName("header_container")
        self.header_container.setFixedHeight(80)

        self.logo_label = QLabel()
        logo_path = get_logo_path()
        if os.path.exists(logo_path):
            self.logo_pixmap = QPixmap(logo_path)
        else:
            self.logo_pixmap = qta.icon('fa5s.heartbeat', color='#007572').pixmap(QSize(64, 64))
        self.logo_label.setPixmap(self.logo_pixmap.scaled(35, 35, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.logo_label.setFixedSize(35, 35)

        self.text_container = QWidget()
        text_layout = QVBoxLayout(self.text_container)
        text_layout.setContentsMargins(0, 2, 0, 2)
        text_layout.setSpacing(0)
        lbl_title = QLabel(get_app_name())
        lbl_title.setStyleSheet("font-family: 'Cairo', 'Segoe UI', sans-serif; font-size: 17px; font-weight: 900; color: #0F172A; letter-spacing: 0.2px;")
        self.lbl_sub = QLabel(tr("nav.subtitle"))
        self.lbl_sub.setStyleSheet("font-size: 10px; font-weight: 700; color: #0D9488; letter-spacing: 0.8px;")
        text_layout.addWidget(lbl_title)
        text_layout.addWidget(self.lbl_sub)

        self.btn_toggle = QPushButton()
        self.btn_toggle.setObjectName("btn_sidebar_toggle")
        self.btn_toggle.setIcon(get_duotone_icon("collapse", size=18))
        self.btn_toggle.setIconSize(QSize(18, 18))
        self.btn_toggle.setFixedSize(34, 34)
        self.btn_toggle.setCursor(Qt.PointingHandCursor)
        self.btn_toggle.setToolTip(tr("nav.collapse_sidebar"))
        self.btn_toggle.clicked.connect(self.toggle_sidebar_compact)

        self.update_header_layout(compact=False)
        sidebar_layout.addWidget(self.header_container)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("background-color: #E2E8F0; margin: 0px 14px;")
        line.setFixedHeight(1)
        sidebar_layout.addWidget(line)
        sidebar_layout.addSpacing(8)

        self.nav_group = QButtonGroup(self)
        self.nav_group.idClicked.connect(self.switch_page)

        buttons_info = [
            (0, tr("nav.dashboard"), "dashboard"),
            (1, tr("nav.master_data"), "master_data"),
            (16, tr("nav.clients"), "clients"),
            (2, tr("nav.procurement"), "procurement"),
            (3, tr("nav.inventory"), "inventory"),
            (14, tr("nav.bureaux"), "barcode_scan"),
            (17, tr("nav.bons"), "kpi_wallet"),
            (19, tr("nav.treasury"), "treasury"),
            (20, tr("nav.decharges"), "return_arrow"),
            (15, tr("nav.sav"), "wrench_sav"),
            (7, tr("nav.history"), "history"),
            (5, tr("nav.users"), "users"),
            (4, tr("nav.settings"), "settings"),
        ]

        nav_scroll = QScrollArea()
        nav_scroll.setObjectName("sidebar_scroll")
        nav_scroll.setFrameShape(QFrame.NoFrame)
        nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        nav_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        nav_scroll.setWidgetResizable(True)
        nav_scroll.setStyleSheet("QScrollArea#sidebar_scroll { background: transparent; border: none; }")

        nav_widget = QWidget()
        nav_widget.setObjectName("sidebar_nav_widget")
        nav_widget.setStyleSheet("QWidget#sidebar_nav_widget { background: transparent; border: none; }")
        nav_layout = QVBoxLayout(nav_widget)
        nav_layout.setContentsMargins(0, 2, 0, 2)
        nav_layout.setSpacing(3)

        # Modern SaaS colored-tile icon palette (rounded badge + crisp white glyph)
        _nav_tile_colors = {
            0: "#2563EB",   # Dashboard — Royal Blue
            1: "#4F46E5",   # Master Data — Indigo
            16: "#0891B2",  # Clients — Cyan
            2: "#D97706",   # Procurement — Amber
            3: "#0284C7",   # Stock / Inventory — Sky Blue (requested!)
            14: "#0F766E",  # Bureaux — Brand Teal
            17: "#059669",  # Bons — Emerald
            19: "#7C3AED",  # Trésorerie — Violet
            20: "#EA580C",  # Décharges — Orange
            15: "#E11D48",  # SAV — Rose
            7: "#475569",   # History — Slate
            5: "#9333EA",   # Users — Purple
            4: "#334155",   # Settings — Deep Slate
        }

        for btn_id, text, icon_key in buttons_info:
            tile_bg = _nav_tile_colors.get(btn_id, "#0F766E")
            icon = get_colored_tile_icon(icon_key, bg_hex=tile_bg, size=64, fg_hex="#FFFFFF")
            btn = QPushButton(text)
            btn.setIcon(icon)
            btn.setIconSize(QSize(26, 26))
            btn.setCheckable(True)
            btn.setMinimumHeight(42)
            btn.setProperty("class", "nav_button")
            btn.setCursor(Qt.PointingHandCursor)
            self.button_texts[btn] = text
            if btn_id in self.button_tooltips:
                btn.setToolTip(self.button_tooltips[btn_id])
            self.nav_group.addButton(btn, btn_id)
            nav_layout.addWidget(btn)

        # Admin-only shortcut to the live Carrier GPS Tracking Map
        _cur_role = str(
            (self.current_user or {}).get("Role")
            or (self.current_user or {}).get("role")
            or ""
        ).strip().lower()
        if _cur_role in ("admin", "superadmin", "administrator"):
            self.btn_money_audit = QPushButton("الرقابة المالية")
            self.btn_money_audit.setIcon(get_colored_tile_icon("shield", bg_hex="#B91C1C", size=64, fg_hex="#FFFFFF"))
            self.btn_money_audit.setIconSize(QSize(26, 26))
            self.btn_money_audit.setMinimumHeight(42)
            self.btn_money_audit.setProperty("class", "nav_button")
            self.btn_money_audit.setCursor(Qt.PointingHandCursor)
            self.btn_money_audit.setToolTip("🛡️ سجل الرقابة المالية الدائم (للأدمين فقط — غير قابل للحذف)")
            self.btn_money_audit.clicked.connect(self._open_money_audit)
            self.button_texts[self.btn_money_audit] = "الرقابة المالية"
            nav_layout.addWidget(self.btn_money_audit)
        nav_layout.addStretch()
        nav_scroll.setWidget(nav_widget)
        sidebar_layout.addWidget(nav_scroll, 1)

        self.btn_logout = QPushButton(tr("nav.logout"))
        self.btn_logout.setIcon(get_colored_tile_icon("logout", bg_hex="#DC2626", size=64, fg_hex="#FFFFFF"))
        self.btn_logout.setIconSize(QSize(24, 24))
        self.btn_logout.setProperty("class", "logout_button")
        self.btn_logout.setCursor(Qt.PointingHandCursor)
        self.btn_logout.clicked.connect(self.logout)
        self.button_texts[self.btn_logout] = tr("nav.logout")
        sidebar_layout.addWidget(self.btn_logout)

        self.main_layout.addWidget(self.sidebar_container)

    def _open_admin_drivers_map(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from api.driver_portal import get_lan_ip
        url = f"http://{get_lan_ip()}:8787/admin/drivers-map"
        QDesktopServices.openUrl(QUrl(url))

    def _open_money_audit(self):
        from ui.widgets.money_audit_dialog import MoneyAuditDialog
        dlg = MoneyAuditDialog(parent=self, data_manager=self.data_manager)
        dlg.exec()

    def _open_warehouse_tasks(self):
        from ui.widgets.appliance_desks.warehouse_task_dialog import WarehouseTaskDialog
        dlg = WarehouseTaskDialog(data_manager=self.data_manager, parent=self)
        dlg.exec()

    def retranslate_ui(self):
        """Met à jour dynamiquement la direction RTL/LTR et les textes de la fenêtre principale."""
        rtl_flag = is_rtl()
        direction = Qt.LayoutDirection.RightToLeft if rtl_flag else Qt.LayoutDirection.LeftToRight
        self.setLayoutDirection(direction)
        self.setProperty("rtl", rtl_flag)
        self.sidebar_container.setProperty("rtl", rtl_flag)

        full_name = (
            self.current_user.get('Full_Name') or tr("nav.default_user")
            if self.current_user else tr("nav.guest")
        )
        self.setWindowTitle(f"{get_app_name()} | {full_name}")

        if hasattr(self, "lbl_sub"):
            self.lbl_sub.setText(tr("nav.subtitle"))

        self.button_tooltips = {
            btn_id: tr(key) for btn_id, key in self.nav_tooltip_keys.items()
        }

        for btn_id, key in self.nav_text_keys.items():
            btn = self.nav_group.button(btn_id)
            if btn:
                text = tr(key)
                self.button_texts[btn] = text
                if self.is_sidebar_expanded:
                    btn.setText(text)
                    btn.setToolTip(self.button_tooltips.get(btn_id, ""))
                else:
                    btn.setText("")
                    btn.setToolTip(self.button_tooltips.get(btn_id, text.replace("&&", "&")))

        logout_text = tr("nav.logout")
        self.button_texts[self.btn_logout] = logout_text
        if self.is_sidebar_expanded:
            self.btn_logout.setText(logout_text)
            self.btn_logout.setToolTip("")
        else:
            self.btn_logout.setText("")
            self.btn_logout.setToolTip(logout_text)

        self.btn_toggle.setToolTip(
            tr("nav.collapse_sidebar") if self.is_sidebar_expanded else tr("nav.expand_sidebar")
        )

        # Mettre à jour les titres des onglets des pages chargées (0, 1, 2, 3, 4)
        self._retranslate_loaded_page_tabs()

        for w in (self, self.sidebar_container):
            w.style().unpolish(w)
            w.style().polish(w)

    def _retranslate_loaded_page_tabs(self):
        """Met à jour dynamiquement les titres des sous-onglets des pages déjà chargées."""
        page_tab_mappings = {
            0: (
                ("page_overview", "tabs_main.dashboard.overview"),
                ("page_monthly_profit", "tabs_main.dashboard.monthly_profit"),
                ("page_alerts", "tabs_main.dashboard.alerts"),
            ),
            1: (
                ("tab_products", "tabs_main.master_data.products"),
                ("tab_families", "tabs_main.master_data.families"),
                ("tab_suppliers", "tabs_main.master_data.suppliers"),
                ("tab_manufacturers", "tabs_main.master_data.manufacturers"),
                ("tab_decharge_types", "tabs_main.master_data.decharge_types"),
                ("tab_transporters", "tabs_main.master_data.transporters"),
            ),
            2: (
                ("history_tab", "tabs_main.procurement.reception"),
                ("reclamation_tab", "tabs_main.procurement.reclamation"),
            ),
            3: (
                ("batches_tab", "tabs_main.inventory.batches"),
            ),
        }

        for page_id in (0, 1, 2, 3, 4):
            widget = self.loaded_pages.get(page_id)
            if widget is None:
                continue
            if hasattr(widget, "retranslate_tab_titles"):
                widget.retranslate_tab_titles()
            elif page_id in page_tab_mappings and hasattr(widget, "tabs"):
                for attr_name, i18n_key in page_tab_mappings[page_id]:
                    sub_tab = getattr(widget, attr_name, None)
                    if sub_tab is not None:
                        idx = widget.tabs.indexOf(sub_tab)
                        if idx != -1:
                            widget.tabs.setTabText(idx, tr(i18n_key))

    def toggle_sidebar_compact(self):
        if self.sidebar_container.width() == 0:
            return
        target_width = self.sidebar_compact_width if self.is_sidebar_expanded else self.sidebar_full_width
        self.anim = QPropertyAnimation(self.sidebar_container, b"minimumWidth")
        self.anim.setDuration(250)
        self.anim.setStartValue(self.sidebar_container.width())
        self.anim.setEndValue(target_width)
        self.anim.setEasingCurve(QEasingCurve.InOutQuad)
        self.anim.start()
        self.anim_max = QPropertyAnimation(self.sidebar_container, b"maximumWidth")
        self.anim_max.setDuration(250)
        self.anim_max.setStartValue(self.sidebar_container.width())
        self.anim_max.setEndValue(target_width)
        self.anim_max.start()

        if self.is_sidebar_expanded:
            self.sidebar_container.setProperty("state", "compact")
            self.update_header_layout(compact=True)
            self.btn_toggle.setIcon(get_duotone_icon("expand", size=18))
            self.btn_toggle.setToolTip(tr("nav.expand_sidebar"))
            for btn in self.nav_group.buttons() + [self.btn_logout]:
                btn.setText("")
                btn_id = self.nav_group.id(btn)
                if btn_id in self.button_tooltips:
                    btn.setToolTip(self.button_tooltips[btn_id])
                else:
                    btn.setToolTip(self.button_texts.get(btn, "").replace("&&", "&"))
        else:
            self.sidebar_container.setProperty("state", "expanded")
            self.update_header_layout(compact=False)
            self.btn_toggle.setIcon(get_duotone_icon("collapse", size=18))
            self.btn_toggle.setToolTip(tr("nav.collapse_sidebar"))
            for btn in self.nav_group.buttons() + [self.btn_logout]:
                btn.setText(self.button_texts[btn])
                btn_id = self.nav_group.id(btn)
                if btn_id in self.button_tooltips:
                    btn.setToolTip(self.button_tooltips[btn_id])
                else:
                    btn.setToolTip("")

        self.is_sidebar_expanded = not self.is_sidebar_expanded
        self.sidebar_container.style().unpolish(self.sidebar_container)
        self.sidebar_container.style().polish(self.sidebar_container)

    def closeEvent(self, event):
        """تأكيد الخروج وإيقاف المهام الخلفية قبل إغلاق التطبيق."""
        if getattr(self, "_skip_close_confirm", False):
            if self.auto_backup_thread and self.auto_backup_thread.isRunning():
                self.auto_backup_thread.stop()
            if getattr(self, "update_controller", None):
                self.update_controller.stop()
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
            # إيقاف خيط النسخ الاحتياطي التلقائي إن وجد
            if self.auto_backup_thread and self.auto_backup_thread.isRunning():
                logging.info("Stopping auto-backup thread...")
                self.auto_backup_thread.stop()
            if getattr(self, "update_controller", None):
                self.update_controller.stop()

            # قبول حدث الإغلاق (يتم إغلاق البرنامج)
            event.accept()
        else:
            # تجاهل حدث الإغلاق (يبقى البرنامج مفتوحاً)
            event.ignore()

    def apply_permissions(self, reload_pages=False):
        """التحكم في ظهور أزرار القائمة الجانبية بناءً على الصلاحيات"""
        if not self.current_user: return

        # ربط المعرف (ID) الخاص بالزر بمفتاح الصلاحية (Permission Key)
        mapping = {
            0: "nav_dashboard",
            1: "nav_data",
            16: "nav_clients",
            2: "nav_procurement",
            3: "nav_inventory",
            14: "nav_appliance_workflow",
            17: "nav_bons",
            19: "nav_treasury",
            20: "nav_decharges",
            15: "nav_sav",
            7: "nav_history",  # واجهة السجل المستقلة
            5: "tab_users",
            4: "nav_settings"
        }
        for btn_id, perm in mapping.items():
            btn = self.nav_group.button(btn_id)
            if btn:
                btn.setVisible(self.has_navigation_permission(perm))

        if reload_pages:
            current_idx = self.content_area.currentIndex()
            for pid in list(self.loaded_pages.keys()):
                if pid != current_idx:
                    if pid == 14:
                        od = getattr(self.loaded_pages.get(pid), "order_desk", None)
                        sessions = getattr(od, "_sessions", {}) if od is not None else {}
                        if len(sessions) > 1 or any(
                            s.get("cart") or s.get("source") == "mobile" or s.get("client_id") or s.get("client_name")
                            for s in sessions.values()
                        ):
                            continue
                    old_w = self.loaded_pages.pop(pid, None)
                    if old_w is not None:
                        self.content_area.removeWidget(old_w)
                        self.content_area.insertWidget(pid, QWidget())
                        old_w.deleteLater()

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

    def _init_placeholders(self):
        for i in range(22):
            self.content_area.addWidget(QWidget())

    def has_permission(self, perm_key):
        return check_permission(self.current_user, perm_key)

    def has_navigation_permission(self, perm_key):
        return check_navigation_permission(self.current_user, perm_key)

    def _load_page(self, page_id):
        """تحميل الواجهات وإضافة التبويبات بناءً على الصلاحيات المخصصة"""
        if page_id in self.loaded_pages:
            return self.loaded_pages[page_id]

        widget = None

        # --- 0. Dashboard ---
        if page_id == 0:
            widget = DashboardTab(self.data_manager)
            widget.tabs.setIconSize(QSize(16, 16))
            if self.has_permission("tab_dash_overview"):
                widget.tabs.addTab(widget.page_overview, get_duotone_icon("dashboard", 16), tr("tabs_main.dashboard.overview"))
            if self.has_permission("tab_dash_overview") and can_view_purchase_price(self.current_user):
                widget.tabs.addTab(widget.page_monthly_profit, get_duotone_icon("profit_chart", 16), tr("tabs_main.dashboard.monthly_profit"))
            if self.has_permission("tab_dash_alerts"):
                widget.tabs.addTab(widget.page_alerts, get_duotone_icon("alert_warning", 16), tr("tabs_main.dashboard.alerts"))

        # --- 1. Master Data (Données de Base) ---
        elif page_id == 1:
            from .widgets.master_data.master_data_tabs import MasterDataTabs
            widget = MasterDataTabs(self.data_manager)
            widget.tabs.setIconSize(QSize(16, 16))

            if self.has_permission("tab_data_products"):
                widget.tabs.addTab(widget.tab_products, get_duotone_icon("box_product", 16), tr("tabs_main.master_data.products"))
            if hasattr(self.data_manager, 'families') and self.has_permission("tab_data_families"):
                widget.tabs.addTab(widget.tab_families, get_duotone_icon("tag_family", 16), tr("tabs_main.master_data.families"))
            if hasattr(self.data_manager, 'suppliers') and self.has_permission("tab_data_suppliers"):
                widget.tabs.addTab(widget.tab_suppliers, get_duotone_icon("supplier", 16), tr("tabs_main.master_data.suppliers"))
            if hasattr(self.data_manager, 'manufacturers') and self.has_permission("tab_data_manufacturers"):
                widget.tabs.addTab(widget.tab_manufacturers, get_duotone_icon("brand_badge", 16), tr("tabs_main.master_data.manufacturers"))
            if hasattr(widget, 'tab_decharge_types') and (
                self.has_permission("tab_data_decharge_types") or self.has_permission("nav_data")
            ):
                widget.tabs.addTab(widget.tab_decharge_types, get_duotone_icon("return_arrow", 16), tr("tabs_main.master_data.decharge_types"))
            if hasattr(widget, 'tab_transporters') and (
                self.has_permission("tab_data_transporters") or self.has_permission("nav_data")
            ):
                widget.tabs.addTab(widget.tab_transporters, get_duotone_icon("truck_delivery", 16), tr("tabs_main.master_data.transporters"))

        # --- 2. Procurement (Achats) ---
        elif page_id == 2:
            widget = ProcurementTab(self.data_manager)
            widget.tabs.setIconSize(QSize(16, 16))
            if self.has_permission("tab_proc_reception"):
                widget.tabs.addTab(widget.history_tab, get_duotone_icon("receipt_in", 16), tr("tabs_main.procurement.reception"))
            if self.has_permission("tab_proc_reclamation"):
                widget.tabs.addTab(widget.reclamation_tab, get_duotone_icon("reclamations", 16), tr("tabs_main.procurement.reclamation"))

        elif page_id == 3:
            widget = InventoryTab(self.data_manager)
            widget.tabs.setIconSize(QSize(16, 16))
            if hasattr(widget, 'batches_tab'):
                widget.batches_tab.request_product_history.connect(self.open_product_history)
                if hasattr(widget.batches_tab, 'request_product_receptions'):
                    widget.batches_tab.request_product_receptions.connect(self.open_product_receptions)
            if self.has_permission("tab_inv_list"):
                widget.tabs.addTab(widget.batches_tab, get_duotone_icon("inventory", 16), tr("tabs_main.inventory.batches"))

        # --- 4. Settings (Paramètres) ---
        elif page_id == 4:
            widget = SettingsTab(
                self.data_manager,
                current_user=self.current_user,
                local_store=self.local_settings,
            )
            widget.tabs.setIconSize(QSize(16, 16))
            if self.connection_error and hasattr(widget, 'set_connection_error'):
                widget.set_connection_error(self.connection_error)
            if self.connection_error:
                widget.tabs.addTab(widget.tab_db, get_duotone_icon("database_icon", 16), tr("settings.tabs.database"))
                widget.tabs.setCurrentWidget(widget.tab_db)
            if self.has_permission("tab_config"):
                if hasattr(widget, 'tab_lab_info'):
                    widget.tabs.addTab(widget.tab_lab_info, get_duotone_icon("lab_info", 16), tr("settings.tabs.lab_info"))
                elif hasattr(widget, 'tab_general'):
                    widget.tabs.addTab(widget.tab_general, get_duotone_icon("lab_info", 16), tr("settings.tabs.lab_info"))
            if (self.has_permission("tab_auto_backup") or self.has_permission("tab_config")) and hasattr(widget, 'tab_auto_backup'):
                widget.tabs.addTab(widget.tab_auto_backup, get_duotone_icon("cloud_backup", 16), tr("settings.tabs.auto_backup"))
            if self.has_permission("tab_set_db") and hasattr(widget, 'tab_db'):
                widget.tabs.addTab(widget.tab_db, get_duotone_icon("database_icon", 16), tr("settings.tabs.database"))
            if self.has_permission("tab_set_printer"):
                if hasattr(widget, 'tab_printer'):
                    widget.tabs.addTab(widget.tab_printer, get_duotone_icon("print", 16), tr("settings.tabs.printer"))
                if hasattr(widget, 'tab_barcode_config'):
                    widget.tabs.addTab(widget.tab_barcode_config, get_duotone_icon("label_tag", 16), tr("settings.tabs.barcode_editor"))
                if hasattr(widget, 'tab_receipt_config'):
                    widget.tabs.addTab(widget.tab_receipt_config, get_duotone_icon("receipt_thermal", 16), tr("settings.tabs.receipt_editor"))
            if self.has_permission("tab_set_system") and hasattr(widget, 'tab_system'):
                widget.tabs.addTab(widget.tab_system, get_duotone_icon("settings", 16), tr("settings.tabs.system"))
            if self.has_permission("tab_system_logs") and hasattr(widget, 'tab_system_logs'):
                widget.tabs.addTab(widget.tab_system_logs, get_duotone_icon("terminal_logs", 16), tr("settings.tabs.system_logs"))
            if self.has_permission("tab_set_pdf") and hasattr(widget, 'tab_pdf_config'):
                widget.tabs.addTab(widget.tab_pdf_config, get_duotone_icon("pdf_doc", 16), tr("settings.tabs.pdf_config"))
            if (self.has_permission("tab_set_system") or self.has_permission("tab_config")) and hasattr(widget, 'tab_mcp'):
                widget.tabs.addTab(widget.tab_mcp, get_duotone_icon("settings", 16), tr("settings.tabs.mcp").replace("&&", "&").replace("&", "&&"))
            if (self.has_permission("tab_set_system") or self.has_permission("tab_config")) and hasattr(widget, 'tab_updates'):
                widget.tabs.addTab(widget.tab_updates, get_duotone_icon("refresh", 16), "تحديثات الشبكة" if is_rtl() else "Mises à jour LAN")

        # --- 5. Users ---
        elif page_id == 5:
            widget = UserManagementTab(self.data_manager)

        elif page_id == 7:
            from .widgets.history import MovementHistoryTab
            widget = MovementHistoryTab(self.data_manager)
            if hasattr(widget, 'load_data'):
                widget.load_data()

        # --- 14. Multi-Desk Appliance Store Workflow (Bureaux Opérationnels) ---
        elif page_id == 14:
            u_id = (self.current_user.get('User_ID') or self.current_user.get('id') or 1) if self.current_user else 1
            if not hasattr(self, "hid_scanner_manager"):
                self.hid_scanner_manager = MultiScannerHIDManager(self)
                self.raw_input_filter = WindowsRawInputFilter(self.hid_scanner_manager)
                try:
                    self.raw_input_filter.register_raw_input_devices(int(self.winId()))
                    app = QApplication.instance()
                    if app:
                        app.installNativeEventFilter(self.raw_input_filter)
                except Exception as exc:
                    logging.debug(f"RawInput registration skipped: {exc}")
            user_perm_set = set()
            u_role = str((self.current_user or {}).get("Role") or "").strip().lower()
            if u_role == "admin":
                user_perm_set.add("admin")
            for tab_key in ("tab_desk_order", "tab_desk_caisse", "tab_desk_dispatch", "tab_desk_facilite", "tab_desk_sav"):
                if self.has_permission(tab_key):
                    user_perm_set.add(tab_key)

            widget = ApplianceWorkflowTab(
                db_manager=self.data_manager,
                current_user_id=int(u_id),
                user_permissions=user_perm_set,
                hid_manager=self.hid_scanner_manager,
                parent=None,
                include_sav=False,
            )

        # --- 15. Service Après-Vente (SAV) Dedicated Workspace ---
        elif page_id == 15:
            from .widgets.sav import SAVWorkspaceTab
            widget = SAVWorkspaceTab(
                data_manager=self.data_manager,
                current_user=self.current_user,
                parent=None,
            )

        # --- 16. Clients (Espace Dédié avec Lazy Loading) ---
        elif page_id == 16:
            from .widgets.clients import ClientsTab
            widget = ClientsTab(self.data_manager)

        # --- 17. Bons (Versement, Paiement Livraison, Crédit — Lecture Seule & Filtres) ---
        elif page_id == 17:
            from .widgets.bons import BonsHubTab
            widget = BonsHubTab(self.data_manager, current_user=self.current_user)

        # --- 19. Trésorerie ---
        elif page_id == 19:
            from .widgets.treasury import TreasuryTab
            widget = TreasuryTab(self.data_manager, current_user=self.current_user)

        # --- 20. Décharges ---
        elif page_id == 20:
            from .widgets.decharges import DechargesTab
            widget = DechargesTab(self.data_manager, current_user=self.current_user)

        if widget:
            prev_widget = self.content_area.currentWidget()
            old_widget = self.content_area.widget(page_id)
            widget.setVisible(False)
            self.content_area.removeWidget(old_widget)
            self.content_area.insertWidget(page_id, widget)
            if prev_widget is not None and prev_widget is not old_widget:
                self.content_area.setCurrentWidget(prev_widget)
            self.loaded_pages[page_id] = widget
            return widget
        return None

    def ensure_order_desk_loaded(self):
        """Silently initialize Bureaux -> Commandes in background without switching view."""
        if getattr(self, "connection_error", None) or getattr(self, "data_manager", None) is None:
            return None
        workflow = self.loaded_pages.get(14) or self._load_page(14)
        return getattr(workflow, "order_desk", None) if workflow is not None else None

    def switch_page(self, page_id):
        if self.connection_error and page_id != 4:
            QMessageBox.warning(self, tr("nav.db_conn_error_title"), tr("nav.db_conn_error_msg"))
            self.switch_page(4)
            return

        # Redirect legacy page IDs (18 = Paiement Livraison, 21 = Crédit) into unified Bons hub (17)
        target_bons_tab = None
        if page_id == 18:
            page_id = 17
            target_bons_tab = "paiement_livraison"
        elif page_id == 21:
            page_id = 17
            target_bons_tab = "credit"

        # خريطة لربط رقم الصفحة بمفتاح الصلاحية المطلوب
        mapping = {
            0: "nav_dashboard",
            1: "nav_data",
            16: "nav_clients",
            2: "nav_procurement",
            3: "nav_inventory",
            14: "nav_appliance_workflow",
            17: "nav_bons",
            19: "nav_treasury",
            20: "nav_decharges",
            15: "nav_sav",
            7: "nav_history",
            5: "tab_users",
            4: "nav_settings"
        }

        required_perm = None if self.connection_error and page_id == 4 else mapping.get(page_id)
        # التحقق: إذا كانت الصفحة تتطلب صلاحية والمستخدم لا يملكها، امنع الدخول
        if required_perm and not self.has_navigation_permission(required_perm):
            logging.warning(f"Unauthorized access attempt to page {page_id}")
            return

        if target_bons_tab is not None:
            hub = self.loaded_pages.get(17) or self._load_page(17)
            if hub is not None and hasattr(hub, "select_tab_by_key"):
                hub.select_tab_by_key(target_bons_tab)

        self.content_area.setUpdatesEnabled(False)
        try:
            already_loaded = page_id in self.loaded_pages
            widget = self._load_page(page_id)
            if already_loaded and page_id == 19 and widget is not None and hasattr(widget, "refresh_data"):
                widget.refresh_data()
            self.content_area.setCurrentIndex(page_id)
        finally:
            self.content_area.setUpdatesEnabled(True)
