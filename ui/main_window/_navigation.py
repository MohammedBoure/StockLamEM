# -*- coding: utf-8 -*-
"""Navigation, RBAC gating, and lazy page loader mixin for MainWindow."""

import logging
import shiboken6
from PySide6.QtWidgets import QWidget, QMessageBox, QApplication
from PySide6.QtCore import QSize, QTimer
from ..icons import get_duotone_icon
from ..widgets.dashboard.dashboard_view import DashboardTab
from ..widgets.procurement.procurement_tabs import ProcurementTab
from ..widgets.inventory.inventory_tabs import InventoryTab
from ..widgets.settings.settings_tab import SettingsTab
from ..widgets.users import UserManagementTab
from ..widgets.history import MovementHistoryTab
from ..widgets.appliance_desks import ApplianceWorkflowTab
from ..hardware.raw_input_filter import MultiScannerHIDManager, WindowsRawInputFilter
from ..navigation_permissions import (
    can_view_purchase_price, has_permission as check_permission,
    has_navigation_permission as check_navigation_permission,
)
from i18n import tr

class MainWindowNavigationMixin:
    """Permission gating, lazy page loading, navigation routing, and cross-page helpers."""

    def _init_placeholders(self):
        for i in range(26):
            self.content_area.addWidget(QWidget())

    def has_permission(self, perm_key):
        return check_permission(self.current_user, perm_key)

    def has_navigation_permission(self, perm_key):
        return check_navigation_permission(self.current_user, perm_key)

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
            22: "nav_facilite",
            23: "nav_facturation",
            24: "nav_employee_points",
            25: "nav_drh",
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
            from ..widgets.master_data.master_data_tabs import MasterDataTabs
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
                from updater.config import is_update_server as _is_upd_srv
                if _is_upd_srv():
                    widget.tabs.addTab(widget.tab_updates, get_duotone_icon("refresh", 16), tr("main_window.lan_updates_tab"))

        # --- 5. Users ---
        elif page_id == 5:
            widget = UserManagementTab(self.data_manager)

        elif page_id == 7:
            from ..widgets.history import MovementHistoryTab
            widget = MovementHistoryTab(self.data_manager)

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
                include_facilite=False,
            )

        # --- 22. Facilité CCP (Standalone Sidebar Page Under Bureaux) ---
        elif page_id == 22:
            from ..widgets.appliance_desks.facilite_desk_view import FaciliteDeskWidget
            widget = FaciliteDeskWidget(
                data_manager=self.data_manager,
                parent=None,
            )

        # --- 23. Facturation & Documents (Proforma, Facture Réelle, BL, BC) ---
        elif page_id == 23:
            from ..widgets.facturation import FacturationTab
            widget = FacturationTab(
                data_manager=self.data_manager,
                current_user=self.current_user,
                parent=None,
            )

        # --- 24. Employee Points & Price-Conditional Product Bonus Rules ---
        elif page_id == 24:
            from ..widgets.employee_points import EmployeePointsTab
            widget = EmployeePointsTab(
                data_manager=self.data_manager,
                current_user=self.current_user,
                parent=None,
            )

        # --- 25. Isolated DRH & Pointeuse (Hourly + Monthly Payroll, CSV Import, Caisse Cash_Out, Paperasse) ---
        elif page_id == 25:
            from ..widgets.drh import DRHTab
            widget = DRHTab(
                data_manager=self.data_manager,
                current_user=self.current_user,
                parent=None,
            )

        # --- 15. Service Après-Vente (SAV) Dedicated Workspace ---
        elif page_id == 15:
            from ..widgets.sav import SAVWorkspaceTab
            widget = SAVWorkspaceTab(
                data_manager=self.data_manager,
                current_user=self.current_user,
                parent=None,
            )

        # --- 16. Clients (Espace Dédié avec Lazy Loading) ---
        elif page_id == 16:
            from ..widgets.clients import ClientsTab
            widget = ClientsTab(self.data_manager)

        # --- 17. Bons (Versement, Paiement Livraison, Crédit — Lecture Seule & Filtres) ---
        elif page_id == 17:
            from ..widgets.bons import BonsHubTab
            widget = BonsHubTab(self.data_manager, current_user=self.current_user)

        # --- 19. Trésorerie ---
        elif page_id == 19:
            from ..widgets.treasury import TreasuryTab
            widget = TreasuryTab(self.data_manager, current_user=self.current_user)

        # --- 20. Décharges ---
        elif page_id == 20:
            from ..widgets.decharges import DechargesTab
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
            22: "nav_facilite",
            23: "nav_facturation",
            24: "nav_employee_points",
            25: "nav_drh",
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

        should_refresh = False
        widget = None
        self.content_area.setUpdatesEnabled(False)
        try:
            already_loaded = page_id in self.loaded_pages
            widget = self._load_page(page_id)
            # Only auto-refresh lightweight/live-summary pages on nav switch,
            # with a short cooldown so rapid clicking never feels heavy or laggy.
            _now_ts = time.monotonic() if "time" in globals() else __import__("time").monotonic()
            _last_map = getattr(self, "_nav_last_refresh_ts", None)
            if _last_map is None:
                _last_map = {}
                self._nav_last_refresh_ts = _last_map
            _eligible_auto_refresh = page_id in (17, 19, 22, 23, 24, 25)
            _cooldown_ok = (_now_ts - float(_last_map.get(page_id, 0.0))) >= 8.0
            should_refresh = (
                already_loaded
                and _eligible_auto_refresh
                and _cooldown_ok
                and widget is not None
                and hasattr(widget, "refresh_data")
            )
            if should_refresh:
                _last_map[page_id] = _now_ts
            while self.content_area.count() <= page_id:
                self.content_area.addWidget(QWidget())
            self.content_area.setCurrentIndex(page_id)
            nav_btn = self.nav_group.button(page_id) if hasattr(self, "nav_group") else None
            if nav_btn is not None and not nav_btn.isChecked():
                nav_btn.setChecked(True)
        finally:
            self.content_area.setUpdatesEnabled(True)

        if should_refresh and widget is not None:
            def _deferred_refresh(target=widget):
                if shiboken6.isValid(target) and hasattr(target, "refresh_data"):
                    target.refresh_data()
            QTimer.singleShot(0, _deferred_refresh)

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

    def _open_money_audit(self):
        from ui.widgets.money_audit_dialog import MoneyAuditDialog
        dlg = MoneyAuditDialog(parent=self, data_manager=self.data_manager)
        dlg.exec()
