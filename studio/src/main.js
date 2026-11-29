'use strict';
/**
 * Việt Hóa Studio – app dịch riêng (Electron), tách từ tab Dịch của CircleVault, cùng mã xử lý ở backend/app.
 *   - chạy `python -m app.studio` bằng Python nhúng (resources/python), mã ở resources/app/{backend,web}
 *   - dữ liệu RIÊNG ở %APPDATA%\Viet Hoa Studio\du-lieu (không dùng chung với CircleVault), nhật ký ở …\nhat-ky.txt
 *   - khung dịch màn hình game (screen.js) chuyển từ CircleVault sang đây
 *   - tự cập nhật: updater.js đọc kênh "studio" (studio.yml) ở repo public circlevault-releases
 *
 * Chạy thử từ mã nguồn: cd studio && npm install && npm start  (python3/python trên máy, cần pip install -r backend/requirements.txt)
 * Kiểm tra bản build: VietHoaStudio.exe --smoke (mở backend + giao diện, thử bộ nhận diện chữ rồi thoát; mã 0 = đạt)
 */
const { app, BrowserWindow, ipcMain, shell, Notification, Menu, dialog, session } = require('electron');
const path = require('path');
const fs = require('fs');
const os = require('os');
const http = require('http');
const net = require('net');
const { spawn, execFileSync } = require('child_process');
const { createUpdater } = require('./updater');
const screenTr = require('./screen');

const APP_ID = 'vn.circlevault.studio';
const APP_NAME = 'Việt Hóa Studio';
const SMOKE = process.argv.includes('--smoke');
// thư mục dữ liệu tên không dấu (đường dẫn có dấu dễ làm hỏng công cụ dòng lệnh trên Windows)
app.setPath('userData', SMOKE ? fs.mkdtempSync(path.join(os.tmpdir(), 'viethoa-smoke-')) : path.join(app.getPath('appData'), 'Viet Hoa Studio'));

const RES = process.resourcesPath;
const CODE = app.isPackaged ? path.join(RES, 'app') : path.resolve(__dirname, '..', '..');
const BACKEND = path.join(CODE, 'backend');
const WEB = app.isPackaged ? path.join(CODE, 'web') : path.join(CODE, 'studio', 'web');
const PYTHON = app.isPackaged && process.platform === 'win32' ? path.join(RES, 'python', 'pythonw.exe')
  : (process.env.CV_PYTHON || (process.platform === 'win32' ? 'python' : 'python3'));
const ICON = path.join(__dirname, '..', 'build', 'icon.ico');
const HOME = app.getPath('userData');
const DATA = path.join(HOME, 'du-lieu');
const LOG = path.join(HOME, 'nhat-ky.txt');
const CFG_FILE = path.join(HOME, 'app.json');
const UPDATE_CHECK_MS = 4 * 60 * 60 * 1000;

let cfg = { port: 8720, bounds: null, maximized: false };
let win = null;
let server = null;
let port = 0;
let quitting = false;
let updater = null;
let splash = null;

function showSplash(query) {
  closeSplash();
  splash = new BrowserWindow({
    width: 480, height: 290, frame: false, transparent: true, resizable: false, maximizable: false, fullscreenable: false,
    show: false, center: true, title: APP_NAME, icon: ICON, backgroundColor: '#00000000', alwaysOnTop: query.mode === 'install',
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true },
  });
  splash.setMenu(null);
  splash.loadFile(path.join(__dirname, 'splash.html'), { query: { ver: app.getVersion(), ...query } });
  splash.once('ready-to-show', () => { if (splash) splash.show(); });
  splash.on('closed', () => { splash = null; });
  return new Promise((r) => { splash.webContents.once('did-finish-load', () => setTimeout(r, 150)); setTimeout(r, 1500); });
}
function closeSplash() { if (splash && !splash.isDestroyed()) splash.destroy(); splash = null; }

