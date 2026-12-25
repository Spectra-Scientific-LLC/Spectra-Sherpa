'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { installFolderPicker, saveDiagnostics } = require('../native-actions.cjs');
test('folder picker is main-frame/endpoint bound and accepts no renderer arguments', async () => {
  const endpoint = 'http://127.0.0.1:12345';
  const frame = { url: endpoint + '/deploy' };
  const contents = { mainFrame: frame };
  const window = { webContents: contents, isDestroyed: () => false };
  let handler, opens = 0;
  installFolderPicker({ handle: (name, callback) => { assert.equal(name, 'spectra:choose-watch-folder'); handler = callback; } },
    { showOpenDialog: async () => { opens++; return { canceled: false, filePaths: ['/selected/by/user'] }; } },
    () => window, () => endpoint);
  const event = { sender: contents, senderFrame: frame };
  assert.equal(await handler(event), '/selected/by/user');
  await assert.rejects(handler(event, '/arbitrary/path'));
  await assert.rejects(handler({ ...event, senderFrame: { url: endpoint } }));
  await assert.rejects(handler({ ...event, sender: {} }));
  frame.url = 'https://external.example';
  await assert.rejects(handler(event));
  assert.equal(opens, 1);
});
test('diagnostics are an explicit allowlist without token, environment, logs or spectra', async () => {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'sherpa-diagnostics-'));
  try {
    const output = path.join(dir, 'diagnostics.json');
    await saveDiagnostics({ showSaveDialog: async () => ({ canceled: false, filePath: output }) }, {},
      { application: '0.6.0', backend: '0.6.0', electron: '44.4.5', chromium: 'test',
        token: 'private', logs: ['spectrum'], environment: process.env });
    const result = JSON.parse(await fs.readFile(output, 'utf8'));
    assert.equal(result.application, '0.6.0');
    assert.equal(result.token, undefined);
    assert.equal(result.logs, undefined);
    assert.equal(result.environment, undefined);
    assert.deepEqual(Object.keys(result).sort(), ['application', 'architecture', 'backend', 'chromium', 'electron', 'format', 'platform', 'timestamp']);
  } finally { await fs.rm(dir, { recursive: true }); }
});
test('report PDF rejects foreign frames and overlapping requests and cleans up after failure', async () => {
  const { installReportPdf } = require('../native-actions.cjs');
  const endpoint = 'http://127.0.0.1:12345';
  const frame = { url: endpoint + '/report' };
  const contents = { mainFrame: frame };
  const owner = Object.assign(new (require('node:events').EventEmitter)(), {
    webContents: contents, isDestroyed: () => false,
  });
  const event = { sender: contents, senderFrame: frame };
  let handler, serve, destroyed = 0, fail = true;
  const isolated = {
    setPermissionRequestHandler() {}, setPermissionCheckHandler() {}, on() {},
    webRequest: { onBeforeRequest() {} },
    protocol: {
      handle(name, fn) { assert.equal(name, 'https'); serve = fn; },
      unhandle() { serve = undefined; },
    },
  };
  class Page {
    constructor({ show, webPreferences: prefs }) {
      assert.equal(show, false);
      assert.equal(prefs.session, isolated);
      assert.ok(prefs.sandbox && prefs.contextIsolation && !prefs.javascript && !prefs.nodeIntegration && !prefs.preload);
      this.webContents = {
        setWindowOpenHandler() {}, on() {},
        printToPDF: async () => {
          if (fail) throw new Error('print failed');
          return Buffer.from('%PDF-');
        },
      };
    }
    async loadURL(url) {
      assert.equal(serve({ url: 'https://external.example' }).status, 403);
      assert.equal(await serve({ url }).text(), '<p>Test</p>');
    }
    destroy() { destroyed++; }
    isDestroyed() { return false; }
  }
  installReportPdf({ handle: (_, fn) => { handler = fn; } }, Page,
    { fromPartition: name => { assert.ok(!name.startsWith('persist:')); return isolated; } },
    () => owner, () => endpoint);
  const html = '<p>Test</p>';
  await assert.rejects(handler({ ...event, senderFrame: { ...frame } }, html));
  await assert.rejects(handler({ ...event, sender: {} }, html));
  await assert.rejects(handler(event, html, 'arbitrary-path'));
  await assert.rejects(handler(event, {}));
  const first = handler(event, html);
  await assert.rejects(handler(event, html), /unavailable/);
  await assert.rejects(first, /print failed/);
  assert.equal(serve, undefined);
  fail = false;
  const interrupted = handler(event, html);
  owner.emit('closed');
  await assert.rejects(interrupted, /stopped/);
  assert.equal((await handler(event, html)).toString(), '%PDF-');
  assert.equal(destroyed, 3);
  assert.equal(owner.listenerCount('closed'), 0);
  assert.equal(serve, undefined);
});
