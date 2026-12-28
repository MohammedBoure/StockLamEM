# -*- coding: utf-8 -*-
"""
Unified read-only Bon d'Entrée (Supplier + Warehouse BL) trace helper.

Combines:
  - Supplier receptions saved in `Achats & Entrées` (`reception_log` + `reception_details`)
  - Validated warehouse transfers (`warehouse_pickup_slips` with `Status = 'ARRIVED'`)

Deduplicates cleanly by `BL` reference so a warehouse arrival that also creates
a `reception_log` record appears ONCE, enriched with its `Slip_Ref` (`WS-...`),
source label (`ETS Kenioua` / `Magasin Jijel`), and `Driver_Name`.

Strictly READ-ONLY — never mutates stock or cash totals.
"""

from __future__ import annotations

import json
import logging
from contextlib import contextmanager, nullcontext
from datetime import date, datetime
from typing import Any, Dict, List, Optional

logger = logging.getLogger("StockLam.ReceptionTrace")


@contextmanager
def _open_conn(data_manager: Any = None, db: Any = None):
    db_obj = db or (getattr(data_manager, "db", None) if data_manager is not None else None)
    if db_obj is None:
        yield None
        return
    if hasattr(db_obj, "get_db_connection"):
        with db_obj.get_db_connection() as conn:
            yield conn
        return
    if hasattr(db_obj, "get_connection"):
        conn = db_obj.get_connection()
        try:
            yield conn
        finally:
            try:
                conn.close()
            except Exception:
                pass
        return
    yield None


def _fmt_dt(val: Any) -> tuple[str, str]:
    if isinstance(val, datetime):
        return val.strftime("%Y-%m-%d"), val.strftime("%Y-%m-%d %H:%M")
    if isinstance(val, date):
        s = val.isoformat()
        return s, s
    s = str(val or "").strip()
    return s[:10], s[:16]


def _source_display(source_code: str, fallback: str = "") -> str:
    code = str(source_code or "").strip().upper()
    if code in ("KENIOUA", "ETS_KENIOUA"):
        return "ETS Kenioua"
    if code in ("JIJEL", "MAGASIN_JIJEL"):
        return "Magasin Jijel"
    return fallback or source_code or "Dépôt"