function log(...a) {
  try { fs.appendFileSync(LOG, new Date().toISOString().replace('T', ' ').slice(0, 19) + ' ' + a.join(' ') + '\n'); } catch { /* bỏ qua */ }
}
function loadCfg() { try { cfg = { ...cfg, ...JSON.parse(fs.readFileSync(CFG_FILE, 'utf8')) }; } catch { /* lần đầu */ } }
function saveCfg() { try { fs.writeFileSync(CFG_FILE, JSON.stringify(cfg, null, 1)); } catch { /* bỏ qua */ } }

// ---------------- backend Python ----------------
function portFree(p) {
  return new Promise((res) => {
    const s = net.createServer();
    s.once('error', () => res(false));
    s.once('listening', () => s.close(() => res(true)));
    s.listen(p, '127.0.0.1');
  });
}

async function choosePort() {
  const base = Number(cfg.port) || 8720;
  for (let p = base; p < base + 20; p++) if (await portFree(p)) return p;
  throw new Error('Không có cổng trống từ ' + base + ' tới ' + (base + 19));
}

function startServer() {
  const out = fs.openSync(LOG, 'a');
  const env = {
    ...process.env,
    CIRCLEVAULT_APP: '1', CIRCLEVAULT_DATA: DATA, STUDIO_WEB: WEB, CIRCLEVAULT_WEB: WEB, CIRCLEVAULT_VERSION: app.getVersion(), CV_STUDIO: '1',
    PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1',
  };
  const args = ['-m', 'app.studio', '--port', String(port), '--no-browser'];
  log('Chạy backend', PYTHON, 'cổng', port, 'bản', app.getVersion());
  server = spawn(PYTHON, args, { cwd: BACKEND, env, windowsHide: true, stdio: ['ignore', out, out] });
  server.on('exit', (code) => {
    log('Backend dừng, mã', code);
    server = null;
    if (!quitting) {
      quitting = true;
      if (!SMOKE) dialog.showErrorBox(APP_NAME, 'Phần xử lý của Việt Hóa Studio dừng bất ngờ (mã ' + code + ').\nXem nhật ký: ' + LOG);
      app.exit(1);
    }
  });
  server.on('error', (e) => log('Không chạy được Python:', e.message));
}

function stopServer() {
  if (!server) return;
  const pid = server.pid;
  server.removeAllListeners('exit');
  try {
    if (process.platform === 'win32') execFileSync('taskkill', ['/pid', String(pid), '/t', '/f'], { windowsHide: true, stdio: 'ignore' });
    else server.kill();
  } catch { /* đã tắt */ }
  server = null;
}

function getJson(p, timeout = 2000) {
  return new Promise((res, rej) => {
    const r = http.get({ host: '127.0.0.1', port, path: p, timeout }, (x) => {
      let body = '';
      x.setEncoding('utf8');
      x.on('data', (c) => { body += c; });
      x.on('end', () => { try { res(JSON.parse(body)); } catch (e) { rej(e); } });
    });
    r.on('error', rej);
    r.on('timeout', () => r.destroy(new Error('timeout')));
  });
}

function waitServer(ms) {
  const end = Date.now() + ms;
  return new Promise((res, rej) => {
    const tick = () => {
      if (!server) return rej(new Error('Backend không khởi động được – xem ' + LOG));
      getJson('/api/status').then(res, () => (Date.now() > end ? rej(new Error('Backend không trả lời sau ' + ms / 1000 + ' giây')) : setTimeout(tick, 300)));
    };
    tick();
  });
}

async function restartServer() {
  log('Khởi động lại backend');
  stopServer();
  startServer();
  await waitServer(60000);
  if (win) win.webContents.reload();
  return true;
}

// ---------------- cửa sổ ----------------
const isLocal = (u) => { try { const x = new URL(u); return (x.hostname === 'localhost' || x.hostname === '127.0.0.1') && Number(x.port) === port; } catch { return false; } };
const send = (ch, p) => { if (win && !win.isDestroyed()) win.webContents.send(ch, p); };

