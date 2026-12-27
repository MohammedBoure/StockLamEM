# database/bond_lifecycle_manager/_queries_payments.py

import logging
import random
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional

import mysql.connector

from ..document_code_generator import (
    format_invoice_number,
    format_sequential_code,
    next_sequential_code,
)
from ..serial_tracking_manager import SerialTrackingManager
from ._common import (
    SecurityViolationException,
    SplitPaymentMismatchException,
    StateCollisionException,
    _verify_password_secret,
    logger,
)


class BondQueriesAndPaymentsMixin:
    """Queue queries and Bon payment CRUD operations."""

    # =========================================================================
    # 6. QUEUE QUERIES FOR CAISSE & DISPATCH DESKS
    # =========================================================================

    def get_caisse_order_queue(self) -> List[Dict[str, Any]]:
        """Returns orders awaiting payment/validation at the Caisse Desk, including purchased product lines."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                if hasattr(self, "_ensure_delivery_details_schema"):
                    self._ensure_delivery_details_schema(cursor)
                if hasattr(self, "_ensure_bon_history_schema"):
                    self._ensure_bon_history_schema(cursor)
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

    # =========================================================================
    # 7. VERSEMENT & PAIEMENT LIVRAISON BON MANAGEMENT
    # =========================================================================

    def get_bons_with_payments(
        self,
        bond_type: str = "ALL",
        search: str = "",
        status_filter: str = "ALL",
        include_cancelled: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Returns bons (all types if bond_type='ALL', or filtered to one Bond_Type)
        with aggregated paid amounts, remaining balance, surplus, stock dispatch state, and payment counts.
        Cancelled orders are included only when include_cancelled=True or status_filter='CANCELLED'.
        """
        norm_type = (bond_type or "ALL").strip().upper()
        sf = (status_filter or "ALL").strip().upper()
        with_cancelled = bool(include_cancelled) or sf == "CANCELLED"
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                self._ensure_transporter_schema(cursor, conn)
                type_clause = "1=1" if norm_type == "ALL" else "o.Bond_Type = %s"
                status_clause = "1=1" if with_cancelled else "o.Status != 'CANCELLED'"
                inv_order_clause = (
                    "ORDER BY (CASE WHEN i2.Status != 'Cancelled' THEN 0 ELSE 1 END), i2.Invoice_ID DESC"
                    if with_cancelled
                    else "ORDER BY i2.Invoice_ID DESC"
                )
                inv_where_clause = "i2.Order_ID = o.Order_ID" if with_cancelled else "i2.Order_ID = o.Order_ID AND i2.Status != 'Cancelled'"
                params: Tuple = () if norm_type == "ALL" else (norm_type,)
                cursor.execute(
                    f"""
                    SELECT
                        o.Order_ID, o.Order_Number, o.Client_ID,
                        COALESCE(c.Client_Name, 'Client Comptoir') AS Client_Name,
                        COALESCE(c.Phone, '') AS Client_Phone,
                        o.Bond_Type, o.Total_Amount_HT, o.Total_Amount_TTC,
                        o.Status, o.Order_Date, o.Delivery_Address, o.Delivery_Phone,
                        o.Delivery_Notes,
                        COALESCE(o.Delivery_Mode, 'WITHOUT_DELIVERY') AS Delivery_Mode,
                        o.Transporter_ID,
                        COALESCE(t.Full_Name, o.Transporter_Name, '') AS Transporter_Name,
                        COALESCE(t.Phone, o.Transporter_Phone, '') AS Transporter_Phone,
                        i.Invoice_ID, i.Invoice_No, i.Invoice_Date, i.Payment_Method,
                        COALESCE(i.Amount_Paid_Cash, 0.00) AS Amount_Paid_Cash,
                        COALESCE(i.Amount_Paid_Card, 0.00) AS Amount_Paid_Card,
                        COALESCE(i.Amount_Paid_Wallet, 0.00) AS Amount_Paid_Wallet,
                        COALESCE((
                            SELECT SUM(cp.Amount)
                            FROM Client_Payments cp
                            WHERE cp.Invoice_ID = i.Invoice_ID
                        ), 0.00) AS Subsequent_Paid,
                        COALESCE((
                            SELECT COUNT(*)
                            FROM Client_Payments cp
                            WHERE cp.Invoice_ID = i.Invoice_ID
                              AND cp.Amount > 0
                        ), 0) AS Subsequent_Count,
                        COALESCE((
                            SELECT SUM(l.Quantity_Ordered)
                            FROM Sales_Order_Lines_Theoretical l
                            WHERE l.Order_ID = o.Order_ID
                        ), 0) AS Qty_Ordered_Total,
                        COALESCE((
                            SELECT SUM(l.Quantity_Dispatched)
                            FROM Sales_Order_Lines_Theoretical l
                            WHERE l.Order_ID = o.Order_ID
                        ), 0) AS Qty_Dispatched_Total
                    FROM Sales_Orders_Theoretical o
                    LEFT JOIN Clients c ON o.Client_ID = c.Client_ID
                    LEFT JOIN Transporters t ON o.Transporter_ID = t.Transporter_ID
                    LEFT JOIN Sales_Invoices i
                        ON i.Invoice_ID = (
                            SELECT i2.Invoice_ID
                            FROM Sales_Invoices i2
                            WHERE {inv_where_clause}
                            {inv_order_clause}
                            LIMIT 1
                        )
                    WHERE {type_clause}
                      AND {status_clause}
                    ORDER BY o.Order_Date DESC, o.Order_ID DESC
                    LIMIT 600
                    """,
                    params,
                )
                rows = cursor.fetchall() or []

            q = (search or "").strip().lower()
            results: List[Dict[str, Any]] = []
            for row in rows:
                item = dict(row)
                total_ttc = float(item.get("Total_Amount_TTC") or 0.0)
                paid_cash = float(item.get("Amount_Paid_Cash") or 0.0)
                paid_card = float(item.get("Amount_Paid_Card") or 0.0)
                paid_wallet = float(item.get("Amount_Paid_Wallet") or 0.0)
                initial_paid = round(paid_cash + paid_card + paid_wallet, 2)
                sub_paid = float(item.get("Subsequent_Paid") or 0.0)
                total_paid = round(initial_paid + sub_paid, 2)
                remaining = max(0.0, round(total_ttc - total_paid, 2))
                surplus = max(0.0, round(total_paid - total_ttc, 2))
                sub_count = int(item.get("Subsequent_Count") or 0)
                has_initial = 1 if (paid_cash + paid_card) > 0.009 else 0
                has_wallet = 1 if paid_wallet > 0.009 else 0
                pay_count = sub_count + has_initial + has_wallet

                st_up = str(item.get("Status") or "").upper()
                if st_up == "CANCELLED":
                    pay_state = "CANCELLED"
                elif surplus > 0.01:
                    pay_state = "SURPLUS"
                elif remaining <= 0.01:
                    pay_state = "PAID"
                elif total_paid > 0.01:
                    pay_state = "PARTIAL"
                else:
                    pay_state = "UNPAID"

                qty_ord = int(item.get("Qty_Ordered_Total") or 0)
                qty_disp = int(item.get("Qty_Dispatched_Total") or 0)
                if qty_ord > 0 and qty_disp >= qty_ord:
                    stock_state = "DISPATCHED"
                elif qty_disp > 0 or st_up == "PARTIALLY_DISPATCHED":
                    stock_state = "PARTIAL"
                else:
                    stock_state = "PENDING"

                item["Initial_Paid"] = initial_paid
                item["Subsequent_Paid"] = round(sub_paid, 2)
                item["Total_Paid"] = total_paid
                item["Remaining_Amount"] = remaining
                item["Surplus_Amount"] = surplus
                item["Payments_Count"] = pay_count
                item["Payment_State"] = pay_state
                item["Stock_State"] = stock_state
                item["Transporter_Name"] = str(item.get("Transporter_Name") or "").strip()
                item["Transporter_Phone"] = str(item.get("Transporter_Phone") or "").strip()

                if sf == "UNPAID_PARTIAL" and pay_state in ("PAID", "SURPLUS", "CANCELLED"):
                    continue
                if sf == "PAID" and pay_state != "PAID":
                    continue
                if sf == "SURPLUS" and pay_state != "SURPLUS":
                    continue
                if sf == "CANCELLED" and pay_state != "CANCELLED":
                    continue

                if q:
                    haystack = " ".join(
                        str(item.get(k) or "")
                        for k in (
                            "Order_Number",
                            "Invoice_No",
                            "Client_Name",
                            "Client_Phone",
                            "Delivery_Address",
                            "Delivery_Phone",
                            "Delivery_Notes",
                            "Transporter_Name",
                            "Transporter_Phone",
                        )
                    ).lower()
                    if q not in haystack:
                        continue

                results.append(item)
            return results
        except Exception as err:
            logger.error(f"Error fetching {norm_type} bons with payments: {err}")
            return []

    def get_bon_payments(self, order_id: int) -> Optional[Dict[str, Any]]:
        """
        Fetches a single Bon summary along with its normalized list of payment entries
        (initial invoice payment, optional wallet deduction, and subsequent Client_Payments).
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    """
                    SELECT
                        o.Order_ID, o.Order_Number, o.Client_ID,
                        COALESCE(c.Client_Name, 'Client Comptoir') AS Client_Name,
                        COALESCE(c.Phone, '') AS Client_Phone,
                        o.Bond_Type, o.Total_Amount_TTC, o.Status, o.Order_Date,
                        o.Delivery_Address, o.Delivery_Phone, o.Delivery_Notes,
                        o.Delivery_Mode, o.Delivery_Cost_Payer,
                        o.Delivery_Schedule_Type, o.Delivery_Requested_At,
                        t.Full_Name AS Transporter_Name, t.Phone AS Transporter_Phone,
                        i.Invoice_ID, i.Invoice_No, i.Invoice_Date, i.Payment_Method,
                        COALESCE(i.Amount_Paid_Cash, 0.00) AS Amount_Paid_Cash,
                        COALESCE(i.Amount_Paid_Card, 0.00) AS Amount_Paid_Card,
                        COALESCE(i.Amount_Paid_Wallet, 0.00) AS Amount_Paid_Wallet
                    FROM Sales_Orders_Theoretical o
                    LEFT JOIN Clients c ON o.Client_ID = c.Client_ID
                    LEFT JOIN Transporters t ON o.Transporter_ID = t.Transporter_ID
                    LEFT JOIN Sales_Invoices i ON o.Order_ID = i.Order_ID AND i.Status != 'Cancelled'
                    WHERE o.Order_ID = %s
                    LIMIT 1
                    """,
                    (int(order_id),),
                )
                row = cursor.fetchone()
                if not row:
                    return None
                bon = dict(row)

                payments: List[Dict[str, Any]] = []
                inv_date = str(bon.get("Invoice_Date") or bon.get("Order_Date") or "")[:10]
                paid_cash = float(bon.get("Amount_Paid_Cash") or 0.0)
                paid_card = float(bon.get("Amount_Paid_Card") or 0.0)
                paid_wallet = float(bon.get("Amount_Paid_Wallet") or 0.0)
                initial_cash_card = round(paid_cash + paid_card, 2)

                if initial_cash_card > 0.009 and bon.get("Invoice_ID"):
                    default_method = bon.get("Payment_Method") or ("Cash" if paid_cash >= paid_card else "BaridiMob")
                    payments.append(
                        {
                            "entry_type": "INVOICE_INITIAL",
                            "payment_id": None,
                            "payment_date": inv_date,
                            "amount": initial_cash_card,
                            "payment_method": default_method,
                            "reference": bon.get("Invoice_No") or "",
                            "notes": "Paiement initial Caisse",
                            "editable": True,
                            "deletable": False,
                        }
                    )

                if paid_wallet > 0.009 and bon.get("Invoice_ID"):
                    payments.append(
                        {
                            "entry_type": "INVOICE_WALLET",
                            "payment_id": None,
                            "payment_date": inv_date,
                            "amount": round(paid_wallet, 2),
                            "payment_method": "Portefeuille",
                            "reference": bon.get("Invoice_No") or "",
                            "notes": "Déduction portefeuille client",
                            "editable": False,
                            "deletable": False,
                        }
                    )

                sub_paid = 0.0
                if bon.get("Invoice_ID"):
                    cursor.execute(
                        """
                        SELECT Payment_ID, Payment_Date, Amount, Payment_Method, Reference, Notes
                        FROM Client_Payments
                        WHERE Invoice_ID = %s
                        ORDER BY Payment_Date ASC, Payment_ID ASC
                        """,
                        (int(bon["Invoice_ID"]),),
                    )
                    for cp in cursor.fetchall() or []:
                        amt = float(cp.get("Amount") or 0.0)
                        sub_paid += amt
                        payments.append(
                            {
                                "entry_type": "CLIENT_PAYMENT",
                                "payment_id": int(cp["Payment_ID"]),
                                "payment_date": str(cp.get("Payment_Date") or "")[:10],
                                "amount": round(amt, 2),
                                "payment_method": str(cp.get("Payment_Method") or "Cash"),
                                "reference": str(cp.get("Reference") or ""),
                                "notes": str(cp.get("Notes") or ""),
                                "editable": amt > 0.0,
                                "deletable": amt > 0.0,
                            }
                        )

                total_ttc = float(bon.get("Total_Amount_TTC") or 0.0)
                total_paid = round(initial_cash_card + paid_wallet + sub_paid, 2)
                remaining = max(0.0, round(total_ttc - total_paid, 2))
                surplus = max(0.0, round(total_paid - total_ttc, 2))
                bon["Total_Paid"] = total_paid
                bon["Remaining_Amount"] = remaining
                bon["Surplus_Amount"] = surplus
                return {"bon": bon, "payments": payments}
        except Exception as err:
            logger.error(f"Error fetching payments for order #{order_id}: {err}")
            return None

    def _normalize_bon_payment_method(self, payment_method: str, cursor=None) -> str:
        pm = (payment_method or "Cash").strip()
        if not pm:
            return "Cash"
        if pm in ("Cash", "BaridiMob", "TPE", "CCP", "Espèce"):
            return pm
        low = pm.lower()
        if low.startswith("ccp_") or low.startswith("tpe_") or low.startswith("ccp ") or low.startswith("tpe "):
            return pm[:64]
        if cursor is not None:
            try:
                cursor.execute(
                    "SELECT Account_Code FROM Treasury_Accounts WHERE Account_Code = %s LIMIT 1",
                    (pm[:64],),
                )
                row = cursor.fetchone()
                if row:
                    return str(row.get("Account_Code") or pm)[:64]
            except Exception:
                pass
        return "Cash"

    def add_payment_to_bon(
        self,
        order_id: int,
        amount: Decimal,
        payment_method: str = "Cash",
        payment_date: Optional[str] = None,
        notes: str = "",
        user_id: int = 1,
        cash_session_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Adds a new payment (Versement / Paiement Livraison installment) directly to a Bon.
        Creates the backing Sales_Invoices row if none exists yet, otherwise appends a
        linked row in Client_Payments and recalculates remaining credit and debt.
        """
        pay_dec = Decimal(str(amount or "0.00")).quantize(Decimal("0.01"))
        if pay_dec <= Decimal("0.00"):
            raise ValueError("Le montant du paiement doit être strictement supérieur à 0 DA.")

        norm_method = self._normalize_bon_payment_method(payment_method)
        pay_date_str = (payment_date or datetime.now().strftime("%Y-%m-%d")).strip()[:10]
        note_clean = (notes or "").strip()

        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._ensure_bond_enum_schema(cursor, conn)
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Order_ID, Order_Number, Client_ID, Bond_Type, Total_Amount_TTC, Status
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order = cursor.fetchone()
            if not order:
                raise ValueError("Bon introuvable.")
            if order.get("Status") == "CANCELLED":
                raise ValueError("Impossible d'ajouter un paiement sur un bon annulé.")

            cash_session_id = self._resolve_cash_session_id(cursor, cash_session_id)
            total_ttc = Decimal(str(order.get("Total_Amount_TTC") or "0.00")).quantize(Decimal("0.01"))
            total_ht = (total_ttc / Decimal("1.19")).quantize(Decimal("0.01"))
            total_tva = (total_ttc - total_ht).quantize(Decimal("0.01"))
            bond_type = str(order.get("Bond_Type") or "BON_VERSEMENT").upper()

            cursor.execute(
                """
                SELECT Invoice_ID, Invoice_No, Payment_Method,
                       COALESCE(Amount_Paid_Cash, 0.00) AS Amount_Paid_Cash,
                       COALESCE(Amount_Paid_Card, 0.00) AS Amount_Paid_Card,
                       COALESCE(Amount_Paid_Wallet, 0.00) AS Amount_Paid_Wallet,
                       Delivery_Status
                FROM Sales_Invoices
                WHERE Order_ID = %s AND Status != 'Cancelled'
                LIMIT 1
                FOR UPDATE
                """,
                (int(order_id),),
            )
            inv = cursor.fetchone()

            if not inv:
                if pay_dec > total_ttc + Decimal("0.01"):
                    raise ValueError(
                        f"Le montant ({pay_dec} DA) dépasse le total du bon ({total_ttc} DA)."
                    )
                applied = min(pay_dec, total_ttc).quantize(Decimal("0.01"))
                rem = max(Decimal("0.00"), (total_ttc - applied).quantize(Decimal("0.01")))
                inv_status = "Paid" if rem <= Decimal("0.00") else "Partial"

                if bond_type == "BON_LIVRAISON":
                    prefix_inv = "BL-LIV"
                    settlement_type = "BON_LIVRAISON"
                elif bond_type == "BON_CREDIT":
                    prefix_inv = "FAC-CR"
                    settlement_type = "BON_CREDIT"
                else:
                    prefix_inv = "FAC-VRS"
                    settlement_type = "BON_VERSEMENT"
                inv_no = format_invoice_number(prefix_inv, order_id)
                paid_cash_col = applied if norm_method in ("Cash", "Espèce") else Decimal("0.00")
                paid_card_col = applied if norm_method not in ("Cash", "Espèce") else Decimal("0.00")
                deliv_status = "PENDING_DISPATCH" if bond_type == "BON_LIVRAISON" else "NONE"

                cursor.execute(
                    """
                    INSERT INTO Sales_Invoices (
                        Invoice_No, Order_ID, Client_ID, Invoice_Date, Status,
                        Total_Amount_HT, Total_TVA, Total_Amount_TTC,
                        Created_By, Cash_Session_ID, Payment_Method,
                        Bond_Settlement_Type, Amount_Paid_Cash, Amount_Paid_Card,
                        Amount_Paid_Wallet, Amount_Remaining_Credit, Delivery_Status
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 0.00, %s, %s)
                    """,
                    (
                        inv_no,
                        int(order_id),
                        int(order["Client_ID"]),
                        pay_date_str,
                        inv_status,
                        total_ht,
                        total_tva,
                        total_ttc,
                        int(user_id or 1),
                        int(cash_session_id) if cash_session_id else None,
                        norm_method,
                        settlement_type,
                        paid_cash_col,
                        paid_card_col,
                        rem,
                        deliv_status,
                    ),
                )
                invoice_id = cursor.lastrowid

                if order.get("Status") == "CONFIRMED_PENDING_PAYMENT":
                    if bond_type == "BON_LIVRAISON" and rem <= Decimal("0.00"):
                        # Golden rule: fully-paid PL automatically converts to PC (keeping WITH_DELIVERY intact!)
                        bond_type = "BON_C"
                        next_status = "PAID_PENDING_DISPATCH"
                        cursor.execute(
                            "UPDATE Sales_Orders_Theoretical SET Bond_Type = 'BON_C', Status = %s, Updated_At = NOW() WHERE Order_ID = %s",
                            (next_status, int(order_id)),
                        )
                    else:
                        if bond_type == "BON_LIVRAISON":
                            next_status = "APPROVED_LIVRAISON_PENDING_DISPATCH"
                        elif bond_type == "BON_CREDIT":
                            next_status = "APPROVED_CREDIT_PENDING_DISPATCH"
                        elif bond_type == "BON_VERSEMENT":
                            next_status = "COMPLETED"
                        else:
                            next_status = "PAID_PENDING_DISPATCH"
                        cursor.execute(
                            "UPDATE Sales_Orders_Theoretical SET Status = %s, Updated_At = NOW() WHERE Order_ID = %s",
                            (next_status, int(order_id)),
                        )

                if bond_type != "BON_LIVRAISON" and rem > Decimal("0.00"):
                    cursor.execute(
                        "UPDATE Clients SET Current_Debt = COALESCE(Current_Debt, 0.00) + %s WHERE Client_ID = %s",
                        (rem, int(order["Client_ID"])),
                    )
                payment_id = None
            else:
                invoice_id = int(inv["Invoice_ID"])
                cursor.execute(
                    "SELECT COALESCE(SUM(Amount), 0.00) AS Sub_Total FROM Client_Payments WHERE Invoice_ID = %s",
                    (invoice_id,),
                )
                sub_row = cursor.fetchone() or {}
                sub_paid = Decimal(str(sub_row.get("Sub_Total") or "0.00")).quantize(Decimal("0.01"))
                init_paid = (
                    Decimal(str(inv.get("Amount_Paid_Cash") or "0.00"))
                    + Decimal(str(inv.get("Amount_Paid_Card") or "0.00"))
                    + Decimal(str(inv.get("Amount_Paid_Wallet") or "0.00"))
                ).quantize(Decimal("0.01"))
                already_paid = (init_paid + sub_paid).quantize(Decimal("0.01"))
                current_rem = max(Decimal("0.00"), (total_ttc - already_paid).quantize(Decimal("0.01")))

                if current_rem <= Decimal("0.00"):
                    raise ValueError("Ce bon est déjà intégralement soldé.")
                if pay_dec > current_rem + Decimal("0.01"):
                    raise ValueError(
                        f"Le montant ({pay_dec} DA) dépasse le reste à payer ({current_rem} DA)."
                    )

                applied = min(pay_dec, current_rem).quantize(Decimal("0.01"))
                ref = f"VRS-{order_id}-{int(datetime.now().timestamp())}"
                cursor.execute(
                    """
                    INSERT INTO Client_Payments (
                        Client_ID, Invoice_ID, Payment_Date, Amount,
                        Payment_Method, Reference, Notes, Created_By
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        int(order["Client_ID"]),
                        invoice_id,
                        pay_date_str,
                        applied,
                        norm_method,
                        ref,
                        note_clean or f"Versement sur {order.get('Order_Number') or order_id}",
                        int(user_id or 1),
                    ),
                )
                payment_id = cursor.lastrowid
                rem = max(Decimal("0.00"), (current_rem - applied).quantize(Decimal("0.01")))
                inv_status = "Paid" if rem <= Decimal("0.00") else "Partial"

                new_deliv_status = inv.get("Delivery_Status") or "NONE"
                if (
                    bond_type == "BON_LIVRAISON"
                    and rem <= Decimal("0.00")
                    and order.get("Status") == "DISPATCHED_PENDING_COD"
                ):
                    new_deliv_status = "DELIVERED_PAID"
                    cursor.execute(
                        "UPDATE Sales_Orders_Theoretical SET Status = 'COMPLETED', Updated_At = NOW() WHERE Order_ID = %s",
                        (int(order_id),),
                    )

                cursor.execute(
                    """
                    UPDATE Sales_Invoices
                    SET Amount_Remaining_Credit = %s,
                        Status = %s,
                        Delivery_Status = %s
                    WHERE Invoice_ID = %s
                    """,
                    (rem, inv_status, new_deliv_status, invoice_id),
                )

                if bond_type != "BON_LIVRAISON":
                    cursor.execute(
                        "UPDATE Clients SET Current_Debt = GREATEST(0.00, COALESCE(Current_Debt, 0.00) - %s) WHERE Client_ID = %s",
                        (applied, int(order["Client_ID"])),
                    )

            if cash_session_id and norm_method in ("Cash", "Espèce") and applied > Decimal("0.00"):
                cursor.execute(
                    "UPDATE POS_Cash_Sessions SET Expected_Cash = COALESCE(Expected_Cash, 0.00) + %s WHERE Cash_Session_ID = %s",
                    (applied, int(cash_session_id)),
                )

            self.log_bon_event(
                cursor,
                order_id=int(order_id),
                order_number=order.get("Order_Number"),
                event_type="PAYMENT_ADDED",
                new_value=f"+{applied} DA ({norm_method}) | Reste: {rem} DA",
                summary=f"Paiement ajouté : {applied} DA ({norm_method})" + (f" • {note_clean}" if note_clean else ""),
                user_id=user_id,
            )

            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "invoice_id": invoice_id,
                "payment_id": payment_id,
                "amount_added": float(applied),
                "remaining_amount": float(rem),
                "status": inv_status,
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error adding payment to bon #{order_id}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def update_bon_payment(
        self,
        order_id: int,
        entry_type: str,
        payment_id: Optional[int],
        new_amount: Decimal,
        payment_method: str = "Cash",
        payment_date: Optional[str] = None,
        notes: str = "",
        user_id: int = 1,
    ) -> Dict[str, Any]:
        """
        Modifies an existing payment entry on a Bon (either a Client_Payments installment
        or the initial cash/card payment on Sales_Invoices), recalculating remaining credit.
        """
        new_dec = Decimal(str(new_amount or "0.00")).quantize(Decimal("0.01"))
        if new_dec <= Decimal("0.00"):
            raise ValueError("Le montant modifié doit être strictement positif.")

        etype = (entry_type or "CLIENT_PAYMENT").strip().upper()
        norm_method = self._normalize_bon_payment_method(payment_method)
        pay_date_str = (payment_date or datetime.now().strftime("%Y-%m-%d")).strip()[:10]
        note_clean = (notes or "").strip()

        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Order_ID, Order_Number, Client_ID, Bond_Type, Total_Amount_TTC, Status
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order = cursor.fetchone()
            if not order:
                raise ValueError("Bon introuvable.")

            cursor.execute(
                """
                SELECT Invoice_ID,
                       COALESCE(Amount_Paid_Cash, 0.00) AS Amount_Paid_Cash,
                       COALESCE(Amount_Paid_Card, 0.00) AS Amount_Paid_Card,
                       COALESCE(Amount_Paid_Wallet, 0.00) AS Amount_Paid_Wallet
                FROM Sales_Invoices
                WHERE Order_ID = %s AND Status != 'Cancelled'
                LIMIT 1
                FOR UPDATE
                """,
                (int(order_id),),
            )
            inv = cursor.fetchone()
            if not inv:
                raise ValueError("Aucune facture associée à ce bon.")

            invoice_id = int(inv["Invoice_ID"])
            total_ttc = Decimal(str(order.get("Total_Amount_TTC") or "0.00")).quantize(Decimal("0.01"))
            bond_type = str(order.get("Bond_Type") or "BON_VERSEMENT").upper()
            init_cash_card = (
                Decimal(str(inv.get("Amount_Paid_Cash") or "0.00"))
                + Decimal(str(inv.get("Amount_Paid_Card") or "0.00"))
            ).quantize(Decimal("0.01"))
            init_wallet = Decimal(str(inv.get("Amount_Paid_Wallet") or "0.00")).quantize(Decimal("0.01"))

            cursor.execute(
                "SELECT COALESCE(SUM(Amount), 0.00) AS Sub_Total FROM Client_Payments WHERE Invoice_ID = %s",
                (invoice_id,),
            )
            sub_total = Decimal(str((cursor.fetchone() or {}).get("Sub_Total") or "0.00")).quantize(Decimal("0.01"))

            if etype == "CLIENT_PAYMENT":
                if not payment_id:
                    raise ValueError("Identifiant de paiement manquant.")
                cursor.execute(
                    "SELECT Payment_ID, Amount FROM Client_Payments WHERE Payment_ID = %s AND Invoice_ID = %s FOR UPDATE",
                    (int(payment_id), invoice_id),
                )
                target = cursor.fetchone()
                if not target:
                    raise ValueError("Paiement introuvable pour ce bon.")
                old_amt = Decimal(str(target.get("Amount") or "0.00")).quantize(Decimal("0.01"))
                other_paid = (init_cash_card + init_wallet + sub_total - old_amt).quantize(Decimal("0.01"))
                new_applied = new_dec
                cp_method = norm_method if norm_method in ("Espèce", "Chèque", "Virement", "Versement", "Autre") else "Espèce"
                cursor.execute(
                    """
                    UPDATE Client_Payments
                    SET Amount = %s, Payment_Method = %s, Payment_Date = %s, Notes = %s
                    WHERE Payment_ID = %s
                    """,
                    (new_applied, cp_method, pay_date_str, note_clean, int(payment_id)),
                )
                delta = (new_applied - old_amt).quantize(Decimal("0.01"))
                new_rem = max(Decimal("0.00"), (total_ttc - (other_paid + new_applied)).quantize(Decimal("0.01")))
                inv_status = "Paid" if new_rem <= Decimal("0.00") else "Partial"
                cursor.execute(
                    "UPDATE Sales_Invoices SET Amount_Remaining_Credit = %s, Status = %s WHERE Invoice_ID = %s",
                    (new_rem, inv_status, invoice_id),
                )
            elif etype == "INVOICE_INITIAL":
                old_amt = init_cash_card
                other_paid = (init_wallet + sub_total).quantize(Decimal("0.01"))
                new_applied = new_dec
                paid_cash_col = new_applied if norm_method in ("Cash", "Espèce") else Decimal("0.00")
                paid_card_col = new_applied if norm_method not in ("Cash", "Espèce") else Decimal("0.00")
                delta = (new_applied - old_amt).quantize(Decimal("0.01"))
                new_rem = max(Decimal("0.00"), (total_ttc - (other_paid + new_applied)).quantize(Decimal("0.01")))
                inv_status = "Paid" if new_rem <= Decimal("0.00") else "Partial"
                cursor.execute(
                    """
                    UPDATE Sales_Invoices
                    SET Amount_Paid_Cash = %s,
                        Amount_Paid_Card = %s,
                        Payment_Method = %s,
                        Amount_Remaining_Credit = %s,
                        Status = %s
                    WHERE Invoice_ID = %s
                    """,
                    (paid_cash_col, paid_card_col, norm_method, new_rem, inv_status, invoice_id),
                )
            else:
                raise ValueError("Ce type de paiement ne peut pas être modifié.")

            if bond_type != "BON_LIVRAISON" and delta != Decimal("0.00"):
                cursor.execute(
                    "UPDATE Clients SET Current_Debt = GREATEST(0.00, COALESCE(Current_Debt, 0.00) - %s) WHERE Client_ID = %s",
                    (delta, int(order["Client_ID"])),
                )

            self.log_bon_event(
                cursor,
                order_id=int(order_id),
                order_number=order.get("Order_Number"),
                event_type="PAYMENT_UPDATED",
                old_value=f"{old_amt} DA",
                new_value=f"{new_applied} DA ({norm_method})",
                summary=f"Paiement modifié : {old_amt} DA -> {new_applied} DA",
                user_id=user_id,
            )

            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "invoice_id": invoice_id,
                "new_amount": float(new_applied),
                "remaining_amount": float(new_rem),
                "status": inv_status,
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error updating payment on bon #{order_id}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def delete_bon_payment(self, order_id: int, payment_id: int, user_id: int = 1) -> Dict[str, Any]:
        """Deletes a subsequent Client_Payments installment from a Bon and restores remaining balance."""
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Order_ID, Order_Number, Client_ID, Bond_Type, Total_Amount_TTC
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order = cursor.fetchone()
            if not order:
                raise ValueError("Bon introuvable.")

            cursor.execute(
                """
                SELECT Invoice_ID,
                       COALESCE(Amount_Paid_Cash, 0.00) AS Amount_Paid_Cash,
                       COALESCE(Amount_Paid_Card, 0.00) AS Amount_Paid_Card,
                       COALESCE(Amount_Paid_Wallet, 0.00) AS Amount_Paid_Wallet
                FROM Sales_Invoices
                WHERE Order_ID = %s AND Status != 'Cancelled'
                LIMIT 1
                FOR UPDATE
                """,
                (int(order_id),),
            )
            inv = cursor.fetchone()
            if not inv:
                raise ValueError("Facture associée introuvable.")
            invoice_id = int(inv["Invoice_ID"])

            cursor.execute(
                "SELECT Payment_ID, Amount FROM Client_Payments WHERE Payment_ID = %s AND Invoice_ID = %s FOR UPDATE",
                (int(payment_id), invoice_id),
            )
            target = cursor.fetchone()
            if not target:
                raise ValueError("Paiement introuvable.")

            old_amt = Decimal(str(target.get("Amount") or "0.00")).quantize(Decimal("0.01"))
            cursor.execute("DELETE FROM Client_Payments WHERE Payment_ID = %s", (int(payment_id),))

            cursor.execute(
                "SELECT COALESCE(SUM(Amount), 0.00) AS Sub_Total FROM Client_Payments WHERE Invoice_ID = %s",
                (invoice_id,),
            )
            sub_total = Decimal(str((cursor.fetchone() or {}).get("Sub_Total") or "0.00")).quantize(Decimal("0.01"))
            init_paid = (
                Decimal(str(inv.get("Amount_Paid_Cash") or "0.00"))
                + Decimal(str(inv.get("Amount_Paid_Card") or "0.00"))
                + Decimal(str(inv.get("Amount_Paid_Wallet") or "0.00"))
            ).quantize(Decimal("0.01"))
            total_ttc = Decimal(str(order.get("Total_Amount_TTC") or "0.00")).quantize(Decimal("0.01"))
            new_rem = max(Decimal("0.00"), (total_ttc - init_paid - sub_total).quantize(Decimal("0.01")))
            inv_status = "Paid" if new_rem <= Decimal("0.00") else "Partial"

            cursor.execute(
                "UPDATE Sales_Invoices SET Amount_Remaining_Credit = %s, Status = %s WHERE Invoice_ID = %s",
                (new_rem, inv_status, invoice_id),
            )

            bond_type = str(order.get("Bond_Type") or "BON_VERSEMENT").upper()
            if bond_type != "BON_LIVRAISON" and old_amt > Decimal("0.00"):
                cursor.execute(
                    "UPDATE Clients SET Current_Debt = COALESCE(Current_Debt, 0.00) + %s WHERE Client_ID = %s",
                    (old_amt, int(order["Client_ID"])),
                )

            self.log_bon_event(
                cursor,
                order_id=int(order_id),
                order_number=order.get("Order_Number"),
                event_type="PAYMENT_DELETED",
                old_value=f"{old_amt} DA",
                new_value=f"Reste: {new_rem} DA",
                summary=f"Paiement supprimé : -{old_amt} DA",
                user_id=user_id,
            )

            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "deleted_payment_id": int(payment_id),
                "remaining_amount": float(new_rem),
                "status": inv_status,
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error deleting payment #{payment_id} on bon #{order_id}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def record_bon_money_adjustment(
        self,
        order_id: int,
        user_id: int = 1,
        action: str = "REFUND_CAISSE",
        amount: Optional[Decimal] = None,
        payment_method: str = "Cash",
        reason: str = "",
        cash_session_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Explicitly settles or returns money from an active Bon without blocking stock edits:
        - action='REFUND_CAISSE': Records cash-out refund in Treasury_Movements + POS_Cash_Sessions
          and inserts an offsetting negative entry in Client_Payments.
        - action='CLIENT_AVOIR': Credits Client_Wallets (non-cash Avoir) and inserts an offsetting
          negative entry in Client_Payments.
        - action='NONE': Records that user deferred the surplus movement.
        """
        act = str(action or "NONE").strip().upper()
        if act == "NONE":
            return {"success": True, "order_id": int(order_id), "action": "NONE", "amount": 0.0}
        if act not in ("REFUND_CAISSE", "CLIENT_AVOIR"):
            raise ValueError(f"Action financière invalide : {action}")

        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Order_ID, Order_Number, Client_ID, Bond_Type, Total_Amount_TTC, Status
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order = cursor.fetchone()
            if not order:
                raise ValueError("Bon introuvable.")
            order_num = str(order.get("Order_Number") or f"#{order_id}")
            client_id = int(order.get("Client_ID") or 0)
            total_ttc = Decimal(str(order.get("Total_Amount_TTC") or "0.00")).quantize(Decimal("0.01"))

            cursor.execute(
                """
                SELECT Invoice_ID, Invoice_No, Cash_Session_ID,
                       COALESCE(Amount_Paid_Cash, 0.00) AS Amount_Paid_Cash,
                       COALESCE(Amount_Paid_Card, 0.00) AS Amount_Paid_Card,
                       COALESCE(Amount_Paid_Wallet, 0.00) AS Amount_Paid_Wallet,
                       COALESCE(Amount_Remaining_Credit, 0.00) AS Amount_Remaining_Credit
                FROM Sales_Invoices
                WHERE Order_ID = %s AND Status != 'Cancelled'
                ORDER BY Invoice_ID DESC
                LIMIT 1
                FOR UPDATE
                """,
                (int(order_id),),
            )
            inv = cursor.fetchone()
            if not inv:
                raise ValueError("Aucun règlement enregistré sur ce bon.")
            invoice_id = int(inv["Invoice_ID"])

            cursor.execute(
                "SELECT COALESCE(SUM(Amount), 0.00) AS SubTotal FROM Client_Payments WHERE Invoice_ID = %s",
                (invoice_id,),
            )
            sub_paid = Decimal(str((cursor.fetchone() or {}).get("SubTotal") or "0.00")).quantize(Decimal("0.01"))
            init_paid = (
                Decimal(str(inv.get("Amount_Paid_Cash") or "0.00"))
                + Decimal(str(inv.get("Amount_Paid_Card") or "0.00"))
                + Decimal(str(inv.get("Amount_Paid_Wallet") or "0.00"))
            ).quantize(Decimal("0.01"))
            total_paid = (init_paid + sub_paid).quantize(Decimal("0.01"))
            surplus_avail = max(Decimal("0.00"), (total_paid - total_ttc).quantize(Decimal("0.01")))

            if amount is None:
                adj_dec = surplus_avail if surplus_avail > Decimal("0.00") else total_paid
            else:
                adj_dec = Decimal(str(amount or "0.00")).quantize(Decimal("0.01"))

            if adj_dec <= Decimal("0.00"):
                raise ValueError("Le montant de l'opération doit être supérieur à 0 DA.")
            if adj_dec > total_paid + Decimal("0.01"):
                raise ValueError(
                    f"Montant demandé ({adj_dec} DA) supérieur au total encaissé ({total_paid} DA)."
                )
            adj_dec = min(adj_dec, total_paid).quantize(Decimal("0.01"))

            reason_clean = (reason or "").strip()
            cp_method = "Espèce" if act == "REFUND_CAISSE" else "Autre"
            ref_prefix = "REMB" if act == "REFUND_CAISSE" else "AVOIR"
            ref_code = f"{ref_prefix}-{order_id}-{int(datetime.now().timestamp())}"
            note_txt = (
                f"Remboursement Caisse ({reason_clean or order_num})"
                if act == "REFUND_CAISSE"
                else f"Transfert vers Avoir Client ({reason_clean or order_num})"
            )

            cursor.execute(
                """
                INSERT INTO Client_Payments (
                    Client_ID, Invoice_ID, Payment_Date, Amount,
                    Payment_Method, Reference, Notes, Created_By
                ) VALUES (%s, %s, CURDATE(), %s, %s, %s, %s, %s)
                """,
                (
                    client_id,
                    invoice_id,
                    -adj_dec,
                    cp_method,
                    ref_code,
                    note_txt,
                    int(user_id or 1),
                ),
            )

            new_total_paid = max(Decimal("0.00"), (total_paid - adj_dec).quantize(Decimal("0.01")))
            old_rem = Decimal(str(inv.get("Amount_Remaining_Credit") or "0.00")).quantize(Decimal("0.01"))
            new_rem = max(Decimal("0.00"), (total_ttc - new_total_paid).quantize(Decimal("0.01")))
            new_surplus = max(Decimal("0.00"), (new_total_paid - total_ttc).quantize(Decimal("0.01")))
            inv_status = "Paid" if new_rem <= Decimal("0.00") else ("Partial" if new_total_paid > Decimal("0.00") else "Validated")

            cursor.execute(
                "UPDATE Sales_Invoices SET Amount_Remaining_Credit = %s, Status = %s, Updated_At = NOW() WHERE Invoice_ID = %s",
                (new_rem, inv_status, invoice_id),
            )

            if str(order.get("Bond_Type") or "").upper() != "BON_LIVRAISON":
                debt_delta = (new_rem - old_rem).quantize(Decimal("0.01"))
                if debt_delta != Decimal("0.00") and client_id > 0:
                    cursor.execute(
                        "UPDATE Clients SET Current_Debt = GREATEST(0.00, COALESCE(Current_Debt, 0.00) + %s) WHERE Client_ID = %s",
                        (debt_delta, client_id),
                    )

            if act == "REFUND_CAISSE":
                resolved_cs = self._resolve_cash_session_id(cursor, cash_session_id or inv.get("Cash_Session_ID"))
                if resolved_cs:
                    cursor.execute(
                        "UPDATE POS_Cash_Sessions SET Expected_Cash = COALESCE(Expected_Cash, 0.00) - %s WHERE Cash_Session_ID = %s",
                        (adj_dec, int(resolved_cs)),
                    )
                tr_code, _, _ = next_sequential_code(cursor, "Treasury_Movements", "Movement_Code", "TR-OUT")
                norm_pm = self._normalize_bon_payment_method(payment_method, cursor)
                cursor.execute(
                    """
                    INSERT INTO Treasury_Movements (
                        Movement_Code, Direction, Operation_Type, Payment_Method,
                        Amount, Category, Reason, Reference, Notes, Movement_Date, Created_By
                    ) VALUES (%s, 'OUT', 'REFUND', %s, %s, %s, %s, %s, %s, NOW(), %s)
                    """,
                    (
                        tr_code,
                        norm_pm,
                        adj_dec,
                        "Remboursement",
                        f"Remboursement sur Bon {order_num}" + (f" ({reason_clean})" if reason_clean else ""),
                        order_num[:120],
                        f"Ajustement manuel par User#{int(user_id or 1)}",
                        int(user_id or 1),
                    ),
                )
                self.log_bon_event(
                    cursor,
                    order_id=int(order_id),
                    order_number=order_num,
                    event_type="REFUND_CAISSE",
                    old_value=f"Encaissé: {total_paid} DA",
                    new_value=f"-{adj_dec} DA | Encaissé: {new_total_paid} DA",
                    summary=f"Remboursement Caisse : {adj_dec} DA ({norm_pm})",
                    user_id=user_id,
                )
            elif act == "CLIENT_AVOIR":
                if client_id <= 0:
                    raise ValueError("Impossible d'accorder un Avoir à un client inconnu.")
                wallet = self._get_or_create_wallet_locked(cursor, client_id)
                bal_before = wallet["Current_Balance"]
                bal_after = (bal_before + adj_dec).quantize(Decimal("0.01"))
                real_after = (wallet["Real_Deposit_Balance"] + adj_dec).quantize(Decimal("0.01"))
                cursor.execute(
                    "UPDATE Client_Wallets SET Current_Balance = %s, Real_Deposit_Balance = %s WHERE Wallet_ID = %s",
                    (bal_after, real_after, wallet["Wallet_ID"]),
                )
                cursor.execute(
                    """
                    INSERT INTO Client_Wallet_Transactions (
                        Wallet_ID, Client_ID, Transaction_Type, Amount,
                        Balance_Before, Balance_After, Source_Document_Type,
                        Source_Document_ID, Authorized_By_User_ID,
                        Affects_Physical_Caisse, Transaction_Notes
                    ) VALUES (%s, %s, 'ADMIN_ADJUSTMENT', %s, %s, %s, 'SALES_INVOICE', %s, %s, FALSE, %s)
                    """,
                    (
                        wallet["Wallet_ID"],
                        client_id,
                        adj_dec,
                        bal_before,
                        bal_after,
                        invoice_id,
                        int(user_id or 1),
                        f"Avoir suite modification Bon {order_num}",
                    ),
                )
                self.log_bon_event(
                    cursor,
                    order_id=int(order_id),
                    order_number=order_num,
                    event_type="TRANSFERRED_TO_AVOIR",
                    old_value=f"Solde client: {bal_before} DA",
                    new_value=f"+{adj_dec} DA Avoir | Solde client: {bal_after} DA",
                    summary=f"Surplus {adj_dec} DA transféré vers Avoir Client",
                    user_id=user_id,
                )

            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "action": act,
                "amount": float(adj_dec),
                "total_paid": float(new_total_paid),
                "remaining_amount": float(new_rem),
                "surplus": float(new_surplus),
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error recording money adjustment on bon #{order_id}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    @staticmethod
    def _insert_return_stock_log_locked(
        cursor,
        product_id: int,
        batch_id: Optional[int],
        movement_type: str,
        qty_change: int,
        notes: str,
        user_id: int,
    ) -> None:
        """Records a stock return or defective return movement into Stock_Movement_Log."""
        try:
            cursor.execute(
                "SELECT COALESCE(SUM(Quantity_Current), 0) AS Total_Stock FROM Inventory_Batches WHERE Product_ID = %s",
                (int(product_id),),
            )
            stk_after = int((cursor.fetchone() or {}).get("Total_Stock") or 0)
            cursor.execute(
                """
                INSERT INTO Stock_Movement_Log (
                    Product_ID, Batch_ID, Movement_Type, Qty_Change, Unit_Used,
                    Notes, User_ID, Transaction_Date, Stock_After
                ) VALUES (%s, %s, %s, %s, 'Pièce', %s, %s, NOW(), %s)
                """,
                (int(product_id), batch_id, movement_type, int(qty_change), notes, int(user_id or 1), stk_after),
            )
        except Exception as log_err:
            logger.debug(f"Stock_Movement_Log return log skipped: {log_err}")

    def cancel_or_delete_bon_unified(
        self,
        order_id: int,
        user_id: int = 1,
        money_action: str = "NONE",
        refund_method: str = "Cash",
        reason: str = "",
        return_condition: str = "GOOD",
    ) -> Dict[str, Any]:
        """
        Soft-deletes (Status = 'CANCELLED') any Bon regardless of state (no Admin PIN needed):
        - Restores dispatched serials & units to physical stock ('IN_STOCK' when return_condition='GOOD'),
          or marks serials 'SCRAPPED' & logs 'Waste' without incrementing sellable stock when 'DEFECTIVE'.
        - Releases all remaining un-dispatched theoretical reservations.
        - Reverses client debt related to unpaid invoice balances.
        - Handles already-paid funds strictly per user choice:
          'REFUND_CAISSE' (Treasury OUT + cash session decrement),
          'CLIENT_AVOIR' (credit Client_Wallets without cash-out), or
          'NONE' (cancel without touching Caisse / Avoir now).
        - Logs full audit trail in Bon_History_Log and Stock_Movement_Log.
        """
        act = str(money_action or "NONE").strip().upper()
        if act not in ("NONE", "REFUND_CAISSE", "CLIENT_AVOIR"):
            act = "NONE"
        ret_cond = "DEFECTIVE" if str(return_condition or "GOOD").strip().upper() == "DEFECTIVE" else "GOOD"
        reason_clean = str(reason or "").strip() or "Suppression du bon"
        actor_uid = int(user_id or 1)

        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._safe_start_transaction(conn)
            cursor.execute(
                """
                SELECT Order_ID, Order_Number, Client_ID, Bond_Type, Total_Amount_TTC, Status
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order = cursor.fetchone()
            if not order:
                raise ValueError(f"Bon #{order_id} introuvable.")
            if str(order.get("Status") or "").upper() == "CANCELLED":
                raise ValueError("Ce bon est déjà annulé/supprimé.")

            order_num = str(order.get("Order_Number") or f"#{order_id}")
            client_id = int(order.get("Client_ID") or 0)
            old_status = str(order.get("Status") or "")

            # 1. Inspect active invoices
            cursor.execute(
                """
                SELECT Invoice_ID, Invoice_No, Cash_Session_ID,
                       COALESCE(Amount_Paid_Cash, 0.00) AS Amount_Paid_Cash,
                       COALESCE(Amount_Paid_Card, 0.00) AS Amount_Paid_Card,
                       COALESCE(Amount_Paid_Wallet, 0.00) AS Amount_Paid_Wallet,
                       COALESCE(Amount_Remaining_Credit, 0.00) AS Amount_Remaining_Credit
                FROM Sales_Invoices
                WHERE Order_ID = %s AND Status != 'Cancelled'
                FOR UPDATE
                """,
                (int(order_id),),
            )
            invoices = cursor.fetchall() or []
            inv_ids = [int(r["Invoice_ID"]) for r in invoices]

            # 2. Return dispatched serials + physical stock
            returned_serial_counts: Dict[int, int] = {}
            returned_units = 0
            if inv_ids:
                placeholders = ", ".join(["%s"] * len(inv_ids))
                cursor.execute(
                    f"""
                    SELECT Serial_ID, Serial_Number, Product_ID, Batch_ID
                    FROM Product_Serials
                    WHERE Original_Sales_Invoice_ID IN ({placeholders})
                      AND Status = 'SOLD_DISPATCHED'
                    FOR UPDATE
                    """,
                    tuple(inv_ids),
                )
                for s_row in (cursor.fetchall() or []):
                    pid = int(s_row["Product_ID"])
                    bid = int(s_row["Batch_ID"])
                    if ret_cond == "DEFECTIVE":
                        cursor.execute(
                            "UPDATE Product_Serials SET Status = 'SCRAPPED', Original_Sales_Invoice_ID = NULL WHERE Serial_ID = %s",
                            (s_row["Serial_ID"],),
                        )
                        self._insert_return_stock_log_locked(
                            cursor, pid, bid, "Waste", 0,
                            f"Suppression Bon {order_num} - Retour défectueux S/N: {s_row.get('Serial_Number') or ''} ({reason_clean})",
                            actor_uid,
                        )
                    else:
                        cursor.execute(
                            "UPDATE Product_Serials SET Status = 'IN_STOCK', Original_Sales_Invoice_ID = NULL WHERE Serial_ID = %s",
                            (s_row["Serial_ID"],),
                        )
                        cursor.execute(
                            "UPDATE Inventory_Batches SET Quantity_Current = Quantity_Current + 1 WHERE Batch_ID = %s",
                            (bid,),
                        )
                        self._insert_return_stock_log_locked(
                            cursor, pid, bid, "Sale_Return", 1,
                            f"Suppression Bon {order_num} - Retour S/N: {s_row.get('Serial_Number') or ''}",
                            actor_uid,
                        )
                    returned_serial_counts[pid] = returned_serial_counts.get(pid, 0) + 1
                    returned_units += 1

            cursor.execute(
                """
                SELECT Line_ID, Product_ID, Quantity_Ordered,
                       COALESCE(Quantity_Dispatched, 0) AS Quantity_Dispatched,
                       COALESCE(Fulfillment_Source, 'TAHER') AS Fulfillment_Source
                FROM Sales_Order_Lines_Theoretical
                WHERE Order_ID = %s
                """,
                (int(order_id),),
            )
            had_jijel_pull = False
            for line in (cursor.fetchall() or []):
                line_src = str(line.get("Fulfillment_Source") or "TAHER").strip().upper()
                if line_src != "TAHER":
                    # External-source items (محل جيجل كنيوة / مخزن بوشرقة) never touched Taher stock or reservations!
                    if line_src == "JIJEL_CASINO":
                        had_jijel_pull = True
                    continue
                pid = int(line["Product_ID"])
                q_ord = int(line.get("Quantity_Ordered") or 0)
                q_disp = int(line.get("Quantity_Dispatched") or 0)
                unrestored_disp = max(0, q_disp - returned_serial_counts.get(pid, 0))
                if unrestored_disp > 0:
                    cursor.execute(
                        """
                        SELECT Batch_ID FROM Inventory_Batches
                        WHERE Product_ID = %s
                        ORDER BY Batch_ID DESC
                        LIMIT 1
                        FOR UPDATE
                        """,
                        (pid,),
                    )
                    b_row = cursor.fetchone()
                    bid = int(b_row["Batch_ID"]) if b_row else None
                    if ret_cond == "DEFECTIVE":
                        self._insert_return_stock_log_locked(
                            cursor, pid, bid, "Waste", 0,
                            f"Suppression Bon {order_num} - Retour défectueux ({unrestored_disp} u.) ({reason_clean})",
                            actor_uid,
                        )
                    else:
                        if bid:
                            cursor.execute(
                                "UPDATE Inventory_Batches SET Quantity_Current = Quantity_Current + %s WHERE Batch_ID = %s",
                                (unrestored_disp, bid),
                            )
                        self._insert_return_stock_log_locked(
                            cursor, pid, bid, "Sale_Return", unrestored_disp,
                            f"Suppression Bon {order_num} - Retour stock",
                            actor_uid,
                        )
                    returned_units += unrestored_disp

                rem_reserved = max(0, q_ord - q_disp)
                if rem_reserved > 0:
                    cursor.execute(
                        """
                        SELECT Batch_ID, COALESCE(Theoretical_Reserved_Qty, 0) AS Theoretical_Reserved_Qty
                        FROM Inventory_Batches
                        WHERE Product_ID = %s AND Theoretical_Reserved_Qty > 0
                        ORDER BY Batch_ID DESC
                        FOR UPDATE
                        """,
                        (pid,),
                    )
                    for b in (cursor.fetchall() or []):
                        alloc = min(rem_reserved, int(b["Theoretical_Reserved_Qty"]))
                        cursor.execute(
                            "UPDATE Inventory_Batches SET Theoretical_Reserved_Qty = GREATEST(0, Theoretical_Reserved_Qty - %s) WHERE Batch_ID = %s",
                            (alloc, b["Batch_ID"]),
                        )
                        rem_reserved -= alloc
                        if rem_reserved <= 0:
                            break

            # Mark any auto-logged Magasin Jijel pull for this cancelled order as [ANNULÉ] so JijelBalance stays accurate
            if had_jijel_pull:
                try:
                    cursor.execute(
                        """
                        UPDATE Reception_Log r
                        JOIN Suppliers s ON r.Supplier_ID = s.Supplier_ID
                        SET r.Variance_Notes = CONCAT('[ANNULÉ] ', COALESCE(r.Variance_Notes, '')),
                            r.Status = 'Variance Detected'
                        WHERE (LOWER(TRIM(s.Supplier_Name)) = 'magasin jijel' OR s.Supplier_Name LIKE '%جيجل%')
                          AND r.Supplier_Invoice_Ref = %s
                          AND COALESCE(r.Variance_Notes, '') NOT LIKE '%[ANNULÉ]%'
                        """,
                        (order_num,),
                    )
                except Exception as j_err:
                    logger.warning(f"Could not mark Jijel Reception_Log pull cancelled for {order_num}: {j_err}")

            # 3. Compute paid & debt totals and cancel invoices
            total_paid_cash_card = Decimal("0.00")
            total_paid_wallet = Decimal("0.00")
            total_rem_debt = Decimal("0.00")
            last_cs_id = None
            for inv in invoices:
                inv_id = int(inv["Invoice_ID"])
                if inv.get("Cash_Session_ID"):
                    last_cs_id = int(inv["Cash_Session_ID"])
                paid_cash = Decimal(str(inv.get("Amount_Paid_Cash") or "0.00")).quantize(Decimal("0.01"))
                paid_card = Decimal(str(inv.get("Amount_Paid_Card") or "0.00")).quantize(Decimal("0.01"))
                paid_wallet = Decimal(str(inv.get("Amount_Paid_Wallet") or "0.00")).quantize(Decimal("0.01"))
                total_rem_debt += Decimal(str(inv.get("Amount_Remaining_Credit") or "0.00")).quantize(Decimal("0.01"))

                cursor.execute(
                    "SELECT COALESCE(SUM(Amount), 0.00) AS SubTotal FROM Client_Payments WHERE Invoice_ID = %s",
                    (inv_id,),
                )
                sub_paid = Decimal(str((cursor.fetchone() or {}).get("SubTotal") or "0.00")).quantize(Decimal("0.01"))
                total_paid_cash_card += paid_cash + paid_card + sub_paid
                total_paid_wallet += paid_wallet
                cursor.execute("UPDATE Sales_Invoices SET Status = 'Cancelled' WHERE Invoice_ID = %s", (inv_id,))

            if total_rem_debt > Decimal("0.00") and client_id > 0 and str(order.get("Bond_Type") or "").upper() != "BON_LIVRAISON":
                cursor.execute(
                    "UPDATE Clients SET Current_Debt = GREATEST(0.00, COALESCE(Current_Debt, 0.00) - %s) WHERE Client_ID = %s",
                    (total_rem_debt, client_id),
                )

            total_paid_all = max(Decimal("0.00"), (total_paid_cash_card + total_paid_wallet).quantize(Decimal("0.01")))
            handled_amount = Decimal("0.00")
            if total_paid_all > Decimal("0.00"):
                if act == "REFUND_CAISSE":
                    handled_amount = total_paid_all
                    norm_pm = self._normalize_bon_payment_method(refund_method, cursor)
                    _pm_low = str(norm_pm or "").strip().lower()
                    _is_cash_refund = any(k in _pm_low for k in ("cash", "esp", "كاش", "نقد", "صندوق")) or not _pm_low
                    if _is_cash_refund:
                        resolved_cs = self._resolve_cash_session_id(cursor, last_cs_id)
                        if resolved_cs:
                            cursor.execute(
                                "UPDATE POS_Cash_Sessions SET Expected_Cash = COALESCE(Expected_Cash, 0.00) - %s WHERE Cash_Session_ID = %s",
                                (handled_amount, int(resolved_cs)),
                            )
                    tr_code, _, _ = next_sequential_code(cursor, "Treasury_Movements", "Movement_Code", "TR-OUT")
                    cursor.execute(
                        """
                        INSERT INTO Treasury_Movements (
                            Movement_Code, Direction, Operation_Type, Payment_Method,
                            Amount, Category, Reason, Reference, Notes, Movement_Date, Created_By
                        ) VALUES (%s, 'OUT', 'REFUND', %s, %s, %s, %s, %s, %s, NOW(), %s)
                        """,
                        (
                            tr_code,
                            norm_pm,
                            handled_amount,
                            "Remboursement",
                            f"Annulation & Remboursement {order_num} ({reason_clean})"[:255],
                            order_num[:120],
                            f"Suppression unifiée par User#{actor_uid}",
                            actor_uid,
                        ),
                    )
                elif act == "CLIENT_AVOIR" and client_id > 0:
                    handled_amount = total_paid_all
                    wallet = self._get_or_create_wallet_locked(cursor, client_id)
                    bal_before = wallet["Current_Balance"]
                    bal_after = (bal_before + handled_amount).quantize(Decimal("0.01"))
                    real_after = (wallet["Real_Deposit_Balance"] + handled_amount).quantize(Decimal("0.01"))
                    cursor.execute(
                        "UPDATE Client_Wallets SET Current_Balance = %s, Real_Deposit_Balance = %s WHERE Wallet_ID = %s",
                        (bal_after, real_after, wallet["Wallet_ID"]),
                    )
                    cursor.execute(
                        """
                        INSERT INTO Client_Wallet_Transactions (
                            Wallet_ID, Client_ID, Transaction_Type, Amount,
                            Balance_Before, Balance_After, Source_Document_Type,
                            Source_Document_ID, Authorized_By_User_ID,
                            Affects_Physical_Caisse, Transaction_Notes
                        ) VALUES (%s, %s, 'ADMIN_ADJUSTMENT', %s, %s, %s, 'MANUAL_OVERRIDE', %s, %s, FALSE, %s)
                        """,
                        (
                            wallet["Wallet_ID"],
                            client_id,
                            handled_amount,
                            bal_before,
                            bal_after,
                            int(order_id),
                            actor_uid,
                            f"Avoir suite suppression Bon {order_num}",
                        ),
                    )

            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Status = 'CANCELLED', Cancellation_Reason = %s, Updated_At = NOW()
                WHERE Order_ID = %s
                """,
                (reason_clean[:255], int(order_id)),
            )

            self.log_bon_event(
                cursor,
                order_id=int(order_id),
                order_number=order_num,
                event_type="CANCELLED",
                old_value=f"{old_status} | Encaissé: {total_paid_all} DA",
                new_value=f"CANCELLED | Choix argent: {act} ({handled_amount} DA)",
                summary=f"Suppression du bon : retour stock {returned_units} u. • Argent: {act} ({handled_amount} DA) • {reason_clean}",
                user_id=actor_uid,
            )

            conn.commit()
            try:
                from database.money_audit_manager import log_money_event
                log_money_event(
                    "CANCELLATION",
                    f"إلغاء / حذف بون ({act})",
                    severity="ALERT" if float(handled_amount or 0) > 0 else "WARN",
                    ref_doc=order_num,
                    client_or_entity=f"Client #{client_id}",
                    amount_before=float(total_paid_all or 0),
                    amount_after=float(handled_amount or 0),
                    details=f"استرجاع: {returned_units} قطعة | السبب: {reason_clean}",
                    user_id=actor_uid,
                    db=self.db,
                )
            except Exception:
                pass
            return {
                "success": True,
                "order_id": int(order_id),
                "order_number": order_num,
                "status": "CANCELLED",
                "returned_units": returned_units,
                "money_action": act,
                "handled_amount": float(handled_amount),
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error unified-deleting bon #{order_id}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()


