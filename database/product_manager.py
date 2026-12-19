# database/product_manager.py

import mysql.connector
import logging
import secrets
from typing import Any, List, Dict, Optional, Tuple
from decimal import Decimal
from .system_logger import log_methods

_SINGLE_PRIMARY_REF_SQL = "NULLIF(TRIM(p.Manuf_Cat_No), '') AS Primary_Ref"
_SINGLE_ALL_REFS_SQL = "NULLIF(TRIM(p.Manuf_Cat_No), '') AS All_Refs"
_RANDOM = secrets.SystemRandom()
_NON_UNIQUE_BARCODE_INDEX_CHECKED = False


def generate_random_barcode_candidate(length: int = 6) -> str:
    """Return a short, random-looking numeric barcode candidate of `length` digits."""
    low = 10 ** (length - 1)
    high = (10 ** length) - 1
    return str(_RANDOM.randint(low, high))


def ensure_non_unique_barcode_location_index(cursor) -> None:
    """Drop the legacy unique constraint on Inventory_Batches(Internal_Barcode, Location_ID) if present."""
    global _NON_UNIQUE_BARCODE_INDEX_CHECKED
    if _NON_UNIQUE_BARCODE_INDEX_CHECKED:
        return
    try:
        cursor.execute(
            "SHOW INDEX FROM Inventory_Batches WHERE Key_name = 'idx_barcode_location' AND Non_unique = 0"
        )
        rows = cursor.fetchall()
        if rows:
            cursor.execute("ALTER TABLE Inventory_Batches DROP INDEX idx_barcode_location")
            cursor.execute(
                "CREATE INDEX idx_barcode_location ON Inventory_Batches(Internal_Barcode, Location_ID)"
            )
    except Exception as exc:
        logging.debug(f"Could not relax idx_barcode_location index: {exc}")
    finally:
        _NON_UNIQUE_BARCODE_INDEX_CHECKED = True