function createWindow() {
  const b = cfg.bounds || {};
  win = new BrowserWindow({
    width: b.width || 1440, height: b.height || 900, x: b.x, y: b.y, minWidth: 960, minHeight: 620,
    title: APP_NAME, icon: ICON, show: false, autoHideMenuBar: true, backgroundColor: '#fbf9f4',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false, spellcheck: false },
  });
  if (cfg.maximized) win.maximize();
  win.on('page-title-updated', (e) => { e.preventDefault(); win.setTitle(APP_NAME); });
  win.once('ready-to-show', () => { if (!SMOKE) win.show(); closeSplash(); });
  const keep = () => { if (!win.isMaximized() && !win.isMinimized()) cfg.bounds = win.getBounds(); cfg.maximized = win.isMaximized(); };
  win.on('resize', keep);
  win.on('move', keep);
  win.on('close', () => { keep(); saveCfg(); });
  win.on('closed', () => { win = null; app.quit(); });
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (isLocal(url)) return { action: 'allow', overrideBrowserWindowOptions: { icon: ICON, autoHideMenuBar: true } };
    if (/^https?:/i.test(url)) shell.openExternal(url);
    return { action: 'deny' };
  });
  win.webContents.on('will-navigate', (e, url) => { if (!isLocal(url)) { e.preventDefault(); if (/^https?:/i.test(url)) shell.openExternal(url); } });
  win.webContents.on('before-input-event', (e, i) => {
    if (i.type !== 'keyDown') return;
    const k = i.key.toLowerCase();
    if (k === 'f5' || (i.control && k === 'r')) { win.webContents.reload(); e.preventDefault(); }
    else if (k === 'f12' || (i.control && i.shift && k === 'i')) { win.webContents.toggleDevTools(); e.preventDefault(); }
    else if (i.control && (k === '=' || k === '+')) { win.webContents.setZoomLevel(win.webContents.getZoomLevel() + 0.5); e.preventDefault(); }
    else if (i.control && k === '-') { win.webContents.setZoomLevel(win.webContents.getZoomLevel() - 0.5); e.preventDefault(); }
    else if (i.control && k === '0') { win.webContents.setZoomLevel(0); e.preventDefault(); }
  });
  const fresh = cfg.uiVersion !== app.getVersion()
    ? session.defaultSession.clearCache().catch(() => {}).then(() => { cfg.uiVersion = app.getVersion(); saveCfg(); })
    : Promise.resolve();
  fresh.then(() => win.loadURL(`http://127.0.0.1:${port}/`));
}

function notify(title, body) {
  try {
    if (!Notification.isSupported()) return;
    const n = new Notification({ title, body, icon: ICON });
    n.on('click', () => { if (win) { if (win.isMinimized()) win.restore(); win.show(); win.focus(); } });
    n.show();
  } catch { /* bỏ qua */ }
}

// ---------------- khởi động ----------------
if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on('second-instance', () => { if (win) { if (win.isMinimized()) win.restore(); win.show(); win.focus(); } });
  app.whenReady().then(init);
}
app.on('before-quit', () => { quitting = true; });
app.on('will-quit', () => stopServer());
app.on('window-all-closed', () => app.quit());

