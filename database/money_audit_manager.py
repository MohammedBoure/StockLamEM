# database/money_audit_manager.py
"""
Append-only Money & Security Audit Trail (`money_audit_trail`).
IMPORTANT:
  - No delete or update methods are exposed by design (immutable trace for Admin).
  - `log_money_event(...)` is fail-safe and NEVER raises so it can never interrupt a sale.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from .base import Database

logger = logging.getLogger(__name__)

CATEGORIES: Dict[str, str] = {
    "VERSEMENT": "💰 دفع / فيرسمون",
    "CANCELLATION": "🗑️ إلغاء / حذف بون",
    "PRICE_DISCOUNT": "🏷️ سعر / خصم",
    "CREDIT_APPROVAL": "📝 موافقة كريدي",
    "SOURCE_CHANGE": "📍 تغيير مصدر سلعة",
    "STOCK_ENTRY": "📥 دخول مخزن (BL)",
    "SECURITY_ALERT": "🚨 محاولة مرفوضة / خطر",
    "OTHER": "📌 عملية مالية أخرى",
}

_SCHEMA_READY = False


def ensure_money_audit_schema(db: Optional[Database] = None) -> None:
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return
    db_obj = db or Database()
    with db_obj.get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS money_audit_trail (
                Audit_ID BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                Created_At DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                User_ID INT UNSIGNED NULL,
                User_Name VARCHAR(120) NULL,
                Category VARCHAR(32) NOT NULL DEFAULT 'OTHER',
                Severity ENUM('INFO', 'WARN', 'ALERT') NOT NULL DEFAULT 'INFO',
                Action_Label VARCHAR(180) NOT NULL,
                Ref_Doc VARCHAR(80) NULL,
                Client_Or_Entity VARCHAR(180) NULL,
                Amount_Before DECIMAL(15,2) NULL,
                Amount_After DECIMAL(15,2) NULL,
                Details TEXT NULL,
                INDEX idx_mat_date (Created_At),
                INDEX idx_mat_cat (Category),
                INDEX idx_mat_sev (Severity)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """
        )
        conn.commit()
        cur.close()
    _SCHEMA_READY = True


def log_money_event(
    category: str,
    action_label: str,
    *,
    severity: str = "INFO",
    ref_doc: Optional[str] = None,
    client_or_entity: Optional[str] = None,
    amount_before: Optional[float] = None,
    amount_after: Optional[float] = None,
    details: Optional[str] = None,
    user_id: Optional[int] = None,
    user_name: Optional[str] = None,
    db: Optional[Database] = None,
) -> None:
    """Safely append one immutable event to `money_audit_trail`. Never raises."""
    try:
        db_obj = db or Database()
        ensure_money_audit_schema(db_obj)
        cat = str(category or "OTHER").strip().upper()
        if cat not in CATEGORIES:
            cat = "OTHER"
        sev = str(severity or "INFO").strip().upper()
        if sev not in ("INFO", "WARN", "ALERT"):
            sev = "INFO"

        uname = (user_name or "").strip() or None
        uid = int(user_id) if user_id else None
        if not uname and uid:
            try:
                with db_obj.get_db_connection() as conn:
                    cur = conn.cursor(dictionary=True)
                    cur.execute(
                        "SELECT COALESCE(NULLIF(TRIM(Full_Name), ''), Username) AS nm "
                        "FROM Users WHERE User_ID = %s LIMIT 1",
                        (uid,),
                    )
                    r = cur.fetchone()
                    if r and r.get("nm"):
                        uname = str(r["nm"])
                    cur.close()
            except Exception:
                pass

        with db_obj.get_db_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO money_audit_trail (
                    User_ID, User_Name, Category, Severity, Action_Label,
                    Ref_Doc, Client_Or_Entity, Amount_Before, Amount_After, Details
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    uid,
                    uname,
                    cat,
                    sev,
                    str(action_label or "")[:180],
                    (str(ref_doc).strip()[:80] if ref_doc else None),
                    (str(client_or_entity).strip()[:180] if client_or_entity else None),
                    float(amount_before) if amount_before is not None else None,
                    float(amount_after) if amount_after is not None else None,
                    (str(details).strip() if details else None),
                ),
            )
            conn.commit()
            cur.close()
    except Exception as exc:
        logger.debug(f"log_money_event skipped: {exc}")


def query_money_events(
    category: Optional[str] = None,
    days: Optional[int] = None,
    search: str = "",
    limit: int = 500,
    db: Optional[Database] = None,
) -> List[Dict[str, Any]]:
    db_obj = db or Database()
    ensure_money_audit_schema(db_obj)
    where = ["1=1"]
    params: List[Any] = []
    if category and category != "ALL":
        if category == "ALERTS":
            where.append("(Severity = 'ALERT' OR Category = 'SECURITY_ALERT')")
        else:
            where.append("Category = %s")
            params.append(str(category).upper())
    if days is not None and int(days) > 0:
        since = (datetime.now() - timedelta(days=int(days))).strftime("%Y-%m-%d 00:00:00")
        where.append("Created_At >= %s")
        params.append(since)
    q = (search or "").strip()
    if q:
        like = f"%{q}%"
        where.append(
            "(COALESCE(User_Name,'') LIKE %s OR COALESCE(Action_Label,'') LIKE %s "
            "OR COALESCE(Ref_Doc,'') LIKE %s OR COALESCE(Client_Or_Entity,'') LIKE %s "
            "OR COALESCE(Details,'') LIKE %s)"
        )
        params.extend([like, like, like, like, like])
    params.append(int(limit))

    with db_obj.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            f"""
            SELECT Audit_ID, Created_At, User_ID, User_Name, Category, Severity,
                   Action_Label, Ref_Doc, Client_Or_Entity, Amount_Before, Amount_After, Details
            FROM money_audit_trail
            WHERE {' AND '.join(where)}
            ORDER BY Audit_ID DESC
            LIMIT %s
            """,
            tuple(params),
        )
        rows = cur.fetchall() or []
        cur.close()
    for r in rows:
        r["Category_Label"] = CATEGORIES.get(str(r.get("Category") or "OTHER").upper(), "📌 أخرى")
    return rows


def get_money_audit_kpis(days: Optional[int] = 7, db: Optional[Database] = None) -> Dict[str, int]:
    db_obj = db or Database()
    ensure_money_audit_schema(db_obj)
    where = "1=1"
    params: List[Any] = []
    if days is not None and int(days) > 0:
        since = (datetime.now() - timedelta(days=int(days))).strftime("%Y-%m-%d 00:00:00")
        where = "Created_At >= %s"
        params.append(since)
    with db_obj.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            f"""
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN Severity = 'ALERT' OR Category = 'SECURITY_ALERT' THEN 1 ELSE 0 END) AS alerts,
                SUM(CASE WHEN Category = 'VERSEMENT' THEN 1 ELSE 0 END) AS versements,
                SUM(CASE WHEN Category = 'CANCELLATION' THEN 1 ELSE 0 END) AS cancellations
            FROM money_audit_trail
            WHERE {where}
            """,
            tuple(params),
        )
        r = cur.fetchone() or {}
        cur.close()
    return {
        "total": int(r.get("total") or 0),
        "alerts": int(r.get("alerts") or 0),
        "versements": int(r.get("versements") or 0),
        "cancellations": int(r.get("cancellations") or 0),
    }
