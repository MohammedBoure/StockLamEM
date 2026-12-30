# database/bond_lifecycle_manager/_dispatch/_serials.py

import random
import time
from decimal import Decimal
from typing import Any, Dict, List, Optional

import mysql.connector

from ...document_code_generator import (
    format_sequential_code,
    next_sequential_code,
)
from ...serial_tracking_manager import SerialTrackingManager
from .._common import (
    SecurityViolationException,
    StateCollisionException,
    logger,
)

class DispatchSerialsMixin:
    """Serial-based dispatch validation and supplier pull logging."""

    def validate_and_dispatch_serials(
        self,
        order_id: int,
        invoice_id: int,
        storekeeper_user_id: int,
        scanned_serial_numbers: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        Executes physical serial assignment and issues a Bon de Sortie (سند الخروج) at the Dispatch Desk.
        - Uses pessimistic row-level locking (SELECT ... FOR UPDATE) on Product_Serials.
        - Prevents double-dispatch race conditions across concurrent loading docks (StateCollisionException).
        - Zero cash impact (strictly logistical).
        - Activates customer warranty clock and decrements physical & theoretical batch stock.
        """
        if not scanned_serial_numbers:
            raise ValueError("At least one scanned serial number is required to emit a Bon de Sortie.")

        max_retries = 3
        for attempt in range(max_retries):
            conn = self._get_connection()
            cursor = conn.cursor(dictionary=True)
            try:
                self._ensure_transporter_schema(cursor, conn)
                self._safe_start_transaction(conn)

                cursor.execute(
                    """
                    SELECT Order_ID, Status, Bond_Type, Client_ID
                    FROM Sales_Orders_Theoretical
                    WHERE Order_ID = %s
                    FOR UPDATE
                    """,
                    (int(order_id),),
                )
                order_row = cursor.fetchone()
                if not order_row:
                    raise ValueError(f"Bon #{order_id} introuvable.")
                st = str(order_row.get("Status") or "")
                b_type_row = str(order_row.get("Bond_Type") or "").upper()
                if b_type_row == "BON_VERSEMENT":
                    raise SecurityViolationException(
                        f"Sortie physique non autorisée : Un Bon Versement (#{order_id}) ne passe pas par la sortie magasin."
                    )
                if st in ("CANCELLED", "REJECTED"):
                    raise SecurityViolationException(
                        f"Sortie physique non autorisée : La commande #{order_id} est annulée/rejetée ({st})."
                    )
                if st not in (
                    "PAID_PENDING_DISPATCH",
                    "APPROVED_CREDIT_PENDING_DISPATCH",
                    "APPROVED_LIVRAISON_PENDING_DISPATCH",
                    "PARTIALLY_DISPATCHED",
                ):
                    raise SecurityViolationException(
                        f"Sortie physique refusée : le bon #{order_id} n'est pas validé en Caisse (Statut: {st})."
                    )

                exit_num, exit_seq, exit_yy = next_sequential_code(
                    cursor,
                    "Delivery_Exit_Bonds",
                    "Exit_Bond_Number",
                    "BS",
                )
                gate_pass = format_sequential_code("GATE", exit_seq, year_2d=exit_yy)

                for _attempt in range(10):
                    try:
                        cursor.execute(
                            """
                            INSERT INTO Delivery_Exit_Bonds (
                                Exit_Bond_Number, Order_ID, Invoice_ID, Storekeeper_User_ID,
                                Security_Gate_Pass_Barcode, Exit_Status
                            ) VALUES (%s, %s, %s, %s, %s, 'VALIDATED_EXIT')
                            """,
                            (exit_num, int(order_id), int(invoice_id), int(storekeeper_user_id), gate_pass),
                        )
                        break
                    except mysql.connector.Error as err:
                        if getattr(err, "errno", None) == 1062:
                            exit_seq += 1
                            exit_num = format_sequential_code("BS", exit_seq, year_2d=exit_yy)
                            gate_pass = format_sequential_code("GATE", exit_seq, year_2d=exit_yy)
                            continue
                        raise
                exit_bond_id = cursor.lastrowid

                seen_serials = set()
                for scan in scanned_serial_numbers:
                    line_id = int(scan["order_line_id"])
                    sn_clean = SerialTrackingManager.sanitize_serial_number(scan["serial_number"])
                    if sn_clean in seen_serials:
                        raise StateCollisionException(f"Duplicate scan of serial '{sn_clean}' in the same exit voucher.")
                    seen_serials.add(sn_clean)

                    # Lock theoretical order line
                    cursor.execute(
                        """
                        SELECT Product_ID, Quantity_Ordered, Quantity_Dispatched
                        FROM Sales_Order_Lines_Theoretical
                        WHERE Line_ID = %s
                        FOR UPDATE
                        """,
                        (line_id,),
                    )
                    line = cursor.fetchone()
                    if not line:
                        raise ValueError(f"Order line {line_id} not found.")
                    if int(line.get("Quantity_Dispatched") or 0) >= int(line.get("Quantity_Ordered") or 0):
                        raise StateCollisionException(
                            f"Over-dispatch rejected for order line {line_id}."
                        )

                    # Lock physical serial record with SELECT ... FOR UPDATE
                    cursor.execute(
                        """
                        SELECT Serial_ID, Product_ID, Batch_ID, Status
                        FROM Product_Serials
                        WHERE Serial_Number = %s
                        FOR UPDATE
                        """,
                        (sn_clean,),
                    )
                    serial_record = cursor.fetchone()

                    if not serial_record:
                        raise ValueError(f"Serial number '{sn_clean}' does not exist in master registry.")
                    if serial_record["Status"] != "IN_STOCK":
                        raise StateCollisionException(
                            f"Serial '{sn_clean}' is not IN_STOCK (Current Status: {serial_record['Status']})."
                        )
                    if int(serial_record["Product_ID"]) != int(line["Product_ID"]):
                        raise ValueError(
                            f"Model mismatch: Serial '{sn_clean}' belongs to Product {serial_record['Product_ID']}, "
                            f"expected Product {line['Product_ID']}."
                        )

                    serial_id = serial_record["Serial_ID"]
                    batch_id = serial_record["Batch_ID"]

                    # A. Bind serial to Delivery_Exit_Serials
                    cursor.execute(
                        """
                        INSERT INTO Delivery_Exit_Serials (
                            Exit_Bond_ID, Order_Line_ID, Product_ID, Serial_ID,
                            Scanned_Barcode, Scanned_By_User_ID
                        ) VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        (exit_bond_id, line_id, int(line["Product_ID"]), serial_id, sn_clean, int(storekeeper_user_id)),
                    )

                    # B. Update Serial Status to DISPATCHED and initiate warranty
                    cursor.execute(
                        """
                        UPDATE Product_Serials
                        SET Status = 'DISPATCHED',
                            Customer_Warranty_Start = CURRENT_DATE(),
                            Customer_Warranty_End = DATE_ADD(CURRENT_DATE(), INTERVAL 24 MONTH),
                            Original_Sales_Invoice_ID = %s
                        WHERE Serial_ID = %s
                        """,
                        (int(invoice_id), serial_id),
                    )

                    # C. Record Immutable Serial History
                    cursor.execute(
                        """
                        INSERT INTO Product_Serial_History (
                            Serial_ID, Previous_Status, New_Status, Voucher_Type,
                            Voucher_ID, Changed_By_User_ID, Action_Notes
                        ) VALUES (%s, 'IN_STOCK', 'DISPATCHED', 'BON_SORTIE', %s, %s, 'Exit Desk Physical Scan')
                        """,
                        (serial_id, exit_bond_id, int(storekeeper_user_id)),
                    )

                    # D. Decrement Physical & Theoretical Inventory on Batch
                    cursor.execute(
                        """
                        UPDATE Inventory_Batches
                        SET Quantity_Current = GREATEST(0, CAST(Quantity_Current AS SIGNED) - 1),
                            Theoretical_Reserved_Qty = GREATEST(0, CAST(COALESCE(Theoretical_Reserved_Qty, 1) AS SIGNED) - 1)
                        WHERE Batch_ID = %s AND Quantity_Current > 0
                        """,
                        (batch_id,),
                    )

                    # E. Increment line dispatched counter
                    cursor.execute(
                        """
                        UPDATE Sales_Order_Lines_Theoretical
                        SET Quantity_Dispatched = Quantity_Dispatched + 1
                        WHERE Line_ID = %s
                        """,
                        (line_id,),
                    )

                    # F. Record Physical Exit in Stock_Movement_Log (Traçabilité)
                    try:
                        cursor.execute(
                            "SELECT SUM(Quantity_Current) AS Total_Stock FROM Inventory_Batches WHERE Product_ID = %s",
                            (int(line["Product_ID"]),),
                        )
                        stk_row = cursor.fetchone()
                        stk_after = (stk_row.get("Total_Stock") if isinstance(stk_row, dict) else stk_row[0]) if stk_row else 0
                        cursor.execute(
                            """
                            INSERT INTO Stock_Movement_Log (
                                Product_ID, Batch_ID, Movement_Type, Qty_Change, Unit_Used,
                                Notes, User_ID, Transaction_Date, Stock_After
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, NOW(), %s)
                            """,
                            (
                                int(line["Product_ID"]),
                                batch_id,
                                'Sale',
                                -1,
                                'Pièce',
                                f"Bon de Sortie {exit_num} - N° Série: {sn_clean} (Réf Commande #{order_id})",
                                int(storekeeper_user_id),
                                stk_after,
                            ),
                        )
                    except Exception as log_err:
                        logger.warning(f"Could not record Stock_Movement_Log for serial exit {sn_clean}: {log_err}")

                # Update order status (if Bon de Livraison still has COD remaining, mark DISPATCHED_PENDING_COD)
                cursor.execute(
                    """
                    SELECT Bond_Type FROM Sales_Orders_Theoretical WHERE Order_ID = %s
                    """,
                    (int(order_id),),
                )
                ord_row = cursor.fetchone()
                next_status = "COMPLETED"
                if ord_row and ord_row.get("Bond_Type") == "BON_LIVRAISON":
                    cursor.execute(
                        "SELECT Amount_Remaining_Credit FROM Sales_Invoices WHERE Invoice_ID = %s",
                        (int(invoice_id),),
                    )
                    inv_row = cursor.fetchone()
                    if inv_row and Decimal(str(inv_row.get("Amount_Remaining_Credit") or "0.00")) > Decimal("0.00"):
                        next_status = "DISPATCHED_PENDING_COD"

                cursor.execute(
                    """
                    UPDATE Sales_Orders_Theoretical
                    SET Status = %s
                    WHERE Order_ID = %s
                    """,
                    (next_status, int(order_id)),
                )

                conn.commit()
                return {
                    "success": True,
                    "exit_bond_id": exit_bond_id,
                    "exit_bond_number": exit_num,
                    "gate_pass": gate_pass,
                    "financial_impact": "NONE",
                    "order_status": next_status,
                }
            except mysql.connector.Error as db_err:
                conn.rollback()
                if getattr(db_err, "errno", None) in (1213, 1205) and attempt < max_retries - 1:
                    wait_sec = ((2 ** attempt) * 0.025) + random.uniform(0.0, 0.015)
                    time.sleep(wait_sec)
                    continue
                raise
            except Exception:
                conn.rollback()
                raise
            finally:
                cursor.close()
                if hasattr(self.db, "get_raw_connection"):
                    conn.close()

    def _record_jijel_supplier_pull_locked(
        self,
        cursor,
        items: List[Dict[str, Any]],
        order_number: str,
        exit_bond_number: str,
        user_id: int = 1,
    ) -> Optional[int]:
        """Auto-register items pulled from محل جيجل كنيوة under Supplier 'Magasin Jijel' in Reception_Log."""
        if not items:
            return None
        # Ensure supplier "Magasin Jijel" exists (reuse if already created)
        cursor.execute(
            """
            SELECT Supplier_ID FROM Suppliers
            WHERE Deleted_At IS NULL
              AND (LOWER(TRIM(Supplier_Name)) = 'magasin jijel' OR Supplier_Name LIKE '%جيجل%')
            ORDER BY Supplier_ID ASC
            LIMIT 1
            """
        )
        sup_row = cursor.fetchone()
        if sup_row:
            sup_id = int(sup_row["Supplier_ID"] if isinstance(sup_row, dict) else sup_row[0])
        else:
            cursor.execute(
                """
                INSERT INTO Suppliers (Supplier_Name, Address_Line1, City)
                VALUES (%s, %s, %s)
                """,
                ("Magasin Jijel", "محل جيجل كنيوة — مدخل الكازينو", "Jijel"),
            )
            sup_id = int(cursor.lastrowid)

        qty_by_pid: Dict[int, int] = {}
        for it in items:
            pid = int(it.get("product_id") or 0)
            if pid > 0:
                qty_by_pid[pid] = qty_by_pid.get(pid, 0) + 1
        if not qty_by_pid:
            return None

        total_cost = Decimal("0.00")
        summary_parts: List[str] = []
        for pid, qty in qty_by_pid.items():
            cursor.execute("SELECT Product_Name FROM Products_Master WHERE Product_ID = %s LIMIT 1", (pid,))
            p_row = cursor.fetchone()
            p_name = (p_row["Product_Name"] if isinstance(p_row, dict) else p_row[0]) if p_row else f"#{pid}"
            cursor.execute(
                """
                SELECT Unit_Price_Received
                FROM Inventory_Batches
                WHERE Product_ID = %s AND Unit_Price_Received > 0
                ORDER BY Batch_ID DESC
                LIMIT 1
                """,
                (pid,),
            )
            c_row = cursor.fetchone()
            unit_cost = Decimal(str((c_row["Unit_Price_Received"] if isinstance(c_row, dict) else c_row[0]) if c_row else "0.00")).quantize(Decimal("0.01"))
            line_cost = (unit_cost * qty).quantize(Decimal("0.01"))
            total_cost += line_cost
            summary_parts.append(f"{p_name} × {qty} ({unit_cost} DA)")

        notes = f"سحب تلقائي من محل جيجل كنيوة — الطلب {order_number}: " + " | ".join(summary_parts)
        cursor.execute(
            """
            INSERT INTO Reception_Log (
                Supplier_Invoice_Ref, Supplier_BL_Ref, Document_Type, Reception_Date,
                Supplier_ID, Invoice_Total_HT, Invoice_Total_TVA, Invoice_Total_TTC,
                Status, Variance_Notes, Receiver_User_ID, Total_Discount
            ) VALUES (%s, %s, %s, NOW(), %s, %s, 0.00, %s, 'Completed', %s, %s, 0.00)
            """,
            (
                str(order_number or "")[:60],
                str(exit_bond_number or "")[:60],
                "BL",
                sup_id,
                total_cost,
                total_cost,
                notes[:500],
                int(user_id or 1),
            ),
        )
        return int(cursor.lastrowid)
