# -*- coding: utf-8 -*-
"""
api/driver_portal.py
====================
Mobile-first Arabic RTL Driver Dispatch Portal (PWA-style web page over StockLam HTTP API).

Two-stage privacy & concurrency model:
1. BEFORE claiming (OPEN): drivers see ONLY general route info
   (corridor/communes, stops count, load type, guaranteed driver fee).
   NEVER exposes client names/phones/addresses, store margins, or CLIENT/MAGASIN payer.
2. AFTER claiming (atomic SQL lock WHERE Status='OPEN'): ONLY the winning driver
   sees full stop details (addresses, client phones, PL COD amounts to collect).
"""

from __future__ import annotations

import json
import logging
import socket
from datetime import datetime
from typing import Any, Dict, List, Optional


def ensure_driver_portal_schema(db: Any) -> None:
    """Create Driver_Routes_Board table if it does not exist yet."""
    if not db:
        return
    with db.get_db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS Driver_Routes_Board (
                    Route_ID INT NOT NULL AUTO_INCREMENT,
                    Route_Code VARCHAR(40) NOT NULL,
                    Corridor_Label VARCHAR(180) NOT NULL,
                    Period_Label VARCHAR(60) DEFAULT 'كل اليوم',
                    Stops_Count INT DEFAULT 1,
                    Load_Type VARCHAR(80) DEFAULT 'شحنة خفيفة — توصيل سريع',
                    Driver_Fee_DA INT DEFAULT 0,
                    COD_Total_DA DECIMAL(12,2) DEFAULT 0.00,
                    Private_Stops_JSON TEXT,
                    Status VARCHAR(24) DEFAULT 'OPEN',
                    Claimed_By_Name VARCHAR(120) DEFAULT '',
                    Claimed_By_Phone VARCHAR(40) DEFAULT '',
                    Claimed_At DATETIME NULL,
                    Last_Lat DECIMAL(10,7) NULL,
                    Last_Lng DECIMAL(10,7) NULL,
                    Last_Accuracy_M FLOAT NULL,
                    Last_Location_At DATETIME NULL,
                    Published_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (Route_ID),
                    UNIQUE KEY uq_route_code (Route_Code),
                    KEY idx_status (Status)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            # Safe idempotent migration for existing tables
            for col_sql in (
                "ALTER TABLE Driver_Routes_Board ADD COLUMN Last_Lat DECIMAL(10,7) NULL",
                "ALTER TABLE Driver_Routes_Board ADD COLUMN Last_Lng DECIMAL(10,7) NULL",
                "ALTER TABLE Driver_Routes_Board ADD COLUMN Last_Accuracy_M FLOAT NULL",
                "ALTER TABLE Driver_Routes_Board ADD COLUMN Last_Location_At DATETIME NULL",
            ):
                try:
                    cur.execute(col_sql)
                except Exception:
                    pass
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS Driver_Portal_Accounts (
                    Driver_ID INT NOT NULL AUTO_INCREMENT,
                    Driver_Name VARCHAR(120) NOT NULL,
                    Phone VARCHAR(40) NOT NULL,
                    Pin_Hash VARCHAR(128) NOT NULL,
                    Is_Active TINYINT(1) DEFAULT 1,
                    Created_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                    Updated_At DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    PRIMARY KEY (Driver_ID),
                    UNIQUE KEY uq_driver_phone (Phone)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            conn.commit()
        finally:
            cur.close()


def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def publish_route_to_board(
    db: Any,
    *,
    corridor_label: str,
    period_label: str,
    stops_count: int,
    load_type: str,
    driver_fee_da: int,
    cod_total_da: float,
    private_stops: List[Dict[str, Any]],
    route_code: Optional[str] = None,
) -> Dict[str, Any]:
    """Publish a route to the shared Driver Portal board."""
    ensure_driver_portal_schema(db)
    code = route_code or f"RT-{datetime.now().strftime('%y%m%d-%H%M%S')}"
    payload_json = json.dumps(private_stops, ensure_ascii=False)
    with db.get_db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute(
                """
                INSERT INTO Driver_Routes_Board (
                    Route_Code, Corridor_Label, Period_Label, Stops_Count,
                    Load_Type, Driver_Fee_DA, COD_Total_DA, Private_Stops_JSON, Status
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'OPEN')
                """,
                (
                    code,
                    str(corridor_label or "")[:180],
                    str(period_label or "كل اليوم")[:60],
                    max(1, int(stops_count or 1)),
                    str(load_type or "شحنة خفيفة — توصيل سريع")[:80],
                    max(0, int(driver_fee_da or 0)),
                    max(0.0, float(cod_total_da or 0.0)),
                    payload_json,
                ),
            )
            rid = int(cur.lastrowid)
            conn.commit()
            return {"route_id": rid, "route_code": code, "status": "OPEN"}
        finally:
            cur.close()


def _normalize_phone(raw: str) -> str:
    return "".join(ch for ch in str(raw or "") if ch.isdigit())


def list_routes_for_driver(db: Any, driver_phone: str = "") -> Dict[str, Any]:
    """Return OPEN routes (public info only) + CLAIMED routes belonging to this driver_phone."""
    ensure_driver_portal_schema(db)
    phone_norm = _normalize_phone(driver_phone)
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """
                SELECT Route_ID, Route_Code, Corridor_Label, Period_Label, Stops_Count,
                       Load_Type, Driver_Fee_DA, COD_Total_DA, Private_Stops_JSON,
                       Status, Claimed_By_Name, Claimed_By_Phone, Claimed_At, Published_At
                FROM Driver_Routes_Board
                WHERE Status IN ('OPEN', 'CLAIMED')
                ORDER BY FIELD(Status, 'CLAIMED', 'OPEN'), Route_ID DESC
                LIMIT 40
                """
            )
            rows = cur.fetchall() or []
        finally:
            cur.close()

    open_routes: List[Dict[str, Any]] = []
    my_routes: List[Dict[str, Any]] = []

    for r in rows:
        st = str(r.get("Status") or "OPEN").upper()
        base = {
            "route_id": int(r["Route_ID"]),
            "route_code": str(r.get("Route_Code") or ""),
            "corridor_label": str(r.get("Corridor_Label") or ""),
            "period_label": str(r.get("Period_Label") or ""),
            "stops_count": int(r.get("Stops_Count") or 1),
            "load_type": str(r.get("Load_Type") or ""),
            "driver_fee_da": int(r.get("Driver_Fee_DA") or 0),
            "cod_total_da": float(r.get("COD_Total_DA") or 0.0),
            "status": st,
            "published_at": str(r.get("Published_At") or "")[:16],
        }
        if st == "OPEN":
            # PRIVACY GUARD: never include Private_Stops_JSON in open routes!
            open_routes.append(base)
        elif st == "CLAIMED" and phone_norm and _normalize_phone(r.get("Claimed_By_Phone") or "") == phone_norm:
            try:
                stops = json.loads(r.get("Private_Stops_JSON") or "[]")
            except Exception:
                stops = []
            base["claimed_by_name"] = str(r.get("Claimed_By_Name") or "")
            base["claimed_at"] = str(r.get("Claimed_At") or "")[:16]
            base["stops"] = stops
            my_routes.append(base)

    wh_slips = []
    try:
        from database.warehouse_slip_manager import list_slips_for_approved_driver
        wh_slips = list_slips_for_approved_driver(driver_phone, db=db)
    except Exception:
        wh_slips = []

    return {"success": True, "open_routes": open_routes, "my_routes": my_routes, "warehouse_slips": wh_slips}


def claim_route_atomic(db: Any, route_id: int, driver_name: str, driver_phone: str) -> Dict[str, Any]:
    """Atomically lock an OPEN route for one driver (prevents double-claiming)."""
    ensure_driver_portal_schema(db)
    name = str(driver_name or "").strip()
    phone = _normalize_phone(driver_phone)
    if not name or len(phone) < 9:
        return {"success": False, "status_code": 400, "message": "أدخل الاسم الكامل ورقم الهاتف (10 أرقام)"}

    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """
                UPDATE Driver_Routes_Board
                SET Status = 'CLAIMED',
                    Claimed_By_Name = %s,
                    Claimed_By_Phone = %s,
                    Claimed_At = NOW()
                WHERE Route_ID = %s AND Status = 'OPEN'
                """,
                (name[:120], phone[:40], int(route_id)),
            )
            if cur.rowcount == 0:
                conn.rollback()
                return {
                    "success": False,
                    "status_code": 409,
                    "message": "عذراً! تم حجز هذه الجولة من طرف سائق آخر للتو.",
                }
            conn.commit()
            cur.execute("SELECT * FROM Driver_Routes_Board WHERE Route_ID = %s", (int(route_id),))
            row = cur.fetchone() or {}
            try:
                stops = json.loads(row.get("Private_Stops_JSON") or "[]")
            except Exception:
                stops = []
            return {
                "success": True,
                "status_code": 200,
                "message": "تم حجز الجولة باسمك بنجاح! يمكنك التوجه للمحل الآن.",
                "route": {
                    "route_id": int(row["Route_ID"]),
                    "route_code": str(row.get("Route_Code") or ""),
                    "corridor_label": str(row.get("Corridor_Label") or ""),
                    "driver_fee_da": int(row.get("Driver_Fee_DA") or 0),
                    "cod_total_da": float(row.get("COD_Total_DA") or 0.0),
                    "stops": stops,
                },
            }
        finally:
            cur.close()


