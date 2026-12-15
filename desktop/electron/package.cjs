'use strict';
const path = require('node:path');
const fs = require('node:fs');
// The packager's extraResource copy turns the backend's relative symlinks into
// absolute links into the staged folder, which is deleted below. Point each one
// back at its sibling inside the packaged app, and refuse any link that leaves it.
function relativizeBackendLinks(output, staged) {
  const roots = fs.readdirSync(output).filter(name => name.endsWith('.app'))
    .map(app => path.join(output, app, 'Contents', 'Resources', 'backend'));
  roots.push(path.join(output, 'resources', 'backend'));
  const stagedReal = fs.realpathSync(staged);
  let rewritten = 0;
  for (const root of roots.filter(dir => fs.existsSync(dir))) {
    const walk = dir => {
      for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
        const file = path.join(dir, entry.name);
        if (entry.isSymbolicLink()) {
          let target = fs.readlinkSync(file);
          if (path.isAbsolute(target)) {
            const inside = [staged, stagedReal].map(base => path.relative(base, target))
              .find(rel => rel && !rel.startsWith('..') && !path.isAbsolute(rel));
            if (inside === undefined) throw new Error(`Backend link leaves the bundle: ${file} -> ${target}`);
            target = path.relative(path.dirname(file), path.join(root, inside));
            fs.unlinkSync(file);
            fs.symlinkSync(target, file);
            rewritten += 1;
          }
          const resolved = path.resolve(path.dirname(file), target);
          if (path.relative(root, resolved).startsWith('..')) throw new Error(`Backend link leaves the bundle: ${file} -> ${target}`);
        } else if (entry.isDirectory()) walk(file);
      }
    };
    walk(root);
  }
  console.log(`Relative backend links restored: ${rewritten}`);
}

// Electron overwrites both names after processing extendInfo. Set them
// on the final plist before signing, without renaming the executable.
function setMacDisplayName(output) {
  const plist = path.join(output, 'SpectraSherpa.app', 'Contents', 'Info.plist');
  for (const key of ['CFBundleDisplayName', 'CFBundleName']) {
    require('node:child_process').execFileSync('/usr/bin/plutil', [
      '-replace', key, '-string', 'Spectra Sherpa', plist,
    ]);
  }
}

async function build() {
  const { packager } = await import('@electron/packager');
  if (!((process.platform === 'darwin' && process.arch === 'arm64') ||
        (['win32', 'linux'].includes(process.platform) && process.arch === 'x64'))) {
    throw new Error('Native candidates support Windows x64, Ubuntu x64 and Apple Silicon macOS');
  }
  const source = path.join(__dirname, '..', 'dist', 'SpectraSherpa');
  const binary = process.platform === 'win32' ? 'SpectraSherpa.exe' : 'SpectraSherpa';
  if (!fs.existsSync(path.join(source, binary))) throw new Error('Build the pipe-enabled frozen backend first');
  if (!fs.existsSync(path.join(__dirname, 'assets/documentation.json')) ||
      !fs.existsSync(path.join(source, '_internal/spectra_sherpa/static/desktop-help/search/search_index.json'))) {
    throw new Error('Build bundled offline documentation before packaging');
  }
  const staged = path.join(__dirname, 'staged');
  fs.mkdirSync(staged, { recursive: true });
  const backend = path.join(staged, 'backend');
  // Keep PyInstaller's relative symlinks: by default cpSync rewrites them to
  // absolute build-machine paths, which break the app on every other Mac.
  fs.cpSync(source, backend, { recursive: true, force: false, errorOnExist: true, verbatimSymlinks: true });
  try {
    const outputs = await packager({ dir: __dirname, name: 'SpectraSherpa',
      out: path.join(__dirname, 'out'), overwrite: true, asar: true,
      platform: process.platform, arch: process.arch,
      appBundleId: 'ai.spectrascientific.sherpa', appVersion: require('./package.json').version,
      electronVersion: require('./package.json').devDependencies.electron,
      // The Spectra Scientific / Spectra Sherpa logo on every platform; without an
      // icon, macOS shows Electron's own. Linux takes the logo from the AppImage.
      ...(process.platform === 'win32' ? { icon: path.join(__dirname, 'assets/logo.ico') } : {}),
      ...(process.platform === 'darwin' ? { icon: path.join(__dirname, 'assets/logo.icns') } : {}),
      appCopyright: 'Copyright © 2026 Spectra Scientific LLC. All rights reserved.',
      win32metadata: { CompanyName: 'Spectra Scientific LLC', FileDescription: 'Spectra Sherpa', ProductName: 'Spectra Sherpa' },
      extraResource: [backend],
      ignore: [/^\/test($|\/)/, /^\/staged($|\/)/, /^\/out($|\/)/, /^\/package.cjs$/, /^\/smoke.cjs$/, /^\/lifecycle-smoke.cjs$/, /^\/harden.cjs$/, /^\/hardened-smoke.cjs$/, /^\/windows-close.ps1$/, /^\/internal-native.tar.gz$/,
        // The macOS icon is a build input for the bundle, not a shell file.
        /^\/assets\/logo\.icns$/],
      executableName: 'SpectraSherpa', prune: true,
    });
    for (const output of outputs) relativizeBackendLinks(output, backend);
    if (process.platform === 'darwin') setMacDisplayName(outputs[0]);
    // Audit the bundle after its links are relative again.
    const resources = process.platform === 'darwin'
      ? path.join(outputs[0], 'SpectraSherpa.app', 'Contents', 'Resources')
      : path.join(outputs[0], 'resources');
    const evidence = process.platform === 'linux' ? 'ubuntu-evidence' : 'signing-evidence';
    require('node:child_process').execFileSync('python', [
      path.join(__dirname, '../audit_oss_bundle.py'), resources,
      path.join(__dirname, '..', evidence, 'oss-bundle-audit.json'),
    ], { stdio: 'inherit' });
    console.log(outputs.join('\n'));
  } finally { fs.rmSync(staged, { recursive: true, force: true }); }
}
build().catch(error => { console.error(error.message); process.exitCode = 1; });
