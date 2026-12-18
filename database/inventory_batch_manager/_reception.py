# database/inventory_batch_manager/_reception.py

import logging
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import mysql.connector

from ..system_logger import log_methods


@log_methods("InventoryBatchManager")
class BatchReceptionMixin:
    """Ajout direct, modification et réception de lots en stock."""

    _VIRTUAL_QUICK_ADD_PO_MARKER = "[QUICK_ADD_REF]"

    def _ensure_bl_number_column(self, cursor) -> bool:
        """التأكد من وجود عمود رقم وصل التسليم (BL_Number) في جدول Inventory_Batches."""
        try:
            cursor.execute("SHOW COLUMNS FROM Inventory_Batches LIKE 'BL_Number'")
            if not cursor.fetchall():
                cursor.execute("ALTER TABLE Inventory_Batches ADD COLUMN BL_Number VARCHAR(100) NULL")
            return True
        except Exception:
            return False


    def _ensure_ref_code_column(self, cursor) -> bool:
        """التأكد من وجود عمود المرجع المختار (Ref_Code) في جدول Inventory_Batches."""
        try:
            cursor.execute("SHOW COLUMNS FROM Inventory_Batches LIKE 'Ref_Code'")
            if not cursor.fetchall():
                cursor.execute("ALTER TABLE Inventory_Batches ADD COLUMN Ref_Code VARCHAR(100) NULL")
            return True
        except Exception:
            return False


    def _ensure_batch_observation_column(self, cursor) -> bool:
        """التأكد من وجود عمود الملاحظة العامة (Batch_Observation) في جدول Inventory_Batches."""
        try:
            cursor.execute("SHOW COLUMNS FROM Inventory_Batches LIKE 'Batch_Observation'")
            if not cursor.fetchall():
                cursor.execute("ALTER TABLE Inventory_Batches ADD COLUMN Batch_Observation TEXT NULL")
            return True
        except Exception:
            return False


    def _has_theoretical_reserved_column(self, cursor) -> bool:
        """Checks whether Theoretical_Reserved_Qty exists on Inventory_Batches."""
        try:
            cursor.execute("SHOW COLUMNS FROM Inventory_Batches LIKE 'Theoretical_Reserved_Qty'")
            return bool(cursor.fetchall())
        except Exception:
            return False


    def _generate_custom_po_id_with_cursor(self, cursor) -> int:
        """Generates annual PO_ID in YY + SequentialNumber format (same as PurchaseOrderManager)."""
        current_year_prefix = datetime.now().strftime('%y')
        cursor.execute(
            "SELECT MAX(PO_ID) FROM Purchase_Orders WHERE CAST(PO_ID AS CHAR) LIKE %s",
            (f"{current_year_prefix}%",),
        )
        row = cursor.fetchone()
        max_id = row[0] if row else None
        if max_id:
            serial_part = str(max_id)[2:]
            new_serial = 1 if not serial_part or not serial_part.isdigit() else int(serial_part) + 1
        else:
            new_serial = 1
        return int(f"{current_year_prefix}{new_serial}")


    def _get_or_create_virtual_po_for_supplier(self, cursor, supplier_id: int, user_id: int = None) -> int:
        """
        Returns the supplier's reference Purchase_Order (PO_ID) used for Ajouter Rapide,
        creating it if it does not yet exist. Remains visible in Purchase_Orders.
        """
        cursor.execute(
            """
            SELECT PO_ID
            FROM Purchase_Orders
            WHERE Supplier_ID = %s
              AND Deleted_At IS NULL
              AND Notes LIKE %s
            ORDER BY PO_ID DESC
            LIMIT 1
            """,
            (int(supplier_id), f"%{self._VIRTUAL_QUICK_ADD_PO_MARKER}%"),
        )
        row = cursor.fetchone()
        if row and row[0]:
            return int(row[0])

        po_id = self._generate_custom_po_id_with_cursor(cursor)
        notes = f"{self._VIRTUAL_QUICK_ADD_PO_MARKER} Bon de Commande de référence (Ajout Rapide)"
        cursor.execute(
            """
            INSERT INTO Purchase_Orders
                (PO_ID, Supplier_ID, Order_Date, Status, Notes, Created_By)
            VALUES (%s, %s, CURDATE(), 'Partial_Received', %s, %s)
            """,
            (po_id, int(supplier_id), notes, user_id),
        )
        return po_id


    def _get_or_create_quick_reception(
        self,
        cursor,
        po_id: int,
        supplier_id: int,
        bl_number: str = "",
        user_id: int = None,
    ) -> int:
        """
        Finds or creates a Reception_Log (BR_ID) for Ajouter Rapide:
        - If `bl_number` is provided: reuse BR matching (Supplier_ID, Supplier_BL_Ref);
          if not found (or different BL), create a new BR with Document_Type='BL'.
        - If `bl_number` is empty: reuse today's BR for (Supplier_ID, PO_ID) with no BL;
          if not found, create a new BR with Document_Type='None'.
        """
        bl_clean = str(bl_number or "").strip() or None

        if bl_clean:
            cursor.execute(
                """
                SELECT BR_ID
                FROM Reception_Log
                WHERE Supplier_ID = %s AND Supplier_BL_Ref = %s
                ORDER BY BR_ID DESC
                LIMIT 1
                """,
                (int(supplier_id), bl_clean),
            )
            existing = cursor.fetchone()
            if existing and existing[0]:
                return int(existing[0])

            cursor.execute(
                """
                INSERT INTO Reception_Log
                    (PO_ID, Supplier_ID, Supplier_BL_Ref, Document_Type,
                     Reception_Date, Status, Receiver_User_ID, Received_By)
                VALUES (%s, %s, %s, 'BL', NOW(), 'Completed', %s, %s)
                """,
                (po_id, int(supplier_id), bl_clean, user_id, user_id),
            )
            return int(cursor.lastrowid)

        # No BL provided -> merge into today's BR for the same supplier & virtual PO (without BL)
        cursor.execute(
            """
            SELECT BR_ID
            FROM Reception_Log
            WHERE Supplier_ID = %s
              AND PO_ID = %s
              AND (Supplier_BL_Ref IS NULL OR Supplier_BL_Ref = '')
              AND DATE(Reception_Date) = CURDATE()
            ORDER BY BR_ID DESC
            LIMIT 1
            """,
            (int(supplier_id), po_id),
        )
        existing = cursor.fetchone()
        if existing and existing[0]:
            return int(existing[0])

        cursor.execute(
            """
            INSERT INTO Reception_Log
                (PO_ID, Supplier_ID, Supplier_BL_Ref, Document_Type,
                 Reception_Date, Status, Receiver_User_ID, Received_By)
            VALUES (%s, %s, NULL, 'None', NOW(), 'Completed', %s, %s)
            """,
            (po_id, int(supplier_id), user_id, user_id),
        )
        return int(cursor.lastrowid)


    def _resolve_default_location_id(self, cursor) -> int:
        """Retourne le premier emplacement disponible ou crée un emplacement par défaut."""
        from ..location_manager import LocationManager

        return LocationManager.resolve_default_location_id(cursor)


    def add_direct_batch(self, data: dict, user_id: int = None) -> bool:
        """
        Adds a batch via Ajouter Rapide by linking it to the supplier's reference
        Purchase Order (PO_ID) and an auto-created/merged Reception_Log (BR_ID).
        Uses the product's unique Master Data barcode (Products_Master.Barcode).
        """
        if not data.get('Product_ID'):
            raise ValueError("Product_ID est obligatoire pour enregistrer un lot.")
        if not data.get('Supplier_ID'):
            raise ValueError("Supplier_ID est obligatoire pour enregistrer un lot.")
        raw_lot = str(data.get('Lot_Number') or '').strip()
        if not raw_lot or raw_lot.upper() in ['N/A', 'NONE', 'NULL', '']:
            raw_lot = f"LOT-{datetime.now().strftime('%y%m%d%H%M%S')}"
        data['Lot_Number'] = raw_lot
        if float(data.get('Quantity', 0)) <= 0:
            raise ValueError("La quantité doit être strictement positive.")
        unit_ht_chk = float(data.get('Unit_Price_HT', 0) or 0)
        sell_ht_chk = float(data.get('Selling_Price_HT', 0) or 0)
        is_zero_companion = (unit_ht_chk == 0.0 and sell_ht_chk == 0.0)
        if unit_ht_chk < 0 or sell_ht_chk < 0:
            raise ValueError("Les prix ne peuvent pas être négatifs.")
        if not is_zero_companion and unit_ht_chk <= 0:
            raise ValueError("Le prix d'achat HT unitaire doit être supérieur à zéro (ou 0 achat + 0 vente pour une pièce liée).")

        conn = None
        cursor = None
        try:
            conn = self.db.get_raw_connection()
            conn.start_transaction()
            try:
                cursor = conn.cursor(buffered=True)
            except TypeError:
                cursor = conn.cursor()

            if not data.get('Location_ID'):
                data['Location_ID'] = self._resolve_default_location_id(cursor)

            if not data.get('Location_ID'):
                data['Location_ID'] = self._resolve_default_location_id(cursor)

            supplier_id = int(data['Supplier_ID'])
            bl_number = str(data.get('BL_Number') or '').strip()

            # 1. Reference PO per supplier + auto-merged/created Bon de Réception
            po_id = self._get_or_create_virtual_po_for_supplier(cursor, supplier_id, user_id=user_id)
            br_id = self._get_or_create_quick_reception(
                cursor, po_id, supplier_id, bl_number=bl_number, user_id=user_id
            )
            from ..product_manager import ProductManager, ensure_non_unique_barcode_location_index
            ensure_non_unique_barcode_location_index(cursor)
            split_pair = ProductManager.resolve_split_pair(cursor, data['Product_ID'])
            if split_pair:
                data['Product_ID'] = split_pair['int_id']
                final_barcode = split_pair['int_barcode'] or ProductManager.ensure_product_barcode(cursor, split_pair['int_id'])
            else:
                final_barcode = ProductManager.ensure_product_barcode(cursor, data['Product_ID'])

            query = """
                INSERT INTO Inventory_Batches
                (Product_ID, Location_ID, Lot_Number, Expiry_Date,
                 Quantity_Initial, Quantity_Current, PO_ID, BR_ID, Status, Created_At,
                 Unit_Price_Received, Tax_Rate_Percent, Discount_Percent,
                 Selling_Price_HT, Selling_Price_HT_2, Selling_Price_HT_3, Selling_Price_HT_4,
                 Selling_TVA_Percent, Reception_Note, Supplier_ID, External_Barcode, Internal_Barcode)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'Available', NOW(), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """

            qty_val = float(data['Quantity'])
            unit_ht = float(data.get('Unit_Price_HT', 0.0))
            tva_pct = float(data.get('Tax_Rate_Percent', 0.0))
            disc_pct = float(data.get('Discount_Percent', 0.0))

            recl_note = str(data.get('Reclamation_Note') or '').strip()
            batch_obs = str(data.get('Batch_Note') or '').strip()
            reception_note_val = f"Réclamation: {recl_note}" if recl_note else ""

            params = (
                data['Product_ID'], data['Location_ID'], data['Lot_Number'], data.get('Expiry_Date'),
                qty_val, qty_val, po_id, br_id,
                unit_ht, tva_pct, disc_pct,
                data.get('Selling_Price_HT', 0.0), data.get('Selling_Price_HT_2', 0.0),
                data.get('Selling_Price_HT_3', 0.0), data.get('Selling_Price_HT_4', 0.0),
                data.get('Selling_TVA_Percent', 0.0), reception_note_val,
                supplier_id, str(data.get('External_Barcode') or '').strip(), final_barcode,
            )

            cursor.execute(query, params)
            batch_id = cursor.lastrowid

            ext_batch_id = None
            if split_pair:
                ext_id = split_pair['ext_id']
                ext_barcode = split_pair['ext_barcode'] or ProductManager.ensure_product_barcode(cursor, ext_id)
                ext_query = """
                    INSERT INTO Inventory_Batches
                    (Product_ID, Parent_Batch_ID, Location_ID, Lot_Number, Expiry_Date,
                     Quantity_Initial, Quantity_Current, PO_ID, BR_ID, Status, Created_At,
                     Unit_Price_Received, Tax_Rate_Percent, Discount_Percent,
                     Selling_Price_HT, Selling_Price_HT_2, Selling_Price_HT_3, Selling_Price_HT_4,
                     Selling_TVA_Percent, Reception_Note, Supplier_ID, External_Barcode, Internal_Barcode)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'Available', NOW(), 0, 0, 0, 0, 0, 0, 0, 0, %s, %s, '', %s)
                """
                cursor.execute(
                    ext_query,
                    (
                        ext_id, batch_id, data['Location_ID'], data['Lot_Number'], data.get('Expiry_Date'),
                        qty_val, qty_val, po_id, br_id,
                        reception_note_val, supplier_id, ext_barcode,
                    ),
                )
                ext_batch_id = cursor.lastrowid
                cursor.execute(
                    "UPDATE Products_Master SET Default_Selling_Price_HT = 0 WHERE Product_ID = %s",
                    (ext_id,),
                )

            # Update Reception_Log & Purchase_Orders financial totals
            line_gross_ht = qty_val * unit_ht
            line_discount = line_gross_ht * (disc_pct / 100.0)
            line_net_ht = max(0.0, line_gross_ht - line_discount)
            line_tva = line_net_ht * (tva_pct / 100.0)
            line_ttc = line_net_ht + line_tva

            cursor.execute(
                """
                UPDATE Reception_Log
                SET Invoice_Total_HT = COALESCE(Invoice_Total_HT, 0) + %s,
                    Invoice_Total_TVA = COALESCE(Invoice_Total_TVA, 0) + %s,
                    Invoice_Total_TTC = COALESCE(Invoice_Total_TTC, 0) + %s,
                    Total_Discount = COALESCE(Total_Discount, 0) + %s
                WHERE BR_ID = %s
                """,
                (line_net_ht, line_tva, line_ttc, line_discount, br_id),
            )
            cursor.execute(
                """
                UPDATE Purchase_Orders
                SET Total_Amount_HT = COALESCE(Total_Amount_HT, 0) + %s,
                    Total_Tax_Amount = COALESCE(Total_Tax_Amount, 0) + %s,
                    Total_Amount_TTC = COALESCE(Total_Amount_TTC, 0) + %s,
                    Reception_Date = NOW(),
                    Updated_At = NOW()
                WHERE PO_ID = %s
                """,
                (line_net_ht, line_tva, line_ttc, po_id),
            )

            if bl_number and self._ensure_bl_number_column(cursor):
                cursor.execute("UPDATE Inventory_Batches SET BL_Number = %s WHERE Batch_ID = %s", (bl_number, batch_id))
                if ext_batch_id:
                    cursor.execute("UPDATE Inventory_Batches SET BL_Number = %s WHERE Batch_ID = %s", (bl_number, ext_batch_id))

            ref_code = str(data.get('Ref_Code') or '').strip()
            if ref_code and self._ensure_ref_code_column(cursor):
                cursor.execute("UPDATE Inventory_Batches SET Ref_Code = %s WHERE Batch_ID = %s", (ref_code, batch_id))
                if ext_batch_id:
                    ext_ref_code = (split_pair.get('ext_ref') if split_pair else '') or ref_code
                    cursor.execute("UPDATE Inventory_Batches SET Ref_Code = %s WHERE Batch_ID = %s", (ext_ref_code, ext_batch_id))

            if batch_obs and self._ensure_batch_observation_column(cursor):
                cursor.execute("UPDATE Inventory_Batches SET Batch_Observation = %s WHERE Batch_ID = %s", (batch_obs, batch_id))
                if ext_batch_id:
                    cursor.execute("UPDATE Inventory_Batches SET Batch_Observation = %s WHERE Batch_ID = %s", (batch_obs, ext_batch_id))

            cursor.execute("""
                INSERT INTO Stock_Movement_Log
                (Product_ID, Batch_ID, Movement_Type, Qty_Change, Unit_Used, User_ID, Notes)
                VALUES (%s, %s, 'Purchase_Receive', %s, 'Unité', %s, %s)
            """, (data['Product_ID'], batch_id, qty_val, user_id, f"Ajout rapide (BR #{br_id} / PO #{po_id})"))
            if ext_batch_id and split_pair:
                cursor.execute("""
                    INSERT INTO Stock_Movement_Log
                    (Product_ID, Batch_ID, Movement_Type, Qty_Change, Unit_Used, User_ID, Notes)
                    VALUES (%s, %s, 'Purchase_Receive', %s, 'Unité', %s, %s)
                """, (split_pair['ext_id'], ext_batch_id, qty_val, user_id, f"Ajout rapide SPLITE EXT (BR #{br_id} / PO #{po_id})"))

            color_finish = str(data.get('Color_Finish') or '').strip()
            if color_finish:
                cursor.execute(
                    "UPDATE Products_Master SET Color_Finish = %s WHERE Product_ID = %s",
                    (color_finish, data['Product_ID'])
                )
                try:
                    cursor.execute(
                        "INSERT IGNORE INTO Product_Colors (Color_Name, Color_Code, Description, Is_Active) VALUES (%s, '#CBD5E1', 'Ajouté via Ajout Rapide', TRUE)",
                        (color_finish,)
                    )
                except Exception:
                    pass

            conn.commit()
            data['Generated_Barcode'] = final_barcode
            data['PO_ID'] = po_id
            data['BR_ID'] = br_id
            return True

        except Exception as e:
            if conn: conn.rollback()
            import logging
            logging.error(f"Database error in add_direct_batch: {e}")
            return False
        finally:
            if conn and conn.is_connected():
                cursor.close()
                conn.close()


    def update_batch_reception_note(self, batch_id: int, note: str) -> bool:
        """Updates Inventory_Batches.Reception_Note (Réclamation / observation) for a batch."""
        conn = None
        cursor = None
        try:
            conn = self.db.get_raw_connection()
            cursor = conn.cursor()
            clean_note = str(note or "").strip() or None
            cursor.execute(
                "UPDATE Inventory_Batches SET Reception_Note = %s WHERE Batch_ID = %s",
                (clean_note, int(batch_id)),
            )
            conn.commit()
            return True
        except Exception as e:
            if conn:
                conn.rollback()
            import logging
            logging.error(f"Database error in update_batch_reception_note: {e}")
            return False
        finally:
            if cursor:
                cursor.close()
            if conn and conn.is_connected():
                conn.close()


    def update_direct_batch(self, batch_id: int, data: dict, user_id: int = None) -> bool:
        """
        Updates an existing batch from Stock Actuel.
        - If linked to a Reception Log (BR_ID is NOT NULL): updates ONLY non-initial
          operational fields (Location, Lot, Expiry, Selling Prices, Notes, External Barcode,
          Ref_Code, Color_Finish) without modifying initial reception values
          (Product_ID, Supplier_ID, Quantity_Initial, Quantity_Current, Unit_Price_Received,
          Tax_Rate_Percent, Discount_Percent, BL_Number).
        - If legacy direct batch (BR_ID is NULL): performs full update.
        """
        conn = None
        cursor = None
        try:
            conn = self.db.get_raw_connection()
            conn.start_transaction()
            try:
                cursor = conn.cursor(buffered=True)
            except TypeError:
                cursor = conn.cursor()

            if not data.get('Location_ID'):
                data['Location_ID'] = self._resolve_default_location_id(cursor)

            cursor.execute("SELECT BR_ID, Product_ID, Location_ID, Lot_Number FROM Inventory_Batches WHERE Batch_ID = %s", (batch_id,))
            res = cursor.fetchone()
            has_br = bool(res and res[0] is not None)
            old_br_id = res[0] if res else None
            effective_product_id = (res[1] if (has_br and res and len(res) > 1 and res[1]) else data['Product_ID'])
            old_loc_id = res[2] if (res and len(res) > 2) else None
            old_lot_num = res[3] if (res and len(res) > 3) else None
            if not data.get('Location_ID'):
                data['Location_ID'] = (old_loc_id if old_loc_id else self._resolve_default_location_id(cursor))

            has_obs_col = self._ensure_batch_observation_column(cursor)
            has_recl_key = 'Reclamation_Note' in data
            recl_val = str(data.get('Reclamation_Note') or '').strip()
            reception_note_upd = (f"Réclamation: {recl_val}" if recl_val else "")
            batch_obs_upd = str(data.get('Batch_Note') or '').strip()

            if has_br:
                set_clauses = [
                    "Location_ID = %s", "Lot_Number = %s", "Expiry_Date = %s",
                    "Selling_Price_HT = %s", "Selling_Price_HT_2 = %s",
                    "Selling_Price_HT_3 = %s", "Selling_Price_HT_4 = %s",
                    "Selling_TVA_Percent = %s", "External_Barcode = %s",
                ]
                params_list = [
                    data['Location_ID'], data['Lot_Number'], data['Expiry_Date'],
                    data.get('Selling_Price_HT', 0.0), data.get('Selling_Price_HT_2', 0.0),
                    data.get('Selling_Price_HT_3', 0.0), data.get('Selling_Price_HT_4', 0.0),
                    data.get('Selling_TVA_Percent', 0.0), data.get('External_Barcode', '').strip(),
                ]
                if has_obs_col:
                    set_clauses.append("Batch_Observation = %s")
                    params_list.append(batch_obs_upd or None)
                if has_recl_key:
                    set_clauses.append("Reception_Note = %s")
                    params_list.append(reception_note_upd)
                params_list.append(batch_id)
                query = f"UPDATE Inventory_Batches SET {', '.join(set_clauses)} WHERE Batch_ID = %s"
                cursor.execute(query, tuple(params_list))
                movement_note = "Modification opérationnelle du lot (valeurs initiales verrouillées — BR)"
            else:
                set_clauses = [
                    "Product_ID = %s", "Location_ID = %s", "Lot_Number = %s", "Expiry_Date = %s",
                    "Quantity_Initial = %s", "Quantity_Current = %s",
                    "Unit_Price_Received = %s", "Tax_Rate_Percent = %s", "Discount_Percent = %s",
                    "Selling_Price_HT = %s", "Selling_Price_HT_2 = %s",
                    "Selling_Price_HT_3 = %s", "Selling_Price_HT_4 = %s",
                    "Selling_TVA_Percent = %s", "Supplier_ID = %s", "External_Barcode = %s",
                ]
                params_list = [
                    data['Product_ID'], data['Location_ID'], data['Lot_Number'], data['Expiry_Date'],
                    data['Quantity'], data['Quantity'],
                    data.get('Unit_Price_HT', 0.0), data.get('Tax_Rate_Percent', 19.0), data.get('Discount_Percent', 0.0),
                    data.get('Selling_Price_HT', 0.0), data.get('Selling_Price_HT_2', 0.0),
                    data.get('Selling_Price_HT_3', 0.0), data.get('Selling_Price_HT_4', 0.0),
                    data.get('Selling_TVA_Percent', 19.0), data.get('Supplier_ID'),
                    data.get('External_Barcode', '').strip(),
                ]
                if has_obs_col:
                    set_clauses.append("Batch_Observation = %s")
                    params_list.append(batch_obs_upd or None)
                if has_recl_key:
                    set_clauses.append("Reception_Note = %s")
                    params_list.append(reception_note_upd)
                params_list.append(batch_id)
                query = f"UPDATE Inventory_Batches SET {', '.join(set_clauses)} WHERE Batch_ID = %s"
                cursor.execute(query, tuple(params_list))

                bl_number = str(data.get('BL_Number') or '').strip()
                if 'BL_Number' in data and self._ensure_bl_number_column(cursor):
                    cursor.execute(
                        "UPDATE Inventory_Batches SET BL_Number = %s WHERE Batch_ID = %s",
                        (bl_number or None, batch_id)
                    )
                movement_note = "Modification complète du lot direct"

            ref_code = str(data.get('Ref_Code') or '').strip()
            if 'Ref_Code' in data and self._ensure_ref_code_column(cursor):
                cursor.execute(
                    "UPDATE Inventory_Batches SET Ref_Code = %s WHERE Batch_ID = %s",
                    (ref_code or None, batch_id)
                )

            cursor.execute("""
                INSERT INTO Stock_Movement_Log
                (Product_ID, Batch_ID, Movement_Type, Qty_Change, Unit_Used, User_ID, Notes)
                VALUES (%s, %s, 'Adjustment', 0, 'Unité', %s, %s)
            """, (effective_product_id, batch_id, user_id, movement_note))

            from ..product_manager import ProductManager
            split_pair = ProductManager.resolve_split_pair(cursor, effective_product_id)
            if split_pair:
                partner_pid = split_pair['ext_id'] if int(effective_product_id) == split_pair['int_id'] else split_pair['int_id']
                cursor.execute(
                    """
                    SELECT Batch_ID FROM Inventory_Batches
                    WHERE Parent_Batch_ID = %s AND Product_ID = %s
                    LIMIT 1
                    """,
                    (batch_id, partner_pid),
                )
                comp_row = cursor.fetchone()
                if not comp_row and partner_pid:
                    cursor.execute(
                        """
                        SELECT Batch_ID FROM Inventory_Batches
                        WHERE Product_ID = %s
                          AND COALESCE(BR_ID, 0) = COALESCE(%s, 0)
                          AND COALESCE(Lot_Number, '') = COALESCE(%s, '')
                          AND Location_ID = %s
                          AND Batch_ID <> %s
                        LIMIT 1
                        """,
                        (partner_pid, old_br_id, old_lot_num, old_loc_id or data['Location_ID'], batch_id),
                    )
                    comp_row = cursor.fetchone()
                if comp_row:
                    comp_bid = comp_row[0]
                    if has_br:
                        comp_sets = ["Location_ID = %s", "Lot_Number = %s", "Expiry_Date = %s"]
                        comp_vals = [data['Location_ID'], data['Lot_Number'], data['Expiry_Date']]
                    else:
                        comp_sets = [
                            "Location_ID = %s", "Lot_Number = %s", "Expiry_Date = %s",
                            "Quantity_Initial = %s", "Quantity_Current = %s", "Supplier_ID = %s",
                        ]
                        comp_vals = [
                            data['Location_ID'], data['Lot_Number'], data['Expiry_Date'],
                            data['Quantity'], data['Quantity'], data.get('Supplier_ID'),
                        ]
                    if has_obs_col:
                        comp_sets.append("Batch_Observation = %s")
                        comp_vals.append(batch_obs_upd or None)
                    if has_recl_key:
                        comp_sets.append("Reception_Note = %s")
                        comp_vals.append(reception_note_upd)
                    comp_vals.append(comp_bid)
                    cursor.execute(
                        f"UPDATE Inventory_Batches SET {', '.join(comp_sets)} WHERE Batch_ID = %s",
                        tuple(comp_vals),
                    )

            color_finish = str(data.get('Color_Finish') or '').strip()
            if color_finish:
                cursor.execute(
                    "UPDATE Products_Master SET Color_Finish = %s WHERE Product_ID = %s",
                    (color_finish, effective_product_id)
                )
                try:
                    cursor.execute(
                        "INSERT IGNORE INTO Product_Colors (Color_Name, Color_Code, Description, Is_Active) VALUES (%s, '#CBD5E1', 'Ajouté via Ajout Rapide', TRUE)",
                        (color_finish,)
                    )
                except Exception:
                    pass

            conn.commit()
            return True

        except Exception as e:
            if conn: conn.rollback()
            import logging
            logging.error(f"Database error in update_direct_batch: {e}")
            return False
        finally:
            if conn and conn.is_connected():
                cursor.close()
                conn.close()


    def process_full_reception(self, header_data, items, user_id=None):
        """
        معالجة عملية استلام كاملة مع تسجيل معرف المستخدم.
        """
        from ..reception_log_manager import ReceptionLogManager
        return ReceptionLogManager(self.db).process_full_reception(
            header_data, items, user_id=user_id
        )


