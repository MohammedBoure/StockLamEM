# -*- coding: utf-8 -*-
"""
api/manager_portal.py
=====================
Mobile & Tablet Manager Web Portal / PWA mounted at `/manager` on StockLam's
existing HTTP server (port 8787).

100% isolated from:
  - the sellers' Flutter app (`mobile_inventory_scanner`)
  - the customer QR delivery portal (`/livraison/<token>`)
  - the driver portal (`/driver`)

Security:
  - Admin-only login using StockLam's real `UserManager.authenticate()`.
  - HMAC-SHA256 signed `HttpOnly; SameSite=Lax` session cookie (12h TTL).
  - Non-admin accounts (sellers / storekeepers) are rejected with HTTP 403.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

_DEFAULT_SECRET = "stocklam-manager-portal-v1"
_SESSION_TTL_SEC = 12 * 3600
COOKIE_NAME = "stocklam_mgr_sess"


def _secret() -> bytes:
    return str(os.getenv("MANAGER_PORTAL_SECRET") or os.getenv("INVENTORY_MOBILE_API_TOKEN") or _DEFAULT_SECRET).encode("utf-8")


def make_manager_session_token(user_id: int, username: str) -> str:
    exp = int(time.time()) + _SESSION_TTL_SEC
    payload = f"{int(user_id)}:{str(username)}:{exp}".encode("utf-8")
    sig = hmac.new(_secret(), payload, hashlib.sha256).digest()[:16]
    return base64.urlsafe_b64encode(payload + b"|" + sig).decode("ascii").rstrip("=")


def verify_manager_session_token(token: str) -> Optional[Dict[str, Any]]:
    try:
        tok = str(token or "").strip()
        if not tok:
            return None
        pad = "=" * (-len(tok) % 4)
        raw = base64.urlsafe_b64decode(tok + pad)
        if b"|" not in raw:
            return None
        payload_b, sig = raw.rsplit(b"|", 1)
        expected = hmac.new(_secret(), payload_b, hashlib.sha256).digest()[:16]
        if not hmac.compare_digest(sig, expected):
            return None
        parts = payload_b.decode("utf-8").split(":")
        if len(parts) < 3:
            return None
        exp = int(parts[-1])
        if exp < int(time.time()):
            return None
        return {"user_id": int(parts[0]), "username": ":".join(parts[1:-1]), "exp": exp}
    except Exception:
        return None


def _is_admin_user(user: Dict[str, Any]) -> bool:
    role = str(user.get("Role") or user.get("role") or "").strip().lower()
    if role in ("admin", "administrateur", "owner", "superadmin"):
        return True
    perms_raw = user.get("Permissions") or user.get("permissions") or set()
    if isinstance(perms_raw, str):
        try:
            perms = set(json.loads(perms_raw))
        except Exception:
            perms = set()
    elif isinstance(perms_raw, (list, tuple, set)):
        perms = set(perms_raw)
    else:
        perms = set()
    return ("*" in perms) or ("admin" in perms)


def authenticate_manager(data_manager: Any, username: str, password: str) -> Tuple[int, Dict[str, Any], Optional[str]]:
    users = getattr(data_manager, "users", None)
    if users is None or not hasattr(users, "authenticate"):
        return (503, {"success": False, "error": "خدمة المستخدمين غير متاحة"}, None)
    u = str(username or "").strip()
    p = str(password or "")
    if not u or not p:
        return (400, {"success": False, "error": "أدخل اسم المستخدم وكلمة المرور"}, None)
    user = users.authenticate(u, p)
    if not user:
        return (401, {"success": False, "error": "بيانات الدخول غير صحيحة"}, None)
    if not _is_admin_user(user):
        return (403, {"success": False, "error": "هذه البوابة خاصة بالمدير فقط (Admin)"}, None)
    uid = int(user.get("User_ID") or 1)
    uname = str(user.get("Username") or u)
    tok = make_manager_session_token(uid, uname)
    return (
        200,
        {"success": True, "user_id": uid, "username": uname, "full_name": str(user.get("Full_Name") or uname)},
        tok,
    )


def _to_float(v: Any) -> float:
    try:
        return float(v or 0.0)
    except Exception:
        return 0.0


def fetch_overview(db: Any) -> Dict[str, Any]:
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """
                SELECT COUNT(*) AS cnt, COALESCE(SUM(Total_Amount_TTC), 0.00) AS total_ttc
                FROM Sales_Invoices
                WHERE Status != 'Cancelled' AND Invoice_Date = CURDATE()
                """
            )
            sales = cur.fetchone() or {}

            cur.execute(
                """
                SELECT COALESCE(SUM(Expected_Cash), 0.00) AS expected_cash, COUNT(*) AS open_sessions
                FROM POS_Cash_Sessions WHERE LOWER(Status) = 'open'
                """
            )
            caisse = cur.fetchone() or {}

            cur.execute(
                """
                SELECT
                    SUM(CASE WHEN Status = 'CONFIRMED_PENDING_PAYMENT' THEN 1 ELSE 0 END) AS c_cnt,
                    SUM(CASE WHEN Status IN ('PAID_PENDING_DISPATCH', 'APPROVED_CREDIT_PENDING_DISPATCH',
                                             'APPROVED_LIVRAISON_PENDING_DISPATCH', 'PARTIALLY_DISPATCHED') THEN 1 ELSE 0 END) AS d_cnt
                FROM Sales_Orders_Theoretical
                """
            )
            queues = cur.fetchone() or {}

            cur.execute(
                "SELECT COALESCE(SUM(Current_Debt), 0.00) AS debt, COUNT(*) AS cnt "
                "FROM Clients WHERE COALESCE(Current_Debt, 0) > 0.01"
            )
            debts = cur.fetchone() or {}

            cur.execute(
                "SELECT COALESCE(SUM(Quantity_Current), 0) AS qty, "
                "COALESCE(SUM(Quantity_Current * COALESCE(Unit_Price_Received, 0)), 0) AS val_ht "
                "FROM Inventory_Batches WHERE COALESCE(Quantity_Current, 0) > 0"
            )
            stock = cur.fetchone() or {}

            due_cheques = {"cnt": 0, "total": 0.0}
            try:
                from database.cheque_manager import ensure_cheques_table
                ensure_cheques_table(db)
                cur.execute(
                    "SELECT COUNT(*) AS cnt, COALESCE(SUM(Amount), 0.00) AS total "
                    "FROM Client_Cheques WHERE Status = 'EN_ATTENTE' AND Due_Date <= CURDATE()"
                )
                due_cheques = cur.fetchone() or due_cheques
            except Exception:
                pass

            # 7-day sales chart data
            cur.execute(
                """
                SELECT DATE(Invoice_Date) AS d, COALESCE(SUM(Total_Amount_TTC), 0.00) AS total
                FROM Sales_Invoices
                WHERE Status != 'Cancelled' AND Invoice_Date >= DATE_SUB(CURDATE(), INTERVAL 6 DAY)
                GROUP BY DATE(Invoice_Date)
                ORDER BY d ASC
                """
            )
            sales_map = {str(r["d"])[:10]: _to_float(r["total"]) for r in (cur.fetchall() or [])}
            from datetime import date, timedelta
            sales_7d = []
            for i in range(6, -1, -1):
                ds = (date.today() - timedelta(days=i)).isoformat()
                sales_7d.append({"date": ds, "label": ds[5:], "total": round(sales_map.get(ds, 0.0), 2)})

            # Top 5 selling products (last 30 days)
            top_products: List[Dict[str, Any]] = []
            try:
                cur.execute(
                    """
                    SELECT p.Product_Name,
                           COALESCE(SUM(l.Quantity_Ordered), 0) AS qty,
                           COALESCE(SUM(l.Line_Total_TTC), 0) AS rev
                    FROM Sales_Order_Lines_Theoretical l
                    INNER JOIN Sales_Orders_Theoretical o ON o.Order_ID = l.Order_ID
                    LEFT JOIN Products_Master p ON p.Product_ID = l.Product_ID
                    WHERE o.Status != 'CANCELLED' AND o.Order_Date >= DATE_SUB(NOW(), INTERVAL 30 DAY)
                    GROUP BY l.Product_ID, p.Product_Name
                    ORDER BY qty DESC, rev DESC
                    LIMIT 5
                    """
                )
                for r in (cur.fetchall() or []):
                    top_products.append({
                        "name": str(r.get("Product_Name") or "—"),
                        "qty": int(round(_to_float(r.get("qty")))),
                        "rev": round(_to_float(r.get("rev")), 2),
                    })
            except Exception:
                top_products = []

            return {
                "success": True,
                "sales_today_count": int(sales.get("cnt") or 0),
                "sales_today_ttc": _to_float(sales.get("total_ttc")),
                "open_cash_expected": _to_float(caisse.get("expected_cash")),
                "open_sessions": int(caisse.get("open_sessions") or 0),
                "caisse_pending": int(queues.get("c_cnt") or 0),
                "dispatch_pending": int(queues.get("d_cnt") or 0),
                "clients_debt_total": _to_float(debts.get("debt")),
                "clients_debt_count": int(debts.get("cnt") or 0),
                "stock_qty": _to_float(stock.get("qty")),
                "stock_value_ht": _to_float(stock.get("val_ht")),
                "due_cheques_count": int(due_cheques.get("cnt") or 0),
                "due_cheques_total": _to_float(due_cheques.get("total")),
                "sales_7d": sales_7d,
                "top_products": top_products,
            }
        finally:
            cur.close()


def fetch_inventory(db: Any, query: str = "", mode: str = "all") -> List[Dict[str, Any]]:
    q = str(query or "").strip()
    where = ["1=1"]
    params: List[Any] = []
    if q:
        like = f"%{q}%"
        where.append("(p.Product_Name LIKE %s OR COALESCE(p.Barcode,'') LIKE %s OR COALESCE(p.Manuf_Cat_No,'') LIKE %s)")
        params.extend([like, like, like])
    having = ""
    if mode == "low":
        having = "HAVING stock_qty > 0 AND stock_qty <= 2"
    elif mode == "out":
        having = "HAVING stock_qty <= 0"
    elif mode == "1":
        having = "HAVING stock_qty <= 2"
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                f"""
                SELECT p.Product_ID, p.Product_Name, COALESCE(p.Barcode, '') AS Barcode,
                       COALESCE(p.Manuf_Cat_No, '') AS Primary_Ref,
                       COALESCE(SUM(CASE WHEN b.Quantity_Current > 0 THEN b.Quantity_Current ELSE 0 END), 0) AS stock_qty,
                       COALESCE(MAX(b.Selling_Price_HT), p.Default_Selling_Price_HT, 0) AS price_ht,
                       COALESCE(MAX(CASE WHEN b.Quantity_Current > 0 THEN b.Unit_Price_Received ELSE NULL END), 0) AS cost_ht,
                       COALESCE(p.Selling_TVA_Percent, 19.0) AS tax_rate
                FROM Products_Master p
                LEFT JOIN Inventory_Batches b ON b.Product_ID = p.Product_ID
                WHERE {' AND '.join(where)}
                GROUP BY p.Product_ID, p.Product_Name, p.Barcode, p.Manuf_Cat_No, p.Default_Selling_Price_HT, p.Selling_TVA_Percent
                {having}
                ORDER BY stock_qty ASC, p.Product_Name ASC
                LIMIT 100
                """,
                tuple(params),
            )
            rows = cur.fetchall() or []
            for r in rows:
                ht = _to_float(r.get("price_ht"))
                cost = _to_float(r.get("cost_ht"))
                tax = _to_float(r.get("tax_rate") or 19.0)
                r["stock_qty"] = _to_float(r.get("stock_qty"))
                r["price_ht"] = round(ht, 2)
                r["cost_ht"] = round(cost, 2)
                r["price_ttc"] = round(ht * (1.0 + tax / 100.0), 2)
                r["margin_pct"] = round(((ht - cost) / cost) * 100.0, 1) if (cost > 0 and ht > 0) else None
            return rows
        finally:
            cur.close()


def update_product_selling_price(db: Any, product_id: int, new_price_ttc: float) -> Tuple[int, Dict[str, Any]]:
    ttc = round(_to_float(new_price_ttc), 2)
    if ttc <= 0:
        return (400, {"success": False, "error": "أدخل سعراً صحيحاً أكبر من 0"})
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute("SELECT Product_ID, COALESCE(Selling_TVA_Percent, 19.0) AS tax FROM Products_Master WHERE Product_ID = %s", (int(product_id),))
            prow = cur.fetchone()
            if not prow:
                return (404, {"success": False, "error": "المنتوج غير موجود"})
            tax = _to_float(prow.get("tax") or 19.0)
            ht = round(ttc / (1.0 + tax / 100.0), 2)
            cur.execute("UPDATE Products_Master SET Default_Selling_Price_HT = %s WHERE Product_ID = %s", (ht, int(product_id)))
            cur.execute("UPDATE Inventory_Batches SET Selling_Price_HT = %s WHERE Product_ID = %s AND COALESCE(Quantity_Current,0) > 0", (ht, int(product_id)))
            conn.commit()
            return (200, {"success": True, "product_id": int(product_id), "price_ht": ht, "price_ttc": ttc})
        finally:
            cur.close()


def fetch_bon_detail(db: Any, order_id: int) -> Optional[Dict[str, Any]]:
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """
                SELECT o.Order_ID, o.Order_Number, o.Bond_Type, o.Status, o.Delivery_Mode,
                       o.Delivery_Address, o.Delivery_Phone, o.Delivery_Notes,
                       o.Total_Amount_TTC, DATE_FORMAT(o.Order_Date, '%Y-%m-%d %H:%i') AS Order_Date,
                       COALESCE(c.Client_Name, '—') AS Client_Name, COALESCE(c.Phone, '') AS Client_Phone,
                       (SELECT si.Amount_Remaining_Credit FROM Sales_Invoices si WHERE si.Order_ID = o.Order_ID ORDER BY si.Invoice_ID DESC LIMIT 1) AS rem_due
                FROM Sales_Orders_Theoretical o
                LEFT JOIN Clients c ON c.Client_ID = o.Client_ID
                WHERE o.Order_ID = %s
                """,
                (int(order_id),),
            )
            order = cur.fetchone()
            if not order:
                return None
            cur.execute(
                """
                SELECT l.Quantity_Ordered, l.Unit_Price_TTC, l.Line_Total_TTC,
                       COALESCE(p.Product_Name, CONCAT('Produit #', l.Product_ID)) AS Product_Name
                FROM Sales_Order_Lines_Theoretical l
                LEFT JOIN Products_Master p ON p.Product_ID = l.Product_ID
                WHERE l.Order_ID = %s ORDER BY l.Line_ID ASC
                """,
                (int(order_id),),
            )
            lines = cur.fetchall() or []
            for ln in lines:
                ln["Quantity_Ordered"] = int(ln.get("Quantity_Ordered") or 1)
                ln["Unit_Price_TTC"] = _to_float(ln.get("Unit_Price_TTC"))
                ln["Line_Total_TTC"] = _to_float(ln.get("Line_Total_TTC"))
            tot_ttc = _to_float(order.get("Total_Amount_TTC"))
            order["Total_Amount_TTC"] = tot_ttc
            st_up = str(order.get("Status") or "").upper()
            raw_rem = order.get("rem_due")
            if raw_rem is None:
                order["rem_due"] = 0.0 if st_up == "CANCELLED" else tot_ttc
            else:
                order["rem_due"] = _to_float(raw_rem)
            order["paid"] = max(0.0, round(tot_ttc - order["rem_due"], 2))
            order["lines"] = lines
            return order
        finally:
            cur.close()


def fetch_rh_and_routes(db: Any) -> Dict[str, Any]:
    employees: List[Dict[str, Any]] = []
    routes: List[Dict[str, Any]] = []
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            try:
                cur.execute(
                    """
                    SELECT e.Employee_ID, e.Full_Name, e.Job_Title, e.Pay_Type,
                           a.Check_In, a.Check_Out, a.Hours_Worked
                    FROM DRH_Employees e
                    LEFT JOIN DRH_Attendance a ON a.Employee_ID = e.Employee_ID AND a.Work_Date = CURDATE()
                    WHERE e.Is_Active = 1
                    ORDER BY e.Full_Name ASC
                    LIMIT 40
                    """
                )
                for r in (cur.fetchall() or []):
                    employees.append({
                        "name": str(r.get("Full_Name") or ""),
                        "job": str(r.get("Job_Title") or "موظف"),
                        "check_in": str(r.get("Check_In") or "")[:5],
                        "check_out": str(r.get("Check_Out") or "")[:5],
                        "hours": round(_to_float(r.get("Hours_Worked")), 1),
                    })
            except Exception:
                pass
            try:
                cur.execute(
                    """
                    SELECT Route_Code, Corridor_Label, Status, Claimed_By_Name, Driver_Fee_DA, COD_Total_DA
                    FROM Driver_Routes_Board
                    ORDER BY Route_ID DESC LIMIT 10
                    """
                )
                for r in (cur.fetchall() or []):
                    routes.append({
                        "code": str(r.get("Route_Code") or ""),
                        "corridor": str(r.get("Corridor_Label") or ""),
                        "status": str(r.get("Status") or ""),
                        "driver": str(r.get("Claimed_By_Name") or "غير محجوزة"),
                        "fee": _to_float(r.get("Driver_Fee_DA")),
                        "cod": _to_float(r.get("COD_Total_DA")),
                    })
            except Exception:
                pass
        finally:
            cur.close()
    return {"success": True, "employees": employees, "routes": routes}


def fetch_bons(db: Any, query: str = "") -> List[Dict[str, Any]]:
    q = str(query or "").strip()
    where = ["1=1"]
    params: List[Any] = []
    if q:
        like = f"%{q}%"
        where.append("(o.Order_Number LIKE %s OR COALESCE(c.Client_Name,'') LIKE %s)")
        params.extend([like, like])
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                f"""
                SELECT o.Order_ID, o.Order_Number, COALESCE(c.Client_Name, '—') AS Client_Name,
                       o.Bond_Type, o.Status, o.Delivery_Mode, o.Total_Amount_TTC,
                       DATE_FORMAT(o.Order_Date, '%Y-%m-%d %H:%i') AS Order_Date,
                       (SELECT si.Amount_Remaining_Credit FROM Sales_Invoices si
                        WHERE si.Order_ID = o.Order_ID ORDER BY si.Invoice_ID DESC LIMIT 1) AS rem_due
                FROM Sales_Orders_Theoretical o
                LEFT JOIN Clients c ON c.Client_ID = o.Client_ID
                WHERE {' AND '.join(where)}
                ORDER BY o.Order_ID DESC
                LIMIT 50
                """,
                tuple(params),
            )
            rows = cur.fetchall() or []
            for r in rows:
                tot_ttc = _to_float(r.get("Total_Amount_TTC"))
                r["Total_Amount_TTC"] = tot_ttc
                st_up = str(r.get("Status") or "").upper()
                raw_rem = r.get("rem_due")
                if raw_rem is None:
                    r["rem_due"] = 0.0 if st_up == "CANCELLED" else tot_ttc
                else:
                    r["rem_due"] = _to_float(raw_rem)
            return rows
        finally:
            cur.close()


def fetch_clients(db: Any, query: str = "") -> List[Dict[str, Any]]:
    q = str(query or "").strip()
    where = ["1=1"]
    params: List[Any] = []
    if q:
        like = f"%{q}%"
        where.append("(c.Client_Name LIKE %s OR COALESCE(c.Phone,'') LIKE %s)")
        params.extend([like, like])
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                f"""
                SELECT c.Client_ID, c.Client_Name, COALESCE(c.Phone, '') AS Phone,
                       COALESCE(c.Phone_2, '') AS Phone_2,
                       COALESCE(c.City, '') AS City,
                       COALESCE(c.Address, '') AS Address,
                       COALESCE(c.Current_Debt, 0.00) AS Current_Debt,
                       COALESCE(w.Current_Balance, 0.00) AS Wallet_Balance
                FROM Clients c
                LEFT JOIN Client_Wallets w ON w.Client_ID = c.Client_ID
                WHERE {' AND '.join(where)}
                ORDER BY COALESCE(c.Current_Debt, 0) DESC, COALESCE(w.Current_Balance, 0) DESC, c.Client_Name ASC
                LIMIT 80
                """,
                tuple(params),
            )
            rows = cur.fetchall() or []
            for r in rows:
                r["Current_Debt"] = _to_float(r.get("Current_Debt"))
                r["Wallet_Balance"] = _to_float(r.get("Wallet_Balance"))
            return rows
        finally:
            cur.close()


def fetch_cheques(db: Any, status: str = "ALL") -> Dict[str, Any]:
    from database.cheque_manager import ChequeManager
    mgr = ChequeManager(db)
    rows = mgr.list_cheques(status=status)
    for r in rows:
        r["Amount"] = _to_float(r.get("Amount"))
        if r.get("Due_Date") is not None:
            r["Due_Date"] = str(r["Due_Date"])[:10]
        if r.get("Encashed_At") is not None:
            r["Encashed_At"] = str(r["Encashed_At"])[:19]
        if r.get("Created_At") is not None:
            r["Created_At"] = str(r["Created_At"])[:19]
        if r.get("Updated_At") is not None:
            r["Updated_At"] = str(r["Updated_At"])[:19]
    return {"success": True, "summary": mgr.get_summary(), "cheques": rows}


def create_client_quick(db: Any, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Create a new client directly from the Manager mobile POS flow (with Phone_2, City, Address)."""
    name = str((payload or {}).get("client_name") or "").strip()
    phone = str((payload or {}).get("phone") or "").strip()
    phone2 = str((payload or {}).get("phone_2") or "").strip()
    city = str((payload or {}).get("city") or "").strip()
    address = str((payload or {}).get("address") or "").strip()
    if not name:
        return (400, {"success": False, "error": "أدخل اسم الزبون"})
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            if phone:
                cur.execute("SELECT Client_ID, Client_Name, COALESCE(City,'') AS City, COALESCE(Address,'') AS Address FROM Clients WHERE Phone = %s AND Deleted_At IS NULL LIMIT 1", (phone,))
                ex = cur.fetchone()
                if ex:
                    return (200, {"success": True, "already_exists": True, "client_id": int(ex["Client_ID"]), "client_name": ex["Client_Name"], "phone": phone, "phone_2": phone2, "city": ex["City"], "address": ex["Address"]})
            cur.execute(
                """
                INSERT INTO Clients (Client_Name, Phone, Phone_2, City, Address, Credit_Limit, Current_Debt)
                VALUES (%s, %s, %s, %s, %s, 0.00, 0.00)
                """,
                (name, phone or None, phone2 or None, city or None, address or None),
            )
            cid = int(cur.lastrowid)
            cur.execute("UPDATE Clients SET Client_Code = %s WHERE Client_ID = %s", (f"CLI-{cid:04d}", cid))
            conn.commit()
            return (200, {"success": True, "client_id": cid, "client_name": name, "phone": phone, "phone_2": phone2, "city": city, "address": address})
        finally:
            cur.close()


