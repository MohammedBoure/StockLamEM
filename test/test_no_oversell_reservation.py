# -*- coding: utf-8 -*-
"""Regression tests for Scenario #21: strictly block overselling / negative available stock."""

import sys
import unittest
from decimal import Decimal
from unittest.mock import MagicMock

from PySide6.QtWidgets import QApplication

from database.bond_lifecycle_manager._order_desk import BondOrderDeskMixin
from ui.widgets.appliance_desks.order_desk_view import OrderDeskWidget


def _get_qapp():
    return QApplication.instance() or QApplication(sys.argv)


class _FakeOrderDeskMgr(BondOrderDeskMixin):
    def __init__(self, batches, existing_order=None):
        self.db = MagicMock()
        self.conn = MagicMock()
        self.cur = MagicMock()
        self.conn.cursor.return_value = self.cur
        self.cur.lastrowid = 77
        self._batches = batches
        self._existing_order = existing_order
        self.events = []

    def _get_connection(self):
        return self.conn

    def _ensure_bond_enum_schema(self, cursor, conn):
        pass

    def _ensure_delivery_details_schema(self, cursor):
        pass

    def _safe_start_transaction(self, conn):
        pass

    def generate_unified_bon_number(self, cursor, client_id):
        return f"{client_id}-0099"

    def _expand_items_with_linked_companions(self, cursor, items):
        return items

    def log_bon_event(self, cursor, **kwargs):
        self.events.append(kwargs)


class TestNoOversellReservation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _get_qapp()

    def test_create_order_rejects_when_phys_positive_but_avail_zero(self):
        mgr = _FakeOrderDeskMgr(
            batches=[{"Batch_ID": 5, "Quantity_Current": 2, "Theoretical_Reserved_Qty": 2}]
        )
        mgr.cur.fetchall.return_value = mgr._batches

        with self.assertRaises(ValueError) as ctx:
            mgr.create_sales_order_draft(
                client_id=4,
                order_desk_user_id=1,
                items=[{"product_id": 11, "name": "IRS-TV-50", "quantity": 1, "unit_price_ttc": 65450.0}],
            )
        self.assertIn("IRS-TV-50", str(ctx.exception))
        self.assertIn("المتاح: 0", str(ctx.exception))
        mgr.conn.rollback.assert_called_once()
        mgr.conn.commit.assert_not_called()
        for c in mgr.cur.execute.call_args_list:
            self.assertNotIn("UPDATE Inventory_Batches", c.args[0])

    def test_create_order_rejects_when_requested_exceeds_available(self):
        mgr = _FakeOrderDeskMgr(
            batches=[{"Batch_ID": 5, "Quantity_Current": 2, "Theoretical_Reserved_Qty": 1}]
        )
        mgr.cur.fetchall.return_value = mgr._batches

        with self.assertRaises(ValueError) as ctx:
            mgr.create_sales_order_draft(
                client_id=4,
                order_desk_user_id=1,
                items=[{"product_id": 11, "name": "IRS-TV-50", "quantity": 2, "unit_price_ttc": 65450.0}],
            )
        self.assertIn("المتاح: 1", str(ctx.exception))
        mgr.conn.rollback.assert_called_once()
        mgr.conn.commit.assert_not_called()

    def test_create_order_allows_exact_last_available_unit(self):
        mgr = _FakeOrderDeskMgr(
            batches=[{"Batch_ID": 5, "Quantity_Current": 2, "Theoretical_Reserved_Qty": 1}]
        )
        mgr.cur.fetchall.return_value = mgr._batches

        res = mgr.create_sales_order_draft(
            client_id=4,
            order_desk_user_id=1,
            items=[{"product_id": 11, "name": "IRS-TV-50", "quantity": 1, "unit_price_ttc": 65450.0}],
        )
        self.assertTrue(res["success"])
        mgr.conn.commit.assert_called_once()
        updates = [c.args[1] for c in mgr.cur.execute.call_args_list if "UPDATE Inventory_Batches" in c.args[0]]
        self.assertEqual(updates, [(1, 5)])

    def test_update_order_rejects_when_avail_insufficient(self):
        mgr = _FakeOrderDeskMgr(
            batches=[{"Batch_ID": 5, "Quantity_Current": 2, "Theoretical_Reserved_Qty": 2}]
        )
        mgr.cur.fetchone.side_effect = [
            {
                "Order_ID": 44,
                "Order_Number": "4-0044",
                "Client_ID": 4,
                "Bond_Type": "BON_C",
                "Status": "CONFIRMED_PENDING_PAYMENT",
                "Total_Amount_TTC": Decimal("65450.00"),
            },
            None,  # existing_inv
        ]
        mgr.cur.fetchall.side_effect = [
            [],  # old_lines (adding a brand new product with 0 prior reservation)
            mgr._batches,
        ]

        with self.assertRaises(ValueError) as ctx:
            mgr.update_sales_order_draft(
                order_id=44,
                client_id=4,
                bond_type="BON_C",
                items=[{"product_id": 11, "name": "IRS-TV-50", "quantity": 1, "unit_price_ttc": 65450.0}],
            )
        self.assertIn("IRS-TV-50", str(ctx.exception))
        mgr.conn.rollback.assert_called_once()
        mgr.conn.commit.assert_not_called()

    def test_order_desk_ui_blocks_adding_when_phys_positive_but_avail_zero(self):
        dm = MagicMock()
        dm.manufacturers.get_all_manufacturers.return_value = []
        dm.families.get_all_families.return_value = []
        dm.colors.get_all_colors.return_value = []
        dm.clients.get_all_clients.return_value = []
        dm.serials.get_catalog_with_theoretical_stock.return_value = []
        dm.products.get_linked_bundle_for_product.return_value = None

        desk = OrderDeskWidget(dm)
        try:
            ok, msg = desk._add_entries_to_session_cart(
                desk._active_session_id,
                [
                    {
                        "prod": {
                            "Product_ID": 11,
                            "Product_Name": "تلفاز Iris Smart 50",
                            "Physical_Qty": 2,
                            "Available_Theoretical_Qty": 0,
                            "Unit_Price_TTC": 65450.0,
                        },
                        "qty": 1,
                        "is_companion": False,
                    }
                ],
                price_tier="Prix_1",
                show_dialogs=False,
            )
            self.assertFalse(ok)
            self.assertTrue(bool(msg))
            self.assertEqual(len(desk._sessions[desk._active_session_id]["cart"]), 0)
        finally:
            desk.deleteLater()


if __name__ == "__main__":
    unittest.main()
