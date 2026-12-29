# database/product_manager/_companions.py

import logging
from typing import Any, Dict, List

class ProductCompanionsMixin:
    """Zero-price linked companion bundles table and bundle lookup queries."""

    @classmethod
    def ensure_linked_companions_table(cls, cursor) -> bool:
        """Crée la table Product_Linked_Companions si elle n'existe pas encore."""
        try:
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS Product_Linked_Companions (
                    Main_Product_ID INT UNSIGNED NOT NULL,
                    Companion_Product_ID INT UNSIGNED NOT NULL,
                    Qty_Per_Unit INT UNSIGNED NOT NULL DEFAULT 1,
                    Created_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (Main_Product_ID, Companion_Product_ID),
                    INDEX idx_plc_companion (Companion_Product_ID),
                    FOREIGN KEY (Main_Product_ID) REFERENCES Products_Master(Product_ID)
                        ON DELETE CASCADE ON UPDATE CASCADE,
                    FOREIGN KEY (Companion_Product_ID) REFERENCES Products_Master(Product_ID)
                        ON DELETE CASCADE ON UPDATE CASCADE
                )
                """
            )
            return True
        except Exception as err:
            logging.warning(f"ensure_linked_companions_table failed: {err}")
            return False

    def get_linked_bundle_for_product(self, product_id: int) -> Dict[str, Any]:
        """
        Résolution bidirectionnelle d'un produit lié :
        - Si `product_id` est un produit principal (A) -> retourne {main_product_id: A, companion_ids: [B1, ...], is_companion_triggered: False}.
        - Si `product_id` est un produit compagnon à prix 0 (B) lié à (A) -> retourne {main_product_id: A, companion_ids: [B, ...], is_companion_triggered: True}.
        - Sinon -> retourne {main_product_id: product_id, companion_ids: [], is_companion_triggered: False}.
        """
        pid = int(product_id)
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                self.ensure_linked_companions_table(cursor)
                cursor.execute(
                    """
                    SELECT plc.Companion_Product_ID, plc.Qty_Per_Unit
                    FROM Product_Linked_Companions plc
                    JOIN Products_Master p ON p.Product_ID = plc.Companion_Product_ID AND p.Deleted_At IS NULL
                    WHERE plc.Main_Product_ID = %s
                      AND COALESCE(p.Split_Role, '') <> 'EXT'
                    ORDER BY plc.Companion_Product_ID ASC
                    """,
                    (pid,),
                )
                direct = cursor.fetchall() or []
                if direct:
                    return {
                        "main_product_id": pid,
                        "companion_ids": [int(r["Companion_Product_ID"]) for r in direct],
                        "companion_qty_map": {int(r["Companion_Product_ID"]): max(1, int(r.get("Qty_Per_Unit") or 1)) for r in direct},
                        "is_companion_triggered": False,
                    }

                # Recherche inverse : le produit scanné/vendu est-il le compagnon (prix 0) d'un produit principal ?
                cursor.execute(
                    """
                    SELECT plc.Main_Product_ID
                    FROM Product_Linked_Companions plc
                    JOIN Products_Master p ON p.Product_ID = plc.Main_Product_ID AND p.Deleted_At IS NULL
                    WHERE plc.Companion_Product_ID = %s
                    ORDER BY plc.Created_At ASC
                    LIMIT 1
                    """,
                    (pid,),
                )
                parent_row = cursor.fetchone()
                if parent_row:
                    main_pid = int(parent_row["Main_Product_ID"])
                    cursor.execute(
                        """
                        SELECT plc.Companion_Product_ID, plc.Qty_Per_Unit
                        FROM Product_Linked_Companions plc
                        JOIN Products_Master p ON p.Product_ID = plc.Companion_Product_ID AND p.Deleted_At IS NULL
                        WHERE plc.Main_Product_ID = %s
                          AND COALESCE(p.Split_Role, '') <> 'EXT'
                        ORDER BY plc.Companion_Product_ID ASC
                        """,
                        (main_pid,),
                    )
                    sibs = cursor.fetchall() or []
                    return {
                        "main_product_id": main_pid,
                        "companion_ids": [int(r["Companion_Product_ID"]) for r in sibs],
                        "companion_qty_map": {int(r["Companion_Product_ID"]): max(1, int(r.get("Qty_Per_Unit") or 1)) for r in sibs},
                        "is_companion_triggered": True,
                    }
        except Exception as err:
            logging.warning(f"get_linked_bundle_for_product error for #{pid}: {err}")

        return {
            "main_product_id": pid,
            "companion_ids": [],
            "companion_qty_map": {},
            "is_companion_triggered": False,
        }

    def get_all_linked_companions_map(self) -> Dict[str, Dict[int, List[Dict]]]:
        """
        Retourne une carte groupée pour affichage rapide (sans requêtes N+1) :
        {
          "by_main": {main_pid: [{"Product_ID": ..., "Product_Name": ..., "Barcode": ...}, ...]},
          "by_companion": {comp_pid: [{"Product_ID": main_pid, "Product_Name": ..., "Barcode": ...}, ...]},
        }
        """
        result = {"by_main": {}, "by_companion": {}}
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                self.ensure_linked_companions_table(cursor)
                cursor.execute(
                    """
                    SELECT
                        plc.Main_Product_ID,
                        plc.Companion_Product_ID,
                        plc.Qty_Per_Unit,
                        pm.Product_Name AS Main_Name,
                        COALESCE(pm.Barcode, '') AS Main_Barcode,
                        pc.Product_Name AS Comp_Name,
                        COALESCE(pc.Barcode, '') AS Comp_Barcode
                    FROM Product_Linked_Companions plc
                    JOIN Products_Master pm ON pm.Product_ID = plc.Main_Product_ID AND pm.Deleted_At IS NULL
                    JOIN Products_Master pc ON pc.Product_ID = plc.Companion_Product_ID AND pc.Deleted_At IS NULL
                    ORDER BY plc.Main_Product_ID ASC, pc.Product_Name ASC
                    """
                )
                for row in cursor.fetchall() or []:
                    mpid = int(row["Main_Product_ID"])
                    cpid = int(row["Companion_Product_ID"])
                    result["by_main"].setdefault(mpid, []).append({
                        "Product_ID": cpid,
                        "Product_Name": row.get("Comp_Name") or "",
                        "Barcode": row.get("Comp_Barcode") or "",
                        "Qty_Per_Unit": int(row.get("Qty_Per_Unit") or 1),
                    })
                    result["by_companion"].setdefault(cpid, []).append({
                        "Product_ID": mpid,
                        "Product_Name": row.get("Main_Name") or "",
                        "Barcode": row.get("Main_Barcode") or "",
                        "Qty_Per_Unit": int(row.get("Qty_Per_Unit") or 1),
                    })
        except Exception as err:
            logging.warning(f"get_all_linked_companions_map error: {err}")
        return result
