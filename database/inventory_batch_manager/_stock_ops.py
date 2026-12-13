# database/inventory_batch_manager/_stock_ops.py

import logging
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import mysql.connector

from ..system_logger import log_methods


class BatchStockOpsMixin:
    """Ajustements, ouvertures de conditionnement, transferts et prélèvements."""

    def _find_split_companion_batch(
        self, cursor, batch_id: int, product_id: int, lot_number=None, br_id=None, location_id=None
    ) -> Optional[Dict[str, Any]]:
        """Trouve le lot jumeau (EXT/INT) d'un produit SPLITE pour synchroniser les mouvements de stock."""
        try:
            from ..product_manager import ProductManager
            split_pair = ProductManager.resolve_split_pair(cursor, product_id)
            if not split_pair:
                return None
            partner_pid = split_pair['ext_id'] if int(product_id) == split_pair['int_id'] else split_pair['int_id']
            cursor.execute(
                """
                SELECT b.*, p.Stock_Unit
                FROM Inventory_Batches b
                LEFT JOIN Products_Master p ON b.Product_ID = p.Product_ID
                WHERE b.Parent_Batch_ID = %s AND b.Product_ID = %s AND b.Batch_ID <> %s
                LIMIT 1 FOR UPDATE
                """,
                (batch_id, partner_pid, batch_id),
            )
            row = cursor.fetchone()
            if row:
                return ProductManager._row_to_dict(cursor, row)
            cursor.execute(
                """
                SELECT b.*, p.Stock_Unit
                FROM Inventory_Batches b
                LEFT JOIN Products_Master p ON b.Product_ID = p.Product_ID
                WHERE b.Product_ID = %s
                  AND COALESCE(b.BR_ID, 0) = COALESCE(%s, 0)
                  AND COALESCE(b.Lot_Number, '') = COALESCE(%s, '')
                  AND b.Location_ID = %s
                  AND b.Batch_ID <> %s
                LIMIT 1 FOR UPDATE
                """,
                (partner_pid, br_id, lot_number, location_id, batch_id),
            )
            row = cursor.fetchone()
            return ProductManager._row_to_dict(cursor, row)
        except Exception as err:
            logging.warning(f"_find_split_companion_batch skipped: {err}")
            return None

    def adjust_batch_quantity(self, batch_id: int, quantity_change: int, movement_type: str,
                               reason_id: Optional[int] = None, user_id: Optional[int] = None) -> bool:
        try:
            change = Decimal(str(quantity_change))
            with self.db.get_db_connection() as conn:
                conn.autocommit = False
                cursor = conn.cursor(dictionary=True)

                cursor.execute(
                    """
                    SELECT b.Product_ID, b.Quantity_Current, b.Lot_Number, b.BR_ID, b.Location_ID, p.Stock_Unit
                    FROM Inventory_Batches b
                    LEFT JOIN Products_Master p ON b.Product_ID = p.Product_ID
                    WHERE b.Batch_ID = %s
                    FOR UPDATE
                    """,
                    (batch_id,)
                )
                res = cursor.fetchone()
                if not res:
                    conn.rollback()
                    return False
                product_id = res['Product_ID']
                new_quantity = Decimal(str(res['Quantity_Current'])) + change
                if new_quantity < 0:
                    conn.rollback()
                    return False

                cursor.execute("""
                    UPDATE Inventory_Batches
                    SET Quantity_Current = %s,
                        Status = CASE
                            WHEN %s = 0 THEN 'Depleted'
                            WHEN Status = 'Depleted' THEN 'Available'
                            ELSE Status
                        END
                    WHERE Batch_ID = %s
                """, (new_quantity, new_quantity, batch_id))

                movement_id = self.stock_movement_log.create_movement_log(
                    product_id=product_id,
                    movement_type=movement_type,
                    qty_change=change,
                    unit_used=res.get('Stock_Unit') or 'Unit',
                    batch_id=batch_id,
                    reason_id=reason_id,
                    user_id=user_id,
                    external_cursor=cursor
                )
                if not movement_id:
                    conn.rollback()
                    return False

                comp = self._find_split_companion_batch(
                    cursor, batch_id, product_id, res.get('Lot_Number'), res.get('BR_ID'), res.get('Location_ID')
                )
                if comp:
                    comp_new_qty = max(Decimal('0'), Decimal(str(comp['Quantity_Current'])) + change)
                    cursor.execute("""
                        UPDATE Inventory_Batches
                        SET Quantity_Current = %s,
                            Status = CASE
                                WHEN %s = 0 THEN 'Depleted'
                                WHEN Status = 'Depleted' THEN 'Available'
                                ELSE Status
                            END
                        WHERE Batch_ID = %s
                    """, (comp_new_qty, comp_new_qty, comp['Batch_ID']))
                    self.stock_movement_log.create_movement_log(
                        product_id=comp['Product_ID'],
                        movement_type=movement_type,
                        qty_change=change,
                        unit_used=comp.get('Stock_Unit') or 'Unit',
                        batch_id=comp['Batch_ID'],
                        reason_id=reason_id,
                        user_id=user_id,
                        external_cursor=cursor,
                    )

                conn.commit()
                return True
        except Exception as e:
            logging.error(f"Error in adjust_batch_quantity: {e}")
            return False


    def open_pack_transaction(self, data: Dict, user_id: Optional[int] = None) -> bool:
        conn = None
        cursor = None
        try:
            qty_to_open = Decimal(str(data.get('Qty_To_Open', 0)))
            if qty_to_open <= 0:
                return False

            conn = self.db.get_raw_connection()
            conn.start_transaction()
            cursor = conn.cursor(dictionary=True)

            cursor.execute("""
                SELECT b.Product_ID, b.Quantity_Current, b.Expiry_Date, b.Location_ID,
                       p.Open_Vial_Stability_Days, p.Stock_Unit
                FROM Inventory_Batches b
                JOIN Products_Master p ON b.Product_ID = p.Product_ID
                WHERE b.Batch_ID = %s
                FOR UPDATE
            """, (data['Batch_ID'],))
            batch = cursor.fetchone()
            if not batch or Decimal(str(batch['Quantity_Current'])) < qty_to_open:
                conn.rollback()
                return False

            open_expiry = data.get('Calculated_Open_Expiry')
            if not open_expiry:
                official_expiry = batch.get('Expiry_Date')
                if isinstance(official_expiry, datetime):
                    official_expiry = official_expiry.date()
                elif isinstance(official_expiry, str):
                    try:
                        official_expiry = datetime.strptime(official_expiry[:10], "%Y-%m-%d").date()
                    except ValueError:
                        official_expiry = None

                stability_days = int(batch.get('Open_Vial_Stability_Days') or 30)
                calculated_expiry = date.today() + timedelta(days=stability_days)
                open_expiry = min(official_expiry, calculated_expiry) if official_expiry else calculated_expiry

            # خصم من المخزن المغلق
            new_parent_qty = Decimal(str(batch['Quantity_Current'])) - qty_to_open
            parent_status = 'Depleted' if new_parent_qty <= 0 else batch.get('Status', 'Available')
            cursor.execute("""
                UPDATE Inventory_Batches
                SET Quantity_Current = %s,
                    Status = %s
                WHERE Batch_ID = %s
            """, (new_parent_qty, parent_status, data['Batch_ID']))

            # إنشاء الحاوية المفتوحة (المنطق المختصر)
            cursor.execute("""
                INSERT INTO Active_Containers
                (Parent_Batch_ID, Product_ID, Date_Opened, Open_Expiration_Date,
                 Initial_Usage_Qty, Remaining_Usage_Qty, Current_Location_ID, Status)
                VALUES (%s, %s, NOW(), %s, %s, %s, %s, 'In_Use')
            """, (
                data['Batch_ID'],
                batch['Product_ID'],
                open_expiry,
                qty_to_open,
                qty_to_open,
                data.get('Current_Location_ID') or batch.get('Location_ID')
            ))
            container_id = cursor.lastrowid

            # [التصحيح]: تسجيل الحركة مع User_ID
            movement_id = self.stock_movement_log.create_movement_log(
                product_id=batch['Product_ID'],
                movement_type='Open_Pack',
                qty_change=-abs(qty_to_open),
                unit_used=batch.get('Stock_Unit') or 'Stock_Unit',
                batch_id=data['Batch_ID'],
                container_id=container_id,
                user_id=user_id,
                notes="Ouverture de paquet",
                external_cursor=cursor
            )
            if not movement_id:
                conn.rollback()
                return False

            conn.commit(); return True
        except Exception as e:
            if conn: conn.rollback()
            logging.error(f"Error in open_pack_transaction: {e}", exc_info=True)
            return False
        finally:
            if conn and conn.is_connected():
                if cursor:
                    cursor.close()
                conn.close()


    def direct_consume_batch_unit(self, batch_id: int, qty: int = 1, user_id: Optional[int] = None, notes: Optional[str] = None) -> bool:
        """
        تم تصحيح الخطأ Ambiguous Product_ID هنا عن طريق تحديد b.Product_ID
        """
        qty_to_consume = Decimal(str(qty))
        if qty_to_consume <= 0:
            return False

        try:
            with self.db.get_db_connection() as conn:
                conn.autocommit = False
                cursor = conn.cursor()

                # تصحيح SQL: تحديد p أو b لمنع الغموض
                query = """
                    SELECT b.Product_ID, b.Quantity_Current, b.Status, p.Stock_Unit, b.Lot_Number, b.BR_ID, b.Location_ID
                    FROM Inventory_Batches b
                    JOIN Products_Master p ON b.Product_ID = p.Product_ID
                    WHERE b.Batch_ID = %s
                    FOR UPDATE
                """
                cursor.execute(query, (batch_id,))
                res = cursor.fetchone()

                if not res:
                    logging.warning(f"Batch {batch_id} not found.")
                    conn.rollback()
                    return False

                product_id, current_qty, current_status, unit_used, lot_num, br_id, loc_id = res
                current_qty = Decimal(str(current_qty))
                if current_qty < qty_to_consume:
                    logging.warning(f"Insufficient quantity in batch {batch_id}")
                    conn.rollback()
                    return False

                # تنفيذ عملية الخصم
                new_qty = current_qty - qty_to_consume
                new_status = 'Depleted' if new_qty <= 0 else current_status
                update_query = """
                    UPDATE Inventory_Batches
                    SET Quantity_Current = %s,
                        Status = %s
                    WHERE Batch_ID = %s
                """
                cursor.execute(update_query, (new_qty, new_status, batch_id))

                if cursor.rowcount == 0:
                    logging.warning(f"Insufficient quantity in batch {batch_id}")
                    conn.rollback()
                    return False

                # تسجيل الحركة في السجل
                movement_id = self.stock_movement_log.create_movement_log(
                    product_id=product_id,
                    movement_type='Patient_Test',
                    qty_change=-abs(qty_to_consume),
                    unit_used=unit_used if unit_used else 'Unit',
                    batch_id=batch_id,
                    user_id=user_id,
                    notes=notes or "Consommation Directe",
                    external_cursor=cursor
                )
                if not movement_id:
                    conn.rollback()
                    return False

                comp = self._find_split_companion_batch(cursor, batch_id, product_id, lot_num, br_id, loc_id)
                if comp:
                    comp_curr = Decimal(str(comp['Quantity_Current']))
                    comp_new = max(Decimal('0'), comp_curr - qty_to_consume)
                    comp_status = 'Depleted' if comp_new <= 0 else (comp.get('Status') or 'Available')
                    cursor.execute(
                        "UPDATE Inventory_Batches SET Quantity_Current = %s, Status = %s WHERE Batch_ID = %s",
                        (comp_new, comp_status, comp['Batch_ID']),
                    )
                    self.stock_movement_log.create_movement_log(
                        product_id=comp['Product_ID'],
                        movement_type='Patient_Test',
                        qty_change=-abs(qty_to_consume),
                        unit_used=comp.get('Stock_Unit') or 'Unit',
                        batch_id=comp['Batch_ID'],
                        user_id=user_id,
                        notes=notes or "Consommation Directe (SPLITE)",
                        external_cursor=cursor,
                    )

                conn.commit()
                return True

        except Exception as e:
            logging.error(f"Error in direct_consume_batch_unit: {e}", exc_info=True)
            return False


    def transfer_batch_location(self, batch_id: int, new_location_id: int, qty: int, user_id: Optional[int] = None) -> bool:
        """
        نقل كمية من موقع لآخر مع الحفاظ على الكود بار الأصلي والكمية الابتدائية.
        """
        if qty <= 0:
            return False

        try:
            with self.db.get_db_connection() as conn:
                conn.autocommit = False # بدء المعاملة
                cursor = conn.cursor(dictionary=True)

                try:
                    # 1. جلب البيانات الأصلية وقفل السطر
                    cursor.execute("""
                        SELECT b.*, p.Stock_Unit
                        FROM Inventory_Batches b
                        JOIN Products_Master p ON b.Product_ID = p.Product_ID
                        WHERE b.Batch_ID = %s FOR UPDATE
                    """, (batch_id,))

                    original = cursor.fetchone()

                    if not original or float(original['Quantity_Current']) < qty:
                        logging.warning("Transfert échoué: Quantité insuffisante.")
                        conn.rollback()
                        return False

                    if int(original['Location_ID']) == int(new_location_id):
                        conn.rollback()
                        return False

                    # تعديل: استخدام الكود بار الأصلي مباشرة دون إضافة لاحقة الموقع
                    target_barcode = original['Internal_Barcode']
                    unit_label = original.get('Stock_Unit', 'U')

                    # 2. خصم الكمية من المصدر
                    source_new_qty = Decimal(str(original['Quantity_Current'])) - Decimal(str(qty))
                    source_status = 'Depleted' if source_new_qty <= 0 else original.get('Status', 'Available')
                    cursor.execute("""
                        UPDATE Inventory_Batches
                        SET Quantity_Current = %s,
                            Status = %s
                        WHERE Batch_ID = %s
                    """, (source_new_qty, source_status, batch_id))

                    # 3. معالجة الوجهة (دمج أو إنشاء)
                    cursor.execute("""
                        SELECT Batch_ID
                        FROM Inventory_Batches
                        WHERE Internal_Barcode = %s AND Location_ID = %s
                        LIMIT 1 FOR UPDATE
                    """, (target_barcode, new_location_id))

                    target_batch = cursor.fetchone()
                    final_target_id = None

                    if target_batch:
                        # دمج الكمية إذا كان المنتج موجوداً مسبقاً بنفس الكود بار في الموقع الجديد
                        final_target_id = target_batch['Batch_ID']
                        cursor.execute("""
                            UPDATE Inventory_Batches
                            SET Quantity_Current = Quantity_Current + %s,
                                Status = CASE WHEN Status = 'Depleted' THEN 'Available' ELSE Status END
                            WHERE Batch_ID = %s
                        """, (qty, final_target_id))
                    else:
                        insert_query = """
                            INSERT INTO Inventory_Batches
                            (Product_ID, Location_ID, Lot_Number, Expiry_Date, Quantity_Initial,
                            Quantity_Current, PO_ID, BR_ID, Status, Internal_Barcode,
                            Unit_Price_Received, Tax_Rate_Percent, Discount_Percent, Created_At)
                            VALUES (%s, %s, %s, %s, 0, %s, %s, %s, 'Available', %s, %s, %s, %s, NOW())
                        """
                        params = (
                            original['Product_ID'],
                            new_location_id,
                            original['Lot_Number'],
                            original['Expiry_Date'],
                            qty,  # هذه تعود لـ Quantity_Current
                            original['PO_ID'],
                            original['BR_ID'],
                            target_barcode,
                            original['Unit_Price_Received'],
                            original['Tax_Rate_Percent'],
                            original['Discount_Percent']
                        )

                        cursor.execute(insert_query, params)
                        final_target_id = cursor.lastrowid

                    # 4. تسجيل الحركة في السجل
                    source_movement_id = self.stock_movement_log.create_movement_log(
                        product_id=original['Product_ID'],
                        movement_type='Transfer',
                        qty_change=Decimal(str(-abs(qty))),
                        unit_used=unit_label,
                        batch_id=batch_id,
                        user_id=user_id,
                        notes=f"Transfert: Loc {original['Location_ID']} -> {new_location_id}",
                        external_cursor=cursor
                    )

                    target_movement_id = self.stock_movement_log.create_movement_log(
                        product_id=original['Product_ID'],
                        movement_type='Transfer',
                        qty_change=Decimal(str(qty)),
                        unit_used=unit_label,
                        batch_id=final_target_id,
                        user_id=user_id,
                        notes=f"Transfert: Loc {original['Location_ID']} -> {new_location_id}",
                        external_cursor=cursor
                    )
                    if not source_movement_id or not target_movement_id:
                        conn.rollback()
                        return False

                    comp = self._find_split_companion_batch(
                        cursor, batch_id, original['Product_ID'],
                        original.get('Lot_Number'), original.get('BR_ID'), original.get('Location_ID')
                    )
                    if comp and float(comp.get('Quantity_Current') or 0) >= qty:
                        comp_new_qty = Decimal(str(comp['Quantity_Current'])) - Decimal(str(qty))
                        comp_status = 'Depleted' if comp_new_qty <= 0 else (comp.get('Status') or 'Available')
                        cursor.execute(
                            "UPDATE Inventory_Batches SET Quantity_Current = %s, Status = %s WHERE Batch_ID = %s",
                            (comp_new_qty, comp_status, comp['Batch_ID']),
                        )
                        comp_bc = comp.get('Internal_Barcode')
                        cursor.execute(
                            """
                            SELECT Batch_ID FROM Inventory_Batches
                            WHERE Product_ID = %s AND Location_ID = %s
                            LIMIT 1 FOR UPDATE
                            """,
                            (comp['Product_ID'], new_location_id),
                        )
                        comp_dest = cursor.fetchone()
                        if comp_dest:
                            comp_dest_id = comp_dest['Batch_ID']
                            cursor.execute(
                                """
                                UPDATE Inventory_Batches
                                SET Quantity_Current = Quantity_Current + %s,
                                    Status = CASE WHEN Status = 'Depleted' THEN 'Available' ELSE Status END
                                WHERE Batch_ID = %s
                                """,
                                (qty, comp_dest_id),
                            )
                        else:
                            cursor.execute(
                                """
                                INSERT INTO Inventory_Batches
                                (Product_ID, Parent_Batch_ID, Location_ID, Lot_Number, Expiry_Date, Quantity_Initial,
                                Quantity_Current, PO_ID, BR_ID, Status, Internal_Barcode,
                                Unit_Price_Received, Tax_Rate_Percent, Discount_Percent, Created_At)
                                VALUES (%s, %s, %s, %s, %s, 0, %s, %s, %s, 'Available', %s, 0, 0, 0, NOW())
                                """,
                                (
                                    comp['Product_ID'], final_target_id, new_location_id,
                                    comp.get('Lot_Number'), comp.get('Expiry_Date'), qty,
                                    comp.get('PO_ID'), comp.get('BR_ID'), comp_bc,
                                ),
                            )
                            comp_dest_id = cursor.lastrowid
                        self.stock_movement_log.create_movement_log(
                            product_id=comp['Product_ID'],
                            movement_type='Transfer',
                            qty_change=Decimal(str(-abs(qty))),
                            unit_used=comp.get('Stock_Unit') or 'U',
                            batch_id=comp['Batch_ID'],
                            user_id=user_id,
                            notes=f"Transfert SPLITE: Loc {original['Location_ID']} -> {new_location_id}",
                            external_cursor=cursor,
                        )
                        self.stock_movement_log.create_movement_log(
                            product_id=comp['Product_ID'],
                            movement_type='Transfer',
                            qty_change=Decimal(str(qty)),
                            unit_used=comp.get('Stock_Unit') or 'U',
                            batch_id=comp_dest_id,
                            user_id=user_id,
                            notes=f"Transfert SPLITE: Loc {original['Location_ID']} -> {new_location_id}",
                            external_cursor=cursor,
                        )

                    conn.commit()
                    return True

                except Exception as inner_e:
                    conn.rollback()
                    logging.error(f"SQL Error in transfer: {inner_e}")
                    raise inner_e
                finally:
                    cursor.close()

        except Exception as e:
            logging.error(f"Critical Error in transfer_batch_location: {e}", exc_info=True)
            return False


    def unpack_and_transfer_batch(
        self,
        batch_id: int,
        new_location_id: int,
        qty_to_unpack: int,
        conversion_factor: float,
        target_unit: str = "Unité",
        custom_barcode: Optional[str] = None,
        custom_selling_price_ht: Optional[Decimal] = None,
        source_unit: Optional[str] = None,
        user_id: Optional[int] = None
    ) -> Tuple[bool, Optional[str], Optional[Dict]]:
        """
        Déconditionne une quantité de lot parent (ex: Carton/Boîte) en sous-unités de détail (ex: Pièce/Flacon),
        l'affecte à un emplacement de destination, recalcule le prix unitaire et journalise le mouvement.
        Prend en compte les unités et facteurs définis dans les Données de Base (Produits), tout en permettant
        l'intervention et la personnalisation par l'utilisateur.
        """
        if qty_to_unpack <= 0:
            return False, "La quantité à déconditionner doit être supérieure à 0.", None
        if conversion_factor <= 0:
            return False, "Le facteur de conversion doit être supérieur à 0.", None

        try:
            with self.db.get_db_connection() as conn:
                conn.autocommit = False
                cursor = conn.cursor(dictionary=True)

                try:
                    # 1. Verrouiller et récupérer le lot parent avec toutes les unités du produit et son emplacement
                    cursor.execute("""
                        SELECT b.*, p.Product_Name, p.Barcode AS Product_Barcode, p.Stock_Unit, p.Ordering_Unit,
                               p.Stock_Qty_Per_Order_Unit, p.Usage_Unit, p.Usage_Qty_Per_Stock_Unit,
                               COALESCE(loc_src.Location_Name, CONCAT('Emplacement #', b.Location_ID)) AS Source_Location_Name
                        FROM Inventory_Batches b
                        JOIN Products_Master p ON b.Product_ID = p.Product_ID
                        LEFT JOIN Locations loc_src ON b.Location_ID = loc_src.Location_ID
                        WHERE b.Batch_ID = %s FOR UPDATE
                    """, (batch_id,))

                    source = cursor.fetchone()
                    if not source:
                        conn.rollback()
                        return False, "Lot source introuvable.", None

                    cursor.execute("SELECT Location_Name FROM Locations WHERE Location_ID = %s", (new_location_id,))
                    loc_target_row = cursor.fetchone()
                    target_location_name = (
                        loc_target_row.get('Location_Name') if loc_target_row and loc_target_row.get('Location_Name')
                        else f"Emplacement #{new_location_id}"
                    )

                    curr_stock = float(source.get('Quantity_Current', 0))
                    if curr_stock < qty_to_unpack:
                        conn.rollback()
                        return False, f"Stock insuffisant (Disponible: {curr_stock}, Demandé: {qty_to_unpack}).", None

                    # 2. Calcul des quantités et coûts résultants
                    conv_dec = Decimal(str(conversion_factor))
                    target_qty = int(Decimal(str(qty_to_unpack)) * conv_dec)
                    unit_price_src = Decimal(str(source.get('Unit_Price_Received', 0.0)))
                    target_unit_price = (unit_price_src / conv_dec).quantize(Decimal('0.01'))

                    resolved_source_unit = (
                        source_unit.strip() if source_unit and source_unit.strip()
                        else (source.get('Stock_Unit') or source.get('Ordering_Unit') or 'Boîte')
                    )

                    # 3. Déduire du lot source
                    source_new_qty = Decimal(str(source['Quantity_Current'])) - Decimal(str(qty_to_unpack))
                    source_status = 'Depleted' if source_new_qty <= 0 else source.get('Status', 'Available')
                    cursor.execute("""
                        UPDATE Inventory_Batches
                        SET Quantity_Current = %s,
                            Status = %s
                        WHERE Batch_ID = %s
                    """, (source_new_qty, source_status, batch_id))

                    # 4. Calcul du prix de vente HT de l'unité déconditionnée
                    if custom_selling_price_ht is not None and Decimal(str(custom_selling_price_ht)) > Decimal('0.00'):
                        target_selling_ht = Decimal(str(custom_selling_price_ht)).quantize(Decimal('0.01'))
                    else:
                        selling_ht = Decimal(str(source.get('Selling_Price_HT', 0.0)))
                        target_selling_ht = (selling_ht / conv_dec).quantize(Decimal('0.01')) if selling_ht > 0 else Decimal('0.00')

                    # Insertion du nouveau lot détail : Reception_Note et BR_ID sont explicitement NULL pour NE PAS créer de fausse réclamation
                    insert_query = """
                        INSERT INTO Inventory_Batches
                        (Product_ID, Location_ID, Lot_Number, Expiry_Date,
                         Quantity_Initial, Quantity_Current, Status, Created_At,
                         Unit_Price_Received, Tax_Rate_Percent, Discount_Percent,
                         Selling_Price_HT, Selling_Price_HT_2, Selling_Price_HT_3, Selling_Price_HT_4,
                         Selling_TVA_Percent, Reception_Note, Supplier_ID, External_Barcode, Internal_Barcode, PO_ID, BR_ID,
                         Parent_Batch_ID, Batch_Type)
                        VALUES (%s, %s, %s, %s, %s, %s, 'Available', NOW(), %s, %s, %s, %s, %s, %s, %s, %s, NULL, %s, %s, 'TMP', NULL, NULL, %s, 'Extracted_Retail')
                    """

                    cursor.execute(insert_query, (
                        source['Product_ID'],
                        new_location_id,
                        source['Lot_Number'],
                        source['Expiry_Date'],
                        target_qty,
                        target_qty,
                        target_unit_price,
                        source.get('Tax_Rate_Percent', 0.0),
                        source.get('Discount_Percent', 0.0),
                        target_selling_ht,
                        Decimal('0.00'),
                        Decimal('0.00'),
                        Decimal('0.00'),
                        source.get('Selling_TVA_Percent', 0.0),
                        source.get('Supplier_ID'),
                        source.get('External_Barcode', ''),
                        batch_id,
                    ))
                    new_batch_id = cursor.lastrowid

                    # 5. Définir le code-barres interne (vérification stricte de collision)
                    if custom_barcode and custom_barcode.strip():
                        final_barcode = custom_barcode.strip()
                        is_avail, err_bc = self.is_barcode_available(final_barcode)
                        if not is_avail:
                            conn.rollback()
                            return False, f"Code-barres invalide ou déjà utilisé : {err_bc}", None
                    else:
                        final_barcode = self.generate_unique_barcode()

                    cursor.execute("UPDATE Inventory_Batches SET Internal_Barcode = %s WHERE Batch_ID = %s", (final_barcode, new_batch_id))

                    # 6. Journaliser le mouvement double avec détails complets sur le produit et code-barres source
                    source_barcode = (
                        source.get('Internal_Barcode') or
                        source.get('External_Barcode') or
                        source.get('Product_Barcode') or
                        'Non spécifié'
                    )
                    source_loc_name = source.get('Source_Location_Name') or 'Non spécifié'

                    # A. Sortie du lot parent
                    note_source = (
                        f"Déconditionnement : Sortie de {qty_to_unpack} {resolved_source_unit} "
                        f"du produit '{source['Product_Name']}' (Lot #{source['Lot_Number']}, Code-barres: {source_barcode}) "
                        f"vers {target_location_name} (Nouveau code-barres: {final_barcode}). "
                        f"Ratio: 1 {resolved_source_unit} = {conversion_factor} {target_unit} (+{target_qty} {target_unit})."
                    )
                    self.stock_movement_log.create_movement_log(
                        product_id=source['Product_ID'],
                        movement_type='Transfer',
                        qty_change=Decimal(str(-abs(qty_to_unpack))),
                        unit_used=resolved_source_unit,
                        batch_id=batch_id,
                        user_id=user_id,
                        notes=note_source,
                        external_cursor=cursor
                    )

                    # B. Entrée du lot détail
                    note_target = (
                        f"Déconditionnement : Entrée de +{target_qty} {target_unit} (Nouveau code-barres: {final_barcode}) "
                        f"issu du produit '{source['Product_Name']}' (Lot #{source['Lot_Number']}, "
                        f"Code-barres source: {source_barcode}, Emplacement source: {source_loc_name}). "
                        f"Déduit du parent: -{qty_to_unpack} {resolved_source_unit} vers {target_location_name}. "
                        f"Ratio: 1 {resolved_source_unit} = {conversion_factor} {target_unit}."
                    )
                    self.stock_movement_log.create_movement_log(
                        product_id=source['Product_ID'],
                        movement_type='Transfer',
                        qty_change=Decimal(str(target_qty)),
                        unit_used=target_unit,
                        batch_id=new_batch_id,
                        user_id=user_id,
                        notes=note_target,
                        external_cursor=cursor
                    )

                    conn.commit()
                    return True, None, {
                        'batch_id': new_batch_id,
                        'barcode': final_barcode,
                        'qty': target_qty,
                        'product_name': source['Product_Name'],
                        'lot_number': source['Lot_Number'],
                        'expiry_date': source['Expiry_Date'],
                        'unit': target_unit,
                        'unit_price_received': target_unit_price,
                        'selling_price_ht': target_selling_ht
                    }

                except Exception as inner_e:
                    conn.rollback()
                    logging.error(f"SQL Error in unpack_and_transfer_batch: {inner_e}", exc_info=True)
                    return False, str(inner_e), None
                finally:
                    cursor.close()

        except Exception as e:
            logging.error(f"Critical Error in unpack_and_transfer_batch: {e}", exc_info=True)
            return False, str(e), None


    def extract_retail_batch(
        self,
        parent_batch_id: int,
        extracted_qty: float,
        retail_product_id: Optional[int] = None,
        target_location_id: Optional[int] = None,
        user_id: Optional[int] = None,
        custom_barcode: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Extrait une quantité d'un lot parent (vrac / gros) pour créer un sous-lot de détail (Extracted_Retail).
        Garantit l'atomicité de la transaction et journalise le mouvement dans Stock_Movement_Log avec 'BULK_EXTRACTION'.
        """
        if extracted_qty <= 0:
            return {"success": False, "message": "La quantité extraite doit être supérieure à zéro."}

        try:
            with self.db.get_db_connection() as conn:
                conn.autocommit = False
                cursor = conn.cursor(dictionary=True)
                try:
                    # 1. Verrouiller et récupérer le lot parent
                    cursor.execute("""
                        SELECT b.*, p.Product_Name, p.Stock_Unit, p.Usage_Unit
                        FROM Inventory_Batches b
                        JOIN Products_Master p ON b.Product_ID = p.Product_ID
                        WHERE b.Batch_ID = %s FOR UPDATE
                    """, (parent_batch_id,))
                    parent = cursor.fetchone()
                    if not parent:
                        conn.rollback()
                        return {"success": False, "message": f"Lot parent #{parent_batch_id} introuvable."}

                    parent_stock = float(parent.get('Quantity_Current') or 0.0)
                    if parent_stock < extracted_qty:
                        conn.rollback()
                        return {
                            "success": False,
                            "message": f"Stock parent insuffisant (Disponible: {parent_stock}, Demandé: {extracted_qty})."
                        }

                    # Résolution des cibles
                    resolved_product_id = retail_product_id if retail_product_id is not None else parent['Product_ID']
                    resolved_location_id = target_location_id if target_location_id is not None else parent['Location_ID']

                    # 2. Déduction du stock parent
                    new_parent_qty = Decimal(str(parent['Quantity_Current'])) - Decimal(str(extracted_qty))
                    new_parent_status = 'Depleted' if new_parent_qty <= 0 else parent.get('Status', 'Available')
                    cursor.execute("""
                        UPDATE Inventory_Batches
                        SET Quantity_Current = %s, Status = %s
                        WHERE Batch_ID = %s
                    """, (new_parent_qty, new_parent_status, parent_batch_id))

                    # 3. Code-barres pour le lot extrait
                    if custom_barcode and custom_barcode.strip():
                        child_barcode = custom_barcode.strip()
                    else:
                        child_barcode = self.generate_unique_barcode()

                    # 4. Insertion du nouveau lot enfant
                    insert_query = """
                        INSERT INTO Inventory_Batches
                        (Parent_Batch_ID, Batch_Type, Product_ID, Location_ID, Lot_Number, Expiry_Date,
                         Quantity_Initial, Quantity_Current, Status, Created_At,
                         Unit_Price_Received, Tax_Rate_Percent, Discount_Percent,
                         Selling_Price_HT, Selling_Price_HT_2, Selling_Price_HT_3, Selling_Price_HT_4,
                         Selling_TVA_Percent, Reception_Note, Supplier_ID, External_Barcode, Internal_Barcode)
                        VALUES (%s, 'Extracted_Retail', %s, %s, %s, %s, %s, %s, 'Available', NOW(),
                                %s, %s, %s, %s, %s, %s, %s, %s, NULL, %s, %s, %s)
                    """
                    cursor.execute(insert_query, (
                        parent_batch_id,
                        resolved_product_id,
                        resolved_location_id,
                        parent.get('Lot_Number') or '',
                        parent.get('Expiry_Date'),
                        Decimal(str(extracted_qty)),
                        Decimal(str(extracted_qty)),
                        parent.get('Unit_Price_Received', 0.0),
                        parent.get('Tax_Rate_Percent', 0.0),
                        parent.get('Discount_Percent', 0.0),
                        parent.get('Selling_Price_HT', 0.0),
                        parent.get('Selling_Price_HT_2', 0.0),
                        parent.get('Selling_Price_HT_3', 0.0),
                        parent.get('Selling_Price_HT_4', 0.0),
                        parent.get('Selling_TVA_Percent', 0.0),
                        parent.get('Supplier_ID'),
                        parent.get('External_Barcode', ''),
                        child_barcode
                    ))
                    child_batch_id = cursor.lastrowid

                    # 5. Journalisation des mouvements dans Stock_Movement_Log
                    unit_used = parent.get('Usage_Unit') or parent.get('Stock_Unit') or 'Unité'
                    note_parent = f"Extraction détail vers lot #{child_batch_id} (Quantité: {extracted_qty})"
                    note_child = f"Extrait du lot parent #{parent_batch_id} (Quantité: {extracted_qty})"

                    try:
                        self.stock_movement_log.create_movement_log(
                            product_id=parent['Product_ID'],
                            movement_type='BULK_EXTRACTION',
                            qty_change=Decimal(str(-abs(extracted_qty))),
                            unit_used=unit_used,
                            batch_id=parent_batch_id,
                            user_id=user_id,
                            notes=note_parent,
                            external_cursor=cursor
                        )
                        self.stock_movement_log.create_movement_log(
                            product_id=resolved_product_id,
                            movement_type='BULK_EXTRACTION',
                            qty_change=Decimal(str(extracted_qty)),
                            unit_used=unit_used,
                            batch_id=child_batch_id,
                            user_id=user_id,
                            notes=note_child,
                            external_cursor=cursor
                        )
                    except Exception as log_err:
                        logging.warning(f"BULK_EXTRACTION movement log fallback to Transfer: {log_err}")
                        self.stock_movement_log.create_movement_log(
                            product_id=parent['Product_ID'],
                            movement_type='Transfer',
                            qty_change=Decimal(str(-abs(extracted_qty))),
                            unit_used=unit_used,
                            batch_id=parent_batch_id,
                            user_id=user_id,
                            notes=f"[BULK_EXTRACTION] {note_parent}",
                            external_cursor=cursor
                        )
                        self.stock_movement_log.create_movement_log(
                            product_id=resolved_product_id,
                            movement_type='Transfer',
                            qty_change=Decimal(str(extracted_qty)),
                            unit_used=unit_used,
                            batch_id=child_batch_id,
                            user_id=user_id,
                            notes=f"[BULK_EXTRACTION] {note_child}",
                            external_cursor=cursor
                        )

                    conn.commit()
                    return {
                        "success": True,
                        "parent_batch_id": parent_batch_id,
                        "child_batch_id": child_batch_id,
                        "barcode": child_barcode,
                        "extracted_qty": float(extracted_qty),
                        "parent_remaining_qty": float(new_parent_qty),
                        "retail_product_id": resolved_product_id,
                        "target_location_id": resolved_location_id
                    }

                except Exception as inner_e:
                    conn.rollback()
                    logging.error(f"Error in extract_retail_batch: {inner_e}", exc_info=True)
                    return {"success": False, "message": str(inner_e)}
                finally:
                    cursor.close()
        except Exception as e:
            logging.error(f"Database error in extract_retail_batch: {e}", exc_info=True)
            return {"success": False, "message": str(e)}


