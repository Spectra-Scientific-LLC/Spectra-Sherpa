# Desktop downloads and installation

!!! abstract "Summary"
    How to find and verify a published desktop installer for Windows, macOS or
    Linux. The desktop app runs the local workbench in its own window, with no
    separate Python and no cloud account; first check that your version has
    installers.

The desktop application runs the local SpectraSherpa workbench in its own application window, without a browser or separate
Python installation. Local scientific work does not require a cloud account.

## Download availability

[Open the official releases](https://github.com/Spectra-Scientific-LLC/Spectra-Sherpa/releases).
Choose a release containing **`desktop-manifest.json`**, **`SHA256SUMS`**, and an
installer for your platform. A source-code release alone is not an installer
release. If these desktop assets are absent, an installer for that version has
not been published. Unsigned Actions smoke artifacts are development candidates.

| Computer | Release asset (`VERSION` is the selected release version) |
| --- | --- |
| Apple Silicon Mac | `SpectraSherpa-VERSION-macos-arm64.dmg` |
| Windows x64 | `SpectraSherpa-VERSION-windows-x86_64.exe` |
| Ubuntu 22.04 LTS (x86-64), from v0.7.9 | `SpectraSherpa-VERSION-ubuntu-x86_64.AppImage` |

0.7.8 is the first release built with installers for all three. Check
**About This Mac** for Apple Silicon; the DMG is not a universal binary, and
Intel Macs are not supported. If an installer for your computer is absent, use
the [Python installation](../onboarding/local-30-minutes.md).
Consult the selected release's notes for supported OS versions.

## Verify your download

Compare the file's SHA-256 with its entry in `SHA256SUMS` from the same release.

```powershell
# Windows PowerShell; substitute the actual downloaded filename.
Get-FileHash .\SpectraSherpa-VERSION-windows-x86_64.exe -Algorithm SHA256
Get-AuthenticodeSignature .\SpectraSherpa-VERSION-windows-x86_64.exe
```

```bash
# macOS; substitute the actual downloaded filename.
shasum -a 256 SpectraSherpa-VERSION-macos-arm64.dmg
```

```bash
# Ubuntu; substitute the actual downloaded filename.
sha256sum SpectraSherpa-VERSION-ubuntu-x86_64.AppImage
```

On macOS, normal opening uses Gatekeeper verification. If you already have Apple
developer tools, `xcrun stapler validate <downloaded-file.dmg>` is an additional
optional ticket check; installing developer tools is not required to use the app.

Windows signature status should be **Valid** with the publisher named in the
release notes. The manifest identifies the exact source commit and artifact
hash. Report a checksum or signature mismatch with the release version and file
name; do not bypass platform signature protection to proceed.

## Install and start

### Windows

Run the signed `.exe`. Installation uses your user profile, normally
`%LOCALAPPDATA%\Programs\SpectraSherpa`, without requiring administrator rights.
Launch SpectraSherpa from the Start Menu.

### macOS

Open the notarized DMG and drag `SpectraSherpa.app` to Applications. If the shared
Applications folder is not writable, use your own `~/Applications` folder.
Launch the copied application. The first time, macOS asks whether to open an
app downloaded from the internet; choose **Open**. SpectraSherpa opens its own
native window.

### Ubuntu 22.04

The v0.7.8 AppImage needs Ubuntu 24.04 and does not start on 22.04.

Move the AppImage to a stable place and make it executable:

```bash
mkdir -p "$HOME/Applications"
mv -- SpectraSherpa-VERSION-ubuntu-x86_64.AppImage "$HOME/Applications/SpectraSherpa.AppImage"
chmod +x "$HOME/Applications/SpectraSherpa.AppImage"
```

Install the AppImage runtime library and start the application:

```bash
sudo apt-get install libfuse2
"$HOME/Applications/SpectraSherpa.AppImage"
```

**Only on Ubuntu 24.04:** it restricts the user namespaces the app's sandbox needs, so it needs
a one-time AppArmor policy for this exact path. The AppImage prints its own
policy; read it, then install it:

```bash
"$HOME/Applications/SpectraSherpa.AppImage" --print-sandbox-policy > /tmp/spectrasherpa-appimage.policy
cat /tmp/spectrasherpa-appimage.policy
sudo install -m 644 /tmp/spectrasherpa-appimage.policy /etc/apparmor.d/spectrasherpa-appimage
sudo apparmor_parser -r /etc/apparmor.d/spectrasherpa-appimage
"$HOME/Applications/SpectraSherpa.AppImage"
```

There is no sandbox-disabled fallback. If you move the AppImage, install the
policy again for the new path. A secure desktop keyring is required for saved
AI and provider credentials. The
[Ubuntu release steps](../developers/ubuntu-desktop-release.md) give more detail.

## Your data and logs

The packaged application's default data location is:

- Windows: `%USERPROFILE%\.spectra_sherpa`
- macOS/Linux: `~/.spectra_sherpa`

For managed desktop setups, `DATA_DIR` overrides that default. The pip CLI
also accepts `--data-dir`. Keep this
data directory separate from the installed application. The rotating application
log is `<data-dir>/logs/desktop.log`; include the version/build identity and the
relevant log excerpt when reporting an issue, without keys or private spectra.

Before upgrading, stop the application and back up your data directory. Keep
that backup until you have reopened and checked your saved work with the new
version. Reinstalling application files is not a data backup.

## Offline science and optional AI

After installation, disconnect the network and check a local import, workflow
execution, save/reopen and result export. These operations use local computation.
Reference downloads and remote AI providers need a network connection and
explicit configuration. The base installer excludes optional SpectroChemPy;
see [optional SpectroChemPy nodes](../nodes/spectrochempy.md) for that separate
installation path. That creates a separate Python environment; it does not add
SpectroChemPy to this frozen desktop installer.

BYOK Assistance is optional. Use the workbench's provider/key settings for your
chosen provider; no AI key is bundled. Leave it unconfigured for offline
scientific work. See [Local OSS and hosted boundaries](../introduction/cloud-vs-local.md) for
the distinction between local Assistance and paid Sherpa Advisor.

## Uninstall while retaining your work

On Windows, use Apps & features or the installed uninstaller. Keep the default
choice to retain data; deleting data is a separate, explicit choice. Silent
uninstall retains data. On macOS, remove the application. On Ubuntu, remove
`~/Applications/SpectraSherpa.AppImage`, then its policy with
`sudo apparmor_parser -R /etc/apparmor.d/spectrasherpa-appimage` and
`sudo rm /etc/apparmor.d/spectrasherpa-appimage`. Your separate data directory
remains available.
Do not remove your data directory as a routine reinstall step.

## Updating the app

Download and install a newer verified release after quitting SpectraSherpa and
backing up the complete data directory. There is no automatic update feed or
in-app updater. Opening a newer version may upgrade its local database; keep
the backup for recovery. On first launch, wait for database preparation to
finish. If startup refuses the profile, retain the displayed diagnostic and
use a disposable copy for troubleshooting.
