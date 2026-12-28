# -*- coding: utf-8 -*-
"""
Read-only Bon d'Entrée (Reception + BL) trace helper.

Provides a lightweight, zero-mutation view of receptions saved in
`Achats & Entrées` (`reception_log` + `reception_details`) so both
`La Caisse → Les bons récents` and `Gestion Magasin` can display them
strictly as informational traces (never touching stock or cash totals).
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any, Dict, List, Optional

logger = logging.getLogger("StockLam.ReceptionTrace")


def _extract_conn(data_manager: Any = None, db: Any = None):
    db_obj = db or (getattr(data_manager, "db", None) if data_manager is not None else None)
    if db_obj is None:
        return None
    if hasattr(db_obj, "get_connection"):
        return db_obj.get_connection()
    return None


def fetch_recent_reception_traces(
    data_manager: Any = None,
    db: Any = None,
    limit: int = 40,
    only_today: bool = False,
) -> List[Dict[str, Any]]:
    """Return read-only Bon d'Entrée traces from `reception_log` with item summaries."""
    conn = _extract_conn(data_manager=data_manager, db=db)
    if conn is None:
        return []
    cur = None
    try:
        cur = conn.cursor(dictionary=True)
        where_sql = "WHERE DATE(rl.Reception_Date) = CURDATE()" if only_today else ""
        cur.execute(
            f"""
            SELECT
                rl.BR_ID,
                rl.PO_ID,
                rl.Supplier_BL_Ref,
                rl.Supplier_Invoice_Ref,
                rl.Document_Type,
                rl.Reception_Date,
                rl.Supplier_ID,
                COALESCE(NULLIF(TRIM(s.Supplier_Name), ''), 'Fournisseur') AS Supplier_Name,
                COALESCE(rl.Invoice_Total_TTC, 0) AS Invoice_Total_TTC,
                COALESCE(rl.Status, '') AS Status,
                COALESCE(rl.Received_By, '') AS Received_By,
                COALESCE(rl.Variance_Notes, '') AS Variance_Notes,
                COALESCE(SUM(rd.Qty_Received), 0) AS Total_Qty,
                COUNT(rd.Detail_ID) AS Line_Count
            FROM reception_log rl
            LEFT JOIN suppliers s ON s.Supplier_ID = rl.Supplier_ID
            LEFT JOIN reception_details rd ON rd.BR_ID = rl.BR_ID
            {where_sql}
            GROUP BY
                rl.BR_ID, rl.PO_ID, rl.Supplier_BL_Ref, rl.Supplier_Invoice_Ref,
                rl.Document_Type, rl.Reception_Date, rl.Supplier_ID, s.Supplier_Name,
                rl.Invoice_Total_TTC, rl.Status, rl.Received_By, rl.Variance_Notes
            ORDER BY rl.Reception_Date DESC, rl.BR_ID DESC
            LIMIT %s
            """,
            (int(limit),),
        )
        rows = list(cur.fetchall() or [])
        if not rows:
            return []

        br_ids = [int(r["BR_ID"]) for r in rows if r.get("BR_ID") is not None]
        items_by_br: Dict[int, List[Dict[str, Any]]] = {}
        if br_ids:
            ph = ",".join(["%s"] * len(br_ids))
            cur.execute(
                f"""
                SELECT
                    rd.BR_ID,
                    rd.Product_ID,
                    COALESCE(p.Product_Name, CONCAT('Produit #', rd.Product_ID)) AS Product_Name,
                    COALESCE(p.Reference, '') AS Reference,
                    COALESCE(rd.Qty_Received, 0) AS Qty_Received,
                    COALESCE(rd.Unit_Price_Received, 0) AS Unit_Price_Received,
                    COALESCE(rd.Line_Note, '') AS Line_Note
                FROM reception_details rd
                LEFT JOIN products p ON p.Product_ID = rd.Product_ID
                WHERE rd.BR_ID IN ({ph})
                ORDER BY rd.Detail_ID ASC
                """,
                tuple(br_ids),
            )
            for d in cur.fetchall() or []:
                bid = int(d["BR_ID"])
                items_by_br.setdefault(bid, []).append(d)

        today_str = date.today().isoformat()
        results: List[Dict[str, Any]] = []
        for r in rows:
            bid = int(r["BR_ID"])
            bl_ref = str(r.get("Supplier_BL_Ref") or r.get("Supplier_Invoice_Ref") or "").strip()
            rec_dt = r.get("Reception_Date")
            if isinstance(rec_dt, datetime):
                rec_date_str = rec_dt.strftime("%Y-%m-%d")
                rec_dt_display = rec_dt.strftime("%Y-%m-%d %H:%M")
            elif isinstance(rec_dt, date):
                rec_date_str = rec_dt.isoformat()
                rec_dt_display = rec_date_str
            else:
                rec_dt_display = str(rec_dt or "")
                rec_date_str = rec_dt_display[:10]

            items = items_by_br.get(bid, [])
            summary_parts = []
            for it in items[:4]:
                q = int(float(it.get("Qty_Received") or 0))
                summary_parts.append(f"{it.get('Product_Name')} ×{q}")
            if len(items) > 4:
                summary_parts.append(f"+{len(items) - 4}")
            items_summary = " • ".join(summary_parts) if summary_parts else "—"

            results.append(
                {
                    "is_entry_trace": True,
                    "Order_ID": -bid,  # Negative ID guarantees zero collision with client sales orders
                    "BR_ID": bid,
                    "PO_ID": r.get("PO_ID"),
                    "Order_Number": f"BE-{bid:04d}" + (f" (BL {bl_ref})" if bl_ref else ""),
                    "Supplier_BL_Ref": bl_ref,
                    "Supplier_Invoice_Ref": str(r.get("Supplier_Invoice_Ref") or "").strip(),
                    "Bond_Type": "BON_ENTREE",
                    "Client_Name": str(r.get("Supplier_Name") or "Fournisseur"),
                    "Supplier_Name": str(r.get("Supplier_Name") or "Fournisseur"),
                    "Total_Amount_TTC": float(r.get("Invoice_Total_TTC") or 0.0),
                    "Amount_Paid": 0.0,
                    "Amount_Remaining_Credit": 0.0,
                    "Status": "BON_ENTREE_TRACE",
                    "Reception_Date": rec_dt_display,
                    "Order_Date": rec_dt_display,
                    "Created_At": rec_dt_display,
                    "Is_Today": rec_date_str == today_str,
                    "Total_Qty": int(float(r.get("Total_Qty") or 0)),
                    "Line_Count": int(r.get("Line_Count") or len(items)),
                    "Received_By": str(r.get("Received_By") or "").strip(),
                    "Variance_Notes": str(r.get("Variance_Notes") or "").strip(),
                    "Items": items,
                    "Items_Summary": items_summary,
                }
            )
        return results
    except Exception as exc:
        logger.debug("fetch_recent_reception_traces skipped: %s", exc)
        return []
    finally:
        if cur is not None:
            try:
                cur.close()
            except Exception:
                pass
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def count_today_receptions(data_manager: Any = None, db: Any = None) -> int:
    conn = _extract_conn(data_manager=data_manager, db=db)
    if conn is None:
        return 0
    cur = None
    try:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM reception_log WHERE DATE(Reception_Date) = CURDATE()")
        row = cur.fetchone()
        return int(row[0] or 0) if row else 0
    except Exception:
        return 0
    finally:
        if cur is not None:
            try:
                cur.close()
            except Exception:
                pass
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
