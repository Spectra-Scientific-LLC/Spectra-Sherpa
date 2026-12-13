"""Contracts for the unsigned macOS/Linux installer rehearsal; no hosted runs needed."""

from __future__ import annotations

import importlib.util
import json
import re
import tomllib
from argparse import Namespace
from pathlib import Path

import pytest
import yaml

PACKAGE = Path(__file__).resolve().parents[1]
WORKFLOW = PACKAGE / ".github/workflows/desktop-installer-rehearsal.yml"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rehearsal = _load("installer_rehearsal", PACKAGE / "desktop/installer_rehearsal.py")
profiles = _load("qualify_public_install_profiles", PACKAGE / "scripts/qualify_public_install_profiles.py")


def _workflow() -> dict:
    return yaml.load(WORKFLOW.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)


def test_rehearsal_cannot_sign_attest_or_publish():
    source = "\n".join(
        line for line in WORKFLOW.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#")
    )
    workflow = _workflow()
    assert workflow["permissions"] == {"contents": "read"}
    assert set(workflow["on"]) == {"workflow_dispatch", "push"}
    assert workflow["on"]["push"] == {"branches": ["desktop-rehearsal/**"]}
    for job in workflow["jobs"].values():
        assert "environment" not in job and "permissions" not in job
    for forbidden in (
        "secrets.",
        "id-token",
        "attest-build-provenance",
        "attestations",
        "sign_macos",
        "notarytool",
        "release_manifest",
        "gh release",
        "pypi",
        "--no-sandbox",
    ):
        assert forbidden not in source, forbidden
    for action in re.findall(r"uses:\s*(\S+)", source):
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", action), action


