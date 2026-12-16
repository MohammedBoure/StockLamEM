# database/treasury_manager/_movements.py

from datetime import date, datetime
from decimal import Decimal
import logging
from typing import Any, Dict, List, Optional, Tuple

from ..document_code_generator import next_sequential_code
from ._common import (
    CANONICAL_PAYMENT_METHODS,
    DEFAULT_TREASURY_ACCOUNTS,
    ENTRY_CATEGORIES,
    EXIT_CATEGORIES,
    MANAGED_MULTI_ACCOUNT_TYPES,
    _to_decimal,
    _to_iso_datetime,
    logger,
    normalize_treasury_method,
)


class TreasuryMovementsMixin:
    """Enregistrement des mouvements manuels, transferts internes et annulations."""

    @staticmethod
    def _sync_open_caisse_expected_cash(cursor: Any, delta: Decimal) -> None:
        """Keeps active Open POS_Cash_Sessions.Expected_Cash synchronized with Cash/Caisse movements."""
        if not delta or delta == Decimal("0.00"):
            return
        try:
            cursor.execute(
                """
                UPDATE POS_Cash_Sessions
                SET Expected_Cash = GREATEST(0.00, COALESCE(Expected_Cash, 0.00) + %s)
                WHERE Status = 'Open'
                ORDER BY Opened_At DESC, Cash_Session_ID DESC
                LIMIT 1
                """,
                (delta,),
            )
        except Exception as err:
            logger.debug(f"POS_Cash_Sessions sync skipped: {err}")

    def record_movement(
        self,
        direction: str,
        payment_method: str,
        amount: Any,
        reason: str,
        category: str = "",
        reference: str = "",
        counterparty: str = "",
        notes: str = "",
        operation_type: Optional[str] = None,
        movement_date: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Records a manual cash/bank/mobile inflow (Entrée) or outflow (Sortie)."""
        dir_norm = str(direction or "").strip().upper()
        if dir_norm not in ("IN", "OUT"):
            raise ValueError("Le sens du mouvement doit être 'IN' (Entrée) ou 'OUT' (Sortie).")

        amt = _to_decimal(amount)
        if amt <= Decimal("0.00"):
            raise ValueError("Le montant doit être strictement supérieur à 0,00 DA.")

        reason_clean = str(reason or "").strip()
        if not reason_clean:
            raise ValueError("Le motif / libellé de l'opération est obligatoire.")

        acct_code, method_norm = self.resolve_payment_account(payment_method)
        op_type = (operation_type or ("MANUAL_IN" if dir_norm == "IN" else "MANUAL_OUT")).strip().upper()
        cat_clean = str(category or "").strip()[:100]
        ref_clean = str(reference or "").strip()[:120]
        cp_clean = str(counterparty or "").strip()[:150]
        notes_clean = str(notes or "").strip()

        if movement_date:
            dt_str = _to_iso_datetime(movement_date)
        else:
            dt_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        prefix = "TR-IN" if dir_norm == "IN" else "TR-OUT"

        conn = self._get_connection()
        if conn is None:
            raise RuntimeError("Connexion base de données indisponible.")
        cursor = conn.cursor(dictionary=True)
        try:
            if hasattr(conn, "start_transaction") and not getattr(conn, "in_transaction", False):
                conn.start_transaction()
            code, _, _ = next_sequential_code(
                cursor,
                "Treasury_Movements",
                "Movement_Code",
                prefix,
            )
            cursor.execute(
                """
                INSERT INTO Treasury_Movements (
                    Movement_Code, Direction, Operation_Type, Payment_Method,
                    Amount, Category, Reason, Reference, Counterparty,
                    Notes, Movement_Date, Created_By
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    code,
                    dir_norm,
                    op_type,
                    acct_code,
                    amt,
                    cat_clean or None,
                    reason_clean[:255],
                    ref_clean or None,
                    cp_clean or None,
                    notes_clean or None,
                    dt_str,
                    int(user_id) if user_id else None,
                ),
            )
            mov_id = cursor.lastrowid
            if method_norm == "Cash":
                delta = amt if dir_norm == "IN" else -amt
                self._sync_open_caisse_expected_cash(cursor, delta)
            if hasattr(conn, "commit"):
                conn.commit()
            return {
                "success": True,
                "movement_id": mov_id,
                "movement_code": code,
                "direction": dir_norm,
                "payment_method": method_norm,
                "payment_account": acct_code,
                "amount": float(amt),
            }
        except Exception as exc:
            if hasattr(conn, "rollback"):
                conn.rollback()
            logger.error(f"Error recording treasury movement: {exc}")
            raise
        finally:
            cursor.close()
            self._close_conn(conn)


    def record_transfer(
        self,
        from_method: str,
        to_method: str,
        amount: Any,
        reason: str = "Transfert interne de trésorerie",
        reference: str = "",
        notes: str = "",
        movement_date: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Atomically transfers funds from one account/terminal to another."""
        accounts_list = self.list_accounts(active_only=False)
        accounts_map = {a["Account_Code"]: a for a in accounts_list}
        src, _ = self.resolve_payment_account(from_method, accounts_map)
        dst, _ = self.resolve_payment_account(to_method, accounts_map)
        if src == dst:
            raise ValueError("Le compte source et le compte destination doivent être différents.")

        src_label = accounts_map.get(src, {}).get("Account_Name") or src
        dst_label = accounts_map.get(dst, {}).get("Account_Name") or dst

        amt = _to_decimal(amount)
        if amt <= Decimal("0.00"):
            raise ValueError("Le montant du transfert doit être strictement supérieur à 0,00 DA.")

        reason_clean = str(reason or "").strip() or f"Transfert {src_label} -> {dst_label}"
        ref_clean = str(reference or "").strip()[:120]
        notes_clean = str(notes or "").strip()
        dt_str = _to_iso_datetime(movement_date) if movement_date else datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        conn = self._get_connection()
        if conn is None:
            raise RuntimeError("Connexion base de données indisponible.")
        cursor = conn.cursor(dictionary=True)
        try:
            if hasattr(conn, "start_transaction") and not getattr(conn, "in_transaction", False):
                conn.start_transaction()

            group_id, _, _ = next_sequential_code(
                cursor,
                "Treasury_Movements",
                "Transfer_Group_ID",
                "TRF",
            )
            code_out = f"{group_id}-OUT"
            code_in = f"{group_id}-IN"
            uid = int(user_id) if user_id else None

            cursor.execute(
                """
                INSERT INTO Treasury_Movements (
                    Movement_Code, Direction, Operation_Type, Payment_Method,
                    Amount, Category, Reason, Reference, Counterparty,
                    Transfer_Group_ID, Notes, Movement_Date, Created_By
                ) VALUES (%s, 'OUT', 'TRANSFER_OUT', %s, %s, 'Transfert Interne', %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    code_out,
                    src,
                    amt,
                    f"{reason_clean} ({src_label} → {dst_label})"[:255],
                    ref_clean or group_id,
                    f"Vers {dst_label}",
                    group_id,
                    notes_clean or None,
                    dt_str,
                    uid,
                ),
            )
            out_id = cursor.lastrowid

            cursor.execute(
                """
                INSERT INTO Treasury_Movements (
                    Movement_Code, Direction, Operation_Type, Payment_Method,
                    Amount, Category, Reason, Reference, Counterparty,
                    Transfer_Group_ID, Notes, Movement_Date, Created_By
                ) VALUES (%s, 'IN', 'TRANSFER_IN', %s, %s, 'Transfert Interne', %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    code_in,
                    dst,
                    amt,
                    f"{reason_clean} ({src_label} → {dst_label})"[:255],
                    ref_clean or group_id,
                    f"Depuis {src_label}",
                    group_id,
                    notes_clean or None,
                    dt_str,
                    uid,
                ),
            )
            in_id = cursor.lastrowid

            src_norm = normalize_treasury_method(src)
            dst_norm = normalize_treasury_method(dst)
            if src_norm == "Cash":
                self._sync_open_caisse_expected_cash(cursor, -amt)
            if dst_norm == "Cash":
                self._sync_open_caisse_expected_cash(cursor, amt)

            if hasattr(conn, "commit"):
                conn.commit()
            return {
                "success": True,
                "transfer_group_id": group_id,
                "out_movement_id": out_id,
                "in_movement_id": in_id,
                "from_method": src,
                "to_method": dst,
                "amount": float(amt),
            }
        except Exception as exc:
            if hasattr(conn, "rollback"):
                conn.rollback()
            logger.error(f"Error recording treasury transfer: {exc}")
            raise
        finally:
            cursor.close()
            self._close_conn(conn)


    def cancel_manual_movement(self, movement_id: int, user_id: Optional[int] = None) -> Dict[str, Any]:
        """Voids a manual treasury movement (and its linked transfer pair if applicable)."""
        conn = self._get_connection()
        if conn is None:
            raise RuntimeError("Connexion base de données indisponible.")
        cursor = conn.cursor(dictionary=True)
        try:
            if hasattr(conn, "start_transaction") and not getattr(conn, "in_transaction", False):
                conn.start_transaction()

            cursor.execute(
                """
                SELECT Movement_ID, Movement_Code, Transfer_Group_ID, Is_Cancelled,
                       Direction, Payment_Method, Amount
                FROM Treasury_Movements
                WHERE Movement_ID = %s
                FOR UPDATE
                """,
                (int(movement_id),),
            )
            row = cursor.fetchone()
            if not row:
                raise ValueError("Mouvement introuvable.")
            if row.get("Is_Cancelled"):
                raise ValueError("Ce mouvement est déjà annulé.")

            uid = int(user_id) if user_id else None
            grp = row.get("Transfer_Group_ID")
            affected_rows: List[Dict[str, Any]] = [row]
            if grp:
                cursor.execute(
                    """
                    SELECT Movement_ID, Direction, Payment_Method, Amount
                    FROM Treasury_Movements
                    WHERE Transfer_Group_ID = %s AND Is_Cancelled = 0
                    FOR UPDATE
                    """,
                    (grp,),
                )
                affected_rows = cursor.fetchall() or [row]
                cursor.execute(
                    """
                    UPDATE Treasury_Movements
                    SET Is_Cancelled = 1, Cancelled_By = %s, Cancelled_At = NOW()
                    WHERE Transfer_Group_ID = %s AND Is_Cancelled = 0
                    """,
                    (uid, grp),
                )
            else:
                cursor.execute(
                    """
                    UPDATE Treasury_Movements
                    SET Is_Cancelled = 1, Cancelled_By = %s, Cancelled_At = NOW()
                    WHERE Movement_ID = %s
                    """,
                    (uid, int(movement_id)),
                )

            cash_reversal = Decimal("0.00")
            for arow in affected_rows:
                if normalize_treasury_method(arow.get("Payment_Method")) == "Cash":
                    a_amt = _to_decimal(arow.get("Amount"))
                    a_dir = str(arow.get("Direction") or "IN").upper()
                    cash_reversal += (-a_amt if a_dir == "IN" else a_amt)
            if cash_reversal != Decimal("0.00"):
                self._sync_open_caisse_expected_cash(cursor, cash_reversal)

            if hasattr(conn, "commit"):
                conn.commit()
            return {
                "success": True,
                "movement_id": int(movement_id),
                "movement_code": row.get("Movement_Code"),
                "transfer_group_id": grp,
            }
        except Exception as exc:
            if hasattr(conn, "rollback"):
                conn.rollback()
            logger.error(f"Error cancelling treasury movement #{movement_id}: {exc}")
            raise
        finally:
            cursor.close()
            self._close_conn(conn)


