"""Regressions for the pre-signing OSS desktop boundary."""

import hashlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop"))
import audit_oss_bundle as audit


@pytest.mark.parametrize(
    "name",
    [
        "spectrasherpa_server.sherpa_engine",
        "spectra_hybrid_contracts.api",
        "spectra_sherpa.app.services.hybrid_advisor_client",
    ],
)
def test_private_modules_rejected(name):
    with pytest.raises(ValueError, match="Private"):
        audit.check_module(name)


def test_private_package_metadata_and_nested_zip_paths():
    for path in ["vendor/spectra-server-0.1.dist-info/METADATA", "lib/spectra_hybrid/pro.py"]:
        with pytest.raises(ValueError):
            audit.check_path(path)
    audit.check_module("spectra_sherpa.app.models.advisor_channel")


def test_modified_code_under_public_module_name(tmp_path):
    source = tmp_path / "public.py"
    source.write_text("def algorithm(): return 10")
    audit.verify_code("public", compile(source.read_bytes(), str(source), "exec"), source)
    with pytest.raises(ValueError, match="differs"):
        audit.verify_code("public", compile("def algorithm(): return 11", str(source), "exec"), source)


def test_every_release_lane_packages_before_signing():
    workflow = (ROOT / ".github/workflows/desktop-release.yml").read_text()
    native = workflow.index("npm --prefix desktop/electron run package")
    assert native < workflow.index("Azure Login (Windows)") < workflow.index("Sign Executable (Windows)")
    assert native < workflow.index("Codesign and Notarize (macOS)")
    ubuntu = (ROOT / "desktop/ubuntu/build.sh").read_text()
    assert ubuntu.index("run package") < ubuntu.index("desktop/ubuntu/qualify.sh")
    package = (ROOT / "desktop/electron/package.cjs").read_text()
    assert package.index("await packager(") < package.index("audit_oss_bundle.py")


def test_renamed_private_file_even_with_windows_line_endings():
    content = b"private qualification fixture\n" * 8
    fingerprints = {hashlib.sha256(content).hexdigest()}
    with pytest.raises(ValueError, match="Private file content"):
        audit.check_fingerprint(content.replace(b"\n", b"\r\n"), "renamed.dat", fingerprints)
