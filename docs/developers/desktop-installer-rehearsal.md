# macOS and Linux installer rehearsal

`.github/workflows/desktop-installer-rehearsal.yml` qualifies installing Spectra
Sherpa on macOS and Linux. It is the counterpart of the Windows silent
install/uninstall check in `desktop-release.yml`. It never tags, attests,
releases or publishes. Every job is unsigned and uses no protected environment
or secret, except the opt-in signed macOS job described below.

Run it from **Actions → Desktop installer rehearsal → Run workflow**, or push a
branch named `desktop-rehearsal/<topic>`. Pull requests and `main` never start
it automatically.

## What it qualifies

| Job | Runner | What passes |
| :--- | :--- | :--- |
| `macos-wheel-profiles` | `macos-26` (Apple Silicon), Python 3.11 and 3.12 | The same wheel, built once on Ubuntu, installs into eight fresh virtual environments: `default`, `mcp`, `scp`, `hitran`, `nist`, `postgres`, `hitran,nist`, `scp,hitran,nist`. Each one proves Workbench/SDK imports, the managed runtime attestation, optional-distribution boundaries and the CLI. |
| `macos-installer` | `macos-26` (Apple Silicon) | Frozen backend, packaged and fused Electron app, then `desktop/installer_rehearsal.py macos`. The script builds an unsigned drag-install DMG, installs it into `~/Applications`, checks the bundle identifier, version, arm64 slice and Spectra logo icon, and runs the hardened crash/recovery/close smoke on the installed copy. It then removes the app. |
| `linux-installer` | `ubuntu-22.04` (x86_64) | `desktop/ubuntu/build.sh` (the release lane's AppImage build and qualification), then `desktop/installer_rehearsal.py linux`. The script installs into `~/Applications` with a `~/.local/share/applications/spectrasherpa.desktop` entry. It installs the AppImage's own `--print-sandbox-policy` AppArmor grant and runs the hardened smoke on the installed copy. It then removes the image and entry, and restores the policy path exactly as it was: a policy that existed before is put back byte for byte, otherwise the rehearsal's policy is unloaded and removed. If any step fails, the script still removes what it installed and restores the policy. |

| `macos-signed-installer` (opt-in) | `macos-26` (Apple Silicon) | Runs only when dispatched with **sign_macos**, or on a `desktop-rehearsal/signed/<topic>` branch, and only after a reviewer approves the `desktop-release` environment. It builds the same app with release provenance, then `desktop/sign_macos.py --native-shell` signs it with the Developer ID certificate and hardened runtime, notarizes and staples both the app and the DMG, and `verify_signing_evidence.py` requires both notarization receipts to be `Accepted`. `installer_rehearsal.py macos --expect-team` then refuses the DMG unless its signature, stapled ticket and Gatekeeper verdict check out. It installs the DMG and requires the installed copy to carry the expected team, a Developer ID Application authority, the hardened runtime, a stapled ticket and the Gatekeeper source `Notarized Developer ID`. It then launches, uninstalls and checks preservation as above. The job uploads evidence only; the signed DMG never leaves the runner. |

Ubuntu wheel profiles are not repeated here. `oss-publish.yml` already gates
them on Python 3.11 and 3.12 before every publish.

On both platforms the rehearsal, like Windows, then proves three things:

- the application is gone after uninstall;
- the smoke's workflow data are byte-identical before and after uninstall;
- a random sentinel planted in the default profile `~/.spectra_sherpa` survives.

Both installers also refuse a bundle that contains an absolute symlink or one
that leaves the bundle. Such a link still resolves on the machine that built
the app, so a launch there passes, but the same app cannot start anywhere else.
macOS checks the installed app; Linux checks the tree the AppImage is built
from.

A pre-existing default profile is never overwritten. The sentinel is removed
afterwards. Each job uploads a `spectra-desktop-installer-rehearsal/1` receipt,
and the wheel rows upload `spectra-public-install-qualification/1` reports.
Wheel reports now record `platform` (system, machine, release).

The run also keeps the unsigned files for hands-on checks. Both are internal and
are not releases:

- `internal-unsigned-macos-arm64-dmg`, kept for 7 days;
- `internal-unsigned-linux-x86_64-appimage`, kept for 30 days. Compare its
  SHA-256 with `artifact.sha256` in the `linux-x86_64.json` receipt.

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

- Linux signing. The AppImage is not signed.
- The interactive Gatekeeper first-launch dialog for a downloaded (quarantined)
  copy. The signed job checks the Gatekeeper verdict with `spctl`, but a human
  still has to open a browser-downloaded DMG once; see the manual acceptance
  in [native-desktop-release.md](native-desktop-release.md).
- macOS on Intel. The native shell supports Apple Silicon only, so neither the
  desktop app nor the wheel rows run on Intel.
- Linux `.deb`/`.rpm` packages, ARM64 Linux and distributions other than
  Ubuntu 22.04.
- Upgrade-in-place over a previous version.
- Clean-machine human acceptance.
