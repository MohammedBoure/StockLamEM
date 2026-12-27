# -*- coding: utf-8 -*-
"""
Daily Caisse Z-Report Manager (`إغلاق يومي Z-Report`).

Aggregates live daily takings across:
  - `pos_sale_payments` (Caisse sales)
  - `client_payments` (Client versements / deposits)
  - `treasury_movements` (Manual cash/bank IN & OUT expenses, non-cancelled)
  - `POS_Cash_Sessions` (Opening cash float)
  - `Delivery_Exit_Bonds` (Bons de Sortie issued that day)
  - `treasury_accounts` (Dynamic payment method ordering: Cash, TPE 1, TPE 2, BaridiMob, CCP...)

Saves immutable daily snapshots into `z_report_closings` and logs every closing
(with `ALERT` severity when Cash difference != 0) into `money_audit_trail`.
"""
from __future__ import annotations

import json
import logging
from datetime import date as _date
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_SCHEMA_READY = False


def _is_cash_method(method: str) -> bool:
    m = str(method or "").strip().lower()
    if not m:
        return True
    return any(k in m for k in ("cash", "esp", "كاش", "نقد", "صندوق", "caisse"))


def ensure_z_report_schema(db: Any) -> None:
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return
    try:
        with db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS z_report_closings (
                        Closing_ID BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                        Report_Date DATE NOT NULL,
                        Opening_Cash DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                        Expected_Cash DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                        Counted_Cash DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                        Cash_Difference DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                        Non_Cash_Total DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                        Grand_Total DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                        BS_Count INT NOT NULL DEFAULT 0,
                        Breakdown_JSON TEXT NULL,
                        Notes TEXT NULL,
                        Closed_By_User_ID INT UNSIGNED NULL,
                        Closed_By_Name VARCHAR(120) NULL,
                        Closed_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                        INDEX idx_z_date (Report_Date)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                    """
                )
                conn.commit()
                _SCHEMA_READY = True
            finally:
                cur.close()
    except Exception as exc:
        logger.warning("ensure_z_report_schema warning: %s", exc)


def build_z_report(db: Any, target_date: Optional[str] = None) -> Dict[str, Any]:
    """Compute a complete daily Z-Report for `target_date` ('YYYY-MM-DD')."""
    ensure_z_report_schema(db)
    d_str = str(target_date or "").strip()[:10] or _date.today().isoformat()

    methods: Dict[str, Dict[str, float]] = {}

    def _bucket(name: str) -> Dict[str, float]:
        key = str(name or "Cash").strip() or "Cash"
        if key not in methods:
            methods[key] = {
                "method": key,
                "is_cash": 1.0 if _is_cash_method(key) else 0.0,
                "pos_sales": 0.0,
                "versements": 0.0,
                "manual_in": 0.0,
                "expenses": 0.0,
                "net": 0.0,
            }
        return methods[key]

    opening_cash = 0.0
    pos_count = 0
    versement_count = 0
    bs_count = 0
    last_closing: Optional[Dict[str, Any]] = None

    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            # 1. Seed dynamic method ordering from active treasury_accounts
            try:
                cur.execute(
                    "SELECT Account_Name, Account_Type FROM treasury_accounts "
                    "WHERE COALESCE(Is_Active, 1) = 1 ORDER BY Sort_Order ASC, Account_ID ASC"
                )
                for acc in cur.fetchall() or []:
                    nm = str(acc.get("Account_Name") or "").strip()
                    if nm:
                        b = _bucket(nm)
                        at = str(acc.get("Account_Type") or "").upper()
                        if at == "CASH":
                            b["is_cash"] = 1.0
            except Exception:
                pass

            # 2. Opening cash float from POS_Cash_Sessions
            try:
                cur.execute(
                    """
                    SELECT COALESCE(SUM(Opening_Amount), 0) AS op
                    FROM POS_Cash_Sessions
                    WHERE DATE(Opened_At) = %s
                    """,
                    (d_str,),
                )
                r_op = cur.fetchone() or {}
                opening_cash = float(r_op.get("op") or 0.0)
            except Exception:
                opening_cash = 0.0

            # 3. Caisse sales (`pos_sale_payments`)
            try:
                cur.execute(
                    """
                    SELECT COALESCE(NULLIF(TRIM(Payment_Method), ''), 'Cash') AS M,
                           COUNT(*) AS Cnt,
                           COALESCE(SUM(Amount), 0) AS Tot
                    FROM pos_sale_payments
                    WHERE DATE(Created_At) = %s
                    GROUP BY M
                    """,
                    (d_str,),
                )
                for r in cur.fetchall() or []:
                    b = _bucket(r["M"])
                    b["pos_sales"] += float(r.get("Tot") or 0.0)
                    pos_count += int(r.get("Cnt") or 0)
            except Exception as exc:
                logger.warning("Z-Report pos_sale_payments query failed: %s", exc)

            # 4. Client versements (`client_payments`)
            try:
                cur.execute(
                    """
                    SELECT COALESCE(NULLIF(TRIM(Payment_Method), ''), 'Cash') AS M,
                           COUNT(*) AS Cnt,
                           COALESCE(SUM(Amount), 0) AS Tot
                    FROM client_payments
                    WHERE DATE(COALESCE(Payment_Date, Created_At)) = %s
                    GROUP BY M
                    """,
                    (d_str,),
                )
                for r in cur.fetchall() or []:
                    b = _bucket(r["M"])
                    b["versements"] += float(r.get("Tot") or 0.0)
                    versement_count += int(r.get("Cnt") or 0)
            except Exception as exc:
                logger.warning("Z-Report client_payments query failed: %s", exc)

            # 5. Treasury movements (`OUT` expenses & manual `IN`)
            try:
                cur.execute(
                    """
                    SELECT COALESCE(NULLIF(TRIM(Payment_Method), ''), 'Cash') AS M,
                           UPPER(Direction) AS Dir,
                           COALESCE(SUM(Amount), 0) AS Tot
                    FROM treasury_movements
                    WHERE COALESCE(Is_Cancelled, 0) = 0
                      AND DATE(COALESCE(Movement_Date, Created_At)) = %s
                      AND UPPER(COALESCE(Operation_Type, '')) NOT IN ('SALE', 'POS_SALE', 'CLIENT_PAYMENT', 'VERSEMENT')
                    GROUP BY M, Dir
                    """,
                    (d_str,),
                )
                for r in cur.fetchall() or []:
                    b = _bucket(r["M"])
                    amt = float(r.get("Tot") or 0.0)
                    if str(r.get("Dir") or "") == "OUT":
                        b["expenses"] += amt
                    else:
                        b["manual_in"] += amt
            except Exception as exc:
                logger.warning("Z-Report treasury_movements query failed: %s", exc)

            # 6. Bons de Sortie issued today
            try:
                cur.execute(
                    """
                    SELECT COUNT(*) AS Cnt
                    FROM Delivery_Exit_Bonds
                    WHERE DATE(Exit_Timestamp) = %s
                      AND Exit_Status != 'CANCELLED'
                    """,
                    (d_str,),
                )
                r_bs = cur.fetchone() or {}
                bs_count = int(r_bs.get("Cnt") or 0)
            except Exception:
                bs_count = 0

            # 7. Latest saved closing snapshot for this date
            try:
                cur.execute(
                    """
                    SELECT Closing_ID, Report_Date, Opening_Cash, Expected_Cash,
                           Counted_Cash, Cash_Difference, Non_Cash_Total, Grand_Total,
                           BS_Count, Notes, Closed_By_Name, Closed_At
                    FROM z_report_closings
                    WHERE Report_Date = %s
                    ORDER BY Closing_ID DESC
                    LIMIT 1
                    """,
                    (d_str,),
                )
                rc = cur.fetchone()
                if rc:
                    last_closing = {
                        "closing_id": int(rc.get("Closing_ID") or 0),
                        "counted_cash": float(rc.get("Counted_Cash") or 0.0),
                        "cash_difference": float(rc.get("Cash_Difference") or 0.0),
                        "notes": str(rc.get("Notes") or ""),
                        "closed_by_name": str(rc.get("Closed_By_Name") or "—"),
                        "closed_at": str(rc.get("Closed_At") or "")[:19],
                    }
            except Exception:
                pass
        finally:
            cur.close()

    rows_list: List[Dict[str, Any]] = []
    cash_net = 0.0
    non_cash_net = 0.0
    total_expenses = 0.0

    for b in methods.values():
        b["net"] = b["pos_sales"] + b["versements"] + b["manual_in"] - b["expenses"]
        total_expenses += b["expenses"]
        if b["is_cash"] > 0.5:
            cash_net += b["net"]
        else:
            non_cash_net += b["net"]
        # Show rows that either have activity or are active treasury accounts
        rows_list.append(b)

    expected_cash = opening_cash + cash_net
    grand_total = cash_net + non_cash_net

    return {
        "date": d_str,
        "opening_cash": round(opening_cash, 2),
        "cash_net": round(cash_net, 2),
        "expected_cash": round(expected_cash, 2),
        "non_cash_total": round(non_cash_net, 2),
        "total_expenses": round(total_expenses, 2),
        "grand_total": round(grand_total, 2),
        "pos_count": pos_count,
        "versement_count": versement_count,
        "bs_count": bs_count,
        "breakdown": rows_list,
        "last_closing": last_closing,
    }


def save_z_report_closing(
    db: Any,
    *,
    report_data: Dict[str, Any],
    counted_cash: float,
    notes: str = "",
    user_id: Optional[int] = None,
    user_name: str = "",
) -> Dict[str, Any]:
    """Save an immutable Z-Report closing snapshot and log to `money_audit_trail`."""
    ensure_z_report_schema(db)
    d_str = str(report_data.get("date") or _date.today().isoformat())[:10]
    opening = float(report_data.get("opening_cash") or 0.0)
    expected = float(report_data.get("expected_cash") or 0.0)
    counted = float(counted_cash or 0.0)
    diff = round(counted - expected, 2)
    non_cash = float(report_data.get("non_cash_total") or 0.0)
    grand = float(report_data.get("grand_total") or 0.0)
    bs_cnt = int(report_data.get("bs_count") or 0)
    actor = str(user_name or "").strip() or "الكاشيي"

    with db.get_db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute(
                """
                INSERT INTO z_report_closings (
                    Report_Date, Opening_Cash, Expected_Cash, Counted_Cash,
                    Cash_Difference, Non_Cash_Total, Grand_Total, BS_Count,
                    Breakdown_JSON, Notes, Closed_By_User_ID, Closed_By_Name
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    d_str,
                    opening,
                    expected,
                    counted,
                    diff,
                    non_cash,
                    grand,
                    bs_cnt,
                    json.dumps(report_data.get("breakdown") or [], ensure_ascii=False),
                    str(notes or "").strip(),
                    int(user_id) if user_id else None,
                    actor,
                ),
            )
            closing_id = int(cur.lastrowid or 0)
            conn.commit()
        finally:
            cur.close()

    try:
        from database.money_audit_manager import log_money_event

        sev = "ALERT" if abs(diff) > 0.01 else "INFO"
        log_money_event(
            category="VERSEMENT",
            action_label=f"إغلاق يومي Z-Report ({d_str})",
            severity=sev,
            ref_doc=f"Z-{d_str}-{closing_id}",
            client_or_entity=actor,
            amount_before=expected,
            amount_after=counted,
            details=(
                f"المتوقّع كاش: {expected:,.2f} DA | المعدود: {counted:,.2f} DA | "
                f"الفرق: {diff:+,.2f} DA | غير نقدي: {non_cash:,.2f} DA | BS: {bs_cnt}"
                + (f" | ملاحظة: {notes}" if notes else "")
            ),
            user_id=user_id,
            user_name=actor,
            db=db,
        )
    except Exception as exc:
        logger.warning("Failed to log Z-Report audit event: %s", exc)

    return {
        "closing_id": closing_id,
        "date": d_str,
        "expected_cash": expected,
        "counted_cash": counted,
        "cash_difference": diff,
    }
