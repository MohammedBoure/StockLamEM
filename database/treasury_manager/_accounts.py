# database/treasury_manager/_accounts.py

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


class TreasuryAccountsMixin:
    """Gestion des comptes de trésorerie (Cash, BaridiMob, TPE, CCP multi-comptes)."""

    def _fetch_accounts_with_cursor(
        self,
        cursor,
        account_type: Optional[str] = None,
        active_only: bool = True,
    ) -> List[Dict[str, Any]]:
        rows = self._safe_fetch_all(
            cursor,
            """
            SELECT Account_ID, Account_Code, Account_Type, Account_Name,
                   COALESCE(Account_Number, '') AS Account_Number,
                   Is_Default, Is_Active, Sort_Order
            FROM Treasury_Accounts
            ORDER BY Sort_Order ASC, Account_ID ASC
            """,
        )
        by_code: Dict[str, Dict[str, Any]] = {}
        ordered: List[Dict[str, Any]] = []
        for acc in DEFAULT_TREASURY_ACCOUNTS:
            copy_acc = dict(acc)
            copy_acc.setdefault("Account_ID", copy_acc["Sort_Order"])
            by_code[copy_acc["Account_Code"]] = copy_acc
            ordered.append(copy_acc)

        if rows:
            ordered = []
            by_code = {}
            for r in rows:
                code = str(r.get("Account_Code") or "").strip()
                if not code:
                    continue
                item = {
                    "Account_ID": r.get("Account_ID"),
                    "Account_Code": code,
                    "Account_Type": normalize_treasury_method(r.get("Account_Type") or code),
                    "Account_Name": str(r.get("Account_Name") or code).strip(),
                    "Account_Number": str(r.get("Account_Number") or "").strip(),
                    "Is_Default": int(r.get("Is_Default") or 0),
                    "Is_Active": int(r.get("Is_Active") if r.get("Is_Active") is not None else 1),
                    "Sort_Order": int(r.get("Sort_Order") or 100),
                }
                by_code[code] = item
                ordered.append(item)
            # Ensure built-in defaults are always present even on partial DBs
            for acc in DEFAULT_TREASURY_ACCOUNTS:
                if acc["Account_Code"] not in by_code:
                    copy_acc = dict(acc)
                    copy_acc.setdefault("Account_ID", copy_acc["Sort_Order"])
                    ordered.append(copy_acc)
            ordered.sort(key=lambda a: (int(a.get("Sort_Order") or 100), int(a.get("Account_ID") or 0)))

        t_filter = normalize_treasury_method(account_type) if account_type else None
        out: List[Dict[str, Any]] = []
        for item in ordered:
            if active_only and not int(item.get("Is_Active") if item.get("Is_Active") is not None else 1):
                continue
            if t_filter and item.get("Account_Type") != t_filter:
                continue
            out.append(item)
        return out


    def list_accounts(
        self,
        account_type: Optional[str] = None,
        active_only: bool = True,
    ) -> List[Dict[str, Any]]:
        """Returns configured Treasury accounts (Cash, BaridiMob, and all CCP / TPE accounts)."""
        conn = self._get_connection()
        if conn is None or not hasattr(conn, "cursor"):
            res = [dict(a, Account_ID=a["Sort_Order"]) for a in DEFAULT_TREASURY_ACCOUNTS]
            if account_type:
                res = [a for a in res if a["Account_Type"] == normalize_treasury_method(account_type)]
            return res
        cursor = conn.cursor(dictionary=True)
        try:
            return self._fetch_accounts_with_cursor(cursor, account_type=account_type, active_only=active_only)
        finally:
            cursor.close()
            self._close_conn(conn)


    def resolve_payment_account(
        self,
        raw_value: Optional[str],
        accounts_map: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> Tuple[str, str]:
        """
        Resolves any payment method or sub-account identifier to (account_code, canonical_type).
        Preserves exact account codes (e.g. 'CCP_2', 'TPE_2') for individual tracking while mapping
        canonical category cleanly to Cash / BaridiMob / TPE / CCP.
        """
        raw = str(raw_value or "").strip()
        if not raw:
            return "Cash", "Cash"

        if accounts_map is None:
            accounts_list = self.list_accounts(active_only=False)
            accounts_map = {a["Account_Code"]: a for a in accounts_list}

        if raw in accounts_map:
            acc = accounts_map[raw]
            return acc["Account_Code"], str(acc["Account_Type"])

        low = raw.lower()
        for code, acc in accounts_map.items():
            if code.lower() == low or str(acc.get("Account_Name") or "").strip().lower() == low:
                return acc["Account_Code"], str(acc["Account_Type"])

        if low.startswith("ccp_") or low.startswith("tpe_") or (" " in raw and normalize_treasury_method(raw) in ("CCP", "TPE")):
            canon = normalize_treasury_method(raw)
            return raw[:64], canon

        canon = normalize_treasury_method(raw)
        return canon, canon


    def normalize_account_code(self, raw_value: Optional[str]) -> str:
        """Returns exact persisted account code (e.g. 'CCP_2', 'TPE_2', 'CCP', 'TPE', 'BaridiMob', 'Cash')."""
        acct_code, _ = self.resolve_payment_account(raw_value)
        return acct_code


    def create_account(
        self,
        account_type: str,
        account_name: str,
        account_number: str = "",
    ) -> Dict[str, Any]:
        """Creates an additional CCP account or TPE terminal for separate tracking."""
        atype = normalize_treasury_method(account_type)
        if atype not in MANAGED_MULTI_ACCOUNT_TYPES:
            raise ValueError("Seuls les comptes CCP et terminaux TPE peuvent être ajoutés en multiple.")
        name_clean = str(account_name or "").strip()[:64]
        if not name_clean:
            raise ValueError("Le nom du compte / terminal est obligatoire.")
        num_clean = str(account_number or "").strip()[:64] or None

        conn = self._get_connection()
        if conn is None:
            raise RuntimeError("Connexion base de données indisponible.")
        cursor = conn.cursor(dictionary=True)
        try:
            existing = self._fetch_accounts_with_cursor(cursor, active_only=False)
            existing_codes = {a["Account_Code"].lower(): a for a in existing}
            for a in existing:
                if a["Account_Type"] == atype and a["Account_Name"].strip().lower() == name_clean.lower():
                    raise ValueError(f"Un compte {atype} nommé '{name_clean}' existe déjà.")

            seq = 2
            while f"{atype}_{seq}".lower() in existing_codes:
                seq += 1
            acct_code = f"{atype}_{seq}"
            sort_order = (100 if atype == "TPE" else 200) + seq

            cursor.execute(
                """
                INSERT INTO Treasury_Accounts
                    (Account_Code, Account_Type, Account_Name, Account_Number, Is_Default, Is_Active, Sort_Order)
                VALUES (%s, %s, %s, %s, 0, 1, %s)
                """,
                (acct_code, atype, name_clean, num_clean, sort_order),
            )
            acc_id = cursor.lastrowid
            if hasattr(conn, "commit"):
                conn.commit()
            return {
                "success": True,
                "Account_ID": acc_id,
                "Account_Code": acct_code,
                "Account_Type": atype,
                "Account_Name": name_clean,
                "Account_Number": num_clean or "",
                "Is_Default": 0,
                "Is_Active": 1,
            }
        except Exception as exc:
            if hasattr(conn, "rollback"):
                conn.rollback()
            raise exc
        finally:
            cursor.close()
            self._close_conn(conn)


    def update_account(
        self,
        account_id: int,
        account_name: str,
        account_number: str = "",
        is_active: Optional[bool] = None,
    ) -> bool:
        """Renames or updates number/active status for an account/terminal."""
        name_clean = str(account_name or "").strip()[:64]
        if not name_clean:
            raise ValueError("Le nom du compte / terminal est obligatoire.")
        num_clean = str(account_number or "").strip()[:64] or None

        conn = self._get_connection()
        if conn is None:
            return False
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(
                "SELECT Account_ID, Account_Code, Account_Type, Is_Default FROM Treasury_Accounts WHERE Account_ID = %s",
                (int(account_id),),
            )
            row = cursor.fetchone()
            if not row:
                raise ValueError("Compte introuvable.")

            active_val = 1 if (row.get("Is_Default") or is_active is None) else (1 if is_active else 0)
            cursor.execute(
                """
                UPDATE Treasury_Accounts
                SET Account_Name = %s, Account_Number = %s, Is_Active = %s
                WHERE Account_ID = %s
                """,
                (name_clean, num_clean, active_val, int(account_id)),
            )
            if hasattr(conn, "commit"):
                conn.commit()
            return True
        except Exception as exc:
            if hasattr(conn, "rollback"):
                conn.rollback()
            raise exc
        finally:
            cursor.close()
            self._close_conn(conn)


    def delete_or_deactivate_account(self, account_id: int) -> Dict[str, Any]:
        """Deletes a non-default account if unused, otherwise archives it (Is_Active = 0)."""
        conn = self._get_connection()
        if conn is None:
            return {"deleted": False, "deactivated": False}
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(
                "SELECT Account_ID, Account_Code, Is_Default FROM Treasury_Accounts WHERE Account_ID = %s",
                (int(account_id),),
            )
            row = cursor.fetchone()
            if not row:
                raise ValueError("Compte introuvable.")
            if row.get("Is_Default"):
                raise ValueError("Les comptes principaux par défaut ne peuvent pas être supprimés.")

            code = str(row["Account_Code"])
            used = 0
            for tbl in ("Treasury_Movements", "Sales_Invoices", "Client_Payments", "Decharges"):
                cnt_rows = self._safe_fetch_all(
                    cursor, f"SELECT COUNT(*) AS cnt FROM {tbl} WHERE Payment_Method = %s", (code,)
                )
                if cnt_rows and int(cnt_rows[0].get("cnt") or 0) > 0:
                    used += int(cnt_rows[0]["cnt"])
                    break

            if used > 0:
                cursor.execute("UPDATE Treasury_Accounts SET Is_Active = 0 WHERE Account_ID = %s", (int(account_id),))
                res = {"deleted": False, "deactivated": True, "Account_Code": code}
            else:
                cursor.execute("DELETE FROM Treasury_Accounts WHERE Account_ID = %s", (int(account_id),))
                res = {"deleted": True, "deactivated": False, "Account_Code": code}

            if hasattr(conn, "commit"):
                conn.commit()
            return res
        except Exception as exc:
            if hasattr(conn, "rollback"):
                conn.rollback()
            raise exc
        finally:
            cursor.close()
            self._close_conn(conn)


