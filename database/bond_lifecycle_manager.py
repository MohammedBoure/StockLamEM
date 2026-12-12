# database/bond_lifecycle_manager.py
"""
Bond Lifecycle & Multi-Desk Operational Workflow Manager.
Implements the complete cycle of the 6 Bonds across Order Desk, Caisse, and Dispatch Desk:
1. Bon C (بيع مباشر): Order Desk theoretical order -> Caisse cash/card/wallet validation.
2. Bon Crédit (أجل): Admin password/PIN authorization, credit limit check, optional partial Caisse downpayment or full credit.
3. Bon de Livraison (توصيل): Delivery order with optional Caisse advance payment before dispatch and COD settlement after delivery.
4. Versement (إيداع مالي): Real cash deposit into Client Wallet (enters physical Caisse, redeemable on future purchases).
5. Bon de Sortie (خروج): Logistical exit voucher after scanning physical barcode & N° de Série (zero cash impact).
6. Bon de Retour (إرجاع): Product return with anti-serial-swap check and Versement Virtuel into Client Wallet (zero Caisse drain).
"""

import hashlib
import logging
import random
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional

import mysql.connector

from .document_code_generator import (
    format_invoice_number,
    format_sequential_code,
    next_sequential_code,
)
from .serial_tracking_manager import SerialTrackingManager

logger = logging.getLogger("StockLam.Backend.BondLifecycle")


class StateCollisionException(Exception):
    """Raised when a concurrent dispatch desk attempts to allocate a serial that is not IN_STOCK."""


class SplitPaymentMismatchException(ValueError):
    """Raised when split-tender payment instruments do not equal the invoice total TTC."""


class SecurityViolationException(PermissionError):
    """Raised on serial swap fraud, unauthorized credit approval, or prohibited cash till drain."""


def _verify_password_secret(provided_secret: str, stored_secret: str) -> bool:
    """
    Verifies an administrator password or PIN against a stored secret.
    Supports bcrypt hashes ($2a$, $2b$, $2y$), SHA-256 hex digests, and plain-text legacy passwords.
    """
    if not provided_secret or not stored_secret:
        return False
    provided_str = str(provided_secret)
    stored_str = str(stored_secret)

    if stored_str.startswith(("$2a$", "$2b$", "$2y$")):
        try:
            import bcrypt
            return bcrypt.checkpw(provided_str.encode("utf-8"), stored_str.encode("utf-8"))
        except ImportError:
            pass

    sha256_hex = hashlib.sha256(provided_str.encode("utf-8")).hexdigest()
    if stored_str.lower() == sha256_hex.lower():
        return True

    return provided_str == stored_str