def fetch_jijel_locations() -> Dict[str, Any]:
    from api.customer_delivery_portal import _load_jijel_communes, _TARIFF_RULES
    return {"success": True, "communes": _load_jijel_communes(), "tariffs": _TARIFF_RULES}


def create_remote_pl_bon(data_manager: Any, user_id: int, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Create a full StockLam bon (PC / V / PL, delivery/pickup, urgent, gas type, auto fee) from /manager."""
    bonds = getattr(data_manager, "bonds", None)
    db = getattr(data_manager, "db", None)
    if bonds is None or db is None:
        return (503, {"success": False, "error": "الخدمة غير متاحة حالياً"})
    client_id = int((payload or {}).get("client_id") or 0)
    raw_items = (payload or {}).get("items") or []
    bond_type = str((payload or {}).get("bond_type") or "BON_LIVRAISON").strip().upper()
    if bond_type not in ("BON_C", "BON_VERSEMENT", "BON_LIVRAISON"):
        bond_type = "BON_LIVRAISON"
    d_mode = str((payload or {}).get("delivery_mode") or "WITH_DELIVERY").strip().upper()
    if d_mode not in ("WITH_DELIVERY", "WITHOUT_DELIVERY"):
        d_mode = "WITH_DELIVERY"
    payer = str((payload or {}).get("delivery_cost_payer") or "CLIENT").strip().upper()
    if payer not in ("CLIENT", "MAGASIN"):
        payer = "CLIENT"
    is_urgent = bool((payload or {}).get("is_urgent"))
    gas_type = str((payload or {}).get("gas_type") or "NONE").strip().upper()
    addr = str((payload or {}).get("delivery_address") or "").strip()
    phone = str((payload or {}).get("delivery_phone") or "").strip()
    notes = str((payload or {}).get("delivery_notes") or "").strip()
    custom_fee = (payload or {}).get("transport_fee_da")
    if client_id <= 0:
        return (400, {"success": False, "error": "اختر الزبون أولاً"})
    if not raw_items:
        return (400, {"success": False, "error": "أضف منتوجاً واحداً على الأقل"})

    items: List[Dict[str, Any]] = []
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            for ri in raw_items:
                pid = int(ri.get("product_id") or 0)
                qty = max(1, int(ri.get("quantity") or 1))
                cur.execute(
                    """
                    SELECT p.Product_ID, p.Product_Name,
                           COALESCE(MAX(b.Selling_Price_HT), p.Default_Selling_Price_HT, 0) AS price_ht,
                           COALESCE(p.Selling_TVA_Percent, 19.0) AS tax_rate
                    FROM Products_Master p
                    LEFT JOIN Inventory_Batches b ON b.Product_ID = p.Product_ID
                    WHERE p.Product_ID = %s
                    GROUP BY p.Product_ID, p.Product_Name, p.Default_Selling_Price_HT, p.Selling_TVA_Percent
                    """,
                    (pid,),
                )
                prow = cur.fetchone()
                if not prow:
                    return (400, {"success": False, "error": f"المنتوج #{pid} غير موجود"})
                ht = round(_to_float(prow.get("price_ht")), 2)
                tax = _to_float(prow.get("tax_rate") or 19.0)
                ttc = round(ht * (1.0 + tax / 100.0), 2)
                items.append({
                    "product_id": pid,
                    "quantity": qty,
                    "unit_price_ht": ht,
                    "unit_price_ttc": ttc,
                    "tax_rate": tax,
                })
        finally:
            cur.close()

    tags: List[str] = ["[من المدير — عن بُعد]"]
    if gas_type == "NATUREL":
        tags.append("[BACS_GAZ_NATUREL]")
    elif gas_type == "BOUTEILLE":
        tags.append("[BACS_BOUTEILLE]")
    if d_mode == "WITH_DELIVERY":
        if is_urgent:
            tags.append("[URGENT]")
        if payer == "CLIENT":
            fee_val = 0
            try:
                if custom_fee is not None and str(custom_fee).strip() != "":
                    fee_val = max(0, int(float(custom_fee)))
                elif addr:
                    from api.customer_delivery_portal import _estimate_delivery_tariff
                    sf, uf = _estimate_delivery_tariff(addr, is_urgent=is_urgent)
                    fee_val = int(uf if is_urgent else sf)
            except Exception:
                fee_val = 0
            if fee_val > 0:
                tags.append(f"[TRANSPORT_FEE:{fee_val}]")
    if notes:
        tags.append(notes)
    full_note = " ".join(tags).strip()

    try:
        res = bonds.create_sales_order_draft(
            client_id=client_id,
            order_desk_user_id=int(user_id or 1),
            items=items,
            bond_type=bond_type,
            delivery_mode=d_mode,
            delivery_cost_payer=payer if d_mode == "WITH_DELIVERY" else None,
            delivery_address=addr or None if d_mode == "WITH_DELIVERY" else None,
            delivery_phone=phone or None if d_mode == "WITH_DELIVERY" else None,
            delivery_notes=full_note,
        )
        return (200, {
            "success": True,
            "order_id": res.get("order_id"),
            "order_number": res.get("order_number"),
            "bond_type": bond_type,
            "delivery_mode": d_mode,
            "total_ttc": res.get("total_ttc"),
        })
    except Exception as err:
        return (400, {"success": False, "error": str(err)})


def render_manifest_json() -> str:
    return json.dumps(
        {
            "name": "StockLam المدير",
            "short_name": "StockLam",
            "start_url": "/manager",
            "display": "standalone",
            "background_color": "#0F172A",
            "theme_color": "#0D9488",
            "lang": "ar",
            "dir": "rtl",
        },
        ensure_ascii=False,
    )


def render_manager_html() -> str:
    return r"""<!DOCTYPE html>
<html lang='ar' dir='rtl'>
<head>
<meta charset='utf-8'/>
<meta name='viewport' content='width=device-width, initial-scale=1, maximum-scale=1'/>
<meta name='theme-color' content='#0F172A'/>
<link rel='manifest' href='/manager/manifest.json'/>
<title>StockLam — لوحة المدير التنفيذية</title>
<style>
  :root { --bg:#EEF2F6; --card:#FFFFFF; --ink:#0F172A; --muted:#64748B; --teal:#0D9488; --teal2:#0F766E; --blue:#2563EB; --red:#DC2626; --amber:#D97706; --border:#E2E8F0; }
  * { box-sizing:border-box; -webkit-tap-highlight-color:transparent; }
  body { margin:0; font-family:'Segoe UI',Tahoma,Arial,sans-serif; background:var(--bg); color:var(--ink); padding-bottom:78px; }
  .top { background:linear-gradient(135deg,#0B1120,#0F766E); color:#fff; padding:13px 16px; display:flex; align-items:center; justify-content:space-between; position:sticky; top:0; z-index:20; box-shadow:0 4px 18px rgba(15,23,42,.25); }
  .top h1 { margin:0; font-size:17px; font-weight:900; letter-spacing:-.2px; }
  .top small { display:flex; align-items:center; gap:6px; opacity:.88; font-size:11.5px; margin-top:2px; }
  .live-dot { width:8px; height:8px; border-radius:50%; background:#34D399; display:inline-block; box-shadow:0 0 0 3px rgba(52,211,153,.28); }
  .btn-out { background:rgba(255,255,255,.14); color:#fff; border:1px solid rgba(255,255,255,.28); border-radius:9px; padding:6px 11px; font-weight:700; font-size:12px; cursor:pointer; }
  .wrap { max-width:1040px; margin:0 auto; padding:12px; }
  .login-card { max-width:390px; margin:56px auto; background:#fff; border-radius:18px; padding:26px 22px; box-shadow:0 16px 40px rgba(15,23,42,.14); border:1px solid var(--border); }
  .login-card h2 { margin:0 0 4px; font-size:22px; color:var(--teal2); text-align:center; }
  .login-card p { margin:0 0 18px; font-size:13px; color:var(--muted); text-align:center; }
  .inp { width:100%; padding:11px 12px; border:1.5px solid #CBD5E1; border-radius:11px; font-size:14.5px; margin-bottom:9px; background:#F8FAFC; font-family:inherit; }
  .inp:focus { outline:none; border-color:var(--teal); background:#fff; }
  .btn-pri { width:100%; padding:12px; border:none; border-radius:11px; background:linear-gradient(135deg,#0D9488,#0F766E); color:#fff; font-size:15px; font-weight:900; cursor:pointer; box-shadow:0 4px 12px rgba(13,148,136,.28); }
  .err { color:#B91C1C; font-weight:700; font-size:13px; text-align:center; margin-top:8px; }
  .quick { display:grid; grid-template-columns:repeat(4,1fr); gap:8px; margin-bottom:11px; }
  .qbtn { background:#fff; border:1px solid var(--border); border-radius:12px; padding:10px 4px; text-align:center; font-size:11.5px; font-weight:800; color:var(--ink); cursor:pointer; box-shadow:0 2px 6px rgba(15,23,42,.04); }
  .qbtn span { display:block; font-size:19px; margin-bottom:3px; }
  .qbtn.hot { background:#F0FDFA; border-color:#5EEAD4; color:#0F766E; }
  .grid { display:grid; grid-template-columns:repeat(2,1fr); gap:9px; margin-bottom:11px; }
  @media(min-width:720px){ .grid { grid-template-columns:repeat(3,1fr); } }
  .kpi { background:#fff; border-radius:14px; padding:13px; border:1px solid var(--border); box-shadow:0 2px 8px rgba(15,23,42,.05); }
  .kpi .lbl { font-size:11.8px; color:var(--muted); font-weight:700; }
  .kpi .val { font-size:19.5px; font-weight:900; margin-top:4px; color:var(--ink); }
  .kpi .sub { font-size:11.2px; color:var(--muted); margin-top:2px; }
  .kpi.teal { border-right:4px solid var(--teal); }
  .kpi.blue { border-right:4px solid var(--blue); }
  .kpi.amber { border-right:4px solid var(--amber); background:#FFFBEB; }
  .kpi.red { border-right:4px solid var(--red); background:#FEF2F2; }
  .sec { background:#fff; border-radius:14px; padding:13px; margin-bottom:11px; border:1px solid var(--border); box-shadow:0 2px 8px rgba(15,23,42,.05); }
  .sec h3 { margin:0 0 10px; font-size:14px; font-weight:900; color:var(--ink); display:flex; align-items:center; justify-content:space-between; }
  .bars { display:flex; align-items:flex-end; justify-content:space-between; gap:6px; height:128px; padding-top:16px; border-bottom:1px solid #CBD5E1; }
  .bar-col { flex:1; display:flex; flex-direction:column; align-items:center; justify-content:flex-end; height:100%; }
  .bar-val { font-size:9.5px; font-weight:800; color:#475569; margin-bottom:3px; }
  .bar { width:100%; max-width:34px; border-radius:7px 7px 0 0; background:linear-gradient(180deg,#14B8A6,#0F766E); min-height:4px; }
  .bar.zero { background:#E2E8F0; }
  .bar-lbl { font-size:10px; color:var(--muted); font-weight:700; margin-top:4px; text-align:center; }
  .top-row { display:flex; justify-content:space-between; align-items:center; padding:8px 0; border-bottom:1px solid #F1F5F9; font-size:13px; }
  .top-row:last-child { border-bottom:none; }
  .card { background:#fff; border-radius:13px; padding:12px; margin-bottom:8px; border:1px solid var(--border); box-shadow:0 2px 6px rgba(15,23,42,.04); }
  .row-top { display:flex; justify-content:space-between; align-items:center; gap:8px; }
  .row-title { font-weight:800; font-size:13.8px; color:var(--ink); }
  .row-sub { font-size:12px; color:#475569; margin-top:4px; line-height:1.45; }
  .pill { display:inline-block; padding:3px 9px; border-radius:99px; font-size:11px; font-weight:800; white-space:nowrap; }
  .p-ok { background:#D1FAE5; color:#065F46; } .p-warn { background:#FEF3C7; color:#92400E; }
  .p-red { background:#FEE2E2; color:#991B1B; } .p-blue { background:#DBEAFE; color:#1E40AF; }
  .search-bar { display:flex; gap:6px; margin-bottom:9px; flex-wrap:wrap; align-items:center; }
  .search-bar input { flex:1; min-width:150px; margin:0; }
  .chips { display:flex; gap:6px; overflow-x:auto; padding-bottom:6px; margin-bottom:6px; }
  .chip { padding:6px 12px; border-radius:99px; border:1.5px solid #CBD5E1; background:#fff; font-weight:800; font-size:12px; cursor:pointer; white-space:nowrap; color:#334155; }
  .chip.active { background:#0F172A; color:#fff; border-color:#0F172A; }
  .act-row { display:flex; gap:6px; margin-top:9px; flex-wrap:wrap; }
  .abtn { flex:1; min-width:86px; padding:8px 10px; border:none; border-radius:8px; font-weight:800; font-size:12px; color:#fff; cursor:pointer; text-align:center; text-decoration:none; }
  .a-cash { background:#059669; } .a-bank { background:#2563EB; } .a-rej { background:#DC2626; } .a-wa { background:#16A34A; } .a-prt { background:#0F172A; } .a-edit { background:#0D9488; }
  .detail-box { margin-top:9px; padding:10px; background:#F8FAFC; border:1px solid #CBD5E1; border-radius:10px; font-size:12.5px; }
  .nav { position:fixed; bottom:0; left:0; right:0; background:#fff; border-top:1px solid #CBD5E1; display:flex; justify-content:space-around; padding:6px 2px; z-index:30; box-shadow:0 -3px 14px rgba(15,23,42,.08); }
  .nav button { background:none; border:none; flex:1; display:flex; flex-direction:column; align-items:center; gap:2px; font-size:10.5px; font-weight:800; color:var(--muted); padding:3px 1px; cursor:pointer; }
  .nav button.active { color:var(--teal2); }
  .nav .ico { font-size:18px; line-height:1; }
  .hidden { display:none !important; }
  .empty { text-align:center; padding:26px; color:var(--muted); font-weight:700; }

  .pos-sheet { background:#fff; border:2px solid #0D9488; border-radius:16px; padding:14px; margin-bottom:12px; box-shadow:0 8px 24px rgba(15,23,42,.1); }
  .pos-sec { background:#F8FAFC; border:1px solid #E2E8F0; border-radius:12px; padding:10px; margin-bottom:10px; }
  .pos-sec-t { font-size:12.5px; font-weight:900; color:#0F766E; margin-bottom:7px; display:flex; align-items:center; justify-content:space-between; }
  .seg-grid { display:grid; grid-template-columns:repeat(3,1fr); gap:6px; }
  .seg-grid2 { display:grid; grid-template-columns:repeat(2,1fr); gap:6px; }
  .seg-btn { background:#fff; border:1.5px solid #CBD5E1; border-radius:10px; padding:9px 4px; text-align:center; font-size:12px; font-weight:800; color:#334155; cursor:pointer; }
  .seg-btn span { display:block; font-size:17px; margin-bottom:2px; }
  .seg-btn.active { background:#CCFBF1; border-color:#0D9488; color:#0F766E; box-shadow:0 0 0 2px rgba(13,148,136,.15); }
  .seg-btn.urg.active { background:#FEE2E2; border-color:#DC2626; color:#991B1B; }
  .qty-row { display:flex; align-items:center; gap:5px; }
  .qstep { width:28px; height:28px; border:none; border-radius:8px; background:#0F172A; color:#fff; font-size:15px; font-weight:900; cursor:pointer; }
  .qstep.del { background:#FEE2E2; color:#B91C1C; }
  .prod-pick-list { max-height:175px; overflow-y:auto; margin-top:6px; }
  .prod-pick { display:flex; justify-content:space-between; align-items:center; padding:8px; background:#fff; border:1px solid #E2E8F0; border-radius:9px; margin-bottom:5px; cursor:pointer; }
  .prod-pick:active { background:#CCFBF1; }
  .pos-tot { background:linear-gradient(135deg,#0F172A,#0F766E); color:#fff; border-radius:12px; padding:12px 14px; display:flex; justify-content:space-between; align-items:center; margin-bottom:9px; }
</style>
</head>
<body>
<div id='loginView' class='wrap'>
  <div class='login-card'>
    <h2>🛡️ StockLam المدير</h2>
    <p>لوحة تحكم تنفيذية خاصة بالمدير فقط (Admin)</p>
    <input id='uInp' class='inp' placeholder='اسم المستخدم' autocomplete='username'/>
    <input id='pInp' class='inp' type='password' placeholder='كلمة المرور' autocomplete='current-password'/>
    <button class='btn-pri' onclick='doLogin()'>دخول</button>
    <div id='lErr' class='err'></div>
  </div>
</div>

<div id='appView' class='hidden'>
  <div class='top'>
    <div>
      <h1>StockLam — لوحة المدير</h1>
      <small><span class='live-dot'></span><span id='subInfo'>مباشر • تحديث كل 30ث</span></small>
    </div>
    <div style='display:flex;gap:6px;'>
      <button class='btn-out' onclick='refreshCurrent()'>🔄</button>
      <button class='btn-out' onclick='doLogout()'>خروج</button>
    </div>
  </div>

  <div class='wrap'>
    <div id='tab-home'></div>

    <div id='tab-stock' class='hidden'>
      <div class='search-bar'>
        <input id='qStock' class='inp' placeholder='🔍 بحث بالاسم، الباركود أو المرجع...' oninput='debounced(loadStock)'/>
      </div>
      <div class='chips'>
        <button class='chip active' data-sm='all' onclick='setStockMode("all",this)'>الكل</button>
        <button class='chip' data-sm='low' onclick='setStockMode("low",this)'>⚠️ نواقص (≤2)</button>
        <button class='chip' data-sm='out' onclick='setStockMode("out",this)'>🔴 نفد (0)</button>
      </div>
      <div id='listStock'></div>
    </div>

    <div id='tab-bons' class='hidden'>
      <div class='search-bar'>
        <input id='qBons' class='inp' placeholder='🔍 رقم البون أو اسم الزبون...' oninput='debounced(loadBons)'/>
        <button class='chip active' onclick='openNewBonModal()'>➕ بون جديد</button>
      </div>
      <div class='chips'>
        <button class='chip active' onclick='setBonFilter("ALL",this)'>الكل</button>
        <button class='chip' onclick='setBonFilter("BON_LIVRAISON",this)'>PL</button>
        <button class='chip' onclick='setBonFilter("BON_C",this)'>PC</button>
        <button class='chip' onclick='setBonFilter("BON_VERSEMENT",this)'>V</button>
        <button class='chip' onclick='setBonFilter("PENDING",this)'>⏳ بالصندوق</button>
      </div>
      <div id='newBonBox' class='pos-sheet hidden'>
        <div class='row-top' style='margin-bottom:10px;'>
          <div class='row-title' style='color:#0F766E;font-size:15.5px;'>🛒 نقطة البيع — إنشاء بون جديد</div>
          <button class='chip' onclick='closeNewBonModal()'>✕ إغلاق</button>
        </div>

        <div class='pos-sec'>
          <div class='pos-sec-t'><span>👤 1. الزبون</span><button class='chip active' style='padding:3px 10px;font-size:11.5px;' onclick='toggleQuickClient()'>➕ زبون جديد</button></div>
          <input id='nbClientSearch' class='inp' placeholder='🔍 ابحث عن اسم الزبون أو هاتفه...' oninput='filterNbClients()' style='margin-bottom:5px;'/>
          <select id='nbClient' class='inp' style='margin-bottom:4px;'></select>
          <div id='nbCliInfo' class='row-sub hidden' style='background:#EFF6FF;border:1px solid #BFDBFE;border-radius:8px;padding:6px 9px;color:#1E3A8A;margin-top:4px;'></div>
          <div id='quickCliBox' class='hidden' style='background:#F0FDFA;border:1.5px dashed #0D9488;border-radius:10px;padding:9px;margin-top:6px;'>
            <input id='qcName' class='inp' placeholder='الاسم الكامل للزبون *'/>
            <div class='seg-grid2' style='margin-bottom:7px;'>
              <input id='qcPhone' class='inp' style='margin:0;' placeholder='الهاتف الرئيسي *' inputmode='tel'/>
              <input id='qcPhone2' class='inp' style='margin:0;' placeholder='هاتف 2 (اختياري)' inputmode='tel'/>
            </div>
            <div class='seg-grid2' style='margin-bottom:7px;'>
              <select id='qcCommune' class='inp' style='margin:0;' onchange='onQcCommuneChange()'></select>
              <select id='qcQuartier' class='inp' style='margin:0;'></select>
            </div>
            <input id='qcAddr' class='inp' placeholder='علامة إضافية / العمارة (اختياري)'/>
            <button class='btn-pri' style='padding:9px;font-size:13.5px;' onclick='saveQuickClient()'>💾 حفظ واختيار الزبون</button>
            <div id='qcMsg' class='err'></div>
          </div>
        </div>

        <div class='pos-sec'>
          <div class='pos-sec-t'><span>🧾 2. نوع البون</span></div>
          <div class='seg-grid' id='btGrid'>
            <button type='button' class='seg-btn' data-bt='BON_C' onclick='setBonType("BON_C",this)'><span>💵</span>دفع كامل (PC)</button>
            <button type='button' class='seg-btn' data-bt='BON_VERSEMENT' onclick='setBonType("BON_VERSEMENT",this)'><span>🪙</span>فيرسمون (V)</button>
            <button type='button' class='seg-btn active' data-bt='BON_LIVRAISON' onclick='setBonType("BON_LIVRAISON",this)'><span>🚚</span>عند الاستلام (PL)</button>
          </div>
        </div>

        <div class='pos-sec'>
          <div class='pos-sec-t'><span>📦 3. المنتوجات (بحث أو مسح باركود مباشر)</span><span id='nbCntPill' class='pill p-blue'>0 منتوج</span></div>
          <div class='search-bar' style='margin-bottom:4px;'>
            <input id='nbProdSearch' class='inp' placeholder='🔍 ابحث أو اسكاني الباركود ثم Enter...' oninput='renderNbProdList()' onkeydown='onNbScanKey(event)' style='margin:0;'/>
            <button type='button' class='chip active' onclick='openCamScanner()' style='padding:9px 11px;'>📷 كاميرا</button>
          </div>
          <div id='scanFeedback' class='row-sub hidden' style='font-weight:800;padding:4px 8px;border-radius:7px;margin-bottom:4px;'></div>
          <div id='camWrap' class='hidden' style='background:#0F172A;border-radius:11px;padding:8px;margin-bottom:6px;text-align:center;'>
            <video id='camVideo' autoplay playsinline muted style='width:100%;max-height:220px;border-radius:8px;background:#000;'></video>
            <div style='margin-top:6px;display:flex;justify-content:space-between;align-items:center;'>
              <small style='color:#E2E8F0;'>وجّه الكاميرا نحو الباركود...</small>
              <button type='button' class='chip' onclick='closeCamScanner()'>✕ إغلاق الكاميرا</button>
            </div>
          </div>
          <div id='nbProdList' class='prod-pick-list'></div>
          <div id='nbItems' style='margin-top:8px;'></div>
        </div>

        <div class='pos-sec'>
          <div class='pos-sec-t'><span>🚚 4. أوراق التوصيل والملاحظات</span></div>
          <div class='seg-grid2' style='margin-bottom:8px;'>
            <button type='button' class='seg-btn active' data-dm='WITH_DELIVERY' onclick='setDelivMode("WITH_DELIVERY",this)'><span>🚚</span>مع التوصيل</button>
            <button type='button' class='seg-btn' data-dm='WITHOUT_DELIVERY' onclick='setDelivMode("WITHOUT_DELIVERY",this)'><span>🏪</span>استلام من المحل</button>
          </div>
          <div id='delivFields'>
            <div class='seg-grid2' style='margin-bottom:7px;'>
              <select id='nbCommune' class='inp' style='margin:0;' onchange='onCommuneChange()'></select>
              <select id='nbQuartier' class='inp' style='margin:0;' onchange='updateAutoFee()'></select>
            </div>
            <input id='nbAddr' class='inp' placeholder='علامة إضافية أو العنوان الدقيق...'/>
            <input id='nbPhone' class='inp' placeholder='رقم هاتف التوصيل' inputmode='tel'/>
            <div class='seg-grid2' style='margin-bottom:7px;'>
              <button type='button' class='seg-btn active' data-py='CLIENT' onclick='setPayer("CLIENT",this)'><span>👤</span>التوصيل على الزبون</button>
              <button type='button' class='seg-btn' data-py='MAGASIN' onclick='setPayer("MAGASIN",this)'><span>🏪</span>التوصيل على المحل</button>
            </div>
            <div class='search-bar' style='margin-bottom:6px;'>
              <button type='button' id='btnUrgToggle' class='seg-btn urg' style='flex:1;padding:8px;' onclick='toggleUrgent()'>🚨 مستعجل (عادي الآن)</button>
              <input id='nbFee' class='inp' type='number' min='0' placeholder='رسوم النقل DA' style='margin:0;width:130px;text-align:center;'/>
            </div>
          </div>
          <div class='seg-grid' style='margin-top:6px;margin-bottom:7px;'>
            <button type='button' class='seg-btn active' data-gs='NONE' onclick='setGas("NONE",this)'><span>➖</span>بدون غاز</button>
            <button type='button' class='seg-btn' data-gs='NATUREL' onclick='setGas("NATUREL",this)'><span>🔥</span>غاز طبيعي</button>
            <button type='button' class='seg-btn' data-gs='BOUTEILLE' onclick='setGas("BOUTEILLE",this)'><span>🛢</span>غاز قارورة</button>
          </div>
          <input id='nbNotes' class='inp' placeholder='ملاحظة إضافية للمخزن أو السائق...' style='margin-bottom:0;'/>
        </div>

        <div class='pos-tot'>
          <div><div style='font-size:11.5px;opacity:.85;'>الإجمالي الصافي (TTC)</div><div id='nbSubInfo' style='font-size:11px;opacity:.8;'>PL • مع التوصيل</div></div>
          <div id='nbTotal' style='font-size:21px;font-weight:900;'>0 DA</div>
        </div>
        <button class='btn-pri' onclick='submitNewBon()'>✅ إرسال البون مباشرةً إلى المحل (Caisse)</button>
        <div id='nbMsg' class='err'></div>
      </div>
      <div id='listBons'></div>
    </div>

    <div id='tab-clients' class='hidden'>
      <div class='search-bar'>
        <input id='qCli' class='inp' placeholder='🔍 اسم الزبون أو الهاتف...' oninput='debounced(loadClients)'/>
      </div>
      <div id='listClients'></div>
    </div>

    <div id='tab-cheques' class='hidden'><div id='listCheques'></div></div>
    <div id='tab-more' class='hidden'><div id='listMore'></div></div>
  </div>

  <nav class='nav'>
    <button data-tab='home' class='active' onclick='switchTab("home")'><span class='ico'>📊</span><span>الرئيسية</span></button>
    <button data-tab='stock' onclick='switchTab("stock")'><span class='ico'>📦</span><span>المخزون</span></button>
    <button data-tab='bons' onclick='switchTab("bons")'><span class='ico'>🧾</span><span>البونات</span></button>
    <button data-tab='clients' onclick='switchTab("clients")'><span class='ico'>👥</span><span>الديون</span></button>
    <button data-tab='cheques' onclick='switchTab("cheques")'><span class='ico'>💳</span><span>الشيكات</span></button>
    <button data-tab='more' onclick='switchTab("more")'><span class='ico'>🏢</span><span>RH/جولات</span></button>
  </nav>
</div>

<script>
let curTab='home', stockMode='all', bonFilter='ALL', _deb=null, bonsCache=[], nbProdsCache=[], nbCart=[];
function da(n){ return '<bdi dir="ltr">'+Math.round(Number(n||0)).toLocaleString('en-US')+' DA</bdi>'; }
function kfmt(n){ n=Number(n||0); return n>=1e6?(n/1e6).toFixed(1)+'M':n>=1000?Math.round(n/1000)+'k':Math.round(n); }
function debounced(fn){ clearTimeout(_deb); _deb=setTimeout(fn,230); }
function esc(s){ return String(s||'').replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m])); }
async function api(url,opts){ const r=await fetch(url,opts); if(r.status===401){showLogin();throw new Error('unauth');} return await r.json(); }
function showLogin(){ document.getElementById('loginView').classList.remove('hidden'); document.getElementById('appView').classList.add('hidden'); }
function showApp(){ document.getElementById('loginView').classList.add('hidden'); document.getElementById('appView').classList.remove('hidden'); }

async function doLogin(){
  const err=document.getElementById('lErr'); err.textContent='';
  const r=await fetch('/api/manager/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:document.getElementById('uInp').value,password:document.getElementById('pInp').value})});
  const d=await r.json();
  if(d.success){ document.getElementById('subInfo').textContent='مرحباً '+(d.full_name||d.username)+' • مباشر'; showApp(); switchTab('home'); }
  else err.textContent=d.error||'فشل الدخول';
}
async function doLogout(){ await fetch('/api/manager/logout',{method:'POST'}); showLogin(); }

function switchTab(t){
  curTab=t;
  ['home','stock','bons','clients','cheques','more'].forEach(k=>document.getElementById('tab-'+k).classList.toggle('hidden',k!==t));
  document.querySelectorAll('.nav button').forEach(b=>b.classList.toggle('active',b.dataset.tab===t));
  refreshCurrent();
}
function refreshCurrent(){
  if(curTab==='home') loadHome();
  else if(curTab==='stock') loadStock();
  else if(curTab==='bons') loadBons();
  else if(curTab==='clients') loadClients();
  else if(curTab==='cheques') loadCheques();
  else if(curTab==='more') loadMore();
}
function setStockMode(m,el){ stockMode=m; el.parentNode.querySelectorAll('.chip').forEach(x=>x.classList.remove('active')); el.classList.add('active'); loadStock(); }
function setBonFilter(f,el){ bonFilter=f; el.parentNode.querySelectorAll('.chip').forEach(x=>x.classList.remove('active')); el.classList.add('active'); renderBons(); }

async function loadHome(){
  const d=await api('/api/manager/overview');
  const days=d.sales_7d||[];
  const mx=Math.max(1,...days.map(x=>Number(x.total||0)));
  const bars=days.map(x=>{
    const h=Math.max(4,Math.round((Number(x.total||0)/mx)*96));
    const cls=x.total>0?'bar':'bar zero';
    return `<div class='bar-col'><div class='bar-val'>${x.total>0?kfmt(x.total):''}</div><div class='${cls}' style='height:${h}px'></div><div class='bar-lbl'>${esc(x.label)}</div></div>`;
  }).join('');
  const tops=(d.top_products||[]).map((t,i)=>`<div class='top-row'><span><b>${i+1}.</b> ${esc(t.name)}</span><span class='pill p-blue'>${t.qty} قطعة • ${da(t.rev)}</span></div>`).join('')||"<div class='empty'>لا توجد مبيعات كافية بعد</div>";
  document.getElementById('tab-home').innerHTML=`
    <div class='quick'>
      <div class='qbtn hot' onclick='switchTab("bons");setTimeout(openNewBonModal,150)'><span>➕</span>بون جديد</div>
      <div class='qbtn' onclick='switchTab("stock");stockMode="low";setTimeout(loadStock,120)'><span>⚠️</span>نواقص</div>
      <div class='qbtn' onclick='switchTab("cheques")'><span>💳</span>الشيكات (${d.due_cheques_count})</div>
      <div class='qbtn' onclick='switchTab("clients")'><span>👥</span>الديون</div>
    </div>
    <div class='grid'>
      <div class='kpi teal'><div class='lbl'>مبيعات اليوم</div><div class='val'>${da(d.sales_today_ttc)}</div><div class='sub'>${d.sales_today_count} فاتورة</div></div>
      <div class='kpi blue'><div class='lbl'>الكاش المتوقع</div><div class='val'>${da(d.open_cash_expected)}</div><div class='sub'>${d.open_sessions} جلسة مفتوحة</div></div>
      <div class='kpi amber'><div class='lbl'>الصندوق / المخزن</div><div class='val'>${d.caisse_pending} / ${d.dispatch_pending}</div><div class='sub'>Caisse / Sortie</div></div>
      <div class='kpi red'><div class='lbl'>ديون الزبائن</div><div class='val'>${da(d.clients_debt_total)}</div><div class='sub'>${d.clients_debt_count} زبون مدين</div></div>
      <div class='kpi ${d.due_cheques_count>0?'amber':'teal'}'><div class='lbl'>شيكات مستحقة</div><div class='val'>${d.due_cheques_count}</div><div class='sub'>${da(d.due_cheques_total)}</div></div>
      <div class='kpi blue'><div class='lbl'>قيمة المخزون (HT)</div><div class='val'>${da(d.stock_value_ht)}</div><div class='sub'>${Math.round(d.stock_qty)} قطعة</div></div>
    </div>
    <div class='sec'><h3>📈 مبيعات آخر 7 أيام <span class='pill p-ok'>مباشر</span></h3><div class='bars'>${bars}</div></div>
    <div class='sec'><h3>🏆 الأكثر مبيعاً (30 يوماً)</h3>${tops}</div>`;
}

async function loadStock(){
  const q=encodeURIComponent(document.getElementById('qStock').value.trim());
  const d=await api(`/api/manager/inventory?q=${q}&mode=${stockMode}`);
  const el=document.getElementById('listStock');
  if(!d.items||!d.items.length){ el.innerHTML="<div class='empty'>لا توجد نتائج</div>"; return; }
  el.innerHTML=d.items.map(it=>{
    const m=it.margin_pct!==null?`<span class='pill p-blue'>هامش ${it.margin_pct}%</span>`:'';
    return `<div class='card'>
      <div class='row-top'>
        <div class='row-title'>${esc(it.Product_Name)}</div>
        <span class='pill ${it.stock_qty<=0?'p-red':(it.stock_qty<=2?'p-warn':'p-ok')}'>${it.stock_qty} قطعة</span>
      </div>
      <div class='row-sub'>شراء HT: <b>${da(it.cost_ht)}</b> • بيع TTC: <b>${da(it.price_ttc)}</b> ${m}</div>
      <div class='row-sub'>باركود: <span dir='ltr'>${esc(it.Barcode||'—')}</span> • مرجع: <span dir='ltr'>${esc(it.Primary_Ref||'—')}</span></div>
      <div class='act-row'><button class='abtn a-edit' onclick='editPrice(${it.Product_ID},${it.price_ttc},"${esc(it.Product_Name)}")'>✏️ تعديل سعر البيع TTC</button></div>
    </div>`;
  }).join('');
}
async function editPrice(pid, cur, name){
  const v=prompt('السعر الجديد TTC للمنتوج:\n'+name, String(cur));
  if(v===null) return;
  const d=await api(`/api/manager/inventory/${pid}/price`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({price_ttc:Number(v)})});
  if(d.success){ loadStock(); } else alert(d.error||'خطأ');
}

async function loadBons(){
  const q=encodeURIComponent(document.getElementById('qBons').value.trim());
  const d=await api(`/api/manager/bons?q=${q}`);
  bonsCache=d.items||[];
  renderBons();
}
function renderBons(){
  const el=document.getElementById('listBons');
  const rows=bonsCache.filter(b=>{
    if(bonFilter==='ALL') return true;
    if(bonFilter==='PENDING') return b.Status==='CONFIRMED_PENDING_PAYMENT';
    return b.Bond_Type===bonFilter;
  });
  if(!rows.length){ el.innerHTML="<div class='empty'>لا توجد بونات مطابقة</div>"; return; }
  el.innerHTML=rows.map(b=>`
    <div class='card' onclick='toggleBonDetail(${b.Order_ID})' style='cursor:pointer;'>
      <div class='row-top'>
        <div class='row-title'><span dir='ltr'>${esc(b.Order_Number)}</span> — ${esc(b.Client_Name)}</div>
        <span class='pill ${b.rem_due>0?'p-warn':'p-ok'}'>${esc(b.Bond_Type)}</span>
      </div>
      <div class='row-sub'>المجموع: <b>${da(b.Total_Amount_TTC)}</b> | الباقي: <b>${da(b.rem_due)}</b> • <span dir='ltr'>${esc(b.Order_Date)}</span></div>
      <div class='row-sub'>${esc(b.Status)} • اضغط للتفاصيل والطباعة ⌄</div>
      <div id='bd-${b.Order_ID}' class='hidden'></div>
    </div>`).join('');
}
async function toggleBonDetail(oid){
  const box=document.getElementById('bd-'+oid);
  if(!box.classList.contains('hidden')){ box.classList.add('hidden'); return; }
  box.classList.remove('hidden'); box.innerHTML="<div class='detail-box'>جاري التحميل...</div>";
  const d=await api('/api/manager/bons/'+oid);
  if(!d.success){ box.innerHTML="<div class='detail-box'>تعذر التحميل</div>"; return; }
  const b=d.bon;
  const phone=String(b.Delivery_Phone||b.Client_Phone||'').replace(/\s+/g,'');
  const waTxt=encodeURIComponent(`بون ${b.Order_Number}\nالزبون: ${b.Client_Name}\nالهاتف: ${phone}\nالعنوان: ${b.Delivery_Address||'—'}\nالباقي للتحصيل: ${Math.round(b.rem_due)} DA`);
  const items=(b.lines||[]).map(l=>`<div class='top-row'><span>${esc(l.Product_Name)} ×${l.Quantity_Ordered}</span><b>${da(l.Line_Total_TTC)}</b></div>`).join('');
  box.innerHTML=`<div class='detail-box' onclick='event.stopPropagation()'>
    <div><b>العنوان:</b> ${esc(b.Delivery_Address||'—')}</div>
    <div><b>الهاتف:</b> <a href='tel:${esc(phone)}' dir='ltr'>${esc(phone||'—')}</a></div>
    <hr style='border:none;border-top:1px dashed #CBD5E1;margin:6px 0;'/>
    ${items}
    <div class='act-row'>
      <a class='abtn a-wa' href='https://wa.me/?text=${waTxt}' target='_blank'>💬 واتساب</a>
      <button class='abtn a-prt' onclick='printBon(${b.Order_ID})'>🖨️ طباعة A4</button>
    </div>
  </div>`;
}
async function printBon(oid){
  const d=await api('/api/manager/bons/'+oid); if(!d.success) return;
  const b=d.bon;
  const w=window.open('','_blank');
  const trs=(b.lines||[]).map(l=>`<tr><td>${esc(l.Product_Name)}</td><td align='center'>${l.Quantity_Ordered}</td><td align='left'>${Math.round(l.Unit_Price_TTC).toLocaleString('en-US')} DA</td><td align='left'><b>${Math.round(l.Line_Total_TTC).toLocaleString('en-US')} DA</b></td></tr>`).join('');
  w.document.write(`<html dir='rtl'><head><meta charset='utf-8'><title>${esc(b.Order_Number)}</title><style>body{font-family:Arial;padding:24px;color:#0F172A}table{width:100%;border-collapse:collapse;margin-top:14px}th,td{border:1px solid #CBD5E1;padding:8px;font-size:13px}th{background:#0F172A;color:#fff}.tot{margin-top:14px;font-size:15px;text-align:left}</style></head><body><h2>StockLam — بون ${esc(b.Order_Number)} (${esc(b.Bond_Type)})</h2><p><b>الزبون:</b> ${esc(b.Client_Name)} | <b>الهاتف:</b> ${esc(b.Delivery_Phone||b.Client_Phone||'—')}<br/><b>العنوان:</b> ${esc(b.Delivery_Address||'—')} | <b>التاريخ:</b> ${esc(b.Order_Date)}</p><table><tr><th>المنتوج</th><th>الكمية</th><th>السعر</th><th>الإجمالي</th></tr>${trs}</table><div class='tot'>المجموع: <b>${Math.round(b.Total_Amount_TTC).toLocaleString('en-US')} DA</b><br/>المدفوع: <b>${Math.round(b.paid).toLocaleString('en-US')} DA</b><br/><span style='color:#B91C1C;font-size:18px;'>الباقي للتحصيل: <b>${Math.round(b.rem_due).toLocaleString('en-US')} DA</b></span></div><script>window.print()<\/script></body></html>`);
  w.document.close();
}

async function loadClients(){
  const q=encodeURIComponent(document.getElementById('qCli').value.trim());
  const d=await api(`/api/manager/clients?q=${q}`);
  const el=document.getElementById('listClients');
  if(!d.items||!d.items.length){ el.innerHTML="<div class='empty'>لا توجد نتائج</div>"; return; }
  el.innerHTML=d.items.map(c=>`
    <div class='card'>
      <div class='row-top'><div class='row-title'>${esc(c.Client_Name)}</div><span class='pill ${c.Current_Debt>0?'p-red':'p-ok'}'>دين: ${da(c.Current_Debt)}</span></div>
      <div class='row-sub'>المحفظة: <b>${da(c.Wallet_Balance)}</b> • هاتف: <a href='tel:${esc(c.Phone)}' dir='ltr'>${esc(c.Phone||'—')}</a></div>
    </div>`).join('');
}

async function loadCheques(){
  const d=await api('/api/manager/cheques?status=ALL');
  const el=document.getElementById('listCheques'), sm=d.summary||{};
  let hdr=`<div class='grid' style='margin-bottom:10px;'>
    <div class='kpi amber'><div class='lbl'>بانتظار الصرف</div><div class='val'>${(sm.EN_ATTENTE||{}).count||0}</div><div class='sub'>${da((sm.EN_ATTENTE||{}).total||0)}</div></div>
    <div class='kpi teal'><div class='lbl'>مصروف نقداً</div><div class='val'>${(sm.ENCAISSE_CASH||{}).count||0}</div><div class='sub'>${da((sm.ENCAISSE_CASH||{}).total||0)}</div></div>
  </div>`;
  const rows=d.cheques||[];
  if(!rows.length){ el.innerHTML=hdr+"<div class='empty'>لا توجد شيكات مسجلة</div>"; return; }
  const stMap={EN_ATTENTE:['بانتظار الصرف','p-warn'],ENCAISSE_CASH:['مصروف نقداً','p-ok'],ENCAISSE_BANQUE:['مُودَع بالبنك','p-blue'],REJETE:['مرفوض','p-red']};
  el.innerHTML=hdr+rows.map(ch=>{
    const [stLbl,stCls]=stMap[ch.Status]||[ch.Status,'p-blue'];
    const actions=ch.Status==='EN_ATTENTE'?`<div class='act-row'><button class='abtn a-cash' onclick='encash(${ch.Cheque_ID},"CASH")'>💵 صرف كاش</button><button class='abtn a-bank' onclick='encash(${ch.Cheque_ID},"BANQUE")'>🏦 بنك</button><button class='abtn a-rej' onclick='rejectCh(${ch.Cheque_ID})'>✕ رفض</button></div>`:'';
    return `<div class='card'><div class='row-top'><div class='row-title'>${esc(ch.Client_Name)} — #${esc(ch.Cheque_Number)}</div><span class='pill ${stCls}'>${stLbl}</span></div><div class='row-sub'><b>${da(ch.Amount)}</b> • ${esc(ch.Bank_Name||'—')} • استحقاق: <span dir='ltr'>${esc(ch.Due_Date)}</span></div>${actions}</div>`;
  }).join('');
}
async function encash(id,target){ if(!confirm(target==='CASH'?'صرف الشيك نقداً وإضافته لدرج الصندوق؟':'إيداع الشيك في البنك؟')) return; const d=await api(`/api/manager/cheques/${id}/encash`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({target})}); if(d.success) loadCheques(); else alert(d.error||'خطأ'); }
async function rejectCh(id){ const reason=prompt('سبب رفض الشيك:','رفض من البنك'); if(reason===null) return; const d=await api(`/api/manager/cheques/${id}/reject`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({reason})}); if(d.success) loadCheques(); else alert(d.error||'خطأ'); }

async function loadMore(){
  const d=await api('/api/manager/rh');
  const emps=(d.employees||[]).map(e=>`<div class='top-row'><span><b>${esc(e.name)}</b><br/><small style='color:#64748B'>${esc(e.job)}</small></span><span class='pill ${e.check_in?'p-ok':'p-warn'}'>${e.check_in?('دخول '+e.check_in+(e.check_out?' • خروج '+e.check_out:'')):'لم يسجّل اليوم'}</span></div>`).join('')||"<div class='empty'>لا يوجد موظفون</div>";
  const rts=(d.routes||[]).map(r=>`<div class='card'><div class='row-top'><div class='row-title'>${esc(r.code)} — ${esc(r.corridor)}</div><span class='pill p-blue'>${esc(r.status)}</span></div><div class='row-sub'>السائق: <b>${esc(r.driver)}</b> • الأجرة: ${da(r.fee)} • COD: ${da(r.cod)}</div></div>`).join('')||"<div class='empty'>لا توجد جولات</div>";
  document.getElementById('listMore').innerHTML=`<div class='sec'><h3>🧑‍💼 حضور العمال اليوم (RH)</h3>${emps}</div><div class='sec'><h3>🚚 آخر جولات التوصيل</h3>${rts}</div>`;
}

// --- Full Desktop-Parity Mobile POS Builder ---
let nbState={bond_type:'BON_LIVRAISON',delivery_mode:'WITH_DELIVERY',payer:'CLIENT',is_urgent:false,gas_type:'NONE'};
let nbLocations={}, nbTariffs=[], nbClientsCache=[];

function renderNbClients(selectedId=''){
  const q=(document.getElementById('nbClientSearch')?.value||'').trim().toLowerCase();
  const cSel=document.getElementById('nbClient');
  const rows=nbClientsCache.filter(c=>!q || String(c.Client_Name||'').toLowerCase().includes(q) || String(c.Phone||'').toLowerCase().includes(q));
  cSel.innerHTML="<option value=''>— اختر الزبون —</option>"+rows.map(c=>`<option value='${c.Client_ID}' data-phone='${esc(c.Phone)}' ${String(c.Client_ID)===String(selectedId)?'selected':''}>${esc(c.Client_Name)} (${esc(c.Phone||'—')})</option>`).join('');
}
function filterNbClients(){ renderNbClients(document.getElementById('nbClient').value); }

function toggleQuickClient(){ document.getElementById('quickCliBox').classList.toggle('hidden'); }
function applyClientDetailsToForm(cli){
  const info=document.getElementById('nbCliInfo');
  if(!cli){
    document.getElementById('nbPhone').value='';
    document.getElementById('nbAddr').value='';
    document.getElementById('nbCommune').value='';
    document.getElementById('nbQuartier').innerHTML='';
    if(info){ info.classList.add('hidden'); info.innerHTML=''; }
    return;
  }
  document.getElementById('nbPhone').value=cli.Phone||cli.Phone_2||'';
  document.getElementById('nbAddr').value=cli.Address||'';
  const hay=(String(cli.City||'')+' '+String(cli.Address||'')).toLowerCase();
  let matchedCom='';
  for(const k of Object.keys(nbLocations)){
    const parts=k.toLowerCase().replace(/[()]/g,' ').split(/\s+/).filter(x=>x.length>=3);
    if(parts.some(p=>hay.includes(p))){ matchedCom=k; break; }
  }
  if(matchedCom){
    document.getElementById('nbCommune').value=matchedCom;
    onCommuneChange();
    const qs=nbLocations[matchedCom]||[];
    for(const q of qs){
      const qparts=q.toLowerCase().replace(/[()]/g,' ').split(/\s+/).filter(x=>x.length>=3);
      if(qparts.some(p=>hay.includes(p))){ document.getElementById('nbQuartier').value=q; break; }
    }
  } else {
    document.getElementById('nbCommune').value='';
    document.getElementById('nbQuartier').innerHTML='';
  }
  updateAutoFee();
  if(info){
    const parts=[cli.Phone?('📞 '+esc(cli.Phone)):'',cli.City?('📍 '+esc(cli.City)):'',cli.Address?('🏠 '+esc(cli.Address)):'',Number(cli.Current_Debt||0)>0?('⚠️ دين: '+da(cli.Current_Debt)):'',Number(cli.Wallet_Balance||0)>0?('💼 محفظة: '+da(cli.Wallet_Balance)):''].filter(Boolean);
    info.innerHTML=parts.join(' &nbsp;•&nbsp; ')||'لا توجد تفاصيل عنوان مسجلة لهذا الزبون';
    info.classList.remove('hidden');
  }
}

function onQcCommuneChange(){
  const c=document.getElementById('qcCommune').value;
  const qs=nbLocations[c]||[];
  document.getElementById('qcQuartier').innerHTML="<option value=''>اختر الحي...</option>"+qs.map(q=>`<option value='${esc(q)}'>${esc(q)}</option>`).join('');
}

async function saveQuickClient(){
  const msg=document.getElementById('qcMsg'); msg.style.color='#B91C1C'; msg.textContent='';
  const name=document.getElementById('qcName').value.trim();
  if(!name){ msg.textContent='أدخل اسم الزبون'; return; }
  const com=document.getElementById('qcCommune')?.value||'';
  const qrt=document.getElementById('qcQuartier')?.value||'';
  const extra=document.getElementById('qcAddr').value.trim();
  const fullAddr=[qrt,extra].filter(Boolean).join(' — ');
  const d=await api('/api/manager/clients/create',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({client_name:name,phone:document.getElementById('qcPhone').value.trim(),phone_2:(document.getElementById('qcPhone2')?.value||'').trim(),city:com,address:fullAddr})});
  if(d.success){
    const newCli={Client_ID:d.client_id,Client_Name:d.client_name,Phone:d.phone||'',Phone_2:d.phone_2||'',City:d.city||'',Address:d.address||'',Current_Debt:0,Wallet_Balance:0};
    if(!nbClientsCache.find(x=>Number(x.Client_ID)===Number(d.client_id))){
      nbClientsCache.unshift(newCli);
    }
    if(document.getElementById('nbClientSearch')) document.getElementById('nbClientSearch').value='';
    renderNbClients(String(d.client_id));
    applyClientDetailsToForm(newCli);
    document.getElementById('qcName').value=''; document.getElementById('qcPhone').value='';
    if(document.getElementById('qcPhone2')) document.getElementById('qcPhone2').value='';
    document.getElementById('qcAddr').value='';
    document.getElementById('quickCliBox').classList.add('hidden');
  } else msg.textContent=d.error||'خطأ';
}

function setBonType(bt,el){ nbState.bond_type=bt; el.parentNode.querySelectorAll('.seg-btn').forEach(x=>x.classList.remove('active')); el.classList.add('active'); renderNbCart(); }
function setDelivMode(dm,el){ nbState.delivery_mode=dm; el.parentNode.querySelectorAll('.seg-btn').forEach(x=>x.classList.remove('active')); el.classList.add('active'); document.getElementById('delivFields').classList.toggle('hidden',dm!=='WITH_DELIVERY'); renderNbCart(); }
function setPayer(py,el){ nbState.payer=py; el.parentNode.querySelectorAll('.seg-btn').forEach(x=>x.classList.remove('active')); el.classList.add('active'); if(py==='MAGASIN') document.getElementById('nbFee').value='0'; else updateAutoFee(); }
function toggleUrgent(){ nbState.is_urgent=!nbState.is_urgent; document.getElementById('btnUrgToggle').classList.toggle('active',nbState.is_urgent); updateAutoFee(); }
function setGas(gs,el){ nbState.gas_type=gs; el.parentNode.querySelectorAll('.seg-btn').forEach(x=>x.classList.remove('active')); el.classList.add('active'); }

function onCommuneChange(){
  const c=document.getElementById('nbCommune').value;
  const qs=nbLocations[c]||[];
  document.getElementById('nbQuartier').innerHTML="<option value=''>اختر الحي...</option>"+qs.map(q=>`<option value='${esc(q)}'>${esc(q)}</option>`).join('');
  updateAutoFee();
}
function updateAutoFee(){
  if(nbState.payer==='MAGASIN'){ document.getElementById('nbFee').value='0'; return; }
  const txt=(document.getElementById('nbCommune').value+' '+document.getElementById('nbQuartier').value).toLowerCase();
  if(!txt.trim()) return;
  let fee=700;
  for(const rule of nbTariffs){
    const [kws,sf,uf]=rule;
    if(kws.some(k=>txt.includes(String(k).toLowerCase()))){ fee=nbState.is_urgent?uf:sf; break; }
  }
  document.getElementById('nbFee').value=String(fee);
}

async function openNewBonModal(){
  document.getElementById('newBonBox').classList.remove('hidden');
  document.getElementById('nbMsg').textContent='';
  const [cd,pd,ld]=await Promise.all([api('/api/manager/clients'),api('/api/manager/inventory'),api('/api/manager/locations')]);
  nbClientsCache=cd.items||[];
  if(document.getElementById('nbClientSearch')) document.getElementById('nbClientSearch').value='';
  const cSel=document.getElementById('nbClient');
  renderNbClients('');
  applyClientDetailsToForm(null);
  cSel.onchange=()=>{
    const cid=Number(cSel.value||0);
    const cli=nbClientsCache.find(x=>Number(x.Client_ID)===cid)||null;
    applyClientDetailsToForm(cli);
  };
  nbProdsCache=pd.items||[];
  nbLocations=(ld&&ld.communes)||{};
  nbTariffs=(ld&&ld.tariffs)||[];
  const comKeys=Object.keys(nbLocations);
  const comOpts="<option value=''>اختر البلدية...</option>"+comKeys.map(k=>`<option value='${esc(k)}'>${esc(k)}</option>`).join('');
  document.getElementById('nbCommune').innerHTML=comOpts;
  if(document.getElementById('qcCommune')){
    document.getElementById('qcCommune').innerHTML=comOpts;
    document.getElementById('qcQuartier').innerHTML="<option value=''>اختر الحي...</option>";
  }
  nbCart=[]; renderNbProdList(); renderNbCart();
  document.getElementById('newBonBox').scrollIntoView({behavior:'smooth',block:'start'});
}
function closeNewBonModal(){ closeCamScanner(); document.getElementById('newBonBox').classList.add('hidden'); }
function scanBeep(ok=true){
  try{
    const ctx=new (window.AudioContext||window.webkitAudioContext)();
    const osc=ctx.createOscillator(), g=ctx.createGain();
    osc.type='sine'; osc.frequency.value=ok?1100:260; g.gain.value=0.08;
    osc.connect(g); g.connect(ctx.destination); osc.start();
    osc.stop(ctx.currentTime+(ok?0.09:0.22));
  }catch(e){}
}
function showScanFeedback(txt, ok=true){
  const el=document.getElementById('scanFeedback'); if(!el) return;
  el.textContent=txt;
  el.style.background=ok?'#D1FAE5':'#FEE2E2';
  el.style.color=ok?'#065F46':'#991B1B';
  el.classList.remove('hidden');
  clearTimeout(window._sfT); window._sfT=setTimeout(()=>el.classList.add('hidden'),2200);
}
function handleBarcodeValue(raw){
  const code=String(raw||'').trim().toLowerCase();
  if(!code) return false;
  let found=nbProdsCache.find(p=>String(p.Barcode||'').trim().toLowerCase()===code || String(p.Primary_Ref||'').trim().toLowerCase()===code);
  if(!found){
    const matches=nbProdsCache.filter(p=>String(p.Product_Name||'').toLowerCase().includes(code) || String(p.Barcode||'').toLowerCase().includes(code));
    if(matches.length===1) found=matches[0];
  }
  if(found){
    addNbById(found.Product_ID);
    scanBeep(true);
    showScanFeedback('✓ تمت الإضافة: '+found.Product_Name, true);
    const inp=document.getElementById('nbProdSearch');
    if(inp){ inp.value=''; inp.focus(); renderNbProdList(); }
    return true;
  }
  scanBeep(false);
  showScanFeedback('✕ لم يُعثر على باركود: '+raw, false);
  return false;
}
function onNbScanKey(ev){
  if(ev.key==='Enter'){
    ev.preventDefault();
    handleBarcodeValue(ev.target.value);
  }
}
let _camStream=null, _camTimer=null, _lastCamCode='', _lastCamAt=0;
async function openCamScanner(){
  const wrap=document.getElementById('camWrap'), vid=document.getElementById('camVideo');
  if(!('BarcodeDetector' in window)){
    showScanFeedback('المتصفح لا يدعم مسح الكاميرا المباشر — استخدم Chrome أو ماسح USB/Bluetooth', false);
    return;
  }
  if(!navigator.mediaDevices||!navigator.mediaDevices.getUserMedia){
    showScanFeedback('الكاميرا تحتاج HTTPS أو localhost (استخدم Tailscale HTTPS أو ماسح USB/Bluetooth)', false);
    return;
  }
  try{
    _camStream=await navigator.mediaDevices.getUserMedia({video:{facingMode:'environment'}});
    vid.srcObject=_camStream;
    wrap.classList.remove('hidden');
    const det=new BarcodeDetector({formats:['ean_13','ean_8','code_128','code_39','qr_code','upc_a','upc_e']});
    _camTimer=setInterval(async()=>{
      if(!_camStream) return;
      try{
        const codes=await det.detect(vid);
        if(codes&&codes.length){
          const val=codes[0].rawValue||'';
          const now=Date.now();
          if(val && (val!==_lastCamCode || now-_lastCamAt>1500)){
            _lastCamCode=val; _lastCamAt=now;
            handleBarcodeValue(val);
          }
        }
      }catch(e){}
    },260);
  }catch(e){
    showScanFeedback('تعذّر فتح الكاميرا — تأكد من منح الإذن', false);
  }
}
function closeCamScanner(){
  if(_camTimer){ clearInterval(_camTimer); _camTimer=null; }
  if(_camStream){ _camStream.getTracks().forEach(t=>t.stop()); _camStream=null; }
  const wrap=document.getElementById('camWrap'); if(wrap) wrap.classList.add('hidden');
}
function renderNbProdList(){
  const q=(document.getElementById('nbProdSearch').value||'').trim().toLowerCase();
  const filtered=nbProdsCache.filter(p=>!q || String(p.Product_Name||'').toLowerCase().includes(q) || String(p.Barcode||'').toLowerCase().includes(q)).slice(0,25);
  document.getElementById('nbProdList').innerHTML=filtered.map(p=>`
    <div class='prod-pick' onclick='addNbById(${p.Product_ID})'>
      <div><b style='font-size:13px;'>${esc(p.Product_Name)}</b><br/><small style='color:#64748B;'>متوفر: ${p.stock_qty} • ${esc(p.Barcode||'')}</small></div>
      <span class='pill p-ok'>${Math.round(p.price_ttc).toLocaleString('en-US')} DA +</span>
    </div>`).join('')||"<div class='empty' style='padding:10px;'>لا توجد نتائج</div>";
}
function addNbById(pid){
  const p=nbProdsCache.find(x=>Number(x.Product_ID)===Number(pid)); if(!p) return;
  const ex=nbCart.find(x=>x.product_id===Number(pid));
  if(ex) ex.quantity+=1; else nbCart.push({product_id:Number(pid),name:p.Product_Name,price_ttc:Number(p.price_ttc||0),quantity:1});
  renderNbCart();
}
function stepNbItem(i,delta){ nbCart[i].quantity+=delta; if(nbCart[i].quantity<=0) nbCart.splice(i,1); renderNbCart(); }
function removeNbItem(i){ nbCart.splice(i,1); renderNbCart(); }
function renderNbCart(){
  let tot=0, cnt=0;
  document.getElementById('nbItems').innerHTML=nbCart.map((it,i)=>{
    const sub=it.price_ttc*it.quantity; tot+=sub; cnt+=it.quantity;
    return `<div class='row-top' style='padding:7px 8px;background:#fff;border:1px solid #99F6E4;border-radius:9px;margin-bottom:5px;font-size:13px;'>
      <div><b>${esc(it.name)}</b><br/><small style='color:#0F766E;'>${da(sub)}</small></div>
      <div class='qty-row'>
        <button type='button' class='qstep' onclick='stepNbItem(${i},-1)'>−</button>
        <b style='min-width:20px;text-align:center;'>${it.quantity}</b>
        <button type='button' class='qstep' onclick='stepNbItem(${i},1)'>+</button>
        <button type='button' class='qstep del' onclick='removeNbItem(${i})'>✕</button>
      </div>
    </div>`;
  }).join('');
  document.getElementById('nbCntPill').textContent=cnt+' قطعة';
  document.getElementById('nbTotal').innerHTML=da(tot);
  const btLbl={BON_C:'PC',BON_VERSEMENT:'V',BON_LIVRAISON:'PL'}[nbState.bond_type]||nbState.bond_type;
  document.getElementById('nbSubInfo').textContent=btLbl+' • '+(nbState.delivery_mode==='WITH_DELIVERY'?'مع التوصيل':'استلام من المحل');
}
async function submitNewBon(){
  const msg=document.getElementById('nbMsg'); msg.style.color='#B91C1C'; msg.textContent='';
  const cidVal=Number(document.getElementById('nbClient').value||0);
  if(!cidVal){ msg.textContent='⚠️ يرجى اختيار الزبون أولاً'; return; }
  if(!nbCart.length){ msg.textContent='أضف منتوجاً واحداً على الأقل'; return; }
  const com=document.getElementById('nbCommune').value, qrt=document.getElementById('nbQuartier').value, extra=document.getElementById('nbAddr').value.trim();
  const fullAddr=[com,qrt,extra].filter(Boolean).join(' — ');
  const d=await api('/api/manager/bons/create',{
    method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({
      client_id:Number(document.getElementById('nbClient').value),
      bond_type:nbState.bond_type,
      delivery_mode:nbState.delivery_mode,
      delivery_cost_payer:nbState.payer,
      is_urgent:nbState.is_urgent,
      gas_type:nbState.gas_type,
      transport_fee_da:document.getElementById('nbFee').value,
      items:nbCart.map(x=>({product_id:x.product_id,quantity:x.quantity})),
      delivery_address:fullAddr,
      delivery_phone:document.getElementById('nbPhone').value.trim(),
      delivery_notes:document.getElementById('nbNotes').value.trim()
    })
  });
  if(d.success){
    msg.style.color='#047857';
    msg.textContent='🎉 تم إرسال البون '+(d.order_number||'')+' ('+nbState.bond_type+') إلى الصندوق!';
    nbCart=[]; renderNbCart(); loadBons();
    setTimeout(closeNewBonModal,1300);
  } else msg.textContent=d.error||'تعذر إنشاء البون';
}

setInterval(()=>{ if(!document.getElementById('appView').classList.contains('hidden') && curTab==='home') loadHome(); }, 30000);
fetch('/api/manager/overview').then(r=>{ if(r.ok){showApp();loadHome();} else showLogin(); }).catch(()=>showLogin());
</script>
</body>
</html>"""
