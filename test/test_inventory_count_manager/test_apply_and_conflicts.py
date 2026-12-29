from decimal import Decimal
import unittest

from ._fakes import (
    FakeConnection,
    FakeCursor,
    FakeDb,
    FakeStockMovementLog,
    make_manager,
)


class InventoryCountManagerApplyConflictTests(unittest.TestCase):
    def test_set_counted_quantity_updates_regular_line_status(self):
        cursor = FakeCursor(
            [
                {
                    "Line_ID": 10,
                    "Program_Qty_Snapshot": Decimal("10"),
                    "Counted_Qty": Decimal("0"),
                    "Line_Status": "NOT_COUNTED",
                }
            ]
        )
        manager = make_manager(FakeDb(FakeConnection(cursor)))

        result = manager.set_counted_quantity(line_id=10, counted_qty=12)

        self.assertTrue(result["success"])
        self.assertEqual(result["line"]["Counted_Qty"], Decimal("12"))
        self.assertEqual(result["line"]["Difference_Qty"], Decimal("2"))
        self.assertEqual(result["line"]["Line_Status"], "EXCESS")
        self.assertEqual(cursor.executed[-1][1], (Decimal("12"), Decimal("2"), "EXCESS", 10))

    def test_set_counted_quantity_keeps_unknown_status(self):
        cursor = FakeCursor(
            [
                {
                    "Line_ID": 10,
                    "Program_Qty_Snapshot": Decimal("0"),
                    "Counted_Qty": Decimal("0"),
                    "Line_Status": "UNKNOWN",
                }
            ]
        )
        manager = make_manager(FakeDb(FakeConnection(cursor)))

        result = manager.set_counted_quantity(line_id=10, counted_qty=3)

        self.assertTrue(result["success"])
        self.assertEqual(result["line"]["Difference_Qty"], Decimal("3"))
        self.assertEqual(result["line"]["Line_Status"], "UNKNOWN")

    def test_build_snapshot_uses_signed_difference_expression(self):
        cursor = FakeCursor(
            [
                {
                    "Session_ID": 99,
                    "Scope_Type": "ALL",
                    "Scope_ID": None,
                }
            ]
        )
        manager = make_manager(FakeDb(FakeConnection(cursor)))

        self.assertTrue(manager.build_snapshot(session_id=99))

        insert_query = cursor.executed[-1][0]
        self.assertIn("-CAST(b.Quantity_Current AS DECIMAL(15, 2))", insert_query)
        self.assertNotIn("0 - b.Quantity_Current", insert_query)

    def test_get_sessions_applies_status_and_limit(self):
        cursor = FakeCursor(fetchall_rows=[[{"Session_ID": 1, "Status": "Review"}]])
        manager = make_manager(FakeDb(FakeConnection(cursor)))

        sessions = manager.get_sessions(status="Review", limit="5")

        self.assertEqual(sessions, [{"Session_ID": 1, "Status": "Review"}])
        query, params = cursor.executed[0]
        self.assertIn("WHERE s.Status = %s", query)
        self.assertEqual(params, ("Review", 5))

    def test_get_sessions_sanitizes_invalid_limit(self):
        cursor = FakeCursor(fetchall_rows=[[]])
        manager = make_manager(FakeDb(FakeConnection(cursor)))

        manager.get_sessions(limit="not-a-number")

        self.assertEqual(cursor.executed[0][1], (100,))

    def test_get_session_lines_adds_status_and_search_filters(self):
        cursor = FakeCursor(fetchall_rows=[[{"Line_ID": 1}]])
        manager = make_manager(FakeDb(FakeConnection(cursor)))

        lines = manager.get_session_lines(session_id=99, status="SHORT", search="abc")

        self.assertEqual(lines, [{"Line_ID": 1}])
        query, params = cursor.executed[0]
        self.assertIn("l.Line_Status = %s", query)
        self.assertIn("p.Product_Name LIKE %s", query)
        self.assertEqual(params[0:2], (99, "SHORT"))
        self.assertTrue(all(p == "%abc%" for p in params[2:]))

    def test_get_session_summary_counts_statuses_and_variance_value(self):
        cursor = FakeCursor(
            fetchone_rows=[{"Variance_Value": Decimal("42.75")}],
            fetchall_rows=[
                [
                    {"Line_Status": "OK", "Count_Value": 2},
                    {"Line_Status": "SHORT", "Count_Value": 1},
                    {"Line_Status": "IGNORED", "Count_Value": 3},
                ]
            ],
        )
        manager = make_manager(FakeDb(FakeConnection(cursor)))

        summary = manager.get_session_summary(session_id=99)

        self.assertEqual(summary["OK"], 2)
        self.assertEqual(summary["SHORT"], 1)
        self.assertEqual(summary["Total_Lines"], 6)
        self.assertEqual(summary["Estimated_Variance_Value"], Decimal("42.75"))

    def test_mark_review_uses_rowcount(self):
        success_cursor = FakeCursor(rowcount=1)
        fail_cursor = FakeCursor(rowcount=0)

        self.assertTrue(make_manager(FakeDb(FakeConnection(success_cursor))).mark_review(99))
        self.assertFalse(make_manager(FakeDb(FakeConnection(fail_cursor))).mark_review(99))

    def test_cancel_session_handles_not_found_applied_cancelled_and_success(self):
        cases = [
            (None, False, "Session not found."),
            ({"Session_ID": 1, "Status": "Applied"}, False, "Applied sessions cannot be cancelled."),
            ({"Session_ID": 1, "Status": "Cancelled"}, True, "Session is already cancelled."),
            ({"Session_ID": 1, "Status": "Counting"}, True, "Session cancelled."),
        ]

        for session, expected_success, expected_message in cases:
            with self.subTest(session=session):
                cursor = FakeCursor([session])
                manager = make_manager(FakeDb(FakeConnection(cursor)))

                result = manager.cancel_session(1, user_id=7)

                self.assertEqual(result["success"], expected_success)
                self.assertEqual(result["message"], expected_message)
                if session and session.get("Status") == "Counting":
                    self.assertIn("UPDATE Inventory_Count_Sessions", cursor.executed[-1][0])

    def test_apply_session_rejects_applied_status_without_modification(self):
        cursor = FakeCursor(
            [
                {
                    "Session_ID": 99,
                    "Status": "Applied",
                }
            ]
        )
        connection = FakeConnection(cursor)
        manager = make_manager(FakeDb(connection))

        result = manager.apply_session(session_id=99, user_id=7)

        self.assertFalse(result["success"])
        self.assertEqual(result["applied_count"], 0)
        self.assertEqual(result["conflicts"], [])
        self.assertEqual(result["message"], "Session is already applied.")
        self.assertTrue(connection.started)
        self.assertTrue(connection.rolled_back)
        self.assertFalse(connection.committed)
        self.assertTrue(cursor.closed)
        self.assertTrue(connection.closed)

    def test_apply_session_rejects_missing_cancelled_invalid_and_empty_sessions(self):
        cases = [
            ([None], "Session not found."),
            ([{"Session_ID": 99, "Status": "Cancelled"}], "Cancelled sessions cannot be applied."),
            ([{"Session_ID": 99, "Status": "Draft"}], "Only Counting or Review sessions can be applied."),
            ([{"Session_ID": 99, "Status": "Counting"}, {"Total_Lines": 0}], "Session has no count lines to apply."),
        ]

        for fetchone_rows, expected_message in cases:
            with self.subTest(expected_message=expected_message):
                cursor = FakeCursor(fetchone_rows)
                connection = FakeConnection(cursor)
                manager = make_manager(FakeDb(connection))

                result = manager.apply_session(session_id=99, user_id=7)

                self.assertFalse(result["success"])
                self.assertEqual(result["message"], expected_message)
                self.assertTrue(connection.rolled_back)
                self.assertFalse(connection.committed)

    def test_apply_session_rejects_unknown_lines_without_override(self):
        cursor = FakeCursor(
            [
                {"Session_ID": 99, "Status": "Counting"},
                {"Total_Lines": 2},
                {"Unknown_Lines": 1},
                {"Unknown_Scans": 0},
            ]
        )
        connection = FakeConnection(cursor)
        stock_log = FakeStockMovementLog()
        manager = make_manager(FakeDb(connection), stock_log)

        result = manager.apply_session(session_id=99, user_id=7, allow_unknown=False)

        self.assertFalse(result["success"])
        self.assertIn("Unknown scanned barcodes", result["message"])
        self.assertEqual(stock_log.calls, [])
        self.assertTrue(connection.rolled_back)
        self.assertFalse(connection.committed)

    def test_apply_session_rejects_unknown_scans_without_override(self):
        cursor = FakeCursor(
            [
                {"Session_ID": 99, "Status": "Review"},
                {"Total_Lines": 2},
                {"Unknown_Lines": 0},
                {"Unknown_Scans": 1},
            ]
        )
        connection = FakeConnection(cursor)
        manager = make_manager(FakeDb(connection), FakeStockMovementLog())

        result = manager.apply_session(session_id=99, user_id=7, allow_unknown=False)

        self.assertFalse(result["success"])
        self.assertIn("scans: 1", result["message"])
        self.assertTrue(connection.rolled_back)

    def test_apply_session_missing_batch_is_conflict(self):
        line = {
            "Line_ID": 10,
            "Batch_ID": 34,
            "Internal_Barcode": "ABC-123",
            "Program_Qty_Snapshot": Decimal("5"),
            "Counted_Qty": Decimal("3"),
            "Difference_Qty": Decimal("-2"),
        }
        cursor = FakeCursor(
            [
                {"Session_ID": 99, "Status": "Counting"},
                {"Total_Lines": 1},
                {"Unknown_Lines": 0},
                {"Unknown_Scans": 0},
                None,
            ],
            fetchall_rows=[[line]],
        )
        connection = FakeConnection(cursor)
        stock_log = FakeStockMovementLog()
        manager = make_manager(FakeDb(connection), stock_log)

        result = manager.apply_session(session_id=99, user_id=7, allow_unknown=True)

        self.assertFalse(result["success"])
        self.assertEqual(result["conflicts"][0]["reason"], "Batch not found.")
        self.assertEqual(stock_log.calls, [])
        self.assertTrue(connection.rolled_back)

    def test_apply_session_detects_snapshot_conflict_and_rolls_back(self):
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
            "Quantity_Current": Decimal("6"),
            "Status": "Available",
            "Stock_Unit": "Unit",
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

        self.assertFalse(result["success"])
        self.assertEqual(len(result["conflicts"]), 1)
        self.assertEqual(result["conflicts"][0]["Batch_ID"], 34)
        self.assertEqual(result["conflicts"][0]["snapshot_qty"], Decimal("5"))
        self.assertEqual(result["conflicts"][0]["current_qty"], Decimal("6"))
        self.assertEqual(stock_log.calls, [])
        self.assertTrue(connection.rolled_back)
        self.assertFalse(connection.committed)

    def test_apply_session_resolves_conflict_with_force_counted(self):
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
            "Quantity_Current": Decimal("6"),
            "Status": "Available",
            "Stock_Unit": "Unit",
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

        result = manager.apply_session(
            session_id=99,
            user_id=7,
            allow_unknown=True,
            conflict_resolutions={34: "force_counted"},
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["applied_count"], 1)
        self.assertEqual(result["conflicts"], [])
        self.assertEqual(len(stock_log.calls), 1)
        self.assertEqual(stock_log.calls[0]["qty_change"], Decimal("-3"))
        self.assertTrue(connection.committed)

    def test_apply_session_resolves_conflict_with_apply_delta(self):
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
            "Quantity_Current": Decimal("6"),
            "Status": "Available",
            "Stock_Unit": "Unit",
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

        result = manager.apply_session(
            session_id=99,
            user_id=7,
            allow_unknown=True,
            conflict_resolutions={34: "apply_delta"},
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["applied_count"], 1)
        self.assertEqual(result["conflicts"], [])
        self.assertEqual(len(stock_log.calls), 1)
        # Live is 6, delta is (3 - 5) = -2, target is 4 -> adjustment is 4 - 6 = -2
        self.assertEqual(stock_log.calls[0]["qty_change"], Decimal("-2"))
        self.assertTrue(connection.committed)

    def test_apply_session_resolves_conflict_with_skip(self):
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
            "Quantity_Current": Decimal("6"),
            "Status": "Available",
            "Stock_Unit": "Unit",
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

        result = manager.apply_session(
            session_id=99,
            user_id=7,
            allow_unknown=True,
            conflict_resolutions={34: "skip"},
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["applied_count"], 0)
        self.assertEqual(result["conflicts"], [])
        self.assertEqual(stock_log.calls, [])
        self.assertTrue(connection.committed)

    def test_apply_session_detects_conflict_when_counted_matches_snapshot_but_live_stock_changed(self):
        # Counted is 10, snapshot was 10 (Difference_Qty = 0), but live stock was modified to 8
        line = {
            "Line_ID": 10,
            "Batch_ID": 34,
            "Internal_Barcode": "ABC-123",
            "Program_Qty_Snapshot": Decimal("10"),
            "Counted_Qty": Decimal("10"),
            "Difference_Qty": Decimal("0"),
            "Line_Status": "OK",
        }
        batch = {
            "Batch_ID": 34,
            "Product_ID": 2,
            "Internal_Barcode": "ABC-123",
            "Quantity_Current": Decimal("8"),
            "Status": "Available",
            "Stock_Unit": "Unit",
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

        # Without resolution: detected as conflict
        result = manager.apply_session(session_id=99, user_id=7, allow_unknown=True)
        self.assertFalse(result["success"])
        self.assertEqual(len(result["conflicts"]), 1)
        self.assertEqual(result["conflicts"][0]["Batch_ID"], 34)
        self.assertEqual(result["conflicts"][0]["snapshot_qty"], Decimal("10"))
        self.assertEqual(result["conflicts"][0]["current_qty"], Decimal("8"))
        self.assertEqual(result["conflicts"][0]["counted_qty"], Decimal("10"))

        # With force_counted: updates batch to 10
        cursor2 = FakeCursor(
            [
                {"Session_ID": 99, "Status": "Counting"},
                {"Total_Lines": 1},
                {"Unknown_Lines": 0},
                {"Unknown_Scans": 0},
                batch,
            ],
            fetchall_rows=[[line]],
        )
        connection2 = FakeConnection(cursor2)
        stock_log2 = FakeStockMovementLog()
        manager2 = make_manager(FakeDb(connection2), stock_log2)

        result2 = manager2.apply_session(
            session_id=99,
            user_id=7,
            allow_unknown=True,
            conflict_resolutions={34: "force_counted"},
        )
        self.assertTrue(result2["success"])
        self.assertEqual(result2["applied_count"], 1)
        self.assertEqual(len(stock_log2.calls), 1)
        self.assertEqual(stock_log2.calls[0]["qty_change"], Decimal("2"))
        self.assertTrue(connection2.committed)

    def test_apply_session_zero_difference_marks_applied_without_movement(self):
        cursor = FakeCursor(
            [
                {"Session_ID": 99, "Status": "Counting"},
                {"Total_Lines": 1},
                {"Unknown_Lines": 0},
                {"Unknown_Scans": 0},
            ],
            fetchall_rows=[[]],
        )
        connection = FakeConnection(cursor)
        stock_log = FakeStockMovementLog()
        manager = make_manager(FakeDb(connection), stock_log)

        result = manager.apply_session(session_id=99, user_id=7, allow_unknown=True)

        self.assertTrue(result["success"])
        self.assertEqual(result["applied_count"], 0)
        self.assertEqual(stock_log.calls, [])
        self.assertTrue(connection.committed)
        self.assertIn("UPDATE Inventory_Count_Sessions", cursor.executed[-1][0])

    def test_apply_session_sets_depleted_available_and_preserves_special_status(self):
        lines = [
            {
                "Line_ID": 10,
                "Batch_ID": 34,
                "Program_Qty_Snapshot": Decimal("5"),
                "Counted_Qty": Decimal("0"),
                "Difference_Qty": Decimal("-5"),
            },
            {
                "Line_ID": 11,
                "Batch_ID": 35,
                "Program_Qty_Snapshot": Decimal("0"),
                "Counted_Qty": Decimal("2"),
                "Difference_Qty": Decimal("2"),
            },
            {
                "Line_ID": 12,
                "Batch_ID": 36,
                "Program_Qty_Snapshot": Decimal("4"),
                "Counted_Qty": Decimal("6"),
                "Difference_Qty": Decimal("2"),
            },
        ]
        batches = [
            {
                "Batch_ID": 34,
                "Product_ID": 2,
                "Internal_Barcode": "A",
                "Quantity_Current": Decimal("5"),
                "Status": "Available",
                "Stock_Unit": "Unit",
            },
            {
                "Batch_ID": 35,
                "Product_ID": 3,
                "Internal_Barcode": "B",
                "Quantity_Current": Decimal("0"),
                "Status": "Depleted",
                "Stock_Unit": "Unit",
            },
            {
                "Batch_ID": 36,
                "Product_ID": 4,
                "Internal_Barcode": "C",
                "Quantity_Current": Decimal("4"),
                "Status": "Quarantined",
                "Stock_Unit": "Unit",
            },
        ]
        cursor = FakeCursor(
            [
                {"Session_ID": 99, "Status": "Counting"},
                {"Total_Lines": 3},
                {"Unknown_Lines": 0},
                {"Unknown_Scans": 0},
                *batches,
            ],
            fetchall_rows=[lines],
        )
        connection = FakeConnection(cursor)
        stock_log = FakeStockMovementLog()
        manager = make_manager(FakeDb(connection), stock_log)

        result = manager.apply_session(session_id=99, user_id=7, allow_unknown=True)

        self.assertTrue(result["success"])
        self.assertEqual(result["applied_count"], 3)
        update_params = [
            params for query, params in cursor.executed
            if "UPDATE Inventory_Batches" in query
        ]
        self.assertEqual(update_params[0], (Decimal("0"), "Depleted", 34))
        self.assertEqual(update_params[1], (Decimal("2"), "Available", 35))
        self.assertEqual(update_params[2], (Decimal("6"), "Quarantined", 36))

    def test_apply_session_rolls_back_when_movement_log_fails(self):
        line = {
            "Line_ID": 10,
            "Batch_ID": 34,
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
            "Stock_Unit": None,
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
        stock_log = FakeStockMovementLog(movement_id=None)
        manager = make_manager(FakeDb(connection), stock_log)

        result = manager.apply_session(session_id=99, user_id=7, allow_unknown=True)

        self.assertFalse(result["success"])
        self.assertEqual(result["message"], "Failed to write stock movement log.")
        self.assertEqual(stock_log.calls[0]["unit_used"], "Unit")
        self.assertTrue(connection.rolled_back)
        self.assertFalse(connection.committed)

    def test_apply_session_rolls_back_on_exception(self):
        cursor = FakeCursor(
            execute_errors=[RuntimeError("boom")]
        )
        connection = FakeConnection(cursor)
        manager = make_manager(FakeDb(connection))

        result = manager.apply_session(session_id=99, user_id=7)

        self.assertFalse(result["success"])
        self.assertEqual(result["message"], "boom")
        self.assertTrue(connection.rolled_back)
        self.assertFalse(connection.committed)
