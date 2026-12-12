# macOS and Linux installer rehearsal

`.github/workflows/desktop-installer-rehearsal.yml` qualifies installing Spectra
Sherpa on macOS and Linux. It is the counterpart of the Windows silent
install/uninstall check in `desktop-release.yml`. It never signs, notarizes,
tags, attests or publishes, and it uses no protected environment or secret.

Run it from **Actions → Desktop installer rehearsal → Run workflow**, or push a
branch named `desktop-rehearsal/<topic>`. Pull requests and `main` never start
it automatically.

## What it qualifies

| Job | Runner | What passes |
| :--- | :--- | :--- |
| `macos-wheel-profiles` | `macos-26` (Apple Silicon), Python 3.11 and 3.12 | The same wheel, built once on Ubuntu, installs into eight fresh virtual environments: `default`, `mcp`, `scp`, `hitran`, `nist`, `postgres`, `hitran,nist`, `scp,hitran,nist`. Each one proves Workbench/SDK imports, the managed runtime attestation, optional-distribution boundaries and the CLI. |
| `macos-installer` | `macos-26` (Apple Silicon) | Frozen backend, packaged and fused Electron app, then `desktop/installer_rehearsal.py macos`. The script builds an unsigned drag-install DMG, installs it into `~/Applications`, checks the bundle identifier, version and arm64 slice, and runs the hardened crash/recovery/close smoke on the installed copy. It then removes the app. |
| `linux-installer` | `ubuntu-24.04` (x86_64) | `desktop/ubuntu/build.sh` (the release lane's AppImage build and qualification), then `desktop/installer_rehearsal.py linux`. The script installs into `~/Applications` with a `~/.local/share/applications/spectrasherpa.desktop` entry. It installs the AppImage's own `--print-sandbox-policy` AppArmor grant and runs the hardened smoke on the installed copy. It then removes the image, entry and policy. |

Ubuntu wheel profiles are not repeated here. `oss-publish.yml` already gates
them on Python 3.11 and 3.12 before every publish.

On both platforms the rehearsal, like Windows, then proves three things:

- the application is gone after uninstall;
- the smoke's workflow data are byte-identical before and after uninstall;
- a random sentinel planted in the default profile `~/.spectra_sherpa` survives.

A pre-existing default profile is never overwritten. The sentinel is removed
afterwards. Each job uploads a `spectra-desktop-installer-rehearsal/1` receipt,
and the wheel rows upload `spectra-public-install-qualification/1` reports.
Wheel reports now record `platform` (system, machine, release).

## Installing on Linux by hand

```sh
mkdir -p ~/Applications && install -m 755 SpectraSherpa.AppImage ~/Applications/
# Ubuntu 23.10+ restricts unprivileged user namespaces; grant only this image.
~/Applications/SpectraSherpa.AppImage --print-sandbox-policy | sudo tee /etc/apparmor.d/spectrasherpa-appimage
sudo apparmor_parser -r /etc/apparmor.d/spectrasherpa-appimage
```

To uninstall, remove the image, the desktop entry and the policy
(`sudo apparmor_parser -R …`). Your profile in `~/.spectra_sherpa` is kept.

## What it does not cover

- Signing, notarization, Gatekeeper/quarantine first launch and stapled
  tickets. These stay in the signed `desktop-release.yml` lane and the manual
  acceptance in [native-desktop-release.md](native-desktop-release.md).
- macOS on Intel. The native shell supports Apple Silicon only, so neither the
  desktop app nor the wheel rows run on Intel.
- Linux `.deb`/`.rpm` packages, ARM64 Linux and distributions other than
  Ubuntu 24.04.
- Upgrade-in-place over a previous version.
- Clean-machine human acceptance.