def release_route(db: Any, route_id: int, driver_phone: str = "", force: bool = False) -> Dict[str, Any]:
    """Return a CLAIMED route back to OPEN so other drivers can take it."""
    ensure_driver_portal_schema(db)
    phone = _normalize_phone(driver_phone)
    with db.get_db_connection() as conn:
        cur = conn.cursor()
        try:
            if force:
                cur.execute(
                    """
                    UPDATE Driver_Routes_Board
                    SET Status='OPEN', Claimed_By_Name='', Claimed_By_Phone='', Claimed_At=NULL,
                        Last_Lat=NULL, Last_Lng=NULL, Last_Accuracy_M=NULL, Last_Location_At=NULL
                    WHERE Route_ID=%s AND Status='CLAIMED'
                    """,
                    (int(route_id),),
                )
            else:
                cur.execute(
                    """
                    UPDATE Driver_Routes_Board
                    SET Status='OPEN', Claimed_By_Name='', Claimed_By_Phone='', Claimed_At=NULL,
                        Last_Lat=NULL, Last_Lng=NULL, Last_Accuracy_M=NULL, Last_Location_At=NULL
                    WHERE Route_ID=%s AND Status='CLAIMED' AND Claimed_By_Phone=%s
                    """,
                    (int(route_id), phone),
                )
            if cur.rowcount == 0:
                conn.rollback()
                return {"success": False, "status_code": 404, "message": "تعذّر تحرير الجولة."}
            conn.commit()
            return {"success": True, "status_code": 200, "message": "تمت إعادة طرح الجولة لباقي السائقين."}
        finally:
            cur.close()


def complete_route(db: Any, route_id: int, driver_phone: str = "") -> Dict[str, Any]:
    """Mark a CLAIMED route as COMPLETED."""
    ensure_driver_portal_schema(db)
    phone = _normalize_phone(driver_phone)
    with db.get_db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute(
                """
                UPDATE Driver_Routes_Board
                SET Status='COMPLETED',
                    Last_Lat=NULL, Last_Lng=NULL, Last_Accuracy_M=NULL, Last_Location_At=NULL
                WHERE Route_ID=%s AND Status='CLAIMED' AND Claimed_By_Phone=%s
                """,
                (int(route_id), phone),
            )
            if cur.rowcount == 0:
                conn.rollback()
                return {"success": False, "status_code": 404, "message": "لم يتم العثور على الجولة."}
            conn.commit()
            return {"success": True, "status_code": 200, "message": "أحسنت! تم تسجيل إتمام الجولة بنجاح."}
        finally:
            cur.close()


