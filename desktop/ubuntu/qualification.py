"""Record the observed Linux userspace and the AppImage exercised by qualify.sh."""

import hashlib
import json
import os
import platform
import re
import sys
from pathlib import Path

IMAGE = Path("desktop/dist/SpectraSherpa.AppImage")
EVIDENCE = Path("desktop/ubuntu-evidence")


def host() -> dict:
    try:
        release = platform.freedesktop_os_release()
    except OSError:
        release = {}
    try:
        libc = os.confstr("CS_GNU_LIBC_VERSION")
    except (AttributeError, OSError, ValueError):
        libc = None
    return {
        "platform": f"{release.get('ID', 'unknown')}-{release.get('VERSION_ID', 'unknown')}-{platform.machine()}",
        "libc": libc,
    }


def record(stage: str, tested_digest: str | None = None) -> None:
    commit = os.getenv("BUILD_COMMIT")
    receipt = {
        "schema_version": 1,
        **host(),
        "source_commit": commit,
        "native_startup_and_restart": "failed",
        "stage": stage,
        "clean_machine_acceptance": "pending",
    }
    if tested_digest is not None:
        if not re.fullmatch("[0-9a-f]{40}", commit or ""):
            raise ValueError("Missing Ubuntu build commit")
        with IMAGE.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != tested_digest:
            raise ValueError("AppImage changed during startup and restart")
        (EVIDENCE / "SHA256SUMS").write_text(f"{actual}  {IMAGE}\n", encoding="utf-8")
        receipt.update(native_startup_and_restart="passed", sandbox_bypass=False, appimage_sha256=actual)
    (EVIDENCE / "qualification.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    record(*sys.argv[1:])
