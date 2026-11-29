'use strict';
// Cầu nối trang Việt Hóa Studio (http://127.0.0.1:<cổng>) ↔ app: cập nhật, chọn thư mục/file, khởi động lại backend,
// mở khung dịch màn hình game, mở thư mục. Cùng tên `cvDesktop` như CircleVault để mã giao diện dùng chung được.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('cvDesktop', {
  studio: true,
  onUpdate: (cb) => ipcRenderer.on('update', (_e, u) => cb(u)),
  getUpdate: () => ipcRenderer.invoke('update-get'),
  updateAct: () => ipcRenderer.send('update-act'),
  pickFolder: (title) => ipcRenderer.invoke('pick-folder', title),
  pickFile: (title, exts) => ipcRenderer.invoke('pick-file', title, exts),
  openPath: (p) => ipcRenderer.invoke('open-path', p),
  restartServer: () => ipcRenderer.invoke('restart-server'),
  relaunch: () => ipcRenderer.send('app-relaunch'),
  openScreenTranslate: () => ipcRenderer.send('open-screen-translate'),
  quit: () => ipcRenderer.send('quit'),
});
