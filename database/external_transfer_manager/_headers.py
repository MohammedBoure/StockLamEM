# database/external_transfer_manager/_headers.py

import logging
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

import mysql.connector

from ..system_logger import log_methods


@log_methods("ExternalTransferManager")
class TransferHeadersMixin:
    """Gestion des en-têtes de transferts, schéma et références d'affichage."""

    def _ensure_transfer_schema(self):
        if type(self)._transfer_schema_checked:
            return
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SHOW COLUMNS FROM External_Transfer_Log LIKE 'Transfer_Type'")
                transfer_type_col = cursor.fetchone()
                transfer_type_def = ""
                if transfer_type_col:
                    if isinstance(transfer_type_col, dict):
                        transfer_type_def = str(transfer_type_col.get('Type', ''))
                    elif isinstance(transfer_type_col, (list, tuple)) and len(transfer_type_col) > 1:
                        transfer_type_def = str(transfer_type_col[1])

                if "Return" not in transfer_type_def or "Outbound" not in transfer_type_def:
                    logging.info("Updating External_Transfer_Log.Transfer_Type enum for BL/BR workflow...")
                    cursor.execute("""
                        ALTER TABLE External_Transfer_Log
                        MODIFY COLUMN Transfer_Type ENUM('Outbound', 'Return', 'Free', 'Paid') DEFAULT 'Outbound'
                    """)
                    conn.commit()

                cursor.execute("SHOW COLUMNS FROM External_Transfer_Log LIKE 'Ref_Transfer_ID'")
                if not cursor.fetchone():
                    logging.info("Adding Ref_Transfer_ID to External_Transfer_Log...")
                    cursor.execute("ALTER TABLE External_Transfer_Log ADD COLUMN Ref_Transfer_ID INT UNSIGNED NULL DEFAULT NULL")
                    cursor.execute("ALTER TABLE External_Transfer_Log ADD CONSTRAINT fk_ref_transfer FOREIGN KEY (Ref_Transfer_ID) REFERENCES External_Transfer_Log(Transfer_ID) ON DELETE SET NULL")
                    conn.commit()

                type(self)._transfer_schema_checked = True
        except Exception as e:
            logging.error(f"External transfer schema check error: {e}")

    # --------------------------------------------------------------------------
    #  Header Operations (Log)
    # --------------------------------------------------------------------------
    def create_transfer_header(self, partner_id: int, transfer_type: str, notes: str, user_id: int, ref_transfer_id: Optional[int] = None) -> Optional[int]:
        """إنشاء رأس وثيقة التحويل (Draft)."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                query = """
                    INSERT INTO External_Transfer_Log
                    (Partner_ID, Transfer_Type, Status, Notes, Created_By, Ref_Transfer_ID, Transaction_Date)
                    VALUES (%s, %s, 'Draft', %s, %s, %s, NOW())
                """
                cursor.execute(query, (partner_id, transfer_type, notes, user_id, ref_transfer_id))
                conn.commit()
                return cursor.lastrowid
        except Exception as e:
            logging.error(f"Error creating transfer header: {e}")
            return None

    def update_transfer_header(self, transfer_id: int, data: Dict) -> bool:
        """تحديث بيانات التحويل (ما دام في حالة Draft)."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                query = """
                    UPDATE External_Transfer_Log
                    SET Partner_ID = %s, Transfer_Type = %s, Notes = %s, Total_Amount = %s
                    WHERE Transfer_ID = %s AND Status = 'Draft'
                """
                cursor.execute(query, (
                    data['Partner_ID'], data['Transfer_Type'],
                    data.get('Notes', ''), data.get('Total_Amount', 0),
                    transfer_id
                ))
                conn.commit()
                return True
        except Exception as e:
            logging.error(f"Error updating transfer {transfer_id}: {e}")
            return False

    def save_transfer_header_only(self, transfer_id, partner_id, transaction_date, user_id, transfer_type='Outbound', ref_transfer_id=None):
        try:
            self._ensure_transfer_schema()
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                if transfer_id:
                    cursor.execute(
                        "SELECT Partner_ID, IFNULL(Transfer_Type, 'Outbound') AS Transfer_Type FROM External_Transfer_Log WHERE Transfer_ID = %s",
                        (transfer_id,)
                    )
                    current_header = cursor.fetchone()
                    if current_header is None:
                        return False, "Transaction introuvable.", transfer_id
                    if current_header['Transfer_Type'] == 'Return' and int(current_header['Partner_ID']) != int(partner_id):
                        return False, "Le partenaire d'un bon de retour ne peut pas etre change.", transfer_id

                    cursor.execute(
                        """
                        UPDATE External_Transfer_Log
                        SET Partner_ID = %s, Transaction_Date = %s, Transfer_Type = %s
                        WHERE Transfer_ID = %s
                        """,
                        (partner_id, transaction_date, transfer_type, transfer_id)
                    )
                    conn.commit()
                    return True, "En-tete enregistre.", transfer_id

                cursor.execute(
                    """
                    INSERT INTO External_Transfer_Log
                    (Partner_ID, Transfer_Type, Status, Created_By, Transaction_Date)
                    VALUES (%s, %s, 'Draft', %s, %s)
                    """,
                    (partner_id, transfer_type, user_id, transaction_date)
                )
                conn.commit()
                return True, "En-tete enregistre.", cursor.lastrowid
        except Exception as e:
            logging.error(f"Error saving transfer header only: {e}")
            return False, str(e), transfer_id

    def get_all_transfers(self) -> List[Dict]:
        """جلب قائمة التحويلات للعرض."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                query = """
                    SELECT t.*, IFNULL(t.Transfer_Type, 'Outbound') as Transfer_Type_Fixed, 
                           COALESCE(c.Client_Name, p.Partner_Name, CONCAT('Client #', t.Partner_ID)) as Partner_Name, 
                           u.Full_Name as Created_By_Name
                    FROM External_Transfer_Log t
                    LEFT JOIN Clients c ON t.Partner_ID = c.Client_ID
                    LEFT JOIN External_Partners p ON t.Partner_ID = p.Partner_ID
                    LEFT JOIN Users u ON t.Created_By = u.User_ID
                    ORDER BY t.Transaction_Date DESC
                """
                cursor.execute(query)
                transfers = cursor.fetchall()
                self.apply_display_references(transfers)
                return transfers
        except Exception as e:
            logging.error(f"Error getting transfers: {e}")
            return []


    def _get_transfer_year(self, transaction_date) -> int:
        if hasattr(transaction_date, 'year'):
            return int(transaction_date.year)

        raw_date = str(transaction_date or "")
        if "-" in raw_date:
            try:
                return int(raw_date.split("-")[0])
            except (TypeError, ValueError):
                pass
        return datetime.now().year

    def get_return_sequence_number(self, transfer_id: int, transaction_date=None) -> int:
        """Return BR numbering is independent from BL IDs and restarts every year."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)

                if transaction_date is None:
                    cursor.execute(
                        "SELECT Transaction_Date FROM External_Transfer_Log WHERE Transfer_ID = %s",
                        (transfer_id,)
                    )
                    row = cursor.fetchone()
                    if row:
                        transaction_date = row.get('Transaction_Date')

                year = self._get_transfer_year(transaction_date)
                start_date = f"{year}-01-01 00:00:00"
                end_date = f"{year + 1}-01-01 00:00:00"
                cursor.execute(
                    """
                    SELECT COUNT(*) AS Seq
                    FROM External_Transfer_Log
                    WHERE IFNULL(Transfer_Type, 'Outbound') = 'Return'
                      AND Transaction_Date >= %s
                      AND Transaction_Date < %s
                      AND (
                            Transaction_Date < %s
                            OR (Transaction_Date = %s AND Transfer_ID <= %s)
                      )
                    """,
                    (start_date, end_date, transaction_date, transaction_date, transfer_id)
                )
                row = cursor.fetchone()
                return int((row or {}).get('Seq') or 1)
        except Exception as e:
            logging.error(f"Error getting BR sequence for transfer {transfer_id}: {e}")
            return int(transfer_id)

    def format_transfer_reference(self, transfer: Dict) -> str:
        transfer_id = int(transfer.get('Transfer_ID'))
        transaction_date = transfer.get('Transaction_Date')
        transfer_type = transfer.get('Transfer_Type') or transfer.get('Transfer_Type_Fixed') or 'Outbound'
        year = self._get_transfer_year(transaction_date)

        if transfer_type == 'Return':
            seq = transfer.get('Return_Sequence')
            if seq is None:
                seq = self.get_return_sequence_number(transfer_id, transaction_date)
            return f"{year}/{int(seq):02d}"

        return f"{year}/{transfer_id:03d}"

    def apply_display_references(self, transfers: List[Dict]) -> None:
        for transfer in transfers:
            try:
                transfer['Display_Ref'] = self.format_transfer_reference(transfer)
            except Exception as e:
                logging.error(f"Error formatting transfer reference: {e}")
                transfer['Display_Ref'] = str(transfer.get('Transfer_ID', ''))


    def get_transfers_filtered(self, start_date, end_date, partner_id=None, status=None):
        """
        جلب التحويلات بناءً على فلاتر لتقليل الحمل على قاعدة البيانات.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)

                query = """
                    SELECT t.*, 
                           COALESCE(c.Client_Name, p.Partner_Name, CONCAT('Client #', t.Partner_ID)) as Partner_Name, 
                           COALESCE(c.Address, p.City, '-') as City
                    FROM External_Transfer_Log t
                    LEFT JOIN Clients c ON t.Partner_ID = c.Client_ID
                    LEFT JOIN External_Partners p ON t.Partner_ID = p.Partner_ID
                    WHERE t.Transaction_Date BETWEEN %s AND %s
                """
                params = [start_date, end_date]

                if partner_id:
                    query += " AND t.Partner_ID = %s"
                    params.append(partner_id)

                if status and status != "Tous":
                    query += " AND t.Status = %s"
                    params.append(status)

                query += " ORDER BY t.Transaction_Date DESC"

                cursor.execute(query, params)
                transfers = cursor.fetchall()
                self.apply_display_references(transfers)
                return transfers
        except Exception as e:
            logging.error(f"Error filtering transfers: {e}")
            return []


    def get_transfer_by_id(self, transfer_id: int) -> Optional[Dict]:
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                query = "SELECT * FROM External_Transfer_Log WHERE Transfer_ID = %s"
                cursor.execute(query, (transfer_id,))
                transfer = cursor.fetchone()
                if transfer:
                    transfer['Display_Ref'] = self.format_transfer_reference(transfer)
                return transfer
        except Exception as e:
            logging.error(f"Error getting transfer header {transfer_id}: {e}")
            return None

