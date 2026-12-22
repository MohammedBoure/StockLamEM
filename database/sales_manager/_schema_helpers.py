# database/sales_manager/_schema_helpers.py

import logging
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

import mysql.connector

from ..pos_feature_manager import PAYMENT_METHODS, POSFeatureManager, money
from ..system_logger import active_user_id, log_methods
from ui.formatting import format_money


class SalesSchemaHelpersMixin:
    """Migration de schéma POS, expansion de produits associés, numérotation B2B et totaux."""

    def _ensure_sales_pos_schema(self):
        queries = [
            """
            CREATE TABLE IF NOT EXISTS POS_Terminals (
                Terminal_ID INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                Terminal_Code VARCHAR(100) NOT NULL UNIQUE,
                Terminal_Name VARCHAR(150) NOT NULL,
                Is_Active BOOLEAN DEFAULT TRUE,
                Created_At DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS POS_Cash_Sessions (
                Cash_Session_ID BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                Session_No VARCHAR(100) NOT NULL UNIQUE,
                Terminal_ID INT UNSIGNED NOT NULL,
                Opened_By INT UNSIGNED NULL,
                Closed_By INT UNSIGNED NULL,
                Status ENUM('Open', 'Closed', 'Cancelled') NOT NULL DEFAULT 'Open',
                Opening_Amount DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Expected_Cash DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Expected_Card DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Expected_Transfer DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Counted_Cash DECIMAL(15, 2) NULL,
                Cash_Difference DECIMAL(15, 2) NULL,
                Notes TEXT NULL,
                Opened_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                Closed_At DATETIME NULL,
                Next_Invoice_Seq INT UNSIGNED NOT NULL DEFAULT 1,
                FOREIGN KEY (Terminal_ID) REFERENCES POS_Terminals(Terminal_ID) ON UPDATE CASCADE,
                FOREIGN KEY (Opened_By) REFERENCES Users(User_ID) ON DELETE SET NULL,
                FOREIGN KEY (Closed_By) REFERENCES Users(User_ID) ON DELETE SET NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS Sales_Invoice_Sequences (
                Year_Num INT UNSIGNED NOT NULL PRIMARY KEY,
                Next_Seq INT UNSIGNED NOT NULL DEFAULT 1,
                Updated_At DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS POS_Sale_Payments (
                Payment_ID BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                Invoice_ID BIGINT UNSIGNED NOT NULL,
                Payment_Line_No INT UNSIGNED NOT NULL,
                Payment_Method VARCHAR(64) NOT NULL DEFAULT 'Cash',
                Amount DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Tendered_Amount DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Change_Amount DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Reference VARCHAR(150) NULL,
                Payment_UUID VARCHAR(80) NOT NULL UNIQUE,
                Created_By INT UNSIGNED NULL,
                Created_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (Invoice_ID) REFERENCES Sales_Invoices(Invoice_ID) ON DELETE CASCADE,
                FOREIGN KEY (Created_By) REFERENCES Users(User_ID) ON DELETE SET NULL,
                UNIQUE KEY uq_pos_sale_payment_line (Invoice_ID, Payment_Line_No)
            )
            """,
            "ALTER TABLE Sales_Invoices ADD COLUMN Invoice_No VARCHAR(100) NULL;",
            "ALTER TABLE Sales_Invoices ADD COLUMN Terminal_ID INT UNSIGNED NULL;",
            "ALTER TABLE Sales_Invoices ADD COLUMN Cash_Session_ID BIGINT UNSIGNED NULL;",
            "ALTER TABLE Sales_Invoices ADD COLUMN Sale_UUID VARCHAR(64) NULL;",
            "ALTER TABLE Sales_Invoices ADD COLUMN Payment_Method VARCHAR(64) NOT NULL DEFAULT 'Cash';",
        ]
        fk_constraints = [
            (
                "Sales_Invoices",
                "fk_sales_terminal",
                "ALTER TABLE Sales_Invoices ADD CONSTRAINT fk_sales_terminal FOREIGN KEY (Terminal_ID) REFERENCES POS_Terminals(Terminal_ID) ON DELETE SET NULL;",
            ),
            (
                "Sales_Invoices",
                "fk_sales_cash_session",
                "ALTER TABLE Sales_Invoices ADD CONSTRAINT fk_sales_cash_session FOREIGN KEY (Cash_Session_ID) REFERENCES POS_Cash_Sessions(Cash_Session_ID) ON DELETE SET NULL;",
            ),
        ]
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                for query in queries:
                    try:
                        cursor.execute(query)
                    except mysql.connector.Error as err:
                        if err.errno in (1060, 1061, 1022, 1826):
                            continue
                        logging.warning(f"Sales POS schema warning: {err}")

                for tbl, fk_name, fk_sql in fk_constraints:
                    try:
                        cursor.execute(
                            """
                            SELECT 1
                            FROM information_schema.TABLE_CONSTRAINTS
                            WHERE CONSTRAINT_SCHEMA = DATABASE()
                              AND TABLE_NAME = %s
                              AND CONSTRAINT_NAME = %s
                              AND CONSTRAINT_TYPE = 'FOREIGN KEY'
                            LIMIT 1
                            """,
                            (tbl, fk_name),
                        )
                        if cursor.fetchone():
                            continue
                        cursor.execute(fk_sql)
                    except mysql.connector.Error as err:
                        if err.errno in (1061, 1022, 1826) or (
                            err.errno == 1005 and "errno: 121" in str(err).lower()
                        ):
                            continue
                        logging.warning(f"Sales POS schema warning: {err}")

                for tbl in ("Sales_Invoices", "POS_Sale_Payments"):
                    try:
                        cursor.execute(f"SHOW COLUMNS FROM {tbl} LIKE 'Payment_Method'")
                        col = cursor.fetchone()
                        ctype = str((col.get("Type") if isinstance(col, dict) else col[1]) or "").lower() if col else ""
                        if ctype and not ctype.startswith("varchar(64"):
                            cursor.execute(
                                f"ALTER TABLE {tbl} MODIFY COLUMN Payment_Method VARCHAR(64) NOT NULL DEFAULT 'Cash'"
                            )
                    except mysql.connector.Error as err:
                        logging.warning(f"Sales POS Payment_Method migration warning on {tbl}: {err}")

                index_queries = [
                    ("Sales_Invoices", "uq_sales_invoice_no", "CREATE UNIQUE INDEX uq_sales_invoice_no ON Sales_Invoices(Invoice_No);"),
                    ("Sales_Invoices", "uq_sales_sale_uuid", "CREATE UNIQUE INDEX uq_sales_sale_uuid ON Sales_Invoices(Sale_UUID);"),
                    ("Sales_Invoices", "idx_sales_terminal", "CREATE INDEX idx_sales_terminal ON Sales_Invoices(Terminal_ID);"),
                    ("Sales_Invoices", "idx_sales_cash_session", "CREATE INDEX idx_sales_cash_session ON Sales_Invoices(Cash_Session_ID);"),
                    ("Sales_Invoice_Sequences", "idx_sales_invoice_sequences_updated", "CREATE INDEX idx_sales_invoice_sequences_updated ON Sales_Invoice_Sequences(Updated_At);"),
                ]
                for tbl, idx_name, idx_sql in index_queries:
                    try:
                        cursor.execute(f"SHOW INDEX FROM {tbl} WHERE Key_name = %s", (idx_name,))
                        if cursor.fetchone():
                            continue
                        cursor.execute(idx_sql)
                    except mysql.connector.Error as err:
                        if err.errno in (1061, 1022):
                            continue
                        logging.warning(f"Sales POS schema warning: {err}")
        except Exception as e:
            logging.error(f"Sales POS schema check failed: {e}", exc_info=True)


    def _invoice_year_from_date(self, invoice_date):
        try:
            return int(datetime.strptime(str(invoice_date), "%Y-%m-%d").year)
        except Exception:
            try:
                return int(str(invoice_date)[:4])
            except Exception:
                return datetime.now().year


    def _expand_sales_items_with_linked_companions(self, cursor, normalized_items: list, batch_totals: dict) -> None:
        """Auto-include linked 0-price companion products (or main product if companion is sold)."""
        try:
            from ..product_manager import ProductManager
            ProductManager.ensure_linked_companions_table(cursor)
            present_pids = {int(it["product_id"]) for it in normalized_items}
            for it in list(normalized_items):
                pid = int(it["product_id"])
                qty = Decimal(str(it["qty_sold"]))
                cursor.execute(
                    """
                    SELECT plc.Companion_Product_ID, plc.Qty_Per_Unit
                    FROM Product_Linked_Companions plc
                    JOIN Products_Master p ON p.Product_ID = plc.Companion_Product_ID AND p.Deleted_At IS NULL
                    WHERE plc.Main_Product_ID = %s
                    """,
                    (pid,),
                )
                partner_specs = [
                    (int(r["Companion_Product_ID"]), qty * Decimal(str(max(1, int(r.get("Qty_Per_Unit") or 1)))), True)
                    for r in (cursor.fetchall() or [])
                ]
                if not partner_specs:
                    cursor.execute(
                        """
                        SELECT plc.Main_Product_ID
                        FROM Product_Linked_Companions plc
                        JOIN Products_Master p ON p.Product_ID = plc.Main_Product_ID AND p.Deleted_At IS NULL
                        WHERE plc.Companion_Product_ID = %s
                        LIMIT 1
                        """,
                        (pid,),
                    )
                    pr = cursor.fetchone()
                    if pr:
                        main_pid = int(pr["Main_Product_ID"])
                        partner_specs.append((main_pid, qty, False))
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
                            partner_specs.append(
                                (int(sib["Companion_Product_ID"]), qty * Decimal(str(max(1, int(sib.get("Qty_Per_Unit") or 1)))), True)
                            )

                for partner_pid, partner_qty, is_comp in partner_specs:
                    if partner_pid in present_pids:
                        continue
                    cursor.execute(
                        """
                        SELECT Batch_ID, COALESCE(Selling_Price_HT, 0) AS Selling_Price_HT
                        FROM Inventory_Batches
                        WHERE Product_ID = %s AND Status IN ('Available', 'ACTIVE') AND Quantity_Current >= %s
                        ORDER BY Batch_ID ASC
                        LIMIT 1
                        """,
                        (partner_pid, partner_qty),
                    )
                    p_batch = cursor.fetchone()
                    if p_batch:
                        p_bid = int(p_batch["Batch_ID"])
                        present_pids.add(partner_pid)
                        p_price = Decimal("0.00") if is_comp else Decimal(str(p_batch.get("Selling_Price_HT") or 0))
                        normalized_items.append({
                            "product_id": partner_pid,
                            "batch_id": p_bid,
                            "qty_sold": partner_qty,
                            "unit_price_ht": p_price,
                            "discount_percent": Decimal("0"),
                            "tva_percent": Decimal("0"),
                        })
                        batch_totals[p_bid] = batch_totals.get(p_bid, Decimal('0')) + partner_qty
        except Exception as link_err:
            logging.warning(f"Linked companion expansion skipped in sales_manager: {link_err}")


    def _next_wholesale_doc_no(self, cursor, doc_type, doc_date):
        year_num = self._invoice_year_from_date(doc_date)
        prefix_map = {
            'Devis': 'DEV',
            'Bon de Commande': 'BC',
            'Bon de Livraison': 'BL',
            'Facture': 'FAC',
            'DEV': 'DEV',
            'BC': 'BC',
            'BL': 'BL',
            'FAC': 'FAC'
        }
        pfx = prefix_map.get(doc_type, 'WHS')
        cursor.execute(
            """
            SELECT MAX(CAST(SUBSTRING_INDEX(Invoice_No, '/', -1) AS UNSIGNED)) AS MaxSeq
            FROM Sales_Invoices
            WHERE Invoice_No LIKE %s
            """,
            (f"{pfx}-{year_num}/%",),
        )
        row = cursor.fetchone() or {}
        max_seq = row.get('MaxSeq') if isinstance(row, dict) else (row[0] if row else 0)
        seq = int(max_seq or 0) + 1
        return f"{pfx}-{year_num}/{seq:04d}"


    def _update_invoice_totals(self, cursor, invoice_id):
        """
        وظيفة داخلية لتحديث إجماليات الفاتورة بعد أي تغيير في التفاصيل.
        """
        query_totals = """
            SELECT 
                SUM(Line_Total_HT) as total_ht,
                SUM(Line_Total_TTC) as total_ttc,
                SUM((Qty_Sold * Unit_Price_HT) * (Discount_Percent/100)) as total_discount,
                SUM(Line_Total_TTC - Line_Total_HT) as total_tva
            FROM Sales_Details
            WHERE Invoice_ID = %s
        """
        cursor.execute(query_totals, (invoice_id,))
        totals = cursor.fetchone()
        
        if isinstance(totals, dict):
            total_ht = totals.get('total_ht') or 0.00
            total_ttc = totals.get('total_ttc') or 0.00
            total_discount = totals.get('total_discount') or 0.00
            total_tva = totals.get('total_tva') or 0.00
        else:
            total_ht = totals[0] if totals and totals[0] else 0.00
            total_ttc = totals[1] if totals and totals[1] else 0.00
            total_discount = totals[2] if totals and totals[2] else 0.00
            total_tva = totals[3] if totals and totals[3] else 0.00
        
        update_query = """
            UPDATE Sales_Invoices 
            SET Total_Amount_HT = %s, Total_Discount = %s, Total_TVA = %s, Total_Amount_TTC = %s, Updated_At = NOW()
            WHERE Invoice_ID = %s
        """
        cursor.execute(update_query, (total_ht, total_discount, total_tva, total_ttc, invoice_id))