def update_driver_location(
    db: Any,
    route_id: int,
    driver_phone: str,
    lat: Any,
    lng: Any,
    accuracy_m: Any = None,
) -> Dict[str, Any]:
    """Save the carrier's latest GPS coordinates ONLY while the route is CLAIMED by that carrier."""
    ensure_driver_portal_schema(db)
    phone = _normalize_phone(driver_phone)
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError):
        return {"success": False, "status_code": 400, "message": "إحداثيات غير صالحة"}
    if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lng_f <= 180.0):
        return {"success": False, "status_code": 400, "message": "إحداثيات خارج النطاق"}
    acc_f = None
    if accuracy_m is not None:
        try:
            acc_f = max(0.0, float(accuracy_m))
        except (TypeError, ValueError):
            acc_f = None

    with db.get_db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute(
                """
                UPDATE Driver_Routes_Board
                SET Last_Lat = %s, Last_Lng = %s, Last_Accuracy_M = %s, Last_Location_At = NOW()
                WHERE Route_ID = %s AND Status = 'CLAIMED' AND Claimed_By_Phone = %s
                """,
                (lat_f, lng_f, acc_f, int(route_id), phone),
            )
            if cur.rowcount == 0:
                conn.rollback()
                return {"success": False, "status_code": 404, "message": "الجولة غير نشطة لهذا الناقل"}
            conn.commit()
            return {"success": True, "status_code": 200, "message": "تم تحديث الموقع"}
        finally:
            cur.close()


def list_active_driver_locations(db: Any) -> Dict[str, Any]:
    """Return active CLAIMED routes and their latest GPS coordinates (ADMIN ONLY)."""
    ensure_driver_portal_schema(db)
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """
                SELECT Route_ID, Route_Code, Corridor_Label, Period_Label, Stops_Count,
                       Load_Type, Driver_Fee_DA, COD_Total_DA,
                       Claimed_By_Name, Claimed_By_Phone, Claimed_At,
                       Last_Lat, Last_Lng, Last_Accuracy_M, Last_Location_At
                FROM Driver_Routes_Board
                WHERE Status = 'CLAIMED'
                ORDER BY Last_Location_At DESC, Claimed_At DESC
                """
            )
            rows = cur.fetchall() or []
        finally:
            cur.close()

    drivers = []
    for r in rows:
        drivers.append({
            "route_id": int(r["Route_ID"]),
            "route_code": str(r.get("Route_Code") or ""),
            "corridor_label": str(r.get("Corridor_Label") or ""),
            "period_label": str(r.get("Period_Label") or ""),
            "stops_count": int(r.get("Stops_Count") or 1),
            "load_type": str(r.get("Load_Type") or ""),
            "driver_fee_da": int(r.get("Driver_Fee_DA") or 0),
            "cod_total_da": float(r.get("COD_Total_DA") or 0.0),
            "driver_name": str(r.get("Claimed_By_Name") or ""),
            "driver_phone": str(r.get("Claimed_By_Phone") or ""),
            "claimed_at": str(r.get("Claimed_At") or "")[:16],
            "lat": float(r["Last_Lat"]) if r.get("Last_Lat") is not None else None,
            "lng": float(r["Last_Lng"]) if r.get("Last_Lng") is not None else None,
            "accuracy_m": float(r["Last_Accuracy_M"]) if r.get("Last_Accuracy_M") is not None else None,
            "last_location_at": str(r.get("Last_Location_At") or "")[:19] if r.get("Last_Location_At") else None,
        })
    return {"success": True, "drivers": drivers, "count": len(drivers)}


def _hash_driver_pin(phone: str, pin: str) -> str:
    import hashlib
    p = _normalize_phone(phone)
    return hashlib.sha256(f"stocklam-drv:{p}:{str(pin or '').strip()}".encode("utf-8")).hexdigest()


def set_driver_pin(db: Any, driver_name: str, phone: str, pin_code: str) -> Dict[str, Any]:
    """Create or update a driver's official 4-6 digit portal PIN (Admin only)."""
    ensure_driver_portal_schema(db)
    name = str(driver_name or "").strip()
    ph = _normalize_phone(phone)
    pin = "".join(ch for ch in str(pin_code or "") if ch.isdigit())
    if not name or len(ph) < 9:
        return {"success": False, "status_code": 400, "message": "أدخل اسم الناقل ورقم الهاتف (9-10 أرقام)"}
    if len(pin) < 4 or len(pin) > 6:
        return {"success": False, "status_code": 400, "message": "رمز PIN يجب أن يكون بين 4 و6 أرقام"}
    pin_h = _hash_driver_pin(ph, pin)
    with db.get_db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute(
                """
                INSERT INTO Driver_Portal_Accounts (Driver_Name, Phone, Pin_Hash, Is_Active)
                VALUES (%s, %s, %s, 1)
                ON DUPLICATE KEY UPDATE Driver_Name=VALUES(Driver_Name), Pin_Hash=VALUES(Pin_Hash), Is_Active=1
                """,
                (name[:120], ph[:40], pin_h),
            )
            conn.commit()
            return {"success": True, "status_code": 200, "message": f"تم حفظ رمز PIN للناقل {name}", "phone": ph, "name": name}
        finally:
            cur.close()


def verify_driver_pin(db: Any, phone: str, pin_code: str) -> Optional[Dict[str, Any]]:
    """Verify driver phone + official PIN. Returns driver dict if valid, else None."""
    ensure_driver_portal_schema(db)
    import hmac
    ph = _normalize_phone(phone)
    pin = "".join(ch for ch in str(pin_code or "") if ch.isdigit())
    if len(ph) < 9 or len(pin) < 4:
        return None
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                "SELECT Driver_ID, Driver_Name, Phone, Pin_Hash, Is_Active FROM Driver_Portal_Accounts WHERE Phone=%s LIMIT 1",
                (ph,),
            )
            row = cur.fetchone()
        finally:
            cur.close()
    if not row or not int(row.get("Is_Active") or 0):
        return None
    expected = _hash_driver_pin(ph, pin)
    if not hmac.compare_digest(str(row.get("Pin_Hash") or ""), expected):
        return None
    return {"driver_id": int(row["Driver_ID"]), "name": str(row["Driver_Name"]), "phone": str(row["Phone"])}


