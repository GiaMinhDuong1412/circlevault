/* Việt Hóa Studio – khung app (bản vẽ D): cột mục trái, thanh trạng thái dưới đáy, hàm dùng chung (window.CV giống CircleVault
   để translate.js chạy được không cần sửa nhiều). */
(() => {
'use strict';
const $ = (s, r = document) => r.querySelector(s);

async function api(path, opts = {}) {
  const init = {method: opts.method || 'GET', headers: {}};
  if (opts.body !== undefined) { init.headers['content-type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
  const r = await fetch(path, init);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const d = data.detail;
    const err = new Error(typeof d === 'string' ? d : (r.status === 422 ? 'Dữ liệu gửi lên không hợp lệ.' : `Lỗi máy chủ (${r.status}).`));
    err.status = r.status;
    throw err;
  }
  return data;
}
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
function toast(msg, kind = 'ok') {
  const t = document.createElement('div');
  t.className = `toast box ${kind}`; t.textContent = msg;
  $('#toasts').appendChild(t);
  setTimeout(() => t.remove(), kind === 'err' ? 7000 : 3500);
}
window.CV = {api, esc, toast, views: {}};

const desk = window.cvDesktop;
let sub = 'vh';
try { sub = localStorage.getItem('vhs-sub') || 'vh'; } catch (e) { /* bỏ qua */ }
const PAGES = ['vh', 'comic', 'novel', 'vp', 'quick', 'tools', 'settings'];
if (!PAGES.includes(sub)) sub = 'vh';

function mark() {
  document.querySelectorAll('.vd-go').forEach((b) => {
    const on = b.dataset.go === sub;
    b.classList.toggle('on', on);
    b.setAttribute('aria-current', on ? 'page' : 'false');
  });
}

function go(k) {
  if (k === 'screen') {
    if (desk && desk.openScreenTranslate) { desk.openScreenTranslate(); toast('Đã mở khung dịch màn hình. Kéo khung đè lên chữ trong game rồi bấm Dịch (phím Ctrl+Alt+T).'); }
    else toast('Dịch màn hình chỉ dùng được trong app Việt Hóa Studio.', 'err');
    return;
  }
  sub = k;
  try { localStorage.setItem('vhs-sub', k); } catch (e) { /* bỏ qua */ }
  mark();
  if (k === 'tools') { if (CV.translate && CV.translate.leave) CV.translate.leave(); CV.views.tools(); }
  else CV.translate.go(k);
}

/* ---------------- thanh trạng thái: bộ dịch, chi phí, việc đang chạy, cập nhật, phím tắt */
const ST = {s: null, prog: [], upd: null};
function engine(s) {
  if (!s) return '…';
  if (s.engine === 'local') return 'Mô hình trên máy' + (s.local_model ? ` · ${s.local_model}` : '');
  if (s.engine === 'claude') return (s.models[s.claude_model] || s.claude_model).split(' – ')[0] + (s.has_key ? '' : ' · chưa có API key');
  return 'Google Dịch';
}
const usd = (v) => !v ? '0 USD' : v < 0.01 ? 'dưới 0,01 USD' : `${v.toLocaleString('vi-VN', {maximumFractionDigits: 2})} USD`;
function paintStatus() {
  const s = ST.s, run = ST.prog.filter((x) => x.status === 'running' || x.status === 'queued');
  const u = ST.upd;
  const upd = u && (u.status === 'available' || u.status === 'downloaded' || u.status === 'downloading')
    ? `<button type="button" id="vdUpd">${u.status === 'downloaded' ? 'Khởi động lại để cập nhật' : u.status === 'downloading' ? `Đang tải bản mới ${u.percent || 0}%` : `Có bản mới ${esc(u.version || '')} – Cập nhật`}</button>` : '';
  $('#vdStatus').innerHTML = `<span><i class="dot" style="background:${s && s.engine === 'claude' && !s.has_key ? 'var(--red)' : 'var(--green)'}"></i><b>${esc(engine(s))}</b></span>
    ${s && s.usage && s.usage.month ? `<span>Claude tháng này: <b>${usd(s.usage.month)}</b></span>` : ''}
    ${run.length ? `<span>Đang chạy: <b>${esc(run[0].label || '')}${run[0].title ? ' – ' + esc(run[0].title) : ''}</b>${run[0].pct != null ? ` ${Math.round(run[0].pct)}%` : ''}${run.length > 1 ? ` (+${run.length - 1})` : ''}</span>` : '<span>Không có việc đang chạy</span>'}
    ${upd}
    <span class="keys">Ctrl+Enter lưu &amp; câu sau · Ctrl+↑/↓ đổi câu · Ctrl+G gợi ý</span>`;
  const b = $('#vdUpd');
  if (b) b.addEventListener('click', () => desk && desk.updateAct());
}
async function pollStatus() {
  try { ST.s = await api('/api/translate/settings'); } catch (e) { /* bỏ qua */ }
  try { ST.prog = (await api('/api/progress')).items || []; } catch (e) { ST.prog = []; }
  paintStatus();
  setTimeout(pollStatus, ST.prog.some((x) => x.status === 'running') ? 3000 : 8000);
}

function start() {
  document.querySelectorAll('.vd-go').forEach((b) => b.addEventListener('click', () => go(b.dataset.go)));
  if (desk && desk.onUpdate) {
    desk.onUpdate((u) => { ST.upd = u; paintStatus(); });
    desk.getUpdate().then((u) => { ST.upd = u; paintStatus(); }).catch(() => {});
  }
  mark();
  go(sub);
  pollStatus();
}

window.VHS = {start, go, get sub() { return sub; }, refreshStatus: pollStatus};
})();
