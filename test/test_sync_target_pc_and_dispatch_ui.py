# -*- coding: utf-8 -*-
"""Tests for cross-PC sync signature, single-target Sortie basement PC, Dispatch action column fit, and backup readiness banner."""

import os
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from ui.widgets.appliance_desks.appliance_workflow_tab import ApplianceWorkflowTab
from ui.widgets.appliance_desks.dispatch_desk_view import DispatchDeskWidget
from ui.widgets.settings.auto_backup_tab import AutoBackupTab


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def _base_dm(target_device=None, orders=None):
    dm = MagicMock()
    dm.bonds.get_dispatch_order_queue.return_value = list(orders or [])
    dm.bonds.get_caisse_order_queue.return_value = []
    dm.bonds.get_transporters.return_value = []
    dm.bonds.get_sync_signature.return_value = "o:1:10:2026-12-21|d:0:0|h:0:0"
    dm.company_settings.get_bring_up_target_device.return_value = target_device
    dm.company_settings.set_bring_up_target_device.return_value = True
    dm.serials.get_catalog_with_theoretical_stock.return_value = []
    dm.manufacturers.get_all_manufacturers.return_value = []
    dm.families.get_all_families.return_value = []
    dm.colors.get_all_colors.return_value = []
    dm.clients.get_all_clients.return_value = []
    return dm


def test_single_target_pc_silences_other_sortie_pcs(qapp):
    s = QSettings("StockLam", "DispatchDesk")
    prev = s.value("bring_up_sound_enabled")
    try:
        s.setValue("bring_up_sound_enabled", True)
        order = {
            "Order_ID": 55,
            "Order_Number": "1-0055",
            "Bond_Type": "BON_C",
            "Status": "CONFIRMED_PENDING_DISPATCH",
            "Delivery_Notes": "[MONTER_MAGASIN]",
            "Client_Name": "Client Test",
            "Total_Amount_TTC": 5000,
        }
        other_pc = {"device_id": "OTHER-000000000001", "hostname": "PC-UPSTAIRS", "label": "PC-UPSTAIRS"}
        dm = _base_dm(target_device=other_pc, orders=[order])
        desk = DispatchDeskWidget(data_manager=dm)
        desk._bring_up_poll_timer.stop()
        desk._bring_up_reminder_timer.stop()

        assert not desk._is_this_pc_bring_up_target()
        assert not desk.chk_bring_up_sound.isEnabled()
        assert not desk._is_bring_up_sound_enabled()
        assert "PC-UPSTAIRS" in desk.btn_target_pc.text()

        with patch.object(desk, "_play_bring_up_chime") as mock_chime:
            desk._check_bring_up_reminder()
            assert mock_chime.call_count == 0

        # Now point central target to THIS PC
        local = desk._local_device_identity()
        dm.company_settings.get_bring_up_target_device.return_value = {
            "device_id": local["device_id"],
            "hostname": local["hostname"],
            "label": local["hostname"],
        }
        desk._refresh_target_pc_state()
        assert desk._is_this_pc_bring_up_target()
        assert desk.chk_bring_up_sound.isEnabled()
        assert desk._is_bring_up_sound_enabled()

        with patch.object(desk, "_play_bring_up_chime") as mock_chime:
            desk._check_bring_up_reminder()
            assert mock_chime.call_count == 1
    finally:
        if prev is None:
            s.remove("bring_up_sound_enabled")
        else:
            s.setValue("bring_up_sound_enabled", prev)


def test_cross_pc_sync_refreshes_only_when_signature_changes(qapp):
    dm = _base_dm()
    tab = ApplianceWorkflowTab(data_manager=dm, include_sav=False)
    tab._cross_pc_sync_timer.stop()
    tab.dispatch_desk._bring_up_poll_timer.stop()
    tab.dispatch_desk._bring_up_reminder_timer.stop()

    assert tab.dispatch_desk._sync_managed_by_parent is True
    tab._poll_cross_pc_sync()  # initial baseline signature capture

    c_before = dm.bonds.get_caisse_order_queue.call_count
    d_before = dm.bonds.get_dispatch_order_queue.call_count

    # Unchanged signature -> no full refreshes
    tab._poll_cross_pc_sync()
    assert dm.bonds.get_caisse_order_queue.call_count == c_before
    assert dm.bonds.get_dispatch_order_queue.call_count == d_before

    # Signature changed -> refreshes Caisse and Sortie once
    dm.bonds.get_sync_signature.return_value = "o:2:11:2026-12-21|d:0:0|h:1:1"
    tab._poll_cross_pc_sync()
    assert dm.bonds.get_caisse_order_queue.call_count == c_before + 1
    assert dm.bonds.get_dispatch_order_queue.call_count == d_before + 1


def test_dispatch_completed_action_column_fits_all_buttons(qapp):
    completed_order = {
        "Order_ID": 77,
        "Order_Number": "1-0077",
        "Bond_Type": "BON_C",
        "Status": "COMPLETED",
        "Is_Completed": True,
        "Client_Name": "Client Fini",
        "Total_Amount_TTC": 12000,
        "lines": [{"Quantity_Ordered": 1, "Quantity_Dispatched": 1, "Product_Name": "TV"}],
    }
    dm = _base_dm(orders=[completed_order])
    desk = DispatchDeskWidget(data_manager=dm)
    desk._bring_up_poll_timer.stop()
    desk._bring_up_reminder_timer.stop()
    desk.btn_status_completed.click()
    qapp.processEvents()

    cell_w = desk.table.cellWidget(0, 9)
    assert cell_w is not None
    assert desk.table.columnWidth(9) >= cell_w.sizeHint().width()


def test_auto_backup_readiness_banner_states(qapp, tmp_path):
    tab_off = AutoBackupTab(settings={"auto_backup_enabled": False, "backup_paths": []})
    assert "⚠" in tab_off.lbl_readiness_banner.text()

    tab_missing = AutoBackupTab(settings={"auto_backup_enabled": True, "backup_paths": [str(tmp_path / "does_not_exist")]})
    assert "⚠" in tab_missing.lbl_readiness_banner.text()

    tab_ok = AutoBackupTab(settings={"auto_backup_enabled": True, "backup_paths": [str(tmp_path)]})
    assert "✓" in tab_ok.lbl_readiness_banner.text()
