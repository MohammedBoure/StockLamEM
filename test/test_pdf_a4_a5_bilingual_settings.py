# -*- coding: utf-8 -*-
"""
Comprehensive tests for:
1. Unified A4 / A5 & Arabic / French PDF generation across ALL Bons & statements.
2. Independent PDF paper-size & document-language settings in SettingsTab & PdfConfigDialog.
3. OrderDeskWidget scanner button removal & refined RTL/LTR TabCloseBtn geometry.
"""

import os
import sys
import tempfile
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QDate, Qt
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import QApplication, QTabBar

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from i18n import get_language, set_language
from ui.widgets.appliance_desks.bon_pdf_export import (
    export_exit_bon_to_pdf,
    export_order_bon_to_pdf,
    export_sav_bon_to_pdf,
)
from ui.widgets.appliance_desks.order_desk_view import OrderDeskWidget
from ui.widgets.clients.client_statement_dialog import ClientStatementDialog
from ui.widgets.settings.local_settings import LocalSettingsStore
from ui.widgets.settings.pdf.pdf_config_dialog import PdfConfigDialog
from ui.widgets.settings.pdf.pdf_document_service import resolve_pdf_preferences
from ui.widgets.settings.settings_tab import SettingsTab


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _inspect_pdf_page(pdf_path):
    """Read real PDF MediaBox point dimensions and render page 0 via QtPdf."""
    doc = QPdfDocument()
    err = doc.load(pdf_path)
    assert err == QPdfDocument.Error.None_, f"Failed to load PDF {pdf_path}: {err}"
    assert doc.status() == QPdfDocument.Status.Ready
    assert doc.pageCount() >= 1
    size_pt = doc.pagePointSize(0)
    img = doc.render(0, size_pt.toSize())
    assert not img.isNull() and img.width() > 200 and img.height() > 200
    doc.close()
    return float(size_pt.width()), float(size_pt.height())


def test_settings_independent_paper_size_and_document_language(qapp, tmp_path):
    """Document paper size (A4/A5) & print language (FR/AR) remain decoupled from UI language."""
    store = LocalSettingsStore(user="test_pdf_user", root_path=str(tmp_path))
    store.save_general({"language": "fr"})

    dm = MagicMock()
    dm.local_settings = store
    dm.current_user = {"Username": "test_pdf_user"}
    dm.company_settings = None
    dm.templates.get_all_templates.return_value = []
    dm.templates.get_active_template_name.return_value = ""
    dm.printer.config = {"active_label_template": "Standard", "active_receipt_template": "Standard"}
    dm.receipt_templates.get_all_templates.return_value = []
    dm.receipt_templates.get_active_template_name.return_value = ""
    dm.users.get_all_users.return_value = []
    dm.system_log.get_available_modules.return_value = []
    dm.system_log.get_logs.return_value = []
    dm.system_log.get_total_logs_count.return_value = 0

    prev_lang = get_language()
    prev_dir = qapp.layoutDirection()
    try:
        set_language("fr", apply_qt=False)

        with patch("ui.widgets.settings.settings_tab.QMessageBox.information"):
            st_widget = SettingsTab(data_manager=dm, current_user=dm.current_user, local_store=store)
            idx_a5 = st_widget.combo_pdf_paper_size.findData("A5")
            idx_ar = st_widget.combo_pdf_doc_language.findData("ar")
            assert idx_a5 >= 0 and idx_ar >= 0

            st_widget.combo_pdf_paper_size.setCurrentIndex(idx_a5)
            st_widget.combo_pdf_doc_language.setCurrentIndex(idx_ar)
            st_widget.save_pdf_doc_preferences()
            st_widget.deleteLater()

        # Verify saved cleanly in pdf.json WITHOUT mutating UI language in general.json
        assert store.load_general().get("language") == "fr"
        prefs = resolve_pdf_preferences(dm)
        assert prefs["paper_size"] == "A5"
        assert prefs["doc_lang"] == "ar"

        # Now open PdfConfigDialog and switch to A4 + FR via dialog controls
        dlg = PdfConfigDialog(dm, current_user=dm.current_user, can_manage_stamps=False, local_store=store)
        assert dlg.config_widget.cbo_paper_size.currentData() == "A5"
        assert dlg.config_widget.cbo_doc_lang.currentData() == "ar"
        dlg.config_widget.cbo_paper_size.setCurrentIndex(dlg.config_widget.cbo_paper_size.findData("A4"))
        dlg.config_widget.cbo_doc_lang.setCurrentIndex(dlg.config_widget.cbo_doc_lang.findData("fr"))
        dlg.config_widget.save_settings()
        dlg.deleteLater()

        prefs2 = resolve_pdf_preferences(dm)
        assert prefs2["paper_size"] == "A4"
        assert prefs2["doc_lang"] == "fr"
    finally:
        set_language(prev_lang, apply_qt=False)
        qapp.setLayoutDirection(prev_dir)


