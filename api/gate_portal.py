# -*- coding: utf-8 -*-
"""Mobile & Desktop LAN Security Gate Exit Scanner Portal (`/gate`)."""

GATE_PORTAL_HTML = r"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<title>بوابة الخروج — سكان Bon de Sortie</title>
<style>
  :root {
    --bg: #0f172a;
    --card: #1e293b;
    --border: #334155;
    --text: #f8fafc;
    --muted: #94a3b8;
    --teal: #0f766e;
    --green: #059669;
    --green-bg: #064e3b;
    --red: #dc2626;
    --red-bg: #7f1d1d;
    --amber: #d97706;
    --amber-bg: #78350f;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: "Cairo", "Tajawal", "Segoe UI", Tahoma, sans-serif;
    background: var(--bg);
    color: var(--text);
    min-height: 100vh;
    padding: 14px;
  }
  .wrap { max-width: 680px; margin: 0 auto; }
  header {
    display: flex; align-items: center; justify-content: space-between;
    padding: 12px 16px; background: var(--card); border: 1px solid var(--border);
    border-radius: 14px; margin-bottom: 12px;
  }
  header h1 { margin: 0; font-size: 1.15rem; }
  header .sub { font-size: 0.78rem; color: var(--muted); }
  .card {
    background: var(--card); border: 1px solid var(--border);
    border-radius: 14px; padding: 14px; margin-bottom: 12px;
  }
  label { display: block; font-size: 0.82rem; color: var(--muted); margin-bottom: 6px; font-weight: 700; }
  input {
    width: 100%; padding: 12px 14px; border-radius: 10px;
    border: 2px solid var(--border); background: #0b1220; color: #fff;
    font-size: 1.05rem; outline: none;
  }
  input:focus { border-color: #14b8a6; }
  input#barcode {
    font-family: Consolas, monospace; direction: ltr; text-align: center;
    font-size: 1.25rem; font-weight: 800; letter-spacing: 0.8px;
  }
  .row { display: flex; gap: 10px; margin-top: 10px; }
  button.scan-btn {
    flex: 1; padding: 13px; border: none; border-radius: 10px;
    background: #0d9488; color: #fff; font-size: 1.05rem; font-weight: 800;
    cursor: pointer;
  }
  button.scan-btn:active { transform: scale(0.98); }
  button.clear-btn {
    padding: 13px 16px; border: 1px solid var(--border); border-radius: 10px;
    background: transparent; color: var(--muted); font-weight: 700; cursor: pointer;
  }
  #result { display: none; border-radius: 16px; padding: 18px; margin-bottom: 12px; border: 3px solid transparent; }
  #result.ok { display: block; background: var(--green-bg); border-color: #34d399; }
  #result.bad { display: block; background: var(--red-bg); border-color: #f87171; animation: shake 0.35s; }
  #result.warn { display: block; background: var(--amber-bg); border-color: #fbbf24; }
  @keyframes shake {
    0%, 100% { transform: translateX(0); }
    25% { transform: translateX(-6px); }
    75% { transform: translateX(6px); }
  }
  .res-title { font-size: 1.3rem; font-weight: 900; margin: 0 0 6px; }
  .res-sub { font-size: 0.95rem; opacity: 0.95; margin-bottom: 10px; }
  .meta-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 8px; font-size: 0.88rem; }
  .meta-box { background: rgba(0,0,0,0.22); padding: 8px 10px; border-radius: 8px; }
  table { width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 0.86rem; }
  th, td { border-bottom: 1px solid rgba(255,255,255,0.14); padding: 7px 6px; text-align: right; }
  th { color: #cbd5e1; font-size: 0.78rem; }
  .qty { text-align: center; font-weight: 900; font-size: 0.95rem; width: 52px; }
  .recent-item {
    display: flex; justify-content: space-between; align-items: center;
    padding: 9px 10px; border-bottom: 1px solid #263247; font-size: 0.85rem;
  }
  .recent-item:last-child { border-bottom: none; }
  .pill {
    display: inline-block; padding: 2px 8px; border-radius: 999px;
    font-family: Consolas, monospace; font-size: 0.78rem; font-weight: 800;
    background: #064e3b; color: #6ee7b7; border: 1px solid #10b981;
  }
  .pill-alert { background: #7f1d1d; color: #fecaca; border-color: #ef4444; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>🛡️ مراقبة بوابة الخروج</h1>
      <div class="sub">سكان Bon de Sortie مرة واحدة لمنع إعادة الاستعمال</div>
    </div>
    <div style="font-family:Consolas,monospace;font-size:0.8rem;color:#5eead4;">/gate</div>
  </header>

  <div class="card">
    <label for="guard">اسم الحارس / المسؤول في الباب</label>
    <input id="guard" type="text" placeholder="مثال: كريم / الباب الرئيسي">
    <label for="barcode" style="margin-top:12px;">امسح باركود البون (BS-... أو GATE-...)</label>
    <input id="barcode" type="text" autocomplete="off" autofocus placeholder="GATE-26-00001">
    <div class="row">
      <button class="scan-btn" id="btnScan" type="button">✅ فحص وتأكيد الخروج</button>
      <button class="clear-btn" id="btnClear" type="button">مسح</button>
    </div>
  </div>

  <div id="result"></div>

  <div class="card">
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
      <strong>آخر عمليات الخروج المؤكدة</strong>
      <button class="clear-btn" type="button" onclick="loadRecent()" style="padding:4px 10px;font-size:0.78rem;">تحديث</button>
    </div>
    <div id="recent"><div style="color:#94a3b8;font-size:0.85rem;">جاري التحميل...</div></div>
  </div>
</div>

<script>
const guardEl = document.getElementById('guard');
const bcEl = document.getElementById('barcode');
const resEl = document.getElementById('result');
const recentEl = document.getElementById('recent');

guardEl.value = localStorage.getItem('stocklam_gate_guard') || '';
guardEl.addEventListener('change', () => localStorage.setItem('stocklam_gate_guard', guardEl.value.trim()));

function beep(ok) {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.connect(gain); gain.connect(ctx.destination);
    osc.type = ok ? 'sine' : 'sawtooth';
    osc.frequency.value = ok ? 880 : 220;
    gain.gain.value = 0.15;
    osc.start();
    setTimeout(() => { osc.stop(); ctx.close(); }, ok ? 160 : 420);
  } catch (e) {}
}

function esc(s) {
  return String(s || '').replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
}

async function doScan() {
  const code = bcEl.value.trim();
  const guard = guardEl.value.trim() || 'حارس الباب';
  if (!code) { bcEl.focus(); return; }
  localStorage.setItem('stocklam_gate_guard', guard);
  resEl.className = '';
  resEl.innerHTML = '';

  try {
    const r = await fetch('/api/gate/scan', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ code, guard_name: guard })
    });
    const d = await r.json();
    const items = (d.items || []).map(it =>
      `<tr><td>${esc(it.product_name)}${it.serials ? `<div style="font-size:0.75rem;opacity:0.75;direction:ltr;text-align:right;">SN: ${esc(it.serials)}</div>` : ''}</td><td class="qty">${esc(it.qty)}</td></tr>`
    ).join('');
    const tbl = items ? `<table><thead><tr><th>السلعة</th><th class="qty">الكمية</th></tr></thead><tbody>${items}</tbody></table>` : '';

    if (d.status === 'OK_EXIT') {
      beep(true);
      resEl.className = 'ok';
      resEl.innerHTML = `
        <div class="res-title">✅ مسموح بالخروج</div>
        <div class="res-sub">${esc(d.message)}</div>
        <div class="meta-grid">
          <div class="meta-box"><b>البون:</b> <span dir="ltr">${esc(d.exit_bond_number)}</span></div>
          <div class="meta-box"><b>الكود:</b> <span dir="ltr">${esc(d.gate_pass)}</span></div>
          <div class="meta-box"><b>الزبون:</b> ${esc(d.client_name)}</div>
          <div class="meta-box"><b>العدد الإجمالي:</b> ${esc(d.total_qty)}</div>
          <div class="meta-box"><b>السائق:</b> ${esc(d.transporter_name || 'الزبون بنفسه')}</div>
          <div class="meta-box"><b>الوقت:</b> <span dir="ltr">${esc(d.verified_at)}</span></div>
        </div>
        ${tbl}
      `;
    } else if (d.status === 'ALREADY_EXITED' || d.status === 'CANCELLED') {
      beep(false);
      resEl.className = 'bad';
      const title = d.status === 'CANCELLED' ? '🚨 مرفوض — بون مُلغى!' : '🚨 مرفوض — بون مستعمل مسبقاً!';
      resEl.innerHTML = `
        <div class="res-title">${title}</div>
        <div class="res-sub">${esc(d.message)}</div>
        <div class="meta-grid">
          <div class="meta-box"><b>البون:</b> <span dir="ltr">${esc(d.exit_bond_number)}</span></div>
          <div class="meta-box"><b>عدد المحاولات:</b> ${esc(d.scan_count || '—')}</div>
          <div class="meta-box"><b>الزبون:</b> ${esc(d.client_name)}</div>
          <div class="meta-box"><b>الحارس الأول:</b> ${esc(d.first_guard || '—')}</div>
        </div>
        <div style="margin-top:8px;font-size:0.84rem;background:rgba(0,0,0,0.28);padding:7px 10px;border-radius:8px;">
          تم تسجيل تنبيه أمني فوري في سجل <b>الرقابة المالية</b>.
        </div>
      `;
    } else {
      beep(false);
      resEl.className = 'warn';
      resEl.innerHTML = `
        <div class="res-title">⚠️ غير موجود</div>
        <div class="res-sub">${esc(d.message || 'باركود غير معروف.')}</div>
      `;
    }
    bcEl.value = '';
    bcEl.focus();
    loadRecent();
  } catch (err) {
    beep(false);
    resEl.className = 'warn';
    resEl.innerHTML = `<div class="res-title">⚠️ تعذر الاتصال بالخادم</div><div class="res-sub">${esc(err)}</div>`;
  }
}