async function init() {
  app.setAppUserModelId(APP_ID);
  Menu.setApplicationMenu(null);
  fs.mkdirSync(DATA, { recursive: true });
  try { if (fs.statSync(LOG).size > 4 * 1024 * 1024) fs.writeFileSync(LOG, ''); } catch { /* chưa có */ }
  loadCfg();
  if (!SMOKE) {
    const updated = cfg.uiVersion && cfg.uiVersion !== app.getVersion();
    showSplash(updated ? { msg: `Đã cập nhật lên bản ${app.getVersion()}`, sub: 'Đang mở lại Việt Hóa Studio…' } : { msg: 'Đang khởi động…' });
  }
  try {
    port = await choosePort();
    startServer();
    await waitServer(60000);
  } catch (e) {
    log('Lỗi khởi động:', e.message);
    if (SMOKE) { console.error('SMOKE FAIL', e.message); app.exit(1); return; }
    closeSplash();
    dialog.showErrorBox(APP_NAME, 'Không khởi động được Việt Hóa Studio.\n' + e.message + '\n\nNhật ký: ' + LOG);
    app.exit(1);
    return;
  }
  ipcMain.handle('update-get', () => (updater ? updater.getState() : null));
  ipcMain.on('update-act', () => { if (updater) updater.act(); });
  ipcMain.on('quit', () => app.quit());
  ipcMain.on('app-relaunch', () => {
    app.relaunch(process.env.PORTABLE_EXECUTABLE_FILE ? { execPath: process.env.PORTABLE_EXECUTABLE_FILE } : undefined);
    app.quit();
  });
  ipcMain.handle('pick-folder', async (_e, title) => {
    const r = await dialog.showOpenDialog(win, { title: typeof title === 'string' ? title.slice(0, 80) : 'Chọn thư mục', properties: ['openDirectory'] });
    return r.canceled ? null : r.filePaths[0];
  });
  ipcMain.handle('pick-file', async (_e, title, exts) => {
    const ext = Array.isArray(exts) ? exts.filter((x) => /^[a-z0-9]{1,8}$/i.test(x)).slice(0, 10) : [];
    const r = await dialog.showOpenDialog(win, { title: typeof title === 'string' ? title.slice(0, 80) : 'Chọn file', properties: ['openFile'],
      filters: ext.length ? [{ name: ext.join(', ').toUpperCase(), extensions: ext }] : [] });
    return r.canceled ? null : r.filePaths[0];
  });
  // mở thư mục game / thư mục xuất bằng Explorer – chỉ thư mục có thật, không chạy file
  ipcMain.handle('open-path', async (_e, p) => {
    try { if (typeof p === 'string' && fs.statSync(p).isDirectory()) return (await shell.openPath(p)) === ''; } catch { /* không có */ }
    return false;
  });
  ipcMain.handle('restart-server', () => restartServer().catch((e) => { log('Lỗi khởi động lại:', e.message); return false; }));
  screenTr.setup({ userData: HOME, port: () => port, icon: ICON, log });
  ipcMain.on('open-screen-translate', () => screenTr.open());
  createWindow();
  if (SMOKE) return smoke();
  updater = createUpdater({
    send, notify,
    beforeInstall: async (version) => {
      quitting = true;
      await showSplash({ mode: 'install', msg: `Đang cài bản mới${version ? ' ' + version : ''}…`, sub: 'App sẽ tự mở lại sau vài giây. Đừng tắt máy.' });
      if (win && !win.isDestroyed()) win.hide();
      stopServer();
    },
  });
  setTimeout(() => updater.check(false), 8 * 1000);
  setInterval(() => updater.check(false), UPDATE_CHECK_MS);
}

/** --smoke: giao diện nạp được, có window.cvDesktop + window.VHS, API dịch trả lời, bộ nhận diện chữ chạy. */
function smoke() {
  const fail = (m) => { console.error('SMOKE FAIL', m); log('SMOKE FAIL', m); quitting = true; stopServer(); app.exit(1); };
  const timer = setTimeout(() => fail('quá 90 giây'), 90000);
  const wc = win.webContents;
  wc.on('did-fail-load', (_e, code, desc) => fail('không nạp được trang: ' + code + ' ' + desc));
  wc.once('did-finish-load', async () => {
    try {
      await new Promise((r) => setTimeout(r, 1500));
      const r = await wc.executeJavaScript(`(async () => ({desk: !!(window.cvDesktop && window.cvDesktop.studio && window.cvDesktop.openScreenTranslate), ui: !!window.VHS,
        games: await fetch('/api/translate/games').then((x) => x.ok), set: await fetch('/api/translate/settings').then((x) => x.ok)}))()`);
      const st = await getJson('/api/status');
      if (!r.desk || !r.ui || !r.games || !r.set) return fail('giao diện / API thiếu: ' + JSON.stringify(r));
      const ocrOk = await wc.executeJavaScript(`fetch('/api/translate/warmup', {method: 'POST'}).then(async (x) => x.ok || (await x.text()))`);
      if (ocrOk !== true) return fail('bộ nhận diện chữ không chạy: ' + ocrOk);
      clearTimeout(timer);
      const ok = JSON.stringify({ ...r, version: st.app.version, ocr: true });
      console.log('SMOKE OK', ok);
      log('SMOKE OK', ok);
      quitting = true;
      stopServer();
      app.exit(0);
    } catch (e) { fail(e.message); }
  });
}