@log_methods()
class ProductManager:
    """
    Gestion des opérations sur la table des produits (Products_Master).
    Mise à jour : Protection désactivée pour permettre la correction des unités.
    Integration : Ajout du champ Is_Billable et Réf unique directe par produit (Manuf_Cat_No).
    """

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

    def set_product_pos_priority_group(self, product_id: int, group_number: Optional[int]) -> bool:
        """
        Définit ou efface le groupe/liste de priorité pour la vente en caisse (1, 2, 3... ou None).
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE Products_Master SET POS_Priority_Group = %s WHERE Product_ID = %s",
                    (group_number, product_id)
                )
                conn.commit()
                logging.info(f"Produit {product_id}: Groupe prioritaire défini à {group_number}")
                return True
        except Exception as e:
            logging.error(f"Erreur set_product_pos_priority_group pour produit {product_id}: {e}", exc_info=True)
            return False

    def get_assigned_pos_priority_groups(self) -> List[int]:
        """
        Retourne la liste triée de tous les numéros de groupes prioritaires actuellement assignés.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT DISTINCT POS_Priority_Group FROM Products_Master "
                    "WHERE POS_Priority_Group IS NOT NULL AND POS_Priority_Group > 0 AND Deleted_At IS NULL "
                    "ORDER BY POS_Priority_Group"
                )
                return [int(r[0]) for r in cursor.fetchall() if r[0] is not None]
        except Exception as e:
            logging.error(f"Erreur get_assigned_pos_priority_groups: {e}")
            return []

    def add_product_barcode(self, product_id: int, new_barcode: str) -> Tuple[bool, str]:
        """
        Ajoute un nouveau code-barres aux codes-barres multiples du produit (séparés par virgule).
        """
        import re
        new_barcode = str(new_barcode or "").strip()
        if not new_barcode:
            return False, "Code-barres vide."

        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute("SELECT Barcode FROM Products_Master WHERE Product_ID = %s", (product_id,))
                row = cursor.fetchone()
                if not row:
                    return False, "Produit non trouvé."

                curr = str(row.get('Barcode') or "").strip()
                existing_parts = [p.strip() for p in re.split(r'[,;/|\n]+', curr) if p.strip()]

                if new_barcode in existing_parts:
                    return True, curr

                existing_parts.append(new_barcode)
                updated_str = ", ".join(existing_parts)

                cursor.execute(
                    "UPDATE Products_Master SET Barcode = %s WHERE Product_ID = %s",
                    (updated_str, product_id)
                )
                conn.commit()
                logging.info(f"Produit {product_id}: Code-barres '{new_barcode}' ajouté. Nouveaux codes: {updated_str}")
                return True, updated_str
        except Exception as e:
            logging.error(f"Erreur add_product_barcode pour produit {product_id}: {e}", exc_info=True)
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

    # ------------------------------------------------------------------
    # Produits compagnons liés (prix d'achat 0 & prix de vente 0)
    # ------------------------------------------------------------------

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

    def is_zero_price_companion_product(self, product_id: int) -> bool:
        """Retourne True si le produit a un prix d'achat = 0 et un prix de vente = 0."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    """
                    SELECT
                        COALESCE(p.Default_Selling_Price_HT, 0.00) AS Default_Sell,
                        COALESCE(MAX(CASE WHEN b.Status IN ('Available', 'ACTIVE') THEN b.Unit_Price_Received ELSE 0 END), 0.00) AS Max_Buy,
                        COALESCE(MAX(CASE WHEN b.Status IN ('Available', 'ACTIVE') THEN b.Selling_Price_HT ELSE 0 END), 0.00) AS Max_Sell
                    FROM Products_Master p
                    LEFT JOIN Inventory_Batches b ON p.Product_ID = b.Product_ID
                    WHERE p.Product_ID = %s AND p.Deleted_At IS NULL
                    GROUP BY p.Product_ID
                    """,
                    (int(product_id),),
                )
                row = cursor.fetchone()
                if not row:
                    return False
                return (
                    float(row.get("Default_Sell") or 0) <= 0.0
                    and float(row.get("Max_Buy") or 0) <= 0.0
                    and float(row.get("Max_Sell") or 0) <= 0.0
                )
        except Exception as err:
            logging.error(f"is_zero_price_companion_product error: {err}")
            return False

    def get_zero_price_companion_candidates(self, exclude_product_id: Optional[int] = None) -> List[Dict]:
        """
        Retourne les produits éligibles comme pièce liée à prix 0
        (prix d'achat = 0 et prix de vente = 0, ayant idéalement du stock ou existant au catalogue).
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                self.ensure_linked_companions_table(cursor)
                params = []
                excl_sql = ""
                if exclude_product_id is not None:
                    excl_sql = "AND p.Product_ID <> %s"
                    params.append(int(exclude_product_id))
                cursor.execute(
                    f"""
                    SELECT
                        p.Product_ID,
                        p.Product_Name,
                        COALESCE(p.Barcode, '') AS Barcode,
                        COALESCE(p.Manuf_Cat_No, '') AS Manuf_Cat_No,
                        COALESCE(m.Manuf_Name, '') AS Manuf_Name,
                        COALESCE(SUM(CASE WHEN b.Status IN ('Available', 'ACTIVE') THEN b.Quantity_Current ELSE 0 END), 0) AS Stock_Qty,
                        COALESCE(MAX(CASE WHEN b.Status IN ('Available', 'ACTIVE') THEN b.Unit_Price_Received ELSE 0 END), 0.00) AS Max_Buy,
                        COALESCE(MAX(CASE WHEN b.Status IN ('Available', 'ACTIVE') THEN b.Selling_Price_HT ELSE 0 END), 0.00) AS Max_Sell,
                        COALESCE(p.Default_Selling_Price_HT, 0.00) AS Default_Sell
                    FROM Products_Master p
                    LEFT JOIN Manufacturers m ON p.Manuf_ID = m.Manuf_ID
                    LEFT JOIN Inventory_Batches b ON p.Product_ID = b.Product_ID
                    WHERE p.Deleted_At IS NULL
                      {excl_sql}
                    GROUP BY p.Product_ID
                    HAVING Max_Buy <= 0 AND Max_Sell <= 0 AND Default_Sell <= 0
                    ORDER BY Stock_Qty DESC, p.Product_Name ASC
                    """,
                    tuple(params),
                )
                return cursor.fetchall() or []
        except Exception as err:
            logging.error(f"get_zero_price_companion_candidates error: {err}")
            return []

    def get_linked_companions(self, main_product_id: int) -> List[Dict]:
        """Retourne la liste des produits compagnons liés à un produit principal."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                self.ensure_linked_companions_table(cursor)
                cursor.execute(
                    """
                    SELECT
                        plc.Main_Product_ID,
                        plc.Companion_Product_ID AS Product_ID,
                        plc.Qty_Per_Unit,
                        p.Product_Name,
                        COALESCE(p.Barcode, '') AS Barcode,
                        COALESCE(p.Manuf_Cat_No, '') AS Manuf_Cat_No,
                        COALESCE(SUM(CASE WHEN b.Status IN ('Available', 'ACTIVE') THEN b.Quantity_Current ELSE 0 END), 0) AS Stock_Qty
                    FROM Product_Linked_Companions plc
                    JOIN Products_Master p ON p.Product_ID = plc.Companion_Product_ID AND p.Deleted_At IS NULL
                    LEFT JOIN Inventory_Batches b ON b.Product_ID = p.Product_ID
                    WHERE plc.Main_Product_ID = %s
                    GROUP BY plc.Main_Product_ID, plc.Companion_Product_ID, plc.Qty_Per_Unit,
                             p.Product_Name, p.Barcode, p.Manuf_Cat_No
                    ORDER BY p.Product_Name ASC
                    """,
                    (int(main_product_id),),
                )
                return cursor.fetchall() or []
        except Exception as err:
            logging.error(f"get_linked_companions error: {err}")
            return []

    def set_linked_companions(self, main_product_id: int, companion_ids: List[int]) -> Tuple[bool, str]:
        """
        Remplace les produits compagnons (prix 0) associés à `main_product_id`.
        Empêche l'auto-liaison, les boucles et les produits dont le prix achat/vente n'est pas 0.
        """
        main_pid = int(main_product_id)
        clean_ids: List[int] = []
        seen = set()
        for raw_cid in companion_ids or []:
            try:
                cid = int(raw_cid)
            except (TypeError, ValueError):
                continue
            if cid <= 0 or cid == main_pid or cid in seen:
                continue
            seen.add(cid)
            clean_ids.append(cid)

        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                self.ensure_linked_companions_table(cursor)

                for cid in clean_ids:
                    # Vérifie que le compagnon est bien à prix 0 (achat = 0 et vente = 0)
                    cursor.execute(
                        """
                        SELECT
                            p.Product_Name,
                            COALESCE(p.Default_Selling_Price_HT, 0.00) AS Default_Sell,
                            COALESCE(MAX(CASE WHEN b.Status IN ('Available', 'ACTIVE') THEN b.Unit_Price_Received ELSE 0 END), 0.00) AS Max_Buy,
                            COALESCE(MAX(CASE WHEN b.Status IN ('Available', 'ACTIVE') THEN b.Selling_Price_HT ELSE 0 END), 0.00) AS Max_Sell
                        FROM Products_Master p
                        LEFT JOIN Inventory_Batches b ON p.Product_ID = b.Product_ID
                        WHERE p.Product_ID = %s AND p.Deleted_At IS NULL
                        GROUP BY p.Product_ID
                        """,
                        (cid,),
                    )
                    c_row = cursor.fetchone()
                    if not c_row:
                        return False, f"Produit compagnon #{cid} introuvable."
                    if (
                        float(c_row.get("Default_Sell") or 0) > 0.0
                        or float(c_row.get("Max_Buy") or 0) > 0.0
                        or float(c_row.get("Max_Sell") or 0) > 0.0
                    ):
                        return (
                            False,
                            f"Le produit « {c_row.get('Product_Name')} » doit avoir un prix d'achat 0 et un prix de vente 0 pour être lié comme pièce compagnon.",
                        )
                    # Empêche les liaisons circulaires
                    cursor.execute(
                        "SELECT 1 FROM Product_Linked_Companions WHERE Main_Product_ID = %s AND Companion_Product_ID = %s LIMIT 1",
                        (cid, main_pid),
                    )
                    if cursor.fetchone():
                        return False, "Liaison circulaire interdite entre ces deux produits."

                cursor.execute(
                    "DELETE FROM Product_Linked_Companions WHERE Main_Product_ID = %s",
                    (main_pid,),
                )
                for cid in clean_ids:
                    cursor.execute(
                        """
                        INSERT INTO Product_Linked_Companions (Main_Product_ID, Companion_Product_ID, Qty_Per_Unit)
                        VALUES (%s, %s, 1)
                        """,
                        (main_pid, cid),
                    )
                conn.commit()
                return True, "Liaison enregistrée avec succès."
        except Exception as err:
            logging.error(f"set_linked_companions error: {err}", exc_info=True)
            return False, str(err)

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
