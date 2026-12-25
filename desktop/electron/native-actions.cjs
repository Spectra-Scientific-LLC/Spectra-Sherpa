'use strict';
const path = require('node:path');
const fs = require('node:fs/promises');
const { backendURL } = require('./security.cjs');
function admitNativeSender(event, window, endpoint) {
  return !!window && !window.isDestroyed() && event.sender === window.webContents &&
    event.senderFrame === window.webContents.mainFrame && backendURL(event.senderFrame?.url, endpoint) &&
    event.senderFrame.url.startsWith('http:');
}
function installFolderPicker(ipcMain, dialog, getWindow, getEndpoint) {
  let pending = false;
  ipcMain.handle('spectra:choose-watch-folder', async (event, ...args) => {
    const window = getWindow();
    if (args.length || !admitNativeSender(event, window, getEndpoint())) throw new Error('Native action is unavailable');
    if (pending) return null;
    pending = true;
    try {
      const result = await dialog.showOpenDialog(window, { title: 'Choose a folder for inference', properties: ['openDirectory'] });
      return result.canceled ? null : result.filePaths[0] || null;
    } finally { pending = false; }
  });
}
// Render only the supplied, self-contained report. Never give the print window
// a preload, Workbench credentials, disk access or a network fallback.
function installReportPdf(ipcMain, BrowserWindow, session, getWindow, getEndpoint) {
  const url = 'https://report.invalid/print';
  const isolated = session.fromPartition('report-print', { cache: false });
  isolated.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
  isolated.setPermissionCheckHandler(() => false);
  isolated.on('will-download', event => event.preventDefault());
  isolated.webRequest.onBeforeRequest((details, callback) => {
    callback({ cancel: details.url !== url || details.resourceType !== 'mainFrame' });
  });
  let pending = false;
  ipcMain.handle('spectra:render-report-pdf', async (event, html, ...extra) => {
    const owner = getWindow();
    if (pending || extra.length || !admitNativeSender(event, owner, getEndpoint()) ||
        typeof html !== 'string' || !html.trim() || Buffer.byteLength(html) > 128 * 1024 * 1024) {
      throw new Error('Native action is unavailable');
    }
    pending = true;
    let page, timer, closed;
    try {
      isolated.protocol.handle('https', request => {
        if (request.url !== url) return new Response(null, { status: 403 });
        return new Response(html, { headers: {
          'Content-Type': 'text/html; charset=utf-8',
          'Content-Security-Policy': "default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
          'Cache-Control': 'no-store',
        } });
      });
      page = new BrowserWindow({ show: false, webPreferences: {
        session: isolated, sandbox: true, contextIsolation: true, nodeIntegration: false, javascript: false,
      } });
      page.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
      page.webContents.on('will-navigate', event => event.preventDefault());
      const stopped = new Promise((_, reject) => {
        closed = () => reject(new Error('Report rendering stopped'));
        owner.once('closed', closed);
        timer = setTimeout(closed, 60000);
      });
      const render = async () => {
        await page.loadURL(url);
        return page.webContents.printToPDF({ printBackground: true, preferCSSPageSize: true });
      };
      const pdf = await Promise.race([render(), stopped]);
      if (owner !== getWindow() || !admitNativeSender(event, owner, getEndpoint())) {
        throw new Error('Native action is unavailable');
      }
      return pdf;
    } finally {
      clearTimeout(timer);
      if (closed) owner.removeListener('closed', closed);
      if (page && !page.isDestroyed()) page.destroy();
      isolated.protocol.unhandle('https');
      pending = false;
    }
  });
}
function configureDownloads(session, getWindow) {
  session.on('will-download', (event, item, contents) => {
    const window = getWindow();
    if (!window || contents !== window.webContents) { event.preventDefault(); return; }
    item.setSaveDialogOptions({ title: 'Export from Spectra Sherpa', defaultPath: path.basename(item.getFilename()) });
    item.once('done', (_event, state) => {
      if (state === 'interrupted' && !window.isDestroyed()) {
        const { dialog } = require('electron');
        void dialog.showMessageBox(window, { type: 'error', message: 'Export did not finish.', detail: 'Check the destination and try exporting again.' });
      }
    });
  });
}
async function saveDiagnostics(dialog, window, versions) {
  const selected = await dialog.showSaveDialog(window, { title: 'Save desktop diagnostics',
    defaultPath: 'spectra-desktop-diagnostics.json', filters: [{ name: 'JSON', extensions: ['json'] }] });
  if (selected.canceled || !selected.filePath) return;
  // Explicit allowlist: no logs, spectra, paths, tokens, environment, or chat text.
  const report = { format: 'spectra-desktop-diagnostics/1', application: versions.application,
    backend: versions.backend, electron: versions.electron, chromium: versions.chromium,
    platform: process.platform, architecture: process.arch, timestamp: new Date().toISOString() };
  await fs.writeFile(selected.filePath, JSON.stringify(report, null, 2) + '\n', { mode: 0o600 });
}
module.exports = { admitNativeSender, installFolderPicker, installReportPdf, configureDownloads, saveDiagnostics };
