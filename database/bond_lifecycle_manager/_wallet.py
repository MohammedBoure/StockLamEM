# database/bond_lifecycle_manager/_wallet.py

import logging
import random
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional

import mysql.connector

from ..document_code_generator import (
    format_invoice_number,
    format_sequential_code,
    next_sequential_code,
)
from ..serial_tracking_manager import SerialTrackingManager
from ._common import (
    SecurityViolationException,
    SplitPaymentMismatchException,
    StateCollisionException,
    _verify_password_secret,
    logger,
)


class BondWalletMixin:
    """Client Wallet management, versements, and internal debits."""

    # =========================================================================
    # 2. CLIENT WALLET & VERSEMENT (الإيداع المالي الفعلي والرصيد الافتراضي)
    # =========================================================================

    def _get_or_create_wallet_locked(self, cursor, client_id: int) -> Dict[str, Any]:
        """Locks and fetches the client's wallet row, initializing it if absent."""
        cursor.execute("SELECT Client_ID, Client_Name FROM Clients WHERE Client_ID = %s", (int(client_id),))
        if not cursor.fetchone():
            raise ValueError(f"Le client avec l'ID #{client_id} n'existe pas dans la base de données.")

        cursor.execute(
            """
            SELECT Wallet_ID, Client_ID, Current_Balance,
                   COALESCE(Real_Deposit_Balance, 0.00) AS Real_Deposit_Balance,
                   COALESCE(Virtual_Credit_Balance, 0.00) AS Virtual_Credit_Balance
            FROM Client_Wallets
            WHERE Client_ID = %s
            FOR UPDATE
            """,
            (int(client_id),),
        )
        wallet = cursor.fetchone()
        if not wallet:
            cursor.execute(
                """
                INSERT INTO Client_Wallets (
                    Client_ID, Current_Balance, Real_Deposit_Balance, Virtual_Credit_Balance
                ) VALUES (%s, 0.00, 0.00, 0.00)
                """,
                (int(client_id),),
            )
            wallet_id = cursor.lastrowid
            return {
                "Wallet_ID": wallet_id,
                "Client_ID": int(client_id),
                "Current_Balance": Decimal("0.00"),
                "Real_Deposit_Balance": Decimal("0.00"),
                "Virtual_Credit_Balance": Decimal("0.00"),
            }
        return {
            "Wallet_ID": wallet["Wallet_ID"],
            "Client_ID": wallet["Client_ID"],
            "Current_Balance": Decimal(str(wallet.get("Current_Balance") or "0.00")),
            "Real_Deposit_Balance": Decimal(str(wallet.get("Real_Deposit_Balance") or "0.00")),
            "Virtual_Credit_Balance": Decimal(str(wallet.get("Virtual_Credit_Balance") or "0.00")),
        }

    def get_client_wallet(self, client_id: int) -> Dict[str, Any]:
        """Returns the current wallet balances (total, real deposit Versement, and virtual credit)."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    """
                    SELECT Wallet_ID, Client_ID, Current_Balance,
                           COALESCE(Real_Deposit_Balance, 0.00) AS Real_Deposit_Balance,
                           COALESCE(Virtual_Credit_Balance, 0.00) AS Virtual_Credit_Balance,
                           Total_Lifetime_Credited, Total_Lifetime_Debited, Wallet_Status
                    FROM Client_Wallets
                    WHERE Client_ID = %s
                    """,
                    (int(client_id),),
                )
                row = cursor.fetchone()
                if not row:
                    return {
                        "client_id": int(client_id),
                        "current_balance": 0.0,
                        "real_deposit_balance": 0.0,
                        "virtual_credit_balance": 0.0,
                        "status": "ACTIVE",
                    }
                return {
                    "wallet_id": row["Wallet_ID"],
                    "client_id": row["Client_ID"],
                    "current_balance": float(row.get("Current_Balance") or 0.0),
                    "real_deposit_balance": float(row.get("Real_Deposit_Balance") or 0.0),
                    "virtual_credit_balance": float(row.get("Virtual_Credit_Balance") or 0.0),
                    "status": row.get("Wallet_Status", "ACTIVE"),
                }
        except Exception as err:
            logger.error(f"Error fetching client wallet: {err}")
            return {
                "client_id": int(client_id),
                "current_balance": 0.0,
                "real_deposit_balance": 0.0,
                "virtual_credit_balance": 0.0,
                "status": "ACTIVE",
            }

    def get_client_wallet_transactions(self, client_id: int, limit: int = 50) -> List[Dict[str, Any]]:
        """Returns recent wallet transactions for the given client."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    """
                    SELECT Transaction_ID, Transaction_Type, Amount, Balance_Before, Balance_After,
                           Source_Document_Type, Source_Document_ID, Affects_Physical_Caisse,
                           Transaction_Notes, Created_At
                    FROM Client_Wallet_Transactions
                    WHERE Client_ID = %s
                    ORDER BY Transaction_ID DESC
                    LIMIT %s
                    """,
                    (int(client_id), int(limit)),
                )
                rows = cursor.fetchall() or []
                return [dict(r) for r in rows]
        except Exception as err:
            logger.error(f"Error fetching client wallet transactions: {err}")
            return []

    def record_real_versement(
        self,
        client_id: int,
        amount_cash: Decimal,
        cashier_user_id: int,
        cash_session_id: Optional[int] = None,
        notes: str = "Versement espèces en caisse",
        payment_method: str = "CASH",
    ) -> Dict[str, Any]:
        """
        Records a Versement (إيداع مالي فعلي):
        - Customer deposits real funds into their store account/wallet.
        - Only CASH ('Espèces') increments the physical Caisse drawer (Expected_Cash).
        - Non-cash methods (BARIDIMOB, CIB, CCP, BANK, CHEQUE) credit the wallet without inflating cash.
        """
        deposit = Decimal(str(amount_cash)).quantize(Decimal("0.01"))
        if deposit <= Decimal("0.00"):
            raise ValueError("Versement amount must be strictly positive.")

        method_raw = str(payment_method or "CASH").strip()
        method_key = method_raw.upper()
        method_labels = {
            "CASH": "Espèce",
            "ESPECE": "Espèce",
            "ESPÈCE": "Espèce",
            "BARIDIMOB": "BaridiMob",
            "CIB": "CIB / EDAHABIA",
            "TPE": "TPE",
            "CCP": "CCP",
            "BANK": "Virement",
            "CHEQUE": "Chèque",
            "CHÈQUE": "Chèque",
        }
        method_db_lbl = method_labels.get(method_key, method_raw or "Espèce")
        affects_caisse = method_key in ("CASH", "ESPECE", "ESPÈCE")
        tx_notes = notes if affects_caisse else f"[{method_db_lbl}] {notes}"

        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._safe_start_transaction(conn)

            # Ensure client exists to prevent Foreign Key constraint error 1452
            cursor.execute("SELECT Client_ID, Client_Name FROM Clients WHERE Client_ID = %s", (int(client_id),))
            cl_record = cursor.fetchone()
            if not cl_record:
                raise ValueError(f"Le client avec l'ID #{client_id} n'existe pas dans la base de données.")

            wallet = self._get_or_create_wallet_locked(cursor, client_id)
            cash_session_id = self._resolve_cash_session_id(cursor, cash_session_id)
            bal_before = wallet["Current_Balance"]
            bal_after = (bal_before + deposit).quantize(Decimal("0.01"))
            real_after = (wallet["Real_Deposit_Balance"] + deposit).quantize(Decimal("0.01"))

            # 1. Update Physical Caisse session ONLY for CASH deposits
            if cash_session_id and affects_caisse:
                cursor.execute(
                    """
                    UPDATE POS_Cash_Sessions
                    SET Expected_Cash = COALESCE(Expected_Cash, 0.00) + %s
                    WHERE Cash_Session_ID = %s
                    """,
                    (deposit, int(cash_session_id)),
                )

            # 2. Record in Client_Payments with the exact payment method
            cursor.execute(
                """
                INSERT INTO Client_Payments (
                    Client_ID, Invoice_ID, Payment_Date, Amount,
                    Payment_Method, Reference, Notes, Created_By
                ) VALUES (%s, NULL, CURDATE(), %s, %s, %s, %s, %s)
                """,
                (
                    int(client_id),
                    deposit,
                    f"Versement ({method_db_lbl})",
                    f"VERS-{int(datetime.now().timestamp())}",
                    tx_notes,
                    int(cashier_user_id),
                ),
            )
            payment_id = cursor.lastrowid or 1

            # 3. Record Wallet Transaction (Affects_Physical_Caisse = TRUE only for CASH)
            cursor.execute(
                """
                INSERT INTO Client_Wallet_Transactions (
                    Wallet_ID, Client_ID, Transaction_Type, Amount,
                    Balance_Before, Balance_After, Source_Document_Type,
                    Source_Document_ID, Authorized_By_User_ID,
                    Affects_Physical_Caisse, Cash_Session_ID, Transaction_Notes
                ) VALUES (%s, %s, 'REAL_CASH_VERSEMENT', %s, %s, %s, 'VERSEMENT_CAISSE', %s, %s, %s, %s, %s)
                """,
                (
                    wallet["Wallet_ID"],
                    int(client_id),
                    deposit,
                    bal_before,
                    bal_after,
                    payment_id,
                    int(cashier_user_id),
                    1 if affects_caisse else 0,
                    int(cash_session_id) if (cash_session_id and affects_caisse) else None,
                    tx_notes,
                ),
            )
            tx_id = cursor.lastrowid

            # 4. Update Client Wallet Balance
            cursor.execute(
                """
                UPDATE Client_Wallets
                SET Current_Balance = %s,
                    Real_Deposit_Balance = %s,
                    Total_Lifetime_Credited = COALESCE(Total_Lifetime_Credited, 0.00) + %s,
                    Last_Transaction_At = CURRENT_TIMESTAMP
                WHERE Wallet_ID = %s
                """,
                (bal_after, real_after, deposit, wallet["Wallet_ID"]),
            )

            conn.commit()
            return {
                "success": True,
                "transaction_id": tx_id,
                "payment_id": payment_id,
                "deposited_amount": float(deposit),
                "new_wallet_balance": float(bal_after),
                "affects_physical_caisse": True,
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error recording real Versement: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def _debit_client_wallet_locked(
        self,
        cursor,
        client_id: int,
        debit_amount: Decimal,
        invoice_id: int,
        user_id: int,
        notes: str = "Règlement achat via Portefeuille Client",
        wallet_source: str = "AUTO",
    ) -> Decimal:
        """Debits the client's wallet atomically inside an active transaction.

        wallet_source:
        - "REAL": debit strictly from Real_Deposit_Balance (Versement Réel).
        - "VIRTUAL": debit strictly from Virtual_Credit_Balance (Versement Virtuel).
        - "AUTO": consume Virtual_Credit_Balance first, then Real_Deposit_Balance.
        """
        debit_dec = Decimal(str(debit_amount)).quantize(Decimal("0.01"))
        if debit_dec <= Decimal("0.00"):
            return Decimal("0.00")

        wallet = self._get_or_create_wallet_locked(cursor, client_id)
        bal_before = wallet["Current_Balance"]
        real_bal = wallet["Real_Deposit_Balance"]
        virt_bal = wallet["Virtual_Credit_Balance"]
        src_norm = str(wallet_source or "AUTO").upper()

        if src_norm == "REAL":
            if real_bal < debit_dec:
                raise ValueError(
                    f"Solde Versement Réel insuffisant. Disponible : {real_bal}, Demandé : {debit_dec}"
                )
            real_deduct = debit_dec
            virt_deduct = Decimal("0.00")
        elif src_norm == "VIRTUAL":
            if virt_bal < debit_dec:
                raise ValueError(
                    f"Solde Versement Virtuel insuffisant. Disponible : {virt_bal}, Demandé : {debit_dec}"
                )
            virt_deduct = debit_dec
            real_deduct = Decimal("0.00")
        else:
            if bal_before < debit_dec:
                raise ValueError(
                    f"Insufficient client wallet balance. Available: {bal_before}, Requested: {debit_dec}"
                )
            # Consume virtual credit first, then real deposit balance
            virt_deduct = min(virt_bal, debit_dec)
            real_deduct = (debit_dec - virt_deduct).quantize(Decimal("0.01"))

        bal_after = (bal_before - debit_dec).quantize(Decimal("0.01"))
        virt_after = max(Decimal("0.00"), (virt_bal - virt_deduct).quantize(Decimal("0.01")))
        real_after = max(Decimal("0.00"), (real_bal - real_deduct).quantize(Decimal("0.01")))

        cursor.execute(
            """
            INSERT INTO Client_Wallet_Transactions (
                Wallet_ID, Client_ID, Transaction_Type, Amount,
                Balance_Before, Balance_After, Source_Document_Type,
                Source_Document_ID, Authorized_By_User_ID,
                Affects_Physical_Caisse, Transaction_Notes
            ) VALUES (%s, %s, 'SALES_PURCHASE_DEBIT', %s, %s, %s, 'SALES_INVOICE', %s, %s, FALSE, %s)
            """,
            (
                wallet["Wallet_ID"],
                int(client_id),
                debit_dec,
                bal_before,
                bal_after,
                int(invoice_id),
                int(user_id),
                notes,
            ),
        )
        cursor.execute(
            """
            UPDATE Client_Wallets
            SET Current_Balance = %s,
                Virtual_Credit_Balance = %s,
                Real_Deposit_Balance = %s,
                Total_Lifetime_Debited = COALESCE(Total_Lifetime_Debited, 0.00) + %s,
                Last_Transaction_At = CURRENT_TIMESTAMP
            WHERE Wallet_ID = %s
            """,
            (bal_after, virt_after, real_after, debit_dec, wallet["Wallet_ID"]),
        )
        return bal_after

