"""The standalone package has its own manual, protected release path."""

import io
import runpy
import tarfile
import zipfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
manifest = runpy.run_path(str(ROOT / "scripts/qualify_sdk_release.py"))["manifest"]
TAG = "spectra-sherpa-v0.7.9"
SHA = "1" * 40


def pair(root, *, source=b"module", project="spectra-sherpa-sdk"):
    dist = root / "dist"
    dist.mkdir()
    (root / "test_sdk.py").write_bytes(b"tests")
    (root / "verify_release_ci.py").write_bytes(b"gate")
    base = "spectra_sherpa_sdk-0.7.9"
    meta = f"Name: {project}\nVersion: 0.7.9\n".encode()
    module = "spectra_sherpa_sdk/__init__.py"
    notices = {"LICENSE": b"license", "NOTICE.md": b"notice"}
    with zipfile.ZipFile(dist / f"{base}-py3-none-any.whl", "w") as wheel:
        wheel.writestr(f"{base}.dist-info/METADATA", meta)
        wheel.writestr(module, b"module")
        for name, data in notices.items():
            wheel.writestr(f"{base}.dist-info/licenses/{name}", data)
    with tarfile.open(dist / f"{base}.tar.gz", "w:gz") as archive:
        for name, data in {**notices, "PKG-INFO": meta, module: source}.items():
            info = tarfile.TarInfo(f"{base}/{name}")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))


def test_sdk_manifest_is_closed_and_binds_tests(tmp_path):
    pair(tmp_path)
    record = manifest(tmp_path, TAG, SHA)
    assert record["source_commit"] == SHA and len(record["sha256"]) == 4
    (tmp_path / "test_sdk.py").write_bytes(b"different")
    assert manifest(tmp_path, TAG, SHA) != record
    with pytest.raises(ValueError):
        manifest(tmp_path, TAG + "-rc1", SHA)
    with pytest.raises(ValueError):
        manifest(tmp_path, TAG, "main")
    (tmp_path / "dist" / "extra.whl").touch()
    with pytest.raises(ValueError, match="exactly"):
        manifest(tmp_path, TAG, SHA)


@pytest.mark.parametrize("kwargs", [{"source": b"changed"}, {"project": "spectra-sherpa"}])
def test_reject_divergent_distributions(tmp_path, kwargs):
    pair(tmp_path, **kwargs)
    with pytest.raises(ValueError, match="mismatch|Wrong SDK"):
        manifest(tmp_path, TAG, SHA)


def test_sdk_approval_and_installed_tests():
    flow = yaml.safe_load((ROOT / ".github/workflows/sdk-pypi-release.yml").read_text())
    event = flow.get("on", flow.get(True))
    assert list(event) == ["workflow_dispatch"]
    assert event["workflow_dispatch"]["inputs"]["operation"]["default"] == "qualify"
    jobs = flow["jobs"]
    assert [k for k, v in jobs.items() if v["permissions"].get("id-token") == "write"] == ["publish"]
    assert jobs["qualify"]["strategy"]["matrix"] == {
        "os": ["ubuntu-22.04", "macos-latest", "windows-latest"],
        "kind": ["wheel", "sdist"],
        "python": ["3.11", "3.12", "3.13", "3.14"],
    }
    publish = jobs["publish"]
    assert publish["if"] == "inputs.operation == 'publish'"
    assert publish["needs"] == ["build", "qualify"]
    assert publish["environment"]["name"] == "pypi"
    assert publish["steps"][-1]["with"]["packages-dir"] == "release/dist/"
    assert jobs["index"]["needs"] == ["build", "publish"]
    for key in ("qualify", "publish", "index"):
        steps = jobs[key]["steps"]
        (download,) = [s for s in steps if s.get("uses", "").startswith("actions/download-artifact@")]
        assert download["with"]["artifact-ids"] == "${{ needs.build.outputs.artifact_id }}"
        commands = "\n".join(s.get("run", "") for s in steps)
        if key != "publish":
            assert "-m unittest discover -s release -p test_sdk.py" in commands
            assert "-m pip check" in commands
        else:
            assert "git ls-remote" in commands and "verify_release_ci.py --repository" in commands
            assert "qualify_sdk_release.py verify" in commands and "pip install" not in commands
