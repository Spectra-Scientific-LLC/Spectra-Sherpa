'use strict';
const fs = require('node:fs/promises');
const path = require('node:path');
const { randomUUID } = require('node:crypto');
const { execFile } = require('node:child_process');
const { promisify } = require('node:util');
const run = promisify(execFile);
const options = { windowsHide: true, timeout: 60000, maxBuffer: 256 * 1024 };

async function writeFile(file, contents) {
  const temporary = file + '.' + randomUUID() + '.tmp';
  try {
    await fs.writeFile(temporary, contents, { mode: 0o600, flag: 'wx' });
    await fs.rename(temporary, file);
  } finally { await fs.rm(temporary, { force: true }); }
}

async function installProjectPlugin({ root, executable, codex, projectId, protectedConnection }) {
  const market = 'sherpa-local-' + projectId;
  const name = 'sherpa-project-' + projectId;
  const source = path.join(root, market);
  const plugin = path.join(source, 'plugins', name);
  const metadata = path.join(source, '.agents', 'plugins');
  const connection = path.join(root, 'connections', name + '.protected');
  await Promise.all([fs.mkdir(metadata, { recursive: true }),
    fs.mkdir(path.join(plugin, '.codex-plugin'), { recursive: true }),
    fs.mkdir(path.dirname(connection), { recursive: true })]);
  const json = (file, data) => writeFile(file, JSON.stringify(data, null, 2));
  await json(path.join(plugin, '.codex-plugin', 'plugin.json'), {
    name, version: '0.2.0', description: 'Read local Sherpa project ' + projectId,
    mcpServers: './.mcp.json', interface: { displayName: 'Sherpa Project ' + projectId },
  });
  await json(path.join(plugin, '.mcp.json'), { mcpServers: { sherpa: {
    command: executable, args: ['mcp', '--windows-connection', connection, '--project-id', String(projectId)],
  } } });
  await json(path.join(metadata, 'marketplace.json'), { name: market, interface: { displayName: 'Local Sherpa Project ' + projectId },
    plugins: [{ name, source: { source: 'local', path: './plugins/' + name },
      policy: { installation: 'AVAILABLE', authentication: 'ON_INSTALL' }, category: 'Productivity' }] });
  await run(codex, ['plugin', 'marketplace', 'add', source], options);
  await run(codex, ['plugin', 'add', name + '@' + market], options);
  // Commit the new grant only after registration succeeds; failed retries keep the previous grant.
  await writeFile(connection, protectedConnection);
}

// Only the Microsoft Store package's own CLI is trusted. WindowsApps is writable
// only by the system, unlike folders on the user's PATH, so a codex.exe planted
// earlier on PATH is never executed with the project credential.
function trustedCodexPath(installLocation, programFiles) {
  if (typeof installLocation !== 'string' || typeof programFiles !== 'string') return null;
  const location = path.win32.normalize(installLocation.trim());
  const root = path.win32.join(programFiles, 'WindowsApps') + '\\';
  if (!path.win32.isAbsolute(location) || !location.toLowerCase().startsWith(root.toLowerCase())) return null;
  if (location.split('\\').includes('..')) return null;
  return path.win32.join(location, 'app', 'resources', 'codex.exe');
}

async function findDesktopCLI({ runner = run, env = process.env, access = fs.access } = {}) {
  const ps = path.win32.join(env.SystemRoot, 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe');
  const query = '$p=Get-AppxPackage -Name OpenAI.Codex | Select-Object -First 1; if ($p) { $p.InstallLocation }';
  const { stdout } = await runner(ps, ['-NoProfile', '-NonInteractive', '-Command', query], options);
  const cli = trustedCodexPath(stdout, env.ProgramW6432 || env.ProgramFiles);
  if (!cli) throw Error('ChatGPT Desktop from the Microsoft Store is required.');
  await access(cli);
  return cli;
}

function registerChatGptInstaller({ ipcMain, getWindow, getEndpoint, admit, root, executable }) {
  let pending = false;
  ipcMain.handle('spectra:install-chatgpt-project', async (event, projectId, clientId, credential, ...extra) => {
    if (extra.length || !admit(event, getWindow(), getEndpoint()) || !Number.isSafeInteger(projectId) || projectId < 1 ||
        typeof clientId !== 'string' || !/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(clientId) ||
        typeof credential !== 'string' || !/^ssmcp_[A-Za-z0-9_-]{43}$/.test(credential)) throw Error('Invalid project connection.');
    if (pending) throw Error('A plugin installation is already in progress.');
    pending = true;
    try {
      const endpoint = getEndpoint();
      let codex;
      try { codex = await findDesktopCLI(); }
      catch { throw Error('Install or update ChatGPT Desktop on this computer, then retry.'); }
      // Protect for the signed-in Windows user; only the adapter needs the cleartext.
      const protectedConnection = await protectForAdapter({ projectId, clientId, credential, endpoint });
      try { await installProjectPlugin({ root, executable, codex, projectId, protectedConnection }); }
      catch { throw Error('ChatGPT plugin installation failed. Update ChatGPT Desktop and retry.'); }
    } finally { pending = false; }
  });
}

function protectForAdapter(connection) {
  const ps = path.join(process.env.SystemRoot, 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe');
  const protect = "Add-Type -AssemblyName System.Security; $b=[Text.Encoding]::UTF8.GetBytes([Console]::In.ReadToEnd()); [Convert]::ToBase64String([Security.Cryptography.ProtectedData]::Protect($b,$null,'CurrentUser'))";
  return new Promise((resolve, reject) => {
    const child = execFile(ps, ['-NoProfile', '-NonInteractive', '-Command', protect], options, (error, output) => {
      if (error || !output.trim()) reject(Error('Windows could not protect the connection credential.'));
      else resolve(Buffer.from(output.trim(), 'base64'));
    });
    child.stdin.on('error', () => reject(Error('Windows credential storage is unavailable.')));
    child.stdin.end(JSON.stringify(connection));
  });
}
module.exports = { registerChatGptInstaller, installProjectPlugin, protectForAdapter, findDesktopCLI, trustedCodexPath };
