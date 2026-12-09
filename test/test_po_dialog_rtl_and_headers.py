# -*- coding: utf-8 -*-
"""Tests for PurchaseOrderDialog RTL layout, Arabic table headers, and barcode search."""

import os
import unittest
from unittest.mock import MagicMock

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from i18n import get_translator, set_language
from ui.widgets.procurement.dialogs import PurchaseOrderDialog


class TestPurchaseOrderDialogRtlAndHeaders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["PYTEST_CURRENT_TEST"] = "1"
        cls.app = QApplication.instance() or QApplication([])

    def tearDown(self):
        set_language("fr", apply_qt=False)

    def test_translator_t_returns_localized_header_lists(self):
        set_language("ar", apply_qt=False)
        ar_headers = get_translator().t("procurement.po_dialog.headers")
        self.assertIsInstance(ar_headers, list)
        self.assertEqual(len(ar_headers), 7)
        self.assertEqual(ar_headers[0], "التعيين")
        self.assertEqual(ar_headers[5], "الإجمالي التقديري (TTC)")

        set_language("fr", apply_qt=False)
        fr_headers = get_translator().t("procurement.po_dialog.headers")
        self.assertIsInstance(fr_headers, list)
        self.assertEqual(fr_headers[0], "Désignation")

    def test_po_dialog_rtl_layout_fit_headers_and_barcode_search(self):
        set_language("ar", apply_qt=True)
        suppliers = [{"Supplier_ID": 1, "Supplier_Name": "ets kenioua"}]
        products = [
            {
                "Product_ID": 10,
                "Product_Name": "CRISTOR 240 L",
                "Manuf_Name": "Cristor",
                "Barcode": "938836",
                "Ordering_Unit": "U",
                "Stock_Unit": "U",
                "Usage_Unit": "U",
            }
        ]
        parent = MagicMock()
        parent.manager = MagicMock()
        parent.manager.po.get_products_latest_stock_prices.return_value = {}

        dlg = PurchaseOrderDialog(suppliers, products)
        try:
            self.assertEqual(dlg.layoutDirection(), Qt.LayoutDirection.RightToLeft)
            self.assertEqual(
                dlg.scroll_area.horizontalScrollBarPolicy(),
                Qt.ScrollBarAlwaysOff,
            )
            self.assertGreaterEqual(dlg.lines_table.minimumHeight(), 200)
            self.assertGreaterEqual(dlg.order_date.minimumWidth(), 130)
            self.assertGreaterEqual(dlg.delivery_date.minimumWidth(), 130)

            # Table headers must be localized in Arabic
            hdr0 = dlg.lines_table.horizontalHeaderItem(0).text()
            hdr5 = dlg.lines_table.horizontalHeaderItem(5).text()
            self.assertEqual(hdr0, "التعيين")
            self.assertEqual(hdr5, "الإجمالي التقديري (TTC)")

            # Form content minimum width must fit comfortably inside dialog width
            self.assertLessEqual(dlg.form_widget.minimumSizeHint().width(), dlg.width())

            # Validate header first (unlocks product entry), then scan/enter barcode
            dlg.validate_header()
            dlg.product_search.setText("938836")
            dlg.handle_enter_pressed()
            self.assertIn("CRISTOR 240 L", dlg.product_search.text())
            self.assertTrue(dlg.unit_combo.isEnabled())
            self.assertEqual(dlg.unit_combo.currentText(), "U")
            dlg.handle_add_or_save()
            self.assertEqual(dlg.lines_table.rowCount(), 1)
            self.assertEqual(dlg.lines_table.item(0, 0).text(), "CRISTOR 240 L")
        finally:
            dlg.close()


if __name__ == "__main__":
    unittest.main()
