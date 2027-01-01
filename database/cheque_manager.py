# -*- coding: utf-8 -*-
"""
database/cheque_manager.py
==========================
Clean lifecycle manager for Client Cheques (متابعة الشيكات / Suivi des Chèques):
  EN_ATTENTE  -->  ENCAISSE_CASH   (adds to Client_Wallets + POS_Cash_Sessions.Expected_Cash)
              -->  ENCAISSE_BANQUE (adds to Client_Wallets only; does NOT touch physical cash drawer)
              -->  REJETE          (leaves cash & wallet untouched; keeps rejection audit note)
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

logger = logging.getLogger("StockLam.Cheques")


def ensure_cheques_table(db: Any) -> None:
    """Create `Client_Cheques` table if missing."""
    if not db:
        return
    with db.get_db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS Client_Cheques (
                    Cheque_ID INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
                    Client_ID INT NOT NULL,
                    Cheque_Number VARCHAR(64) NOT NULL,
                    Bank_Name VARCHAR(120) NOT NULL DEFAULT '',
                    Amount DECIMAL(15,2) NOT NULL,
                    Due_Date DATE NOT NULL,
                    Status ENUM('EN_ATTENTE', 'ENCAISSE_CASH', 'ENCAISSE_BANQUE', 'REJETE') NOT NULL DEFAULT 'EN_ATTENTE',
                    Encashed_At DATETIME NULL,
                    Encashed_By_User_ID INT NULL,
                    Cash_Session_ID INT NULL,
                    Wallet_Tx_ID INT NULL,
                    Notes VARCHAR(255) NULL,
                    Created_At DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    Updated_At DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    KEY idx_cheque_status (Status),
                    KEY idx_cheque_client (Client_ID),
                    KEY idx_cheque_number (Cheque_Number)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                """
            )
            conn.commit()
        finally:
            cur.close()