def fetch_recent_reception_traces(
    data_manager: Any = None,
    db: Any = None,
    limit: int = 60,
    only_today: bool = False,
    entry_source: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Return deduplicated read-only Bon d'Entrée traces from BOTH
    `reception_log` (suppliers) and `warehouse_pickup_slips` (`Status = 'ARRIVED'`).
    """
    cur = None
    try:
        with _open_conn(data_manager=data_manager, db=db) as conn:
            if conn is None:
                return []
            cur = conn.cursor(dictionary=True)

        # 1. Load ARRIVED warehouse slips so we can enrich & deduplicate cleanly
        slips_by_bl: Dict[str, Dict[str, Any]] = {}
        all_arrived_slips: List[Dict[str, Any]] = []
        try:
            wh_where = "WHERE Status = 'ARRIVED' AND DATE(COALESCE(Updated_At, Created_At)) = CURDATE()" if only_today else "WHERE Status = 'ARRIVED'"
            cur.execute(
                f"""
                SELECT
                    Slip_ID, Slip_Ref, Source_Code, Driver_Name, Items_JSON,
                    Notes, Is_Urgent, Warehouse_BL_Ref, Status, Created_By,
                    Created_At, Updated_At
                FROM warehouse_pickup_slips
                {wh_where}
                ORDER BY COALESCE(Updated_At, Created_At) DESC, Slip_ID DESC
                LIMIT %s
                """,
                (int(limit),),
            )
            for s in cur.fetchall() or []:
                all_arrived_slips.append(s)
                bl_key = str(s.get("Warehouse_BL_Ref") or "").strip().lower()
                if bl_key:
                    slips_by_bl[bl_key] = s
        except Exception as wh_err:
            logger.debug("warehouse_pickup_slips read skipped: %s", wh_err)

        # 2. Load supplier & warehouse records from reception_log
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
                COALESCE(SUM(ib.Quantity_Initial), 0) AS Total_Qty,
                COUNT(ib.Batch_ID) AS Line_Count
            FROM reception_log rl
            LEFT JOIN suppliers s ON s.Supplier_ID = rl.Supplier_ID
            LEFT JOIN inventory_batches ib ON ib.BR_ID = rl.BR_ID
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

        br_ids = [int(r["BR_ID"]) for r in rows if r.get("BR_ID") is not None]
        items_by_br: Dict[int, List[Dict[str, Any]]] = {}
        if br_ids:
            ph = ",".join(["%s"] * len(br_ids))
            cur.execute(
                f"""
                SELECT
                    ib.BR_ID,
                    ib.Product_ID,
                    COALESCE(p.Product_Name, CONCAT('Produit #', ib.Product_ID)) AS Product_Name,
                    COALESCE(NULLIF(TRIM(ib.Ref_Code), ''), p.Manuf_Cat_No, p.Barcode, '') AS Reference,
                    COALESCE(ib.Quantity_Initial, 0) AS Qty_Received,
                    COALESCE(ib.Unit_Price_Received, 0) AS Unit_Price_Received,
                    COALESCE(NULLIF(TRIM(ib.Reception_Note), ''), ib.Batch_Observation, '') AS Line_Note
                FROM inventory_batches ib
                LEFT JOIN products_master p ON p.Product_ID = ib.Product_ID
                WHERE ib.BR_ID IN ({ph})
                ORDER BY ib.Batch_ID ASC
                """,
                tuple(br_ids),
            )
            for d in cur.fetchall() or []:
                bid = int(d["BR_ID"])
                items_by_br.setdefault(bid, []).append(d)

        today_str = date.today().isoformat()
        matched_slip_ids = set()
        results: List[Dict[str, Any]] = []

        for r in rows:
            bid = int(r["BR_ID"])
            bl_ref = str(r.get("Supplier_BL_Ref") or r.get("Supplier_Invoice_Ref") or "").strip()
            rec_date_str, rec_dt_display = _fmt_dt(r.get("Reception_Date"))
            sup_name = str(r.get("Supplier_Name") or "Fournisseur").strip()

            # Check if this reception_log row came from a validated warehouse slip
            slip = slips_by_bl.get(bl_ref.lower()) if bl_ref else None
            is_warehouse = slip is not None or sup_name.lower() in ("ets kenioua", "magasin jijel")
            if slip is not None:
                matched_slip_ids.add(int(slip["Slip_ID"]))

            e_source = "WAREHOUSE" if is_warehouse else "SUPPLIER"
            slip_ref = str(slip.get("Slip_Ref") or "").strip() if slip else ""
            driver_name = str(slip.get("Driver_Name") or "").strip() if slip else ""
            if slip is not None:
                sup_name = _source_display(str(slip.get("Source_Code") or ""), sup_name)

            items = items_by_br.get(bid, [])
            summary_parts = [
                f"{it.get('Product_Name')} ×{int(float(it.get('Qty_Received') or 0))}"
                for it in items[:4]
            ]
            if len(items) > 4:
                summary_parts.append(f"+{len(items) - 4}")
            items_summary = " • ".join(summary_parts) if summary_parts else "—"

            prefix = slip_ref or f"BE-{bid:04d}"
            order_num = f"{prefix}" + (f" (BL {bl_ref})" if bl_ref else "")

            results.append(
                {
                    "is_entry_trace": True,
                    "Entry_Source": e_source,
                    "Order_ID": -bid,  # Negative ID avoids collision with sales orders
                    "BR_ID": bid,
                    "Slip_ID": int(slip["Slip_ID"]) if slip else None,
                    "Slip_Ref": slip_ref,
                    "PO_ID": r.get("PO_ID"),
                    "Order_Number": order_num,
                    "Supplier_BL_Ref": bl_ref,
                    "Supplier_Invoice_Ref": str(r.get("Supplier_Invoice_Ref") or "").strip(),
                    "Bond_Type": "BON_ENTREE",
                    "Client_Name": sup_name,
                    "Supplier_Name": sup_name,
                    "Driver_Name": driver_name,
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
                    "Received_By": str(r.get("Received_By") or driver_name or "").strip(),
                    "Variance_Notes": str(r.get("Variance_Notes") or (slip.get("Notes") if slip else "") or "").strip(),
                    "Items": items,
                    "Items_Summary": items_summary,
                }
            )

        # 3. Add any ARRIVED warehouse slips that don't have a matching reception_log row
        for s in all_arrived_slips:
            sid = int(s["Slip_ID"])
            if sid in matched_slip_ids:
                continue
            raw_items = []
            try:
                parsed = json.loads(str(s.get("Items_JSON") or "[]"))
                if isinstance(parsed, list):
                    raw_items = parsed
            except Exception:
                raw_items = []

            norm_items: List[Dict[str, Any]] = []
            tot_q = 0
            for it in raw_items:
                q = int(float(it.get("qty_received") or it.get("qty") or 0))
                tot_q += max(0, q)
                norm_items.append(
                    {
                        "Product_ID": it.get("product_id"),
                        "Product_Name": str(it.get("name") or it.get("product_name") or f"Produit #{it.get('product_id') or ''}"),
                        "Reference": str(it.get("ref") or it.get("reference") or ""),
                        "Qty_Received": q,
                        "Line_Note": str(it.get("note") or ""),
                    }
                )
            summary_parts = [f"{x['Product_Name']} ×{x['Qty_Received']}" for x in norm_items[:4]]
            if len(norm_items) > 4:
                summary_parts.append(f"+{len(norm_items) - 4}")

            rec_date_str, rec_dt_display = _fmt_dt(s.get("Updated_At") or s.get("Created_At"))
            bl_ref = str(s.get("Warehouse_BL_Ref") or "").strip()
            slip_ref = str(s.get("Slip_Ref") or f"WS-{sid:04d}").strip()
            sup_name = _source_display(str(s.get("Source_Code") or ""))
            driver_name = str(s.get("Driver_Name") or "").strip()

            results.append(
                {
                    "is_entry_trace": True,
                    "Entry_Source": "WAREHOUSE",
                    "Order_ID": -(100000 + sid),
                    "BR_ID": None,
                    "Slip_ID": sid,
                    "Slip_Ref": slip_ref,
                    "PO_ID": None,
                    "Order_Number": f"{slip_ref}" + (f" (BL {bl_ref})" if bl_ref else ""),
                    "Supplier_BL_Ref": bl_ref,
                    "Supplier_Invoice_Ref": "",
                    "Bond_Type": "BON_ENTREE",
                    "Client_Name": sup_name,
                    "Supplier_Name": sup_name,
                    "Driver_Name": driver_name,
                    "Total_Amount_TTC": 0.0,
                    "Amount_Paid": 0.0,
                    "Amount_Remaining_Credit": 0.0,
                    "Status": "BON_ENTREE_TRACE",
                    "Reception_Date": rec_dt_display,
                    "Order_Date": rec_dt_display,
                    "Created_At": rec_dt_display,
                    "Is_Today": rec_date_str == today_str,
                    "Total_Qty": tot_q,
                    "Line_Count": len(norm_items),
                    "Received_By": driver_name,
                    "Variance_Notes": str(s.get("Notes") or "").strip(),
                    "Items": norm_items,
                    "Items_Summary": " • ".join(summary_parts) if summary_parts else "—",
                }
            )

        # Sort merged results newest first
        results.sort(key=lambda x: str(x.get("Reception_Date") or ""), reverse=True)

        if entry_source in ("SUPPLIER", "WAREHOUSE"):
            results = [r for r in results if r.get("Entry_Source") == entry_source]

        return results[: int(limit)]
    except Exception as exc:
        logger.debug("fetch_recent_reception_traces skipped: %s", exc)
        return []
    finally:
        if cur is not None:
            try:
                cur.close()
            except Exception:
                pass


def count_today_receptions(data_manager: Any = None, db: Any = None) -> int:
    """Count total deduplicated goods entries today (suppliers + arrived warehouse slips)."""
    rows = fetch_recent_reception_traces(
        data_manager=data_manager,
        db=db,
        limit=200,
        only_today=True,
    )
    return len(rows)
