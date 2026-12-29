from decimal import Decimal
import unittest

from ._fakes import (
    FakeConnection,
    FakeCursor,
    FakeDb,
    InventoryCountManager,
    make_manager,
    mysql,
)


class InventoryCountManagerSessionsScanTests(unittest.TestCase):
    def test_line_status_ok_and_zero_difference(self):
        self.assertEqual(InventoryCountManager._line_status(10, 10), "OK")
        self.assertEqual(InventoryCountManager._difference(10, 10), Decimal("0"))

    def test_line_status_short_and_negative_difference(self):
        self.assertEqual(InventoryCountManager._line_status(10, 7), "SHORT")
        self.assertEqual(InventoryCountManager._difference(10, 7), Decimal("-3"))

    def test_line_status_excess_and_positive_difference(self):
        self.assertEqual(InventoryCountManager._line_status(10, 12), "EXCESS")
        self.assertEqual(InventoryCountManager._difference(10, 12), Decimal("2"))

    def test_normalize_barcode_trims_spaces(self):
        self.assertEqual(InventoryCountManager._normalize_barcode("  ABC-123  "), "ABC-123")

    def test_can_apply_status_rejects_applied(self):
        self.assertFalse(InventoryCountManager._can_apply_status("Applied"))
        self.assertFalse(InventoryCountManager._can_apply_status("Cancelled"))
        self.assertTrue(InventoryCountManager._can_apply_status("Counting"))
        self.assertTrue(InventoryCountManager._can_apply_status("Review"))

    def test_decimal_helpers_handle_invalid_values_and_round_quantities(self):
        self.assertEqual(InventoryCountManager._to_decimal(None), Decimal("0"))
        self.assertEqual(InventoryCountManager._to_decimal("bad", default="4"), Decimal("4"))
        self.assertEqual(InventoryCountManager._quantity_to_int(Decimal("2.5")), 3)
        self.assertEqual(InventoryCountManager._quantity_to_int(Decimal("2.4")), 2)

    def test_refresh_line_status_updates_existing_line(self):
        cursor = FakeCursor(
            [
                {
                    "Line_ID": 9,
                    "Program_Qty_Snapshot": Decimal("8"),
                    "Counted_Qty": Decimal("10"),
                }
            ]
        )
        manager = make_manager()

        line = manager._refresh_line_status(cursor, 9)

        self.assertEqual(line["Difference_Qty"], Decimal("2"))
        self.assertEqual(line["Line_Status"], "EXCESS")
        update_query, params = cursor.executed[-1]
        self.assertIn("UPDATE Inventory_Count_Lines", update_query)
        self.assertEqual(params, (Decimal("2"), "EXCESS", 9))

    def test_refresh_line_status_returns_none_when_line_missing(self):
        cursor = FakeCursor([None])
        manager = make_manager()

        self.assertIsNone(manager._refresh_line_status(cursor, 404))
        self.assertEqual(len(cursor.executed), 1)

    def test_create_session_rejects_invalid_scope_without_db(self):
        manager = make_manager()

        self.assertIsNone(manager.create_session("Bad scope", scope_type="WRONG"))

    def test_create_session_inserts_snapshot_and_marks_counting(self):
        insert_cursor = FakeCursor(lastrowid=88)
        update_cursor = FakeCursor()
        insert_connection = FakeConnection(insert_cursor)
        db = FakeDb([insert_connection, FakeConnection(update_cursor)])
        manager = make_manager(db)
        snapshots = []
        manager.build_snapshot = lambda session_id: snapshots.append(session_id) or True

        session_id = manager.create_session(
            "Session test",
            scope_type="location",
            scope_id=5,
            created_by=7,
            notes="note",
        )

        self.assertEqual(session_id, 88)
        self.assertEqual(snapshots, [88])
        self.assertTrue(insert_connection.committed)
        self.assertIn("INSERT INTO Inventory_Count_Sessions", insert_cursor.executed[0][0])
        self.assertEqual(insert_cursor.executed[0][1], ("Session test", "LOCATION", 5, 7, "note"))
        self.assertIn("UPDATE Inventory_Count_Sessions", update_cursor.executed[0][0])
        self.assertEqual(update_cursor.executed[0][1], (88,))

    def test_create_session_returns_none_when_snapshot_fails(self):
        cursor = FakeCursor(lastrowid=88)
        manager = make_manager(FakeDb(FakeConnection(cursor)))
        manager.build_snapshot = lambda session_id: False

        self.assertIsNone(manager.create_session("Session test"))

    def test_build_snapshot_returns_false_when_session_missing(self):
        cursor = FakeCursor([None])
        manager = make_manager(FakeDb(FakeConnection(cursor)))

        self.assertFalse(manager.build_snapshot(session_id=404))
        self.assertEqual(len(cursor.executed), 1)

    def test_build_snapshot_adds_scope_filters_and_params(self):
        cases = [
            ("LOCATION", 11, "b.Location_ID = %s"),
            ("FAMILY", 22, "p.Family_ID = %s"),
            ("PRODUCT", 33, "b.Product_ID = %s"),
        ]

        for scope_type, scope_id, expected_clause in cases:
            with self.subTest(scope_type=scope_type):
                cursor = FakeCursor(
                    [
                        {
                            "Session_ID": 99,
                            "Scope_Type": scope_type,
                            "Scope_ID": scope_id,
                        }
                    ]
                )
                manager = make_manager(FakeDb(FakeConnection(cursor)))

                self.assertTrue(manager.build_snapshot(session_id=99))

                insert_query, params = cursor.executed[-1]
                self.assertIn(expected_clause, insert_query)
                self.assertIn("b.Quantity_Current > 0", insert_query)
                self.assertEqual(params, (99, scope_id))

    def test_build_snapshot_returns_false_on_mysql_error(self):
        cursor = FakeCursor(
            [
                {
                    "Session_ID": 99,
                    "Scope_Type": "ALL",
                    "Scope_ID": None,
                }
            ],
            execute_errors=[None, mysql.connector.Error("delete failed")],
        )
        manager = make_manager(FakeDb(FakeConnection(cursor)))

        self.assertFalse(manager.build_snapshot(session_id=99))

    def test_scan_barcode_rejects_non_positive_qty_without_db(self):
        manager = make_manager()

        result = manager.scan_barcode(session_id=1, barcode="ABC-123", qty=0)

        self.assertFalse(result["success"])
        self.assertEqual(result["status"], "INVALID")
        self.assertEqual(result["message"], "Quantity must be positive.")

    def test_scan_barcode_rejects_empty_barcode_without_db(self):
        manager = make_manager()

        result = manager.scan_barcode(session_id=1, barcode="   ", qty=1)

        self.assertFalse(result["success"])
        self.assertEqual(result["status"], "INVALID")
        self.assertEqual(result["message"], "Barcode is empty.")

    def test_scan_barcode_allows_zero_when_replacing_counted_quantity(self):
        cursor = FakeCursor(
            [
                {"Session_ID": 99, "Status": "Counting"},
                {
                    "Line_ID": 12,
                    "Session_ID": 99,
                    "Batch_ID": 34,
                    "Internal_Barcode": "ABC-123",
                    "Program_Qty_Snapshot": Decimal("10"),
                    "Counted_Qty": Decimal("4"),
                },
            ]
        )
        manager = make_manager(FakeDb(FakeConnection(cursor)))

        result = manager.scan_barcode(session_id=99, barcode="ABC-123", qty=0, replace_counted=True)

        self.assertTrue(result["success"])
        self.assertEqual(result["line"]["Counted_Qty"], Decimal("0"))
        self.assertEqual(result["line"]["Difference_Qty"], Decimal("-10"))
        self.assertEqual(result["line"]["Line_Status"], "SHORT")

    def test_scan_barcode_returns_not_found_for_missing_session(self):
        cursor = FakeCursor([None])
        manager = make_manager(FakeDb(FakeConnection(cursor)))

        result = manager.scan_barcode(session_id=99, barcode="ABC-123", qty=1)

        self.assertFalse(result["success"])
        self.assertEqual(result["status"], "NOT_FOUND")

    def test_scan_barcode_replace_counted_uses_physical_quantity(self):
        cursor = FakeCursor(
            [
                {"Session_ID": 99, "Status": "Counting"},
                {
                    "Line_ID": 12,
                    "Session_ID": 99,
                    "Batch_ID": 34,
                    "Internal_Barcode": "ABC-123",
                    "Program_Qty_Snapshot": Decimal("10"),
                    "Counted_Qty": Decimal("4"),
                },
            ]
        )
        manager = make_manager(FakeDb(FakeConnection(cursor)))

        result = manager.scan_barcode(
            session_id=99,
            barcode="ABC-123",
            qty=7,
            user_id=5,
            replace_counted=True,
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "MATCHED")
        self.assertEqual(result["line"]["Counted_Qty"], Decimal("7"))
        self.assertEqual(result["line"]["Difference_Qty"], Decimal("-3"))
        self.assertEqual(result["line"]["Line_Status"], "SHORT")
        match_query = cursor.executed[1][0]
        self.assertTrue("p.Barcode = %s" in match_query or "p.Barcode" in match_query or "FIND_IN_SET" in match_query)
        self.assertIn("p.Manuf_Cat_No = %s", match_query)
        self.assertIn("ORDER BY", match_query)

    def test_scan_barcode_increment_mode_adds_to_existing_count(self):
        cursor = FakeCursor(
            [
                {"Session_ID": 99, "Status": "Counting"},
                {
                    "Line_ID": 12,
                    "Session_ID": 99,
                    "Batch_ID": 34,
                    "Internal_Barcode": "ABC-123",
                    "Program_Qty_Snapshot": Decimal("10"),
                    "Counted_Qty": Decimal("4"),
                },
            ]
        )
        manager = make_manager(FakeDb(FakeConnection(cursor)))

        result = manager.scan_barcode(session_id=99, barcode="ABC-123", qty=2, user_id=5)

        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "MATCHED")
        self.assertEqual(result["line"]["Counted_Qty"], Decimal("6"))
        self.assertEqual(result["line"]["Difference_Qty"], Decimal("-4"))
        self.assertEqual(result["line"]["Line_Status"], "SHORT")

    def test_scan_barcode_unknown_creates_unknown_line_and_scan(self):
        cursor = FakeCursor(
            [
                {"Session_ID": 99, "Status": "Counting"},
                None,
            ],
            lastrowid=77,
        )
        manager = make_manager(FakeDb(FakeConnection(cursor)))

        result = manager.scan_barcode(session_id=99, barcode=" UNKNOWN-1 ", qty=3, user_id=5)

        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertEqual(result["line"]["Line_ID"], 77)
        self.assertEqual(result["line"]["Counted_Qty"], Decimal("3"))
        self.assertEqual(result["line"]["Difference_Qty"], Decimal("3"))
        self.assertEqual(result["line"]["Line_Status"], "UNKNOWN")
        executed_sql = "\n".join(query for query, _ in cursor.executed)
        self.assertIn("INSERT INTO Inventory_Count_Lines", executed_sql)
        self.assertIn("INSERT INTO Inventory_Count_Scans", executed_sql)
        self.assertIn("'UNKNOWN'", executed_sql)

    def test_scan_barcode_rejects_closed_session(self):
        cursor = FakeCursor([{"Session_ID": 99, "Status": "Applied"}])
        manager = make_manager(FakeDb(FakeConnection(cursor)))

        result = manager.scan_barcode(session_id=99, barcode="ABC-123", qty=1)

        self.assertFalse(result["success"])
        self.assertEqual(result["status"], "CLOSED")
        executed_sql = "\n".join(query for query, _ in cursor.executed)
        self.assertNotIn("UPDATE Inventory_Count_Lines", executed_sql)
        self.assertNotIn("INSERT INTO Inventory_Count_Scans", executed_sql)

    def test_get_session_line_by_barcode_uses_exact_priority_lookup(self):
        cursor = FakeCursor(
            [
                {
                    "Line_ID": 12,
                    "Session_ID": 99,
                    "Internal_Barcode": "ABC-123",
                    "Product_Name": "Produit test",
                },
            ]
        )
        manager = make_manager(FakeDb(FakeConnection(cursor)))

        result = manager.get_session_line_by_barcode(session_id=99, barcode=" ABC-123 ")

        self.assertEqual(result["Line_ID"], 12)
        query, params = cursor.executed[0]
        self.assertIn("l.Internal_Barcode = %s", query)
        self.assertTrue("p.Barcode = %s" in query or "p.Barcode" in query or "FIND_IN_SET" in query)
        self.assertIn("p.Manuf_Cat_No = %s", query)
        self.assertEqual(params[0], 99)
        self.assertTrue(all(p == "ABC-123" for p in params[1:]))

    def test_get_session_line_by_barcode_returns_none_for_empty_barcode(self):
        manager = make_manager()

        self.assertIsNone(manager.get_session_line_by_barcode(session_id=99, barcode=" "))

    def test_set_counted_quantity_rejects_negative_quantity(self):
        manager = make_manager()

        self.assertFalse(manager.set_counted_quantity(line_id=1, counted_qty=-1))

    def test_set_counted_quantity_returns_false_when_line_missing(self):
        cursor = FakeCursor([None])
        manager = make_manager(FakeDb(FakeConnection(cursor)))

        self.assertFalse(manager.set_counted_quantity(line_id=404, counted_qty=2))