def test_rehearsal_covers_apple_silicon_ubuntu_and_supported_pythons():
    jobs = _workflow()["jobs"]
    assert jobs["macos-installer"]["runs-on"] == "macos-26"
    assert jobs["linux-installer"]["runs-on"] == "ubuntu-24.04"
    assert jobs["macos-wheel-profiles"]["runs-on"] == "macos-26"
    constraint = tomllib.loads((PACKAGE / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["poetry"][
        "dependencies"
    ]["python"]
    low, high = re.fullmatch(r">=3\.(\d+)\.\d+,<3\.(\d+)", constraint).groups()
    supported = [f"3.{minor}" for minor in range(int(low), int(high))]
    assert jobs["macos-wheel-profiles"]["strategy"]["matrix"]["python"] == supported
    macos = str(jobs["macos-installer"])
    assert "installer_rehearsal.py macos" in macos and "harden.cjs" in macos
    linux = str(jobs["linux-installer"])
    assert "desktop/ubuntu/build.sh" in linux
    assert "installer_rehearsal.py linux" in linux and "--install-sandbox-policy" in linux


def test_signed_release_builds_macos_on_a_current_apple_silicon_runner():
    # GitHub retired macos-14; a retired label fails the signed macOS build
    # before any step runs. The release and the rehearsal share one runner.
    release = PACKAGE / ".github/workflows/desktop-release.yml"
    build = yaml.safe_load(release.read_text(encoding="utf-8"))["jobs"]["build"]
    targets = {row["target"]: row["os"] for row in build["strategy"]["matrix"]["include"]}
    assert targets["macos-arm64"] == _workflow()["jobs"]["macos-installer"]["runs-on"]
    for path in (PACKAGE / ".github/workflows").glob("*.yml"):
        assert not re.search(r"\bmacos-1[0-4]\b", path.read_text(encoding="utf-8")), path.name


def test_uninstall_refuses_paths_outside_install_roots(tmp_path):
    root = tmp_path / "Applications"
    root.mkdir()
    inside = root / "SpectraSherpa.app"
    inside.mkdir()
    (inside / "file").write_text("x")
    outside = tmp_path / "profile"
    outside.mkdir()
    with pytest.raises(RuntimeError, match="outside the install roots"):
        rehearsal.remove_installed([outside], [root])
    assert outside.exists()
    rehearsal.remove_installed([inside], [root])
    assert not inside.exists()


def test_sentinel_never_overwrites_existing_user_data(tmp_path):
    rehearsal.plant_sentinel(tmp_path)
    with pytest.raises(RuntimeError, match="existing preservation sentinel"):
        rehearsal.plant_sentinel(tmp_path)


def test_desktop_entry_quotes_the_installed_path():
    entry = rehearsal.desktop_entry(Path("/home/scientist/Applications/SpectraSherpa.AppImage"))
    assert 'Exec="/home/scientist/Applications/SpectraSherpa.AppImage" %U' in entry
    assert "--no-sandbox" not in entry


def _linux_options(tmp_path: Path) -> Namespace:
    appimage = tmp_path / "dist/SpectraSherpa.AppImage"
    appimage.parent.mkdir()
    appimage.write_bytes(b"\x7fELF fake AppImage")
    return Namespace(
        target="linux",
        home=tmp_path / "home",
        install_root=None,
        appimage=appimage,
        install_sandbox_policy=False,
        work_dir=tmp_path / "work",
        source_revision="0" * 40,
    )


def _fake_smoke(executable: Path, data_dir: Path) -> None:
    assert executable.name == "SpectraSherpa.AppImage" and executable.parent.name == "Applications"
    (data_dir / "logs").mkdir(parents=True)
    (data_dir / "logs/desktop.log").write_text("Application startup complete\n")


def test_linux_rehearsal_installs_launches_uninstalls_and_preserves_data(tmp_path, monkeypatch):
    monkeypatch.setattr(rehearsal, "hardened_smoke", _fake_smoke)
    options = _linux_options(tmp_path)
    receipt = rehearsal.rehearse(options)
    home = options.home
    assert not (home / "Applications/SpectraSherpa.AppImage").exists()
    assert not (home / ".local/share/applications/spectrasherpa.desktop").exists()
    assert not (home / ".spectra_sherpa").exists(), "rehearsal must clean up the profile it created"
    assert receipt["schema_version"] == "spectra-desktop-installer-rehearsal/1"
    assert receipt["signed"] is receipt["notarized"] is receipt["published"] is False
    assert receipt["installed_smoke"] == "passed"
    assert receipt["application_removed"] and receipt["default_profile_preserved"]
    assert receipt["workflow_data_preserved"] and receipt["workflow_data_files"] == 1
    assert receipt["artifact"]["name"] == "SpectraSherpa.AppImage"
    json.dumps(receipt)


def test_linux_rehearsal_keeps_an_existing_profile_untouched(tmp_path, monkeypatch):
    monkeypatch.setattr(rehearsal, "hardened_smoke", _fake_smoke)
    options = _linux_options(tmp_path)
    existing = options.home / ".spectra_sherpa/spectra_platform.db"
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b"user data")
    rehearsal.rehearse(options)
    assert existing.read_bytes() == b"user data"
    assert sorted(p.name for p in existing.parent.iterdir()) == ["spectra_platform.db"]


def test_uninstall_that_damages_the_profile_fails_the_rehearsal(tmp_path, monkeypatch):
    monkeypatch.setattr(rehearsal, "hardened_smoke", _fake_smoke)
    original = rehearsal.remove_installed

    def destructive(paths, roots):
        original(paths, roots)
        (options.home / ".spectra_sherpa" / rehearsal.SENTINEL_NAME).write_text("changed\n")

    monkeypatch.setattr(rehearsal, "remove_installed", destructive)
    options = _linux_options(tmp_path)
    with pytest.raises(RuntimeError, match="default profile"):
        rehearsal.rehearse(options)


def test_install_refuses_to_replace_an_existing_installation(tmp_path):
    options = _linux_options(tmp_path)
    (options.home / "Applications").mkdir(parents=True)
    (options.home / "Applications/SpectraSherpa.AppImage").write_bytes(b"older")
    with pytest.raises(RuntimeError, match="existing installation"):
        rehearsal.install_appimage(
            options.appimage, options.home / "Applications", options.home / ".local/share/applications"
        )


def test_profile_qualification_records_platform_and_releases_each_environment(tmp_path, monkeypatch):
    calls = []

    def fake_run(*command, env=None):
        calls.append(command)
        if command[1:3] == ("-m", "venv"):
            Path(command[3], "lib").mkdir(parents=True)
            return Namespace(stdout="")
        if command[1] == "-c":
            site = Path(command[0]).parent.parent / "lib"
            (site / "module.py").write_text("x" * 10)
            payload = {
                "distributions": ["spectra-sherpa", "mcp", "mcp-types"],
                "import_seconds": 1.0,
                "renderer": {"distribution": "plotly", "version": "6.9.0"},
                "site_packages": str(site),
                "installer_runtime": {"setuptools": "80.0.0"},
                "runtime_attestation": {"numpy": "1.26.4"},
            }
            return Namespace(stdout=json.dumps(payload))
        return Namespace(stdout="Python 3.11.14\n")

    monkeypatch.setattr(profiles, "_run", fake_run)
    result = profiles._qualify_profile(
        bootstrap_python=Path("python3"), wheel=tmp_path / "w.whl", profile="mcp", root=tmp_path
    )
    assert result["environment_bytes"] == 10
    assert result["present_optional_distributions"] == ["mcp", "mcp-types"]
    assert not (tmp_path / "mcp").exists(), "each profile environment is released after measurement"
    assert set(profiles._platform()) == {"machine", "release", "system"}
