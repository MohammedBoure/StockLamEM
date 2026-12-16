# database/bond_lifecycle_manager/_order_desk.py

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


class BondOrderDeskMixin:
    """Order Desk draft creation, edits, and listing."""

    def _ensure_delivery_details_schema(self, cursor) -> None:
        if getattr(self, "_delivery_schema_verified", False):
            return
        try:
            checks = [
                ("Delivery_Mode", "ALTER TABLE Sales_Orders_Theoretical ADD COLUMN Delivery_Mode VARCHAR(24) NULL DEFAULT 'NONE'"),
                ("Delivery_Cost_Payer", "ALTER TABLE Sales_Orders_Theoretical ADD COLUMN Delivery_Cost_Payer VARCHAR(24) NULL"),
                ("Delivery_Schedule_Type", "ALTER TABLE Sales_Orders_Theoretical ADD COLUMN Delivery_Schedule_Type VARCHAR(24) NULL"),
                ("Delivery_Requested_At", "ALTER TABLE Sales_Orders_Theoretical ADD COLUMN Delivery_Requested_At DATETIME NULL"),
            ]
            for col_name, alter_sql in checks:
                cursor.execute("SHOW COLUMNS FROM Sales_Orders_Theoretical LIKE %s", (col_name,))
                if not cursor.fetchone():
                    cursor.execute(alter_sql)
            self._delivery_schema_verified = True
        except Exception as err:
            logger.debug(f"_ensure_delivery_details_schema skipped: {err}")

    def create_sales_order_draft(
        self,
        client_id: int,
        order_desk_user_id: int,
        items: List[Dict[str, Any]],
        payment_method_requested: str = "CASH",
        bond_type: str = "BON_C",
        scanner_session_id: Optional[str] = None,
        delivery_address: Optional[str] = None,
        delivery_phone: Optional[str] = None,
        delivery_notes: Optional[str] = None,
        delivery_mode: Optional[str] = None,
        delivery_cost_payer: Optional[str] = None,
        delivery_schedule_type: Optional[str] = None,
        delivery_requested_at: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """
        Creates a theoretical order at the Order Desk (Bon C, Bon Crédit request, or Bon de Livraison).
        Reserves quantity theoretically at the batch level (Theoretical_Reserved_Qty) via SELECT ... FOR UPDATE.
        Zero physical serial numbers are reserved or bound at this stage.
        """
        if not items:
            raise ValueError("Cannot create an order with an empty items list.")

        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._ensure_bond_enum_schema(cursor, conn)
            self._ensure_delivery_details_schema(cursor)
            self._safe_start_transaction(conn)

            normalized_bond = (bond_type or "BON_C").strip().upper()
            if normalized_bond not in ("BON_C", "BON_CREDIT", "BON_LIVRAISON", "BON_VERSEMENT"):
                normalized_bond = "BON_C"

            valid_pay_methods = ("CASH", "CREDIT", "LIVRAISON_COD", "CARD", "WALLET_AVOIR", "MIXED", "VERSEMENT")
            default_pay_map = {
                "BON_C": "CASH",
                "BON_CREDIT": "CREDIT",
                "BON_LIVRAISON": "LIVRAISON_COD",
                "BON_VERSEMENT": "VERSEMENT",
            }
            norm_pay_req = str(payment_method_requested or "").strip().upper()
            if norm_pay_req not in valid_pay_methods:
                norm_pay_req = default_pay_map.get(normalized_bond, "CASH")

            prefix_map = {
                "BON_C": "1-PC",
                "BON_CREDIT": "2-CR",
                "BON_LIVRAISON": "3-PL",
                "BON_VERSEMENT": "4-VER",
            }
            prefix = prefix_map.get(normalized_bond, "1-PC")
            order_num, order_seq, order_yy = next_sequential_code(
                cursor,
                "Sales_Orders_Theoretical",
                "Order_Number",
                prefix,
            )

            items = self._expand_items_with_linked_companions(cursor, items)

            total_ttc = sum(
                (Decimal(str(item["unit_price_ttc"])) * int(item["quantity"])).quantize(Decimal("0.01"))
                for item in items
            )
            total_ht = (total_ttc / Decimal("1.19")).quantize(Decimal("0.01"))

            for _attempt in range(10):
                try:
                    cursor.execute(
                        """
                        INSERT INTO Sales_Orders_Theoretical (
                            Order_Number, Client_ID, Order_Desk_User_ID, Scanner_Session_ID,
                            Bond_Type, Total_Amount_HT, Total_Amount_TTC,
                            Status, Payment_Method_Requested,
                            Delivery_Address, Delivery_Phone, Delivery_Notes,
                            Delivery_Mode, Delivery_Cost_Payer, Delivery_Schedule_Type, Delivery_Requested_At
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'CONFIRMED_PENDING_PAYMENT', %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            order_num,
                            int(client_id),
                            int(order_desk_user_id),
                            scanner_session_id,
                            normalized_bond,
                            total_ht,
                            total_ttc,
                            norm_pay_req,
                            delivery_address,
                            delivery_phone,
                            delivery_notes,
                            "WITH_DELIVERY" if normalized_bond == "BON_LIVRAISON" else (delivery_mode or "WITHOUT_DELIVERY"),
                            delivery_cost_payer,
                            delivery_schedule_type,
                            delivery_requested_at,
                        ),
                    )
                    break
                except mysql.connector.Error as err:
                    if getattr(err, "errno", None) == 1062:
                        order_seq += 1
                        order_num = format_sequential_code(prefix, order_seq, year_2d=order_yy)
                        continue
                    raise
            order_id = cursor.lastrowid

            line_sql = """
                INSERT INTO Sales_Order_Lines_Theoretical (
                    Order_ID, Product_ID, Requested_Color, Quantity_Ordered,
                    Unit_Price_HT, Tax_Rate, Unit_Price_TTC, Line_Total_TTC
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """

            for item in items:
                prod_id = int(item["product_id"])
                req_qty = int(item["quantity"])
                if req_qty <= 0:
                    raise ValueError("Ordered quantity must be greater than zero.")
                p_ttc = Decimal(str(item["unit_price_ttc"])).quantize(Decimal("0.01"))
                raw_cost = item.get("purchase_price")
                if raw_cost is not None:
                    cost_floor = Decimal(str(raw_cost)).quantize(Decimal("0.01"))
                    if cost_floor > 0 and p_ttc < cost_floor:
                        raise ValueError(
                            f"Prix de vente refusé ({p_ttc} DA) : inférieur au prix d'achat réel ({cost_floor} DA)."
                        )
                p_ht = (p_ttc / Decimal("1.19")).quantize(Decimal("0.01"))
                line_ttc = (p_ttc * req_qty).quantize(Decimal("0.01"))
                req_color = item.get("color") or item.get("coloure")

                # Lock active batches with SELECT ... FOR UPDATE
                cursor.execute(
                    """
                    SELECT Batch_ID, Quantity_Current, COALESCE(Theoretical_Reserved_Qty, 0) AS Theoretical_Reserved_Qty
                    FROM Inventory_Batches
                    WHERE Product_ID = %s AND Status IN ('Available', 'ACTIVE')
                    ORDER BY Batch_ID ASC
                    FOR UPDATE
                    """,
                    (prod_id,),
                )
                batches = cursor.fetchall() or []

                total_phys = sum(int(b["Quantity_Current"] or 0) for b in batches)
                total_avail = sum(
                    int(b["Quantity_Current"]) - int(b.get("Theoretical_Reserved_Qty") or 0)
                    for b in batches
                )
                if total_phys <= 0 and total_avail < req_qty:
                    raise ValueError(
                        f"Insufficient theoretical stock for Product ID {prod_id}. "
                        f"Requested: {req_qty}, Available: {total_avail}"
                    )

                remaining_to_reserve = req_qty
                for b in batches:
                    batch_avail = int(b["Quantity_Current"]) - int(b.get("Theoretical_Reserved_Qty") or 0)
                    if batch_avail <= 0:
                        continue
                    alloc = min(remaining_to_reserve, batch_avail)
                    cursor.execute(
                        """
                        UPDATE Inventory_Batches
                        SET Theoretical_Reserved_Qty = COALESCE(Theoretical_Reserved_Qty, 0) + %s
                        WHERE Batch_ID = %s
                        """,
                        (alloc, b["Batch_ID"]),
                    )
                    remaining_to_reserve -= alloc
                    if remaining_to_reserve == 0:
                        break
                if remaining_to_reserve > 0 and batches:
                    target_batch = next((b for b in batches if int(b.get("Quantity_Current") or 0) > 0), batches[0])
                    cursor.execute(
                        """
                        UPDATE Inventory_Batches
                        SET Theoretical_Reserved_Qty = COALESCE(Theoretical_Reserved_Qty, 0) + %s
                        WHERE Batch_ID = %s
                        """,
                        (remaining_to_reserve, target_batch["Batch_ID"]),
                    )

                cursor.execute(
                    line_sql,
                    (order_id, prod_id, req_color, req_qty, p_ht, Decimal("19.00"), p_ttc, line_ttc),
                )

            conn.commit()
            return {
                "success": True,
                "order_id": order_id,
                "order_number": order_num,
                "bond_type": normalized_bond,
                "total_ttc": float(total_ttc),
                "scanner_session_id": scanner_session_id,
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Failed to create theoretical order draft: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def get_order_by_id(self, order_id: int) -> Optional[Dict[str, Any]]:
        """Fetches a single theoretical order with client metadata, invoice info, and product lines."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    """
                    SELECT
                        o.Order_ID, o.Order_Number, o.Client_ID, o.Order_Desk_User_ID,
                        COALESCE(c.Client_Name, 'Client Comptoir') AS Client_Name,
                        COALESCE(c.Phone, '') AS Client_Phone,
                        COALESCE(c.Address, '') AS Client_Address,
                        o.Bond_Type, o.Total_Amount_HT, o.Total_Amount_TTC,
                        o.Status, o.Payment_Method_Requested, o.Order_Date,
                        o.Delivery_Address, o.Delivery_Phone, o.Delivery_Notes,
                        o.Delivery_Mode, o.Delivery_Cost_Payer,
                        o.Delivery_Schedule_Type, o.Delivery_Requested_At,
                        o.Transporter_ID,
                        COALESCE(o.Transporter_Name, '') AS Transporter_Name,
                        COALESCE(o.Transporter_Phone, '') AS Transporter_Phone,
                        i.Invoice_ID, i.Invoice_No,
                        COALESCE(i.Amount_Paid_Cash, 0.00) + COALESCE(i.Amount_Paid_Wallet, 0.00) AS Amount_Paid_So_Far,
                        COALESCE(i.Amount_Remaining_Credit, o.Total_Amount_TTC) AS Amount_Remaining_Credit
                    FROM Sales_Orders_Theoretical o
                    LEFT JOIN Clients c ON o.Client_ID = c.Client_ID
                    LEFT JOIN Sales_Invoices i ON o.Order_ID = i.Order_ID AND i.Status != 'Cancelled'
                    WHERE o.Order_ID = %s
                    LIMIT 1
                    """,
                    (int(order_id),),
                )
                order = cursor.fetchone()
                if not order:
                    return None
                order["lines"] = self.get_order_lines(int(order_id))
                return order
        except Exception as err:
            logger.error(f"Error fetching order #{order_id}: {err}")
            return None

    def get_order_desk_bons(
        self,
        order_date: Optional[str] = None,
        user_id: Optional[int] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        include_all_dates: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Returns bons for the Order Desk.
        - Default: bons created today (or on `order_date`) PLUS all unclosed Bon de Livraison (BL).
        - With `date_from`/`date_to`: bons within the selected date range (including old bons).
        - With `include_all_dates=True`: all non-cancelled bons across all dates (up to 500).
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                params: List[Any] = []
                limit_val = 250

                if include_all_dates:
                    where_date = "1=1"
                    limit_val = 500
                elif date_from or date_to:
                    range_parts: List[str] = []
                    if date_from:
                        range_parts.append("DATE(o.Order_Date) >= %s")
                        params.append(date_from)
                    if date_to:
                        range_parts.append("DATE(o.Order_Date) <= %s")
                        params.append(date_to)
                    where_date = " AND ".join(range_parts)
                    limit_val = 500
                else:
                    if order_date:
                        date_cond = "DATE(o.Order_Date) = %s"
                        params.append(order_date)
                    else:
                        date_cond = "DATE(o.Order_Date) = CURDATE()"
                    where_date = f"""(
                          ({date_cond})
                          OR (o.Bond_Type = 'BON_LIVRAISON' AND o.Status NOT IN ('COMPLETED', 'CANCELLED'))
                      )"""

                user_cond = ""
                if user_id is not None:
                    user_cond = " AND (o.Order_Desk_User_ID = %s OR o.Bond_Type = 'BON_LIVRAISON')"
                    params.append(int(user_id))

                cursor.execute(
                    f"""
                    SELECT
                        o.Order_ID, o.Order_Number, o.Client_ID, o.Order_Desk_User_ID,
                        COALESCE(c.Client_Name, 'Client Comptoir') AS Client_Name,
                        COALESCE(c.Phone, '') AS Client_Phone,
                        o.Bond_Type, o.Total_Amount_HT, o.Total_Amount_TTC,
                        o.Status, o.Payment_Method_Requested, o.Order_Date,
                        o.Delivery_Address, o.Delivery_Phone, o.Delivery_Notes,
                        o.Delivery_Mode, o.Delivery_Cost_Payer,
                        o.Delivery_Schedule_Type, o.Delivery_Requested_At,
                        i.Invoice_ID, i.Invoice_No,
                        COALESCE(i.Amount_Paid_Cash, 0.00) + COALESCE(i.Amount_Paid_Wallet, 0.00) AS Amount_Paid_So_Far,
                        CASE
                            WHEN o.Status = 'COMPLETED' THEN 0.00
                            WHEN i.Invoice_ID IS NOT NULL THEN COALESCE(i.Amount_Remaining_Credit, 0.00)
                            ELSE o.Total_Amount_TTC
                        END AS Amount_Remaining_Credit
                    FROM Sales_Orders_Theoretical o
                    LEFT JOIN Clients c ON o.Client_ID = c.Client_ID
                    LEFT JOIN Sales_Invoices i ON o.Order_ID = i.Order_ID AND i.Status != 'Cancelled'
                    WHERE o.Status != 'CANCELLED'
                      AND {where_date}
                      {user_cond}
                    ORDER BY
                        CASE WHEN o.Bond_Type = 'BON_LIVRAISON' AND o.Status != 'COMPLETED' THEN 0 ELSE 1 END ASC,
                        o.Order_Date DESC, o.Order_ID DESC
                    LIMIT {limit_val}
                    """,
                    tuple(params),
                )
                orders = cursor.fetchall() or []
                for ord_item in orders:
                    ord_item["lines"] = self.get_order_lines(int(ord_item["Order_ID"]))
                return orders
        except Exception as err:
            logger.error(f"Error fetching Order Desk bons: {err}")
            return []

    def update_sales_order_draft(
        self,
        order_id: int,
        client_id: int,
        bond_type: str,
        items: List[Dict[str, Any]],
        delivery_address: Optional[str] = None,
        user_id: int = 1,
        delivery_mode: Optional[str] = None,
        delivery_cost_payer: Optional[str] = None,
        delivery_schedule_type: Optional[str] = None,
        delivery_requested_at: Optional[Any] = None,
        delivery_notes: Optional[str] = None,
        delivery_phone: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Atomically modifies an existing Order Desk bon (client, type, delivery address, and lines)
        as long as no physical serials have been dispatched yet and it is not paid/closed.
        Adjusts Theoretical_Reserved_Qty on Inventory_Batches accurately.
        """
        if not items:
            raise ValueError("Le bon doit contenir au moins un article.")

        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._ensure_bond_enum_schema(cursor, conn)
            self._ensure_delivery_details_schema(cursor)
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Order_ID, Order_Number, Client_ID, Bond_Type, Status
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order = cursor.fetchone()
            if not order:
                raise ValueError("Bon introuvable.")

            status = str(order.get("Status") or "")
            if status in ("COMPLETED", "CANCELLED", "DISPATCHED_PENDING_COD", "PARTIALLY_DISPATCHED"):
                raise ValueError(f"Modification impossible : ce bon est déjà expédié ou clôturé ({status}).")

            cursor.execute(
                """
                SELECT Line_ID, Product_ID, Quantity_Ordered, Quantity_Dispatched
                FROM Sales_Order_Lines_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            old_lines = cursor.fetchall() or []
            if any(int(l.get("Quantity_Dispatched") or 0) > 0 for l in old_lines):
                raise ValueError("Modification impossible : des articles ont déjà quitté le magasin.")

            cursor.execute(
                """
                SELECT Invoice_ID, Amount_Paid_Cash, Amount_Paid_Card, Amount_Paid_Wallet, Amount_Remaining_Credit
                FROM Sales_Invoices
                WHERE Order_ID = %s AND Status != 'Cancelled'
                FOR UPDATE
                """,
                (int(order_id),),
            )
            existing_inv = cursor.fetchone()
            if (
                status != "CONFIRMED_PENDING_PAYMENT"
                and order.get("Bond_Type") not in ("BON_LIVRAISON", "BON_VERSEMENT")
            ):
                raise ValueError("Ce bon a déjà été validé en Caisse et ne peut plus être modifié.")

            # 1. Release previous theoretical reservations
            for old_l in old_lines:
                old_pid = int(old_l["Product_ID"])
                old_qty = int(old_l["Quantity_Ordered"])
                if old_qty <= 0:
                    continue
                cursor.execute(
                    """
                    SELECT Batch_ID, COALESCE(Theoretical_Reserved_Qty, 0) AS Theoretical_Reserved_Qty
                    FROM Inventory_Batches
                    WHERE Product_ID = %s AND Theoretical_Reserved_Qty > 0
                    ORDER BY Batch_ID DESC
                    FOR UPDATE
                    """,
                    (old_pid,),
                )
                rel_rem = old_qty
                for b in cursor.fetchall() or []:
                    alloc = min(rel_rem, int(b["Theoretical_Reserved_Qty"]))
                    cursor.execute(
                        """
                        UPDATE Inventory_Batches
                        SET Theoretical_Reserved_Qty = GREATEST(0, Theoretical_Reserved_Qty - %s)
                        WHERE Batch_ID = %s
                        """,
                        (alloc, b["Batch_ID"]),
                    )
                    rel_rem -= alloc
                    if rel_rem <= 0:
                        break

            cursor.execute("DELETE FROM Sales_Order_Lines_Theoretical WHERE Order_ID = %s", (int(order_id),))

            # 2. Reserve new theoretical lines
            normalized_bond = (bond_type or order.get("Bond_Type") or "BON_C").strip().upper()
            if normalized_bond not in ("BON_C", "BON_CREDIT", "BON_LIVRAISON", "BON_VERSEMENT"):
                normalized_bond = "BON_C"
            if existing_inv and normalized_bond != order.get("Bond_Type"):
                normalized_bond = str(order.get("Bond_Type"))

            items = self._expand_items_with_linked_companions(cursor, items)

            total_ttc = sum(
                (Decimal(str(it["unit_price_ttc"])) * int(it["quantity"])).quantize(Decimal("0.01"))
                for it in items
            )
            total_ht = (total_ttc / Decimal("1.19")).quantize(Decimal("0.01"))

            line_sql = """
                INSERT INTO Sales_Order_Lines_Theoretical (
                    Order_ID, Product_ID, Requested_Color, Quantity_Ordered,
                    Unit_Price_HT, Tax_Rate, Unit_Price_TTC, Line_Total_TTC
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """
            for it in items:
                prod_id = int(it["product_id"])
                req_qty = int(it["quantity"])
                if req_qty <= 0:
                    raise ValueError("La quantité commandée doit être supérieure à zéro.")
                p_ttc = Decimal(str(it["unit_price_ttc"])).quantize(Decimal("0.01"))
                raw_cost = it.get("purchase_price")
                if raw_cost is not None:
                    cost_floor = Decimal(str(raw_cost)).quantize(Decimal("0.01"))
                    if cost_floor > 0 and p_ttc < cost_floor:
                        raise ValueError(
                            f"Prix de vente refusé ({p_ttc} DA) : inférieur au prix d'achat réel ({cost_floor} DA)."
                        )
                p_ht = (p_ttc / Decimal("1.19")).quantize(Decimal("0.01"))
                line_ttc = (p_ttc * req_qty).quantize(Decimal("0.01"))
                req_color = it.get("color") or it.get("coloure")

                cursor.execute(
                    """
                    SELECT Batch_ID, Quantity_Current, COALESCE(Theoretical_Reserved_Qty, 0) AS Theoretical_Reserved_Qty
                    FROM Inventory_Batches
                    WHERE Product_ID = %s AND Status IN ('Available', 'ACTIVE')
                    ORDER BY Batch_ID ASC
                    FOR UPDATE
                    """,
                    (prod_id,),
                )
                batches = cursor.fetchall() or []
                total_phys = sum(int(b["Quantity_Current"] or 0) for b in batches)
                total_avail = sum(
                    int(b["Quantity_Current"]) - int(b.get("Theoretical_Reserved_Qty") or 0)
                    for b in batches
                )
                if total_phys <= 0 and total_avail < req_qty:
                    raise ValueError(
                        f"Stock théorique insuffisant pour le produit #{prod_id} (Demandé: {req_qty}, Dispo: {total_avail})."
                    )

                rem_res = req_qty
                for b in batches:
                    b_avail = int(b["Quantity_Current"]) - int(b.get("Theoretical_Reserved_Qty") or 0)
                    if b_avail <= 0:
                        continue
                    alloc = min(rem_res, b_avail)
                    cursor.execute(
                        """
                        UPDATE Inventory_Batches
                        SET Theoretical_Reserved_Qty = COALESCE(Theoretical_Reserved_Qty, 0) + %s
                        WHERE Batch_ID = %s
                        """,
                        (alloc, b["Batch_ID"]),
                    )
                    rem_res -= alloc
                    if rem_res == 0:
                        break
                if rem_res > 0 and batches:
                    target_batch = next((b for b in batches if int(b.get("Quantity_Current") or 0) > 0), batches[0])
                    cursor.execute(
                        """
                        UPDATE Inventory_Batches
                        SET Theoretical_Reserved_Qty = COALESCE(Theoretical_Reserved_Qty, 0) + %s
                        WHERE Batch_ID = %s
                        """,
                        (rem_res, target_batch["Batch_ID"]),
                    )

                cursor.execute(
                    line_sql,
                    (int(order_id), prod_id, req_color, req_qty, p_ht, Decimal("19.00"), p_ttc, line_ttc),
                )

            pay_req_map = {
                "BON_C": "CASH",
                "BON_CREDIT": "CREDIT",
                "BON_LIVRAISON": "LIVRAISON_COD",
                "BON_VERSEMENT": "VERSEMENT",
            }
            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Client_ID = %s,
                    Bond_Type = %s,
                    Payment_Method_Requested = %s,
                    Total_Amount_HT = %s,
                    Total_Amount_TTC = %s,
                    Delivery_Address = %s,
                    Delivery_Phone = COALESCE(%s, Delivery_Phone),
                    Delivery_Mode = COALESCE(%s, Delivery_Mode),
                    Delivery_Cost_Payer = %s,
                    Delivery_Schedule_Type = %s,
                    Delivery_Requested_At = %s,
                    Delivery_Notes = COALESCE(%s, Delivery_Notes)
                WHERE Order_ID = %s
                """,
                (
                    int(client_id),
                    normalized_bond,
                    pay_req_map.get(normalized_bond, "CASH"),
                    total_ht,
                    total_ttc,
                    delivery_address,
                    delivery_phone,
                    "WITH_DELIVERY" if normalized_bond == "BON_LIVRAISON" else delivery_mode,
                    delivery_cost_payer,
                    delivery_schedule_type,
                    delivery_requested_at,
                    delivery_notes,
                    int(order_id),
                ),
            )

            if existing_inv:
                already_paid = (
                    Decimal(str(existing_inv.get("Amount_Paid_Cash") or "0.00"))
                    + Decimal(str(existing_inv.get("Amount_Paid_Card") or "0.00"))
                    + Decimal(str(existing_inv.get("Amount_Paid_Wallet") or "0.00"))
                ).quantize(Decimal("0.01"))
                if total_ttc < already_paid:
                    raise ValueError(
                        f"Le nouveau montant TTC ({total_ttc} DA) est inférieur au montant déjà versé ({already_paid} DA)."
                    )
                old_rem = Decimal(str(existing_inv.get("Amount_Remaining_Credit") or "0.00")).quantize(Decimal("0.01"))
                new_rem = (total_ttc - already_paid).quantize(Decimal("0.01"))
                new_tva = (total_ttc - total_ht).quantize(Decimal("0.01"))
                if new_rem == Decimal("0.00"):
                    new_inv_st = "Paid"
                elif already_paid > Decimal("0.00"):
                    new_inv_st = "Partial"
                else:
                    new_inv_st = "Validated"
                cursor.execute(
                    """
                    UPDATE Sales_Invoices
                    SET Client_ID = %s,
                        Total_Amount_HT = %s,
                        Total_TVA = %s,
                        Total_Amount_TTC = %s,
                        Amount_Remaining_Credit = %s,
                        Status = %s,
                        Updated_At = NOW()
                    WHERE Invoice_ID = %s
                    """,
                    (
                        int(client_id),
                        total_ht,
                        new_tva,
                        total_ttc,
                        new_rem,
                        new_inv_st,
                        int(existing_inv["Invoice_ID"]),
                    ),
                )
                debt_delta = (new_rem - old_rem).quantize(Decimal("0.01"))
                if debt_delta != Decimal("0.00"):
                    cursor.execute(
                        """
                        UPDATE Clients
                        SET Current_Debt = GREATEST(0.00, COALESCE(Current_Debt, 0.00) + %s)
                        WHERE Client_ID = %s
                        """,
                        (debt_delta, int(client_id)),
                    )

            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "order_number": order.get("Order_Number"),
                "bond_type": normalized_bond,
                "total_ttc": float(total_ttc),
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error updating order draft #{order_id}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

