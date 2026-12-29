# database/product_manager/_split_pairs.py

import logging
from typing import Any, Dict, List, Optional

class ProductSplitPairsMixin:
    """Split-pair linkage resolution, healing, and stock details."""

    _split_link_columns_ensured = False

    @classmethod
    def ensure_split_link_columns(cls, cursor) -> bool:
        """يضمن وجود أعمدة الربط بين نصفي المنتج المقسم (Split_Partner_ID / Split_Role / Split_Base_Name)."""
        if cls._split_link_columns_ensured:
            return True
        try:
            cls.ensure_linked_companions_table(cursor)
            cursor.execute("SHOW COLUMNS FROM Products_Master LIKE 'Split_%'")
            if not isinstance(getattr(cursor, "description", None), (list, tuple)):
                return False
            existing = set()
            for row in cursor.fetchall() or []:
                col = row.get("Field") if isinstance(row, dict) else row[0]
                if col:
                    existing.add(str(col))

            ddl_map = [
                ("Split_Partner_ID", "ALTER TABLE Products_Master ADD COLUMN Split_Partner_ID INT UNSIGNED NULL"),
                ("Split_Role", "ALTER TABLE Products_Master ADD COLUMN Split_Role VARCHAR(8) NULL"),
                ("Split_Base_Name", "ALTER TABLE Products_Master ADD COLUMN Split_Base_Name VARCHAR(255) NULL"),
            ]
            added = False
            for col_name, ddl in ddl_map:
                if col_name not in existing:
                    cursor.execute(ddl)
                    added = True
            if added:
                try:
                    cursor.execute(
                        "ALTER TABLE Products_Master ADD INDEX idx_pm_split_partner (Split_Partner_ID)"
                    )
                except Exception:
                    pass
            cls._split_link_columns_ensured = True
            return True
        except Exception as err:
            logging.warning(f"ensure_split_link_columns failed: {err}")
            return False

    @classmethod
    def resolve_split_pair(cls, cursor, product_id: int) -> Optional[Dict[str, Any]]:
        """
        يسترجع معلومات زوج المنتج المقسم (INT + EXT) إن كان منتجاً مقسماً،
        مع إصلاح الربط التلقائي للمنتجات المقسمة المضافة مسبقاً تحت عائلة SPLITE.
        """
        if not product_id:
            return None
        cls.ensure_split_link_columns(cursor)
        cursor.execute(
            """
            SELECT p.Product_ID, p.Product_Name, p.Family_ID, p.Barcode, p.Manuf_Cat_No,
                   p.Split_Partner_ID, p.Split_Role, p.Split_Base_Name,
                   COALESCE(pf.Is_Split, 0) AS Is_Split
            FROM Products_Master p
            LEFT JOIN Product_Families pf ON p.Family_ID = pf.Family_ID
            WHERE p.Product_ID = %s AND p.Deleted_At IS NULL
            LIMIT 1
            """,
            (int(product_id),),
        )
        if not isinstance(getattr(cursor, "description", None), (list, tuple)):
            return None
        cur_row = cls._row_to_dict(cursor, cursor.fetchone())
        if not cur_row:
            return None

        role = str(cur_row.get("Split_Role") or "").strip().upper()
        partner_id = cur_row.get("Split_Partner_ID")
        base_name = str(cur_row.get("Split_Base_Name") or "").strip()
        partner_row = None

        if partner_id and role in ("INT", "EXT"):
            cursor.execute(
                """
                SELECT Product_ID, Product_Name, Barcode, Manuf_Cat_No, Split_Role, Split_Base_Name
                FROM Products_Master
                WHERE Product_ID = %s AND Deleted_At IS NULL
                LIMIT 1
                """,
                (int(partner_id),),
            )
            partner_row = cls._row_to_dict(cursor, cursor.fetchone())

        if partner_row is None and cur_row.get("Is_Split"):
            p_name = str(cur_row.get("Product_Name") or "").strip()
            upper_name = p_name.upper()
            inferred_role = None
            inferred_partner_role = None
            if upper_name.endswith(" INT") and len(p_name) > 4:
                inferred_role = "INT"
                inferred_partner_role = "EXT"
                base_name = p_name[:-4].strip()
            elif upper_name.endswith(" EXT") and len(p_name) > 4:
                inferred_role = "EXT"
                inferred_partner_role = "INT"
                base_name = p_name[:-4].strip()

            if inferred_role and base_name:
                target_partner_name = f"{base_name} {inferred_partner_role}".upper()
                cursor.execute(
                    """
                    SELECT Product_ID, Product_Name, Barcode, Manuf_Cat_No, Split_Role, Split_Base_Name
                    FROM Products_Master
                    WHERE Family_ID = %s
                      AND Product_ID <> %s
                      AND Deleted_At IS NULL
                      AND UPPER(TRIM(Product_Name)) = %s
                    LIMIT 1
                    """,
                    (cur_row["Family_ID"], int(product_id), target_partner_name),
                )
                partner_row = cls._row_to_dict(cursor, cursor.fetchone())
                if partner_row:
                    role = inferred_role
                    int_pid = int(cur_row["Product_ID"]) if role == "INT" else int(partner_row["Product_ID"])
                    ext_pid = int(partner_row["Product_ID"]) if role == "INT" else int(cur_row["Product_ID"])
                    cursor.execute(
                        "UPDATE Products_Master SET Split_Partner_ID = %s, Split_Role = 'INT', Split_Base_Name = %s WHERE Product_ID = %s",
                        (ext_pid, base_name, int_pid),
                    )
                    cursor.execute(
                        "UPDATE Products_Master SET Split_Partner_ID = %s, Split_Role = 'EXT', Split_Base_Name = %s WHERE Product_ID = %s",
                        (int_pid, base_name, ext_pid),
                    )
                    cursor.execute(
                        """
                        INSERT INTO Product_Linked_Companions (Main_Product_ID, Companion_Product_ID, Qty_Per_Unit)
                        VALUES (%s, %s, 1)
                        ON DUPLICATE KEY UPDATE Qty_Per_Unit = 1
                        """,
                        (int_pid, ext_pid),
                    )

        if not partner_row or role not in ("INT", "EXT"):
            return None

        int_row = cur_row if role == "INT" else partner_row
        ext_row = partner_row if role == "INT" else cur_row
        int_id = int(int_row["Product_ID"])
        ext_id = int(ext_row["Product_ID"])
        if not base_name:
            raw_int_name = str(int_row.get("Product_Name") or "").strip()
            base_name = raw_int_name[:-4].strip() if raw_int_name.upper().endswith(" INT") else raw_int_name

        int_bc = str(int_row.get("Barcode") or "").strip()
        if not int_bc:
            int_bc = cls.ensure_product_barcode(cursor, int_id) or ""
        ext_bc = str(ext_row.get("Barcode") or "").strip()
        if not ext_bc:
            ext_bc = cls.ensure_product_barcode(cursor, ext_id) or ""

        return {
            "base_name": base_name,
            "int_id": int_id,
            "ext_id": ext_id,
            "int_name": str(int_row.get("Product_Name") or f"{base_name} INT"),
            "ext_name": str(ext_row.get("Product_Name") or f"{base_name} EXT"),
            "int_barcode": int_bc,
            "ext_barcode": ext_bc,
            "int_ref": str(int_row.get("Manuf_Cat_No") or "").strip(),
            "ext_ref": str(ext_row.get("Manuf_Cat_No") or "").strip(),
            "selected_role": role,
        }

    @classmethod
    def heal_unlinked_split_pairs(cls, cursor) -> bool:
        """يربط تلقائياً أي منتجات مقسمة موجودة تحت عائلة SPLITE لم تُربط بعد."""
        healed = False
        try:
            cls.ensure_split_link_columns(cursor)
            cursor.execute(
                """
                SELECT p.Product_ID
                FROM Products_Master p
                JOIN Product_Families pf ON p.Family_ID = pf.Family_ID
                WHERE pf.Is_Split = 1
                  AND p.Split_Partner_ID IS NULL
                  AND p.Deleted_At IS NULL
                  AND UPPER(TRIM(p.Product_Name)) LIKE '% INT'
                """
            )
            rows = cursor.fetchall() or []
            for r in rows:
                pid = r.get("Product_ID") if isinstance(r, dict) else r[0]
                if pid and cls.resolve_split_pair(cursor, int(pid)):
                    healed = True
        except Exception as err:
            logging.warning(f"heal_unlinked_split_pairs skipped: {err}")
        return healed

    def get_split_pair_stock_details(self, product_id: int, supplier_id: Optional[int] = None) -> Dict[str, Any]:
        """Retourne les 2 sous-produits (INT et EXT) d'un produit SPLITE avec leurs stocks et prix actuels."""
        result: Dict[str, Any] = {"is_split": False, "base_name": "", "items": []}
        if not product_id:
            return result
        try:
            with self.db.get_db_connection() as conn:
                try:
                    cursor = conn.cursor(dictionary=True, buffered=True)
                except TypeError:
                    cursor = conn.cursor(dictionary=True)
                pair = self.resolve_split_pair(cursor, int(product_id))
                if not pair:
                    return result
                conn.commit()
                sup_filter = ""
                params: List[Any] = [pair["int_id"], pair["ext_id"]]
                if supplier_id is not None:
                    sup_filter = "AND b.Supplier_ID = %s"
                    params_b = [int(supplier_id), pair["int_id"], pair["ext_id"]]
                else:
                    params_b = params
                join_cond = (
                    "ON p.Product_ID = b.Product_ID AND b.Supplier_ID = %s"
                    if supplier_id is not None
                    else "ON p.Product_ID = b.Product_ID"
                )
                cursor.execute(
                    f"""
                    SELECT
                        p.Product_ID,
                        p.Product_Name,
                        COALESCE(p.Split_Role, '') AS Split_Role,
                        COALESCE(p.Barcode, '') AS Barcode,
                        COALESCE(p.Manuf_Cat_No, '') AS Manuf_Cat_No,
                        COALESCE(SUM(CASE WHEN b.Status IN ('Available', 'ACTIVE') THEN b.Quantity_Current ELSE 0 END), 0) AS Stock_Qty,
                        COALESCE(SUM(CASE WHEN b.Status IN ('Available', 'ACTIVE') THEN GREATEST(0, CAST(b.Quantity_Current AS SIGNED) - CAST(COALESCE(b.Theoretical_Reserved_Qty, 0) AS SIGNED)) ELSE 0 END), 0) AS Available_Qty,
                        COALESCE(MAX(CASE WHEN b.Status IN ('Available', 'ACTIVE') THEN b.Unit_Price_Received ELSE 0 END), 0) AS Buy_Price,
                        COALESCE(MAX(CASE WHEN b.Status IN ('Available', 'ACTIVE') THEN b.Selling_Price_HT ELSE p.Default_Selling_Price_HT END), 0) AS Sell_Price
                    FROM Products_Master p
                    LEFT JOIN Inventory_Batches b {join_cond}
                    WHERE p.Product_ID IN (%s, %s) AND p.Deleted_At IS NULL
                    GROUP BY p.Product_ID, p.Product_Name, p.Split_Role, p.Barcode, p.Manuf_Cat_No
                    ORDER BY FIELD(COALESCE(p.Split_Role, ''), 'INT', 'EXT'), p.Product_ID ASC
                    """,
                    tuple(params_b),
                )
                items = [dict(r) for r in (cursor.fetchall() or [])]
                return {
                    "is_split": True,
                    "base_name": pair["base_name"],
                    "int_barcode": pair["int_barcode"],
                    "ext_barcode": pair["ext_barcode"],
                    "items": items,
                }
        except Exception as err:
            logging.error(f"get_split_pair_stock_details error: {err}")
            return result
