# -*- coding: utf-8 -*-
"""Mobile Web Portal for External Warehouse Pickup Verification (`/pickup`).

Used on smartphones at Boucharka warehouse (`ETS_KENIOUA`) and Jijel shop (`JIJEL_CASINO`):
- Shows ONLY items belonging to that warehouse + client name (NO prices/wallet/debts).
- Read-only `verify` before `confirm` so staff see items first, then lock the token in 1 tap.
- Blocks duplicate/reused/forged/cancelled slips instantly with red alert + timestamp.
"""
from __future__ import annotations

EXTERNAL_PICKUP_PORTAL_HTML = """<!doctype html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1"/>
<title>التحقق من وصل الاستلام — المخازن</title>
<style>
  *{box-sizing:border-box;font-family:"Segoe UI",Tahoma,Arial,sans-serif}
  body{margin:0;background:#f1f5f9;color:#0f172a;padding:12px}
  .card{background:#fff;border:1px solid #cbd5e1;border-radius:14px;padding:14px;margin-bottom:12px;box-shadow:0 2px 8px rgba(15,23,42,.06)}
  .hdr{background:linear-gradient(135deg,#0f766e,#0d9488);color:#fff;border:none}
  h1{margin:0;font-size:1.15rem}
  .sub{font-size:.82rem;opacity:.92;margin-top:4px}
  label{display:block;font-size:.82rem;font-weight:700;color:#334155;margin:8px 0 4px}
  input,textarea{width:100%;padding:11px 12px;border:1.5px solid #cbd5e1;border-radius:10px;font-size:1rem;background:#fff}
  input:focus,textarea:focus{outline:none;border-color:#0f766e;background:#f0fdfa}
  .row{display:flex;gap:8px;margin-top:10px}
  button{border:none;border-radius:10px;padding:12px 14px;font-size:.98rem;font-weight:800;cursor:pointer;flex:1}
  .btn-primary{background:#0f766e;color:#fff}
  .btn-confirm{background:#16a34a;color:#fff;font-size:1.05rem;padding:14px}
  .btn-slate{background:#e2e8f0;color:#1e293b;flex:0 0 auto}
  .banner{border-radius:12px;padding:12px;font-weight:800;font-size:.98rem;margin-bottom:10px}
  .ok{background:#dcfce7;color:#166534;border:1.5px solid #16a34a}
  .bad{background:#fee2e2;color:#991b1b;border:1.5px solid #dc2626}
  .warn{background:#fef3c7;color:#92400e;border:1.5px solid #d97706}
  .meta{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:8px 0;font-size:.88rem}
  .mitem{background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:8px}
  .mitem b{display:block;font-size:.75rem;color:#64748b;margin-bottom:2px}
  table{width:100%;border-collapse:collapse;margin-top:8px;font-size:.9rem}
  th,td{border:1px solid #e2e8f0;padding:8px;text-align:right}
  th{background:#0f172a;color:#fff;font-size:.82rem}
  .qty{text-align:center;font-weight:900;color:#0f766e;font-size:1rem}
  .rec{display:flex;justify-content:space-between;align-items:center;padding:8px 0;border-bottom:1px solid #e2e8f0;font-size:.84rem;gap:8px}
  .pill{padding:3px 8px;border-radius:999px;font-size:.74rem;font-weight:800;white-space:nowrap}
  .p-ok{background:#dcfce7;color:#166534}
  .p-wait{background:#fef3c7;color:#92400e}
  .p-bad{background:#fee2e2;color:#991b1b}
  .hide{display:none}
</style>
</head>
<body>
  <div class="card hdr">
    <h1>🔐 التحقق من وصل الاستلام (بوشرقة / جيجل)</h1>
    <div class="sub">يُسلَّم كل وصل مرة واحدة فقط — لا تظهر الأسعار أو الحسابات هنا</div>
  </div>

  <div class="card">
    <label>كود وصل الاستلام (أو امسح QR بالهاتف)</label>
    <input id="inpCode" dir="ltr" placeholder="EP-BK0001-XXXXXX" autocomplete="off"/>
    <label>اسم المسؤول المُسلِّم</label>
    <input id="inpBy" placeholder="مثال: أمين مخزن بوشرقة"/>
    <div class="row">
      <button class="btn-primary" onclick="doVerify()">🔍 فحص الوصل</button>
      <button class="btn-slate" onclick="clearAll()">مسح</button>
    </div>
  </div>

  <div id="resultCard" class="card hide">
    <div id="resBanner" class="banner"></div>
    <div id="resBody"></div>
    <div id="confirmBox" class="hide" style="margin-top:12px">
      <label>رقم السيريال (اختياري — يُحفظ ويصل للمحل الرئيسي)</label>
      <textarea id="inpSerial" rows="2" placeholder="أدخل أو امسح السيريات المسلمة..."></textarea>
      <div class="row">
        <button id="btnConfirm" class="btn-confirm" onclick="doConfirm()">✅ تأكيد التسليم وإقفال الوصل</button>
      </div>
    </div>
  </div>

  <div class="card">
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
      <b style="font-size:.92rem">آخر وصولات الاستلام الخارجية</b>
      <button class="btn-slate" style="padding:5px 10px;font-size:.78rem" onclick="loadRecent()">تحديث</button>
    </div>
    <div id="recentList" style="color:#64748b;font-size:.85rem">جاري التحميل...</div>
  </div>

<script>
const esc = s => String(s ?? '').replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
let currentCode = '';

function renderData(d) {
  if (!d) return '';
  const items = (d.items || []).map(it => `
    <tr>
      <td><b>${esc(it.name)}</b></td>
      <td dir="ltr" style="text-align:center;font-size:.8rem">${esc(it.code)}</td>
      <td class="qty">${esc(it.qty)}</td>
    </tr>`).join('');
  return `
    <div class="meta">
      <div class="mitem"><b>المخزن</b>${esc(d.source_short)}</div>
      <div class="mitem"><b>الزبون</b>${esc(d.client_name)}</div>
      <div class="mitem"><b>رقم البون</b><span dir="ltr">${esc(d.order_number)}</span></div>
      <div class="mitem"><b>الكود</b><span dir="ltr">${esc(d.token_code)}</span></div>
    </div>
    <table>
      <thead><tr><th>المنتج</th><th>المرجع</th><th>الكمية</th></tr></thead>
      <tbody>${items || '<tr><td colspan="3" style="text-align:center">—</td></tr>'}</tbody>
    </table>
    ${d.picked_up_at ? `<div style="margin-top:8px;font-size:.84rem;color:#334155"><b>سُلِّم بتاريخ:</b> ${esc(d.picked_up_at)} • <b>المسؤول:</b> ${esc(d.picked_up_by || '—')}${d.serial_notes ? `<br/><b>السيريال:</b> ${esc(d.serial_notes)}` : ''}</div>` : ''}
  `;
}

function showResult(status, msg, data) {
  const card = document.getElementById('resultCard');
  const ban = document.getElementById('resBanner');
  const body = document.getElementById('resBody');
  const cbox = document.getElementById('confirmBox');
  card.classList.remove('hide');
  ban.textContent = msg;
  if (status === 'VALID' || status === 'CONFIRMED') {
    ban.className = 'banner ok';
  } else if (status === 'ALREADY_PICKED_UP' || status === 'CANCELLED' || status === 'NOT_FOUND') {
    ban.className = 'banner bad';
  } else {
    ban.className = 'banner warn';
  }
  body.innerHTML = renderData(data);
  if (status === 'VALID') {
    cbox.classList.remove('hide');
  } else {
    cbox.classList.add('hide');
  }
}

async function doVerify() {
  const code = document.getElementById('inpCode').value.trim();
  if (!code) return;
  currentCode = code;
  const r = await fetch('/api/pickup/verify', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({code})
  });
  const j = await r.json();
  showResult(j.status, j.message, j.data);
}

async function doConfirm() {
  const code = currentCode || document.getElementById('inpCode').value.trim();
  const by = document.getElementById('inpBy').value.trim();
  const ser = document.getElementById('inpSerial').value.trim();
  if (!code) return;
  if (by) localStorage.setItem('sl_pickup_by', by);
  const btn = document.getElementById('btnConfirm');
  btn.disabled = true;
  try {
    const r = await fetch('/api/pickup/confirm', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({code, confirmed_by: by, serial_notes: ser})
    });
    const j = await r.json();
    showResult(j.status, j.message, j.data);
    document.getElementById('inpSerial').value = '';
    loadRecent();
  } finally {
    btn.disabled = false;
  }
}

function clearAll() {
  document.getElementById('inpCode').value = '';
  document.getElementById('inpSerial').value = '';
  document.getElementById('resultCard').classList.add('hide');
  currentCode = '';
  document.getElementById('inpCode').focus();
}

async function loadRecent() {
  try {
    const r = await fetch('/api/pickup/recent');
    const j = await r.json();
    const list = j.pickups || [];
    if (!list.length) {
      document.getElementById('recentList').innerHTML = 'لا توجد وصولات خارجية بعد.';
      return;
    }
    document.getElementById('recentList').innerHTML = list.map(p => {
      const cls = p.status === 'PICKED_UP' ? 'p-ok' : (p.status === 'CANCELLED' ? 'p-bad' : 'p-wait');
      const lbl = p.status === 'PICKED_UP' ? '✅ مستلَم ' + (p.picked_up_at || '').slice(11,16) : (p.status === 'CANCELLED' ? '❌ ملغى' : '⏳ بانتظار الاستلام');
      return `<div class="rec" onclick="document.getElementById('inpCode').value='${esc(p.token_code)}';doVerify()">
        <div><b>${esc(p.source_short)}</b> • ${esc(p.client_name)}<br/><span dir="ltr" style="color:#64748b;font-size:.76rem">${esc(p.token_code)} — ${esc(p.order_number)}</span></div>
        <span class="pill ${cls}">${esc(lbl)}</span>
      </div>`;
    }).join('');
  } catch (e) {
    document.getElementById('recentList').textContent = 'تعذر التحديث.';
  }
}

document.getElementById('inpCode').addEventListener('keydown', e => {
  if (e.key === 'Enter') doVerify();
});
const savedBy = localStorage.getItem('sl_pickup_by');
if (savedBy) document.getElementById('inpBy').value = savedBy;
const qsCode = new URLSearchParams(location.search).get('code');
if (qsCode) {
  document.getElementById('inpCode').value = qsCode;
  doVerify();
}
loadRecent();
</script>
</body>
</html>
"""