class ChequeManager:
    def __init__(self, db: Any, bonds: Any = None):
        self.db = db
        self.bonds = bonds

    def register_cheque(
        self,
        client_id: int,
        cheque_number: str,
        bank_name: str,
        amount: Any,
        due_date: Optional[str] = None,
        notes: str = "",
    ) -> Dict[str, Any]:
        """Register a received cheque as EN_ATTENTE (does NOT affect cash drawer or wallet yet)."""
        ensure_cheques_table(self.db)
        num = str(cheque_number or "").strip()
        if not num:
            raise ValueError("رقم الشيك مطلوب / Numéro de chèque requis.")
        amt = Decimal(str(amount or "0")).quantize(Decimal("0.01"))
        if amt <= Decimal("0.00"):
            raise ValueError("مبلغ الشيك يجب أن يكون أكبر من 0.")
        dd = str(due_date or "").strip() or date.today().isoformat()
        bank = str(bank_name or "").strip()
        note = str(notes or "").strip()[:255]

        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute("SELECT Client_ID FROM Clients WHERE Client_ID = %s", (int(client_id),))
                if not cur.fetchone():
                    raise ValueError(f"الزبون #{client_id} غير موجود.")
                cur.execute(
                    """
                    INSERT INTO Client_Cheques (Client_ID, Cheque_Number, Bank_Name, Amount, Due_Date, Status, Notes)
                    VALUES (%s, %s, %s, %s, %s, 'EN_ATTENTE', %s)
                    """,
                    (int(client_id), num, bank, amt, dd, note),
                )
                cid = int(cur.lastrowid)
                conn.commit()
                return {
                    "success": True,
                    "cheque_id": cid,
                    "status": "EN_ATTENTE",
                    "amount": float(amt),
                }
            finally:
                cur.close()

    def encash_cheque(
        self,
        cheque_id: int,
        target: str = "CASH",
        cashier_user_id: int = 1,
        cash_session_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Convert an EN_ATTENTE cheque to CASH (adds to wallet + physical cash session)
        or BANQUE (adds to wallet only; physical cash drawer untouched).
        """
        ensure_cheques_table(self.db)
        tgt = str(target or "CASH").strip().upper()
        if tgt not in ("CASH", "BANQUE"):
            raise ValueError("Target must be 'CASH' or 'BANQUE'.")
        is_cash = tgt == "CASH"
        new_status = "ENCAISSE_CASH" if is_cash else "ENCAISSE_BANQUE"

        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute("SELECT * FROM Client_Cheques WHERE Cheque_ID = %s FOR UPDATE", (int(cheque_id),))
                ch = cur.fetchone()
                if not ch:
                    raise ValueError(f"الشيك #{cheque_id} غير موجود.")
                if str(ch.get("Status") or "").upper() != "EN_ATTENTE":
                    raise ValueError(f"لا يمكن صرف الشيك لأنه بحالة: {ch.get('Status')}")
                client_id = int(ch["Client_ID"])
                amt = Decimal(str(ch["Amount"])).quantize(Decimal("0.01"))
                ch_num = str(ch["Cheque_Number"] or "")
                ch_bank = str(ch["Bank_Name"] or "")
                note_lbl = (
                    f"صرف شيك #{ch_num} ({ch_bank}) إلى نقد (Espèces)"
                    if is_cash
                    else f"إيداع شيك #{ch_num} ({ch_bank}) في البنك"
                )
            finally:
                cur.close()

        # Credit wallet using the single source of truth (`record_real_versement`)
        w_res = None
        if self.bonds is not None and hasattr(self.bonds, "record_real_versement"):
            w_res = self.bonds.record_real_versement(
                client_id=client_id,
                amount_cash=amt,
                cashier_user_id=int(cashier_user_id or 1),
                cash_session_id=int(cash_session_id) if (is_cash and cash_session_id) else None,
                notes=note_lbl,
                payment_method="CASH" if is_cash else "BANK",
            )
        tx_id = int(w_res["transaction_id"]) if isinstance(w_res, dict) and w_res.get("transaction_id") else None

        with self.db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    """
                    UPDATE Client_Cheques
                    SET Status = %s,
                        Encashed_At = NOW(),
                        Encashed_By_User_ID = %s,
                        Cash_Session_ID = %s,
                        Wallet_Tx_ID = %s
                    WHERE Cheque_ID = %s
                    """,
                    (
                        new_status,
                        int(cashier_user_id or 1),
                        int(cash_session_id) if (is_cash and cash_session_id) else None,
                        tx_id,
                        int(cheque_id),
                    ),
                )
                conn.commit()
            finally:
                cur.close()

        return {
            "success": True,
            "cheque_id": int(cheque_id),
            "status": new_status,
            "amount": float(amt),
            "affects_physical_caisse": is_cash,
            "wallet_tx_id": tx_id,
            "new_wallet_balance": w_res.get("new_wallet_balance") if isinstance(w_res, dict) else None,
        }

    def reject_cheque(self, cheque_id: int, reason: str = "", user_id: int = 1) -> Dict[str, Any]:
        """Mark an EN_ATTENTE cheque as REJETE (no money enters wallet or cash)."""
        ensure_cheques_table(self.db)
        rsn = str(reason or "").strip() or "رفض من البنك"
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute("SELECT Status, Notes FROM Client_Cheques WHERE Cheque_ID = %s FOR UPDATE", (int(cheque_id),))
                ch = cur.fetchone()
                if not ch:
                    raise ValueError(f"الشيك #{cheque_id} غير موجود.")
                if str(ch.get("Status") or "").upper() != "EN_ATTENTE":
                    raise ValueError(f"لا يمكن رفض الشيك لأنه بحالة: {ch.get('Status')}")
                old_notes = str(ch.get("Notes") or "").strip()
                new_notes = f"{old_notes} | [REJETÉ {datetime.now().strftime('%Y-%m-%d')}]: {rsn}".strip(" |")[:255]
                cur.execute(
                    """
                    UPDATE Client_Cheques
                    SET Status = 'REJETE',
                        Encashed_At = NOW(),
                        Encashed_By_User_ID = %s,
                        Notes = %s
                    WHERE Cheque_ID = %s
                    """,
                    (int(user_id or 1), new_notes, int(cheque_id)),
                )
                conn.commit()
                return {"success": True, "cheque_id": int(cheque_id), "status": "REJETE"}
            finally:
                cur.close()

    def list_cheques(self, status: Optional[str] = None, search: str = "") -> List[Dict[str, Any]]:
        ensure_cheques_table(self.db)
        where = ["1=1"]
        params: List[Any] = []
        if status and str(status).upper() != "ALL":
            where.append("ch.Status = %s")
            params.append(str(status).upper())
        q = str(search or "").strip()
        if q:
            like = f"%{q}%"
            where.append("(ch.Cheque_Number LIKE %s OR ch.Bank_Name LIKE %s OR c.Client_Name LIKE %s)")
            params.extend([like, like, like])
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute(
                    f"""
                    SELECT ch.*, c.Client_Name, c.Phone AS Client_Phone
                    FROM Client_Cheques ch
                    LEFT JOIN Clients c ON c.Client_ID = ch.Client_ID
                    WHERE {' AND '.join(where)}
                    ORDER BY
                        CASE ch.Status WHEN 'EN_ATTENTE' THEN 0 ELSE 1 END ASC,
                        ch.Due_Date ASC,
                        ch.Cheque_ID DESC
                    """,
                    tuple(params),
                )
                return cur.fetchall() or []
            finally:
                cur.close()

    def get_summary(self) -> Dict[str, Any]:
        ensure_cheques_table(self.db)
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute(
                    """
                    SELECT Status, COUNT(*) AS cnt, COALESCE(SUM(Amount), 0.00) AS total
                    FROM Client_Cheques
                    GROUP BY Status
                    """
                )
                out = {
                    k: {"count": 0, "total": 0.0}
                    for k in ("EN_ATTENTE", "ENCAISSE_CASH", "ENCAISSE_BANQUE", "REJETE")
                }
                for r in (cur.fetchall() or []):
                    st = str(r.get("Status") or "").upper()
                    if st in out:
                        out[st] = {"count": int(r["cnt"] or 0), "total": float(r["total"] or 0.0)}
                cur.execute(
                    """
                    SELECT COUNT(*) AS due_cnt, COALESCE(SUM(Amount), 0.00) AS due_total
                    FROM Client_Cheques
                    WHERE Status = 'EN_ATTENTE' AND Due_Date <= CURDATE()
                    """
                )
                drow = cur.fetchone() or {}
                out["DUE_TODAY"] = {
                    "count": int(drow.get("due_cnt") or 0),
                    "total": float(drow.get("due_total") or 0.0),
                }
                return out
            finally:
                cur.close()


def count_due_cheques(db: Any) -> int:
    """Fast helper returning how many EN_ATTENTE cheques are due today or overdue."""
    if not db:
        return 0
    ensure_cheques_table(db)
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                "SELECT COUNT(*) AS cnt FROM Client_Cheques WHERE Status = 'EN_ATTENTE' AND Due_Date <= CURDATE()"
            )
            row = cur.fetchone() or {}
            return int(row.get("cnt") or 0)
        finally:
            cur.close()