def test_all_bons_and_statement_pdfs_support_a4_a5_and_ar_fr(qapp, tmp_path):
    """Export Order Bon, Exit Bon, SAV Bon, and Client Statement in A4-FR and A5-AR cleanly."""
    store = LocalSettingsStore(user="pdf_runner", root_path=str(tmp_path))
    dm = MagicMock()
    dm.local_settings = store
    dm.current_user = {"Username": "pdf_runner"}
    dm.company_settings.get_active_stamp.return_value = None
    dm.company_settings.get_logo_path.return_value = None
    dm.company_settings.get_settings.return_value = {
        "Company_Name": "ستوك لام للأجهزة",
        "Address": "الجزائر العاصمة",
        "Phone": "0550123456",
        "Email": "contact@stocklam.dz",
    }

    sample_order = {
        "Order_ID": 77,
        "Order_Number": "1-BC-0077",
        "Bond_Type": "BON_LIVRAISON",
        "Client_Name": "شركة الأمل للتجهيز",
        "Client_Phone": "0555998877",
        "Delivery_Address": "حي النصر، وهران",
        "Order_Date": "2026-12-07 14:30",
        "Total_Amount_TTC": 120582.42,
        "Amount_Paid_So_Far": 50000.0,
        "Amount_Remaining_Credit": 70582.42,
        "lines": [
            {
                "Product_Name": "غسالة أوتوماتيك 8 كغ إينوكس",
                "Brand_Mark": "BOSCH",
                "Color_Finish": "Inox",
                "Quantity_Ordered": 2,
                "Unit_Price_TTC": 60291.21,
                "Line_Total_TTC": 120582.42,
            }
        ],
    }
    sample_exit = {
        "exit_doc_type": "BON_ROUGE",
        "exit_bond_number": "BRG-260012",
        "gate_pass": "LP-88",
        "scanned_lines": [
            {
                "product_name": "غسالة أوتوماتيك 8 كغ إينوكس",
                "brand": "BOSCH",
                "color": "Inox",
                "code_display": "4242005198030",
                "qty_required": 2,
                "scanned_codes": ["SN-001", "SN-002"],
            }
        ],
    }
    sample_ticket = {
        "Ticket_ID": 15,
        "Ticket_Number": "SAV-260015",
        "Bon_Reparation_Barcode": "BREP-260015",
        "Client_Name": "محمد أمين",
        "Product_Name": "ثلاجة نو فروست 420 لتر",
        "Serial_Number": "SN-REF-991",
        "Is_Under_Warranty": True,
        "Customer_Stated_Symptom": "توقف التبريد السفلي",
        "Reception_Date": "2026-12-07 10:15",
    }

    prev_lang = get_language()
    try:
        # Keep UI strictly French while documents are configured A5 + Arabic to prove decoupling!
        set_language("fr", apply_qt=False)
        store.save_pdf({"document_paper_size": "A5", "document_language": "ar"})

        order_a5_ar = str(tmp_path / "order_a5_ar.pdf")
        assert export_order_bon_to_pdf(dm, sample_order, output_path=order_a5_ar) == order_a5_ar
        w, h = _inspect_pdf_page(order_a5_ar)
        assert abs(w - 419.53) < 3.0 and abs(h - 595.28) < 3.0  # A5 portrait

        exit_a5_ar = str(tmp_path / "exit_a5_ar.pdf")
        assert export_exit_bon_to_pdf(dm, sample_order, exit_info=sample_exit, output_path=exit_a5_ar) == exit_a5_ar
        w, h = _inspect_pdf_page(exit_a5_ar)
        assert abs(w - 419.53) < 3.0 and abs(h - 595.28) < 3.0

        sav_a5_ar = str(tmp_path / "sav_a5_ar.pdf")
        assert export_sav_bon_to_pdf(dm, sample_ticket, output_path=sav_a5_ar) == sav_a5_ar
        w, h = _inspect_pdf_page(sav_a5_ar)
        assert abs(w - 419.53) < 3.0 and abs(h - 595.28) < 3.0

        # Switch settings to A4 + French
        store.save_pdf({"document_paper_size": "A4", "document_language": "fr"})
        order_a4_fr = str(tmp_path / "order_a4_fr.pdf")
        assert export_order_bon_to_pdf(dm, sample_order, output_path=order_a4_fr) == order_a4_fr
        w4, h4 = _inspect_pdf_page(order_a4_fr)
        assert abs(w4 - 595.28) < 3.0 and abs(h4 - 841.89) < 3.0  # A4 portrait

        # Client Statement in BOTH A5-AR and A4-FR
        dm.clients.get_client_ledger.return_value = {
            "client": {
                "Client_ID": 1,
                "Client_Name": "AZEA",
                "Price_Tier": "Prix_1",
                "Contact_Person": "ZEAZE",
                "Phone": "AZEAZE",
                "Tax_ID_Number": "AZEAZE",
                "Commercial_Reg_No": "AZEAZEA",
                "City": "EAZE",
                "Credit_Limit": 10000.0,
            },
            "initial_balance": 0.0,
            "final_balance": 0.0,
            "transactions": [
                {
                    "date": "2026-12-07",
                    "type": "Bon Comptant (Bureaux)",
                    "reference": "FAC-C-260010",
                    "debit": 46683.0,
                    "credit": 0.0,
                    "balance": 46683.0,
                },
                {
                    "date": "2026-12-07",
                    "type": "Règlement Caisse (Bureaux)",
                    "reference": "FAC-C-260010",
                    "debit": 0.0,
                    "credit": 46683.0,
                    "balance": 0.0,
                },
            ],
        }
        dlg = ClientStatementDialog(dm, client_id=1)
        dlg.date_start.setDate(QDate(2026, 12, 1))
        dlg.date_end.setDate(QDate(2026, 12, 7))

        store.save_pdf({"document_paper_size": "A5", "document_language": "ar"})
        stmt_a5_ar = str(tmp_path / "stmt_a5_ar.pdf")
        assert dlg._generate_pdf_file(stmt_a5_ar) is True
        sw, sh = _inspect_pdf_page(stmt_a5_ar)
        assert abs(sw - 419.53) < 3.0 and abs(sh - 595.28) < 3.0

        store.save_pdf({"document_paper_size": "A4", "document_language": "fr"})
        stmt_a4_fr = str(tmp_path / "stmt_a4_fr.pdf")
        assert dlg._generate_pdf_file(stmt_a4_fr) is True
        sw4, sh4 = _inspect_pdf_page(stmt_a4_fr)
        assert abs(sw4 - 595.28) < 3.0 and abs(sh4 - 841.89) < 3.0
        dlg.deleteLater()
    finally:
        set_language(prev_lang, apply_qt=False)


