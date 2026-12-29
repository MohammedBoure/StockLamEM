from decimal import Decimal
import re
import tempfile
import unittest
import zipfile

from ._fakes import (
    ErrorDb,
    FakeConnection,
    FakeCursor,
    FakeDb,
    FakeStockMovementLog,
    HAS_EXCEL_LIB,
    make_manager,
)


class InventoryCountManagerExportErrorTests(unittest.TestCase):
    def test_apply_session_success_updates_batch_logs_movement_and_commits(self):
        line = {
            "Line_ID": 10,
            "Batch_ID": 34,
            "Internal_Barcode": "ABC-123",
            "Program_Qty_Snapshot": Decimal("5"),
            "Counted_Qty": Decimal("3"),
            "Difference_Qty": Decimal("-2"),
        }
        batch = {
            "Batch_ID": 34,
            "Product_ID": 2,
            "Internal_Barcode": "ABC-123",
            "Quantity_Current": Decimal("5"),
            "Status": "Available",
            "Stock_Unit": "Box",
        }
        cursor = FakeCursor(
            [
                {"Session_ID": 99, "Status": "Counting"},
                {"Total_Lines": 1},
                {"Unknown_Lines": 0},
                {"Unknown_Scans": 0},
                batch,
            ],
            fetchall_rows=[[line]],
        )
        connection = FakeConnection(cursor)
        stock_log = FakeStockMovementLog()
        manager = make_manager(FakeDb(connection), stock_log)

        result = manager.apply_session(session_id=99, user_id=7, allow_unknown=True)

        self.assertTrue(result["success"])
        self.assertEqual(result["applied_count"], 1)
        self.assertEqual(result["conflicts"], [])
        self.assertTrue(connection.committed)
        self.assertFalse(connection.rolled_back)
        self.assertEqual(len(stock_log.calls), 1)
        movement = stock_log.calls[0]
        self.assertEqual(movement["product_id"], 2)
        self.assertEqual(movement["movement_type"], "Adjustment")
        self.assertEqual(movement["qty_change"], Decimal("-2"))
        self.assertEqual(movement["unit_used"], "Box")
        self.assertEqual(movement["batch_id"], 34)
        self.assertIs(movement["external_cursor"], cursor)
        executed_sql = "\n".join(query for query, _ in cursor.executed)
        self.assertIn("UPDATE Inventory_Batches", executed_sql)
        self.assertIn("UPDATE Inventory_Count_Sessions", executed_sql)

    def test_export_session_to_excel_rejects_empty_path_and_missing_engine(self):
        manager = make_manager()

        self.assertFalse(manager.export_session_to_excel(99, "")["success"])

        manager._excel_writer_engine = lambda: None
        result = manager.export_session_to_excel(99, "file.xlsx")
        self.assertFalse(result["success"])
        self.assertIn("Excel export requires", result["message"])

    @unittest.skipUnless(HAS_EXCEL_LIB, "Excel library is not installed")
    def test_export_session_to_excel_rejects_missing_session(self):
        cursor = FakeCursor([None])
        manager = make_manager(FakeDb(FakeConnection(cursor)))

        result = manager.export_session_to_excel(99, "file.xlsx")

        self.assertFalse(result["success"])
        self.assertEqual(result["message"], "Inventory count session not found.")

    @unittest.skipUnless(HAS_EXCEL_LIB, "Excel library is not installed")
    def test_export_session_to_excel_writes_summary_lines_and_scans(self):
        cursor = FakeCursor(
            [
                {
                    "Session_ID": 99,
                    "Session_Name": "Session export",
                    "Status": "Applied",
                    "Started_At": "2026-06-07",
                    "Applied_At": "2026-06-07",
                }
            ],
            fetchall_rows=[
                [
                    {
                        "Scanned_Barcode": "ABC-123",
                        "Qty": Decimal("2"),
                        "Scan_Status": "MATCHED",
                        "Scanned_At": "10:00",
                        "Scanned_By": 7,
                    }
                ]
            ],
        )
        manager = make_manager(FakeDb(FakeConnection(cursor)))
        manager.get_session_lines = lambda session_id: [
            {
                "Product_Name": "Glucose",
                "Internal_Barcode": "ABC-123",
                "Lot_Number": "LOT-A",
                "Expiry_Date": "2027-01-01",
                "Location_Name": "Stock",
                "Program_Qty_Snapshot": Decimal("10"),
                "Counted_Qty": Decimal("8"),
                "Difference_Qty": Decimal("-2"),
                "Line_Status": "SHORT",
                "Comment": "missing",
            }
        ]
        manager.get_session_summary = lambda session_id: {
            "OK": 1,
            "SHORT": 1,
            "EXCESS": 0,
            "NOT_COUNTED": 0,
            "UNKNOWN": 0,
            "Estimated_Variance_Value": Decimal("12.50"),
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = f"{temp_dir}\\inventaire.xlsx"
            result = manager.export_session_to_excel(99, output_path)

        self.assertTrue(result["success"])
        self.assertIn("Exported inventory count", result["message"])

    def test_scan_barcode_rejects_negative_quantity_without_db(self):
        manager = make_manager()

        result = manager.scan_barcode(session_id=1, barcode="ABC-123", qty=-1)

        self.assertFalse(result["success"])
        self.assertEqual(result["status"], "INVALID")

    def test_scan_barcode_returns_error_on_database_exception(self):
        manager = make_manager(ErrorDb())

        result = manager.scan_barcode(session_id=99, barcode="ABC-123", qty=1)

        self.assertFalse(result["success"])
        self.assertEqual(result["status"], "ERROR")
        self.assertIn("database boom", result["message"])

    def test_set_counted_quantity_returns_false_on_database_exception(self):
        manager = make_manager(ErrorDb())

        self.assertFalse(manager.set_counted_quantity(line_id=10, counted_qty=5))

    def test_get_sessions_without_status_uses_only_limit_param(self):
        rows = [{"Session_ID": 1}, {"Session_ID": 2}]
        cursor = FakeCursor(fetchall_rows=[rows])
        manager = make_manager(FakeDb(FakeConnection(cursor)))

        result = manager.get_sessions(status=None, limit=2)

        self.assertEqual(result, rows)
        query, params = cursor.executed[0]
        self.assertNotIn("WHERE s.Status", query)
        self.assertEqual(params, (2,))

    def test_get_sessions_returns_empty_list_on_database_exception(self):
        manager = make_manager(ErrorDb())

        self.assertEqual(manager.get_sessions(), [])

    def test_get_session_lines_without_filters_uses_session_only(self):
        rows = [{"Line_ID": 1}]
        cursor = FakeCursor(fetchall_rows=[rows])
        manager = make_manager(FakeDb(FakeConnection(cursor)))

        result = manager.get_session_lines(session_id=99)

        self.assertEqual(result, rows)
        query, params = cursor.executed[0]
        self.assertNotIn("l.Line_Status = %s", query)
        self.assertNotIn("LIKE %s", query)
        self.assertEqual(params, (99,))

    def test_get_session_lines_returns_empty_list_on_database_exception(self):
        manager = make_manager(ErrorDb())

        self.assertEqual(manager.get_session_lines(session_id=99), [])

    def test_get_session_summary_returns_default_on_database_exception(self):
        manager = make_manager(ErrorDb())

        summary = manager.get_session_summary(session_id=99)

        self.assertEqual(summary["OK"], 0)
        self.assertEqual(summary["SHORT"], 0)
        self.assertEqual(summary["EXCESS"], 0)
        self.assertEqual(summary["NOT_COUNTED"], 0)
        self.assertEqual(summary["UNKNOWN"], 0)
        self.assertEqual(summary["Estimated_Variance_Value"], Decimal("0"))

    def test_mark_review_returns_false_on_database_exception(self):
        manager = make_manager(ErrorDb())

        self.assertFalse(manager.mark_review(session_id=99))

    def test_cancel_session_returns_failure_on_database_exception(self):
        manager = make_manager(ErrorDb())

        result = manager.cancel_session(session_id=99)

        self.assertFalse(result["success"])
        self.assertIn("database boom", result["message"])

    def test_apply_session_preserves_quarantined_and_expired_status_when_counted_zero(self):
        lines = [
            {
                "Line_ID": 20,
                "Batch_ID": 44,
                "Program_Qty_Snapshot": Decimal("5"),
                "Counted_Qty": Decimal("0"),
                "Difference_Qty": Decimal("-5"),
            },
            {
                "Line_ID": 21,
                "Batch_ID": 45,
                "Program_Qty_Snapshot": Decimal("3"),
                "Counted_Qty": Decimal("0"),
                "Difference_Qty": Decimal("-3"),
            },
        ]
        batches = [
            {
                "Batch_ID": 44,
                "Product_ID": 7,
                "Internal_Barcode": "Q",
                "Quantity_Current": Decimal("5"),
                "Status": "Quarantined",
                "Stock_Unit": "Unit",
            },
            {
                "Batch_ID": 45,
                "Product_ID": 8,
                "Internal_Barcode": "E",
                "Quantity_Current": Decimal("3"),
                "Status": "Expired",
                "Stock_Unit": "Unit",
            },
        ]
        cursor = FakeCursor(
            [
                {"Session_ID": 99, "Status": "Counting"},
                {"Total_Lines": 2},
                {"Unknown_Lines": 0},
                {"Unknown_Scans": 0},
                *batches,
            ],
            fetchall_rows=[lines],
        )
        connection = FakeConnection(cursor)
        manager = make_manager(FakeDb(connection), FakeStockMovementLog())

        result = manager.apply_session(session_id=99, user_id=7, allow_unknown=True)

        self.assertTrue(result["success"])
        update_params = [
            params for query, params in cursor.executed
            if "UPDATE Inventory_Batches" in query
        ]
        self.assertEqual(update_params[0], (Decimal("0"), "Quarantined", 44))
        self.assertEqual(update_params[1], (Decimal("0"), "Expired", 45))

    @unittest.skipUnless(HAS_EXCEL_LIB, "Excel library is not installed")
    def test_export_session_to_excel_writes_file_when_lines_and_scans_are_empty(self):
        cursor = FakeCursor(
            [
                {
                    "Session_ID": 99,
                    "Session_Name": "Empty export",
                    "Status": "Review",
                    "Started_At": "2026-06-07",
                    "Applied_At": None,
                }
            ],
            fetchall_rows=[[]],
        )
        manager = make_manager(FakeDb(FakeConnection(cursor)))
        manager.get_session_lines = lambda session_id: []
        manager.get_session_summary = lambda session_id: {
            "OK": 0,
            "SHORT": 0,
            "EXCESS": 0,
            "NOT_COUNTED": 0,
            "UNKNOWN": 0,
            "Estimated_Variance_Value": Decimal("0"),
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = f"{temp_dir}\\inventaire_empty.xlsx"
            result = manager.export_session_to_excel(99, output_path)
            self.assertTrue(zipfile.is_zipfile(output_path))

        self.assertTrue(result["success"])

    def test_fetch_count_line_by_barcode_queries_and_parameters(self):
        expected_line = {
            "Line_ID": 10,
            "Session_ID": 99,
            "Product_Name": "Product A",
            "Internal_Barcode": "INT-001",
            "External_Barcode": "EXT-001",
            "Counted_Qty": Decimal("5"),
            "Program_Qty_Snapshot": Decimal("5"),
        }
        cursor = FakeCursor(
            fetchone_rows=[
                expected_line,
            ]
        )
        manager = make_manager(FakeDb(FakeConnection(cursor)))
        result = manager.get_session_line_by_barcode(session_id=99, barcode="EXT-001")
        self.assertEqual(result, expected_line)

        # Verify query used b.External_Barcode and had 9 parameters
        query, params = cursor.executed[0]
        self.assertIn("b.External_Barcode", query)
        self.assertNotIn("l.External_Barcode", query)
        self.assertEqual(len(params), 9)
        self.assertEqual(len(re.findall(r"%s", query)), 9)

    def test_get_session_lines_search_uses_batch_external_barcode(self):
        cursor = FakeCursor(
            fetchall_rows=[
                [
                    {
                        "Line_ID": 1,
                        "Product_Name": "Test Product",
                        "External_Barcode": "EXT-123",
                    }
                ]
            ]
        )
        manager = make_manager(FakeDb(FakeConnection(cursor)))
        lines = manager.get_session_lines(session_id=99, search="EXT-123")
        self.assertEqual(len(lines), 1)

        query, params = cursor.executed[0]
        self.assertIn("b.External_Barcode", query)
        self.assertNotIn("l.External_Barcode", query)
        self.assertEqual(len(params), 11)  # 1 session_id + 10 search params
        self.assertEqual(len(re.findall(r"%s", query)), 11)