def list_driver_accounts(db: Any) -> List[Dict[str, Any]]:
    """List registered driver accounts (never returns Pin_Hash)."""
    ensure_driver_portal_schema(db)
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute("SELECT Driver_ID, Driver_Name, Phone, Is_Active, Updated_At FROM Driver_Portal_Accounts ORDER BY Driver_Name ASC")
            rows = cur.fetchall() or []
        finally:
            cur.close()
    return [
        {
            "driver_id": int(r["Driver_ID"]),
            "name": str(r.get("Driver_Name") or ""),
            "phone": str(r.get("Phone") or ""),
            "is_active": bool(r.get("Is_Active")),
            "updated_at": str(r.get("Updated_At") or "")[:16],
        }
        for r in rows
    ]


def make_driver_session_token(phone: str, name: str, secret: str) -> str:
    import base64
    import hashlib
    import hmac
    import time
    ph = _normalize_phone(phone)
    name_b64 = base64.urlsafe_b64encode(str(name).encode("utf-8")).decode("ascii").rstrip("=")
    ts = str(int(time.time()))
    payload = f"{ph}.{name_b64}.{ts}"
    sig = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_driver_session_token(token: str, secret: str, max_age_sec: int = 30 * 86400) -> Optional[Dict[str, str]]:
    import base64
    import hashlib
    import hmac
    import time
    if not token or token.count(".") != 3:
        return None
    ph, name_b64, ts_s, sig = token.split(".", 3)
    if not ts_s.isdigit():
        return None
    if time.time() - int(ts_s) > max_age_sec:
        return None
    expected = hmac.new(secret.encode("utf-8"), f"{ph}.{name_b64}.{ts_s}".encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    pad = "=" * ((4 - len(name_b64) % 4) % 4)
    try:
        name = base64.urlsafe_b64decode((name_b64 + pad).encode("ascii")).decode("utf-8")
    except Exception:
        return None
    return {"phone": ph, "name": name}


def make_admin_session_token(username: str, secret: str) -> str:
    import hashlib
    import hmac
    import time
    ts = str(int(time.time()))
    payload = f"{username}:{ts}"
    sig = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}:{sig}"


def verify_admin_session_token(token: str, secret: str, max_age_sec: int = 12 * 3600) -> Optional[str]:
    import hashlib
    import hmac
    import time
    if not token or token.count(":") != 2:
        return None
    username, ts_s, sig = token.split(":", 2)
    if not ts_s.isdigit():
        return None
    if time.time() - int(ts_s) > max_age_sec:
        return None
    expected = hmac.new(secret.encode("utf-8"), f"{username}:{ts_s}".encode("utf-8"), hashlib.sha256).hexdigest()
    return username if hmac.compare_digest(sig, expected) else None


