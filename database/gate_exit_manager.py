# -*- coding: utf-8 -*-
"""
Gate Exit Verification Manager (`سكان الباب` / `Security_Gate_Pass_Barcode`).

Reuses the existing `Delivery_Exit_Bonds` columns:
  - Security_Gate_Pass_Barcode (GATE-...)
  - Exit_Bond_Number (BS-...)
  - Security_Officer_Verified (0 -> 1 on first scan)
  - Security_Verification_Timestamp (timestamp of first exit)
And safely ensures two lightweight audit columns:
  - Gate_Guard_Name VARCHAR(120)
  - Gate_Scan_Count INT DEFAULT 0
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_SCHEMA_READY = False


def ensure_gate_exit_schema(db: Any) -> None:
    """Idempotent migration for gate guard name and scan counter (cached per process)."""
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return
    try:
        with db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute("SHOW COLUMNS FROM Delivery_Exit_Bonds")
                existing = {str(r[0]) for r in cur.fetchall()}
                if "Gate_Guard_Name" not in existing:
                    cur.execute(
                        "ALTER TABLE Delivery_Exit_Bonds "
                        "ADD COLUMN Gate_Guard_Name VARCHAR(120) NULL AFTER Security_Verification_Timestamp"
                    )
                if "Gate_Scan_Count" not in existing:
                    cur.execute(
                        "ALTER TABLE Delivery_Exit_Bonds "
                        "ADD COLUMN Gate_Scan_Count INT NOT NULL DEFAULT 0 AFTER Gate_Guard_Name"
                    )
                if "Depot_Returned" not in existing:
                    cur.execute(
                        "ALTER TABLE Delivery_Exit_Bonds "
                        "ADD COLUMN Depot_Returned TINYINT(1) NOT NULL DEFAULT 0"
                    )
                if "Depot_Returned_At" not in existing:
                    cur.execute(
                        "ALTER TABLE Delivery_Exit_Bonds "
                        "ADD COLUMN Depot_Returned_At DATETIME NULL"
                    )
                if "Depot_Return_Reason" not in existing:
                    cur.execute(
                        "ALTER TABLE Delivery_Exit_Bonds "
                        "ADD COLUMN Depot_Return_Reason VARCHAR(255) NULL"
                    )
                if "Depot_Returned_Qty" not in existing:
                    cur.execute(
                        "ALTER TABLE Delivery_Exit_Bonds "
                        "ADD COLUMN Depot_Returned_Qty INT NOT NULL DEFAULT 0"
                    )
                conn.commit()
                _SCHEMA_READY = True
            finally:
                cur.close()
    except Exception as exc:
        logger.warning("ensure_gate_exit_schema warning: %s", exc)


def _log_gate_audit(
    db: Any,
    *,
    event_type: str,
    severity: str,
    exit_bond_number: str,
    details: str,
    actor_name: str,
) -> None:
    """Best-effort write to append-only `money_audit_trail`."""
    try:
        from database.money_audit_manager import log_money_event

        sev_map = {"CRITICAL": "ALERT", "WARNING": "WARN", "ALERT": "ALERT", "WARN": "WARN", "INFO": "INFO"}
        log_money_event(
            category="SECURITY_ALERT" if sev_map.get(severity.upper(), "INFO") in ("ALERT", "WARN") else "STOCK_EXIT",
            action_label=f"سكان الباب ({event_type})",
            severity=sev_map.get(severity.upper(), "INFO"),
            ref_doc=exit_bond_number or None,
            client_or_entity=actor_name or "حارس الباب",
            details=details,
            user_name=actor_name or "حارس الباب",
            db=db,
        )
    except Exception as exc:
        logger.warning("Failed to write gate audit log: %s", exc)


def _fetch_exit_items(cur: Any, exit_bond_id: int, order_id: int) -> List[Dict[str, Any]]:
    """Fetch human-readable item list for the gatekeeper to visually verify."""
    items: List[Dict[str, Any]] = []
    try:
        cur.execute(
            """
            SELECT
                COALESCE(pm.Product_Name, CONCAT('Produit #', des.Product_ID)) AS Product_Name,
                COUNT(*) AS Qty,
                GROUP_CONCAT(des.Scanned_Barcode ORDER BY des.Scanned_Barcode SEPARATOR ', ') AS Serials
            FROM Delivery_Exit_Serials des
            LEFT JOIN Products_Master pm ON pm.Product_ID = des.Product_ID
            WHERE des.Exit_Bond_ID = %s
            GROUP BY des.Product_ID, pm.Product_Name
            ORDER BY Product_Name ASC
            """,
            (int(exit_bond_id),),
        )
        for row in cur.fetchall():
            if isinstance(row, dict):
                items.append(
                    {
                        "product_name": str(row.get("Product_Name") or ""),
                        "qty": int(row.get("Qty") or 0),
                        "serials": str(row.get("Serials") or ""),
                    }
                )
            else:
                items.append(
                    {
                        "product_name": str(row[0] or ""),
                        "qty": int(row[1] or 0),
                        "serials": str(row[2] or ""),
                    }
                )
    except Exception:
        items = []

    if not items and order_id:
        try:
            cur.execute(
                """
                SELECT
                    COALESCE(pm.Product_Name, CONCAT('Produit #', l.Product_ID)) AS Product_Name,
                    COALESCE(NULLIF(l.Quantity_Dispatched, 0), l.Quantity_Ordered, 1) AS Qty
                FROM Sales_Order_Lines_Theoretical l
                LEFT JOIN Products_Master pm ON pm.Product_ID = l.Product_ID
                WHERE l.Order_ID = %s
                """,
                (int(order_id),),
            )
            for row in cur.fetchall():
                if isinstance(row, dict):
                    items.append(
                        {
                            "product_name": str(row.get("Product_Name") or ""),
                            "qty": int(row.get("Qty") or 1),
                            "serials": "",
                        }
                    )
                else:
                    items.append(
                        {
                            "product_name": str(row[0] or ""),
                            "qty": int(row[1] or 1),
                            "serials": "",
                        }
                    )
        except Exception:
            pass
    return items


def verify_and_consume_gate_pass(
    db: Any,
    code: str,
    guard_name: str = "",
) -> Dict[str, Any]:
    """
    Scan and consume a Bon de Sortie / Gate Pass ONCE.

    Accepts:
      - `Security_Gate_Pass_Barcode` (e.g. `GATE-26-00012`)
      - `Exit_Bond_Number` (e.g. `BS-26-00012` / `BRG-26-00012`)
      - `Order_Number` (e.g. `BC-26-00012`) — resolves latest validated exit bond

    Returns dict with `status` in:
      - `OK_EXIT`         (first valid scan — marked verified/exited now)
      - `ALREADY_EXITED`  (BLOCKED duplicate! Security alert logged)
      - `CANCELLED`       (exit bond was cancelled)
      - `NOT_FOUND`       (unknown barcode)
      - `EMPTY_CODE`
    """
    clean_code = str(code or "").strip().upper()
    clean_guard = str(guard_name or "").strip()[:120] or "حارس الباب"
    if not clean_code:
        return {"status": "EMPTY_CODE", "message": "يرجى مسح أو إدخال باركود البون."}

    ensure_gate_exit_schema(db)

    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """
                SELECT
                    deb.Exit_Bond_ID,
                    deb.Exit_Bond_Number,
                    deb.Order_ID,
                    deb.Security_Gate_Pass_Barcode,
                    deb.Exit_Status,
                    deb.Exit_Timestamp,
                    deb.Security_Officer_Verified,
                    deb.Security_Verification_Timestamp,
                    deb.Gate_Guard_Name,
                    deb.Gate_Scan_Count,
                    deb.Transporter_Name,
                    co.Order_Number,
                    COALESCE(c.Client_Name, 'زبون عابر') AS Client_Name
                FROM Delivery_Exit_Bonds deb
                LEFT JOIN Sales_Orders_Theoretical co ON co.Order_ID = deb.Order_ID
                LEFT JOIN Clients c ON c.Client_ID = co.Client_ID
                WHERE UPPER(deb.Security_Gate_Pass_Barcode) = %s
                   OR UPPER(deb.Exit_Bond_Number) = %s
                   OR UPPER(co.Order_Number) = %s
                ORDER BY deb.Exit_Bond_ID DESC
                LIMIT 1
                FOR UPDATE
                """,
                (clean_code, clean_code, clean_code),
            )
            row = cur.fetchone()
            if not row:
                conn.rollback()
                _log_gate_audit(
                    db,
                    event_type="SECURITY_ALERT",
                    severity="WARNING",
                    exit_bond_number=clean_code,
                    details=f"محاولة مسح باركود غير معروف عند الباب: {clean_code}",
                    actor_name=clean_guard,
                )
                return {
                    "status": "NOT_FOUND",
                    "code": clean_code,
                    "message": "باركود غير موجود أو لم يُصدر له Bon de Sortie بعد!",
                }

            exit_id = int(row["Exit_Bond_ID"])
            exit_num = str(row.get("Exit_Bond_Number") or "")
            gate_pass = str(row.get("Security_Gate_Pass_Barcode") or "")
            order_id = int(row.get("Order_ID") or 0)
            order_num = str(row.get("Order_Number") or "")
            client_name = str(row.get("Client_Name") or "")
            driver_name = str(row.get("Transporter_Name") or "")
            exit_status = str(row.get("Exit_Status") or "").upper()
            already_verified = int(row.get("Security_Officer_Verified") or 0) == 1
            prev_ts = str(row.get("Security_Verification_Timestamp") or "")[:19]
            prev_guard = str(row.get("Gate_Guard_Name") or "—")
            scan_count = int(row.get("Gate_Scan_Count") or 0)

            items = _fetch_exit_items(cur, exit_id, order_id)
            total_qty = sum(int(i.get("qty") or 0) for i in items)

            base_payload = {
                "exit_bond_id": exit_id,
                "exit_bond_number": exit_num,
                "gate_pass": gate_pass,
                "order_number": order_num,
                "client_name": client_name,
                "transporter_name": driver_name,
                "items": items,
                "total_qty": total_qty,
            }

            if exit_status == "CANCELLED":
                cur.execute(
                    "UPDATE Delivery_Exit_Bonds SET Gate_Scan_Count = Gate_Scan_Count + 1 WHERE Exit_Bond_ID = %s",
                    (exit_id,),
                )
                conn.commit()
                _log_gate_audit(
                    db,
                    event_type="SECURITY_ALERT",
                    severity="CRITICAL",
                    exit_bond_number=exit_num,
                    details=f"محاولة خروج ببون مُلغى ({exit_num} / {gate_pass}) — تم الرفض",
                    actor_name=clean_guard,
                )
                return {
                    **base_payload,
                    "status": "CANCELLED",
                    "message": "مرفوض! هذا البون مُلغى ولا يُسمح بخروج السلعة.",
                }

            if already_verified:
                new_count = scan_count + 1
                cur.execute(
                    "UPDATE Delivery_Exit_Bonds SET Gate_Scan_Count = %s WHERE Exit_Bond_ID = %s",
                    (new_count, exit_id),
                )
                conn.commit()
                _log_gate_audit(
                    db,
                    event_type="SECURITY_ALERT",
                    severity="CRITICAL",
                    exit_bond_number=exit_num,
                    details=(
                        f"محاولة إعادة استعمال بون خروج مستعمل! "
                        f"({exit_num} / {gate_pass}) — الخروج الأول: {prev_ts} بواسطة {prev_guard} "
                        f"— عدد المحاولات: {new_count}"
                    ),
                    actor_name=clean_guard,
                )
                return {
                    **base_payload,
                    "status": "ALREADY_EXITED",
                    "first_exit_at": prev_ts,
                    "first_guard": prev_guard,
                    "scan_count": new_count,
                    "message": f"مرفوض! هذا البون مستعمل مسبقاً (خرج في {prev_ts} بواسطة {prev_guard}).",
                }

            # First valid exit -> consume & lock permanently
            cur.execute(
                """
                UPDATE Delivery_Exit_Bonds
                SET Security_Officer_Verified = 1,
                    Security_Verification_Timestamp = NOW(),
                    Gate_Guard_Name = %s,
                    Gate_Scan_Count = 1
                WHERE Exit_Bond_ID = %s
                """,
                (clean_guard, exit_id),
            )
            cur.execute(
                "SELECT Security_Verification_Timestamp FROM Delivery_Exit_Bonds WHERE Exit_Bond_ID = %s",
                (exit_id,),
            )
            ts_row = cur.fetchone()
            verified_at = str((ts_row or {}).get("Security_Verification_Timestamp") or "")[:19]
            conn.commit()

            _log_gate_audit(
                db,
                event_type="GATE_EXIT",
                severity="INFO",
                exit_bond_number=exit_num,
                details=(
                    f"تأكيد خروج من الباب: {exit_num} ({gate_pass}) — "
                    f"الزبون: {client_name} — العدد: {total_qty}"
                ),
                actor_name=clean_guard,
            )
            return {
                **base_payload,
                "status": "OK_EXIT",
                "verified_at": verified_at,
                "guard_name": clean_guard,
                "scan_count": 1,
                "message": "مسموح بالخروج — تم تأكيد خروج الباب وقفل البون بنجاح.",
            }
        except Exception as exc:
            conn.rollback()
            logger.error("verify_and_consume_gate_pass failed: %s", exc, exc_info=True)
            return {"status": "ERROR", "message": f"خطأ أثناء التحقق: {exc}"}
        finally:
            cur.close()


def list_recent_gate_exits(db: Any, limit: int = 12) -> List[Dict[str, Any]]:
    """Return latest exits verified at the door gate."""
    ensure_gate_exit_schema(db)
    rows: List[Dict[str, Any]] = []
    try:
        with db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute(
                    """
                    SELECT
                        deb.Exit_Bond_Number,
                        deb.Security_Gate_Pass_Barcode,
                        deb.Security_Verification_Timestamp,
                        deb.Gate_Guard_Name,
                        deb.Gate_Scan_Count,
                        deb.Transporter_Name,
                        co.Order_Number,
                        COALESCE(c.Client_Name, 'زبون عابر') AS Client_Name
                    FROM Delivery_Exit_Bonds deb
                    LEFT JOIN Sales_Orders_Theoretical co ON co.Order_ID = deb.Order_ID
                    LEFT JOIN Clients c ON c.Client_ID = co.Client_ID
                    WHERE deb.Security_Officer_Verified = 1
                    ORDER BY deb.Security_Verification_Timestamp DESC
                    LIMIT %s
                    """,
                    (int(max(1, min(limit, 50))),),
                )
                for r in cur.fetchall():
                    rows.append(
                        {
                            "exit_bond_number": str(r.get("Exit_Bond_Number") or ""),
                            "gate_pass": str(r.get("Security_Gate_Pass_Barcode") or ""),
                            "order_number": str(r.get("Order_Number") or ""),
                            "client_name": str(r.get("Client_Name") or ""),
                            "transporter_name": str(r.get("Transporter_Name") or ""),
                            "verified_at": str(r.get("Security_Verification_Timestamp") or "")[:19],
                            "guard_name": str(r.get("Gate_Guard_Name") or "—"),
                            "scan_count": int(r.get("Gate_Scan_Count") or 1),
                        }
                    )
            finally:
                cur.close()
    except Exception as exc:
        logger.warning("list_recent_gate_exits error: %s", exc)
    return rows


def list_exit_bonds_by_date(db: Any, target_date: str) -> List[Dict[str, Any]]:
    """Return all Bons de Sortie issued on `target_date` ('YYYY-MM-DD') with item summary."""
    ensure_gate_exit_schema(db)
    date_str = str(target_date or "").strip()[:10]
    if not date_str:
        from datetime import date as _date

        date_str = _date.today().isoformat()

    rows: List[Dict[str, Any]] = []
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """
                SELECT
                    deb.Exit_Bond_ID,
                    deb.Exit_Bond_Number,
                    deb.Order_ID,
                    deb.Security_Gate_Pass_Barcode,
                    deb.Exit_Timestamp,
                    deb.Exit_Status,
                    deb.Transporter_Name,
                    deb.Security_Officer_Verified,
                    deb.Security_Verification_Timestamp,
                    deb.Gate_Guard_Name,
                    COALESCE(deb.Depot_Returned, 0) AS Depot_Returned,
                    deb.Depot_Returned_At,
                    deb.Depot_Return_Reason,
                    COALESCE(deb.Depot_Returned_Qty, 0) AS Depot_Returned_Qty,
                    co.Order_Number,
                    co.Delivery_Mode,
                    COALESCE(c.Client_Name, 'زبون عابر') AS Client_Name,
                    COALESCE(NULLIF(TRIM(u.Full_Name), ''), u.Username, '—') AS Storekeeper_Name,
                    COALESCE(
                        NULLIF((
                            SELECT COUNT(*)
                            FROM Delivery_Exit_Serials des
                            WHERE des.Exit_Bond_ID = deb.Exit_Bond_ID
                        ), 0),
                        (
                            SELECT COALESCE(SUM(COALESCE(NULLIF(l.Quantity_Dispatched, 0), l.Quantity_Ordered, 0)), 0)
                            FROM Sales_Order_Lines_Theoretical l
                            WHERE l.Order_ID = deb.Order_ID
                        )
                    ) AS Scanned_Qty,
                    COALESCE(
                        NULLIF((
                            SELECT GROUP_CONCAT(DISTINCT pm.Product_Name SEPARATOR ' • ')
                            FROM Delivery_Exit_Serials des
                            LEFT JOIN Products_Master pm ON pm.Product_ID = des.Product_ID
                            WHERE des.Exit_Bond_ID = deb.Exit_Bond_ID
                        ), ''),
                        (
                            SELECT GROUP_CONCAT(DISTINCT pm.Product_Name SEPARATOR ' • ')
                            FROM Sales_Order_Lines_Theoretical l
                            LEFT JOIN Products_Master pm ON pm.Product_ID = l.Product_ID
                            WHERE l.Order_ID = deb.Order_ID
                        )
                    ) AS Items_Summary
                FROM Delivery_Exit_Bonds deb
                LEFT JOIN Sales_Orders_Theoretical co ON co.Order_ID = deb.Order_ID
                LEFT JOIN Clients c ON c.Client_ID = co.Client_ID
                LEFT JOIN Users u ON u.User_ID = deb.Storekeeper_User_ID
                WHERE DATE(deb.Exit_Timestamp) = %s
                ORDER BY deb.Exit_Timestamp DESC, deb.Exit_Bond_ID DESC
                """,
                (date_str,),
            )
            for r in cur.fetchall():
                ts_raw = str(r.get("Exit_Timestamp") or "")
                rows.append(
                    {
                        "exit_bond_id": int(r.get("Exit_Bond_ID") or 0),
                        "exit_bond_number": str(r.get("Exit_Bond_Number") or ""),
                        "order_id": int(r.get("Order_ID") or 0),
                        "order_number": str(r.get("Order_Number") or ""),
                        "gate_pass": str(r.get("Security_Gate_Pass_Barcode") or ""),
                        "exit_time": ts_raw[11:19] if len(ts_raw) >= 19 else ts_raw,
                        "exit_timestamp": ts_raw[:19],
                        "exit_status": str(r.get("Exit_Status") or "").upper(),
                        "delivery_mode": str(r.get("Delivery_Mode") or "").upper(),
                        "transporter_name": str(r.get("Transporter_Name") or "").strip(),
                        "client_name": str(r.get("Client_Name") or "زبون عابر"),
                        "storekeeper_name": str(r.get("Storekeeper_Name") or "—"),
                        "scanned_qty": int(r.get("Scanned_Qty") or 0),
                        "items_summary": str(r.get("Items_Summary") or "").strip(),
                        "gate_verified": int(r.get("Security_Officer_Verified") or 0) == 1,
                        "gate_guard_name": str(r.get("Gate_Guard_Name") or "").strip(),
                        "depot_returned": int(r.get("Depot_Returned") or 0) == 1,
                        "depot_returned_at": str(r.get("Depot_Returned_At") or "")[:19],
                        "depot_return_reason": str(r.get("Depot_Return_Reason") or "").strip(),
                        "depot_returned_qty": int(r.get("Depot_Returned_Qty") or 0),
                    }
                )
        finally:
            cur.close()
    return rows


def record_driver_return_to_depot(
    db: Any,
    *,
    order_id: int,
    returned_qty: int,
    expected_qty: int,
    reason: str,
    user_id: Optional[int] = None,
    user_name: str = "",
) -> Dict[str, Any]:
    """
    Lock the latest active `Delivery_Exit_Bonds` (`BS #1`) as `Depot_Returned = 1`,
    tag the order `[RETOUR_MAGASIN]`, and log full trace in `money_audit_trail`.
    Does NOT cancel the order or alter money; leaves items reserved for rescheduling (`BS #2`).
    """
    ensure_gate_exit_schema(db)
    from datetime import datetime as _dt
    import re as _re

    oid = int(order_id)
    r_qty = max(0, int(returned_qty))
    e_qty = max(0, int(expected_qty))
    clean_reason = str(reason or "").strip() or "عودة للديبو"
    actor = str(user_name or "").strip() or "مسؤول المخزن"
    now_str = _dt.now().strftime("%Y-%m-%d %H:%M")

    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """
                SELECT deb.Exit_Bond_ID, deb.Exit_Bond_Number, deb.Transporter_Name,
                       co.Order_Number, co.Delivery_Notes
                FROM Delivery_Exit_Bonds deb
                JOIN Sales_Orders_Theoretical co ON co.Order_ID = deb.Order_ID
                WHERE deb.Order_ID = %s AND deb.Exit_Status != 'CANCELLED'
                ORDER BY deb.Exit_Bond_ID DESC
                LIMIT 1
                FOR UPDATE
                """,
                (oid,),
            )
            row = cur.fetchone()
            if not row:
                return {"success": False, "message": "لم يُعثر على وصل خروج (BS) نشط لهذا البون."}

            exit_id = int(row["Exit_Bond_ID"])
            bs_num = str(row.get("Exit_Bond_Number") or "")
            ord_num = str(row.get("Order_Number") or f"#{oid}")
            prev_driver = str(row.get("Transporter_Name") or "—")

            cur.execute(
                """
                UPDATE Delivery_Exit_Bonds
                SET Depot_Returned = 1,
                    Depot_Returned_At = NOW(),
                    Depot_Return_Reason = %s,
                    Depot_Returned_Qty = %s
                WHERE Exit_Bond_ID = %s
                """,
                (clean_reason[:255], r_qty, exit_id),
            )

            # Remove any old [RETOUR_MAGASIN] line and append fresh one
            old_notes = str(row.get("Delivery_Notes") or "")
            cleaned = "\n".join(
                ln for ln in old_notes.splitlines() if "[RETOUR_MAGASIN]" not in ln
            ).strip()
            missing_note = f" | ناقص: {e_qty - r_qty}" if r_qty < e_qty else ""
            tag = f"[RETOUR_MAGASIN] {now_str} — {bs_num} ({r_qty}/{e_qty}) — {clean_reason}{missing_note}"
            new_notes = f"{cleaned}\n{tag}".strip() if cleaned else tag

            cur.execute(
                "UPDATE Sales_Orders_Theoretical SET Delivery_Notes = %s WHERE Order_ID = %s",
                (new_notes, oid),
            )
            conn.commit()
        finally:
            cur.close()

    is_short = r_qty < e_qty
    _log_gate_audit(
        db,
        event_type="DEPOT_RETURN_SHORT" if is_short else "DEPOT_RETURN",
        severity="CRITICAL" if is_short else "INFO",
        exit_bond_number=bs_num,
        details=(
            f"عودة السائق للديبو: {bs_num} (البون {ord_num}) | السائق: {prev_driver} | "
            f"الراجع: {r_qty}/{e_qty} | السبب: {clean_reason}"
            + (" | ⚠️ نقص في العدد الراجع!" if is_short else "")
        ),
        actor_name=actor,
    )
    return {
        "success": True,
        "exit_bond_id": exit_id,
        "exit_bond_number": bs_num,
        "order_number": ord_num,
        "returned_qty": r_qty,
        "expected_qty": e_qty,
        "is_short": is_short,
        "prev_driver": prev_driver,
    }

