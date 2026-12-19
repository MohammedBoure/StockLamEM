# database/inventory_batch_manager/_queries_pricing.py

import logging
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import mysql.connector

from ..system_logger import log_methods


@log_methods("InventoryBatchManager")
class BatchQueriesPricingMixin:
    """Consultation détaillée des lots et gestion des prix de vente."""

    def get_all_batches_with_details(self, include_zero_stock=False) -> List[Dict]:
        """
        جلب جميع الدفعات مع تفاصيل المنتج والمورد (تم تصحيح جلب اسم المورد).
        """
        try:
            with self.db.get_db_connection() as conn:
                # التأكد من تحديث البيانات
                if conn.is_connected():
                    conn.commit()

                cursor = conn.cursor(dictionary=True)
                from ..product_manager import ProductManager
                ProductManager.ensure_split_link_columns(cursor)
                if ProductManager.heal_unlinked_split_pairs(cursor):
                    conn.commit()
                has_ref_col = self._ensure_ref_code_column(cursor)
                has_obs_col = self._ensure_batch_observation_column(cursor) if hasattr(self, '_ensure_batch_observation_column') else False
                has_res_col = self._has_theoretical_reserved_column(cursor)
                obs_select = "B.Batch_Observation" if has_obs_col else "NULL AS Batch_Observation"
                reserved_select = (
                    "COALESCE(B.Theoretical_Reserved_Qty, 0) AS Theoretical_Reserved_Qty, "
                    "GREATEST(0, CAST(B.Quantity_Current AS SIGNED) - CAST(COALESCE(B.Theoretical_Reserved_Qty, 0) AS SIGNED)) AS Available_Qty"
                    if has_res_col
                    else "0 AS Theoretical_Reserved_Qty, B.Quantity_Current AS Available_Qty"
                )
                ref_select = "B.Ref_Code" if has_ref_col else "NULL AS Ref_Code"
                primary_ref_expr = (
                    "COALESCE(NULLIF(TRIM(B.Ref_Code), ''), NULLIF(TRIM(P.Manuf_Cat_No), ''))"
                    if has_ref_col else
                    "NULLIF(TRIM(P.Manuf_Cat_No), '')"
                )

                # شرط استبعاد المنتجات المحذوفة ودمج نصفي المنتج المقسم (SPLITE) في سطر واحد
                where_clauses = [
                    "P.Deleted_At IS NULL",
                    "NOT (COALESCE(P.Split_Role, '') = 'EXT' AND P.Split_Partner_ID IS NOT NULL)",
                ]

                if not include_zero_stock:
                    where_clauses.append("B.Quantity_Current > 0")

                where_str = " WHERE " + " AND ".join(where_clauses)

                # --- التعديل الجوهري في الاستعلام (JOIN) ---
                # نربط مع Reception_Log (RL) ثم مع Suppliers (S) لضمان ظهور المورد
                query = f"""
                    SELECT
                        B.Batch_ID,
                        B.Product_ID,
                        P.Is_Billable,
                        P.POS_Priority_Group,
                        B.Internal_Barcode,
                        B.External_Barcode,
                        COALESCE(NULLIF(TRIM(P.Split_Base_Name), ''), P.Product_Name) AS Product_Name,
                        P.Product_Name AS Raw_Product_Name,
                        COALESCE(F.Is_Split, 0) AS Is_Split,
                        P.Split_Role,
                        P.Split_Base_Name,
                        P.Split_Partner_ID,
                        P_PART.Barcode AS Split_Partner_Barcode,
                        P_PART.Product_Name AS Split_Partner_Name,
                        P.Manuf_Cat_No,
                        {ref_select},
                        {primary_ref_expr} AS Primary_Ref,
                        NULLIF(TRIM(P.Manuf_Cat_No), '') AS All_Refs,
                        F.Family_Name,
                        P.Family_ID,
                        P.Color_Finish,
                        IFNULL(A.Automate_Name, 'Général') AS Automate_Name,
                        M.Manuf_Name,

                        -- جلب اسم المورد بدقة: الأولوية للمربوط بالاستلام، ثم المربوط بالطلب
                        COALESCE(S_DIR.Supplier_Name, S_RL.Supplier_Name, S_PO.Supplier_Name, '---') AS Supplier_Name,
                        COALESCE(B.Supplier_ID, RL.Supplier_ID, PO.Supplier_ID) AS Supplier_ID,

                        P.Manuf_ID,
                        P.Preferred_Automate_ID,
                        P.Minimum_Stock_Level,
                        P.Alert_Before_Expiry_Days,
                        B.Lot_Number,
                        B.Expiry_Date,
                        B.Quantity_Current,
                        {reserved_select},
                        (
                            SELECT SUM(IB2.Quantity_Initial)
                            FROM Inventory_Batches IB2
                            WHERE IB2.Internal_Barcode = B.Internal_Barcode
                        ) AS Quantity_Initial,
                        B.Quantity_Initial AS Reception_Quantity_Initial,
                        B.Unit_Price_Received,
                        B.Tax_Rate_Percent,
                        B.Discount_Percent,
                        B.Selling_Price_HT,
                        B.Selling_Price_HT_2,
                        B.Selling_Price_HT_3,
                        B.Selling_Price_HT_4,
                        B.Selling_TVA_Percent,
                        P.Stock_Unit,
                        P.Ordering_Unit,
                        P.Stock_Qty_Per_Order_Unit,
                        P.Usage_Unit,
                        P.Usage_Qty_Per_Stock_Unit,
                        P.Barcode,
                        L.Location_Name,
                        L.Visibility,
                        L.Allow_POS_Sales,
                        B.Location_ID,
                        B.Parent_Batch_ID,
                        B.Batch_Type,
                        B.PO_ID,
                        B.BR_ID,
                        RL.Supplier_BL_Ref,
                        RL.Supplier_Invoice_Ref,
                        B.Status,
                        (
                            SELECT COALESCE(SUM(ABS(SML.Qty_Change)), 0)
                            FROM Stock_Movement_Log SML
                            WHERE SML.Batch_ID = B.Batch_ID AND SML.Movement_Type = 'Waste'
                        ) AS Quantity_Wasted,
                        EXISTS(
                            SELECT 1 FROM Stock_Movement_Log SML_W
                            WHERE SML_W.Batch_ID = B.Batch_ID AND SML_W.Movement_Type = 'Waste'
                        ) AS Has_Waste,
                        B.Created_At AS Date_Received,
                        B.Reception_Note,
                        {obs_select}
                    FROM
                        Inventory_Batches B
                    INNER JOIN
                        Products_Master P ON B.Product_ID = P.Product_ID
                    LEFT JOIN
                        Product_Families F ON P.Family_ID = F.Family_ID
                    LEFT JOIN
                        Products_Master P_PART ON P.Split_Partner_ID = P_PART.Product_ID AND P_PART.Deleted_At IS NULL
                    LEFT JOIN
                        Manufacturers M ON P.Manuf_ID = M.Manuf_ID
                    LEFT JOIN
                        Automates A ON P.Preferred_Automate_ID = A.Automate_ID
                    LEFT JOIN
                        Locations L ON B.Location_ID = L.Location_ID

                    -- الربط مع سجل الاستلام لجلب المورد
                    LEFT JOIN
                        Reception_Log RL ON B.BR_ID = RL.BR_ID
                    LEFT JOIN
                        Suppliers S_RL ON RL.Supplier_ID = S_RL.Supplier_ID

                    -- الربط مع أمر الشراء (كخطة بديلة)
                    LEFT JOIN
                        Purchase_Orders PO ON B.PO_ID = PO.PO_ID
                    LEFT JOIN
                        Suppliers S_PO ON PO.Supplier_ID = S_PO.Supplier_ID
                    LEFT JOIN
                        Suppliers S_DIR ON B.Supplier_ID = S_DIR.Supplier_ID

                    {where_str}

                    ORDER BY
                        B.Quantity_Current > 0 DESC,
                        P.Product_Name ASC,
                        B.Expiry_Date ASC;
                """

                cursor.execute(query)
                return cursor.fetchall()

        except Exception as e:
            logging.error(f"Error fetching all batches with details: {e}")
            return []


    def update_batch_sales_prices(
        self,
        batch_id: int,
        new_prices: dict,
        update_all_product_batches: bool = False,
        reason: str = "",
        user_id: Optional[int] = None
    ) -> Tuple[bool, Optional[str], int]:
        """
        Met à jour les prix de vente d'un lot et optionnellement de tous les lots actifs du même produit.
        Enregistre chaque variation de prix dans la table d'audit Price_Change_Log.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                try:
                    # 1. Récupérer le lot cible
                    cursor.execute("""
                        SELECT b.*, p.Product_Name
                        FROM Inventory_Batches b
                        JOIN Products_Master p ON b.Product_ID = p.Product_ID
                        WHERE b.Batch_ID = %s FOR UPDATE
                    """, (batch_id,))
                    batch = cursor.fetchone()
                    if not batch:
                        conn.rollback()
                        return False, "Lot introuvable.", 0

                    product_id = batch['Product_ID']
                    lot_number = batch['Lot_Number']

                    # 2. Identifier les lots à modifier
                    if update_all_product_batches:
                        cursor.execute("""
                            SELECT Batch_ID, Lot_Number,
                                   Selling_Price_HT, Selling_Price_HT_2, Selling_Price_HT_3, Selling_Price_HT_4, Selling_TVA_Percent
                            FROM Inventory_Batches
                            WHERE Product_ID = %s AND Status != 'Depleted'
                            FOR UPDATE
                        """, (product_id,))
                        target_batches = cursor.fetchall()
                    else:
                        target_batches = [batch]

                    price_keys = [
                        ('Selling_Price_HT', 'Prix Vente 1'),
                        ('Selling_Price_HT_2', 'Prix Vente 2'),
                        ('Selling_Price_HT_3', 'Prix Vente 3'),
                        ('Selling_Price_HT_4', 'Prix Vente 4'),
                        ('Selling_TVA_Percent', 'TVA Vente %')
                    ]

                    for tb in target_batches:
                        tb_id = tb['Batch_ID']
                        tb_lot = tb.get('Lot_Number') or lot_number

                        # Vérifier chaque prix et enregistrer l'historique si changement
                        for key, label in price_keys:
                            if key in new_prices and new_prices[key] is not None:
                                old_val = Decimal(str(tb.get(key) or 0.0)).quantize(Decimal('0.01'))
                                new_val = Decimal(str(new_prices[key])).quantize(Decimal('0.01'))

                                if old_val != new_val:
                                    cursor.execute("""
                                        INSERT INTO Price_Change_Log
                                        (Product_ID, Batch_ID, Lot_Number, Price_Type, Old_Price, New_Price, Reason, Changed_By_User_ID, Changed_At)
                                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW())
                                    """, (
                                        product_id, tb_id, tb_lot, label, old_val, new_val,
                                        reason.strip() if reason else "Ajustement tarifaire",
                                        user_id
                                    ))

                        # Mettre à jour le lot
                        cursor.execute("""
                            UPDATE Inventory_Batches
                            SET Selling_Price_HT = %s,
                                Selling_Price_HT_2 = %s,
                                Selling_Price_HT_3 = %s,
                                Selling_Price_HT_4 = %s,
                                Selling_TVA_Percent = %s
                            WHERE Batch_ID = %s
                        """, (
                            Decimal(str(new_prices.get('Selling_Price_HT', tb.get('Selling_Price_HT', 0.0)))),
                            Decimal(str(new_prices.get('Selling_Price_HT_2', tb.get('Selling_Price_HT_2', 0.0)))),
                            Decimal(str(new_prices.get('Selling_Price_HT_3', tb.get('Selling_Price_HT_3', 0.0)))),
                            Decimal(str(new_prices.get('Selling_Price_HT_4', tb.get('Selling_Price_HT_4', 0.0)))),
                            Decimal(str(new_prices.get('Selling_TVA_Percent', tb.get('Selling_TVA_Percent', 0.0)))),
                            tb_id
                        ))

                    # 3. Si mise à jour globale, synchroniser également Products_Master
                    if update_all_product_batches:
                        cursor.execute("""
                            UPDATE Products_Master
                            SET Default_Selling_Price_HT = %s,
                                Selling_Price_HT_2 = %s,
                                Selling_Price_HT_3 = %s,
                                Selling_Price_HT_4 = %s
                            WHERE Product_ID = %s
                        """, (
                            Decimal(str(new_prices.get('Selling_Price_HT', 0.0))),
                            Decimal(str(new_prices.get('Selling_Price_HT_2', 0.0))),
                            Decimal(str(new_prices.get('Selling_Price_HT_3', 0.0))),
                            Decimal(str(new_prices.get('Selling_Price_HT_4', 0.0))),
                            product_id
                        ))

                    conn.commit()
                    return True, None, len(target_batches)

                except Exception as inner_e:
                    conn.rollback()
                    logging.error(f"SQL Error in update_batch_sales_prices: {inner_e}", exc_info=True)
                    return False, str(inner_e), 0
                finally:
                    cursor.close()

        except Exception as e:
            logging.error(f"Critical Error in update_batch_sales_prices: {e}", exc_info=True)
            return False, str(e), 0


    def get_price_change_history(
        self,
        product_id: Optional[int] = None,
        batch_id: Optional[int] = None,
        limit: int = 100
    ) -> List[Dict[str, Any]]:
        """
        Récupère l'historique d'audit des modifications de prix de vente.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                query = """
                    SELECT pcl.*, p.Product_Name,
                           COALESCE(u.Full_Name, u.Username, 'Système') AS Changed_By_Name
                    FROM Price_Change_Log pcl
                    JOIN Products_Master p ON pcl.Product_ID = p.Product_ID
                    LEFT JOIN Users u ON pcl.Changed_By_User_ID = u.User_ID
                    WHERE 1=1
                """
                params = []
                if batch_id:
                    query += " AND (pcl.Batch_ID = %s OR pcl.Product_ID = (SELECT Product_ID FROM Inventory_Batches WHERE Batch_ID = %s LIMIT 1))"
                    params.extend([batch_id, batch_id])
                elif product_id:
                    query += " AND pcl.Product_ID = %s"
                    params.append(product_id)

                query += " ORDER BY pcl.Changed_At DESC, pcl.Log_ID DESC LIMIT %s"
                params.append(limit)

                cursor.execute(query, tuple(params))
                rows = cursor.fetchall()
                cursor.close()
                return rows
        except Exception as e:
            logging.error(f"Error fetching price change history: {e}", exc_info=True)
            return []


