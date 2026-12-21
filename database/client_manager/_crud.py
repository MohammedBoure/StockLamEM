# database/client_manager/_crud.py

import logging
from datetime import datetime
import mysql.connector
from ..system_logger import log_methods


def generate_unique_client_code(client_id: int) -> str:
    """
    Génère un numéro client unique, d'apparence aléatoire, d'au moins 4 chiffres (>= 1000)
    en temps constant O(1) sans coût de calcul ni balayage proportionnel au nombre de clients.

    Principe mathématique (bijection par paliers décimaux) :
    - Palier 1 (4 chiffres, 1000..9999, taille 9 000) pour Client_ID 1..9000
    - Palier 2 (5 chiffres, 10000..99999, taille 90 000) pour Client_ID 9001..99000
    - Et ainsi de suite pour tout nombre de chiffres >= 4.
    Le multiplicateur 41957 est premier avec 9 * 10^k (non divisible par 2, 3 ni 5),
    garantissant mathématiquement zéro collision et une bijection globale stricte.
    """
    n = int(client_id)
    if n < 1:
        raise ValueError("client_id must be a positive integer >= 1")

    remaining = n - 1
    base = 1000
    size = 9000

    while remaining >= size:
        remaining -= size
        base *= 10
        size *= 10

    shuffled = (remaining * 41957 + 5183) % size
    return str(base + shuffled)


