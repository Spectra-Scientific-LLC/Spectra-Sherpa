'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { findDesktopCLI, trustedCodexPath } = require('../chatgpt-plugin.cjs');

const programFiles = 'C:\\Program Files';
const store = 'C:\\Program Files\\WindowsApps\\OpenAI.Codex_1.2.3.0_x64__2p2nqsd0c76g0';

function environment() {
  // A codex.exe the user (or malware) placed first on PATH must never be used.
  return { SystemRoot: 'C:\\Windows', ProgramFiles: programFiles, PATH: 'C:\\Users\\scientist\\bin;C:\\Windows\\System32' };
}

test('only the Store package location is trusted for the ChatGPT Desktop CLI', () => {
  assert.equal(trustedCodexPath(store + '\r\n', programFiles), store + '\\app\\resources\\codex.exe');
  for (const location of ['', 'C:\\Users\\scientist\\bin', 'codex', 'C:\\Program Files\\WindowsAppsX\\OpenAI.Codex',
    'C:\\Program Files\\WindowsApps\\..\\..\\Users\\scientist\\bin', '\\\\server\\share\\WindowsApps\\OpenAI.Codex']) {
    assert.equal(trustedCodexPath(location, programFiles), null, location);
  }
  assert.equal(trustedCodexPath(store, undefined), null);
});

test('a malicious codex.exe first on PATH is never resolved or executed', async () => {
  const calls = [];
  const runner = async (file, args) => { calls.push([file, ...args]); return { stdout: store + '\r\n' }; };
  const checked = [];
  const cli = await findDesktopCLI({ runner, env: environment(), access: async file => { checked.push(file); } });
  assert.equal(cli, store + '\\app\\resources\\codex.exe');
  assert.deepEqual(checked, [cli]);
  assert.equal(calls.length, 1);
  assert.match(calls[0][0], /WindowsPowerShell\\v1\.0\\powershell\.exe$/);
  assert.ok(calls.every(call => !call.join(' ').toLowerCase().includes('where')));
});

test('without the Store package the install is refused instead of searching PATH', async () => {
  const calls = [];
  const runner = async (file, args) => { calls.push([file, ...args]); return { stdout: '' }; };
  await assert.rejects(findDesktopCLI({ runner, env: environment(), access: async () => {} }), /Microsoft Store/);
  assert.equal(calls.length, 1);
  const outside = async () => ({ stdout: 'C:\\Users\\scientist\\bin\r\n' });
  await assert.rejects(findDesktopCLI({ runner: outside, env: environment(), access: async () => {} }), /Microsoft Store/);
});