def test_order_desk_removes_scanner_btn_and_fixes_rtl_close_button(qapp):
    """OrderDeskWidget must omit scanner button and keep close button contained inside tab in RTL & LTR."""
    dm = MagicMock()
    dm.current_user = {"User_ID": 1, "Username": "admin"}
    dm.clients.get_all_clients.return_value = [{"Client_ID": 1, "Client_Name": "Client", "Phone": "0550"}]
    dm.serials.get_catalog_with_theoretical_stock.return_value = []

    prev_lang = get_language()
    prev_dir = qapp.layoutDirection()
    try:
        set_language("ar", apply_qt=True)
        desk = OrderDeskWidget(data_manager=dm)
        desk.resize(1100, 700)
        desk.show()
        desk._create_new_session()
        qapp.processEvents()

        assert not hasattr(desk, "btn_bind_scanner")
        tb = desk.session_tab_bar
        assert tb.count() == 2
        for i in range(tb.count()):
            tr_rect = tb.tabRect(i)
            btn = tb.tabButton(i, QTabBar.RightSide)
            assert btn is not None
            bg = btn.geometry()
            assert bg.left() >= tr_rect.left()
            assert bg.right() <= tr_rect.right()
            assert bg.top() >= tr_rect.top()
            assert bg.bottom() <= tr_rect.bottom()
        desk.deleteLater()
    finally:
        set_language(prev_lang, apply_qt=False)
        qapp.setLayoutDirection(prev_dir)


def test_voucher_terminology_pc_credit_livraison_versement():
    """Bons & Statements strictly use Paiement Complet (PC), Crédit (CR), Livraison (PL), Versement."""
    from ui.widgets.settings.pdf.pdf_document_service import doc_tr
    from ui.widgets.clients.client_statement_dialog import _format_statement_op_label

    assert doc_tr("pdf_docs.bon_c", "fr") == "PAIEMENT COMPLET (PC)"
    assert doc_tr("pdf_docs.bon_credit", "fr") == "PAIEMENT À CRÉDIT (CR)"
    assert doc_tr("pdf_docs.bon_livraison", "fr") == "PAIEMENT À LA LIVRAISON (PL)"
    assert doc_tr("pdf_docs.bon_versement", "fr") == "VERSEMENT"

    assert doc_tr("pdf_docs.bon_c", "ar") == "دفع كامل (PC)"
    assert doc_tr("pdf_docs.bon_credit", "ar") == "دفع بالآجل (CR)"
    assert doc_tr("pdf_docs.bon_livraison", "ar") == "دفع عند التوصيل (PL)"
    assert "دفعة مالية" in doc_tr("pdf_docs.bon_versement", "ar")

    for lang in ("fr", "ar"):
        assert "comptant" not in doc_tr("desks.order_bons.bond_type_bon_c", lang).lower()
        assert "comptant" not in _format_statement_op_label("Bon Comptant (Bureaux)", lang).lower()
        assert "pc" not in doc_tr("desks.dispatch_scan.type_BON_VERSEMENT", lang).lower()