DRIVER_PORTAL_HTML = r"""<!doctype html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1"/>
<meta name="theme-color" content="#0F766E"/>
<title>بوابة الناقلين المعتمدين — StockLam</title>
<style>
  *{box-sizing:border-box;font-family:'Segoe UI',Tahoma,Arial,sans-serif;}
  body{margin:0;background:#F1F5F9;color:#0F172A;padding-bottom:40px;}
  header{background:linear-gradient(135deg,#0F766E,#115E59);color:#fff;padding:16px 16px 14px;box-shadow:0 2px 10px rgba(0,0,0,.12);}
  header h1{margin:0;font-size:18px;font-weight:900;}
  header p{margin:4px 0 0;font-size:12px;opacity:.9;}
  .wrap{max-width:560px;margin:0 auto;padding:12px;}
  .card{background:#fff;border:1px solid #E2E8F0;border-radius:14px;padding:14px;margin-bottom:12px;box-shadow:0 2px 6px rgba(15,23,42,.05);}
  .card.mine{border:2px solid #059669;background:#F0FDF4;}
  .row{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;}
  .badge{background:#F0FDFA;color:#0F766E;border:1px solid #99F6E4;border-radius:999px;padding:3px 10px;font-size:12px;font-weight:800;}
  .badge.ok{background:#DCFCE7;color:#166534;border-color:#86EFAC;}
  .fee{font-size:20px;font-weight:900;color:#059669;direction:ltr;unicode-bidi:isolate;}
  .meta{font-size:13px;color:#475569;margin:8px 0;line-height:1.6;}
  input{width:100%;height:44px;border:1.5px solid #CBD5E1;border-radius:10px;padding:0 12px;font-size:15px;margin-bottom:8px;outline:none;}
  input:focus{border-color:#0F766E;}
  button{width:100%;height:46px;border:none;border-radius:10px;font-size:15px;font-weight:800;cursor:pointer;}
  .btn-primary{background:#0F766E;color:#fff;}
  .btn-accept{background:#059669;color:#fff;}
  .btn-sec{background:#E2E8F0;color:#334155;height:38px;font-size:13px;margin-top:6px;}
  .stop{background:#fff;border:1px solid #CBD5E1;border-radius:10px;padding:10px;margin-top:8px;font-size:13px;line-height:1.6;}
  .tel{display:inline-block;background:#EFF6FF;color:#1D4ED8;padding:2px 8px;border-radius:6px;text-decoration:none;font-weight:800;direction:ltr;}
  .toast{position:fixed;bottom:16px;left:16px;right:16px;max-width:520px;margin:0 auto;background:#0F172A;color:#fff;padding:12px 14px;border-radius:10px;font-size:13px;font-weight:700;display:none;text-align:center;}
  h2{font-size:14px;margin:14px 2px 8px;color:#334155;}
</style>
</head>
<body>
<header>
  <h1>🚚 بوابة الناقلين المعتمدين</h1>
  <p>اضغط «أقبل الجولة» لحجزها فوراً — تتحدث القائمة تلقائياً كل 10 ثوانٍ</p>
</header>
<div class="wrap">
  <div id="loginBox" class="card">
    <h2 style="margin-top:0;">🔒 دخول الناقل المعتمد (رقم الهاتف + PIN)</h2>
    <input id="dPhone" type="tel" inputmode="numeric" placeholder="رقم الهاتف (06/07/05xxxxxxxx)"/>
    <input id="dPin" type="password" inputmode="numeric" maxlength="6" placeholder="رمز PIN الرسمي (4 أرقام)"/>
    <button class="btn-primary" onclick="doDriverLogin()">دخول آمن للجولات</button>
    <div id="dLoginErr" style="color:#DC2626;font-size:12.5px;margin-top:8px;text-align:center;font-weight:700;"></div>
  </div>

  <div id="appBox" style="display:none;">
    <div class="card" style="padding:10px 14px;">
      <div class="row">
        <div><b id="whoLabel"></b></div>
        <button class="btn-sec" style="width:auto;padding:0 12px;margin:0;" onclick="logout()">تغيير</button>
      </div>
    </div>

    <div id="whSlipsWrap" style="display:none;">
      <h2>🛡️ مهام سحب من المخزن (للمعتمدين فقط)</h2>
      <div id="whSlips"></div>
    </div>

    <h2>✅ جولاتي المحجوزة</h2>
    <div id="myRoutes"></div>

    <h2>📢 الجولات المتاحة الآن</h2>
    <div id="openRoutes"></div>
  </div>
</div>
<div id="toast" class="toast"></div>

<script>
const storeKey = 'stocklam_driver_v1';
let profile = null;
let timer = null;

function showToast(msg){
  const t = document.getElementById('toast');
  t.textContent = msg; t.style.display = 'block';
  setTimeout(()=>t.style.display='none', 3200);
}
function fmt(n){ return Number(n||0).toLocaleString('fr-FR').replace(/,/g,' ') + ' DA'; }

async function doDriverLogin(){
  const phone = document.getElementById('dPhone').value.replace(/\D/g,'');
  const pin = document.getElementById('dPin').value.replace(/\D/g,'');
  const err = document.getElementById('dLoginErr');
  err.textContent = '';
  if(phone.length < 9 || pin.length < 4){ err.textContent = 'أدخل رقم الهاتف ورمز PIN (4 أرقام على الأقل)'; return; }
  try{
    const res = await fetch('/api/driver/login', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({phone, pin})
    });
    const data = await res.json();
    if(!data.success){ err.textContent = data.message || 'رقم الهاتف أو رمز PIN غير صحيح'; return; }
    profile = {name: data.driver.name, phone: data.driver.phone};
    localStorage.setItem(storeKey, JSON.stringify(profile));
    initApp();
  }catch(e){ err.textContent = 'خطأ في الاتصال بالخادم'; }
}
async function logout(){
  await fetch('/api/driver/logout', {method:'POST'});
  localStorage.removeItem(storeKey);
  profile = null;
  if(timer) clearInterval(timer);
  stopGps();
  document.getElementById('appBox').style.display='none';
  document.getElementById('loginBox').style.display='block';
}
function initApp(){
  document.getElementById('loginBox').style.display='none';
  document.getElementById('appBox').style.display='block';
  document.getElementById('whoLabel').textContent = '👤 ' + profile.name + ' • ' + profile.phone;
  loadRoutes();
  if(timer) clearInterval(timer);
  timer = setInterval(loadRoutes, 10000);
}

async function loadRoutes(){
  if(!profile) return;
  try{
    const res = await fetch('/api/driver/routes');
    if(res.status === 401){
      localStorage.removeItem(storeKey);
      document.getElementById('appBox').style.display='none';
      document.getElementById('loginBox').style.display='block';
      return;
    }
    const data = await res.json();
    renderSlips(data.warehouse_slips || []);
    renderMy(data.my_routes || []);
    renderOpen(data.open_routes || []);
  }catch(e){
    console.warn(e);
  }
}

function renderSlips(list){
  const wrap = document.getElementById('whSlipsWrap');
  const el = document.getElementById('whSlips');
  if(!wrap || !el) return;
  if(!list.length){ wrap.style.display='none'; el.innerHTML=''; return; }
  wrap.style.display='block';
  el.innerHTML = list.map(s => {
    const urg = s.is_urgent ? `<span class="badge" style="background:#FEE2E2;color:#B91C1C;">🚨 مستعجل ${s.driver_fee_da} DA</span>` : '';
    const itemsHtml = (s.items||[]).map(it => `• <b>${it.name}</b> ×${it.qty}`).join('<br/>');
    const st = (s.driver_stage||'WAITING').toUpperCase();
    let actHtml = '';
    let border = '#10B981';
    if(st === 'WAITING'){
      actHtml = `<button class="btn-primary" style="margin-top:8px;background:#0F766E;" onclick="slipAction(${s.slip_id},'accept')">✅ قبول المهمة والانطلاق للمخزن</button>`;
    } else if(st === 'ACCEPTED'){
      border = '#D97706';
      actHtml = `<div style="margin-top:6px;font-weight:800;color:#92400E;">🟡 مقبولة باسمك — متّجه للمخزن</div>
                 <button class="btn-primary" style="margin-top:6px;background:#0284C7;" onclick="slipAction(${s.slip_id},'onway')">🚚 استلمت السلعة — جاي في الطريق للمحل</button>`;
    } else if(st === 'ON_THE_WAY'){
      border = '#0284C7';
      actHtml = `<div style="margin-top:6px;font-weight:800;color:#0369A1;">🚚 في الطريق إلى محل الطاهير — سلّم السلعة + البون الورقي (N° BL)</div>`;
    }
    const otpHtml = s.pickup_otp ? `<div style="margin-top:6px;background:#F0FDFA;border:1.5px solid #5EEAD4;border-radius:8px;padding:6px 10px;text-align:center;font-weight:900;color:#0F766E;font-size:15px;">🔑 رمز التسليم: <span dir="ltr" style="letter-spacing:3px;">${s.pickup_otp}</span></div>` : '';
    return `
      <div class="card" style="border:2px solid ${border};">
        <div class="row"><b>📥 ${s.slip_ref} — ${s.source_name}</b>${urg}</div>
        <div class="meta">📍 ${s.source_address||''}</div>
        <div class="stop">${itemsHtml}</div>
        ${otpHtml}
        ${s.notes ? `<div class="meta" style="margin-top:6px;">📝 ${s.notes}</div>` : ''}
        ${actHtml}
      </div>`;
  }).join('');
}

async function slipAction(id, act){
  const res = await fetch('/api/driver/slips/' + id + '/' + act, { method:'POST' });
  const data = await res.json();
  toast(data.success ? (act==='accept' ? 'تم قبول المهمة ✓' : 'تم تحديث الحالة: جاي في الطريق 🚚') : (data.message||'خطأ'));
  loadRoutes();
}

function stopCheckKey(routeId, idx){ return `stocklam_stop_${routeId}_${idx}`; }
function isStopDone(routeId, idx){ return localStorage.getItem(stopCheckKey(routeId, idx)) === '1'; }
function toggleStopDone(routeId, idx, checked){
  if(checked) localStorage.setItem(stopCheckKey(routeId, idx), '1');
  else localStorage.removeItem(stopCheckKey(routeId, idx));
  loadRoutes();
}

function renderMy(list){
  const el = document.getElementById('myRoutes');
  if(!list.length){
    el.innerHTML = '<div class="card" style="color:#64748B;text-align:center;">لا توجد جولة محجوزة باسمك حالياً.</div>';
    return;
  }
  el.innerHTML = list.map(r => {
    const stopsArr = r.stops || [];
    let doneCount = 0;
    const stopsHtml = stopsArr.map((s,i)=>{
      const done = isStopDone(r.route_id, i);
      if(done) doneCount++;
      return `
      <div class="stop" style="${done ? 'background:#ECFDF5;border-color:#6EE7B7;' : ''}">
        <label style="display:flex;align-items:center;gap:8px;cursor:pointer;font-weight:800;color:${done ? '#065F46' : '#0F172A'};margin-bottom:4px;">
          <input type="checkbox" ${done ? 'checked' : ''} onchange="toggleStopDone(${r.route_id},${i},this.checked)" style="width:20px;height:20px;margin:0;accent-color:#059669;"/>
          <span>${done ? '✓ تم التسليم — ' : ''}${i+1}. ${s.order_number||''} — ${s.zone||''}</span>
        </label>
        📍 ${s.address||'—'} ${(() => { const q = encodeURIComponent(((s.zone||'') + ' ' + (s.address||'') + ' Jijel Algeria').trim()); return `<a href="https://www.google.com/maps/search/?api=1&query=${q}" target="_blank" style="display:inline-block;margin-right:6px;background:#DBEAFE;color:#1D4ED8;padding:1px 7px;border-radius:6px;font-size:11px;font-weight:800;text-decoration:none;">🗺️ خريطة</a>`; })()}<br/>
        👤 ${s.client_name||''} ${s.client_phone ? `<a class="tel" dir="ltr" style="direction:ltr;unicode-bidi:isolate;white-space:nowrap;" href="tel:${s.client_phone}">${s.client_phone}</a>`:''}<br/>
        💳 <b>${s.pay_label||''}</b>
      </div>`;
    }).join('');
    const allDone = stopsArr.length > 0 && doneCount >= stopsArr.length;
    const btnDoneAttr = allDone ? '' : 'disabled style="margin-top:10px;opacity:.55;background:#94A3B8;cursor:not-allowed;"';
    const btnDoneText = allDone
      ? `✓ تأكيد إنهاء الجولة (${doneCount}/${stopsArr.length})`
      : `🔒 أكمل تسليم المحطات أولاً (${doneCount}/${stopsArr.length})`;
    return `
      <div class="card mine">
        <div class="row">
          <span class="badge ok">محجوزة لك • ${r.route_code}</span>
          <span class="fee"><bdi dir="ltr" style="direction:ltr;unicode-bidi:isolate;white-space:nowrap;">${fmt(r.driver_fee_da)}</bdi></span>
        </div>
        <div class="meta"><b>${r.corridor_label}</b><br/>
          📌 ${r.stops_count} محطة • ${r.load_type} • ${r.period_label}
          ${r.cod_total_da>0 ? `<br/>💰 تحصيل PL: <bdi dir="ltr" style="direction:ltr;unicode-bidi:isolate;font-weight:800;">${fmt(r.cod_total_da)}</bdi>`:''}
        </div>
        ${stopsHtml}
        <div id="gpsBox_${r.route_id}" style="margin-top:8px;padding:8px 10px;border-radius:8px;background:#F8FAFC;border:1px solid #CBD5E1;font-size:12px;display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <span id="gpsLbl_${r.route_id}">📍 مشاركة الموقع أثناء الجولة (اختياري)</span>
          <button type="button" onclick="toggleGps(${r.route_id})" style="width:auto;height:30px;padding:0 10px;font-size:12px;border-radius:7px;background:${activeGpsRoute===r.route_id?'#DC2626':'#0F766E'};color:#fff;">
            ${activeGpsRoute===r.route_id?'إيقاف':'تفعيل GPS'}
          </button>
        </div>
        <button class="btn-primary" ${btnDoneAttr} onclick="doneRoute(${r.route_id}, ${stopsArr.length})">${btnDoneText}</button>
        <button class="btn-sec" onclick="releaseRoute(${r.route_id})">↩ إلغاء الحجز وإعادتها للبقية</button>
      </div>`;
  }).join('');
}

function renderOpen(list){
  const el = document.getElementById('openRoutes');
  if(!list.length){
    el.innerHTML = '<div class="card" style="color:#64748B;text-align:center;">لا توجد جولات متاحة حالياً — ستظهر هنا فور نشرها.</div>';
    return;
  }
  el.innerHTML = list.map(r => `
    <div class="card">
      <div class="row">
        <span class="badge">${r.period_label} • ${r.route_code}</span>
        <span class="fee">${fmt(r.driver_fee_da)}</span>
      </div>
      <div class="meta">
        <b style="font-size:15px;">${r.corridor_label}</b><br/>
        📌 ${r.stops_count} محطة • 📦 ${r.load_type}
      </div>
      <button class="btn-accept" onclick="claimRoute(${r.route_id})">✅ أقبل الجولة وأجي للمحل</button>
    </div>`).join('');
}

async function claimRoute(id){
  const res = await fetch('/api/driver/routes/' + id + '/claim', {
    method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({driver_name: profile.name, driver_phone: profile.phone})
  });
  const data = await res.json();
  showToast(data.message || (data.success ? 'تم الحجز' : 'تعذّر الحجز'));
  loadRoutes();
}
async function releaseRoute(id){
  if(!confirm('هل تريد حقاً إلغاء حجز هذه الجولة وإعادتها لباقي الناقلين؟')) return;
  stopGps();
  const res = await fetch('/api/driver/routes/' + id + '/release', {
    method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({driver_phone: profile.phone})
  });
  const data = await res.json();
  showToast(data.message || 'تم');
  loadRoutes();
}
async function doneRoute(id, totalStops){
  if(!confirm('تأكيد نهائي: هل تم تسليم جميع الشحنات (' + (totalStops||'') + ') فعلياً واستلام مبالغ PL؟\nلا يمكن التراجع بعد إنهاء الجولة.')) return;
  stopGps();
  const res = await fetch('/api/driver/routes/' + id + '/complete', {
    method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({driver_phone: profile.phone})
  });
  const data = await res.json();
  if(data.success){
    for(let i=0;i<(totalStops||0);i++){ localStorage.removeItem(stopCheckKey(id, i)); }
  }
  showToast(data.message || 'تم');
  loadRoutes();
}

let activeGpsRoute = null;
let gpsTimer = null;
function stopGps(){
  activeGpsRoute = null;
  if(gpsTimer){ clearInterval(gpsTimer); gpsTimer = null; }
}
function sendGpsOnce(routeId){
  if(!navigator.geolocation || !profile) return;
  navigator.geolocation.getCurrentPosition(async pos => {
    try{
      await fetch('/api/driver/routes/' + routeId + '/location', {
        method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({
          driver_phone: profile.phone,
          lat: pos.coords.latitude,
          lng: pos.coords.longitude,
          accuracy_m: pos.coords.accuracy
        })
      });
      const el = document.getElementById('gpsLbl_' + routeId);
      if(el) el.textContent = '🟢 مشاركة الموقع مفعّلة (' + new Date().toLocaleTimeString('fr-FR') + ')';
    }catch(e){}
  }, err => {
    showToast('تعذّر قراءة GPS (تأكد من HTTPS وإذن الموقع)');
    stopGps();
    loadRoutes();
  }, {enableHighAccuracy:true, timeout:10000});
}
function toggleGps(routeId){
  if(activeGpsRoute === routeId){
    stopGps();
    showToast('تم إيقاف مشاركة الموقع');
    loadRoutes();
    return;
  }
  if(!navigator.geolocation){
    showToast('المتصفح لا يدعم تحديد الموقع GPS');
    return;
  }
  if(location.protocol !== 'https:' && location.hostname !== 'localhost' && location.hostname !== '127.0.0.1'){
    showToast('ملاحظة: GPS يعمل على HTTPS (Cloudflare Tunnel) فقط في الهواتف.');
  }
  stopGps();
  activeGpsRoute = routeId;
  sendGpsOnce(routeId);
  gpsTimer = setInterval(() => sendGpsOnce(routeId), 30000);
  loadRoutes();
}

(function(){
  try{
    const saved = JSON.parse(localStorage.getItem(storeKey)||'null');
    if(saved && saved.name && saved.phone){ profile = saved; initApp(); }
  }catch(e){}
})();
</script>
</body>
</html>
"""


