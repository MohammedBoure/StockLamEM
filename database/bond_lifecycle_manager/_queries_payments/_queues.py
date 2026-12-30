# database/bond_lifecycle_manager/_queries_payments/_queues.py

from typing import Any, Dict, List

from .._common import (
    logger,
)

class BondQueuesMixin:
    """Caisse and Dispatch desk queue queries and order line inspection."""

    def get_caisse_order_queue(self) -> List[Dict[str, Any]]:
        """Returns orders awaiting payment/validation at the Caisse Desk, including purchased product lines."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                if hasattr(self, "_ensure_delivery_details_schema"):
                    self._ensure_delivery_details_schema(cursor)
                if hasattr(self, "_ensure_bon_history_schema"):
                    self._ensure_bon_history_schema(cursor)
                if hasattr(self, "_ensure_fulfillment_source_schema"):
                    self._ensure_fulfillment_source_schema(cursor, conn)
                cursor.execute(
                    """
                    SELECT
                        o.Order_ID, o.Order_Number, o.Client_ID,
                        COALESCE(c.Client_Name, 'Client Comptoir') AS Client_Name,
                        COALESCE(c.Phone, '') AS Client_Phone,
                        COALESCE(c.Credit_Limit, 0.00) AS Credit_Limit,
                        COALESCE(c.Current_Debt, 0.00) AS Current_Debt,
                        o.Bond_Type, o.Total_Amount_HT, o.Total_Amount_TTC,
                        o.Current_Revision_Code, o.Revision_Count,
                        o.Status, o.Payment_Method_Requested, o.Order_Date,
                        o.Delivery_Address, o.Delivery_Phone, o.Delivery_Notes,
                        o.Delivery_Mode, o.Delivery_Cost_Payer,
                        i.Invoice_ID, i.Invoice_No,
                        COALESCE(i.Amount_Paid_Cash, 0.00) + COALESCE(i.Amount_Paid_Wallet, 0.00) AS Amount_Paid_So_Far,
                        CASE
                            WHEN i.Invoice_ID IS NOT NULL THEN COALESCE(i.Amount_Remaining_Credit, 0.00)
                            ELSE o.Total_Amount_TTC
                        END AS Amount_Remaining_Credit
                    FROM Sales_Orders_Theoretical o
                    LEFT JOIN Clients c ON o.Client_ID = c.Client_ID
                    LEFT JOIN Sales_Invoices i ON o.Order_ID = i.Order_ID AND i.Status != 'Cancelled'
                    WHERE o.Status IN ('CONFIRMED_PENDING_PAYMENT', 'DISPATCHED_PENDING_COD')
                       OR (o.Bond_Type = 'BON_LIVRAISON' AND o.Status NOT IN ('COMPLETED', 'CANCELLED'))
                    ORDER BY o.Order_Date DESC
                    LIMIT 200
                    """
                )
                orders = cursor.fetchall() or []
                for ord_item in orders:
                    cursor.execute(
                        """
                        SELECT
                            l.Line_ID, l.Product_ID,
                            COALESCE(p.Product_Name, CONCAT('Produit #', l.Product_ID)) AS Product_Name,
                            COALESCE(p.Brand_Mark, '') AS Brand_Mark,
                            COALESCE(l.Requested_Color, p.Color_Finish, '') AS Color_Finish,
                            COALESCE(
                                NULLIF(TRIM(p.Barcode), ''),
                                (
                                    SELECT NULLIF(TRIM(b.Internal_Barcode), '')
                                    FROM Inventory_Batches b
                                    WHERE b.Product_ID = l.Product_ID
                                      AND NULLIF(TRIM(b.Internal_Barcode), '') IS NOT NULL
                                    ORDER BY b.Batch_ID DESC
                                    LIMIT 1
                                ),
                                ''
                            ) AS Barcode,
                            COALESCE(p.Manuf_Cat_No, '') AS Manuf_Cat_No,
                            NULLIF(TRIM(p.Manuf_Cat_No), '') AS Primary_Ref,
                            l.Quantity_Ordered, l.Quantity_Dispatched, l.Unit_Price_TTC,
                            l.Line_Total_TTC,
                            COALESCE(l.Fulfillment_Source, 'TAHER') AS Fulfillment_Source
                        FROM Sales_Order_Lines_Theoretical l
                        LEFT JOIN Products_Master p ON l.Product_ID = p.Product_ID
                        WHERE l.Order_ID = %s
                        ORDER BY l.Line_ID ASC
                        """,
                        (ord_item["Order_ID"],),
                    )
                    ord_item["lines"] = cursor.fetchall() or []
                return orders
        except Exception as err:
            logger.error(f"Error fetching Caisse order queue: {err}")
            return []

    def get_caisse_recent_bons(self, limit: int = 200) -> List[Dict[str, Any]]:
        """
        Returns recent non-cancelled Bons across all 4 Bond_Types (BON_C, BON_CREDIT,
        BON_LIVRAISON, BON_VERSEMENT) — both pending payment AND recently validated/completed —
        with aggregated paid/remaining amounts and batch-loaded product lines for Caisse viewing & printing.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                if hasattr(self, "_ensure_delivery_details_schema"):
                    self._ensure_delivery_details_schema(cursor)
                if hasattr(self, "_ensure_bon_history_schema"):
                    self._ensure_bon_history_schema(cursor)
                if hasattr(self, "_ensure_fulfillment_source_schema"):
                    self._ensure_fulfillment_source_schema(cursor, conn)
                cursor.execute(
                    """
                    SELECT
                        o.Order_ID, o.Order_Number, o.Client_ID,
                        COALESCE(c.Client_Name, 'Client Comptoir') AS Client_Name,
                        COALESCE(c.Phone, '') AS Client_Phone,
                        COALESCE(c.Credit_Limit, 0.00) AS Credit_Limit,
                        COALESCE(c.Current_Debt, 0.00) AS Current_Debt,
                        o.Bond_Type, o.Total_Amount_HT, o.Total_Amount_TTC,
                        o.Current_Revision_Code, o.Revision_Count,
                        o.Status, o.Payment_Method_Requested, o.Order_Date,
                        o.Delivery_Address, o.Delivery_Phone, o.Delivery_Notes,
                        o.Delivery_Mode, o.Delivery_Cost_Payer,
                        o.Delivery_Schedule_Type, o.Delivery_Requested_At,
                        t.Full_Name AS Transporter_Name, t.Phone AS Transporter_Phone,
                        i.Invoice_ID, i.Invoice_No, i.Invoice_Date, i.Payment_Method,
                        COALESCE(i.Amount_Paid_Cash, 0.00) AS Amount_Paid_Cash,
                        COALESCE(i.Amount_Paid_Card, 0.00) AS Amount_Paid_Card,
                        COALESCE(i.Amount_Paid_Wallet, 0.00) AS Amount_Paid_Wallet,
                        COALESCE((
                            SELECT SUM(cp.Amount)
                            FROM Client_Payments cp
                            WHERE cp.Invoice_ID = i.Invoice_ID
                        ), 0.00) AS Subsequent_Paid
                    FROM Sales_Orders_Theoretical o
                    LEFT JOIN Clients c ON o.Client_ID = c.Client_ID
                    LEFT JOIN Transporters t ON o.Transporter_ID = t.Transporter_ID
                    LEFT JOIN Sales_Invoices i
                        ON i.Invoice_ID = (
                            SELECT i2.Invoice_ID
                            FROM Sales_Invoices i2
                            WHERE i2.Order_ID = o.Order_ID AND i2.Status != 'Cancelled'
                            ORDER BY i2.Invoice_ID DESC
                            LIMIT 1
                        )
                    WHERE o.Status != 'CANCELLED'
                    ORDER BY o.Order_Date DESC, o.Order_ID DESC
                    LIMIT %s
                    """,
                    (int(limit),),
                )
                orders = [dict(r) for r in (cursor.fetchall() or [])]

                if not orders:
                    return []

                order_ids = [int(o["Order_ID"]) for o in orders]
                if hasattr(self, "_ensure_fulfillment_source_schema"):
                    self._ensure_fulfillment_source_schema(cursor, conn)
                lines_by_order: Dict[int, List[Dict[str, Any]]] = {}
                placeholders = ", ".join(["%s"] * len(order_ids))
                cursor.execute(
                    f"""
                    SELECT
                        l.Line_ID, l.Order_ID, l.Product_ID,
                        COALESCE(p.Product_Name, CONCAT('Produit #', l.Product_ID)) AS Product_Name,
                        COALESCE(p.Brand_Mark, '') AS Brand_Mark,
                        COALESCE(l.Requested_Color, p.Color_Finish, '') AS Color_Finish,
                        COALESCE(p.Barcode, '') AS Barcode,
                        COALESCE(p.Manuf_Cat_No, '') AS Manuf_Cat_No,
                        NULLIF(TRIM(p.Manuf_Cat_No), '') AS Primary_Ref,
                        l.Quantity_Ordered, l.Quantity_Dispatched, l.Unit_Price_TTC,
                        l.Line_Total_TTC,
                        COALESCE(l.Fulfillment_Source, 'TAHER') AS Fulfillment_Source
                    FROM Sales_Order_Lines_Theoretical l
                    LEFT JOIN Products_Master p ON l.Product_ID = p.Product_ID
                    WHERE l.Order_ID IN ({placeholders})
                    ORDER BY l.Order_ID ASC, l.Line_ID ASC
                    """,
                    tuple(order_ids),
                )
                for ln in cursor.fetchall() or []:
                    lines_by_order.setdefault(int(ln["Order_ID"]), []).append(dict(ln))

                for ord_item in orders:
                    oid = int(ord_item["Order_ID"])
                    total_ttc = round(float(ord_item.get("Total_Amount_TTC") or 0.0), 2)
                    paid_init = (
                        float(ord_item.get("Amount_Paid_Cash") or 0.0)
                        + float(ord_item.get("Amount_Paid_Card") or 0.0)
                        + float(ord_item.get("Amount_Paid_Wallet") or 0.0)
                    )
                    sub_paid = float(ord_item.get("Subsequent_Paid") or 0.0)
                    total_paid = round(paid_init + sub_paid, 2)
                    remaining = max(0.0, round(total_ttc - total_paid, 2))
                    surplus = max(0.0, round(total_paid - total_ttc, 2))

                    ord_lines = lines_by_order.get(oid, [])
                    qty_ord_sum = sum(int(ln.get("Quantity_Ordered") or 0) for ln in ord_lines)
                    qty_disp_sum = sum(int(ln.get("Quantity_Dispatched") or 0) for ln in ord_lines)

                    ord_item["Amount_Paid_So_Far"] = total_paid
                    ord_item["Amount_Remaining_Credit"] = remaining
                    ord_item["Amount_Surplus"] = surplus
                    ord_item["Qty_Ordered_Total"] = qty_ord_sum
                    ord_item["Qty_Dispatched_Total"] = qty_disp_sum
                    ord_item["lines"] = ord_lines
                return orders
        except Exception as err:
            logger.error(f"Error fetching recent Caisse bons: {err}")
            return []

    def get_order_lines(self, order_id: int) -> List[Dict[str, Any]]:
        """Fetch all theoretical product lines for a given order ID."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                if hasattr(self, "_ensure_fulfillment_source_schema"):
                    self._ensure_fulfillment_source_schema(cursor, conn)
                cursor.execute(
                    """
                    SELECT
                        l.Line_ID, l.Product_ID,
                        COALESCE(NULLIF(TRIM(p.Split_Base_Name), ''), p.Product_Name, CONCAT('Produit #', l.Product_ID)) AS Product_Name,
                        COALESCE(p.Brand_Mark, '') AS Brand_Mark,
                        COALESCE(l.Requested_Color, p.Color_Finish, '') AS Color_Finish,
                        COALESCE(
                            NULLIF(TRIM(p.Barcode), ''),
                            (
                                SELECT NULLIF(TRIM(b.Internal_Barcode), '')
                                FROM Inventory_Batches b
                                WHERE b.Product_ID = l.Product_ID
                                  AND NULLIF(TRIM(b.Internal_Barcode), '') IS NOT NULL
                                ORDER BY b.Batch_ID DESC
                                LIMIT 1
                            ),
                            ''
                        ) AS Barcode,
                        COALESCE(p.Manuf_Cat_No, '') AS Manuf_Cat_No,
                        NULLIF(TRIM(p.Manuf_Cat_No), '') AS Primary_Ref,
                        l.Quantity_Ordered, l.Quantity_Dispatched, l.Unit_Price_TTC,
                        l.Line_Total_TTC,
                        COALESCE(l.Fulfillment_Source, 'TAHER') AS Fulfillment_Source
                    FROM Sales_Order_Lines_Theoretical l
                    LEFT JOIN Products_Master p ON l.Product_ID = p.Product_ID
                    WHERE l.Order_ID = %s
                      AND NOT (COALESCE(p.Split_Role, '') = 'EXT' AND p.Split_Partner_ID IS NOT NULL AND COALESCE(l.Unit_Price_TTC, 0) = 0)
                    ORDER BY l.Line_ID ASC
                    """,
                    (int(order_id),),
                )
                return cursor.fetchall() or []
        except Exception as err:
            logger.error(f"Error fetching order lines for order #{order_id}: {err}")
            return []

    def get_dispatch_order_queue(self, include_completed: bool = True) -> List[Dict[str, Any]]:
        """
        Returns paid/approved orders awaiting physical scan AND (when include_completed=True)
        already-completed orders for the Sortie Magasin view with status filtering.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                if not getattr(self, "_dispatch_schema_checked", False):
                    self._ensure_transporter_schema(cursor, conn)
                    if hasattr(self, "_ensure_delivery_details_schema"):
                        self._ensure_delivery_details_schema(cursor)
                    if hasattr(self, "_ensure_bon_history_schema"):
                        self._ensure_bon_history_schema(cursor)
                    self._dispatch_schema_checked = True
                status_filter = (
                    """
                    o.Status IN (
                        'PAID_PENDING_DISPATCH',
                        'APPROVED_CREDIT_PENDING_DISPATCH',
                        'APPROVED_LIVRAISON_PENDING_DISPATCH',
                        'PARTIALLY_DISPATCHED',
                        'DISPATCHED_PENDING_COD',
                        'COMPLETED'
                    )
                    """
                    if include_completed
                    else """
                    o.Status IN (
                        'PAID_PENDING_DISPATCH',
                        'APPROVED_CREDIT_PENDING_DISPATCH',
                        'APPROVED_LIVRAISON_PENDING_DISPATCH',
                        'PARTIALLY_DISPATCHED'
                    )
                    """
                )
                cursor.execute(
                    f"""
                    SELECT
                        o.Order_ID, o.Order_Number, o.Client_ID,
                        COALESCE(c.Client_Name, 'Client Comptoir') AS Client_Name,
                        COALESCE(c.Phone, '') AS Client_Phone,
                        o.Delivery_Address,
                        o.Delivery_Phone,
                        o.Delivery_Notes,
                        o.Delivery_Mode,
                        o.Delivery_Cost_Payer,
                        o.Delivery_Schedule_Type,
                        o.Delivery_Requested_At,
                        o.Bond_Type, o.Total_Amount_TTC, o.Status, o.Order_Date, o.Updated_At,
                        o.Current_Revision_Code, o.Revision_Count,
                        o.Transporter_ID,
                        COALESCE(o.Transporter_Name, '') AS Transporter_Name,
                        COALESCE(o.Transporter_Phone, '') AS Transporter_Phone,
                        i.Invoice_ID, i.Invoice_No,
                        deb_latest.Exit_Bond_ID,
                        deb_latest.Exit_Bond_Number,
                        deb_latest.Logistics_Notes AS Exit_Logistics_Notes,
                        deb_latest.Exit_Timestamp
                    FROM Sales_Orders_Theoretical o
                    LEFT JOIN Clients c ON o.Client_ID = c.Client_ID
                    LEFT JOIN Sales_Invoices i ON o.Order_ID = i.Order_ID AND i.Status != 'Cancelled'
                    LEFT JOIN (
                        SELECT Order_ID,
                               MAX(Exit_Bond_ID) AS Latest_Exit_Bond_ID,
                               MAX(Exit_Timestamp) AS Max_Exit_Timestamp
                        FROM Delivery_Exit_Bonds
                        WHERE Exit_Status = 'VALIDATED_EXIT'
                        GROUP BY Order_ID
                    ) deb_agg ON deb_agg.Order_ID = o.Order_ID
                    LEFT JOIN Delivery_Exit_Bonds deb_latest
                        ON deb_latest.Exit_Bond_ID = deb_agg.Latest_Exit_Bond_ID
                    WHERE {status_filter}
                      AND o.Bond_Type != 'BON_VERSEMENT'
                    ORDER BY
                        GREATEST(
                            COALESCE(o.Updated_At, '1970-01-01 00:00:00'),
                            COALESCE(deb_agg.Max_Exit_Timestamp, '1970-01-01 00:00:00')
                        ) DESC,
                        o.Order_ID DESC
                    LIMIT 300
                    """
                )
                orders = cursor.fetchall() or []
                if not orders:
                    return []

                split_expanded_any = False
                order_ids: List[int] = []
                for ord_item in orders:
                    oid = int(ord_item["Order_ID"])
                    order_ids.append(oid)
                    if self._ensure_split_dispatch_lines_for_order(cursor, oid):
                        split_expanded_any = True
                    st_up = str(ord_item.get("Status") or "").upper()
                    ord_item["Is_Completed"] = st_up in ("COMPLETED", "DISPATCHED_PENDING_COD")
                    notes_str = str(ord_item.get("Exit_Logistics_Notes") or "")
                    exit_no = str(ord_item.get("Exit_Bond_Number") or "")
                    if "BON_ROUGE" in notes_str.upper() or exit_no.upper().startswith("BRG-"):
                        ord_item["Exit_Doc_Type"] = "BON_ROUGE"
                    elif exit_no:
                        ord_item["Exit_Doc_Type"] = "BON_SORTIE"
                    else:
                        ord_item["Exit_Doc_Type"] = ""
                    ord_item["lines"] = []

                placeholders = ", ".join(["%s"] * len(order_ids))
                cursor.execute(
                    f"""
                    SELECT
                        l.Order_ID,
                        l.Line_ID, l.Product_ID, p.Product_Name,
                        COALESCE(p.Brand_Mark, '') AS Brand_Mark,
                        COALESCE(l.Requested_Color, p.Color_Finish, '') AS Color_Finish,
                        COALESCE(
                            NULLIF(TRIM(p.Barcode), ''),
                            (
                                SELECT NULLIF(TRIM(b.Internal_Barcode), '')
                                FROM Inventory_Batches b
                                WHERE b.Product_ID = l.Product_ID
                                  AND NULLIF(TRIM(b.Internal_Barcode), '') IS NOT NULL
                                ORDER BY b.Batch_ID DESC
                                LIMIT 1
                            ),
                            ''
                        ) AS Barcode,
                        COALESCE(p.Manuf_Cat_No, '') AS Manuf_Cat_No,
                        COALESCE(
                            (
                                SELECT GROUP_CONCAT(DISTINCT NULLIF(TRIM(b.Internal_Barcode), '') SEPARATOR ',')
                                FROM Inventory_Batches b
                                WHERE b.Product_ID = l.Product_ID
                            ),
                            ''
                        ) AS Batch_Barcodes,
                        COALESCE(
                            (
                                SELECT GROUP_CONCAT(DISTINCT NULLIF(TRIM(b.Ref_Code), '') SEPARATOR ',')
                                FROM Inventory_Batches b
                                WHERE b.Product_ID = l.Product_ID
                            ),
                            ''
                        ) AS Batch_Refs,
                        l.Quantity_Ordered, l.Quantity_Dispatched, l.Unit_Price_TTC, l.Line_Total_TTC,
                        COALESCE(l.Fulfillment_Source, 'TAHER') AS Fulfillment_Source
                    FROM Sales_Order_Lines_Theoretical l
                    JOIN Products_Master p ON l.Product_ID = p.Product_ID
                    WHERE l.Order_ID IN ({placeholders})
                    ORDER BY l.Order_ID ASC, l.Line_ID ASC
                    """,
                    tuple(order_ids),
                )
                lines_by_order: Dict[int, List[Dict[str, Any]]] = {}
                for line in (cursor.fetchall() or []):
                    line_oid = int(line.pop("Order_ID"))
                    lines_by_order.setdefault(line_oid, []).append(line)
                for ord_item in orders:
                    ord_item["lines"] = lines_by_order.get(int(ord_item["Order_ID"]), [])

                if split_expanded_any and conn.in_transaction:
                    conn.commit()
                return orders
        except Exception as err:
            logger.error(f"Error fetching Dispatch order queue: {err}")
            return []
