#!/usr/bin/env bash
set -euo pipefail
mkdir -p desktop/ubuntu-evidence
writer="$(dirname "$0")/qualification.py"
# Invalidate previous success before any operation that might fail or be interrupted.
: > desktop/ubuntu-evidence/qualification.json
: > desktop/ubuntu-evidence/SHA256SUMS
qualification_stage=credential_store
record_failure() {
  local status=$?
  python3 "$writer" "$qualification_stage" || true
  exit "$status"
}
trap record_failure ERR
printf '\n' | gnome-keyring-daemon --unlock --components=secrets
qualification_stage=development_smoke
npm --prefix desktop/electron run smoke
npm --prefix desktop/electron run smoke:lifecycle
export SPECTRA_DESKTOP_SMOKE_APP="$PWD/desktop/electron/out/SpectraSherpa-linux-x64/SpectraSherpa"
npm --prefix desktop/electron run smoke
npm --prefix desktop/electron run smoke:lifecycle
node desktop/electron/harden.cjs "$SPECTRA_DESKTOP_SMOKE_APP"
node desktop/electron/harden.cjs "$SPECTRA_DESKTOP_SMOKE_APP" --verify
qualification_stage=hardened_application
node desktop/electron/hardened-smoke.cjs "$SPECTRA_DESKTOP_SMOKE_APP"
qualification_stage=appimage_packaging
python desktop/ubuntu/package.py
# Exercise the distributed AppImage itself with its production fuses and runtime.
qualification_stage=distributed_appimage
before=$(sha256sum desktop/dist/SpectraSherpa.AppImage)
node desktop/electron/hardened-smoke.cjs "$PWD/desktop/dist/SpectraSherpa.AppImage"
qualification_stage=retained_evidence
cp desktop/ubuntu/tools.json desktop/ubuntu-evidence/
python3 "$writer" "$qualification_stage" "${before%% *}"
