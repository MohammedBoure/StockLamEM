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
                    Published_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (Route_ID),
                    UNIQUE KEY uq_route_code (Route_Code),
                    KEY idx_status (Status)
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

    return {"success": True, "open_routes": open_routes, "my_routes": my_routes}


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
                    SET Status='OPEN', Claimed_By_Name='', Claimed_By_Phone='', Claimed_At=NULL
                    WHERE Route_ID=%s AND Status='CLAIMED'
                    """,
                    (int(route_id),),
                )
            else:
                cur.execute(
                    """
                    UPDATE Driver_Routes_Board
                    SET Status='OPEN', Claimed_By_Name='', Claimed_By_Phone='', Claimed_At=NULL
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
                SET Status='COMPLETED'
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
    <h2 style="margin-top:0;">بيانات السائق (تُحفظ على هاتفك)</h2>
    <input id="dName" placeholder="الاسم الكامل (مثال: كريم بوعلام)"/>
    <input id="dPhone" type="tel" inputmode="numeric" placeholder="رقم الهاتف (06/07/05xxxxxxxx)"/>
    <button class="btn-primary" onclick="saveProfile()">حفظ والدخول للجولات</button>
  </div>

  <div id="appBox" style="display:none;">
    <div class="card" style="padding:10px 14px;">
      <div class="row">
        <div><b id="whoLabel"></b></div>
        <button class="btn-sec" style="width:auto;padding:0 12px;margin:0;" onclick="logout()">تغيير</button>
      </div>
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

function saveProfile(){
  const name = document.getElementById('dName').value.trim();
  const phone = document.getElementById('dPhone').value.replace(/\D/g,'');
  if(!name || phone.length < 9){ showToast('أدخل الاسم ورقم الهاتف الصحيح'); return; }
  profile = {name, phone};
  localStorage.setItem(storeKey, JSON.stringify(profile));
  initApp();
}
function logout(){
  localStorage.removeItem(storeKey);
  profile = null;
  if(timer) clearInterval(timer);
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
    const res = await fetch('/api/driver/routes?phone=' + encodeURIComponent(profile.phone));
    const data = await res.json();
    renderMy(data.my_routes || []);
    renderOpen(data.open_routes || []);
  }catch(e){
    console.warn(e);
  }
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
        📍 ${s.address||'—'}<br/>
        👤 ${s.client_name||''} ${s.client_phone ? `<a class="tel" href="tel:${s.client_phone}">${s.client_phone}</a>`:''}<br/>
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
          <span class="fee">${fmt(r.driver_fee_da)}</span>
        </div>
        <div class="meta"><b>${r.corridor_label}</b><br/>
          📌 ${r.stops_count} محطة • ${r.load_type} • ${r.period_label}
          ${r.cod_total_da>0 ? `<br/>💰 تحصيل PL: <b dir="ltr">${fmt(r.cod_total_da)}</b>`:''}
        </div>
        ${stopsHtml}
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
