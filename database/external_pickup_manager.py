# -*- coding: utf-8 -*-
"""
External Warehouse Pickup QR Token Manager (`ETS_KENIOUA` / `JIJEL_CASINO`).

Generates unique, one-time-use pickup tokens (`EP-...`) printed as QR codes on
external pickup slips (`وصل استلام — مخزن بوشرقة / محل جيجل كنيوة`).

Guarantees:
- Idempotent per (Order_ID, Source_Code) while pending/picked_up (reprinting keeps the same token).
- Atomic `SELECT ... FOR UPDATE` one-time consumption on confirm (`PENDING -> PICKED_UP`).
- Zero financial data exposed to external warehouses (items, qty, client name only).
"""
from __future__ import annotations

import json
import logging
import secrets
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_SCHEMA_READY = False

SOURCE_LABELS = {
    "ETS_KENIOUA": "مخزن بوشرقة (أمام مستشفى مجذوب السعيد — الطاهير)",
    "JIJEL_CASINO": "محل جيجل كنيوة (مدخل الكازينو)",
}

SOURCE_SHORT = {
    "ETS_KENIOUA": "مخزن بوشرقة",
    "JIJEL_CASINO": "محل جيجل كنيوة",
}


def ensure_external_pickup_schema(db: Any) -> None:
    global _SCHEMA_READY
    if _SCHEMA_READY or db is None:
        return
    try:
        with db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS external_pickup_tokens (
                        Token_ID BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                        Token_Code VARCHAR(40) NOT NULL UNIQUE,
                        Order_ID INT NULL,
                        Order_Number VARCHAR(64) NOT NULL DEFAULT '',
                        Exit_Number VARCHAR(64) NOT NULL DEFAULT '',
                        Source_Code VARCHAR(32) NOT NULL,
                        Client_Name VARCHAR(180) NOT NULL DEFAULT '',
                        Items_JSON TEXT NULL,
                        Status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
                        Picked_Up_At DATETIME NULL,
                        Picked_Up_By VARCHAR(120) NULL,
                        Serial_Notes TEXT NULL,
                        Created_At DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        INDEX idx_ep_order (Order_ID, Source_Code),
                        INDEX idx_ep_status (Status, Created_At)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                    """
                )
                conn.commit()
                _SCHEMA_READY = True
            finally:
                cur.close()
    except Exception as exc:
        logger.warning("ensure_external_pickup_schema warning: %s", exc)


def _normalize_code(raw: str) -> str:
    s = str(raw or "").strip().upper()
    if "CODE=" in s:
        try:
            from urllib.parse import parse_qs, urlparse
            qs = parse_qs(urlparse(raw).query)
            if qs.get("code"):
                s = str(qs["code"][0]).strip().upper()
        except Exception:
            pass
    return s


def _make_token_code(order_id: int, source_code: str) -> str:
    tag = "JJ" if str(source_code).upper() == "JIJEL_CASINO" else "BK"
    oid_part = f"{max(0, int(order_id or 0)):04d}"[-4:]
    rand_part = secrets.token_hex(3).upper()
    return f"EP-{tag}{oid_part}-{rand_part}"


def get_or_create_pickup_token(
    db: Any,
    *,
    order_id: Optional[int],
    order_number: str,
    exit_number: str,
    source_code: str,
    client_name: str,
    items: List[Dict[str, Any]],
) -> str:
    """Return existing active token for (Order_ID, Source_Code) or create a new unique token."""
    src = str(source_code or "").strip().upper()
    if src not in ("ETS_KENIOUA", "JIJEL_CASINO"):
        return ""
    oid = int(order_id or 0)
    slim_items = [
        {
            "name": str(it.get("product_name") or it.get("Product_Name") or ""),
            "code": str(it.get("code_display") or it.get("Barcode") or it.get("Manuf_Cat_No") or "—"),
            "qty": int(it.get("qty_required") or it.get("Quantity_Ordered") or 1),
        }
        for it in (items or [])
    ]
    items_json = json.dumps(slim_items, ensure_ascii=False)

    if db is None:
        return _make_token_code(oid, src)

    ensure_external_pickup_schema(db)
    try:
        with db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                if oid > 0:
                    cur.execute(
                        """
                        SELECT Token_Code, Status FROM external_pickup_tokens
                        WHERE Order_ID = %s AND Source_Code = %s AND Status != 'CANCELLED'
                        ORDER BY Token_ID DESC LIMIT 1
                        """,
                        (oid, src),
                    )
                    row = cur.fetchone()
                    if row and row.get("Token_Code"):
                        # Keep items fresh if still PENDING
                        if str(row.get("Status") or "").upper() == "PENDING":
                            cur.execute(
                                "UPDATE external_pickup_tokens SET Items_JSON = %s, Exit_Number = %s, Client_Name = %s "
                                "WHERE Token_Code = %s",
                                (items_json, str(exit_number or ""), str(client_name or ""), row["Token_Code"]),
                            )
                            conn.commit()
                        return str(row["Token_Code"])

                tok = _make_token_code(oid, src)
                cur.execute(
                    """
                    INSERT INTO external_pickup_tokens (
                        Token_Code, Order_ID, Order_Number, Exit_Number,
                        Source_Code, Client_Name, Items_JSON, Status
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'PENDING')
                    """,
                    (
                        tok,
                        oid if oid > 0 else None,
                        str(order_number or ""),
                        str(exit_number or ""),
                        src,
                        str(client_name or ""),
                        items_json,
                    ),
                )
                conn.commit()
                return tok
            finally:
                cur.close()
    except Exception as exc:
        logger.warning("get_or_create_pickup_token failed: %s", exc)
        return _make_token_code(oid, src)


def _format_token_row(row: Dict[str, Any]) -> Dict[str, Any]:
    src = str(row.get("Source_Code") or "").upper()
    try:
        items = json.loads(row.get("Items_JSON") or "[]")
    except Exception:
        items = []
    return {
        "token_code": str(row.get("Token_Code") or ""),
        "order_id": int(row.get("Order_ID") or 0),
        "order_number": str(row.get("Order_Number") or ""),
        "exit_number": str(row.get("Exit_Number") or ""),
        "source_code": src,
        "source_short": SOURCE_SHORT.get(src, src),
        "source_label": SOURCE_LABELS.get(src, src),
        "client_name": str(row.get("Client_Name") or "—"),
        "items": items if isinstance(items, list) else [],
        "status": str(row.get("Status") or "PENDING").upper(),
        "picked_up_at": str(row.get("Picked_Up_At") or "")[:19],
        "picked_up_by": str(row.get("Picked_Up_By") or ""),
        "serial_notes": str(row.get("Serial_Notes") or ""),
        "created_at": str(row.get("Created_At") or "")[:19],
    }


def verify_pickup_token(db: Any, raw_code: str) -> Dict[str, Any]:
    """Read-only lookup: verify authenticity without consuming the token."""
    ensure_external_pickup_schema(db)
    code = _normalize_code(raw_code)
    if not code:
        return {"status": "NOT_FOUND", "message": "يرجى إدخال أو مسح رمز QR صالح."}
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                "SELECT * FROM external_pickup_tokens WHERE Token_Code = %s LIMIT 1",
                (code,),
            )
            row = cur.fetchone()
        finally:
            cur.close()
    if not row:
        return {"status": "NOT_FOUND", "message": f"رمز غير معروف أو مزوّر: {code}"}
    info = _format_token_row(row)
    st = info["status"]
    if st == "CANCELLED":
        return {"status": "CANCELLED", "message": "هذا الوصل مُلغى — لا تُسلّم السلعة!", "data": info}
    if st == "PICKED_UP":
        return {
            "status": "ALREADY_PICKED_UP",
            "message": f"مُستلَم مسبقاً بتاريخ {info['picked_up_at']}"
            + (f" بواسطة {info['picked_up_by']}" if info["picked_up_by"] else ""),
            "data": info,
        }
    return {"status": "VALID", "message": "وصل أصلي وصالح — جاهز للتسليم مرة واحدة.", "data": info}


def confirm_pickup_token(
    db: Any,
    raw_code: str,
    confirmed_by: str = "",
    serial_notes: str = "",
) -> Dict[str, Any]:
    """Atomically consume a PENDING pickup token (one-time use)."""
    ensure_external_pickup_schema(db)
    code = _normalize_code(raw_code)
    if not code:
        return {"status": "NOT_FOUND", "message": "يرجى إدخال أو مسح رمز QR صالح."}

    actor = str(confirmed_by or "").strip()[:120] or "مسؤول المخزن"
    ser = str(serial_notes or "").strip()[:500]

    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            if hasattr(conn, "start_transaction"):
                conn.start_transaction()
            cur.execute(
                "SELECT * FROM external_pickup_tokens WHERE Token_Code = %s FOR UPDATE",
                (code,),
            )
            row = cur.fetchone()
            if not row:
                if hasattr(conn, "rollback"):
                    conn.rollback()
                return {"status": "NOT_FOUND", "message": f"رمز غير معروف أو مزوّر: {code}"}

            st = str(row.get("Status") or "PENDING").upper()
            if st == "CANCELLED":
                if hasattr(conn, "rollback"):
                    conn.rollback()
                return {"status": "CANCELLED", "message": "هذا الوصل مُلغى — لا تُسلّم السلعة!", "data": _format_token_row(row)}
            if st == "PICKED_UP":
                if hasattr(conn, "rollback"):
                    conn.rollback()
                info = _format_token_row(row)
                return {
                    "status": "ALREADY_PICKED_UP",
                    "message": f"مرفوض! هذا الوصل مُستلَم مسبقاً بتاريخ {info['picked_up_at']}"
                    + (f" بواسطة {info['picked_up_by']}" if info["picked_up_by"] else ""),
                    "data": info,
                }

            cur.execute(
                """
                UPDATE external_pickup_tokens
                SET Status = 'PICKED_UP',
                    Picked_Up_At = NOW(),
                    Picked_Up_By = %s,
                    Serial_Notes = %s
                WHERE Token_ID = %s
                """,
                (actor, ser or None, int(row["Token_ID"])),
            )
            cur.execute("SELECT * FROM external_pickup_tokens WHERE Token_ID = %s", (int(row["Token_ID"]),))
            updated = cur.fetchone() or row
            conn.commit()
            info = _format_token_row(updated)
            return {
                "status": "CONFIRMED",
                "message": f"تم تأكيد تسليم السلعة بنجاح من {info['source_short']} ({info['picked_up_at']}).",
                "data": info,
            }
        except Exception as exc:
            if hasattr(conn, "rollback"):
                conn.rollback()
            logger.error("confirm_pickup_token error: %s", exc, exc_info=True)
            return {"status": "ERROR", "message": str(exc)}
        finally:
            cur.close()


def list_recent_pickups(db: Any, limit: int = 20) -> List[Dict[str, Any]]:
    """Return latest external pickup tokens for monitoring."""
    if db is None:
        return []
    ensure_external_pickup_schema(db)
    try:
        with db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute(
                    "SELECT * FROM external_pickup_tokens ORDER BY COALESCE(Picked_Up_At, Created_At) DESC, Token_ID DESC LIMIT %s",
                    (max(1, min(100, int(limit))),),
                )
                return [_format_token_row(r) for r in (cur.fetchall() or [])]
            finally:
                cur.close()
    except Exception as exc:
        logger.debug("list_recent_pickups skipped: %s", exc)
        return []


def get_pickup_status_map(db: Any, order_ids: List[int]) -> Dict[int, List[Dict[str, Any]]]:
    """Batched pickup status lookup per Order_ID for Desktop & /manager live badges."""
    clean_ids = sorted({int(x) for x in (order_ids or []) if int(x or 0) > 0})
    if db is None or not clean_ids:
        return {}
    ensure_external_pickup_schema(db)
    out: Dict[int, List[Dict[str, Any]]] = {}
    try:
        with db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                ph = ",".join(["%s"] * len(clean_ids))
                cur.execute(
                    f"SELECT * FROM external_pickup_tokens WHERE Order_ID IN ({ph}) AND Status != 'CANCELLED' ORDER BY Token_ID ASC",
                    tuple(clean_ids),
                )
                for r in (cur.fetchall() or []):
                    info = _format_token_row(r)
                    out.setdefault(info["order_id"], []).append(info)
            finally:
                cur.close()
    except Exception as exc:
        logger.debug("get_pickup_status_map skipped: %s", exc)
    return out


def sync_order_pickup_tokens(
    db: Any,
    order_id: int,
    order_number: str = "",
    client_name: str = "",
) -> List[str]:
    """Synchronize external pickup QR tokens with an order's live Fulfillment_Source lines.

    - Creates/updates PENDING tokens for every active external warehouse (ETS_KENIOUA / JIJEL_CASINO).
    - Cancels obsolete PENDING tokens for warehouses that no longer have items on this order.
    """
    oid = int(order_id or 0)
    if db is None or oid <= 0:
        return []
    ensure_external_pickup_schema(db)
    active_groups: Dict[str, List[Dict[str, Any]]] = {}
    ord_num = str(order_number or "")
    cli_name = str(client_name or "")
    try:
        with db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                if not ord_num or not cli_name:
                    cur.execute(
                        "SELECT o.Order_Number, c.Client_Name FROM Sales_Orders_Theoretical o "
                        "LEFT JOIN Clients c ON c.Client_ID = o.Client_ID WHERE o.Order_ID = %s LIMIT 1",
                        (oid,),
                    )
                    o_row = cur.fetchone() or {}
                    ord_num = ord_num or str(o_row.get("Order_Number") or "")
                    cli_name = cli_name or str(o_row.get("Client_Name") or "")

                cur.execute(
                    """
                    SELECT l.Line_ID, l.Product_ID, l.Quantity_Ordered,
                           COALESCE(l.Fulfillment_Source, 'TAHER') AS Fulfillment_Source,
                           COALESCE(p.Product_Name, '') AS Product_Name,
                           COALESCE(p.Barcode, p.Manuf_Cat_No, '') AS code_display
                    FROM Sales_Order_Lines_Theoretical l
                    LEFT JOIN Products_Master p ON p.Product_ID = l.Product_ID
                    WHERE l.Order_ID = %s
                    """,
                    (oid,),
                )
                for ln in (cur.fetchall() or []):
                    fs = str(ln.get("Fulfillment_Source") or "TAHER").strip().upper()
                    if fs in ("ETS_KENIOUA", "JIJEL_CASINO"):
                        active_groups.setdefault(fs, []).append(ln)

                # Cancel obsolete PENDING tokens whose warehouse no longer has lines on this order
                if active_groups:
                    keep_ph = ",".join(["%s"] * len(active_groups))
                    cur.execute(
                        f"UPDATE external_pickup_tokens SET Status = 'CANCELLED' "
                        f"WHERE Order_ID = %s AND Status = 'PENDING' AND Source_Code NOT IN ({keep_ph})",
                        (oid, *active_groups.keys()),
                    )
                else:
                    cur.execute(
                        "UPDATE external_pickup_tokens SET Status = 'CANCELLED' "
                        "WHERE Order_ID = %s AND Status = 'PENDING'",
                        (oid,),
                    )
                conn.commit()
            finally:
                cur.close()
    except Exception as exc:
        logger.warning("sync_order_pickup_tokens query failed: %s", exc)
        return []

    tokens: List[str] = []
    for fs, grp in active_groups.items():
        tok = get_or_create_pickup_token(
            db,
            order_id=oid,
            order_number=ord_num,
            exit_number="",
            source_code=fs,
            client_name=cli_name,
            items=grp,
        )
        if tok:
            tokens.append(tok)
    return tokens
