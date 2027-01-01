# -*- coding: utf-8 -*-
"""
database/fiscal_year_manager.py
===============================
Automatic, zero-downtime Year-End Closing (Clôture Annuelle / الإقفال السنوي الآلي).

Unlike legacy ERPs that split each year into a separate database and require a
programmer to manually copy stock/debts every December 31st, StockLam keeps all
years inside one unified database while:
  1. Automatically rotating document codes by 2-digit year (`YY`, e.g. `26` -> `27`)
     via `database/document_code_generator.py`.
  2. Automatically creating an immutable JSON archive snapshot + closing summary
     for every completed past year (`< current_year`) on app startup (idempotent).
  3. Tracking fiscal year states (`OPEN` / `CLOSED`) in `Fiscal_Years` so admins
     always have an auditable year-end snapshot without calling a programmer.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("StockLam.FiscalYear")

_ARCHIVE_DIR = Path(__file__).resolve().parent.parent / "local_settings" / "fiscal_archives"


def _json_default(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, datetime):
        return obj.isoformat(sep=" ", timespec="seconds")
    return str(obj)


def ensure_fiscal_years_table(db: Any) -> None:
    """Create `Fiscal_Years` table if it does not exist yet."""
    if not db:
        return
    with db.get_db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS Fiscal_Years (
                    Year_Int INT NOT NULL PRIMARY KEY,
                    Status ENUM('OPEN', 'CLOSED') NOT NULL DEFAULT 'OPEN',
                    Closed_At DATETIME NULL,
                    Closed_By_Name VARCHAR(120) NULL,
                    Auto_Closed TINYINT(1) NOT NULL DEFAULT 0,
                    Backup_File VARCHAR(255) NULL,
                    Summary_JSON LONGTEXT NULL,
                    Updated_At DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                """
            )
            conn.commit()
        finally:
            cur.close()


def _compute_year_snapshot(cur: Any, year_int: int) -> Dict[str, Any]:
    """Compute non-destructive year-end summary + carry-forward balances."""
    start_dt = f"{int(year_int)}-01-01 00:00:00"
    end_dt = f"{int(year_int)}-12-31 23:59:59"

    cur.execute(
        """
        SELECT COUNT(*) AS cnt,
               COALESCE(SUM(Total_Amount_TTC), 0.00) AS total_ttc,
               COALESCE(SUM(Amount_Remaining_Credit), 0.00) AS total_rem
        FROM Sales_Invoices
        WHERE Status != 'Cancelled'
          AND Invoice_Date BETWEEN %s AND %s
        """,
        (f"{int(year_int)}-01-01", f"{int(year_int)}-12-31"),
    )
    inv_row = cur.fetchone() or {}

    cur.execute(
        """
        SELECT COUNT(*) AS cnt
        FROM Sales_Orders_Theoretical
        WHERE Status != 'CANCELLED'
          AND Order_Date BETWEEN %s AND %s
        """,
        (start_dt, end_dt),
    )
    ord_row = cur.fetchone() or {}

    cur.execute(
        "SELECT COALESCE(SUM(Current_Debt), 0.00) AS total_debt, COUNT(*) AS clients_cnt "
        "FROM Clients WHERE COALESCE(Current_Debt, 0) > 0.01"
    )
    cli_row = cur.fetchone() or {}

    try:
        cur.execute(
            "SELECT Client_ID, Client_Name, Current_Debt FROM Clients "
            "WHERE COALESCE(Current_Debt, 0) > 0.01 ORDER BY Current_Debt DESC"
        )
        debt_clients = cur.fetchall() or []
    except Exception:
        debt_clients = []

    stock_qty = 0.0
    stock_val_ht = 0.0
    try:
        cur.execute(
            "SELECT COALESCE(SUM(Quantity_Current), 0) AS qty, "
            "COALESCE(SUM(Quantity_Current * COALESCE(Unit_Price_Received, 0)), 0) AS val_ht "
            "FROM Inventory_Batches WHERE COALESCE(Quantity_Current, 0) > 0"
        )
        st_row = cur.fetchone() or {}
        stock_qty = float(st_row.get("qty") or 0.0)
        stock_val_ht = float(st_row.get("val_ht") or 0.0)
    except Exception:
        pass

    return {
        "year": int(year_int),
        "generated_at": datetime.now().isoformat(sep=" ", timespec="seconds"),
        "orders_count": int(ord_row.get("cnt") or 0),
        "invoices_count": int(inv_row.get("cnt") or 0),
        "total_sales_ttc": round(float(inv_row.get("total_ttc") or 0.0), 2),
        "invoices_remaining_credit": round(float(inv_row.get("total_rem") or 0.0), 2),
        "carry_forward": {
            "clients_with_debt_count": int(cli_row.get("clients_cnt") or 0),
            "total_clients_debt": round(float(cli_row.get("total_debt") or 0.0), 2),
            "stock_initial_qty": round(stock_qty, 2),
            "stock_initial_value_ht": round(stock_val_ht, 2),
            "clients_debt_list": debt_clients,
        },
    }


def _write_archive_file(year_int: int, snapshot: Dict[str, Any]) -> str:
    """Save JSON archive snapshot under local_settings/fiscal_archives/."""
    _ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    out_path = _ARCHIVE_DIR / f"archive_{int(year_int)}.json"
    out_path.write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2, default=_json_default),
        encoding="utf-8",
    )
    return str(out_path)


