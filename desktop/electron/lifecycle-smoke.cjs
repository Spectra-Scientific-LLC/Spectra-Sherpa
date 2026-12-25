'use strict';
const { _electron: electron } = require('playwright');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
function forceStop(application) {
  const child = application.process();
  if (child.exitCode !== null || child.signalCode !== null) return;
  if (process.platform === 'win32') {
    execFileSync('taskkill.exe', ['/PID', String(child.pid), '/T', '/F'], { timeout: 10000, windowsHide: true, stdio: 'ignore' });
  } else child.kill('SIGKILL');
}
let phase = 'launch';
const mark = value => { phase = value; console.log(`Lifecycle smoke: ${value}`); };
async function smoke() {
  const profile = await fs.mkdtemp(path.join(os.tmpdir(), 'spectra-lifecycle-'));
  const application = await electron.launch({ executablePath: process.env.SPECTRA_DESKTOP_SMOKE_APP || require('electron'),
    args: [...(process.env.SPECTRA_DESKTOP_SMOKE_APP ? [] : [__dirname]), `--user-data-dir=${path.join(profile, 'electron')}`], timeout: 60000,
    env: { ...process.env, DATA_DIR: profile, SPECTRA_DESKTOP_DEV_PROFILE: profile } });
  application.context().setDefaultTimeout(30000);
  application.on('console', message => {
    const text = message.text();
    if (text.startsWith('Spectra Sherpa lifecycle:') || text.startsWith('Spectra Sherpa backend:')) console.log(text);
  });
  const watchdog = setTimeout(() => {
    console.error(`Lifecycle smoke timed out during ${phase}`);
    try { forceStop(application); } finally { process.exit(1); }
  }, 360000);
  let failed = false;
  try {
    mark('initial window');
    let page = await application.firstWindow();
    await page.waitForURL(/^http:\/\/127\.0\.0\.1:\d+/, { timeout: 180000 });
    await page.locator('.simplified-dashboard').waitFor();
    mark('folder bridge and export');
    const oldEndpoint = new URL(page.url()).origin;
    const lock = path.join(profile, '.spectrasherpa-desktop.lock');
    const oldPid = await fs.readFile(lock, 'utf8');
    // Exercise the real context-isolated bridge; substitute only the OS chooser.
    await application.evaluate(({ dialog }, selected) => {
      dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [selected] });
      global.lifecyclePrompts = [];
      global.lifecyclePromptResponse = 0;
      dialog.showMessageBoxSync = (_window, options) => {
        global.lifecyclePrompts.push(options.message); return global.lifecyclePromptResponse;
      };
    }, profile);
    assert.equal(await page.evaluate(() => window.spectraDesktop.chooseWatchFolder()), profile);
    assert.deepEqual(await page.evaluate(() => Object.keys(window.spectraDesktop).sort()), ['chooseWatchFolder', 'renderReportPdf']);
    mark('isolated report PDF');
    for (let attempt = 0; attempt < 2; attempt++) {
      const header = await page.evaluate(async () => {
        const bytes = await window.spectraDesktop.renderReportPdf('<html><body>Calibration R² 0.87</body></html>');
        return String.fromCharCode(...bytes.slice(0, 5));
      });
      assert.equal(header, '%PDF-');
    }
    assert.equal(await application.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().length), 1);
    const report = path.join(profile, 'report.pdf');
    await application.evaluate(({ BrowserWindow }, destination) => {
      BrowserWindow.getAllWindows()[0].webContents.session.once('will-download', (_event, item) => {
        global.reportDialog = item.getSaveDialogOptions();
        item.setSavePath(destination);
      });
    }, report);
    const expected = await page.evaluate(async () => {
      const pdf = await window.spectraDesktop.renderReportPdf('<html><body>Calibration R² 0.87</body></html>');
      const link = document.createElement('a');
      link.href = URL.createObjectURL(new Blob([pdf], { type: 'application/pdf' }));
      link.download = 'report.pdf';
      link.click();
      return Array.from(pdf);
    });
    for (let attempt = 0; attempt < 100; attempt++) {
      if ((await fs.stat(report).catch(() => null))?.size === expected.length) break;
      await new Promise(resolve => setTimeout(resolve, 100));
    }
    assert.equal(await application.evaluate(() => global.reportDialog.defaultPath), 'report.pdf');
    assert.deepEqual(await fs.readFile(report), Buffer.from(expected));
    const exported = path.join(profile, 'native-export.csv');
    await application.evaluate(({ BrowserWindow }, destination) => {
      BrowserWindow.getAllWindows()[0].webContents.session.once('will-download', (_event, item) => {
        global.downloadDialogTitle = item.getSaveDialogOptions().title;
        item.setSavePath(destination); // Substitute only the OS save chooser.
      });
    }, exported);
    await page.evaluate(() => {
      const link = document.createElement('a');
      link.href = URL.createObjectURL(new Blob(['sample,prediction\nA,1.25\n'], { type: 'text/csv' }));
      link.download = 'prediction.csv'; link.click();
    });
    let contents;
    for (let attempt = 0; attempt < 100; attempt++) {
      try { contents = await fs.readFile(exported, 'utf8'); break; } catch { await new Promise(resolve => setTimeout(resolve, 100)); }
    }
    assert.equal(contents, 'sample,prediction\nA,1.25\n');
    assert.equal(await application.evaluate(() => global.downloadDialogTitle), 'Export from Spectra Sherpa');

    // Electron's will-prevent-unload handler owns this native prompt.
    // Suppress Playwright's default competing CDP auto-dismiss.
    mark('cancel unsaved restart');
    page.on('dialog', () => {});
    await page.locator('body').click({ position: { x: 700, y: 400 } });
    await page.evaluate(() => {
      window.testUnsaved = true;
      window.addEventListener('beforeunload', event => {
        if (window.testUnsaved) { event.preventDefault(); event.returnValue = ''; }
      });
    });
    // The prompt is observed before the cancelled navigation finishes. Wait
    // for the lifecycle to release its busy guard before requesting restart.
    const cancelled = application.waitForEvent('console', {
      predicate: message => message.text() === 'Spectra Sherpa lifecycle: request-finished', timeout: 30000,
    });
    await application.evaluate(({ Menu }) => Menu.getApplicationMenu().items[0].submenu.items
      .find(item => item.label === 'Restart workbench…').click());
    await cancelled;
    assert.equal(await application.evaluate(() => global.lifecyclePrompts.length), 1);
    assert.equal(await page.evaluate(async () => (await fetch('/api/health')).status), 200,
      'Cancelling unsaved-edit close must preserve the running backend');
    mark('accept unsaved restart');
    // Keep the same unsaved handler: now accept the actual discard prompt.
    await application.evaluate(() => { global.lifecyclePromptResponse = 1; });
    const nextWindow = application.waitForEvent('window', { timeout: 60000 });
    await application.evaluate(({ Menu }) => Menu.getApplicationMenu().items[0].submenu.items
      .find(item => item.label === 'Restart workbench…').click());
    page = await nextWindow;
    mark('restarted window');
    await page.waitForURL(/^http:\/\/127\.0\.0\.1:\d+/, { timeout: 180000 });
    await page.locator('.simplified-dashboard').waitFor();
    assert.equal(await application.evaluate(() => global.lifecyclePrompts.length), 2,
      'Accepted restart must pass through the renderer unsaved-edit decision');
    assert.notEqual(await fs.readFile(lock, 'utf8'), oldPid);
    const setup = await page.evaluate(async () => (await fetch('/api/v1/inspection-setup', {
      headers: { 'X-Spectra-Workbench': 'inspection' },
    })).json());
    assert.equal(setup.previous_port, Number(new URL(oldEndpoint).port));
    assert.equal(setup.workbench_url, new URL(page.url()).origin);
  } catch (error) {
    failed = true;
    console.error(`Lifecycle smoke failed during ${phase}:`, error);
    throw error;
  } finally {
    mark('close');
    // Failed assertions may leave the disposable renderer's unsaved handler
    // installed. Do not turn that failure into an unattended native prompt.
    const cleanup = setTimeout(() => {
      console.error('Lifecycle smoke cleanup exceeded 40 seconds');
      try { forceStop(application); } finally { process.exit(1); }
    }, 40000);
    try {
      if (failed) await application.evaluate(({ dialog }) => {
        dialog.showMessageBoxSync = () => 1;
        dialog.showMessageBox = async () => ({ response: 1 });
      });
      await application.close();
    } finally { clearTimeout(cleanup); clearTimeout(watchdog); }
  }
  await assert.rejects(fs.access(path.join(profile, '.spectrasherpa-desktop.lock')));
  await fs.rm(profile, { recursive: true });
  console.log(JSON.stringify({ status: 'passed', checks: ['native-folder-bridge', 'native-export', 'cancel-unsaved-preserves-backend', 'accepted-discard-before-restart', 'restart-reaps-old-backend', 'clean-quit'] }));
}
smoke().catch(error => { console.error(error); process.exitCode = 1; });