@log_methods("ClientManager")
class ClientCrudMixin:
    """Opérations CRUD de base et génération du code client unique."""

    @staticmethod
    def _ensure_code_on_row(row):
        """Assure la présence d'un Client_Code (>= 4 chiffres) en O(1) sur un enregistrement client."""
        if isinstance(row, dict) and not row.get("Client_Code"):
            cid = row.get("Client_ID")
            if cid is not None and int(cid) >= 1:
                row["Client_Code"] = generate_unique_client_code(int(cid))
        return row

    def _ensure_codes_on_rows(self, rows):
        if isinstance(rows, list):
            for r in rows:
                self._ensure_code_on_row(r)
        return rows

    def add_client(
        self,
        name,
        contact_person=None,
        phone=None,
        email=None,
        address=None,
        city=None,
        tax_id=None,
        commercial_reg=None,
        price_tier="Prix_1",
        credit_limit=0.0,
    ):
        """
        إضافة عميل جديد مع تحديد الفئة السعرية وسقف الائتمان، وتوليد رقم عميل فريد عشوائي (>= 4 أرقام) في O(1).
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                query = """
                    INSERT INTO Clients 
                    (Client_Name, Contact_Person, Phone, Email, Address, City, Tax_ID_Number, Commercial_Reg_No, Price_Tier, Credit_Limit) 
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """
                params = (
                    name,
                    contact_person,
                    phone,
                    email,
                    address,
                    city,
                    tax_id,
                    commercial_reg,
                    price_tier or "Prix_1",
                    float(credit_limit or 0.0),
                )
                cursor.execute(query, params)
                client_id = cursor.lastrowid
                if client_id and int(client_id) >= 1:
                    client_code = generate_unique_client_code(int(client_id))
                    try:
                        cursor.execute(
                            "UPDATE Clients SET Client_Code = %s WHERE Client_ID = %s",
                            (client_code, client_id),
                        )
                    except mysql.connector.Error as col_err:
                        logging.warning(f"Could not persist Client_Code for client {client_id}: {col_err}")
                logging.info(f"Client '{name}' added with ID {client_id}.")
                return client_id
        except mysql.connector.Error as err:
            if err.errno == 1062:
                logging.warning(f"Client '{name}' already exists (Duplicate entry).")
            else:
                logging.error(f"Database error while adding client '{name}': {err}")
            return None

    def update_client(self, client_id, **kwargs):
        """
        تحديث معلومات العميل بشكل ديناميكي.
        الوسائط المتاحة: name, contact_person, phone, email, address, city, tax_id, commercial_reg, price_tier, credit_limit
        """
        field_map = {
            "name": "Client_Name",
            "contact_person": "Contact_Person",
            "phone": "Phone",
            "email": "Email",
            "address": "Address",
            "city": "City",
            "tax_id": "Tax_ID_Number",
            "commercial_reg": "Commercial_Reg_No",
            "price_tier": "Price_Tier",
            "credit_limit": "Credit_Limit",
        }

        updates = []
        params = []

        for kw, db_field in field_map.items():
            if kw in kwargs and kwargs[kw] is not None:
                updates.append(f"{db_field} = %s")
                params.append(kwargs[kw])

        if not updates:
            logging.warning(f"No fields provided for client update (ID: {client_id}).")
            return False

        params.append(client_id)
        query = f"UPDATE Clients SET {', '.join(updates)} WHERE Client_ID = %s AND Deleted_At IS NULL"

        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(query, tuple(params))
                if cursor.rowcount > 0:
                    logging.info(f"Client {client_id} updated successfully.")
                    return True
                logging.warning(f"No active client found with ID {client_id} for update.")
                return False
        except mysql.connector.Error as e:
            logging.error(f"Error updating client {client_id}: {e}")
            raise

    def get_all_clients(self, include_deleted=False):
        """
        جلب جميع العملاء.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)

                query = "SELECT * FROM Clients"
                if not include_deleted:
                    query += " WHERE Deleted_At IS NULL"
                query += " ORDER BY Client_Name"

                cursor.execute(query)
                clients = self._ensure_codes_on_rows(cursor.fetchall())
                logging.info(f"Fetched {len(clients)} clients.")
                return clients
        except mysql.connector.Error as e:
            logging.error(f"Error fetching clients: {e}")
            raise

    def get_client_by_id(self, client_id):
        """
        جلب عميل محدد باستخدام ID.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                query = "SELECT * FROM Clients WHERE Client_ID = %s"
                cursor.execute(query, (client_id,))
                client = self._ensure_code_on_row(cursor.fetchone())
                return client
        except mysql.connector.Error as e:
            logging.error(f"Error fetching client {client_id}: {e}")
            raise

    def get_client_deletion_blockers(self, client_id):
        """
        Return dict of financial/operational reasons preventing soft-deletion of a client.
        """
        blockers = {
            "debt": 0.0,
            "wallet_balance": 0.0,
            "invoices": 0,
            "active_orders": 0,
        }
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)

                cursor.execute(
                    "SELECT Current_Debt FROM Clients WHERE Client_ID = %s LIMIT 1",
                    (client_id,),
                )
                cli = cursor.fetchone() or {}
                blockers["debt"] = float(cli.get("Current_Debt") or 0.0)

                cursor.execute(
                    "SELECT COUNT(*) AS cnt FROM Sales_Invoices WHERE Client_ID = %s",
                    (client_id,),
                )
                blockers["invoices"] = int((cursor.fetchone() or {}).get("cnt") or 0)

                try:
                    cursor.execute(
                        """
                        SELECT COUNT(*) AS cnt
                        FROM Sales_Orders_Theoretical
                        WHERE Client_ID = %s AND Status != 'CANCELLED'
                        """,
                        (client_id,),
                    )
                    blockers["active_orders"] = int((cursor.fetchone() or {}).get("cnt") or 0)
                except mysql.connector.Error:
                    pass

                try:
                    cursor.execute(
                        """
                        SELECT COALESCE(Current_Balance, 0) AS cur_bal,
                               COALESCE(Real_Deposit_Balance, 0) AS dep_bal,
                               COALESCE(Virtual_Credit_Balance, 0) AS virt_bal
                        FROM Client_Wallets
                        WHERE Client_ID = %s
                        LIMIT 1
                        """,
                        (client_id,),
                    )
                    w = cursor.fetchone() or {}
                    blockers["wallet_balance"] = max(
                        float(w.get("cur_bal") or 0.0),
                        float(w.get("dep_bal") or 0.0) + float(w.get("virt_bal") or 0.0),
                    )
                except mysql.connector.Error:
                    pass
                cursor.close()
        except mysql.connector.Error as e:
            logging.error(f"Database error checking blockers for client {client_id}: {e}")
        return blockers

    def soft_delete_client(self, client_id):
        """
        حذف منطقي (Soft Delete) لعميل — ممنوع تماماً إذا كان عليه ديون أو رصيد محفظة أو فواتير أو بونات نشطة.
        """
        blockers = self.get_client_deletion_blockers(client_id)
        if (
            blockers["debt"] > 0.01
            or blockers["wallet_balance"] > 0.01
            or blockers["invoices"] > 0
            or blockers["active_orders"] > 0
        ):
            logging.error(f"Cannot soft delete client {client_id}. Blockers: {blockers}")
            return False
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                query = "UPDATE Clients SET Deleted_At = %s WHERE Client_ID = %s AND Deleted_At IS NULL"
                params = (datetime.now(), client_id)
                cursor.execute(query, params)

                if cursor.rowcount > 0:
                    logging.info(f"Client {client_id} soft deleted successfully.")
                    return True
                return False
        except mysql.connector.Error as e:
            logging.error(f"Database error while soft deleting client {client_id}: {e}")
            return False
