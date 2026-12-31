# database/product_manager/_crud.py

import logging
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

import mysql.connector

from ._helpers import (
    _SINGLE_ALL_REFS_SQL,
    _SINGLE_PRIMARY_REF_SQL,
    generate_random_barcode_candidate,
)

class ProductCrudMixin:
    """Core Products_Master CRUD, barcode generation, references, and search."""

    def __init__(self, db_instance):
        self.db = db_instance

    @staticmethod
    def normalize_ref_code(ref_code: Optional[str], *, allow_empty: bool = True) -> Optional[str]:
        """Normalise une référence produit unique (Réf / Manuf_Cat_No)."""
        clean = str(ref_code or "").strip()
        if not clean:
            if allow_empty:
                return None
            raise ValueError("La référence (Réf) ne peut pas être vide.")
        if len(clean) > 100:
            raise ValueError("La référence (Réf) ne doit pas dépasser 100 caractères.")
        return clean

    def set_product_ref(self, product_id: int, ref_code: str) -> str:
        """Définit ou met à jour l'unique référence (Réf / Manuf_Cat_No) d'un produit."""
        clean_ref = self.normalize_ref_code(ref_code, allow_empty=False)
        with self.db.get_db_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(
                """
                SELECT Product_ID, Product_Name
                FROM Products_Master
                WHERE Manuf_Cat_No = %s AND Product_ID <> %s AND Deleted_At IS NULL
                LIMIT 1
                """,
                (clean_ref, int(product_id)),
            )
            dup = cursor.fetchone()
            if dup:
                raise ValueError(
                    f"La référence '{clean_ref}' est déjà associée au produit « {dup.get('Product_Name') or dup.get('Product_ID')} »."
                )
            cursor.execute(
                "UPDATE Products_Master SET Manuf_Cat_No = %s WHERE Product_ID = %s",
                (clean_ref, int(product_id)),
            )
            conn.commit()
        return clean_ref

    @staticmethod
    def normalize_barcode(barcode_val: Optional[str]) -> Optional[str]:
        clean = str(barcode_val or "").strip()
        if not clean:
            return None
        if len(clean) > 100:
            raise ValueError("Le code-barres ne doit pas dépasser 100 caractères.")
        return clean

    @staticmethod
    def _is_barcode_taken(cursor, candidate: str, exclude_product_id: Optional[int] = None) -> bool:
        if exclude_product_id is not None:
            cursor.execute(
                "SELECT Product_ID FROM Products_Master WHERE Barcode = %s AND Product_ID <> %s AND Deleted_At IS NULL LIMIT 1",
                (candidate, int(exclude_product_id)),
            )
        else:
            cursor.execute(
                "SELECT Product_ID FROM Products_Master WHERE Barcode = %s LIMIT 1",
                (candidate,),
            )
        if cursor.fetchone():
            return True
        if exclude_product_id is None:
            cursor.execute(
                "SELECT Batch_ID FROM Inventory_Batches WHERE Internal_Barcode = %s LIMIT 1",
                (candidate,),
            )
            if cursor.fetchone():
                return True
        return False

    @classmethod
    def generate_unique_product_barcode(cls, cursor, length: int = 6) -> str:
        """Generate a short, random, unique numeric barcode for Products_Master."""
        cur_len = max(4, int(length))
        for _ in range(8):
            for _ in range(50):
                candidate = generate_random_barcode_candidate(cur_len)
                if not cls._is_barcode_taken(cursor, candidate):
                    return candidate
            cur_len += 1
        raise RuntimeError("Impossible de générer un code-barres produit unique.")

    def generate_new_barcode(self, length: int = 6) -> str:
        """Return a fresh unique random barcode checked against the database."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                return self.generate_unique_product_barcode(cursor, length=length)
        except Exception:
            return generate_random_barcode_candidate(length)

    @classmethod
    def ensure_product_barcode(cls, cursor, product_id: int) -> str:
        """Return the product's Master Data barcode, generating and saving one if missing."""
        cursor.execute("SELECT Barcode FROM Products_Master WHERE Product_ID = %s", (int(product_id),))
        row = cursor.fetchone()
        raw_bc = None
        if row is not None:
            raw_bc = row.get("Barcode") if isinstance(row, dict) else row[0]
        clean_bc = str(raw_bc or "").strip()
        if clean_bc:
            if "," in clean_bc:
                first_part = clean_bc.split(",")[0].strip()
                if first_part:
                    return first_part
            return clean_bc

        new_bc = cls.generate_unique_product_barcode(cursor)
        cursor.execute(
            "UPDATE Products_Master SET Barcode = %s WHERE Product_ID = %s",
            (new_bc, int(product_id)),
        )
        return new_bc

    def add_product(self, product_data: Dict) -> bool:
        """
        Ajout d'un nouveau produit.
        """
        logging.info(f"ProduitManager: Tentative d'ajout d'un nouveau produit: {product_data.get('Product_Name')}")

        try:
            ref_code = self.normalize_ref_code(product_data.get('Manuf_Cat_No'), allow_empty=True)
            barcode_val = self.normalize_barcode(product_data.get('Barcode'))
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                if ref_code:
                    cursor.execute(
                        "SELECT Product_ID, Product_Name FROM Products_Master WHERE Manuf_Cat_No = %s AND Deleted_At IS NULL LIMIT 1",
                        (ref_code,),
                    )
                    dup = cursor.fetchone()
                    if dup:
                        dup_name = dup[1] if isinstance(dup, (tuple, list)) else dup.get('Product_Name')
                        raise ValueError(f"La référence '{ref_code}' est déjà associée au produit « {dup_name} ».")
                if barcode_val:
                    cursor.execute(
                        "SELECT Product_ID, Product_Name FROM Products_Master WHERE Barcode = %s AND Deleted_At IS NULL LIMIT 1",
                        (barcode_val,),
                    )
                    dup_bc = cursor.fetchone()
                    if dup_bc:
                        dup_name = dup_bc[1] if isinstance(dup_bc, (tuple, list)) else dup_bc.get('Product_Name')
                        raise ValueError(f"Le code-barres '{barcode_val}' est déjà associé au produit « {dup_name} ».")
                else:
                    barcode_val = self.generate_unique_product_barcode(cursor)
                    if isinstance(product_data, dict):
                        product_data['Barcode'] = barcode_val
                # إضافة Is_Billable إلى الاستعلام
                query = """
                    INSERT INTO Products_Master 
                    (Product_Name, Family_ID, Barcode, Manuf_Cat_No, 
                     Ordering_Unit, Stock_Unit, Stock_Qty_Per_Order_Unit, 
                     Usage_Unit, Usage_Qty_Per_Stock_Unit, 
                     Minimum_Stock_Level, Alert_Before_Expiry_Days, 
                     Manuf_ID, Preferred_Automate_ID, Storage_Temp_Req,
                     Open_Vial_Stability_Days, Is_Billable, Show_In_Alerts, POS_Priority_Group)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """
                
                if not product_data.get('Product_Name') or not product_data.get('Family_ID') or not product_data.get('Manuf_ID'):
                    logging.error("add_product failed: Required fields missing (Product_Name, Family_ID, Manuf_ID).")
                    raise ValueError("Le nom du produit, la famille et la marque sont obligatoires.")

                # إضافة القيمة إلى المعاملات (default False)
                params = (
                    product_data['Product_Name'],
                    product_data['Family_ID'],
                    barcode_val,
                    ref_code,
                    product_data.get('Ordering_Unit', 'Carton'),
                    product_data.get('Stock_Unit', 'Box'),
                    product_data.get('Stock_Qty_Per_Order_Unit', 1),
                    product_data.get('Usage_Unit') or product_data.get('Stock_Unit', 'Box'),
                    Decimal(str(product_data.get('Usage_Qty_Per_Stock_Unit', 1))),
                    product_data.get('Minimum_Stock_Level', 1),
                    product_data.get('Alert_Before_Expiry_Days', 30),
                    product_data['Manuf_ID'],
                    product_data.get('Preferred_Automate_ID'),
                    product_data.get('Storage_Temp_Req'),
                    product_data.get('Open_Vial_Stability_Days', 0),
                    product_data.get('Is_Billable', False),
                    product_data.get('Show_In_Alerts', False),
                    product_data.get('POS_Priority_Group')
                )
                cursor.execute(query, params)
                logging.info(f"Produit '{product_data['Product_Name']}' ajouté avec succès.")
                return True
        except mysql.connector.Error as err:
            logging.error(f"Erreur lors de l'ajout du produit: {err}", exc_info=True)
            return False

    @classmethod
    def build_split_product_variants(cls, product_data: Dict) -> List[Dict]:
        """Build the two paired product payloads (<Name> INT and <Name> EXT) for a SPLITE family."""
        base_name = str(product_data.get("Product_Name") or "").strip()
        base_ref = cls.normalize_ref_code(product_data.get("Manuf_Cat_No"), allow_empty=True)
        variants = []
        for idx, suffix in enumerate(("INT", "EXT")):
            item = dict(product_data)
            item["Product_Name"] = f"{base_name} {suffix}".strip()
            item["Manuf_Cat_No"] = base_ref or None
            # Second unit (EXT) always gets its own newly generated unique barcode
            if idx > 0:
                item["Barcode"] = None
            item["Split_Unit_Suffix"] = suffix
            variants.append(item)
        return variants

    def add_split_products(self, product_data: Dict) -> List[Dict]:
        """
        Create two paired products (<Name> INT and <Name> EXT) in one transaction
        for families configured with SPLITE.
        Returns a list of created item dicts ({Product_Name, Barcode, Manuf_Cat_No, Suffix}), or [] on DB error.
        """
        base_name = str(product_data.get("Product_Name") or "").strip()
        if not base_name or not product_data.get("Family_ID") or not product_data.get("Manuf_ID"):
            logging.error("add_split_products failed: Required fields missing (Product_Name, Family_ID, Manuf_ID).")
            raise ValueError("Le nom du produit, la famille et la marque sont obligatoires.")

        variants = self.build_split_product_variants(product_data)
        try:
            with self.db.get_db_connection() as conn:
                try:
                    cursor = conn.cursor(buffered=True)
                except TypeError:
                    cursor = conn.cursor()

                self.ensure_split_link_columns(cursor)

                # Validate unique Manuf_Cat_No values against other products before inserting either half
                refs_to_check = list(dict.fromkeys(v["Manuf_Cat_No"] for v in variants if v.get("Manuf_Cat_No")))
                for ref_code in refs_to_check:
                    cursor.execute(
                        "SELECT Product_ID, Product_Name FROM Products_Master "
                        "WHERE Manuf_Cat_No = %s AND Deleted_At IS NULL LIMIT 1",
                        (ref_code,),
                    )
                    dup = cursor.fetchone()
                    if dup:
                        dup_name = dup[1] if isinstance(dup, (tuple, list)) else dup.get("Product_Name")
                        raise ValueError(f"La référence '{ref_code}' est déjà associée au produit « {dup_name} ».")

                first_bc = self.normalize_barcode(variants[0].get("Barcode"))
                if first_bc:
                    cursor.execute(
                        "SELECT Product_ID, Product_Name FROM Products_Master "
                        "WHERE Barcode = %s AND Deleted_At IS NULL LIMIT 1",
                        (first_bc,),
                    )
                    dup_bc = cursor.fetchone()
                    if dup_bc:
                        dup_name = dup_bc[1] if isinstance(dup_bc, (tuple, list)) else dup_bc.get("Product_Name")
                        raise ValueError(f"Le code-barres '{first_bc}' est déjà associé au produit « {dup_name} ».")

                insert_query = """
                    INSERT INTO Products_Master 
                    (Product_Name, Family_ID, Barcode, Manuf_Cat_No, 
                     Ordering_Unit, Stock_Unit, Stock_Qty_Per_Order_Unit, 
                     Usage_Unit, Usage_Qty_Per_Stock_Unit, 
                     Minimum_Stock_Level, Alert_Before_Expiry_Days, 
                     Manuf_ID, Preferred_Automate_ID, Storage_Temp_Req,
                     Open_Vial_Stability_Days, Is_Billable, Show_In_Alerts, POS_Priority_Group,
                     Split_Role, Split_Base_Name)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """

                assigned_barcodes = set()
                created = []
                for idx, item in enumerate(variants):
                    bc_val = first_bc if idx == 0 else None
                    if not bc_val or bc_val in assigned_barcodes:
                        for _ in range(32):
                            candidate = self.generate_unique_product_barcode(cursor)
                            if candidate not in assigned_barcodes:
                                bc_val = candidate
                                break
                        else:
                            bc_val = self.generate_unique_product_barcode(cursor)
                    assigned_barcodes.add(bc_val)

                    params = (
                        item["Product_Name"],
                        item["Family_ID"],
                        bc_val,
                        item.get("Manuf_Cat_No"),
                        item.get("Ordering_Unit", "Carton"),
                        item.get("Stock_Unit", "Box"),
                        item.get("Stock_Qty_Per_Order_Unit", 1),
                        item.get("Usage_Unit") or item.get("Stock_Unit", "Box"),
                        Decimal(str(item.get("Usage_Qty_Per_Stock_Unit", 1))),
                        item.get("Minimum_Stock_Level", 1),
                        item.get("Alert_Before_Expiry_Days", 30),
                        item["Manuf_ID"],
                        item.get("Preferred_Automate_ID"),
                        item.get("Storage_Temp_Req"),
                        item.get("Open_Vial_Stability_Days", 0),
                        item.get("Is_Billable", False),
                        item.get("Show_In_Alerts", False),
                        item.get("POS_Priority_Group"),
                        item.get("Split_Unit_Suffix"),
                        base_name,
                    )
                    cursor.execute(insert_query, params)
                    created.append({
                        "Product_ID": getattr(cursor, "lastrowid", None),
                        "Product_Name": item["Product_Name"],
                        "Barcode": bc_val,
                        "Manuf_Cat_No": item.get("Manuf_Cat_No"),
                        "Suffix": item.get("Split_Unit_Suffix"),
                        "Split_Role": item.get("Split_Unit_Suffix"),
                        "Split_Base_Name": base_name,
                    })

                if len(created) == 2 and created[0].get("Product_ID") and created[1].get("Product_ID"):
                    int_id = int(created[0]["Product_ID"])
                    ext_id = int(created[1]["Product_ID"])
                    cursor.execute(
                        "UPDATE Products_Master SET Split_Partner_ID = %s WHERE Product_ID = %s",
                        (ext_id, int_id),
                    )
                    cursor.execute(
                        "UPDATE Products_Master SET Split_Partner_ID = %s WHERE Product_ID = %s",
                        (int_id, ext_id),
                    )
                    cursor.execute(
                        """
                        INSERT INTO Product_Linked_Companions (Main_Product_ID, Companion_Product_ID, Qty_Per_Unit)
                        VALUES (%s, %s, 1)
                        ON DUPLICATE KEY UPDATE Qty_Per_Unit = 1
                        """,
                        (int_id, ext_id),
                    )
                    conn.commit()
                    created[0]["Split_Partner_ID"] = ext_id
                    created[1]["Split_Partner_ID"] = int_id

                logging.info(
                    "Split products created for '%s': %s",
                    base_name,
                    [(c["Product_Name"], c["Barcode"]) for c in created],
                )
                return created
        except mysql.connector.Error as err:
            logging.error(f"Erreur lors de l'ajout des produits divisés (SPLITE): {err}", exc_info=True)
            return []

    def update_product(self, product_id: int, product_data: Dict) -> Tuple[bool, str]:
        """
        تحديث بيانات المنتج.
        تم تعطيل الحماية (Blocking) للسماح بتعديل الوحدات حتى مع وجود مخزون.
        """
        logging.info(f"ProduitManager: Tentative de mise à jour du produit ID: {product_id}")

        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                
                # 1. التحقق من وجود مخزون (للعلم فقط الآن)
                check_stock_query = "SELECT COUNT(*) AS StockCount FROM Inventory_Batches WHERE Product_ID = %s AND Quantity_Current > 0"
                cursor.execute(check_stock_query, (product_id,))
                stock_exists = cursor.fetchone()['StockCount'] > 0
                
                # 2. فحص الحقول الحساسة
                critical_fields = ['Stock_Unit', 'Usage_Unit', 'Usage_Qty_Per_Stock_Unit']
                is_critical_change_attempt = False
                
                current_product_details = self.get_product_by_id(product_id)
                
                for field in critical_fields:
                    if field in product_data:
                        old_value = current_product_details.get(field)
                        new_value = product_data.get(field)
                        
                        if field == 'Usage_Qty_Per_Stock_Unit':
                            old_value = Decimal(str(old_value)) if old_value is not None else None
                            new_value = Decimal(str(new_value)) if new_value is not None else None
                        
                        if old_value != new_value:
                            is_critical_change_attempt = True
                            logging.debug(f"Champ modifié: {field} ({old_value} -> {new_value})")
                            break
                
                # 3. [تعديل] السماح بالتغيير مع تسجيل تحذير فقط
                if stock_exists and is_critical_change_attempt:
                    logging.warning(f"⚠️ AVERTISSEMENT: Modification forcée des unités pour le produit {product_id} alors que du stock existe.")

                if 'Barcode' in product_data:
                    clean_bc = self.normalize_barcode(product_data.get('Barcode'))
                    product_data = dict(product_data)
                    if clean_bc:
                        cursor.execute(
                            """
                            SELECT Product_ID, Product_Name
                            FROM Products_Master
                            WHERE Barcode = %s AND Product_ID <> %s AND Deleted_At IS NULL
                            LIMIT 1
                            """,
                            (clean_bc, product_id),
                        )
                        dup_bc = cursor.fetchone()
                        if dup_bc:
                            return False, f"Le code-barres '{clean_bc}' est déjà associé au produit « {dup_bc.get('Product_Name')} »."
                    else:
                        clean_bc = self.generate_unique_product_barcode(cursor)
                    product_data['Barcode'] = clean_bc

                # 4. التحديث
                if 'Manuf_Cat_No' in product_data:
                    clean_ref = self.normalize_ref_code(product_data.get('Manuf_Cat_No'), allow_empty=True)
                    product_data = dict(product_data)
                    product_data['Manuf_Cat_No'] = clean_ref
                    if clean_ref:
                        cursor.execute(
                            """
                            SELECT Product_ID, Product_Name
                            FROM Products_Master
                            WHERE Manuf_Cat_No = %s AND Product_ID <> %s AND Deleted_At IS NULL
                            LIMIT 1
                            """,
                            (clean_ref, product_id),
                        )
                        dup = cursor.fetchone()
                        if dup:
                            return False, f"La référence '{clean_ref}' est déjà associée au produit « {dup.get('Product_Name')} »."

                fields_to_update = []
                params = []
                
                # إضافة Is_Billable للـ Mapping
                mapping = {
                    'Product_Name': 'Product_Name',
                    'Family_ID': 'Family_ID',
                    'Barcode': 'Barcode',
                    'Manuf_Cat_No': 'Manuf_Cat_No',
                    'Ordering_Unit': 'Ordering_Unit',
                    'Stock_Unit': 'Stock_Unit',
                    'Stock_Qty_Per_Order_Unit': 'Stock_Qty_Per_Order_Unit',
                    'Usage_Unit': 'Usage_Unit',
                    'Usage_Qty_Per_Stock_Unit': 'Usage_Qty_Per_Stock_Unit',
                    'Minimum_Stock_Level': 'Minimum_Stock_Level',
                    'Alert_Before_Expiry_Days': 'Alert_Before_Expiry_Days',
                    'Manuf_ID': 'Manuf_ID',
                    'Preferred_Automate_ID': 'Preferred_Automate_ID',
                    'Storage_Temp_Req': 'Storage_Temp_Req',
                    'Open_Vial_Stability_Days': 'Open_Vial_Stability_Days',
                    'Is_Billable': 'Is_Billable',
                    'Show_In_Alerts': 'Show_In_Alerts',
                    'POS_Priority_Group': 'POS_Priority_Group',
                    'Brand_Mark': 'Brand_Mark',
                    'Category_Name': 'Category_Name',
                    'Color_Finish': 'Color_Finish',
                    'Requires_Serial_Tracking': 'Requires_Serial_Tracking',
                    'Warranty_Months': 'Warranty_Months',
                    'Energy_Efficiency_Class': 'Energy_Efficiency_Class',
                    'Electrical_Power_Watts': 'Electrical_Power_Watts',
                    'Dimensions_HxWxD_CM': 'Dimensions_HxWxD_CM',
                    'Extensible_Attributes': 'Extensible_Attributes',
                    'Default_Selling_Price_HT': 'Default_Selling_Price_HT',
                    'Selling_TVA_Percent': 'Selling_TVA_Percent'
                }

                for key, col in mapping.items():
                    if key in product_data:
                        fields_to_update.append(f"{col} = %s")
                        if key == 'Usage_Qty_Per_Stock_Unit':
                            params.append(Decimal(str(product_data[key])))
                        else:
                            params.append(product_data[key])
                
                if not fields_to_update:
                    return False, "Aucune donnée à modifier."
                    
                params.append(product_id)
                query = f"UPDATE Products_Master SET {', '.join(fields_to_update)} WHERE Product_ID = %s"
                
                cursor.execute(query, tuple(params))
                conn.commit()
                
                return True, "Mise à jour réussie (Attention: Vérifiez votre stock si vous avez changé les unités)."

        except mysql.connector.Error as err:
            logging.error(f"Erreur update_product {product_id}: {err}", exc_info=True)
            return False, str(err)
        except Exception as e:
            logging.error(f"Erreur inattendue update_product {product_id}: {e}", exc_info=True)
            return False, str(e)

    def get_all_products(self) -> List[Dict]:
        """
        يسترجع جميع المنتجات بما في ذلك الحقل الجديد Is_Billable تلقائياً عبر (p.*).
        """
        try:
            with self.db.get_db_connection() as conn:
                try:
                    cursor = conn.cursor(dictionary=True, buffered=True)
                except TypeError:
                    cursor = conn.cursor(dictionary=True)
                self.ensure_split_link_columns(cursor)
                if self.heal_unlinked_split_pairs(cursor):
                    conn.commit()
                query = f"""
                    SELECT p.*, m.Manuf_Name, pf.Family_Name, a.Automate_Name,
                           COALESCE(pf.Is_Split, 0) AS Is_Split,
                           partner.Barcode AS Split_Partner_Barcode,
                           partner.Product_Name AS Split_Partner_Name,
                           {_SINGLE_PRIMARY_REF_SQL}, {_SINGLE_ALL_REFS_SQL}
                    FROM Products_Master p
                    LEFT JOIN Manufacturers m ON p.Manuf_ID = m.Manuf_ID
                    LEFT JOIN Product_Families pf ON p.Family_ID = pf.Family_ID
                    LEFT JOIN Automates a ON p.Preferred_Automate_ID = a.Automate_ID
                    LEFT JOIN Products_Master partner ON p.Split_Partner_ID = partner.Product_ID AND partner.Deleted_At IS NULL
                    WHERE p.Deleted_At IS NULL
                    ORDER BY p.Product_Name
                """
                cursor.execute(query)
                return cursor.fetchall()
        except mysql.connector.Error as err:
            logging.error(f"Erreur get_all_products: {err}", exc_info=True)
            return []

    def get_product_by_id(self, product_id: int) -> Optional[Dict]:
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                query = f"""
                    SELECT p.*, pf.Family_Name, m.Manuf_Name, a.Automate_Name,
                           {_SINGLE_PRIMARY_REF_SQL}, {_SINGLE_ALL_REFS_SQL}
                    FROM Products_Master p
                    LEFT JOIN Product_Families pf ON p.Family_ID = pf.Family_ID
                    LEFT JOIN Manufacturers m ON p.Manuf_ID = m.Manuf_ID
                    LEFT JOIN Automates a ON p.Preferred_Automate_ID = a.Automate_ID
                    WHERE p.Product_ID = %s
                """
                cursor.execute(query, (product_id,))
                return cursor.fetchone()
        except mysql.connector.Error as err:
            logging.error(f"Erreur get_product_by_id {product_id}: {err}", exc_info=True)
            return None

    def get_product_by_barcode(self, barcode: str) -> Optional[Dict]:
        """Look up a master product by exact barcode (or comma-separated barcode token) or manufacturer reference."""
        clean = str(barcode or "").strip()
        if not clean:
            return None
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                query = f"""
                    SELECT p.*, pf.Family_Name, m.Manuf_Name, a.Automate_Name,
                           {_SINGLE_PRIMARY_REF_SQL}, {_SINGLE_ALL_REFS_SQL}
                    FROM Products_Master p
                    LEFT JOIN Product_Families pf ON p.Family_ID = pf.Family_ID
                    LEFT JOIN Manufacturers m ON p.Manuf_ID = m.Manuf_ID
                    LEFT JOIN Automates a ON p.Preferred_Automate_ID = a.Automate_ID
                    WHERE p.Deleted_At IS NULL
                      AND (
                          p.Barcode = %s
                          OR FIND_IN_SET(%s, REPLACE(COALESCE(p.Barcode, ''), ' ', '')) > 0
                          OR p.Manuf_Cat_No = %s
                      )
                    LIMIT 1
                """
                cursor.execute(query, (clean, clean, clean))
                return cursor.fetchone()
        except mysql.connector.Error as err:
            logging.error(f"Erreur get_product_by_barcode {clean}: {err}", exc_info=True)
            return None

    def delete_product(self, product_id: int) -> bool:
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT COUNT(*) FROM Inventory_Batches WHERE Product_ID = %s AND Quantity_Current > 0", (product_id,))
                if cursor.fetchone()[0] > 0:
                    logging.warning(f"Refus suppression produit {product_id}: stock existant.")
                    return False 
                
                cursor.execute("UPDATE Products_Master SET Deleted_At = NOW() WHERE Product_ID = %s", (product_id,))
                return True
        except mysql.connector.Error as err:
            logging.error(f"Erreur delete_product {product_id}: {err}", exc_info=True)
            return False

    def search_products(self, search_term: str, limit=None) -> List[Dict]:
        if search_term is None:
            products = self.get_all_products()
            if limit:
                try:
                    return products[:max(1, int(limit))]
                except (TypeError, ValueError):
                    return products
            return products
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                params = []
                query = f"""
                    SELECT p.*, m.Manuf_Name, pf.Family_Name, a.Automate_Name,
                           {_SINGLE_PRIMARY_REF_SQL}, {_SINGLE_ALL_REFS_SQL}
                    FROM Products_Master p
                    LEFT JOIN Manufacturers m ON p.Manuf_ID = m.Manuf_ID
                    LEFT JOIN Product_Families pf ON p.Family_ID = pf.Family_ID
                    LEFT JOIN Automates a ON p.Preferred_Automate_ID = a.Automate_ID
                    WHERE p.Deleted_At IS NULL 
                    AND (
                        p.Product_Name LIKE %s OR 
                        p.Barcode LIKE %s OR 
                        p.Manuf_Cat_No LIKE %s OR
                        pf.Family_Name LIKE %s OR
                        a.Automate_Name LIKE %s
                    )
                    ORDER BY p.Product_Name
                """
                term = f"%{search_term}%"
                params.extend([term, term, term, term, term])
                if limit:
                    try:
                        limit_value = max(1, min(int(limit), 500))
                        query += " LIMIT %s"
                        params.append(limit_value)
                    except (TypeError, ValueError):
                        pass
                cursor.execute(query, tuple(params))
                return cursor.fetchall()
        except mysql.connector.Error as err:
            logging.error(f"Erreur search_products: {err}", exc_info=True)
            return []

    @staticmethod
    def _row_to_dict(cursor, row) -> Optional[Dict]:
        if row is None:
            return None
        if isinstance(row, dict):
            return dict(row)
        cols = [d[0] for d in (getattr(cursor, "description", None) or [])]
        if cols and len(cols) == len(row):
            return dict(zip(cols, row))
        return None
