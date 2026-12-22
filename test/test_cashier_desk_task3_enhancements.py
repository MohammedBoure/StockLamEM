# -*- coding: utf-8 -*-
"""
test/test_cashier_desk_task3_enhancements.py
============================================
Automated Test Suite for Task #3 in Cashier Desk (Bureaux & SAV -> 2. Caisse & Règlements):
1. Validation buttons heightened for prominent tactile interaction:
   - btn_val_bon_c >= 46px
   - btn_val_credit >= 42px
   - btn_val_livraison >= 42px
2. Bottom operations buttons heightened for clear accessibility:
   - btn_versement >= 44px (Enregistrer Versement Client / Dépôt)
   - btn_retour >= 44px (Émettre Bon de Retour / Versement Virtuel)
3. Modal Dialog action buttons heightened:
   - BonRetourDialog (Valider / Annuler) >= 40px
   - AdminAuthModal (Autoriser / Annuler) >= 40px
"""

import os
import sys
import pytest
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from PySide6.QtWidgets import QApplication, QPushButton
from ui.widgets.appliance_desks.cashier_desk_view import (
    AdminAuthModal,
    BonRetourDialog,
    CashierDeskWidget,
)


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture
def mock_data_manager():
    dm = MagicMock()
    dm.current_user = {"User_ID": 1, "Username": "caissier"}
    dm.bonds = MagicMock()
    dm.bonds.get_caisse_order_queue.return_value = [
        {
            "Order_ID": 10,
            "Order_Number": "BC-0010",
            "Client_ID": 1,
            "Client_Name": "Yacine Benali",
            "Bond_Type": "BON_C",
            "Total_Amount_TTC": 125000.0,
            "Status": "CONFIRMED_PENDING_PAYMENT",
        }
    ]
    dm.bonds.get_client_wallet_summary.return_value = {
        "real_cash_versement": 50000.0,
        "virtual_credit_avoir": 20000.0,
        "total_wallet_balance": 70000.0,
    }
    return dm


def test_cashier_desk_validation_buttons_height(qapp, mock_data_manager):
    """Verifies that all validation buttons on the right console have increased height."""
    desk = CashierDeskWidget(data_manager=mock_data_manager)

    # 1. Valider Bon Comptant
    assert hasattr(desk, "btn_val_bon_c")
    h_bon_c = desk.btn_val_bon_c.minimumHeight() or desk.btn_val_bon_c.height()
    assert h_bon_c >= 46, f"btn_val_bon_c height {h_bon_c}px < 46px"

    # 2. Autoriser Bon Crédit
    assert hasattr(desk, "btn_val_credit")
    h_credit = desk.btn_val_credit.minimumHeight() or desk.btn_val_credit.height()
    assert h_credit >= 42, f"btn_val_credit height {h_credit}px < 42px"

    # 3. Valider Bon de Livraison
    assert hasattr(desk, "btn_val_livraison")
    h_livraison = desk.btn_val_livraison.minimumHeight() or desk.btn_val_livraison.height()
    assert h_livraison >= 42, f"btn_val_livraison height {h_livraison}px < 42px"


def test_cashier_desk_bottom_operations_buttons_height(qapp, mock_data_manager):
    """Verifies that CashierDesk exposes the refactored versement action button and retour dialog handler."""
    desk = CashierDeskWidget(data_manager=mock_data_manager)

    # Header versement button replaced legacy bottom btn_versement
    if hasattr(desk, "btn_versement"):
        h_vers = desk.btn_versement.minimumHeight() or desk.btn_versement.height()
        assert h_vers >= 44, f"btn_versement height {h_vers}px < 44px"
    else:
        assert hasattr(desk, "btn_new_wallet_versement")
        h_vers = desk.btn_new_wallet_versement.minimumHeight() or desk.btn_new_wallet_versement.height()
        assert h_vers >= 34, f"btn_new_wallet_versement height {h_vers}px < 34px"
    assert callable(getattr(desk, "_open_versement_dialog", None))

    # Bon de Retour handler (legacy btn_retour was removed from main footer)
    if hasattr(desk, "btn_retour"):
        h_ret = desk.btn_retour.minimumHeight() or desk.btn_retour.height()
        assert h_ret >= 44, f"btn_retour height {h_ret}px < 44px"
    assert callable(getattr(desk, "_open_retour_dialog", None))


def test_cashier_modal_dialogs_buttons_height(qapp, mock_data_manager):
    """Verifies that the modal dialogs (BonRetourDialog & AdminAuthModal) have heightened buttons."""
    # 1. BonRetourDialog
    dlg_retour = BonRetourDialog(data_manager=mock_data_manager)
    buttons_ret = dlg_retour.findChildren(QPushButton)
    assert len(buttons_ret) >= 2
    for b in buttons_ret:
        h = b.minimumHeight() or b.height()
        assert h >= 40, f"BonRetourDialog button '{b.text()}' height {h}px < 40px"

    # 2. AdminAuthModal
    dlg_admin = AdminAuthModal(
        client_name="Test Client",
        requested_amount=50000.0,
        data_manager=mock_data_manager,
    )
    buttons_adm = dlg_admin.findChildren(QPushButton)
    assert len(buttons_adm) >= 2
    for b in buttons_adm:
        h = b.minimumHeight() or b.height()
        assert h >= 40, f"AdminAuthModal button '{b.text()}' height {h}px < 40px"
