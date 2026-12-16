# database/treasury_manager/_common.py

from datetime import date, datetime
from decimal import Decimal
import logging
from typing import Any, Dict, List, Optional, Tuple

from ..document_code_generator import next_sequential_code

logger = logging.getLogger("StockLam.Backend.Treasury")

CANONICAL_PAYMENT_METHODS: Tuple[str, ...] = ("Cash", "BaridiMob", "TPE", "CCP")
MANAGED_MULTI_ACCOUNT_TYPES: Tuple[str, ...] = ("CCP", "TPE")

DEFAULT_TREASURY_ACCOUNTS: Tuple[Dict[str, Any], ...] = (
    {"Account_Code": "Cash", "Account_Type": "Cash", "Account_Name": "Cash", "Account_Number": "", "Is_Default": 1, "Is_Active": 1, "Sort_Order": 1},
    {"Account_Code": "BaridiMob", "Account_Type": "BaridiMob", "Account_Name": "BaridiMob", "Account_Number": "", "Is_Default": 1, "Is_Active": 1, "Sort_Order": 2},
    {"Account_Code": "TPE", "Account_Type": "TPE", "Account_Name": "TPE", "Account_Number": "", "Is_Default": 1, "Is_Active": 1, "Sort_Order": 3},
    {"Account_Code": "CCP", "Account_Type": "CCP", "Account_Name": "CCP", "Account_Number": "", "Is_Default": 1, "Is_Active": 1, "Sort_Order": 4},
)

_METHOD_ALIASES: Dict[str, str] = {
    "cash": "Cash",
    "caisse": "Cash",
    "espece": "Cash",
    "espèce": "Cash",
    "especes": "Cash",
    "espèces": "Cash",
    "versement": "Cash",
    "نقدا": "Cash",
    "نقداً": "Cash",
    "صندوق": "Cash",
    "baridimob": "BaridiMob",
    "baridi_mob": "BaridiMob",
    "tpe": "TPE",
    "card": "TPE",
    "carte": "TPE",
    "cib": "TPE",
    "ccp": "CCP",
    "transfer": "CCP",
    "virement": "CCP",
    "cheque": "CCP",
    "chèque": "CCP",
}

ENTRY_CATEGORIES: Tuple[str, ...] = (
    "Fond de caisse (Ouverture)",
    "Apport exploitant / Associé",
    "Encaissement divers",
    "Remboursement reçu",
    "Régularisation (+)",
)

EXIT_CATEGORIES: Tuple[str, ...] = (
    "Dépense / Charges",
    "Retrait / Versement Banque",
    "Paiement Fournisseur",
    "Salaire / Avance employé",
    "Transport / Livraison",
    "Remboursement Client",
    "Régularisation (-)",
)


def normalize_treasury_method(method: Optional[str]) -> str:
    """Maps any payment method or sub-account code/label to one of Cash, BaridiMob, TPE, CCP."""
    raw = str(method or "").strip()
    if not raw:
        return "Cash"
    low = raw.lower()
    if low in _METHOD_ALIASES:
        return _METHOD_ALIASES[low]
    if low.startswith("ccp"):
        return "CCP"
    if low.startswith("tpe"):
        return "TPE"
    if low.startswith("baridimob") or low.startswith("baridi_mob"):
        return "BaridiMob"
    return "Cash"


def _to_decimal(value: Any) -> Decimal:
    try:
        return Decimal(str(value or "0.00")).quantize(Decimal("0.01"))
    except Exception:
        return Decimal("0.00")