ADMIN_MAP_HTML = r"""<!doctype html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>تتبع الناقلين (للأدمن فقط) — StockLam</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"/>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>
  *{box-sizing:border-box;font-family:'Segoe UI',Tahoma,Arial,sans-serif;}
  body{margin:0;background:#F1F5F9;color:#0F172A;}
  header{background:#0F172A;color:#fff;padding:12px 16px;display:flex;justify-content:space-between;align-items:center;gap:10px;}
  header h1{margin:0;font-size:16px;font-weight:800;}
  .wrap{display:flex;height:calc(100vh - 54px);}
  #sidebar{width:320px;max-width:100%;background:#fff;border-left:1px solid #CBD5E1;overflow-y:auto;padding:12px;}
  #map{flex:1;height:100%;}
  .drv{border:1px solid #CBD5E1;border-radius:10px;padding:10px;margin-bottom:10px;background:#F8FAFC;cursor:pointer;}
  .drv.live{border-color:#10B981;background:#ECFDF5;}
  .badge{font-size:11px;font-weight:800;padding:2px 8px;border-radius:999px;background:#E2E8F0;color:#334155;}
  .badge.live{background:#D1FAE5;color:#065F46;}
  #loginOverlay{position:fixed;inset:0;background:rgba(15,23,42,.88);display:flex;align-items:center;justify-content:center;z-index:9999;}
  .lbox{background:#fff;border-radius:14px;padding:22px;width:92%;max-width:360px;box-shadow:0 12px 32px rgba(0,0,0,.3);}
  input{width:100%;height:42px;border:1.5px solid #CBD5E1;border-radius:8px;padding:0 12px;font-size:14px;margin-bottom:10px;}
  button{width:100%;height:42px;border:none;border-radius:8px;background:#0F766E;color:#fff;font-size:14px;font-weight:800;cursor:pointer;}
  .logout{width:auto;height:32px;padding:0 12px;background:#334155;font-size:12px;}
  @media(max-width:720px){.wrap{flex-direction:column;}#sidebar{width:100%;height:38%;border-left:none;border-top:1px solid #CBD5E1;}}
</style>
</head>
<body>
<div id="loginOverlay">
  <div class="lbox">
    <h2 style="margin:0 0 6px;color:#0F766E;font-size:18px;">🔒 تتبع الناقلين (للأدمن فقط)</h2>
    <p style="margin:0 0 14px;color:#64748B;font-size:12.5px;">أدخل بيانات مدير النظام (Admin) لعرض الخريطة المباشرة.</p>
    <input id="uName" placeholder="اسم المستخدم (admin)" value="admin"/>
    <input id="uPass" type="password" placeholder="كلمة السر"/>
    <button onclick="doLogin()">دخول الأدمن</button>
    <div id="lErr" style="color:#DC2626;font-size:12px;margin-top:8px;text-align:center;"></div>
  </div>
</div>

<header>
  <h1>🛰️ تتبع الناقلين المعتمدين — خريطة الأدمن</h1>
  <div style="display:flex;align-items:center;gap:8px;">
    <span id="statTxt" style="font-size:12px;color:#CBD5E1;">—</span>
    <button class="logout" onclick="doLogout()">خروج</button>
  </div>
</header>
<div class="wrap">
  <div id="sidebar">
    <div style="background:#F0FDFA;border:1px solid #99F6E4;border-radius:10px;padding:10px;margin-bottom:10px;">
      <div style="font-size:12.5px;font-weight:800;color:#0F766E;margin-bottom:6px;">🔑 إضافة / تعديل PIN للناقل</div>
      <input id="pinName" placeholder="اسم الناقل" style="height:34px;font-size:12.5px;margin-bottom:5px;"/>
      <input id="pinPhone" placeholder="رقم الهاتف" style="height:34px;font-size:12.5px;margin-bottom:5px;"/>
      <input id="pinCode" placeholder="رمز PIN (4-6 أرقام)" maxlength="6" style="height:34px;font-size:12.5px;margin-bottom:6px;"/>
      <button onclick="saveDriverPin()" style="height:34px;font-size:12.5px;">حفظ رمز PIN</button>
      <div id="pinMsg" style="font-size:11.5px;margin-top:4px;font-weight:700;"></div>
    </div>
    <div id="drvList"><div style="color:#64748B;text-align:center;margin-top:14px;">جاري تحميل الناقلين النشطين…</div></div>
  </div>
  <div id="map"></div>
</div>

<script>
const map = L.map('map').setView([36.774, 5.899], 11);
L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
  maxZoom: 18,
  attribution: '© OpenStreetMap'
}).addTo(map);
const markers = {};
let timer = null;

async function doLogin(){
  const username = document.getElementById('uName').value.trim();
  const password = document.getElementById('uPass').value;
  const err = document.getElementById('lErr');
  err.textContent = '';
  try{
    const res = await fetch('/api/admin/map-login', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({username, password})
    });
    const data = await res.json();
    if(!data.success){ err.textContent = data.message || 'بيانات غير صحيحة'; return; }
    document.getElementById('loginOverlay').style.display = 'none';
    loadDrivers();
    if(timer) clearInterval(timer);
    timer = setInterval(loadDrivers, 15000);
  }catch(e){ err.textContent = 'خطأ في الاتصال'; }
}

async function doLogout(){
  await fetch('/api/admin/map-logout', {method:'POST'});
  location.reload();
}

async function loadDrivers(){
  const res = await fetch('/api/admin/drivers-locations');
  if(res.status === 401 || res.status === 403){
    document.getElementById('loginOverlay').style.display = 'flex';
    return;
  }
  const data = await res.json();
  const list = data.drivers || [];
  document.getElementById('statTxt').textContent = `نشط: ${list.length}`;
  const sb = document.getElementById('drvList');
  if(!list.length){
    sb.innerHTML = '<div style="color:#64748B;text-align:center;margin-top:20px;">لا توجد جولات محجوزة حالياً.</div>';
    return;
  }
  const activeIds = new Set();
  sb.innerHTML = list.map(d => {
    activeIds.add(String(d.route_id));
    const hasGps = d.lat !== null && d.lng !== null;
    if(hasGps){
      const popup = `<b>${d.driver_name}</b> (${d.driver_phone})<br/>${d.corridor_label}<br/>آخر تحديث: ${d.last_location_at||'-'}<br/><a target="_blank" href="https://maps.google.com/?q=${d.lat},${d.lng}">فتح في Google Maps</a>`;
      if(markers[d.route_id]){
        markers[d.route_id].setLatLng([d.lat, d.lng]).setPopupContent(popup);
      } else {
        markers[d.route_id] = L.marker([d.lat, d.lng]).addTo(map).bindPopup(popup);
      }
    }
    return `
      <div class="drv ${hasGps ? 'live' : ''}" onclick="focusDrv(${d.route_id}, ${d.lat}, ${d.lng})">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <b>🚚 ${d.driver_name}</b>
          <span class="badge ${hasGps ? 'live' : ''}">${hasGps ? '🟢 GPS مباشر' : 'بدون إشارة GPS'}</span>
        </div>
        <div style="font-size:12px;color:#334155;margin-top:4px;">${d.corridor_label}</div>
        <div style="font-size:11.5px;color:#64748B;margin-top:3px;">
          ${d.route_code} • ${d.driver_phone}<br/>
          ${hasGps ? `آخر تحديث: ${d.last_location_at||''} (±${Math.round(d.accuracy_m||0)}م)` : 'بانتظار تفعيل GPS من هاتف الناقل (يتطلب HTTPS)'}
        </div>
      </div>`;
  }).join('');
  Object.keys(markers).forEach(k => { if(!activeIds.has(k)){ map.removeLayer(markers[k]); delete markers[k]; } });
}

async function saveDriverPin(){
  const name = document.getElementById('pinName').value.trim();
  const phone = document.getElementById('pinPhone').value.trim();
  const pin = document.getElementById('pinCode').value.trim();
  const msg = document.getElementById('pinMsg');
  msg.textContent = '';
  const res = await fetch('/api/admin/driver-pin', {
    method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({name, phone, pin})
  });
  const data = await res.json();
  msg.style.color = data.success ? '#059669' : '#DC2626';
  msg.textContent = data.message || (data.success ? 'تم الحفظ' : 'خطأ');
  if(data.success){
    document.getElementById('pinCode').value = '';
  }
}

function focusDrv(id, lat, lng){
  if(lat !== null && lng !== null){
    map.setView([lat, lng], 14);
    if(markers[id]) markers[id].openPopup();
  }
}

// Try existing cookie session automatically
fetch('/api/admin/drivers-locations').then(r => {
  if(r.ok){
    document.getElementById('loginOverlay').style.display = 'none';
    loadDrivers();
    timer = setInterval(loadDrivers, 15000);
  }
}).catch(()=>{});
</script>
</body>
</html>
"""