def close_fiscal_year(
    db: Any,
    year_int: int,
    actor_name: str = "AUTO_SYSTEM",
    auto_closed: bool = True,
) -> Dict[str, Any]:
    """Archive and mark a fiscal year CLOSED in `Fiscal_Years` (idempotent)."""
    ensure_fiscal_years_table(db)
    y = int(year_int)
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute("SELECT Year_Int, Status, Backup_File FROM Fiscal_Years WHERE Year_Int = %s", (y,))
            existing = cur.fetchone()
            if existing and str(existing.get("Status") or "").upper() == "CLOSED":
                return {"year": y, "status": "CLOSED", "already_closed": True, "backup_file": existing.get("Backup_File")}

            snapshot = _compute_year_snapshot(cur, y)
            backup_path = _write_archive_file(y, snapshot)
            compact_summary = {
                k: v for k, v in snapshot.items() if k != "carry_forward"
            }
            compact_summary["carry_forward"] = {
                k: v for k, v in snapshot["carry_forward"].items() if k != "clients_debt_list"
            }
            cur.execute(
                """
                INSERT INTO Fiscal_Years (Year_Int, Status, Closed_At, Closed_By_Name, Auto_Closed, Backup_File, Summary_JSON)
                VALUES (%s, 'CLOSED', NOW(), %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    Status = 'CLOSED',
                    Closed_At = NOW(),
                    Closed_By_Name = VALUES(Closed_By_Name),
                    Auto_Closed = VALUES(Auto_Closed),
                    Backup_File = VALUES(Backup_File),
                    Summary_JSON = VALUES(Summary_JSON)
                """,
                (y, str(actor_name or "AUTO_SYSTEM"), 1 if auto_closed else 0, backup_path, json.dumps(compact_summary, ensure_ascii=False, default=_json_default)),
            )
            conn.commit()
            logger.info(f"Fiscal year {y} automatically closed & archived to {backup_path}")
            return {
                "year": y,
                "status": "CLOSED",
                "already_closed": False,
                "backup_file": backup_path,
                "summary": compact_summary,
            }
        finally:
            cur.close()


def ensure_auto_year_rollover(
    db: Any,
    current_year: Optional[int] = None,
    actor_name: str = "AUTO_SYSTEM",
) -> Dict[str, Any]:
    """
    Ensure all completed past years (< current_year) are archived & CLOSED,
    and ensure `current_year` exists as OPEN. Safe & fast on every startup.
    """
    if not db:
        return {"closed_years": [], "current_year": None}
    cur_y = int(current_year or datetime.now().year)
    ensure_fiscal_years_table(db)

    past_years: List[int] = []
    closed_already: set[int] = set()
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute("SELECT Year_Int, Status FROM Fiscal_Years")
            for r in (cur.fetchall() or []):
                if str(r.get("Status") or "").upper() == "CLOSED":
                    closed_already.add(int(r["Year_Int"]))

            found: set[int] = set()
            for sql in (
                "SELECT DISTINCT YEAR(Order_Date) AS y FROM Sales_Orders_Theoretical WHERE Order_Date IS NOT NULL",
                "SELECT DISTINCT YEAR(Invoice_Date) AS y FROM Sales_Invoices WHERE Invoice_Date IS NOT NULL",
            ):
                try:
                    cur.execute(sql)
                    for r in (cur.fetchall() or []):
                        if r.get("y") and int(r["y"]) < cur_y:
                            found.add(int(r["y"]))
                except Exception:
                    pass
            past_years = sorted(y for y in found if y not in closed_already)

            # Ensure current year row exists as OPEN
            cur.execute(
                """
                INSERT INTO Fiscal_Years (Year_Int, Status)
                VALUES (%s, 'OPEN')
                ON DUPLICATE KEY UPDATE Year_Int = Year_Int
                """,
                (cur_y,),
            )
            conn.commit()
        finally:
            cur.close()

    newly_closed: List[Dict[str, Any]] = []
    for y in past_years:
        try:
            res = close_fiscal_year(db, y, actor_name=actor_name, auto_closed=True)
            newly_closed.append(res)
        except Exception as err:
            logger.warning(f"Auto-close failed for fiscal year {y}: {err}")

    return {"closed_years": newly_closed, "current_year": cur_y}


def list_fiscal_years(db: Any) -> List[Dict[str, Any]]:
    """Return all rows from `Fiscal_Years` ordered newest first."""
    ensure_fiscal_years_table(db)
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                "SELECT Year_Int, Status, Closed_At, Closed_By_Name, Auto_Closed, Backup_File, Summary_JSON "
                "FROM Fiscal_Years ORDER BY Year_Int DESC"
            )
            rows = cur.fetchall() or []
            for r in rows:
                if r.get("Summary_JSON"):
                    try:
                        r["summary"] = json.loads(r["Summary_JSON"])
                    except Exception:
                        r["summary"] = {}
                else:
                    r["summary"] = {}
            return rows
        finally:
            cur.close()


def is_year_closed(db: Any, year_int: int) -> bool:
    """Return True if the given fiscal year is marked CLOSED."""
    if not db:
        return False
    ensure_fiscal_years_table(db)
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute("SELECT Status FROM Fiscal_Years WHERE Year_Int = %s", (int(year_int),))
            row = cur.fetchone()
            return bool(row and str(row.get("Status") or "").upper() == "CLOSED")
        finally:
            cur.close()