def _to_iso_datetime(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d 00:00:00")
    s = str(value).strip()
    if len(s) == 10:
        return f"{s} 00:00:00"
    return s[:19].replace("T", " ")



class TreasuryBaseMixin:
    """Connexion base de données et migration idempotente du schéma Trésorerie."""

    def _get_connection(self):
        if self.db is None:
            return None
        if hasattr(self.db, "get_raw_connection"):
            conn = self.db.get_raw_connection()
            if conn is not None:
                return conn
        if hasattr(self.db, "get_connection"):
            return self.db.get_connection()
        if hasattr(self.db, "cursor"):
            return self.db
        return None


    def _close_conn(self, conn) -> None:
        if conn is not None and hasattr(self.db, "get_raw_connection") and hasattr(conn, "close"):
            try:
                conn.close()
            except Exception:
                pass


    def _ensure_schema(self) -> None:
        if type(self)._schema_checked or self.db is None:
            return
        conn = None
        cursor = None
        try:
            conn = self._get_connection()
            if conn is None or not hasattr(conn, "cursor"):
                return
            cursor = conn.cursor(dictionary=True)
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS Treasury_Movements (
                    Movement_ID BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                    Movement_Code VARCHAR(64) NOT NULL UNIQUE,
                    Direction ENUM('IN', 'OUT') NOT NULL,
                    Operation_Type VARCHAR(32) NOT NULL DEFAULT 'MANUAL_IN',
                    Payment_Method VARCHAR(64) NOT NULL DEFAULT 'Cash',
                    Amount DECIMAL(15, 2) NOT NULL,
                    Category VARCHAR(100) NULL,
                    Reason VARCHAR(255) NOT NULL,
                    Reference VARCHAR(120) NULL,
                    Counterparty VARCHAR(150) NULL,
                    Transfer_Group_ID VARCHAR(64) NULL,
                    Notes TEXT NULL,
                    Movement_Date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    Created_By INT UNSIGNED NULL,
                    Is_Cancelled BOOLEAN NOT NULL DEFAULT FALSE,
                    Cancelled_By INT UNSIGNED NULL,
                    Cancelled_At DATETIME NULL,
                    Created_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_tm_date (Movement_Date),
                    INDEX idx_tm_method (Payment_Method),
                    INDEX idx_tm_dir (Direction),
                    INDEX idx_tm_transfer (Transfer_Group_ID)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )

            # Multi-account registry for separate CCP & TPE tracking
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS Treasury_Accounts (
                    Account_ID INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                    Account_Code VARCHAR(64) NOT NULL UNIQUE,
                    Account_Type ENUM('Cash', 'BaridiMob', 'TPE', 'CCP') NOT NULL,
                    Account_Name VARCHAR(64) NOT NULL,
                    Account_Number VARCHAR(64) NULL,
                    Is_Default BOOLEAN NOT NULL DEFAULT FALSE,
                    Is_Active BOOLEAN NOT NULL DEFAULT TRUE,
                    Sort_Order INT NOT NULL DEFAULT 100,
                    Created_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_ta_type (Account_Type),
                    INDEX idx_ta_active (Is_Active)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            for acc in DEFAULT_TREASURY_ACCOUNTS:
                cursor.execute(
                    """
                    INSERT IGNORE INTO Treasury_Accounts
                        (Account_Code, Account_Type, Account_Name, Account_Number, Is_Default, Is_Active, Sort_Order)
                    VALUES (%s, %s, %s, NULL, %s, 1, %s)
                    """,
                    (
                        acc["Account_Code"],
                        acc["Account_Type"],
                        acc["Account_Name"],
                        acc["Is_Default"],
                        acc["Sort_Order"],
                    ),
                )

            # Ensure Sales_Invoices.Payment_Method, Client_Payments.Payment_Method,
            # and Decharges.Payment_Method can store sub-account codes up to 64 chars.
            for tbl in ("Sales_Invoices", "Client_Payments", "Decharges"):
                try:
                    cursor.execute(f"SHOW COLUMNS FROM {tbl} LIKE 'Payment_Method'")
                    col = cursor.fetchone()
                    if isinstance(col, dict):
                        ctype = str(col.get("Type") or "").lower()
                        if (ctype.startswith("enum(") and "baridimob" not in ctype) or ctype in ("varchar(32)", "varchar(20)"):
                            cursor.execute(
                                f"ALTER TABLE {tbl} MODIFY COLUMN Payment_Method VARCHAR(64) NOT NULL DEFAULT 'Cash'"
                            )
                except Exception as col_err:
                    logger.debug(f"Payment_Method column check skipped on {tbl}: {col_err}")

            if hasattr(conn, "commit"):
                conn.commit()
            type(self)._schema_checked = True
        except Exception as exc:
            logger.debug(f"Treasury schema check skipped: {exc}")
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            self._close_conn(conn)


