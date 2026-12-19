"""Exercise the final bundle gate on the layouts the native builders consume."""

import subprocess
import sys
from pathlib import Path

import pytest

DESKTOP = Path(__file__).resolve().parents[1] / "desktop"


@pytest.mark.parametrize(
    ("builder", "boundary"),
    [
        ("sign_macos.py", 'with tempfile.TemporaryDirectory(prefix="desktop-sign-'),
        ("installer_rehearsal.py", 'with tempfile.TemporaryDirectory(prefix="spectra-dmg-'),
        ("ubuntu/package.py", "shutil.copytree(source, destination"),
        ("build_windows.ps1", "& $ISCC_PATH"),
    ],
)
def test_builder_checks_logs_before_packaging(builder, boundary):
    source = (DESKTOP / builder).read_text(encoding="utf-8")
    assert source.index("check_bundle_logs.py") < source.index(boundary)


@pytest.mark.parametrize("name", ["spectra-fatal-crash.log", "desktop.LOG", "startup.log.1", "debug.LOG.2.gz"])
def test_bundle_gate_rejects_nested_log_without_reading_or_removing_it(tmp_path, name):
    root = tmp_path / "SpectraSherpa.app"
    backend = root / "Contents/Resources/backend"
    backend.mkdir(parents=True)
    (backend / "SpectraSherpa").touch()
    (tmp_path / "outside.log").touch()
    command = [sys.executable, str(DESKTOP / "check_bundle_logs.py"), str(root)]
    subprocess.run(command, check=True)
    log = backend / name
    log.write_text("private traceback")
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode != 0
    assert name in result.stderr
    assert "private traceback" not in result.stderr
    assert log.read_text() == "private traceback"
