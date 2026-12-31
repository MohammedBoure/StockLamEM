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
import socket
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional

_DRIVER_PORTAL_SCHEMA_LOCK = threading.Lock()


def ensure_driver_portal_schema(db: Any) -> None:
    """Create Driver_Routes_Board table if it does not exist yet (thread-safe)."""
    if not db:
        return
    if getattr(db, "_driver_portal_schema_ready", None) is True:
        return
    with _DRIVER_PORTAL_SCHEMA_LOCK:
        if getattr(db, "_driver_portal_schema_ready", None) is True:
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
                        Sheet_Printed_At DATETIME NULL,
                        Sheet_Printed_By VARCHAR(120) DEFAULT '',
                        Sheet_Print_Count INT DEFAULT 0,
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
                    "ALTER TABLE Driver_Routes_Board ADD COLUMN Sheet_Printed_At DATETIME NULL",
                    "ALTER TABLE Driver_Routes_Board ADD COLUMN Sheet_Printed_By VARCHAR(120) DEFAULT ''",
                    "ALTER TABLE Driver_Routes_Board ADD COLUMN Sheet_Print_Count INT DEFAULT 0",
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
                try:
                    db._driver_portal_schema_ready = True
                except Exception:
                    pass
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


def get_route_by_code(db: Any, raw_code: str) -> Optional[Dict[str, Any]]:
    """Lookup a route in Driver_Routes_Board by its Route_Code (case-insensitive)."""
    ensure_driver_portal_schema(db)
    code = str(raw_code or "").strip().upper()
    if code.startswith("ROUTE:"):
        code = code[6:].strip()
    if not code or not db:
        return None
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """
                SELECT Route_ID, Route_Code, Corridor_Label, Period_Label, Stops_Count,
                       Load_Type, Driver_Fee_DA, COD_Total_DA, Private_Stops_JSON,
                       Status, Claimed_By_Name, Claimed_By_Phone, Claimed_At,
                       Published_At, Sheet_Printed_At, Sheet_Printed_By, Sheet_Print_Count
                FROM Driver_Routes_Board
                WHERE UPPER(Route_Code) = %s
                LIMIT 1
                """,
                (code,),
            )
            row = cur.fetchone()
            if not row:
                return None
            try:
                stops = json.loads(row.get("Private_Stops_JSON") or "[]")
            except Exception:
                stops = []
            row["stops"] = stops if isinstance(stops, list) else []
            return row
        finally:
            cur.close()


def mark_route_sheet_printed(db: Any, route_id: int, printed_by: str = "") -> int:
    """Increment Sheet_Print_Count and record timestamp/user. Returns new print count."""
    ensure_driver_portal_schema(db)
    if not db or not route_id:
        return 0
    with db.get_db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute(
                """
                UPDATE Driver_Routes_Board
                SET Sheet_Print_Count = COALESCE(Sheet_Print_Count, 0) + 1,
                    Sheet_Printed_At = NOW(),
                    Sheet_Printed_By = %s
                WHERE Route_ID = %s
                """,
                (str(printed_by or "")[:120], int(route_id)),
            )
            cur.execute(
                "SELECT COALESCE(Sheet_Print_Count, 0) FROM Driver_Routes_Board WHERE Route_ID = %s",
                (int(route_id),),
            )
            r = cur.fetchone()
            conn.commit()
            return int(r[0]) if r else 1
        finally:
            cur.close()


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


TAHER_SHOP_LAT = 36.7717
TAHER_SHOP_LNG = 5.8992
MAX_CLAIM_DIST_NORMAL_KM = 8.0
MAX_CLAIM_DIST_URGENT_KM = 5.0


def claim_route_atomic(
    db: Any,
    route_id: int,
    driver_name: str,
    driver_phone: str,
    driver_lat: Optional[float] = None,
    driver_lng: Optional[float] = None,
) -> Dict[str, Any]:
    """Atomically lock an OPEN route for one driver (prevents double-claiming and blocks distant drivers)."""
    ensure_driver_portal_schema(db)
    name = str(driver_name or "").strip()
    phone = _normalize_phone(driver_phone)
    if not name or len(phone) < 9:
        return {"success": False, "status_code": 400, "message": "أدخل الاسم الكامل ورقم الهاتف (10 أرقام)"}

    # Auto-block drivers who are too far from the Taher shop
    parsed_lat: Optional[float] = None
    parsed_lng: Optional[float] = None
    if driver_lat is not None and driver_lng is not None:
        try:
            la, lo = float(driver_lat), float(driver_lng)
            if -90.0 <= la <= 90.0 and -180.0 <= lo <= 180.0:
                parsed_lat, parsed_lng = la, lo
        except (TypeError, ValueError):
            parsed_lat = parsed_lng = None

    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            if parsed_lat is not None and parsed_lng is not None:
                from ._geofence import haversine_km
                cur.execute(
                    "SELECT Corridor_Label, Period_Label, Load_Type FROM Driver_Routes_Board WHERE Route_ID = %s LIMIT 1",
                    (int(route_id),),
                )
                meta = cur.fetchone() or {}
                meta_txt = f"{meta.get('Corridor_Label') or ''} {meta.get('Period_Label') or ''} {meta.get('Load_Type') or ''}".lower()
                is_urgent = ("urgent" in meta_txt) or ("مستعجل" in meta_txt) or ("عاجل" in meta_txt)
                max_km = MAX_CLAIM_DIST_URGENT_KM if is_urgent else MAX_CLAIM_DIST_NORMAL_KM
                dist_km = round(haversine_km(parsed_lat, parsed_lng, TAHER_SHOP_LAT, TAHER_SHOP_LNG), 1)
                if dist_km > max_km:
                    return {
                        "success": False,
                        "status_code": 403,
                        "message": (
                            f"لا يمكنك قبول الجولة لأنك بعيد عن المحل بـ {dist_km} كم "
                            f"(الحد الأقصى: {int(max_km)} كم) — الأولوية للسائقين القريبين."
                        ),
                        "distance_km": dist_km,
                        "max_distance_km": max_km,
                    }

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

    from ._geofence import verify_driver_gps_for_zone

    drivers = []
    for r in rows:
        lat_val = float(r["Last_Lat"]) if r.get("Last_Lat") is not None else None
        lng_val = float(r["Last_Lng"]) if r.get("Last_Lng") is not None else None
        geo = verify_driver_gps_for_zone(lat_val, lng_val, str(r.get("Corridor_Label") or ""))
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
            "lat": lat_val,
            "lng": lng_val,
            "accuracy_m": float(r["Last_Accuracy_M"]) if r.get("Last_Accuracy_M") is not None else None,
            "last_location_at": str(r.get("Last_Location_At") or "")[:19] if r.get("Last_Location_At") else None,
            **geo,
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