async function loadRecent() {
  try {
    const r = await fetch('/api/gate/recent');
    const d = await r.json();
    const list = d.exits || [];
    if (!list.length) {
      recentEl.innerHTML = '<div style="color:#94a3b8;font-size:0.85rem;">لا توجد عمليات خروج مسجّلة بعد.</div>';
      return;
    }
    recentEl.innerHTML = list.map(x => `
      <div class="recent-item">
        <div>
          <span class="pill">${esc(x.exit_bond_number)}</span>
          ${x.scan_count > 1 ? `<span class="pill pill-alert">${esc(x.scan_count)} محاولات</span>` : ''}
          <div style="margin-top:3px;font-weight:700;">${esc(x.client_name)}</div>
        </div>
        <div style="text-align:left;color:#94a3b8;font-size:0.78rem;">
          <div>${esc(x.guard_name)}</div>
          <div dir="ltr">${esc(x.verified_at)}</div>
        </div>
      </div>
    `).join('');
  } catch (e) {
    recentEl.innerHTML = '<div style="color:#94a3b8;font-size:0.85rem;">—</div>';
  }
}

document.getElementById('btnScan').addEventListener('click', doScan);
document.getElementById('btnClear').addEventListener('click', () => { bcEl.value = ''; bcEl.focus(); });
bcEl.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); doScan(); } });
loadRecent();
</script>
</body>
</html>
"""