class BondLifecycleManager:
    """Orchestrates Order Desk, Caisse Settlement, Client Wallets, and Dispatch Exit Bonds."""

    def __init__(self, db_instance):
        self.db = db_instance
        self._enum_schema_verified = False
        self._transporter_schema_verified = False

    def _ensure_bond_enum_schema(self, cursor, conn=None) -> None:
        """
        Ensures Sales_Orders_Theoretical.Bond_Type / Payment_Method_Requested and
        Sales_Invoices.Bond_Settlement_Type / Status ENUMs include BON_VERSEMENT / VERSEMENT / Partial.
        Must be called outside an active transaction (ALTER TABLE causes implicit commit).
        """
        if self._enum_schema_verified:
            return
        try:
            checks = [
                (
                    "Sales_Orders_Theoretical",
                    "Bond_Type",
                    "BON_VERSEMENT",
                    "ALTER TABLE Sales_Orders_Theoretical MODIFY COLUMN Bond_Type "
                    "ENUM('BON_C', 'BON_CREDIT', 'BON_LIVRAISON', 'BON_VERSEMENT') NOT NULL DEFAULT 'BON_C'",
                ),
                (
                    "Sales_Orders_Theoretical",
                    "Payment_Method_Requested",
                    "VERSEMENT",
                    "ALTER TABLE Sales_Orders_Theoretical MODIFY COLUMN Payment_Method_Requested "
                    "ENUM('CASH', 'CREDIT', 'LIVRAISON_COD', 'CARD', 'WALLET_AVOIR', 'MIXED', 'VERSEMENT') NOT NULL DEFAULT 'CASH'",
                ),
                (
                    "Sales_Invoices",
                    "Bond_Settlement_Type",
                    "BON_VERSEMENT",
                    "ALTER TABLE Sales_Invoices MODIFY COLUMN Bond_Settlement_Type "
                    "ENUM('BON_C_CASH', 'BON_CREDIT', 'BON_LIVRAISON', 'BON_WALLET_AVOIR', 'BON_MIXED', 'BON_VERSEMENT') NULL",
                ),
                (
                    "Sales_Invoices",
                    "Status",
                    "Partial",
                    "ALTER TABLE Sales_Invoices MODIFY COLUMN Status "
                    "ENUM('Draft', 'Validated', 'Partial', 'Paid', 'Cancelled') DEFAULT 'Draft'",
                ),
            ]
            for table_name, col_name, required_val, alter_sql in checks:
                cursor.execute(f"SHOW COLUMNS FROM {table_name} LIKE %s", (col_name,))
                row = cursor.fetchone()
                if not isinstance(row, dict):
                    continue
                col_type = str(row.get("Type") or "")
                if col_type and required_val not in col_type:
                    cursor.execute(alter_sql)
            # Clear any implicit transaction started by SHOW COLUMNS before explicit start_transaction()
            if conn is not None and getattr(conn, "in_transaction", False):
                conn.commit()
            self._enum_schema_verified = True
        except Exception as err:
            logger.debug(f"Skipping ENUM auto-migration check: {err}")
            if conn is not None and getattr(conn, "in_transaction", False):
                try:
                    conn.rollback()
                except Exception:
                    pass

    def _ensure_transporter_schema(self, cursor, conn=None) -> None:
        """
        Ensures Transporters table and Transporter_* columns exist on
        Sales_Orders_Theoretical and Delivery_Exit_Bonds.
        Must be called outside an active transaction.
        """
        if self._transporter_schema_verified:
            return
        try:
            cursor.execute("SHOW TABLES LIKE 'Transporters'")
            tbl_row = cursor.fetchone()
            if not tbl_row:
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS Transporters (
                        Transporter_ID INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                        Full_Name VARCHAR(150) NOT NULL,
                        Phone VARCHAR(50) NULL,
                        Vehicle_Info VARCHAR(120) NULL,
                        Notes VARCHAR(255) NULL,
                        Is_Active BOOLEAN NOT NULL DEFAULT TRUE,
                        Created_At DATETIME DEFAULT CURRENT_TIMESTAMP
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                    """
                )

            col_checks = [
                ("Sales_Orders_Theoretical", "Transporter_ID", "ALTER TABLE Sales_Orders_Theoretical ADD COLUMN Transporter_ID INT UNSIGNED NULL"),
                ("Sales_Orders_Theoretical", "Transporter_Name", "ALTER TABLE Sales_Orders_Theoretical ADD COLUMN Transporter_Name VARCHAR(150) NULL"),
                ("Sales_Orders_Theoretical", "Transporter_Phone", "ALTER TABLE Sales_Orders_Theoretical ADD COLUMN Transporter_Phone VARCHAR(50) NULL"),
                ("Delivery_Exit_Bonds", "Transporter_ID", "ALTER TABLE Delivery_Exit_Bonds ADD COLUMN Transporter_ID INT UNSIGNED NULL"),
                ("Delivery_Exit_Bonds", "Transporter_Name", "ALTER TABLE Delivery_Exit_Bonds ADD COLUMN Transporter_Name VARCHAR(150) NULL"),
                ("Delivery_Exit_Bonds", "Transporter_Phone", "ALTER TABLE Delivery_Exit_Bonds ADD COLUMN Transporter_Phone VARCHAR(50) NULL"),
                ("Delivery_Exit_Bonds", "Transporter_Assigned_At", "ALTER TABLE Delivery_Exit_Bonds ADD COLUMN Transporter_Assigned_At DATETIME NULL"),
                ("Delivery_Exit_Bonds", "Transporter_Assigned_By_User_ID", "ALTER TABLE Delivery_Exit_Bonds ADD COLUMN Transporter_Assigned_By_User_ID INT UNSIGNED NULL"),
            ]
            for table_name, col_name, alter_sql in col_checks:
                cursor.execute(f"SHOW COLUMNS FROM {table_name} LIKE %s", (col_name,))
                if not cursor.fetchone():
                    cursor.execute(alter_sql)

            if conn is not None and getattr(conn, "in_transaction", False):
                conn.commit()
            self._transporter_schema_verified = True
        except Exception as err:
            logger.debug(f"Skipping Transporter auto-migration check: {err}")
            if conn is not None and getattr(conn, "in_transaction", False):
                try:
                    conn.rollback()
                except Exception:
                    pass

    def _safe_start_transaction(self, conn) -> None:
        """Starts a transaction safely without raising 'Transaction already in progress'."""
        if hasattr(conn, "start_transaction"):
            if getattr(conn, "in_transaction", False):
                return
            conn.start_transaction()

    def _get_connection(self):
        if hasattr(self.db, "get_raw_connection"):
            conn = self.db.get_raw_connection()
            if conn is not None:
                return conn
        if hasattr(self.db, "get_connection"):
            return self.db.get_connection()
        if hasattr(self.db, "cursor"):
            return self.db
        raise RuntimeError("No valid database connection provider found.")

    def _resolve_cash_session_id(self, cursor, cash_session_id: Optional[int]) -> Optional[int]:
        """Returns a valid POS_Cash_Sessions.Cash_Session_ID or None to prevent FK 1452."""
        try:
            if cash_session_id is not None:
                cid = int(cash_session_id)
                cursor.execute(
                    "SELECT COUNT(*) AS cnt FROM POS_Cash_Sessions WHERE Cash_Session_ID = %s",
                    (cid,),
                )
                row = cursor.fetchone()
                # Mock cursors in unit tests don't implement COUNT(*) and return None;
                # keep the caller's session id intact for those tests.
                if row is None:
                    return cid
                cnt = int(row.get("cnt") if isinstance(row, dict) else (row[0] or 0))
                if cnt > 0:
                    return cid

            cursor.execute(
                "SELECT Cash_Session_ID FROM POS_Cash_Sessions WHERE Status = 'Open' ORDER BY Opened_At DESC LIMIT 1"
            )
            open_row = cursor.fetchone()
            if open_row:
                val = open_row.get("Cash_Session_ID") if isinstance(open_row, dict) else open_row[0]
                return int(val) if val is not None else None
            return None
        except Exception as err:
            logger.debug(f"Cash session lookup skipped: {err}")
            return int(cash_session_id) if cash_session_id is not None else None

    # =========================================================================
    # 1. ORDER DESK (مكتب الطلبات - البيع النظري)
    # =========================================================================

    def _expand_items_with_linked_companions(
        self, cursor, items: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Complète automatiquement les lignes de commande avec les produits liés
        (table Product_Linked_Companions) :
        - Si un produit principal (A) est vendu sans son compagnon à prix 0 (B), ajoute B (prix 0).
        - Si un produit compagnon à prix 0 (B) est vendu sans son produit principal (A), ajoute A (au prix catalogue) + éventuels autres compagnons.
        """
        if not items:
            return []
        try:
            from .product_manager import ProductManager
            ProductManager.ensure_linked_companions_table(cursor)
        except Exception:
            return list(items)

        expanded = [dict(it) for it in items]
        present_pids = {int(it["product_id"]) for it in expanded if it.get("product_id") is not None}

        to_add: List[Dict[str, Any]] = []
        for it in list(expanded):
            pid = int(it["product_id"])
            qty = max(1, int(it.get("quantity") or 1))

            # 1. Direct companions of this main product
            cursor.execute(
                """
                SELECT plc.Companion_Product_ID, plc.Qty_Per_Unit
                FROM Product_Linked_Companions plc
                JOIN Products_Master p ON p.Product_ID = plc.Companion_Product_ID AND p.Deleted_At IS NULL
                WHERE plc.Main_Product_ID = %s
                """,
                (pid,),
            )
            direct_comps = cursor.fetchall() or []
            if direct_comps:
                for comp in direct_comps:
                    cid = int(comp["Companion_Product_ID"])
                    if cid in present_pids:
                        continue
                    qpu = max(1, int(comp.get("Qty_Per_Unit") or 1))
                    present_pids.add(cid)
                    to_add.append({
                        "product_id": cid,
                        "quantity": qty * qpu,
                        "unit_price_ttc": Decimal("0.00"),
                        "purchase_price": Decimal("0.00"),
                        "color": it.get("color") or it.get("coloure"),
                    })
                continue

            # 2. Reverse lookup: scanned/sold item is a 0-price companion of a main product
            cursor.execute(
                """
                SELECT plc.Main_Product_ID,
                       COALESCE(MAX(b.Selling_Price_HT), pm.Default_Selling_Price_HT, 0.00) AS Main_Sell_HT,
                       COALESCE(pm.Selling_TVA_Percent, 0.00) AS Main_TVA
                FROM Product_Linked_Companions plc
                JOIN Products_Master pm ON pm.Product_ID = plc.Main_Product_ID AND pm.Deleted_At IS NULL
                LEFT JOIN Inventory_Batches b ON b.Product_ID = pm.Product_ID AND b.Status IN ('Available', 'ACTIVE')
                WHERE plc.Companion_Product_ID = %s
                GROUP BY plc.Main_Product_ID, pm.Default_Selling_Price_HT, pm.Selling_TVA_Percent
                LIMIT 1
                """,
                (pid,),
            )
            parent = cursor.fetchone()
            if parent:
                main_pid = int(parent["Main_Product_ID"])
                if main_pid not in present_pids:
                    m_ht = Decimal(str(parent.get("Main_Sell_HT") or "0.00"))
                    m_tva = Decimal(str(parent.get("Main_TVA") or "0.00"))
                    m_ttc = (m_ht * (Decimal("1.00") + m_tva / Decimal("100.00"))).quantize(Decimal("0.01"))
                    present_pids.add(main_pid)
                    to_add.append({
                        "product_id": main_pid,
                        "quantity": qty,
                        "unit_price_ttc": m_ttc,
                        "purchase_price": Decimal("0.00"),
                        "color": it.get("color") or it.get("coloure"),
                    })
                # Also include any sibling companions not yet present
                cursor.execute(
                    """
                    SELECT plc.Companion_Product_ID, plc.Qty_Per_Unit
                    FROM Product_Linked_Companions plc
                    JOIN Products_Master p ON p.Product_ID = plc.Companion_Product_ID AND p.Deleted_At IS NULL
                    WHERE plc.Main_Product_ID = %s
                    """,
                    (main_pid,),
                )
                for sib in cursor.fetchall() or []:
                    sid = int(sib["Companion_Product_ID"])
                    if sid in present_pids:
                        continue
                    qpu = max(1, int(sib.get("Qty_Per_Unit") or 1))
                    present_pids.add(sid)
                    to_add.append({
                        "product_id": sid,
                        "quantity": qty * qpu,
                        "unit_price_ttc": Decimal("0.00"),
                        "purchase_price": Decimal("0.00"),
                        "color": it.get("color") or it.get("coloure"),
                    })

        expanded.extend(to_add)
        return expanded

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
                            Delivery_Address, Delivery_Phone, Delivery_Notes
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'CONFIRMED_PENDING_PAYMENT', %s, %s, %s, %s)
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

                total_avail = sum(
                    int(b["Quantity_Current"]) - int(b.get("Theoretical_Reserved_Qty") or 0)
                    for b in batches
                )
                if total_avail < req_qty:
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
    ) -> List[Dict[str, Any]]:
        """
        Returns all bons created on `order_date` (defaults to today) PLUS all unclosed
        Bon de Livraison (BL) orders from any date so no unclosed BL ever disappears.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                params: List[Any] = []
                if order_date:
                    date_cond = "DATE(o.Order_Date) = %s"
                    params.append(order_date)
                else:
                    date_cond = "DATE(o.Order_Date) = CURDATE()"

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
                      AND (
                          ({date_cond})
                          OR (o.Bond_Type = 'BON_LIVRAISON' AND o.Status NOT IN ('COMPLETED', 'CANCELLED'))
                      )
                      {user_cond}
                    ORDER BY
                        CASE WHEN o.Bond_Type = 'BON_LIVRAISON' AND o.Status != 'COMPLETED' THEN 0 ELSE 1 END ASC,
                        o.Order_Date DESC, o.Order_ID DESC
                    LIMIT 250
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
                total_avail = sum(
                    int(b["Quantity_Current"]) - int(b.get("Theoretical_Reserved_Qty") or 0)
                    for b in batches
                )
                if total_avail < req_qty:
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
                    Delivery_Address = %s
                WHERE Order_ID = %s
                """,
                (
                    int(client_id),
                    normalized_bond,
                    pay_req_map.get(normalized_bond, "CASH"),
                    total_ht,
                    total_ttc,
                    delivery_address,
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

    # =========================================================================
    # 2. CLIENT WALLET & VERSEMENT (الإيداع المالي الفعلي والرصيد الافتراضي)
    # =========================================================================

    def _get_or_create_wallet_locked(self, cursor, client_id: int) -> Dict[str, Any]:
        """Locks and fetches the client's wallet row, initializing it if absent."""
        cursor.execute("SELECT Client_ID, Client_Name FROM Clients WHERE Client_ID = %s", (int(client_id),))
        if not cursor.fetchone():
            raise ValueError(f"Le client avec l'ID #{client_id} n'existe pas dans la base de données.")

        cursor.execute(
            """
            SELECT Wallet_ID, Client_ID, Current_Balance,
                   COALESCE(Real_Deposit_Balance, 0.00) AS Real_Deposit_Balance,
                   COALESCE(Virtual_Credit_Balance, 0.00) AS Virtual_Credit_Balance
            FROM Client_Wallets
            WHERE Client_ID = %s
            FOR UPDATE
            """,
            (int(client_id),),
        )
        wallet = cursor.fetchone()
        if not wallet:
            cursor.execute(
                """
                INSERT INTO Client_Wallets (
                    Client_ID, Current_Balance, Real_Deposit_Balance, Virtual_Credit_Balance
                ) VALUES (%s, 0.00, 0.00, 0.00)
                """,
                (int(client_id),),
            )
            wallet_id = cursor.lastrowid
            return {
                "Wallet_ID": wallet_id,
                "Client_ID": int(client_id),
                "Current_Balance": Decimal("0.00"),
                "Real_Deposit_Balance": Decimal("0.00"),
                "Virtual_Credit_Balance": Decimal("0.00"),
            }
        return {
            "Wallet_ID": wallet["Wallet_ID"],
            "Client_ID": wallet["Client_ID"],
            "Current_Balance": Decimal(str(wallet.get("Current_Balance") or "0.00")),
            "Real_Deposit_Balance": Decimal(str(wallet.get("Real_Deposit_Balance") or "0.00")),
            "Virtual_Credit_Balance": Decimal(str(wallet.get("Virtual_Credit_Balance") or "0.00")),
        }

    def get_client_wallet(self, client_id: int) -> Dict[str, Any]:
        """Returns the current wallet balances (total, real deposit Versement, and virtual credit)."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    """
                    SELECT Wallet_ID, Client_ID, Current_Balance,
                           COALESCE(Real_Deposit_Balance, 0.00) AS Real_Deposit_Balance,
                           COALESCE(Virtual_Credit_Balance, 0.00) AS Virtual_Credit_Balance,
                           Total_Lifetime_Credited, Total_Lifetime_Debited, Wallet_Status
                    FROM Client_Wallets
                    WHERE Client_ID = %s
                    """,
                    (int(client_id),),
                )
                row = cursor.fetchone()
                if not row:
                    return {
                        "client_id": int(client_id),
                        "current_balance": 0.0,
                        "real_deposit_balance": 0.0,
                        "virtual_credit_balance": 0.0,
                        "status": "ACTIVE",
                    }
                return {
                    "wallet_id": row["Wallet_ID"],
                    "client_id": row["Client_ID"],
                    "current_balance": float(row.get("Current_Balance") or 0.0),
                    "real_deposit_balance": float(row.get("Real_Deposit_Balance") or 0.0),
                    "virtual_credit_balance": float(row.get("Virtual_Credit_Balance") or 0.0),
                    "status": row.get("Wallet_Status", "ACTIVE"),
                }
        except Exception as err:
            logger.error(f"Error fetching client wallet: {err}")
            return {
                "client_id": int(client_id),
                "current_balance": 0.0,
                "real_deposit_balance": 0.0,
                "virtual_credit_balance": 0.0,
                "status": "ACTIVE",
            }

    def get_client_wallet_transactions(self, client_id: int, limit: int = 50) -> List[Dict[str, Any]]:
        """Returns recent wallet transactions for the given client."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    """
                    SELECT Transaction_ID, Transaction_Type, Amount, Balance_Before, Balance_After,
                           Source_Document_Type, Source_Document_ID, Affects_Physical_Caisse,
                           Transaction_Notes, Created_At
                    FROM Client_Wallet_Transactions
                    WHERE Client_ID = %s
                    ORDER BY Transaction_ID DESC
                    LIMIT %s
                    """,
                    (int(client_id), int(limit)),
                )
                rows = cursor.fetchall() or []
                return [dict(r) for r in rows]
        except Exception as err:
            logger.error(f"Error fetching client wallet transactions: {err}")
            return []

    def record_real_versement(
        self,
        client_id: int,
        amount_cash: Decimal,
        cashier_user_id: int,
        cash_session_id: Optional[int] = None,
        notes: str = "Versement espèces en caisse",
    ) -> Dict[str, Any]:
        """
        Records a Versement (إيداع مالي فعلي):
        - Customer deposits real cash into their store account/wallet.
        - Enters the physical Caisse (POS_Cash_Sessions.Expected_Cash incremented).
        - Credits Client_Wallets (Current_Balance and Real_Deposit_Balance) for future purchases.
        """
        deposit = Decimal(str(amount_cash)).quantize(Decimal("0.01"))
        if deposit <= Decimal("0.00"):
            raise ValueError("Versement amount must be strictly positive.")

        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._safe_start_transaction(conn)

            # Ensure client exists to prevent Foreign Key constraint error 1452
            cursor.execute("SELECT Client_ID, Client_Name FROM Clients WHERE Client_ID = %s", (int(client_id),))
            cl_record = cursor.fetchone()
            if not cl_record:
                raise ValueError(f"Le client avec l'ID #{client_id} n'existe pas dans la base de données.")

            wallet = self._get_or_create_wallet_locked(cursor, client_id)
            cash_session_id = self._resolve_cash_session_id(cursor, cash_session_id)
            bal_before = wallet["Current_Balance"]
            bal_after = (bal_before + deposit).quantize(Decimal("0.01"))
            real_after = (wallet["Real_Deposit_Balance"] + deposit).quantize(Decimal("0.01"))

            # 1. Update Physical Caisse session if active
            if cash_session_id:
                cursor.execute(
                    """
                    UPDATE POS_Cash_Sessions
                    SET Expected_Cash = COALESCE(Expected_Cash, 0.00) + %s
                    WHERE Cash_Session_ID = %s
                    """,
                    (deposit, int(cash_session_id)),
                )

            # 2. Record in Client_Payments as a Versement deposit
            cursor.execute(
                """
                INSERT INTO Client_Payments (
                    Client_ID, Invoice_ID, Payment_Date, Amount,
                    Payment_Method, Reference, Notes, Created_By
                ) VALUES (%s, NULL, CURDATE(), %s, 'Versement', %s, %s, %s)
                """,
                (
                    int(client_id),
                    deposit,
                    f"VERS-{int(datetime.now().timestamp())}",
                    notes,
                    int(cashier_user_id),
                ),
            )
            payment_id = cursor.lastrowid or 1

            # 3. Record Wallet Transaction (Affects_Physical_Caisse = TRUE)
            cursor.execute(
                """
                INSERT INTO Client_Wallet_Transactions (
                    Wallet_ID, Client_ID, Transaction_Type, Amount,
                    Balance_Before, Balance_After, Source_Document_Type,
                    Source_Document_ID, Authorized_By_User_ID,
                    Affects_Physical_Caisse, Cash_Session_ID, Transaction_Notes
                ) VALUES (%s, %s, 'REAL_CASH_VERSEMENT', %s, %s, %s, 'VERSEMENT_CAISSE', %s, %s, TRUE, %s, %s)
                """,
                (
                    wallet["Wallet_ID"],
                    int(client_id),
                    deposit,
                    bal_before,
                    bal_after,
                    payment_id,
                    int(cashier_user_id),
                    int(cash_session_id) if cash_session_id else None,
                    notes,
                ),
            )
            tx_id = cursor.lastrowid

            # 4. Update Client Wallet Balance
            cursor.execute(
                """
                UPDATE Client_Wallets
                SET Current_Balance = %s,
                    Real_Deposit_Balance = %s,
                    Total_Lifetime_Credited = COALESCE(Total_Lifetime_Credited, 0.00) + %s,
                    Last_Transaction_At = CURRENT_TIMESTAMP
                WHERE Wallet_ID = %s
                """,
                (bal_after, real_after, deposit, wallet["Wallet_ID"]),
            )

            conn.commit()
            return {
                "success": True,
                "transaction_id": tx_id,
                "payment_id": payment_id,
                "deposited_amount": float(deposit),
                "new_wallet_balance": float(bal_after),
                "affects_physical_caisse": True,
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error recording real Versement: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def _debit_client_wallet_locked(
        self,
        cursor,
        client_id: int,
        debit_amount: Decimal,
        invoice_id: int,
        user_id: int,
        notes: str = "Règlement achat via Portefeuille Client",
        wallet_source: str = "AUTO",
    ) -> Decimal:
        """Debits the client's wallet atomically inside an active transaction.

        wallet_source:
        - "REAL": debit strictly from Real_Deposit_Balance (Versement Réel).
        - "VIRTUAL": debit strictly from Virtual_Credit_Balance (Versement Virtuel).
        - "AUTO": consume Virtual_Credit_Balance first, then Real_Deposit_Balance.
        """
        debit_dec = Decimal(str(debit_amount)).quantize(Decimal("0.01"))
        if debit_dec <= Decimal("0.00"):
            return Decimal("0.00")

        wallet = self._get_or_create_wallet_locked(cursor, client_id)
        bal_before = wallet["Current_Balance"]
        real_bal = wallet["Real_Deposit_Balance"]
        virt_bal = wallet["Virtual_Credit_Balance"]
        src_norm = str(wallet_source or "AUTO").upper()

        if src_norm == "REAL":
            if real_bal < debit_dec:
                raise ValueError(
                    f"Solde Versement Réel insuffisant. Disponible : {real_bal}, Demandé : {debit_dec}"
                )
            real_deduct = debit_dec
            virt_deduct = Decimal("0.00")
        elif src_norm == "VIRTUAL":
            if virt_bal < debit_dec:
                raise ValueError(
                    f"Solde Versement Virtuel insuffisant. Disponible : {virt_bal}, Demandé : {debit_dec}"
                )
            virt_deduct = debit_dec
            real_deduct = Decimal("0.00")
        else:
            if bal_before < debit_dec:
                raise ValueError(
                    f"Insufficient client wallet balance. Available: {bal_before}, Requested: {debit_dec}"
                )
            # Consume virtual credit first, then real deposit balance
            virt_deduct = min(virt_bal, debit_dec)
            real_deduct = (debit_dec - virt_deduct).quantize(Decimal("0.01"))

        bal_after = (bal_before - debit_dec).quantize(Decimal("0.01"))
        virt_after = max(Decimal("0.00"), (virt_bal - virt_deduct).quantize(Decimal("0.01")))
        real_after = max(Decimal("0.00"), (real_bal - real_deduct).quantize(Decimal("0.01")))

        cursor.execute(
            """
            INSERT INTO Client_Wallet_Transactions (
                Wallet_ID, Client_ID, Transaction_Type, Amount,
                Balance_Before, Balance_After, Source_Document_Type,
                Source_Document_ID, Authorized_By_User_ID,
                Affects_Physical_Caisse, Transaction_Notes
            ) VALUES (%s, %s, 'SALES_PURCHASE_DEBIT', %s, %s, %s, 'SALES_INVOICE', %s, %s, FALSE, %s)
            """,
            (
                wallet["Wallet_ID"],
                int(client_id),
                debit_dec,
                bal_before,
                bal_after,
                int(invoice_id),
                int(user_id),
                notes,
            ),
        )
        cursor.execute(
            """
            UPDATE Client_Wallets
            SET Current_Balance = %s,
                Virtual_Credit_Balance = %s,
                Real_Deposit_Balance = %s,
                Total_Lifetime_Debited = COALESCE(Total_Lifetime_Debited, 0.00) + %s,
                Last_Transaction_At = CURRENT_TIMESTAMP
            WHERE Wallet_ID = %s
            """,
            (bal_after, virt_after, real_after, debit_dec, wallet["Wallet_ID"]),
        )
        return bal_after

    # =========================================================================
    # 3. CAISSE DESK SETTLEMENTS (Bon C, Bon Crédit, Bon de Livraison, Bon de Retour)
    # =========================================================================

    def _convert_order_bond_type_locked(
        self,
        cursor,
        order_row: Dict[str, Any],
        target_bond_type: Optional[str],
        cashier_user_id: int,
        reason: str = "",
    ) -> Optional[str]:
        """
        Atomically converts an unpaid Caisse order's Bond_Type (e.g. BON_VERSEMENT -> BON_C,
        BON_C -> BON_VERSEMENT, BON_C -> BON_LIVRAISON) without altering its products or
        reserved theoretical stock. Returns the previous Bond_Type if converted, else None.
        """
        if not target_bond_type:
            return None
        norm_target = str(target_bond_type).strip().upper()
        if norm_target not in ("BON_C", "BON_CREDIT", "BON_LIVRAISON", "BON_VERSEMENT"):
            raise ValueError(f"Type de bon cible invalide : {target_bond_type}")

        prev_type = str(order_row.get("Bond_Type") or "BON_C").strip().upper()
        if prev_type == norm_target:
            return None

        status = str(order_row.get("Status") or "").strip().upper()
        if status != "CONFIRMED_PENDING_PAYMENT":
            raise ValueError(
                f"Conversion impossible : ce bon est déjà validé ou clôturé ({status})."
            )

        pay_req_map = {
            "BON_C": "CASH",
            "BON_CREDIT": "CREDIT",
            "BON_LIVRAISON": "LIVRAISON_COD",
            "BON_VERSEMENT": "VERSEMENT",
        }
        new_pay_req = pay_req_map.get(norm_target, "CASH")
        note_clean = str(reason or "").strip()
        audit_tag = f"[Caisse Conversion {prev_type}->{norm_target} by User#{int(cashier_user_id)}]"
        if note_clean:
            audit_tag = f"{audit_tag} {note_clean}"

        cursor.execute(
            """
            UPDATE Sales_Orders_Theoretical
            SET Bond_Type = %s,
                Payment_Method_Requested = %s,
                Delivery_Notes = TRIM(CONCAT(COALESCE(Delivery_Notes, ''), %s)),
                Updated_At = NOW()
            WHERE Order_ID = %s
            """,
            (norm_target, new_pay_req, f" | {audit_tag}"[:250], int(order_row["Order_ID"])),
        )
        order_row["Bond_Type"] = norm_target
        order_row["Payment_Method_Requested"] = new_pay_req
        return prev_type

    def convert_caisse_bon_type(
        self,
        order_id: int,
        target_bond_type: str,
        cashier_user_id: int,
        reason: str = "",
    ) -> Dict[str, Any]:
        """Converts an unpaid Caisse order to another Bond_Type without touching its items."""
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
                raise ValueError("Order not found.")

            prev_type = self._convert_order_bond_type_locked(
                cursor,
                order,
                target_bond_type,
                cashier_user_id,
                reason=reason,
            )
            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "order_number": order.get("Order_Number"),
                "previous_bond_type": prev_type or order.get("Bond_Type"),
                "bond_type": order.get("Bond_Type"),
                "converted": bool(prev_type),
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error converting bon #{order_id} to {target_bond_type}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def validate_bon_c_cash(
        self,
        order_id: int,
        cashier_user_id: int,
        cash_session_id: int,
        amount_paid_cash: Decimal,
        amount_paid_card: Decimal = Decimal("0.00"),
        amount_paid_wallet: Decimal = Decimal("0.00"),
        payment_method: str = "Cash",
        wallet_source: str = "AUTO",
        target_bond_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Validates a Bon C (بيع مباشر) at the Caisse Desk.
        Supports pure cash or multi-tender split (Cash + Card + Client Wallet).
        Transitions order to PAID_PENDING_DISPATCH.
        """
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._ensure_bond_enum_schema(cursor, conn)
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Order_ID, Client_ID, Bond_Type, Total_Amount_TTC, Status
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order = cursor.fetchone()
            if not order:
                raise ValueError("Order not found.")
            if order["Status"] != "CONFIRMED_PENDING_PAYMENT":
                raise ValueError(f"Order cannot be paid in current status: {order['Status']}")

            converted_from = None
            if target_bond_type:
                converted_from = self._convert_order_bond_type_locked(
                    cursor, order, target_bond_type, cashier_user_id
                )

            cash_session_id = self._resolve_cash_session_id(cursor, cash_session_id)
            total_ttc = Decimal(str(order["Total_Amount_TTC"])).quantize(Decimal("0.01"))
            cash_dec = Decimal(str(amount_paid_cash or "0.00")).quantize(Decimal("0.01"))
            card_dec = Decimal(str(amount_paid_card or "0.00")).quantize(Decimal("0.01"))
            wallet_dec = Decimal(str(amount_paid_wallet or "0.00")).quantize(Decimal("0.01"))

            total_tendered = (cash_dec + card_dec + wallet_dec).quantize(Decimal("0.01"))
            if total_tendered < total_ttc:
                raise SplitPaymentMismatchException(
                    f"Paid amount ({total_tendered} DA) is less than total TTC ({total_ttc} DA)."
                )

            change_due = max(Decimal("0.00"), (total_tendered - total_ttc).quantize(Decimal("0.01")))
            net_cash_retained = max(Decimal("0.00"), (cash_dec - change_due).quantize(Decimal("0.01")))

            invoice_num = format_invoice_number("FAC-C", order_id)
            total_ht = (total_ttc / Decimal("1.19")).quantize(Decimal("0.01"))
            total_tva = (total_ttc - total_ht).quantize(Decimal("0.01"))

            norm_method = self._normalize_bon_payment_method(payment_method, cursor)
            cursor.execute(
                """
                INSERT INTO Sales_Invoices (
                    Invoice_No, Order_ID, Client_ID, Invoice_Date, Status,
                    Total_Amount_HT, Total_TVA, Total_Amount_TTC,
                    Created_By, Cash_Session_ID, Payment_Method,
                    Bond_Settlement_Type, Amount_Paid_Cash, Amount_Paid_Card,
                    Amount_Paid_Wallet, Amount_Remaining_Credit
                ) VALUES (%s, %s, %s, CURDATE(), 'Paid', %s, %s, %s, %s, %s, %s, 'BON_C_CASH', %s, %s, %s, 0.00)
                """,
                (
                    invoice_num,
                    int(order_id),
                    int(order["Client_ID"]),
                    total_ht,
                    total_tva,
                    total_ttc,
                    int(cashier_user_id),
                    int(cash_session_id) if cash_session_id else None,
                    norm_method,
                    net_cash_retained,
                    card_dec,
                    wallet_dec,
                ),
            )
            invoice_id = cursor.lastrowid

            # Debit client wallet if wallet balance was applied
            if wallet_dec > Decimal("0.00"):
                self._debit_client_wallet_locked(
                    cursor,
                    int(order["Client_ID"]),
                    wallet_dec,
                    invoice_id,
                    int(cashier_user_id),
                    f"Déduction portefeuille sur Bon C #{invoice_num}",
                    wallet_source=wallet_source,
                )

            # Update physical cash session for net cash retained
            if cash_session_id and net_cash_retained > Decimal("0.00"):
                cursor.execute(
                    """
                    UPDATE POS_Cash_Sessions
                    SET Expected_Cash = COALESCE(Expected_Cash, 0.00) + %s,
                        Expected_Card = COALESCE(Expected_Card, 0.00) + %s
                    WHERE Cash_Session_ID = %s
                    """,
                    (net_cash_retained, card_dec, int(cash_session_id)),
                )

            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Status = 'PAID_PENDING_DISPATCH'
                WHERE Order_ID = %s
                """,
                (int(order_id),),
            )

            conn.commit()
            return {
                "success": True,
                "invoice_id": invoice_id,
                "invoice_number": invoice_num,
                "net_cash_retained": float(net_cash_retained),
                "wallet_debited": float(wallet_dec),
                "change_due": float(change_due),
                "bond_type": order.get("Bond_Type") or "BON_C",
                "converted_from": converted_from,
                "status": "PAID_PENDING_DISPATCH",
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error validating Bon C: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def validate_bon_versement(
        self,
        order_id: int,
        cashier_user_id: int,
        cash_session_id: int,
        amount_paid_cash: Decimal,
        amount_paid_wallet: Decimal = Decimal("0.00"),
        payment_method: str = "Cash",
        wallet_source: str = "AUTO",
        target_bond_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Validates a Bon Versement created at Order Desk by recording the versement
        amount strictly entered at Caisse. Updates client debt if a remainder exists
        and marks the order COMPLETED without forwarding it to Sortie Magasin (Dispatch).
        """
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._ensure_bond_enum_schema(cursor, conn)
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Order_ID, Client_ID, Bond_Type, Total_Amount_TTC, Status
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order = cursor.fetchone()
            if not order:
                raise ValueError("Order not found.")
            if order["Status"] != "CONFIRMED_PENDING_PAYMENT":
                raise ValueError(f"Order cannot be settled in current status: {order['Status']}")

            converted_from = None
            if target_bond_type:
                converted_from = self._convert_order_bond_type_locked(
                    cursor, order, target_bond_type, cashier_user_id
                )

            cash_session_id = self._resolve_cash_session_id(cursor, cash_session_id)
            total_ttc = Decimal(str(order["Total_Amount_TTC"])).quantize(Decimal("0.01"))
            cash_dec = Decimal(str(amount_paid_cash or "0.00")).quantize(Decimal("0.01"))
            wallet_dec = Decimal(str(amount_paid_wallet or "0.00")).quantize(Decimal("0.01"))

            total_tendered = (cash_dec + wallet_dec).quantize(Decimal("0.01"))
            if total_tendered <= Decimal("0.00"):
                raise ValueError("Le montant du versement saisi en caisse doit être supérieur à 0 DA.")

            change_due = max(Decimal("0.00"), (total_tendered - total_ttc).quantize(Decimal("0.01")))
            net_cash_retained = max(Decimal("0.00"), (cash_dec - change_due).quantize(Decimal("0.01")))
            applied_total = min(total_ttc, total_tendered)
            remaining_credit = max(Decimal("0.00"), (total_ttc - applied_total).quantize(Decimal("0.01")))

            inv_status = "Paid" if remaining_credit <= Decimal("0.00") else "Partial"
            invoice_num = format_invoice_number("FAC-VRS", order_id)
            total_ht = (total_ttc / Decimal("1.19")).quantize(Decimal("0.01"))
            total_tva = (total_ttc - total_ht).quantize(Decimal("0.01"))

            norm_method = self._normalize_bon_payment_method(payment_method, cursor)
            paid_cash_col = net_cash_retained if norm_method == "Cash" else Decimal("0.00")
            paid_card_col = net_cash_retained if norm_method != "Cash" else Decimal("0.00")
            cursor.execute(
                """
                INSERT INTO Sales_Invoices (
                    Invoice_No, Order_ID, Client_ID, Invoice_Date, Status,
                    Total_Amount_HT, Total_TVA, Total_Amount_TTC,
                    Created_By, Cash_Session_ID, Payment_Method,
                    Bond_Settlement_Type, Amount_Paid_Cash, Amount_Paid_Card,
                    Amount_Paid_Wallet, Amount_Remaining_Credit
                ) VALUES (%s, %s, %s, CURDATE(), %s, %s, %s, %s, %s, %s, %s, 'BON_VERSEMENT', %s, %s, %s, %s)
                """,
                (
                    invoice_num,
                    int(order_id),
                    int(order["Client_ID"]),
                    inv_status,
                    total_ht,
                    total_tva,
                    total_ttc,
                    int(cashier_user_id),
                    int(cash_session_id) if cash_session_id else None,
                    norm_method,
                    paid_cash_col,
                    paid_card_col,
                    wallet_dec,
                    remaining_credit,
                ),
            )
            invoice_id = cursor.lastrowid

            if wallet_dec > Decimal("0.00"):
                self._debit_client_wallet_locked(
                    cursor,
                    int(order["Client_ID"]),
                    wallet_dec,
                    invoice_id,
                    int(cashier_user_id),
                    f"Déduction portefeuille sur Bon Versement #{invoice_num}",
                    wallet_source=wallet_source,
                )

            if cash_session_id and net_cash_retained > Decimal("0.00"):
                cursor.execute(
                    """
                    UPDATE POS_Cash_Sessions
                    SET Expected_Cash = COALESCE(Expected_Cash, 0.00) + %s
                    WHERE Cash_Session_ID = %s
                    """,
                    (net_cash_retained, int(cash_session_id)),
                )

            if remaining_credit > Decimal("0.00"):
                cursor.execute(
                    """
                    UPDATE Clients
                    SET Current_Debt = COALESCE(Current_Debt, 0.00) + %s
                    WHERE Client_ID = %s
                    """,
                    (remaining_credit, int(order["Client_ID"])),
                )

            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Status = 'COMPLETED', Updated_At = NOW()
                WHERE Order_ID = %s
                """,
                (int(order_id),),
            )

            conn.commit()
            return {
                "success": True,
                "invoice_id": invoice_id,
                "invoice_number": invoice_num,
                "net_cash_retained": float(net_cash_retained),
                "wallet_debited": float(wallet_dec),
                "remaining_credit": float(remaining_credit),
                "change_due": float(change_due),
                "bond_type": order.get("Bond_Type") or "BON_VERSEMENT",
                "converted_from": converted_from,
                "status": "COMPLETED",
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error validating Bon Versement: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def authorize_bon_credit(
        self,
        order_id: int,
        cashier_user_id: int,
        cash_session_id: int,
        admin_user_id: int,
        admin_pin_or_pwd: str,
        admin_notes: str = "Accord superviseur Bon Crédit",
        terminal_ip: str = "127.0.0.1",
        downpayment_cash: Decimal = Decimal("0.00"),
        downpayment_wallet: Decimal = Decimal("0.00"),
        installments_count: int = 1,
        wallet_source: str = "AUTO",
        payment_method: str = "Cash",
        target_bond_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Authorizes a Bon Crédit (بيع بالأجل) at the Caisse Desk.
        - Requires Administrator authentication (password/PIN verified against Admin user record).
        - Supports partial advance payment in Caisse (downpayment_cash / downpayment_wallet) OR 100% credit.
        - Enforces Client Credit_Limit ceiling against (Current_Debt + Remaining_Credit).
        - Logs immutable audit trail in Sales_Invoices_Credit_Approvals.
        """
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._ensure_bond_enum_schema(cursor, conn)
            self._safe_start_transaction(conn)

            # 1. Verify Admin user & password/PIN
            cursor.execute(
                """
                SELECT User_ID, Username, Password, Role, Permissions
                FROM Users
                WHERE User_ID = %s AND Is_Active = 1
                """,
                (int(admin_user_id),),
            )
            admin = cursor.fetchone()
            if not admin:
                raise SecurityViolationException("Provided user is not an active Administrator.")

            perms_raw = admin.get("Permissions") or {}
            if isinstance(perms_raw, str):
                import json
                try:
                    perms_raw = json.loads(perms_raw)
                except Exception:
                    perms_raw = {}

            role_low = str(admin.get("Role") or "").strip().lower()
            has_credit_auth_perm = bool(
                role_low in ("admin", "administrateur", "superadmin")
                or (
                    isinstance(perms_raw, dict)
                    and (
                        perms_raw.get("tab_desk_credit_auth")
                        or perms_raw.get("CREDIT_ADMIN_AUTHORIZE")
                        or perms_raw.get("admin")
                        or perms_raw.get("*")
                    )
                )
            )
            if not has_credit_auth_perm:
                raise SecurityViolationException(
                    "Frontline cashiers are denied Bon Crédit authorization authority. Permission required."
                )

            stored_pwd = admin.get("Password") or admin.get("Password_Hash") or ""
            if not _verify_password_secret(admin_pin_or_pwd, stored_pwd):
                raise SecurityViolationException("Invalid Administrator password or PIN.")

            # 2. Lock Order & Client Record (SELECT ... FOR UPDATE)
            cursor.execute(
                """
                SELECT o.Order_ID, o.Client_ID, o.Bond_Type, o.Total_Amount_TTC, o.Status,
                       c.Credit_Limit, COALESCE(c.Current_Debt, 0.00) AS Current_Debt
                FROM Sales_Orders_Theoretical o
                JOIN Clients c ON o.Client_ID = c.Client_ID
                WHERE o.Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            res = cursor.fetchone()
            if not res:
                raise ValueError("Order or Client not found.")

            converted_from = None
            if target_bond_type:
                converted_from = self._convert_order_bond_type_locked(
                    cursor, res, target_bond_type, cashier_user_id
                )

            total_ttc = Decimal(str(res["Total_Amount_TTC"])).quantize(Decimal("0.01"))
            dp_cash = Decimal(str(downpayment_cash or "0.00")).quantize(Decimal("0.01"))
            dp_wallet = Decimal(str(downpayment_wallet or "0.00")).quantize(Decimal("0.01"))
            total_downpayment = (dp_cash + dp_wallet).quantize(Decimal("0.01"))

            if total_downpayment > total_ttc:
                raise SplitPaymentMismatchException("Downpayment cannot exceed order Total TTC.")

            remaining_credit = (total_ttc - total_downpayment).quantize(Decimal("0.01"))
            prior_debt = Decimal(str(res["Current_Debt"])).quantize(Decimal("0.01"))
            credit_limit = Decimal(str(res["Credit_Limit"])).quantize(Decimal("0.01"))
            new_total_debt = (prior_debt + remaining_credit).quantize(Decimal("0.01"))

            if credit_limit > Decimal("0.00") and new_total_debt > credit_limit:
                raise ValueError(
                    f"Credit ceiling exceeded. Limit: {credit_limit}, Prior Debt: {prior_debt}, "
                    f"Requested Credit: {remaining_credit}, New Total Debt: {new_total_debt}"
                )

            # 3. Create Bon Crédit Invoice
            cash_session_id = self._resolve_cash_session_id(cursor, cash_session_id)
            inv_num = format_invoice_number("FAC-CR", order_id)
            total_ht = (total_ttc / Decimal("1.19")).quantize(Decimal("0.01"))
            total_tva = (total_ttc - total_ht).quantize(Decimal("0.01"))
            norm_method = self._normalize_bon_payment_method(payment_method, cursor)
            if dp_cash > Decimal("0.00") and norm_method != "Cash":
                cursor.execute(
                    """
                    INSERT INTO Sales_Invoices (
                        Invoice_No, Order_ID, Client_ID, Invoice_Date, Status,
                        Total_Amount_HT, Total_TVA, Total_Amount_TTC,
                        Created_By, Cash_Session_ID, Payment_Method,
                        Bond_Settlement_Type, Amount_Paid_Cash, Amount_Paid_Card,
                        Amount_Paid_Wallet, Amount_Remaining_Credit
                    ) VALUES (%s, %s, %s, CURDATE(), 'Validated', %s, %s, %s, %s, %s, %s, 'BON_CREDIT', 0.00, %s, %s, %s)
                    """,
                    (
                        inv_num,
                        int(order_id),
                        int(res["Client_ID"]),
                        total_ht,
                        total_tva,
                        total_ttc,
                        int(cashier_user_id),
                        int(cash_session_id) if cash_session_id else None,
                        norm_method,
                        dp_cash,
                        dp_wallet,
                        remaining_credit,
                    ),
                )
            else:
                cursor.execute(
                    """
                    INSERT INTO Sales_Invoices (
                        Invoice_No, Order_ID, Client_ID, Invoice_Date, Status,
                        Total_Amount_HT, Total_TVA, Total_Amount_TTC,
                        Created_By, Cash_Session_ID, Payment_Method,
                        Bond_Settlement_Type, Amount_Paid_Cash, Amount_Paid_Wallet,
                        Amount_Remaining_Credit
                    ) VALUES (%s, %s, %s, CURDATE(), 'Validated', %s, %s, %s, %s, %s, 'Other', 'BON_CREDIT', %s, %s, %s)
                    """,
                    (
                        inv_num,
                        int(order_id),
                        int(res["Client_ID"]),
                        total_ht,
                        total_tva,
                        total_ttc,
                        int(cashier_user_id),
                        int(cash_session_id) if cash_session_id else None,
                        dp_cash,
                        dp_wallet,
                        remaining_credit,
                    ),
                )
            invoice_id = cursor.lastrowid

            # 4. Debit wallet if downpayment_wallet > 0
            if dp_wallet > Decimal("0.00"):
                self._debit_client_wallet_locked(
                    cursor,
                    int(res["Client_ID"]),
                    dp_wallet,
                    invoice_id,
                    int(cashier_user_id),
                    f"Acompte portefeuille sur Bon Crédit #{inv_num}",
                    wallet_source=wallet_source,
                )

            # 5. Update physical Caisse session if cash downpayment was paid
            if cash_session_id and dp_cash > Decimal("0.00"):
                cursor.execute(
                    """
                    UPDATE POS_Cash_Sessions
                    SET Expected_Cash = COALESCE(Expected_Cash, 0.00) + %s
                    WHERE Cash_Session_ID = %s
                    """,
                    (dp_cash, int(cash_session_id)),
                )

            # 6. Record immutable Admin Approval Audit Log
            auth_hash = hashlib.sha256(
                f"{order_id}:{admin_user_id}:{remaining_credit}:{datetime.now().isoformat()}".encode("utf-8")
            ).hexdigest()
            cursor.execute(
                """
                INSERT INTO Sales_Invoices_Credit_Approvals (
                    Invoice_ID, Order_ID, Client_ID, Admin_User_ID,
                    Authorization_Code_Hash, Client_Prior_Debt, Client_Credit_Limit,
                    Approved_Credit_Amount, Downpayment_Amount, Admin_Notes, Terminal_IP
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    invoice_id,
                    int(order_id),
                    int(res["Client_ID"]),
                    int(admin_user_id),
                    auth_hash,
                    prior_debt,
                    credit_limit,
                    remaining_credit,
                    total_downpayment,
                    admin_notes,
                    terminal_ip,
                ),
            )

            # 7. Update Client Outstanding Debt
            cursor.execute(
                """
                UPDATE Clients
                SET Current_Debt = COALESCE(Current_Debt, 0.00) + %s
                WHERE Client_ID = %s
                """,
                (remaining_credit, int(res["Client_ID"])),
            )

            # 8. Generate Payment Schedule Installments
            if remaining_credit > Decimal("0.00") and installments_count >= 1:
                inst_count = max(1, int(installments_count))
                base_inst = (remaining_credit / inst_count).quantize(Decimal("0.01"))
                allocated = Decimal("0.00")
                for idx in range(1, inst_count + 1):
                    amt = (remaining_credit - allocated) if idx == inst_count else base_inst
                    allocated += amt
                    due_dt = (date.today() + timedelta(days=30 * idx)).isoformat()
                    cursor.execute(
                        """
                        INSERT INTO Client_Payment_Schedules (
                            Invoice_ID, Client_ID, Installment_Number, Due_Date, Amount_Due, Status
                        ) VALUES (%s, %s, %s, %s, %s, 'PENDING')
                        """,
                        (invoice_id, int(res["Client_ID"]), idx, due_dt, amt),
                    )

            # 9. Advance Order to Dispatch Queue
            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Status = 'APPROVED_CREDIT_PENDING_DISPATCH'
                WHERE Order_ID = %s
                """,
                (int(order_id),),
            )

            conn.commit()
            return {
                "success": True,
                "invoice_id": invoice_id,
                "invoice_number": inv_num,
                "approved_credit_amount": float(remaining_credit),
                "downpayment_paid": float(total_downpayment),
                "new_client_debt": float(new_total_debt),
                "bond_type": res.get("Bond_Type") or "BON_CREDIT",
                "converted_from": converted_from,
                "status": "APPROVED_CREDIT_PENDING_DISPATCH",
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error authorizing Bon Crédit: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def validate_bon_livraison_advance(
        self,
        order_id: int,
        cashier_user_id: int,
        cash_session_id: Optional[int],
        advance_cash: Decimal = Decimal("0.00"),
        advance_wallet: Decimal = Decimal("0.00"),
        wallet_source: str = "AUTO",
        payment_method: str = "Cash",
        target_bond_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Validates a Bon de Livraison (سند توصيل مع الدفع عند الاستلام) at the Caisse before dispatch.
        Allows recording an optional advance deposit (تسبيق مالي) in Caisse, unlocking the order for Dispatch,
        with the remaining balance to be settled upon delivery return.
        """
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._ensure_bond_enum_schema(cursor, conn)
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Order_ID, Client_ID, Bond_Type, Total_Amount_TTC, Status
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order = cursor.fetchone()
            if not order:
                raise ValueError("Order not found.")

            converted_from = None
            if target_bond_type:
                converted_from = self._convert_order_bond_type_locked(
                    cursor, order, target_bond_type, cashier_user_id
                )

            cash_session_id = self._resolve_cash_session_id(cursor, cash_session_id)
            total_ttc = Decimal(str(order["Total_Amount_TTC"])).quantize(Decimal("0.01"))
            adv_cash_raw = max(Decimal("0.00"), Decimal(str(advance_cash or "0.00")).quantize(Decimal("0.01")))
            adv_wallet_raw = max(Decimal("0.00"), Decimal(str(advance_wallet or "0.00")).quantize(Decimal("0.01")))

            # Cap wallet deduction at order Total TTC, and compute change due if cash tendered exceeds remaining TTC
            adv_wallet = min(adv_wallet_raw, total_ttc).quantize(Decimal("0.01"))
            max_cash_needed = max(Decimal("0.00"), (total_ttc - adv_wallet).quantize(Decimal("0.01")))
            change_due = max(Decimal("0.00"), (adv_cash_raw - max_cash_needed).quantize(Decimal("0.01")))
            adv_cash = min(adv_cash_raw, max_cash_needed).quantize(Decimal("0.01"))
            total_advance = (adv_cash + adv_wallet).quantize(Decimal("0.01"))

            remaining_cod = max(Decimal("0.00"), (total_ttc - total_advance).quantize(Decimal("0.01")))
            inv_num = format_invoice_number("BL-LIV", order_id)
            total_ht = (total_ttc / Decimal("1.19")).quantize(Decimal("0.01"))
            total_tva = (total_ttc - total_ht).quantize(Decimal("0.01"))
            inv_status = "Paid" if remaining_cod == Decimal("0.00") else "Validated"
            norm_method = self._normalize_bon_payment_method(payment_method, cursor)
            if adv_cash > Decimal("0.00") and norm_method != "Cash":
                cursor.execute(
                    """
                    INSERT INTO Sales_Invoices (
                        Invoice_No, Order_ID, Client_ID, Invoice_Date, Status,
                        Total_Amount_HT, Total_TVA, Total_Amount_TTC,
                        Created_By, Cash_Session_ID, Payment_Method,
                        Bond_Settlement_Type, Amount_Paid_Cash, Amount_Paid_Card,
                        Amount_Paid_Wallet, Amount_Remaining_Credit, Delivery_Status
                    ) VALUES (%s, %s, %s, CURDATE(), %s, %s, %s, %s, %s, %s, %s, 'BON_LIVRAISON', 0.00, %s, %s, %s, 'PENDING_DISPATCH')
                    """,
                    (
                        inv_num,
                        int(order_id),
                        int(order["Client_ID"]),
                        inv_status,
                        total_ht,
                        total_tva,
                        total_ttc,
                        int(cashier_user_id),
                        int(cash_session_id) if cash_session_id else None,
                        norm_method,
                        adv_cash,
                        adv_wallet,
                        remaining_cod,
                    ),
                )
            else:
                cursor.execute(
                    """
                    INSERT INTO Sales_Invoices (
                        Invoice_No, Order_ID, Client_ID, Invoice_Date, Status,
                        Total_Amount_HT, Total_TVA, Total_Amount_TTC,
                        Created_By, Cash_Session_ID, Payment_Method,
                        Bond_Settlement_Type, Amount_Paid_Cash, Amount_Paid_Wallet,
                        Amount_Remaining_Credit, Delivery_Status
                    ) VALUES (%s, %s, %s, CURDATE(), %s, %s, %s, %s, %s, %s, 'Cash', 'BON_LIVRAISON', %s, %s, %s, 'PENDING_DISPATCH')
                    """,
                    (
                        inv_num,
                        int(order_id),
                        int(order["Client_ID"]),
                        inv_status,
                        total_ht,
                        total_tva,
                        total_ttc,
                        int(cashier_user_id),
                        int(cash_session_id) if cash_session_id else None,
                        adv_cash,
                        adv_wallet,
                        remaining_cod,
                    ),
                )
            invoice_id = cursor.lastrowid

            if adv_wallet > Decimal("0.00"):
                self._debit_client_wallet_locked(
                    cursor,
                    int(order["Client_ID"]),
                    adv_wallet,
                    invoice_id,
                    int(cashier_user_id),
                    f"Avance portefeuille sur Bon de Livraison #{inv_num}",
                    wallet_source=wallet_source,
                )

            if cash_session_id and adv_cash > Decimal("0.00"):
                cursor.execute(
                    """
                    UPDATE POS_Cash_Sessions
                    SET Expected_Cash = COALESCE(Expected_Cash, 0.00) + %s
                    WHERE Cash_Session_ID = %s
                    """,
                    (adv_cash, int(cash_session_id)),
                )

            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Status = 'APPROVED_LIVRAISON_PENDING_DISPATCH'
                WHERE Order_ID = %s
                """,
                (int(order_id),),
            )

            conn.commit()
            return {
                "success": True,
                "invoice_id": invoice_id,
                "invoice_number": inv_num,
                "advance_paid": float(total_advance),
                "change_due": float(change_due),
                "remaining_on_delivery": float(remaining_cod),
                "bond_type": order.get("Bond_Type") or "BON_LIVRAISON",
                "converted_from": converted_from,
                "status": "APPROVED_LIVRAISON_PENDING_DISPATCH",
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error validating Bon de Livraison advance: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def settle_bon_livraison_cod(
        self,
        invoice_id: int,
        cashier_user_id: int,
        cash_session_id: Optional[int],
        collected_cash: Decimal,
        payment_method: str = "Cash",
    ) -> Dict[str, Any]:
        """
        Completes the remaining payment of a Bon de Livraison after delivery to the customer (استكمال الباقي بعد التوصيل).
        """
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Invoice_ID, Order_ID, Client_ID, Amount_Paid_Cash, Amount_Remaining_Credit
                FROM Sales_Invoices
                WHERE Invoice_ID = %s
                FOR UPDATE
                """,
                (int(invoice_id),),
            )
            inv = cursor.fetchone()
            if not inv:
                raise ValueError("Delivery invoice not found.")

            cash_session_id = self._resolve_cash_session_id(cursor, cash_session_id)
            rem_due = Decimal(str(inv.get("Amount_Remaining_Credit") or "0.00")).quantize(Decimal("0.01"))
            cash_in = Decimal(str(collected_cash)).quantize(Decimal("0.01"))
            if cash_in < rem_due:
                raise ValueError(f"Collected COD cash ({cash_in}) is less than remaining balance ({rem_due}).")

            norm_method = self._normalize_bon_payment_method(payment_method, cursor)
            if norm_method == "Cash":
                cursor.execute(
                    """
                    UPDATE Sales_Invoices
                    SET Status = 'Paid',
                        Amount_Paid_Cash = COALESCE(Amount_Paid_Cash, 0.00) + %s,
                        Amount_Remaining_Credit = 0.00,
                        Delivery_Status = 'DELIVERED_PAID'
                    WHERE Invoice_ID = %s
                    """,
                    (rem_due, int(invoice_id)),
                )
            else:
                cursor.execute(
                    """
                    UPDATE Sales_Invoices
                    SET Status = 'Paid',
                        Amount_Paid_Card = COALESCE(Amount_Paid_Card, 0.00) + %s,
                        Payment_Method = %s,
                        Amount_Remaining_Credit = 0.00,
                        Delivery_Status = 'DELIVERED_PAID'
                    WHERE Invoice_ID = %s
                    """,
                    (rem_due, norm_method, int(invoice_id)),
                )

            if cash_session_id and rem_due > Decimal("0.00"):
                cursor.execute(
                    """
                    UPDATE POS_Cash_Sessions
                    SET Expected_Cash = COALESCE(Expected_Cash, 0.00) + %s
                    WHERE Cash_Session_ID = %s
                    """,
                    (rem_due, int(cash_session_id)),
                )

            if inv.get("Order_ID"):
                cursor.execute(
                    """
                    UPDATE Sales_Orders_Theoretical
                    SET Status = 'COMPLETED'
                    WHERE Order_ID = %s
                    """,
                    (int(inv["Order_ID"]),),
                )

            conn.commit()
            return {
                "success": True,
                "invoice_id": int(invoice_id),
                "settled_cod_amount": float(rem_due),
                "delivery_status": "DELIVERED_PAID",
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error settling Bon de Livraison COD: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def cancel_or_remove_caisse_order(
        self,
        order_id: int,
        user_id: int = 1,
        reason: str = "Annulation / Retrait Caisse",
    ) -> Dict[str, Any]:
        """
        Cancels and removes an order pending in Caisse ('CONFIRMED_PENDING_PAYMENT' or 'DISPATCHED_PENDING_COD'),
        releases the reserved theoretical stock on Inventory_Batches, and marks the order status as 'CANCELLED'.
        """
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True) if hasattr(conn, "cursor") else None
        try:
            self._safe_start_transaction(conn)

            # 1. Lock and inspect order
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
                raise ValueError(f"Order #{order_id} not found.")

            current_status = str(order.get("Status") or "")
            if current_status not in ("CONFIRMED_PENDING_PAYMENT", "DISPATCHED_PENDING_COD"):
                raise ValueError(
                    f"Cannot cancel order '{order.get('Order_Number')}' in current status: {current_status}. "
                    "Only pending Caisse orders can be removed or cancelled."
                )

            # 2. Retrieve order lines
            cursor.execute(
                """
                SELECT Line_ID, Product_ID, Quantity_Ordered
                FROM Sales_Order_Lines_Theoretical
                WHERE Order_ID = %s
                """,
                (int(order_id),),
            )
            lines = cursor.fetchall() or []

            # 3. Release theoretical reservations on active batches
            for line in lines:
                prod_id = int(line["Product_ID"])
                qty_to_release = int(line["Quantity_Ordered"])
                if qty_to_release <= 0:
                    continue

                cursor.execute(
                    """
                    SELECT Batch_ID, COALESCE(Theoretical_Reserved_Qty, 0) AS Theoretical_Reserved_Qty
                    FROM Inventory_Batches
                    WHERE Product_ID = %s AND Theoretical_Reserved_Qty > 0
                    ORDER BY Batch_ID DESC
                    FOR UPDATE
                    """,
                    (prod_id,),
                )
                batches = cursor.fetchall() or []
                remaining = qty_to_release
                for b in batches:
                    res_qty = int(b["Theoretical_Reserved_Qty"])
                    alloc = min(remaining, res_qty)
                    cursor.execute(
                        """
                        UPDATE Inventory_Batches
                        SET Theoretical_Reserved_Qty = GREATEST(0, Theoretical_Reserved_Qty - %s)
                        WHERE Batch_ID = %s
                        """,
                        (alloc, b["Batch_ID"]),
                    )
                    remaining -= alloc
                    if remaining <= 0:
                        break

            # 4. Set order Status to CANCELLED
            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Status = 'CANCELLED', Cancellation_Reason = %s
                WHERE Order_ID = %s
                """,
                (reason, int(order_id)),
            )

            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "order_number": order.get("Order_Number"),
                "status": "CANCELLED",
                "message": f"Order {order.get('Order_Number')} successfully cancelled and removed from Caisse.",
            }
        except Exception as err:
            if hasattr(conn, "rollback"):
                conn.rollback()
            logger.error(f"Failed to cancel/remove caisse order #{order_id}: {err}")
            raise
        finally:
            if cursor:
                cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    # =========================================================================
    # 4. DISPATCH DESK (مكتب إخراج السلع والمخزن - Bon de Sortie)
    # =========================================================================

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
                if order_row:
                    st = order_row.get("Status")
                    if st in ("CANCELLED", "REJECTED"):
                        raise SecurityViolationException(
                            f"Sortie physique non autorisée : La commande #{order_id} est annulée/rejetée ({st})."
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
                        SET Quantity_Current = GREATEST(0, Quantity_Current - 1),
                            Theoretical_Reserved_Qty = GREATEST(0, COALESCE(Theoretical_Reserved_Qty, 1) - 1)
                        WHERE Batch_ID = %s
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

    # =========================================================================
    # 4.1 TRANSPORTER / CHAUFFEUR MANAGEMENT & ASSIGNMENT ON BL / BON ROUGE
    # =========================================================================

    def _resolve_transporter_locked(
        self,
        cursor,
        transporter_id: Optional[int] = None,
        transporter_name: Optional[str] = None,
        transporter_phone: Optional[str] = None,
    ) -> tuple[Optional[int], Optional[str], Optional[str]]:
        """Resolves transporter ID, name, and phone from DB or explicit inputs."""
        t_id = int(transporter_id) if transporter_id else None
        t_name = str(transporter_name or "").strip() or None
        t_phone = str(transporter_phone or "").strip() or None

        if t_id:
            cursor.execute(
                """
                SELECT Transporter_ID, Full_Name, Phone
                FROM Transporters
                WHERE Transporter_ID = %s
                LIMIT 1
                """,
                (t_id,),
            )
            row = cursor.fetchone()
            if not row:
                raise ValueError(f"Transporteur #{t_id} introuvable.")
            t_name = str(row.get("Full_Name") or t_name or "").strip() or None
            if not t_phone:
                t_phone = str(row.get("Phone") or "").strip() or None
        return t_id, t_name, t_phone

    def get_transporters(self, active_only: bool = True) -> List[Dict[str, Any]]:
        """Returns registered transporters/drivers ordered alphabetically."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                self._ensure_transporter_schema(cursor, conn)
                where_sql = "WHERE Is_Active = 1" if active_only else ""
                cursor.execute(
                    f"""
                    SELECT Transporter_ID, Full_Name, COALESCE(Phone, '') AS Phone,
                           COALESCE(Vehicle_Info, '') AS Vehicle_Info,
                           COALESCE(Notes, '') AS Notes, Is_Active, Created_At
                    FROM Transporters
                    {where_sql}
                    ORDER BY Full_Name ASC, Transporter_ID ASC
                    """
                )
                return [dict(r) for r in (cursor.fetchall() or [])]
        except Exception as err:
            logger.error(f"Error fetching transporters: {err}")
            return []

    def create_transporter(
        self,
        full_name: str,
        phone: str = "",
        vehicle_info: str = "",
        notes: str = "",
    ) -> Dict[str, Any]:
        """Creates (or reuses by exact name) a transporter/driver record."""
        clean_name = str(full_name or "").strip()
        if not clean_name:
            raise ValueError("Le nom du transporteur est obligatoire.")
        clean_phone = str(phone or "").strip()
        clean_vehicle = str(vehicle_info or "").strip()
        clean_notes = str(notes or "").strip()

        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._ensure_transporter_schema(cursor, conn)
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Transporter_ID, Full_Name, COALESCE(Phone, '') AS Phone,
                       COALESCE(Vehicle_Info, '') AS Vehicle_Info
                FROM Transporters
                WHERE LOWER(TRIM(Full_Name)) = LOWER(%s)
                LIMIT 1
                """,
                (clean_name,),
            )
            existing = cursor.fetchone()
            if existing:
                if clean_phone and not existing.get("Phone"):
                    cursor.execute(
                        "UPDATE Transporters SET Phone = %s, Is_Active = 1 WHERE Transporter_ID = %s",
                        (clean_phone, existing["Transporter_ID"]),
                    )
                    existing["Phone"] = clean_phone
                else:
                    cursor.execute(
                        "UPDATE Transporters SET Is_Active = 1 WHERE Transporter_ID = %s",
                        (existing["Transporter_ID"],),
                    )
                conn.commit()
                return dict(existing)

            cursor.execute(
                """
                INSERT INTO Transporters (Full_Name, Phone, Vehicle_Info, Notes, Is_Active)
                VALUES (%s, %s, %s, %s, 1)
                """,
                (clean_name, clean_phone or None, clean_vehicle or None, clean_notes or None),
            )
            new_id = cursor.lastrowid
            conn.commit()
            return {
                "Transporter_ID": new_id,
                "Full_Name": clean_name,
                "Phone": clean_phone,
                "Vehicle_Info": clean_vehicle,
                "Notes": clean_notes,
                "Is_Active": 1,
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error creating transporter: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def assign_transporter_to_bon(
        self,
        order_id: int,
        transporter_id: Optional[int] = None,
        transporter_name: Optional[str] = None,
        transporter_phone: Optional[str] = None,
        user_id: int = 1,
        exit_bond_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Assigns or updates the transporter/driver on an order (BL / Bon) and its
        associated exit bond (Bon Rouge / Bon de Sortie) without re-scanning items
        or modifying stock.
        """
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._ensure_transporter_schema(cursor, conn)
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Order_ID, Order_Number, Bond_Type, Status
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order_row = cursor.fetchone()
            if not order_row:
                raise ValueError(f"Bon #{order_id} introuvable.")

            t_id, t_name, t_phone = self._resolve_transporter_locked(
                cursor,
                transporter_id=transporter_id,
                transporter_name=transporter_name,
                transporter_phone=transporter_phone,
            )
            if not t_id and not t_name:
                raise ValueError("Veuillez sélectionner ou saisir un transporteur.")

            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Transporter_ID = %s,
                    Transporter_Name = %s,
                    Transporter_Phone = %s,
                    Updated_At = NOW()
                WHERE Order_ID = %s
                """,
                (t_id, t_name, t_phone, int(order_id)),
            )

            target_exit_id = int(exit_bond_id) if exit_bond_id else None
            if not target_exit_id:
                cursor.execute(
                    """
                    SELECT Exit_Bond_ID
                    FROM Delivery_Exit_Bonds
                    WHERE Order_ID = %s AND Exit_Status = 'VALIDATED_EXIT'
                    ORDER BY Exit_Bond_ID DESC
                    LIMIT 1
                    """,
                    (int(order_id),),
                )
                deb_row = cursor.fetchone()
                if deb_row:
                    target_exit_id = int(deb_row["Exit_Bond_ID"])

            if target_exit_id:
                cursor.execute(
                    """
                    UPDATE Delivery_Exit_Bonds
                    SET Transporter_ID = %s,
                        Transporter_Name = %s,
                        Transporter_Phone = %s,
                        Transporter_Assigned_At = NOW(),
                        Transporter_Assigned_By_User_ID = %s
                    WHERE Exit_Bond_ID = %s
                    """,
                    (t_id, t_name, t_phone, int(user_id), target_exit_id),
                )

            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "order_number": order_row.get("Order_Number"),
                "exit_bond_id": target_exit_id,
                "transporter_id": t_id,
                "transporter_name": t_name or "",
                "transporter_phone": t_phone or "",
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error assigning transporter to bon #{order_id}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def validate_and_dispatch_items(
        self,
        order_id: int,
        invoice_id: int,
        storekeeper_user_id: int,
        scanned_items: List[Dict[str, Any]],
        exit_doc_type: str = "BON_SORTIE",
        force_admin_exit: bool = False,
        admin_user_id: Optional[int] = None,
        admin_pin_or_pwd: str = "",
        force_reason: str = "",
        transporter_id: Optional[int] = None,
        transporter_name: Optional[str] = None,
        transporter_phone: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Dispatches physical items for a confirmed order at Sortie Magasin and issues either
        a 'Bon de Sortie' (BON_SORTIE) or a 'Bon Rouge' (BON_ROUGE).
        Supports BOTH:
          - Product / Réf barcode tracking (decrements Inventory_Batches FIFO for Product_ID)
          - Unique Serial Number tracking (when scanned_code matches an IN_STOCK Product_Serials row)
          - Admin-authorized forced physical exit (`force_admin_exit=True`) requiring valid
            Administrator credentials and explicit authorization permission.
        """
        if not force_admin_exit and not scanned_items:
            raise ValueError("Au moins un article scanné est requis pour valider la sortie.")

        norm_doc_type = str(exit_doc_type or "BON_SORTIE").strip().upper()
        if norm_doc_type not in ("BON_SORTIE", "BON_ROUGE"):
            norm_doc_type = "BON_SORTIE"

        max_retries = 3
        for attempt in range(max_retries):
            conn = self._get_connection()
            cursor = conn.cursor(dictionary=True)
            try:
                self._ensure_transporter_schema(cursor, conn)
                self._safe_start_transaction(conn)

                admin_username = None
                if force_admin_exit:
                    if not admin_user_id or not str(admin_pin_or_pwd or "").strip():
                        raise SecurityViolationException(
                            "Authentification Administrateur requise pour forcer la sortie physique."
                        )
                    cursor.execute(
                        """
                        SELECT User_ID, Username, Password, Role, Permissions
                        FROM Users
                        WHERE User_ID = %s AND Is_Active = 1
                        """,
                        (int(admin_user_id),),
                    )
                    admin = cursor.fetchone()
                    if not admin:
                        raise SecurityViolationException("Compte Administrateur introuvable ou inactif.")

                    perms_raw = admin.get("Permissions") or {}
                    if isinstance(perms_raw, str):
                        import json
                        try:
                            perms_raw = json.loads(perms_raw)
                        except Exception:
                            perms_raw = {}

                    allowed_keys = (
                        "tab_desk_dispatch_force_auth",
                        "tab_inv_stock_auth",
                        "tab_desk_credit_auth",
                        "CREDIT_ADMIN_AUTHORIZE",
                    )
                    has_force_perm = bool(
                        isinstance(perms_raw, dict) and any(bool(perms_raw.get(k)) for k in allowed_keys)
                    )
                    if not has_force_perm:
                        raise SecurityViolationException(
                            "Sortie forcée refusée : ce compte ne dispose pas de la permission Administrateur requise."
                        )

                    stored_pwd = admin.get("Password") or admin.get("Password_Hash") or ""
                    if not _verify_password_secret(str(admin_pin_or_pwd), stored_pwd):
                        raise SecurityViolationException("Mot de passe / PIN Administrateur invalide.")
                    admin_username = str(admin.get("Username") or f"User#{admin_user_id}")

                cursor.execute(
                    """
                    SELECT Order_ID, Order_Number, Status, Bond_Type, Client_ID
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

                items_to_dispatch = list(scanned_items or [])
                if force_admin_exit and not items_to_dispatch:
                    cursor.execute(
                        """
                        SELECT Line_ID, Product_ID, Quantity_Ordered, Quantity_Dispatched
                        FROM Sales_Order_Lines_Theoretical
                        WHERE Order_ID = %s
                        FOR UPDATE
                        """,
                        (int(order_id),),
                    )
                    for l_row in cursor.fetchall() or []:
                        rem_q = max(0, int(l_row.get("Quantity_Ordered") or 0) - int(l_row.get("Quantity_Dispatched") or 0))
                        for _ in range(rem_q):
                            items_to_dispatch.append(
                                {
                                    "order_line_id": int(l_row["Line_ID"]),
                                    "product_id": int(l_row["Product_ID"]),
                                    "scanned_code": "FORCE_ADMIN_EXIT",
                                }
                            )
                if not items_to_dispatch:
                    raise ValueError("Aucun article restant à sortir pour ce bon.")

                # Resolve valid Invoice_ID if not provided
                resolved_inv_id = int(invoice_id or 0)
                if resolved_inv_id <= 0:
                    cursor.execute(
                        "SELECT Invoice_ID FROM Sales_Invoices WHERE Order_ID = %s AND Status != 'Cancelled' ORDER BY Invoice_ID DESC LIMIT 1",
                        (int(order_id),),
                    )
                    inv_lookup = cursor.fetchone()
                    resolved_inv_id = int(inv_lookup["Invoice_ID"]) if inv_lookup else int(order_id)

                prefix = "BRG" if norm_doc_type == "BON_ROUGE" else "BS"
                exit_num = f"{prefix}-{datetime.now().strftime('%Y%m%d')}-{order_id}-{int(datetime.now().timestamp() * 1000) % 10000:04d}"
                gate_pass = f"GATE-{hashlib.sha1(exit_num.encode('utf-8')).hexdigest()[:12].upper()}"
                doc_label = "Bon Rouge" if norm_doc_type == "BON_ROUGE" else "Bon de Sortie"
                clean_reason = str(force_reason or "").strip() or "Sortie physique forcée par Administrateur"
                logistics_note = f"Type: {norm_doc_type} ({doc_label})"
                if force_admin_exit:
                    logistics_note += f" | SORTIE FORCÉE ADMIN ({admin_username}, ID:{admin_user_id}) : {clean_reason}"

                t_id, t_name, t_phone = self._resolve_transporter_locked(
                    cursor,
                    transporter_id=transporter_id,
                    transporter_name=transporter_name,
                    transporter_phone=transporter_phone,
                )

                cursor.execute(
                    """
                    INSERT INTO Delivery_Exit_Bonds (
                        Exit_Bond_Number, Order_ID, Invoice_ID, Storekeeper_User_ID,
                        Security_Gate_Pass_Barcode, Exit_Status,
                        Transporter_ID, Transporter_Name, Transporter_Phone,
                        Transporter_Assigned_At, Transporter_Assigned_By_User_ID,
                        Logistics_Notes
                    ) VALUES (%s, %s, %s, %s, %s, 'VALIDATED_EXIT', %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        exit_num,
                        int(order_id),
                        resolved_inv_id,
                        int(storekeeper_user_id),
                        gate_pass,
                        t_id,
                        t_name,
                        t_phone,
                        datetime.now() if (t_id or t_name) else None,
                        int(storekeeper_user_id) if (t_id or t_name) else None,
                        logistics_note,
                    ),
                )
                exit_bond_id = cursor.lastrowid

                seen_serials = set()
                for scan in items_to_dispatch:
                    line_id = int(scan["order_line_id"])
                    code_raw = str(scan.get("scanned_code") or scan.get("serial_number") or "").strip()
                    is_forced_item = force_admin_exit and code_raw.upper() in ("", "FORCE_ADMIN_EXIT")
                    sn_clean = "" if is_forced_item else (SerialTrackingManager.sanitize_serial_number(code_raw) if code_raw else "")

                    cursor.execute(
                        """
                        SELECT Line_ID, Product_ID, Quantity_Ordered, Quantity_Dispatched, Unit_Price_TTC
                        FROM Sales_Order_Lines_Theoretical
                        WHERE Line_ID = %s
                        FOR UPDATE
                        """,
                        (line_id,),
                    )
                    line = cursor.fetchone()
                    if not line:
                        raise ValueError(f"Ligne de commande #{line_id} introuvable.")

                    prod_id = int(line["Product_ID"])
                    unit_sale_ttc = Decimal(str(line.get("Unit_Price_TTC") or "0.00")).quantize(Decimal("0.01"))

                    # Check if scanned code is a registered unique serial in Product_Serials
                    serial_record = None
                    if sn_clean:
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

                    if serial_record:
                        if sn_clean in seen_serials:
                            raise StateCollisionException(f"Double scan du N° de Série '{sn_clean}' sur le même bon.")
                        seen_serials.add(sn_clean)
                        if serial_record["Status"] != "IN_STOCK":
                            raise StateCollisionException(
                                f"N° de Série '{sn_clean}' non disponible en stock (Statut: {serial_record['Status']})."
                            )
                        if int(serial_record["Product_ID"]) != prod_id:
                            raise ValueError(
                                f"Incohérence modèle : le N° de Série '{sn_clean}' appartient au produit #{serial_record['Product_ID']}, attendu #{prod_id}."
                            )

                        serial_id = serial_record["Serial_ID"]
                        batch_id = serial_record["Batch_ID"]

                        cursor.execute(
                            """
                            INSERT INTO Delivery_Exit_Serials (
                                Exit_Bond_ID, Order_Line_ID, Product_ID, Serial_ID,
                                Scanned_Barcode, Scanned_By_User_ID
                            ) VALUES (%s, %s, %s, %s, %s, %s)
                            """,
                            (exit_bond_id, line_id, prod_id, serial_id, sn_clean, int(storekeeper_user_id)),
                        )
                        cursor.execute(
                            """
                            UPDATE Product_Serials
                            SET Status = 'DISPATCHED',
                                Customer_Warranty_Start = CURRENT_DATE(),
                                Customer_Warranty_End = DATE_ADD(CURRENT_DATE(), INTERVAL 24 MONTH),
                                Original_Sales_Invoice_ID = %s
                            WHERE Serial_ID = %s
                            """,
                            (resolved_inv_id, serial_id),
                        )
                        cursor.execute(
                            """
                            INSERT INTO Product_Serial_History (
                                Serial_ID, Previous_Status, New_Status, Voucher_Type,
                                Voucher_ID, Changed_By_User_ID, Action_Notes
                            ) VALUES (%s, 'IN_STOCK', 'DISPATCHED', 'BON_SORTIE', %s, %s, %s)
                            """,
                            (serial_id, exit_bond_id, int(storekeeper_user_id), f"{doc_label} Scan"),
                        )
                        cursor.execute(
                            """
                            UPDATE Inventory_Batches
                            SET Quantity_Current = GREATEST(0, Quantity_Current - 1),
                                Theoretical_Reserved_Qty = GREATEST(0, COALESCE(Theoretical_Reserved_Qty, 1) - 1)
                            WHERE Batch_ID = %s
                            """,
                            (batch_id,),
                        )
                        note_detail = f"{doc_label} {exit_num} - N° Série: {sn_clean} (Réf Commande #{order_id} | Prix: {unit_sale_ttc} DA)"
                    else:
                        # Product / Réf barcode tracking: decrement FIFO batch for Product_ID
                        cursor.execute(
                            """
                            SELECT Batch_ID, Quantity_Current, COALESCE(Theoretical_Reserved_Qty, 0) AS Theoretical_Reserved_Qty
                            FROM Inventory_Batches
                            WHERE Product_ID = %s AND Quantity_Current > 0
                            ORDER BY Batch_ID ASC
                            LIMIT 1
                            FOR UPDATE
                            """,
                            (prod_id,),
                        )
                        batch_row = cursor.fetchone()
                        batch_id = int(batch_row["Batch_ID"]) if batch_row else None
                        if batch_id is not None:
                            cursor.execute(
                                """
                                UPDATE Inventory_Batches
                                SET Quantity_Current = GREATEST(0, Quantity_Current - 1),
                                    Theoretical_Reserved_Qty = GREATEST(0, COALESCE(Theoretical_Reserved_Qty, 1) - 1)
                                WHERE Batch_ID = %s
                                """,
                                (batch_id,),
                            )
                        if is_forced_item:
                            note_detail = (
                                f"{doc_label} {exit_num} - [SORTIE FORCÉE ADMIN: {admin_username}] "
                                f"{clean_reason} (Réf Commande #{order_id} | Prix: {unit_sale_ttc} DA)"
                            )
                        else:
                            note_detail = f"{doc_label} {exit_num} - Code: {code_raw or 'REF'} (Réf Commande #{order_id} | Prix: {unit_sale_ttc} DA)"

                    cursor.execute(
                        """
                        UPDATE Sales_Order_Lines_Theoretical
                        SET Quantity_Dispatched = Quantity_Dispatched + 1
                        WHERE Line_ID = %s
                        """,
                        (line_id,),
                    )

                    # Record Physical Exit in Stock_Movement_Log (Traçabilité)
                    try:
                        cursor.execute(
                            "SELECT COALESCE(SUM(Quantity_Current), 0) AS Total_Stock FROM Inventory_Batches WHERE Product_ID = %s",
                            (prod_id,),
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
                                prod_id,
                                batch_id,
                                "Sale",
                                -1,
                                "Pièce",
                                note_detail,
                                int(storekeeper_user_id),
                                stk_after,
                            ),
                        )
                    except Exception as log_err:
                        logger.warning(f"Could not record Stock_Movement_Log for item exit {code_raw}: {log_err}")

                # Check if all order lines are fully dispatched
                cursor.execute(
                    """
                    SELECT SUM(GREATEST(0, Quantity_Ordered - Quantity_Dispatched)) AS Remaining_Units
                    FROM Sales_Order_Lines_Theoretical
                    WHERE Order_ID = %s
                    """,
                    (int(order_id),),
                )
                rem_row = cursor.fetchone()
                rem_units = int((rem_row.get("Remaining_Units") if isinstance(rem_row, dict) else rem_row[0]) or 0) if rem_row else 0

                if rem_units > 0:
                    next_status = "PARTIALLY_DISPATCHED"
                else:
                    next_status = "COMPLETED"
                    if order_row.get("Bond_Type") == "BON_LIVRAISON":
                        cursor.execute(
                            "SELECT Amount_Remaining_Credit FROM Sales_Invoices WHERE Invoice_ID = %s",
                            (resolved_inv_id,),
                        )
                        inv_row = cursor.fetchone()
                        if inv_row and Decimal(str(inv_row.get("Amount_Remaining_Credit") or "0.00")) > Decimal("0.00"):
                            next_status = "DISPATCHED_PENDING_COD"

                if t_id or t_name:
                    cursor.execute(
                        """
                        UPDATE Sales_Orders_Theoretical
                        SET Status = %s,
                            Transporter_ID = %s,
                            Transporter_Name = %s,
                            Transporter_Phone = %s,
                            Updated_At = NOW()
                        WHERE Order_ID = %s
                        """,
                        (next_status, t_id, t_name, t_phone, int(order_id)),
                    )
                else:
                    cursor.execute(
                        """
                        UPDATE Sales_Orders_Theoretical
                        SET Status = %s, Updated_At = NOW()
                        WHERE Order_ID = %s
                        """,
                        (next_status, int(order_id)),
                    )

                conn.commit()
                return {
                    "success": True,
                    "exit_bond_id": exit_bond_id,
                    "exit_bond_number": exit_num,
                    "exit_doc_type": norm_doc_type,
                    "gate_pass": gate_pass,
                    "financial_impact": "NONE",
                    "order_status": next_status,
                    "transporter_id": t_id,
                    "transporter_name": t_name or "",
                    "transporter_phone": t_phone or "",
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

    # =========================================================================
    # 5. BON DE RETOUR & VERSEMENT VIRTUEL (إرجاع السلع مع حماية سيولة الصندوق)
    # =========================================================================

    def process_bon_retour(
        self,
        original_invoice_id: int,
        client_id: int,
        received_by_user_id: int,
        return_reason: str,
        returned_serials: List[Dict[str, Any]],
        verify_dispatched_on_invoice: bool = True,
    ) -> Dict[str, Any]:
        """
        Processes a Bon de Retour (سند إرجاع) and issues a Versement Virtuel into the customer's wallet.
        - Verifies that each returned serial was actually dispatched on the referenced invoice (prevents Serial Swap Fraud).
        - Updates physical serial state based on inspection:
          - LIKE_NEW_RESTOCK / MINOR_BLEMISH_RESTOCK -> IN_STOCK (and increments batch Quantity_Current)
          - DEFECTIVE_NEEDS_SAV -> IN_SAV
          - SCRAP_TOTAL_LOSS -> SCRAPPED
        - Strictly credits Client_Wallets (RETURN_VIRTUAL_CREDIT) with ZERO impact on physical Caisse (Δ Till_Balance = 0.00 DA).
        """
        if not returned_serials:
            raise ValueError("Bon de Retour requires at least one returned serial item.")

        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._safe_start_transaction(conn)

            total_return_val = sum(
                Decimal(str(item["unit_credit_value"])).quantize(Decimal("0.01"))
                for item in returned_serials
            )
            ret_num, ret_seq, ret_yy = next_sequential_code(
                cursor,
                "Return_Bonds",
                "Return_Bond_Number",
                "BR-RET",
            )

            for _attempt in range(10):
                try:
                    cursor.execute(
                        """
                        INSERT INTO Return_Bonds (
                            Return_Bond_Number, Original_Invoice_ID, Client_ID,
                            Received_By_User_ID, Return_Reason, Total_Return_Value, Return_Status
                        ) VALUES (%s, %s, %s, %s, %s, %s, 'APPROVED_VIRTUAL_CREDITED')
                        """,
                        (
                            ret_num,
                            int(original_invoice_id),
                            int(client_id),
                            int(received_by_user_id),
                            return_reason,
                            total_return_val,
                        ),
                    )
                    break
                except mysql.connector.Error as err:
                    if getattr(err, "errno", None) == 1062:
                        ret_seq += 1
                        ret_num = format_sequential_code("BR-RET", ret_seq, year_2d=ret_yy)
                        continue
                    raise
            return_bond_id = cursor.lastrowid

            for item in returned_serials:
                sn_clean = SerialTrackingManager.sanitize_serial_number(item["serial_number"])
                condition = item.get("inspection_condition", "LIKE_NEW_RESTOCK")
                unit_val = Decimal(str(item["unit_credit_value"])).quantize(Decimal("0.01"))

                cursor.execute(
                    """
                    SELECT Serial_ID, Product_ID, Batch_ID, Status, Original_Sales_Invoice_ID
                    FROM Product_Serials
                    WHERE Serial_Number = %s
                    FOR UPDATE
                    """,
                    (sn_clean,),
                )
                s_row = cursor.fetchone()
                if not s_row:
                    raise SecurityViolationException(f"Returned serial '{sn_clean}' does not exist in registry.")

                if verify_dispatched_on_invoice and s_row.get("Original_Sales_Invoice_ID") is not None:
                    if int(s_row["Original_Sales_Invoice_ID"]) != int(original_invoice_id):
                        raise SecurityViolationException(
                            f"Serial mismatch: Serial '{sn_clean}' was never dispatched on Invoice #{original_invoice_id}."
                        )

                if condition in ("LIKE_NEW_RESTOCK", "MINOR_BLEMISH_RESTOCK"):
                    new_serial_status = "IN_STOCK"
                    cursor.execute(
                        """
                        UPDATE Inventory_Batches
                        SET Quantity_Current = Quantity_Current + 1
                        WHERE Batch_ID = %s
                        """,
                        (s_row["Batch_ID"],),
                    )
                    # Record Return in Stock_Movement_Log (Traçabilité)
                    try:
                        ret_prod_id = int(s_row["Product_ID"])
                        cursor.execute(
                            "SELECT SUM(Quantity_Current) AS Total_Stock FROM Inventory_Batches WHERE Product_ID = %s",
                            (ret_prod_id,),
                        )
                        stk_row = cursor.fetchone()
                        stk_after = (
                            (stk_row.get("Total_Stock") if isinstance(stk_row, dict) else stk_row[0])
                            if stk_row
                            else 0
                        )
                        cursor.execute(
                            """
                            INSERT INTO Stock_Movement_Log (
                                Product_ID, Batch_ID, Movement_Type, Qty_Change, Unit_Used,
                                Notes, User_ID, Transaction_Date, Stock_After
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, NOW(), %s)
                            """,
                            (
                                ret_prod_id,
                                s_row["Batch_ID"],
                                'Sale_Return',
                                1,
                                'Pièce',
                                f"Bon de Retour {ret_num} - N° Série: {sn_clean}",
                                int(received_by_user_id),
                                stk_after,
                            ),
                        )
                    except Exception as log_err:
                        logger.warning(f"Could not record Stock_Movement_Log for return {sn_clean}: {log_err}")
                elif condition == "DEFECTIVE_NEEDS_SAV":
                    new_serial_status = "IN_SAV"
                else:
                    new_serial_status = "SCRAPPED"

                cursor.execute(
                    """
                    UPDATE Product_Serials
                    SET Status = %s, Last_Inspected_At = CURRENT_TIMESTAMP
                    WHERE Serial_ID = %s
                    """,
                    (new_serial_status, s_row["Serial_ID"]),
                )

                cursor.execute(
                    """
                    INSERT INTO Return_Bond_Serials (
                        Return_Bond_ID, Serial_ID, Inspection_Condition, Unit_Credit_Value, Target_Batch_ID
                    ) VALUES (%s, %s, %s, %s, %s)
                    """,
                    (return_bond_id, s_row["Serial_ID"], condition, unit_val, s_row["Batch_ID"]),
                )

                cursor.execute(
                    """
                    INSERT INTO Product_Serial_History (
                        Serial_ID, Previous_Status, New_Status, Voucher_Type,
                        Voucher_ID, Changed_By_User_ID, Action_Notes
                    ) VALUES (%s, %s, %s, 'BON_RETOUR', %s, %s, %s)
                    """,
                    (
                        s_row["Serial_ID"],
                        s_row["Status"],
                        new_serial_status,
                        return_bond_id,
                        int(received_by_user_id),
                        f"Return condition: {condition}",
                    ),
                )

            # Issue Versement Virtuel into Client_Wallets (ZERO physical cash drawer impact!)
            wallet = self._get_or_create_wallet_locked(cursor, client_id)
            bal_before = wallet["Current_Balance"]
            bal_after = (bal_before + total_return_val).quantize(Decimal("0.01"))
            virt_after = (wallet["Virtual_Credit_Balance"] + total_return_val).quantize(Decimal("0.01"))

            cursor.execute(
                """
                INSERT INTO Client_Wallet_Transactions (
                    Wallet_ID, Client_ID, Transaction_Type, Amount,
                    Balance_Before, Balance_After, Source_Document_Type,
                    Source_Document_ID, Authorized_By_User_ID,
                    Affects_Physical_Caisse, Transaction_Notes
                ) VALUES (%s, %s, 'RETURN_VIRTUAL_CREDIT', %s, %s, %s, 'BON_RETOUR', %s, %s, FALSE, %s)
                """,
                (
                    wallet["Wallet_ID"],
                    int(client_id),
                    total_return_val,
                    bal_before,
                    bal_after,
                    return_bond_id,
                    int(received_by_user_id),
                    f"Versement Virtuel sur Bon de Retour {ret_num}",
                ),
            )
            wallet_tx_id = cursor.lastrowid

            cursor.execute(
                """
                UPDATE Client_Wallets
                SET Current_Balance = %s,
                    Virtual_Credit_Balance = %s,
                    Total_Lifetime_Credited = COALESCE(Total_Lifetime_Credited, 0.00) + %s,
                    Last_Transaction_At = CURRENT_TIMESTAMP
                WHERE Wallet_ID = %s
                """,
                (bal_after, virt_after, total_return_val, wallet["Wallet_ID"]),
            )

            cursor.execute(
                """
                UPDATE Return_Bonds
                SET Wallet_Credit_Transaction_ID = %s
                WHERE Return_Bond_ID = %s
                """,
                (wallet_tx_id, return_bond_id),
            )

            conn.commit()
            return {
                "success": True,
                "return_bond_id": return_bond_id,
                "return_bond_number": ret_num,
                "wallet_transaction_id": wallet_tx_id,
                "credited_virtual_amount": float(total_return_val),
                "new_wallet_balance": float(bal_after),
                "physical_till_delta": 0.0,
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error processing Bon de Retour: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    # =========================================================================
    # 6. QUEUE QUERIES FOR CAISSE & DISPATCH DESKS
    # =========================================================================

    def get_caisse_order_queue(self) -> List[Dict[str, Any]]:
        """Returns orders awaiting payment/validation at the Caisse Desk, including purchased product lines."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    """
                    SELECT
                        o.Order_ID, o.Order_Number, o.Client_ID,
                        COALESCE(c.Client_Name, 'Client Comptoir') AS Client_Name,
                        COALESCE(c.Phone, '') AS Client_Phone,
                        COALESCE(c.Credit_Limit, 0.00) AS Credit_Limit,
                        COALESCE(c.Current_Debt, 0.00) AS Current_Debt,
                        o.Bond_Type, o.Total_Amount_HT, o.Total_Amount_TTC,
                        o.Status, o.Payment_Method_Requested, o.Order_Date,
                        o.Delivery_Address, o.Delivery_Phone,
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
                            l.Line_Total_TTC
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
                cursor.execute(
                    """
                    SELECT
                        o.Order_ID, o.Order_Number, o.Client_ID,
                        COALESCE(c.Client_Name, 'Client Comptoir') AS Client_Name,
                        COALESCE(c.Phone, '') AS Client_Phone,
                        COALESCE(c.Credit_Limit, 0.00) AS Credit_Limit,
                        COALESCE(c.Current_Debt, 0.00) AS Current_Debt,
                        o.Bond_Type, o.Total_Amount_HT, o.Total_Amount_TTC,
                        o.Status, o.Payment_Method_Requested, o.Order_Date,
                        o.Delivery_Address, o.Delivery_Phone,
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
                        l.Line_Total_TTC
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

                    ord_item["Amount_Paid_So_Far"] = total_paid
                    ord_item["Amount_Remaining_Credit"] = remaining
                    ord_item["lines"] = lines_by_order.get(oid, [])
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
                        l.Line_Total_TTC
                    FROM Sales_Order_Lines_Theoretical l
                    LEFT JOIN Products_Master p ON l.Product_ID = p.Product_ID
                    WHERE l.Order_ID = %s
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
                self._ensure_transporter_schema(cursor, conn)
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
                        o.Bond_Type, o.Total_Amount_TTC, o.Status, o.Order_Date, o.Updated_At,
                        o.Transporter_ID,
                        COALESCE(o.Transporter_Name, '') AS Transporter_Name,
                        COALESCE(o.Transporter_Phone, '') AS Transporter_Phone,
                        i.Invoice_ID, i.Invoice_No,
                        (
                            SELECT deb.Exit_Bond_ID
                            FROM Delivery_Exit_Bonds deb
                            WHERE deb.Order_ID = o.Order_ID AND deb.Exit_Status = 'VALIDATED_EXIT'
                            ORDER BY deb.Exit_Bond_ID DESC LIMIT 1
                        ) AS Exit_Bond_ID,
                        (
                            SELECT deb.Exit_Bond_Number
                            FROM Delivery_Exit_Bonds deb
                            WHERE deb.Order_ID = o.Order_ID AND deb.Exit_Status = 'VALIDATED_EXIT'
                            ORDER BY deb.Exit_Bond_ID DESC LIMIT 1
                        ) AS Exit_Bond_Number,
                        (
                            SELECT deb.Logistics_Notes
                            FROM Delivery_Exit_Bonds deb
                            WHERE deb.Order_ID = o.Order_ID AND deb.Exit_Status = 'VALIDATED_EXIT'
                            ORDER BY deb.Exit_Bond_ID DESC LIMIT 1
                        ) AS Exit_Logistics_Notes,
                        (
                            SELECT deb.Exit_Timestamp
                            FROM Delivery_Exit_Bonds deb
                            WHERE deb.Order_ID = o.Order_ID AND deb.Exit_Status = 'VALIDATED_EXIT'
                            ORDER BY deb.Exit_Bond_ID DESC LIMIT 1
                        ) AS Exit_Timestamp
                    FROM Sales_Orders_Theoretical o
                    LEFT JOIN Clients c ON o.Client_ID = c.Client_ID
                    LEFT JOIN Sales_Invoices i ON o.Order_ID = i.Order_ID AND i.Status != 'Cancelled'
                    WHERE {status_filter}
                      AND o.Bond_Type != 'BON_VERSEMENT'
                    ORDER BY
                        CASE WHEN o.Status IN ('COMPLETED', 'DISPATCHED_PENDING_COD') THEN 1 ELSE 0 END ASC,
                        o.Updated_At DESC
                    LIMIT 300
                    """
                )
                orders = cursor.fetchall() or []
                for ord_item in orders:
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

                    cursor.execute(
                        """
                        SELECT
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
                            l.Quantity_Ordered, l.Quantity_Dispatched, l.Unit_Price_TTC, l.Line_Total_TTC
                        FROM Sales_Order_Lines_Theoretical l
                        JOIN Products_Master p ON l.Product_ID = p.Product_ID
                        WHERE l.Order_ID = %s
                        ORDER BY l.Line_ID ASC
                        """,
                        (ord_item["Order_ID"],),
                    )
                    ord_item["lines"] = cursor.fetchall() or []
                return orders
        except Exception as err:
            logger.error(f"Error fetching Dispatch order queue: {err}")
            return []

    # =========================================================================
    # 7. VERSEMENT & PAIEMENT LIVRAISON BON MANAGEMENT
    # =========================================================================

    def get_bons_with_payments(
        self,
        bond_type: str = "BON_VERSEMENT",
        search: str = "",
        status_filter: str = "ALL",
    ) -> List[Dict[str, Any]]:
        """
        Returns all non-cancelled bons of a specific Bond_Type (e.g. BON_VERSEMENT
        or BON_LIVRAISON) with aggregated paid amounts, remaining balance, and payment counts.
        """
        norm_type = (bond_type or "BON_VERSEMENT").strip().upper()
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    """
                    SELECT
                        o.Order_ID, o.Order_Number, o.Client_ID,
                        COALESCE(c.Client_Name, 'Client Comptoir') AS Client_Name,
                        COALESCE(c.Phone, '') AS Client_Phone,
                        o.Bond_Type, o.Total_Amount_HT, o.Total_Amount_TTC,
                        o.Status, o.Order_Date, o.Delivery_Address, o.Delivery_Phone,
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
                        ), 0) AS Subsequent_Count
                    FROM Sales_Orders_Theoretical o
                    LEFT JOIN Clients c ON o.Client_ID = c.Client_ID
                    LEFT JOIN Sales_Invoices i ON o.Order_ID = i.Order_ID AND i.Status != 'Cancelled'
                    WHERE o.Bond_Type = %s
                      AND o.Status != 'CANCELLED'
                    ORDER BY o.Order_Date DESC, o.Order_ID DESC
                    LIMIT 400
                    """,
                    (norm_type,),
                )
                rows = cursor.fetchall() or []

            q = (search or "").strip().lower()
            sf = (status_filter or "ALL").strip().upper()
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
                sub_count = int(item.get("Subsequent_Count") or 0)
                has_initial = 1 if (paid_cash + paid_card) > 0.009 else 0
                has_wallet = 1 if paid_wallet > 0.009 else 0
                pay_count = sub_count + has_initial + has_wallet

                if total_ttc > 0.0 and remaining <= 0.01:
                    pay_state = "PAID"
                elif total_paid > 0.01:
                    pay_state = "PARTIAL"
                else:
                    pay_state = "UNPAID"

                item["Initial_Paid"] = initial_paid
                item["Subsequent_Paid"] = round(sub_paid, 2)
                item["Total_Paid"] = total_paid
                item["Remaining_Amount"] = remaining
                item["Payments_Count"] = pay_count
                item["Payment_State"] = pay_state

                if sf == "UNPAID_PARTIAL" and pay_state == "PAID":
                    continue
                if sf == "PAID" and pay_state != "PAID":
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
                        o.Delivery_Address,
                        i.Invoice_ID, i.Invoice_No, i.Invoice_Date, i.Payment_Method,
                        COALESCE(i.Amount_Paid_Cash, 0.00) AS Amount_Paid_Cash,
                        COALESCE(i.Amount_Paid_Card, 0.00) AS Amount_Paid_Card,
                        COALESCE(i.Amount_Paid_Wallet, 0.00) AS Amount_Paid_Wallet
                    FROM Sales_Orders_Theoretical o
                    LEFT JOIN Clients c ON o.Client_ID = c.Client_ID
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
                                "editable": True,
                                "deletable": True,
                            }
                        )

                total_ttc = float(bon.get("Total_Amount_TTC") or 0.0)
                total_paid = round(initial_cash_card + paid_wallet + sub_paid, 2)
                remaining = max(0.0, round(total_ttc - total_paid, 2))
                bon["Total_Paid"] = total_paid
                bon["Remaining_Amount"] = remaining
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
                SELECT Order_ID, Client_ID, Bond_Type, Total_Amount_TTC, Status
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
                if other_paid + new_dec > total_ttc + Decimal("0.01"):
                    max_allowed = max(Decimal("0.00"), (total_ttc - other_paid).quantize(Decimal("0.01")))
                    raise ValueError(
                        f"Le nouveau montant dépasse le total du bon (max autorisé : {max_allowed} DA)."
                    )
                new_applied = min(new_dec, max(Decimal("0.00"), total_ttc - other_paid)).quantize(Decimal("0.01"))
                cursor.execute(
                    """
                    UPDATE Client_Payments
                    SET Amount = %s, Payment_Method = %s, Payment_Date = %s, Notes = %s
                    WHERE Payment_ID = %s
                    """,
                    (new_applied, norm_method, pay_date_str, note_clean, int(payment_id)),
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
                if other_paid + new_dec > total_ttc + Decimal("0.01"):
                    max_allowed = max(Decimal("0.00"), (total_ttc - other_paid).quantize(Decimal("0.01")))
                    raise ValueError(
                        f"Le nouveau montant dépasse le total du bon (max autorisé : {max_allowed} DA)."
                    )
                new_applied = min(new_dec, max(Decimal("0.00"), total_ttc - other_paid)).quantize(Decimal("0.01"))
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

    def delete_bon_payment(self, order_id: int, payment_id: int) -> Dict[str, Any]:
        """Deletes a subsequent Client_Payments installment from a Bon and restores remaining balance."""
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Order_ID, Client_ID, Bond_Type, Total_Amount_TTC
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


# Aliases matching docs service layer names
TheoreticalSalesService = BondLifecycleManager
CashierSettlementService = BondLifecycleManager
DispatchService = BondLifecycleManager
