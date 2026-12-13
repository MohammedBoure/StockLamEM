# -*- coding: utf-8 -*-
"""Tests verifying all Bureaux (المكتب) sub-interfaces work with and display the new product barcode system."""

import os
import tempfile
import unittest
from contextlib import contextmanager
from unittest.mock import MagicMock

from PySide6.QtWidgets import QApplication

from database.bond_lifecycle_manager import BondLifecycleManager
from database.serial_tracking_manager import SerialTrackingManager
from i18n import set_language
from ui.widgets.appliance_desks.bon_pdf_export import HAS_REPORTLAB, export_order_bon_to_pdf
from ui.widgets.appliance_desks.cashier_desk_view import CashierDeskWidget, OrderArticlesDialog
from ui.widgets.appliance_desks.dispatch_bon_scan_dialog import DispatchBonScanDialog
from ui.widgets.appliance_desks.dispatch_desk_view import DispatchDeskWidget
from ui.widgets.appliance_desks.order_bons_dialog import OrderBonEditDialog, OrderDeskBonsDialog
from ui.widgets.appliance_desks.order_desk_view import OrderDeskWidget


class TestBureauxNewBarcodeSystem(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["PYTEST_CURRENT_TEST"] = "1"
        cls.app = QApplication.instance() or QApplication([])

    @staticmethod
    def _make_fake_db(cursor):
        conn = MagicMock()
        conn.cursor.return_value = cursor
        conn.is_connected.return_value = True
        db = MagicMock()

        @contextmanager
        def _ctx():
            yield conn

        db.get_db_connection = _ctx
        db.get_raw_connection.return_value = conn
        return db

    def _make_order_dm(self):
        dm = MagicMock()
        dm.manufacturers.get_all_manufacturers.return_value = []
        dm.families.get_all_families.return_value = []
        dm.colors.get_all_colors.return_value = []
        dm.clients.get_all_clients.return_value = [
            {"Client_ID": 1, "Client_Name": "Client Comptoir", "Phone": "", "Price_Tier": "Prix_1"}
        ]
        catalog = [
            {
                "Product_ID": 10,
                "Brand_Mark": "Cristor",
                "Product_Name": "CRISTOR 240 L",
                "Category_Name": "Froid",
                "Primary_Ref": "CR-240W",
                "All_Refs": "CR-240W",
                "Barcode": "938836",
                "Color_Finish": "Blanc",
                "Physical_Qty": 10,
                "Physical_Stock_Qty": 10,
                "Available_Theoretical_Qty": 9,
                "Unit_Price_TTC": 15000.0,
                "Price_1_TTC": 15000.0,
            }
        ]
        dm.serials.get_catalog_with_theoretical_stock.return_value = catalog
        dm.serials.find_product_by_any_barcode.side_effect = (
            lambda bc: catalog[0] if str(bc).strip() == "938836" else None
        )
        return dm

    def test_backend_prioritizes_exact_product_barcode_and_fetches_lines_barcode(self):
        cursor = MagicMock()
        cursor.fetchone.return_value = {"Product_ID": 10}
        db = self._make_fake_db(cursor)
        stm = SerialTrackingManager(db)
        stm.get_catalog_with_theoretical_stock = MagicMock(return_value=[{"Product_ID": 10, "Barcode": "938836"}])

        res = stm.find_product_by_any_barcode("938836")
        self.assertIsNotNone(res)
        sql_used = cursor.execute.call_args_list[0][0][0]
        self.assertIn("ORDER BY", sql_used)
        self.assertIn("(Barcode = %s) DESC", sql_used)

        cursor2 = MagicMock()
        cursor2.fetchall.return_value = []
        blm = BondLifecycleManager(self._make_fake_db(cursor2))
        blm.get_order_lines(42)
        lines_sql = cursor2.execute.call_args_list[0][0][0]
        self.assertIn("p.Manuf_Cat_No", lines_sql)
        self.assertIn("b.Internal_Barcode", lines_sql)

    def test_order_desk_catalog_cart_and_arabic_show_barcode(self):
        dm = self._make_order_dm()
        set_language("ar", apply_qt=False)
        widget = OrderDeskWidget(dm)
        try:
            self.assertEqual(widget.table.columnCount(), 9)
            self.assertEqual(widget.table.horizontalHeaderItem(3).text(), "المرجع")
            self.assertEqual(widget.table.horizontalHeaderItem(4).text(), "الباركود")
            self.assertEqual(widget.table.item(0, 3).text(), "CR-240W")
            self.assertEqual(widget.table.item(0, 4).text(), "938836")

            # Scan 6-digit barcode via search enter
            widget.txt_search.setText("938836")
            widget._on_search_return_pressed()

            self.assertEqual(widget.cart_table.columnCount(), 7)
            self.assertEqual(widget.cart_table.horizontalHeaderItem(1).text(), "المرجع")
            self.assertEqual(widget.cart_table.horizontalHeaderItem(2).text(), "الباركود")
            self.assertEqual(widget.cart_table.item(0, 1).text(), "CR-240W")
            self.assertEqual(widget.cart_table.item(0, 2).text(), "938836")
        finally:
            widget.deleteLater()
            set_language("fr", apply_qt=False)

    def test_order_bons_dialogs_show_and_search_by_barcode(self):
        dm = self._make_order_dm()
        sample_bon = {
            "Order_ID": 100,
            "Order_Number": "1-BC-2026-0100",
            "Client_ID": 1,
            "Client_Name": "Client Comptoir",
            "Bond_Type": "BON_C",
            "Status": "CONFIRMED_PENDING_PAYMENT",
            "Total_Amount_TTC": 15000.0,
            "lines": [
                {
                    "Product_ID": 10,
                    "Product_Name": "CRISTOR 240 L",
                    "Brand_Mark": "Cristor",
                    "Barcode": "938836",
                    "Color_Finish": "Blanc",
                    "Quantity_Ordered": 1,
                    "Unit_Price_TTC": 15000.0,
                }
            ],
        }
        dm.bonds.get_order_desk_bons.return_value = [sample_bon]

        bons_dlg = OrderDeskBonsDialog(data_manager=dm)
        edit_dlg = OrderBonEditDialog(
            data_manager=dm,
            order_data=sample_bon,
            clients_list=dm.clients.get_all_clients(),
            catalog_items=dm.serials.get_catalog_with_theoretical_stock(),
        )
        try:
            bons_dlg.txt_search.setText("938836")
            self.assertEqual(bons_dlg.table.rowCount(), 1)

            self.assertIn("938836", edit_dlg.cbo_add_prod.itemText(0))
            self.assertEqual(edit_dlg.table.columnCount(), 6)
            self.assertEqual(edit_dlg.table.item(0, 1).text(), "938836")
        finally:
            bons_dlg.deleteLater()
            edit_dlg.deleteLater()

    def test_caisse_and_dispatch_show_and_scan_new_barcode(self):
        dm = self._make_order_dm()
        sample_order = {
            "Order_ID": 77,
            "Order_Number": "1-BC-2026-0077",
            "Client_ID": 1,
            "Client_Name": "Client A",
            "Client_Phone": "0550112233",
            "Bond_Type": "BON_C",
            "Status": "PAID_PENDING_DISPATCH",
            "Total_Amount_TTC": 30000.0,
            "Order_Date": "2026-12-08 14:00:00",
            "lines": [
                {
                    "Line_ID": 501,
                    "Product_ID": 10,
                    "Product_Name": "CRISTOR 240 L",
                    "Brand_Mark": "Cristor",
                    "Color_Finish": "Blanc",
                    "Barcode": "938836",
                    "Manuf_Cat_No": "CR-240W",
                    "Primary_Ref": "CR-240W",
                    "Batch_Barcodes": "938836",
                    "Quantity_Ordered": 2,
                    "Quantity_Dispatched": 0,
                    "Unit_Price_TTC": 15000.0,
                    "Line_Total_TTC": 30000.0,
                }
            ],
        }
        dm.bonds.get_caisse_order_queue.return_value = [sample_order]
        dm.bonds.get_dispatch_order_queue.return_value = [sample_order]
        dm.serials.get_serial_details.return_value = None

        articles_dlg = OrderArticlesDialog(sample_order, lines=sample_order["lines"])
        caisse = CashierDeskWidget(data_manager=dm)
        dispatch = DispatchDeskWidget(data_manager=dm)
        scan_dlg = DispatchBonScanDialog(data_manager=dm, order_data=sample_order)
        try:
            self.assertIn("938836", articles_dlg.table.item(0, 1).text())

            caisse._filter_queue_table("938836")
            self.assertFalse(caisse.queue_table.isRowHidden(0))

            dispatch.txt_order_search.setText("938836")
            self.assertEqual(dispatch.table.rowCount(), 1)
            self.assertIn("938836", dispatch.table.item(0, 4).toolTip())

            self.assertTrue(scan_dlg.table.item(0, 2).text().startswith("938836"))
            self.assertTrue(scan_dlg.process_scan("938836"))
            self.assertTrue(scan_dlg.process_scan("938836"))
            self.assertFalse(scan_dlg.process_scan("938836"))  # Already reached qty=2
            self.assertEqual(scan_dlg.table.item(0, 4).text(), "2 / 2")
            self.assertEqual(scan_dlg.table.item(0, 5).text(), "938836")
        finally:
            articles_dlg.deleteLater()
            caisse.deleteLater()
            dispatch.deleteLater()
            scan_dlg.deleteLater()

    def test_order_pdf_export_includes_barcode(self):
        if not HAS_REPORTLAB:
            self.skipTest("reportlab not installed")
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = os.path.join(tmpdir, "bon.pdf")
            with patch("ui.widgets.appliance_desks.bon_pdf_export._open_pdf_if_interactive"):
                res_path = export_order_bon_to_pdf(
                    None,
                    {
                        "Order_Number": "1-BC-2026-0100",
                        "Client_Name": "Client Comptoir",
                        "Bond_Type": "BON_C",
                        "Total_Amount_TTC": 15000.0,
                        "lines": [
                            {
                                "Product_Name": "CRISTOR 240 L",
                                "Brand_Mark": "Cristor",
                                "Barcode": "938836",
                                "Manuf_Cat_No": "CR-240W",
                                "Color_Finish": "Blanc",
                                "Quantity_Ordered": 1,
                                "Unit_Price_TTC": 15000.0,
                                "Line_Total_TTC": 15000.0,
                            }
                        ],
                    },
                    output_path=out_path,
                )
            self.assertEqual(res_path, out_path)
            self.assertTrue(os.path.exists(out_path))
            self.assertGreater(os.path.getsize(out_path), 0)

    def test_arabic_pdf_header_logo_preserves_aspect_ratio_and_reste_stays_single_line(self):
        if not HAS_REPORTLAB:
            self.skipTest("reportlab not installed")

        from unittest.mock import patch
        from PySide6.QtCore import QBuffer, QIODevice, Qt
        from PySide6.QtGui import QImage
        from reportlab.platypus import Image as RLImage, Table as RLTable
        from ui.widgets.settings.pdf.pdf_config_tab import PdfConfigWidget
        from ui.widgets.settings.pdf.pdf_document_service import (
            build_document_header,
            get_doc_metrics,
            make_doc_styles,
        )

        # Build an asymmetric 120x300 (ratio 0.40) test logo PNG
        qimg = QImage(120, 300, QImage.Format_RGBA8888)
        qimg.fill(Qt.red)
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        qimg.save(buf, "PNG")
        png_bytes = bytes(buf.data())

        fake_store = MagicMock()
        fake_store.load_banner_bytes.return_value = png_bytes
        fake_store.load_general.return_value = {}
        fake_store.load_pdf.return_value = {
            "document_paper_size": "A5",
            "document_language": "ar",
            "banner_placement": "header_opposite",
            "banner_img_w_cm": 12.0,
            "banner_img_h_cm": 2.2,
        }
        fake_store.load_stamps.return_value = []

        # 1) Verify header uploaded logo preserves 120/300 = 0.40 aspect ratio (not squashed horizontally)
        prefs = {
            "paper_size": "A5",
            "doc_lang": "ar",
            "theme_color": "#007572",
            "settings": fake_store.load_pdf.return_value,
            "pdf_settings": fake_store.load_pdf.return_value,
            "local_store": fake_store,
            "company": {"name": "شركة تجريبية", "address": "الجزائر"},
        }
        metrics = get_doc_metrics("A5")
        styles = make_doc_styles("ar", metrics)
        hdr_tbl = build_document_header(
            doc_title="دفع عند التوصيل (PL)",
            doc_ref="رقم الوصل : 3-PL-2600008",
            doc_date="التاريخ : 2026-12-13",
            barcode_value="3-PL-2600008",
            prefs=prefs,
            metrics=metrics,
            styles=styles,
            type_badge="PL",
        )
        company_flow = hdr_tbl._cellvalues[0][1]
        imgs = [f for f in company_flow if isinstance(f, RLImage)]
        self.assertEqual(len(imgs), 1)
        self.assertAlmostEqual(imgs[0].drawWidth / imgs[0].drawHeight, 120.0 / 300.0, places=2)

        # 2) Verify 'الباقي للدفع' amount '111 436,36 دج' never splits onto 2 lines inside its cell on A5 or A4
        captured_elements = []

        def _capture_build(self_doc, elems, **_kwargs):
            captured_elements.extend(elems)
            with open(self_doc.filename, "wb") as fp:
                fp.write(b"%PDF-1.4\n")

        with tempfile.TemporaryDirectory() as tmp:
            for paper in ("A5", "A4"):
                captured_elements.clear()
                fake_store.load_pdf.return_value["document_paper_size"] = paper
                prefs_paper = dict(prefs, paper_size=paper)
                out_pdf = os.path.join(tmp, f"pl_{paper}.pdf")
                with patch("ui.widgets.appliance_desks.bon_pdf_export.resolve_pdf_preferences", return_value=prefs_paper), \
                     patch("ui.widgets.appliance_desks.bon_pdf_export.SimpleDocTemplate.build", _capture_build):
                    res = export_order_bon_to_pdf(
                        None,
                        {
                            "Order_Number": "3-PL-2600008",
                            "Client_Name": "Test",
                            "Bond_Type": "BON_LIVRAISON",
                            "Total_Amount_TTC": 111436.36,
                            "Paid_Amount": 0.0,
                            "Remaining_Amount": 111436.36,
                            "lines": [
                                {
                                    "Product_Name": "SINGER START 1306",
                                    "Barcode": "259476",
                                    "Quantity_Ordered": 1,
                                    "Unit_Price_TTC": 111436.36,
                                    "Line_Total_TTC": 111436.36,
                                }
                            ],
                        },
                        output_path=out_pdf,
                        paper_size=paper,
                        doc_language="ar",
                    )
                self.assertEqual(res, out_pdf)
                reste_tbls = [
                    el for el in captured_elements
                    if isinstance(el, RLTable) and len(el._cellvalues) == 1 and len(el._cellvalues[0]) == 2
                ]
                self.assertTrue(reste_tbls, f"Missing reste table on {paper}")
                reste_tbl = reste_tbls[-1]
                val_para = reste_tbl._cellvalues[0][0]
                lbl_para = reste_tbl._cellvalues[0][1]
                col0_w = reste_tbl._colWidths[0] - 2.0 * (get_doc_metrics(paper)["cell_pad"] + 6.0)
                col1_w = reste_tbl._colWidths[1] - 2.0 * (get_doc_metrics(paper)["cell_pad"] + 6.0)
                val_para.wrap(col0_w, 200)
                lbl_para.wrap(col1_w, 200)
                self.assertEqual(len(val_para.blPara.lines), 1, f"Reste amount wrapped on {paper}")
                self.assertEqual(len(lbl_para.blPara.lines), 1, f"Reste label wrapped on {paper}")

        # 3) Verify Settings live preview paints cleanly with the uploaded banner
        cfg_tab = PdfConfigWidget(None, local_store=fake_store, can_manage_stamps=False)
        try:
            cfg_tab.preview_widget.resize(420, 560)
            pm = cfg_tab.preview_widget.grab()
            self.assertFalse(pm.isNull())
        finally:
            cfg_tab.deleteLater()
            self.app.processEvents()

    def test_caisse_exact_amount_auto_switches_pending_bons_to_pc(self):
        orders = [
            {
                "Order_ID": 301,
                "Order_Number": "3-PL-2600301",
                "Client_ID": 10,
                "Client_Name": "Client PL",
                "Bond_Type": "BON_LIVRAISON",
                "Total_Amount_TTC": 55000.0,
                "Status": "CONFIRMED_PENDING_PAYMENT",
                "Amount_Remaining_Credit": 55000.0,
                "lines": [],
            },
            {
                "Order_ID": 302,
                "Order_Number": "2-CR-2600302",
                "Client_ID": 10,
                "Client_Name": "Client CR",
                "Bond_Type": "BON_CREDIT",
                "Total_Amount_TTC": 42000.0,
                "Status": "CONFIRMED_PENDING_PAYMENT",
                "Amount_Remaining_Credit": 42000.0,
                "lines": [],
            },
            {
                "Order_ID": 303,
                "Order_Number": "4-VER-2600303",
                "Client_ID": 10,
                "Client_Name": "Client VER",
                "Bond_Type": "BON_VERSEMENT",
                "Total_Amount_TTC": 25000.0,
                "Status": "CONFIRMED_PENDING_PAYMENT",
                "Amount_Remaining_Credit": 25000.0,
                "lines": [],
            },
        ]
        dm = MagicMock()
        dm.bonds.get_caisse_order_queue.return_value = list(orders)
        dm.bonds.get_client_wallet.return_value = {
            "current_balance": 0.0,
            "real_deposit_balance": 0.0,
            "virtual_credit_balance": 0.0,
        }
        dm.bonds.get_recent_caisse_bons.return_value = []

        caisse = CashierDeskWidget(data_manager=dm)
        try:
            # 1) BON_LIVRAISON (PL) + Exact button -> BON_C (PC)
            caisse.queue_table.setCurrentCell(0, 0)
            caisse._on_order_selected()
            self.assertEqual(caisse._effective_bond_type(), "BON_LIVRAISON")
            caisse.btn_exact_cash.click()
            self.assertEqual(caisse._effective_bond_type(), "BON_C")
            self.assertTrue(caisse.bon_mode_buttons["BON_C"].isChecked())
            self.assertFalse(caisse.btn_val_bon_c.isHidden())
            self.assertEqual(caisse.txt_cash.text(), "55000")

            # 2) BON_CREDIT (CR) + touch numpad "Exact" -> BON_C (PC)
            caisse.queue_table.setCurrentCell(1, 0)
            caisse._on_order_selected()
            self.assertEqual(caisse._effective_bond_type(), "BON_CREDIT")
            caisse._on_touch_numpad_key("Exact")
            self.assertEqual(caisse._effective_bond_type(), "BON_C")
            self.assertTrue(caisse.bon_mode_buttons["BON_C"].isChecked())
            self.assertEqual(caisse.txt_cash.text(), "42000")

            # 3) BON_VERSEMENT (VER) + Exact button -> BON_C (PC)
            caisse.queue_table.setCurrentCell(2, 0)
            caisse._on_order_selected()
            self.assertEqual(caisse._effective_bond_type(), "BON_VERSEMENT")
            caisse.btn_exact_cash.click()
            self.assertEqual(caisse._effective_bond_type(), "BON_C")
            self.assertEqual(caisse.txt_cash.text(), "25000")
        finally:
            caisse.close()
            caisse.deleteLater()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
