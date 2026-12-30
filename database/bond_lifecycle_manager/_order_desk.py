# database/bond_lifecycle_manager/_order_desk.py

from decimal import Decimal
from typing import Any, Dict, List, Optional

import mysql.connector

from ._common import (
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

            order_num = self.generate_unified_bon_number(cursor, client_id)

            items = self._expand_items_with_linked_companions(cursor, items)

            total_ttc = sum(
                (Decimal(str(item["unit_price_ttc"])) * int(item["quantity"])).quantize(Decimal("0.01"))
                for item in items
            )
            total_ht = (total_ttc / Decimal("1.19")).quantize(Decimal("0.01"))

            if hasattr(self, "_ensure_fulfillment_source_schema"):
                self._ensure_fulfillment_source_schema(cursor, conn)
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
                        order_num = self.generate_unified_bon_number(cursor, client_id)
                        continue
                    raise
            order_id = cursor.lastrowid

            line_sql = """
                INSERT INTO Sales_Order_Lines_Theoretical (
                    Order_ID, Product_ID, Requested_Color, Quantity_Ordered,
                    Unit_Price_HT, Tax_Rate, Unit_Price_TTC, Line_Total_TTC,
                    Fulfillment_Source
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """

            for item in items:
                prod_id = int(item["product_id"])
                req_qty = int(item["quantity"])
                if req_qty <= 0:
                    raise ValueError("Ordered quantity must be greater than zero.")
                p_ttc = Decimal(str(item["unit_price_ttc"])).quantize(Decimal("0.01"))
                if p_ttc < Decimal("0.00"):
                    raise ValueError(f"Prix de vente refusé ({p_ttc} DA) : ne peut pas être négatif.")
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
                f_src = str(item.get("fulfillment_source") or item.get("Fulfillment_Source") or "TAHER").strip().upper()
                if f_src not in ("TAHER", "JIJEL_CASINO", "ETS_KENIOUA"):
                    f_src = "TAHER"

                # Reserve Taher stock ONLY when fulfilled from محل الطاهير
                if f_src == "TAHER":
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
                    total_res = sum(int(b.get("Theoretical_Reserved_Qty") or 0) for b in batches)
                    total_avail = total_phys - total_res
                    if total_avail < req_qty:
                        prod_lbl = str(item.get("name") or f"#{prod_id}")
                        raise ValueError(
                            f"المخزون المتاح غير كافٍ للمنتج '{prod_lbl}' "
                            f"(المطلوب: {req_qty}، المتاح: {max(0, total_avail)}، الفعلي: {total_phys}، المحجوز: {total_res})."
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
                    if remaining_to_reserve > 0:
                        prod_lbl = str(item.get("name") or f"#{prod_id}")
                        raise ValueError(
                            f"المخزون المتاح غير كافٍ للمنتج '{prod_lbl}' "
                            f"(تبقّى {remaining_to_reserve} بدون تغطية)."
                        )

                cursor.execute(
                    line_sql,
                    (order_id, prod_id, req_color, req_qty, p_ht, Decimal("19.00"), p_ttc, line_ttc, f_src),
                )

            self.log_bon_event(
                cursor,
                order_id=order_id,
                order_number=order_num,
                event_type="CREATED",
                new_value=f"Total: {total_ttc} DA",
                summary=f"Création du bon {order_num} ({len(items)} article(s))",
                user_id=order_desk_user_id,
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
                if hasattr(self, "_ensure_bon_history_schema"):
                    self._ensure_bon_history_schema(cursor)
                cursor.execute(
                    """
                    SELECT
                        o.Order_ID, o.Order_Number, o.Client_ID, o.Order_Desk_User_ID,
                        COALESCE(c.Client_Name, 'Client Comptoir') AS Client_Name,
                        COALESCE(c.Phone, '') AS Client_Phone,
                        COALESCE(c.Address, '') AS Client_Address,
                        o.Bond_Type, o.Total_Amount_HT, o.Total_Amount_TTC,
                        o.Current_Revision_Code, o.Revision_Count,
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
        Atomically modifies any non-cancelled Bon (client, mode, delivery info, and lines)
        in ANY state (pending, partial, paid, or already dispatched):
        - Removed/reduced dispatched units or serials are returned to physical stock (IN_STOCK).
        - Newly added or increased items automatically re-queue the bon in Sortie Magasin (PARTIALLY_DISPATCHED).
        - Keeps Order_ID & Order_Number permanent even if client_id changes.
        - Allows Total_TTC < already_paid (decoupled money) and returns calculated surplus.
        - Logs all changes to Bon_History_Log.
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
                SELECT Order_ID, Order_Number, Client_ID, Bond_Type, Status, Total_Amount_TTC
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order = cursor.fetchone()
            if not order:
                raise ValueError("Bon introuvable.")

            status = str(order.get("Status") or "").upper()
            if status == "CANCELLED":
                raise ValueError("Modification impossible : ce bon est annulé.")

            order_num = str(order.get("Order_Number") or f"#{order_id}")
            old_client_id = int(order.get("Client_ID") or 0)
            old_total_ttc = Decimal(str(order.get("Total_Amount_TTC") or "0.00")).quantize(Decimal("0.01"))

            cursor.execute(
                """
                SELECT Line_ID, Product_ID, Quantity_Ordered, COALESCE(Quantity_Dispatched, 0) AS Quantity_Dispatched
                FROM Sales_Order_Lines_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            old_lines = cursor.fetchall() or []

            cursor.execute(
                """
                SELECT Invoice_ID, Amount_Paid_Cash, Amount_Paid_Card, Amount_Paid_Wallet, Amount_Remaining_Credit
                FROM Sales_Invoices
                WHERE Order_ID = %s AND Status != 'Cancelled'
                ORDER BY Invoice_ID DESC
                LIMIT 1
                FOR UPDATE
                """,
                (int(order_id),),
            )
            existing_inv = cursor.fetchone()

            normalized_bond = (bond_type or order.get("Bond_Type") or "BON_C").strip().upper()
            if normalized_bond not in ("BON_C", "BON_CREDIT", "BON_LIVRAISON", "BON_VERSEMENT"):
                normalized_bond = "BON_C"

            items = self._expand_items_with_linked_companions(cursor, items)

            # Aggregate old ordered & dispatched quantities per Product_ID
            old_ord_by_pid: Dict[int, int] = {}
            old_disp_by_pid: Dict[int, int] = {}
            for ol in old_lines:
                pid = int(ol["Product_ID"])
                q_ord = int(ol.get("Quantity_Ordered") or 0)
                q_disp = int(ol.get("Quantity_Dispatched") or 0)
                old_ord_by_pid[pid] = old_ord_by_pid.get(pid, 0) + q_ord
                old_disp_by_pid[pid] = old_disp_by_pid.get(pid, 0) + q_disp

            new_qty_by_pid: Dict[int, int] = {}
            for it in items:
                pid = int(it["product_id"])
                new_qty_by_pid[pid] = new_qty_by_pid.get(pid, 0) + int(it["quantity"])

            # 1a. Return excess dispatched units/serials to physical stock if reduced or removed
            returned_physical_units = 0
            carried_disp_by_pid: Dict[int, int] = {}
            inv_id_for_serials = int(existing_inv["Invoice_ID"]) if existing_inv else None

            for pid, old_disp in old_disp_by_pid.items():
                target_new_q = new_qty_by_pid.get(pid, 0)
                carried_disp_by_pid[pid] = min(old_disp, target_new_q)
                excess_disp = max(0, old_disp - target_new_q)
                if excess_disp <= 0:
                    continue

                returned_serials_count = 0
                if inv_id_for_serials:
                    cursor.execute(
                        """
                        SELECT Serial_ID, Serial_Number, Batch_ID
                        FROM Product_Serials
                        WHERE Original_Sales_Invoice_ID = %s
                          AND Product_ID = %s
                          AND Status = 'DISPATCHED'
                        ORDER BY Serial_ID DESC
                        LIMIT %s
                        FOR UPDATE
                        """,
                        (inv_id_for_serials, pid, excess_disp),
                    )
                    for s_row in (cursor.fetchall() or []):
                        bid = int(s_row["Batch_ID"])
                        cursor.execute(
                            "UPDATE Product_Serials SET Status = 'IN_STOCK', Original_Sales_Invoice_ID = NULL WHERE Serial_ID = %s",
                            (s_row["Serial_ID"],),
                        )
                        cursor.execute(
                            "UPDATE Inventory_Batches SET Quantity_Current = Quantity_Current + 1 WHERE Batch_ID = %s",
                            (bid,),
                        )
                        try:
                            cursor.execute(
                                "SELECT COALESCE(SUM(Quantity_Current), 0) AS Total_Stock FROM Inventory_Batches WHERE Product_ID = %s",
                                (pid,),
                            )
                            stk_after = int((cursor.fetchone() or {}).get("Total_Stock") or 0)
                            cursor.execute(
                                """
                                INSERT INTO Stock_Movement_Log (
                                    Product_ID, Batch_ID, Movement_Type, Qty_Change, Unit_Used,
                                    Notes, User_ID, Transaction_Date, Stock_After
                                ) VALUES (%s, %s, 'Sale_Return', 1, 'Pièce', %s, %s, NOW(), %s)
                                """,
                                (pid, bid, f"Modif Bon {order_num} - Retour S/N: {s_row['Serial_Number']}", int(user_id or 1), stk_after),
                            )
                        except Exception as log_err:
                            logger.debug(f"Stock movement log skipped: {log_err}")
                        returned_serials_count += 1
                        returned_physical_units += 1

                unrestored = max(0, excess_disp - returned_serials_count)
                if unrestored > 0:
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
                    if b_row:
                        bid = int(b_row["Batch_ID"])
                        cursor.execute(
                            "UPDATE Inventory_Batches SET Quantity_Current = Quantity_Current + %s WHERE Batch_ID = %s",
                            (unrestored, bid),
                        )
                        try:
                            cursor.execute(
                                "SELECT COALESCE(SUM(Quantity_Current), 0) AS Total_Stock FROM Inventory_Batches WHERE Product_ID = %s",
                                (pid,),
                            )
                            stk_after = int((cursor.fetchone() or {}).get("Total_Stock") or 0)
                            cursor.execute(
                                """
                                INSERT INTO Stock_Movement_Log (
                                    Product_ID, Batch_ID, Movement_Type, Qty_Change, Unit_Used,
                                    Notes, User_ID, Transaction_Date, Stock_After
                                ) VALUES (%s, %s, 'Sale_Return', %s, 'Pièce', %s, %s, NOW(), %s)
                                """,
                                (pid, bid, unrestored, f"Modif Bon {order_num} - Retour stock", int(user_id or 1), stk_after),
                            )
                        except Exception as log_err:
                            logger.debug(f"Stock movement log skipped: {log_err}")
                    returned_physical_units += unrestored

            # 1b. Release previous un-dispatched theoretical reservations
            for pid, old_ord in old_ord_by_pid.items():
                old_disp = old_disp_by_pid.get(pid, 0)
                unres_qty = max(0, old_ord - old_disp)
                if unres_qty <= 0:
                    continue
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
                rel_rem = unres_qty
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

            if hasattr(self, "_ensure_fulfillment_source_schema"):
                self._ensure_fulfillment_source_schema(cursor, conn)
            cursor.execute("DELETE FROM Sales_Order_Lines_Theoretical WHERE Order_ID = %s", (int(order_id),))

            # 2. Insert new lines & reserve only the un-dispatched quantities
            total_ttc = sum(
                (Decimal(str(it["unit_price_ttc"])) * int(it["quantity"])).quantize(Decimal("0.01"))
                for it in items
            )
            total_ht = (total_ttc / Decimal("1.19")).quantize(Decimal("0.01"))

            line_sql = """
                INSERT INTO Sales_Order_Lines_Theoretical (
                    Order_ID, Product_ID, Requested_Color, Quantity_Ordered, Quantity_Dispatched,
                    Unit_Price_HT, Tax_Rate, Unit_Price_TTC, Line_Total_TTC, Fulfillment_Source
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """
            any_dispatched = False
            any_pending_dispatch = False
            for it in items:
                prod_id = int(it["product_id"])
                req_qty = int(it["quantity"])
                if req_qty <= 0:
                    raise ValueError("La quantité commandée doit être supérieure à zéro.")
                p_ttc = Decimal(str(it["unit_price_ttc"])).quantize(Decimal("0.01"))
                if p_ttc < Decimal("0.00"):
                    raise ValueError(f"Prix de vente refusé ({p_ttc} DA) : ne peut pas être négatif.")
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
                f_src = str(it.get("fulfillment_source") or it.get("Fulfillment_Source") or "TAHER").strip().upper()
                if f_src not in ("TAHER", "JIJEL_CASINO", "ETS_KENIOUA"):
                    f_src = "TAHER"

                carry_disp = min(req_qty, carried_disp_by_pid.get(prod_id, 0))
                if carry_disp > 0:
                    carried_disp_by_pid[prod_id] = max(0, carried_disp_by_pid.get(prod_id, 0) - carry_disp)
                    any_dispatched = True
                need_to_reserve = max(0, req_qty - carry_disp)
                if need_to_reserve > 0:
                    any_pending_dispatch = True

                if need_to_reserve > 0 and f_src == "TAHER":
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
                    total_res = sum(int(b.get("Theoretical_Reserved_Qty") or 0) for b in batches)
                    total_avail = total_phys - total_res
                    if total_avail < need_to_reserve:
                        prod_lbl = str(it.get("name") or f"#{prod_id}")
                        raise ValueError(
                            f"المخزون المتاح غير كافٍ للمنتج '{prod_lbl}' "
                            f"(المطلوب: {need_to_reserve}، المتاح: {max(0, total_avail)}، الفعلي: {total_phys}، المحجوز: {total_res})."
                        )

                    rem_res = need_to_reserve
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
                    if rem_res > 0:
                        prod_lbl = str(it.get("name") or f"#{prod_id}")
                        raise ValueError(
                            f"المخزون المتاح غير كافٍ للمنتج '{prod_lbl}' "
                            f"(تبقّى {rem_res} بدون تغطية)."
                        )

                cursor.execute(
                    line_sql,
                    (int(order_id), prod_id, req_color, req_qty, carry_disp, p_ht, Decimal("19.00"), p_ttc, line_ttc, f_src),
                )

            # Determine updated order dispatch status cleanly
            new_order_status = status
            if any_dispatched and any_pending_dispatch:
                new_order_status = "PARTIALLY_DISPATCHED"
            elif status == "PARTIALLY_DISPATCHED" and not any_pending_dispatch and any_dispatched:
                new_order_status = "DISPATCHED_PENDING_COD" if normalized_bond == "BON_LIVRAISON" else "COMPLETED"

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
                    Status = %s,
                    Payment_Method_Requested = %s,
                    Total_Amount_HT = %s,
                    Total_Amount_TTC = %s,
                    Delivery_Address = %s,
                    Delivery_Phone = COALESCE(%s, Delivery_Phone),
                    Delivery_Mode = COALESCE(%s, Delivery_Mode),
                    Delivery_Cost_Payer = %s,
                    Delivery_Schedule_Type = %s,
                    Delivery_Requested_At = %s,
                    Delivery_Notes = COALESCE(%s, Delivery_Notes),
                    Updated_At = NOW()
                WHERE Order_ID = %s
                """,
                (
                    int(client_id),
                    normalized_bond,
                    new_order_status,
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

            already_paid = Decimal("0.00")
            surplus_dec = Decimal("0.00")
            new_rem_dec = total_ttc
            if existing_inv:
                inv_id = int(existing_inv["Invoice_ID"])
                cursor.execute(
                    "SELECT COALESCE(SUM(Amount), 0.00) AS SubTotal FROM Client_Payments WHERE Invoice_ID = %s",
                    (inv_id,),
                )
                sub_paid = Decimal(str((cursor.fetchone() or {}).get("SubTotal") or "0.00")).quantize(Decimal("0.01"))
                init_paid = (
                    Decimal(str(existing_inv.get("Amount_Paid_Cash") or "0.00"))
                    + Decimal(str(existing_inv.get("Amount_Paid_Card") or "0.00"))
                    + Decimal(str(existing_inv.get("Amount_Paid_Wallet") or "0.00"))
                ).quantize(Decimal("0.01"))
                already_paid = max(Decimal("0.00"), (init_paid + sub_paid).quantize(Decimal("0.01")))
                old_rem = Decimal(str(existing_inv.get("Amount_Remaining_Credit") or "0.00")).quantize(Decimal("0.01"))
                new_rem_dec = max(Decimal("0.00"), (total_ttc - already_paid).quantize(Decimal("0.01")))
                surplus_dec = max(Decimal("0.00"), (already_paid - total_ttc).quantize(Decimal("0.01")))
                new_tva = (total_ttc - total_ht).quantize(Decimal("0.01"))

                if new_rem_dec == Decimal("0.00"):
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
                        new_rem_dec,
                        new_inv_st,
                        inv_id,
                    ),
                )
                if normalized_bond != "BON_LIVRAISON":
                    if old_client_id != int(client_id):
                        if old_rem > Decimal("0.00") and old_client_id > 0:
                            cursor.execute(
                                "UPDATE Clients SET Current_Debt = GREATEST(0.00, COALESCE(Current_Debt, 0.00) - %s) WHERE Client_ID = %s",
                                (old_rem, old_client_id),
                            )
                        if new_rem_dec > Decimal("0.00"):
                            cursor.execute(
                                "UPDATE Clients SET Current_Debt = COALESCE(Current_Debt, 0.00) + %s WHERE Client_ID = %s",
                                (new_rem_dec, int(client_id)),
                            )
                    else:
                        debt_delta = (new_rem_dec - old_rem).quantize(Decimal("0.01"))
                        if debt_delta != Decimal("0.00"):
                            cursor.execute(
                                "UPDATE Clients SET Current_Debt = GREATEST(0.00, COALESCE(Current_Debt, 0.00) + %s) WHERE Client_ID = %s",
                                (debt_delta, int(client_id)),
                            )

            if old_client_id != int(client_id):
                cursor.execute("SELECT Client_Name FROM Clients WHERE Client_ID = %s LIMIT 1", (old_client_id,))
                oc_row = cursor.fetchone() or {}
                cursor.execute("SELECT Client_Name FROM Clients WHERE Client_ID = %s LIMIT 1", (int(client_id),))
                nc_row = cursor.fetchone() or {}
                self.log_bon_event(
                    cursor,
                    order_id=int(order_id),
                    order_number=order_num,
                    event_type="CLIENT_CHANGED",
                    old_value=f"#{old_client_id} ({oc_row.get('Client_Name') or ''})",
                    new_value=f"#{int(client_id)} ({nc_row.get('Client_Name') or ''})",
                    summary=f"Changement de client (même N° {order_num})",
                    user_id=user_id,
                )

            summary_parts = [f"{len(items)} article(s)"]
            if returned_physical_units > 0:
                summary_parts.append(f"retour stock: {returned_physical_units} u.")
            if new_order_status == "PARTIALLY_DISPATCHED" and new_order_status != status:
                summary_parts.append("renvoyé vers Sortie Magasin")
            if surplus_dec > Decimal("0.00"):
                summary_parts.append(f"surplus: {surplus_dec} DA")

            self.log_bon_event(
                cursor,
                order_id=int(order_id),
                order_number=order_num,
                event_type="PRODUCTS_UPDATED",
                old_value=f"{old_total_ttc} DA ({status})",
                new_value=f"{total_ttc} DA ({new_order_status})",
                summary="Modification du bon : " + " • ".join(summary_parts),
                user_id=user_id,
            )

            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "order_number": order_num,
                "bond_type": normalized_bond,
                "status": new_order_status,
                "total_ttc": float(total_ttc),
                "total_paid": float(already_paid),
                "remaining": float(new_rem_dec),
                "surplus": float(surplus_dec),
                "returned_units": returned_physical_units,
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error updating order draft #{order_id}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()


