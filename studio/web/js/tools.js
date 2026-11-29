/* Việt Hóa Studio – mục Công cụ: quy trình Việt hóa theo từng loại game + cài / mở các phần mềm cộng đồng hay dùng
   (retoc, UE4LocalizationsTool, FModel, UnrealLocres, UABEA, AssetStudioMod, dnSpyEx) từ GitHub chính thức. */
(() => {
'use strict';
const {api, esc, toast} = window.CV;
const $ = (s, r = document) => r.querySelector(s);
let timer = 0;

const FLOW = [
  ['Unity', [
    'App tìm chữ trong file dữ liệu (TextAsset, MonoBehaviour, bảng Unity Localization, I2) và bỏ qua chữ của hệ thống (TextMeshPro, plugin, mod loader).',
    'Dịch (Claude / mô hình trên máy / Google), lọc câu là mã.',
    'Đưa vào game qua <b>BepInEx + XUnity.AutoTranslator</b> (app tự cài, không sửa file game). Chữ thiếu dấu lấy từ font Arial của Windows.',
    'Chơi thử rồi bấm <b>Kiểm tra sau khi chơi</b>. Chữ nằm trong Assembly-CSharp.dll: XUnity tự bắt khi chơi, hoặc sửa tay bằng dnSpyEx.']],
  ['Unreal 4/5', [
    'App đọc <code>.locres</code> trong .pak (Content/Localization/…/en) và bảng StringTable trong .uasset; bỏ qua Engine/.',
    'Dịch như thường, giữ nguyên mã <code>{0}</code>, <code>&lt;…&gt;</code>.',
    'Đóng gói thành mod <code>~mods/zz_CircleVault_VI_P.pak</code> (kèm .sig nếu game có). Font .ufont thiếu dấu: thay ở tab Font.',
    'Game UE5 dùng IoStore (.utoc/.ucas) hoặc chữ trong DataTable: dùng retoc + UE4LocalizationsTool bên dưới theo các bước của diễn đàn.']],
  ["Ren'Py / RPG Maker", [
    "Ren'Py: đọc .rpy/.rpyc/.rpa, áp dụng bằng file dịch riêng (không sửa kịch bản gốc).",
    'RPG Maker MV/MZ: sửa data/*.json (bản gốc sao lưu), tự xuống dòng cho vừa khung thoại, đổi font có dấu.']],
];

function flowHtml() {
  return `<div class="vd-flow"><b>Quy trình Việt hóa app đang làm</b>
    <div class="cols3">${FLOW.map(([n, steps]) => `<div><b>${n}</b><ol>${steps.map(s => `<li>${s}</li>`).join('')}</ol></div>`).join('')}</div></div>`;
}

const fmtMB = n => n ? (n / 1048576).toFixed(1) + ' MB' : '';
function card(t, win) {
  const j = t.job || {}, run = j.state === 'running';
  return `<div class="vd-tool" data-tid="${t.id}">
    <span class="tag">${esc(t.engine)}${t.cli ? ' · dòng lệnh' : ''}</span>
    <h3>${esc(t.name)}</h3>
    <p>${esc(t.what)}</p>
    <p class="hint">${esc(t.how)}</p>
    <span class="st ${t.installed ? 'ok' : ''}">${run ? `${esc(j.text || 'Đang tải…')} ${j.total ? Math.round(j.done / j.total * 100) + '% · ' + fmtMB(j.total) : ''}`
      : t.installed ? `✓ Đã cài ${esc(t.version || '')}` : j.state === 'error' ? `<span class="tr-err">${esc(j.error || 'Lỗi')}</span>` : 'Chưa cài'}</span>
    <div class="btn-row">
      ${t.installed ? `<button class="btn sm yellow" type="button" data-t="open" ${win ? '' : 'disabled'}>${t.cli ? 'Mở cửa sổ lệnh' : 'Mở'}</button>
        <button class="btn sm plain" type="button" data-t="install" ${run ? 'disabled' : ''}>Cập nhật</button>
        <button class="btn sm plain" type="button" data-t="del">Gỡ</button>`
      : `<button class="btn sm yellow" type="button" data-t="install" ${run ? 'disabled' : ''}>${run ? 'Đang cài…' : 'Cài'}</button>`}
      <a class="btn sm plain" href="https://github.com/${esc(t.repo)}" target="_blank" rel="noopener">Trang dự án</a>
    </div></div>`;
}

async function render() {
  clearTimeout(timer);
  const box = $('#trBox');
  if (!box || window.VHS.sub !== 'tools') return;
  let d;
  try { d = await api('/api/translate/tools'); } catch (e) { box.innerHTML = `<div class="notice box err">${esc(e.message)}</div>`; return; }
  if (window.VHS.sub !== 'tools') return;
  box.closest('.vd-main').classList.remove('vd-full');
  box.innerHTML = `<div class="vd-title"><h1>Công cụ Việt hóa</h1><p>Phần mềm cộng đồng hay dùng – tải bản chính thức từ GitHub, lưu ở thư mục dữ liệu của app.</p></div>
    ${flowHtml()}
    ${d.windows ? '' : '<div class="notice box warn"><b>Các công cụ này chỉ chạy trên Windows.</b></div>'}
    <div class="vd-tools">${d.tools.map(t => card(t, d.windows)).join('')}
      ${d.links.map(l => `<div class="vd-tool"><span class="tag">AI trên máy</span><h3>${esc(l.name)}</h3><p>${esc(l.what)}</p>
        <div class="btn-row"><a class="btn sm yellow" href="${esc(l.url)}" target="_blank" rel="noopener">Mở trang tải</a></div></div>`).join('')}
    </div>
    <p class="hint">Thư mục công cụ: <code>${esc(d.dir)}</code></p>`;
  box.querySelectorAll('[data-t]').forEach(b => b.addEventListener('click', () => act(b)));
  if (d.tools.some(t => t.job && t.job.state === 'running')) timer = setTimeout(render, 1000);
}

async function act(b) {
  const tid = b.closest('[data-tid]').dataset.tid, a = b.dataset.t;
  try {
    if (a === 'install') { await api(`/api/translate/tools/${tid}/install`, {method: 'POST'}); }
    if (a === 'open') {
      const r = await api(`/api/translate/tools/${tid}/open`, {method: 'POST', body: {}});
      toast(r.dir ? `Đã mở cửa sổ lệnh tại ${r.dir}` : 'Đã mở.');
    }
    if (a === 'del') {
      if (b.dataset.ok !== '1') { b.dataset.ok = '1'; b.textContent = 'Bấm lần nữa để gỡ'; return; }
      await api(`/api/translate/tools/${tid}`, {method: 'DELETE'});
      toast('Đã gỡ công cụ.');
    }
  } catch (err) { toast(err.message, 'err'); }
  render();
}

window.CV.views.tools = render;
})();
