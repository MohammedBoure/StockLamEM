import unittest
from decimal import Decimal

from i18n import set_language
from ui.formatting import (
    _to_decimal,
    format_money,
    format_money_ltr,
    format_quantity,
    quantity_to_int,
)


class UIFormattingTests(unittest.TestCase):
    def test_quantities_are_displayed_as_integers(self):
        self.assertEqual(format_quantity("10.00"), "10")
        self.assertEqual(format_quantity("7.4"), "7")
        self.assertEqual(format_quantity("7.5"), "8")

    def test_money_keeps_two_decimals(self):
        self.assertEqual(format_money("10"), "10,00")
        self.assertEqual(format_money("1234.5", "DA"), "1 234,50 DA")
        self.assertEqual(format_money("29950.00"), "29 950,00")
        self.assertEqual(format_money("100000.23"), "100 000,23")

    def test_number_parsing_accepts_decimal_and_thousand_commas(self):
        self.assertEqual(quantity_to_int("12,0"), 12)
        self.assertEqual(format_money("1 234,50"), "1 234,50")
        self.assertEqual(format_money("1,234.50"), "1 234,50")
        self.assertEqual(_to_decimal("29 950,00"), Decimal("29950.00"))
        self.assertEqual(_to_decimal("100 000,23"), Decimal("100000.23"))
        self.assertEqual(_to_decimal("Total TTC: 29 950,00 DA"), Decimal("29950.00"))

    def test_rtl_money_and_quantity_isolate_bidi_and_parse_roundtrip(self):
        set_language("ar", apply_qt=False)
        try:
            self.assertEqual(format_money(10000), "\u206610 000,00\u2069")
            self.assertEqual(format_money(10000, "دج"), "\u206610 000,00\u2069 دج")
            self.assertEqual(format_money(10000, "DA"), "\u206610 000,00 DA\u2069")
            self.assertEqual(format_quantity(-15), "\u2066-15\u2069")
            self.assertEqual(
                format_money_ltr(10000, "DA", prefix="+"),
                "\u2066+10 000,00 DA\u2069",
            )
            self.assertEqual(_to_decimal("\u206610 000,00\u2069"), Decimal("10000.00"))
            self.assertEqual(quantity_to_int("\u2066-15\u2069"), -15)
        finally:
            set_language("fr", apply_qt=False)

    def test_rtl_qt_text_layout_keeps_thousands_order(self):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QTextLayout, QTextOption
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])
        _ = app
        set_language("ar", apply_qt=False)
        try:
            opt = QTextOption()
            opt.setTextDirection(Qt.LayoutDirection.RightToLeft)

            for text in (format_money(10000), format_quantity(-15)):
                layout = QTextLayout(text)
                layout.setTextOption(opt)
                layout.beginLayout()
                line = layout.createLine()
                layout.endLayout()
                # Interior positions inside \u2066...\u2069 must progress monotonically left-to-right
                xs = [line.cursorToX(i)[0] for i in range(2, len(text) - 1)]
                self.assertEqual(len(xs), len(text) - 3)
                self.assertEqual(xs, sorted(xs))
                self.assertEqual(len(set(xs)), len(xs))
        finally:
            set_language("fr", apply_qt=False)


if __name__ == "__main__":
    unittest.main()
