# -*- coding: utf-8 -*-
"""Tests for JSON-driven i18n, RTL switching, and full Settings UI localization."""

import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTEST_CURRENT_TEST", "1")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

_app = QApplication.instance() or QApplication([])

from i18n import (
    get_available_languages,
    get_language,
    is_rtl,
    set_language,
    tr,
)
from ui.login_dialog import LoginDialog
from ui.widgets.settings.local_settings import LocalSettingsStore
from ui.widgets.settings.pdf.pdf_config_dialog import PdfConfigDialog
from ui.widgets.settings.pdf.pdf_visual_editor import VisualPdfEditorDialog
from ui.widgets.settings.settings_tab import SettingsTab


def _flatten_keys(obj, prefix=""):
    keys = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "_meta":
                continue
            full = f"{prefix}.{k}" if prefix else k
            if isinstance(v, dict):
                keys |= _flatten_keys(v, full)
            else:
                keys.add(full)
    return keys


class TestI18nLocalesAndSettings(unittest.TestCase):
    def tearDown(self):
        set_language("fr", apply_qt=True)

    def test_locale_files_parity_and_discovery(self):
        langs = get_available_languages()
        codes = [item["code"] for item in langs]
        self.assertIn("fr", codes)
        self.assertIn("ar", codes)

        root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "i18n", "locales"))
        with open(os.path.join(root, "fr.json"), "r", encoding="utf-8") as fh:
            fr_data = json.load(fh)
        with open(os.path.join(root, "ar.json"), "r", encoding="utf-8") as fh:
            ar_data = json.load(fh)

        fr_keys = _flatten_keys(fr_data)
        ar_keys = _flatten_keys(ar_data)
        self.assertEqual(fr_keys - ar_keys, set(), f"Missing keys in ar.json: {fr_keys - ar_keys}")
        self.assertEqual(ar_keys - fr_keys, set(), f"Extra keys in ar.json: {ar_keys - fr_keys}")
        self.assertGreater(len(fr_keys), 3500)

    def test_no_missing_static_tr_keys_across_ui(self):
        import re

        root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        with open(os.path.join(root_dir, "i18n", "locales", "fr.json"), "r", encoding="utf-8") as fh:
            fr_keys = _flatten_keys(json.load(fh))

        used = set()
        pat = re.compile(r'\btr\(\s*["\']([a-zA-Z0-9_.-]+)["\']')
        for walk_root, _, files in os.walk(os.path.join(root_dir, "ui")):
            for fn in files:
                if fn.endswith(".py") and fn != "_.py":
                    with open(os.path.join(walk_root, fn), "r", encoding="utf-8", errors="ignore") as fh:
                        used |= set(pat.findall(fh.read()))
        with open(os.path.join(root_dir, "main.py"), "r", encoding="utf-8", errors="ignore") as fh:
            used |= set(pat.findall(fh.read()))

        missing = sorted(k for k in used if k not in fr_keys)
        self.assertEqual(missing, [], f"Missing static tr() keys: {missing[:20]}")

    def test_full_app_modules_live_retranslate_and_rtl(self):
        from ui.widgets.clients.clients_tab import ClientsTab
        from ui.widgets.decharges.decharges_tab import DechargesTab
        from ui.widgets.history.movement_history_tab import MovementHistoryTab
        from ui.widgets.inventory.inventory_tabs import InventoryTab
        from ui.widgets.master_data.master_data_tabs import MasterDataTabs
        from ui.widgets.procurement.procurement_tabs import ProcurementTab
        from ui.widgets.sav.sav_workspace_view import SAVWorkspaceTab
        from ui.widgets.treasury.treasury_tab import TreasuryTab
        from ui.widgets.users.user_management_tab import UserManagementTab
        from ui.widgets.appliance_desks.appliance_workflow_tab import ApplianceWorkflowTab

        dm = MagicMock()
        dm.products.get_all_products.return_value = []
        dm.families.get_all_families.return_value = []
        dm.packaging_units.get_all_units.return_value = []
        dm.suppliers.get_all_suppliers.return_value = []
        dm.manufacturers.get_all_manufacturers.return_value = []
        dm.partners.get_all_partners.return_value = []
        dm.automates.get_all_automates.return_value = []
        dm.locations.get_all_locations.return_value = []
        dm.locations.get_all_locations_flat.return_value = []
        dm.waste_reasons.get_all_reasons.return_value = []
        dm.pos_terminals.get_all_terminals.return_value = []
        dm.colors.get_all_colors.return_value = []
        dm.decharges.get_all_decharge_types.return_value = []
        dm.decharges.get_decharges.return_value = []
        dm.clients.get_clients_paginated.return_value = []
        dm.clients.get_all_clients.return_value = []
        dm.po.get_all_orders.return_value = []
        dm.reception.get_receptions.return_value = []
        dm.credit_notes.get_all_credit_notes.return_value = []
        dm.batches.get_all_batches_detailed.return_value = []
        dm.batches.get_priority_groups_summary.return_value = []
        dm.movement.get_movements.return_value = []
        dm.users.get_all_users.return_value = []
        dm.sav.get_all_sav_tickets.return_value = []
        dm.sav.get_tickets_summary_counts.return_value = {}
        dm.bonds.get_caisse_pending_orders.return_value = []
        dm.bonds.get_dispatch_pending_orders.return_value = []
        dm.treasury.get_movements.return_value = []
        dm.treasury.get_balances_summary.return_value = {}

        set_language("fr", apply_qt=True)
        widgets = [
            MasterDataTabs(dm),
            ClientsTab(dm),
            ProcurementTab(dm),
            InventoryTab(dm),
            MovementHistoryTab(dm),
            UserManagementTab(dm),
            SAVWorkspaceTab(dm),
            ApplianceWorkflowTab(db_manager=dm, user_permissions={"tab_desk_order", "tab_desk_caisse", "tab_desk_dispatch"}),
            TreasuryTab(dm),
            DechargesTab(dm),
        ]

        set_language("ar", apply_qt=True)
        self.assertTrue(is_rtl())
        for w in widgets:
            self.assertEqual(w.layoutDirection(), Qt.LayoutDirection.RightToLeft, f"{w.__class__.__name__} did not flip to RTL")

        set_language("fr", apply_qt=True)
        self.assertFalse(is_rtl())
        for w in widgets:
            self.assertEqual(w.layoutDirection(), Qt.LayoutDirection.LeftToRight, f"{w.__class__.__name__} did not flip back to LTR")
            w.deleteLater()

    def test_set_language_switches_direction_and_translations(self):
        set_language("fr", apply_qt=True)
        self.assertFalse(is_rtl())
        self.assertEqual(_app.layoutDirection(), Qt.LayoutDirection.LeftToRight)
        self.assertEqual(tr("nav.settings"), "Paramètres")

        set_language("ar", apply_qt=True)
        self.assertTrue(is_rtl())
        self.assertEqual(_app.layoutDirection(), Qt.LayoutDirection.RightToLeft)
        self.assertEqual(tr("nav.settings"), "الإعدادات")

    def test_login_dialog_live_retranslate(self):
        set_language("fr", apply_qt=True)
        dlg = LoginDialog(MagicMock())
        self.assertEqual(dlg.btn_login.text(), "SE CONNECTER")
        self.assertEqual(dlg.layoutDirection(), Qt.LayoutDirection.LeftToRight)

        set_language("ar", apply_qt=True)
        self.assertEqual(dlg.btn_login.text(), "تسجيل الدخول")
        self.assertEqual(dlg.layoutDirection(), Qt.LayoutDirection.RightToLeft)
        dlg.deleteLater()

    def test_settings_tab_live_language_switch_and_persistence(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            user_store = LocalSettingsStore({"Username": "tester"}, root_path=tmpdir)
            mock_dm = MagicMock()
            mock_dm.current_user = {"Username": "tester"}
            mock_dm.templates.get_all_templates.return_value = []
            mock_dm.templates.get_active_template_name.return_value = ""
            mock_dm.printer.config = {"active_label_template": "Standard", "active_receipt_template": "Standard"}
            mock_dm.receipt_templates.get_all_templates.return_value = []
            mock_dm.receipt_templates.get_active_template_name.return_value = ""
            mock_dm.users.get_all_users.return_value = []
            mock_dm.system_log.get_available_modules.return_value = []
            mock_dm.system_log.get_logs.return_value = []
            mock_dm.system_log.get_total_logs_count.return_value = 0

            set_language("fr", apply_qt=True)
            tab = SettingsTab(mock_dm, current_user={"Username": "tester"}, local_store=user_store)
            tab.tabs.addTab(tab.tab_lab_info, tr("settings.tabs.lab_info"))
            tab.tabs.addTab(tab.tab_auto_backup, tr("settings.tabs.auto_backup"))
            tab.tabs.addTab(tab.tab_db, tr("settings.tabs.database"))
            tab.tabs.addTab(tab.tab_printer, tr("settings.tabs.printer"))
            tab.tabs.addTab(tab.tab_barcode_config, tr("settings.tabs.barcode_editor"))
            tab.tabs.addTab(tab.tab_receipt_config, tr("settings.tabs.receipt_editor"))
            tab.tabs.addTab(tab.tab_system, tr("settings.tabs.system"))
            tab.tabs.addTab(tab.tab_system_logs, tr("settings.tabs.system_logs"))
            tab.tabs.addTab(tab.tab_pdf_config, tr("settings.tabs.pdf_config"))
            tab.retranslate_tab_titles()

            self.assertEqual(tab.btn_save.text(), "Enregistrer les paramètres du programme")
            self.assertEqual(tab.tabs.tabText(0), "Informations du Laboratoire")

            # Switch to Arabic via top combo
            ar_idx = tab.combo_language.findData("ar")
            self.assertGreaterEqual(ar_idx, 0)
            tab.combo_language.setCurrentIndex(ar_idx)

            self.assertEqual(get_language(), "ar")
            self.assertTrue(is_rtl())
            self.assertEqual(tab.layoutDirection(), Qt.LayoutDirection.RightToLeft)
            self.assertEqual(tab.btn_save.text(), "حفظ إعدادات البرنامج")
            self.assertEqual(tab.tabs.tabText(0), "معلومات المؤسسة")
            self.assertEqual(tab.tab_lab_info.grp_info.title(), "معلومات المؤسسة / المختبر")
            self.assertEqual(tab.tab_auto_backup.btn_force_auto.text(), "تنفيذ النسخ الاحتياطي الآن")
            self.assertEqual(tab.btn_test_db.text(), "اختبار الاتصال")
            self.assertEqual(tab.btn_test_print.text(), "طباعة ملصق تجريبي")
            self.assertEqual(tab.tab_barcode_config.btn_tpl_new.text(), "+ جديد")
            self.assertEqual(tab.tab_receipt_config.chk_logo.text(), "إظهار الشعار")
            self.assertEqual(tab.tab_system_logs.btn_search.text(), " تصفية")
            self.assertEqual(tab.btn_open_pdf_config.text(), "فتح إعدادات PDF")
            self.assertEqual(tab.combo_sys_language.currentData(), "ar")

            # Verify form row labels are explicitly created and translated (not empty)
            lab_lbl = tab.tab_lab_info.form_info.labelForField(tab.tab_lab_info.txt_lab_name)
            self.assertIsNotNone(lab_lbl)
            self.assertEqual(lab_lbl.text(), "اسم المؤسسة :")

            db_lbl = tab.form_conn.labelForField(tab.txt_db_host)
            self.assertIsNotNone(db_lbl)
            self.assertEqual(db_lbl.text(), "المضيف (Host) :")

            backup_lbl = tab.tab_auto_backup.form_auto.labelForField(tab.tab_auto_backup.spin_auto_interval)
            self.assertIsNotNone(backup_lbl)
            self.assertEqual(backup_lbl.text(), "الفاصل الزمني (دقائق) :")

            # Verify persisted to user general.json
            saved = user_store.load_general({})
            self.assertEqual(saved.get("language"), "ar")

            # Verify PDF dialog & visual editor in Arabic
            pdf_dlg = PdfConfigDialog(mock_dm, current_user={"Username": "tester"}, local_store=user_store)
            self.assertEqual(pdf_dlg.layoutDirection(), Qt.LayoutDirection.RightToLeft)
            self.assertEqual(pdf_dlg.btn_back.text(), "رجوع ←")
            self.assertEqual(pdf_dlg.config_widget.tabs.tabText(0), "1. الهوية")
            pdf_dlg.deleteLater()

            vis_dlg = VisualPdfEditorDialog(pdf_dlg.config_widget.settings)
            self.assertEqual(vis_dlg.windowTitle(), "المحرر المرئي لملفات PDF (WYSIWYG)")
            self.assertEqual(vis_dlg.layoutDirection(), Qt.LayoutDirection.RightToLeft)
            vis_dlg.deleteLater()

            tab.deleteLater()


if __name__ == "__main__":
    unittest.main()
