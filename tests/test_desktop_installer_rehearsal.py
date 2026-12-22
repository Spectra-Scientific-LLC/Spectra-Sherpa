"""Contracts for the unsigned macOS/Linux installer rehearsal; no hosted runs needed."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import tomllib
from argparse import Namespace
from pathlib import Path, PurePosixPath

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


SIGNED_JOB = "macos-signed-installer"


def test_rehearsal_never_attests_releases_or_publishes():
    source = "\n".join(
        line for line in WORKFLOW.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#")
    )
    workflow = _workflow()
    assert workflow["permissions"] == {"contents": "read"}
    assert set(workflow["on"]) == {"workflow_dispatch", "push"}
    assert set(workflow["on"]["workflow_dispatch"]["inputs"]) == {"sign_macos"}
    assert workflow["on"]["workflow_dispatch"]["inputs"]["sign_macos"]["default"] == "false"
    assert workflow["on"]["push"] == {"branches": ["desktop-rehearsal/**"]}
    for job in workflow["jobs"].values():
        assert "permissions" not in job
    for forbidden in (
        "id-token",
        "attest-build-provenance",
        "attestations",
        "release_manifest",
        "gh release",
        "pypi",
        "--no-sandbox",
    ):
        assert forbidden not in source, forbidden
    for action in re.findall(r"uses:\s*(\S+)", source):
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", action), action


def test_only_the_gated_job_can_reach_signing_secrets():
    jobs = _workflow()["jobs"]
    for name, job in jobs.items():
        text = yaml.safe_dump(job)
        if name == SIGNED_JOB:
            continue
        assert "environment" not in job, name
        for forbidden in ("secrets.", "sign_macos", "notarytool", "expect-team"):
            assert forbidden not in text, (name, forbidden)
    signed = jobs[SIGNED_JOB]
    # A plain push of an ordinary rehearsal branch must never request signing.
    assert signed["if"] == (
        "${{ (github.event_name == 'workflow_dispatch' && inputs.sign_macos) || "
        "startsWith(github.ref, 'refs/heads/desktop-rehearsal/signed/') }}"
    )
    assert signed["environment"] == "desktop-release"
    # Two notarization waits (app, then DMG) must fit after the ~45 minute build.
    assert int(signed["timeout-minutes"]) >= 2 * 120 + 45
    assert signed["runs-on"] == "macos-26"
    steps = signed["steps"]
    commands = "\n".join(step.get("run", "") for step in steps)
    assert "python desktop/sign_macos.py --native-shell" in commands
    assert "python desktop/verify_signing_evidence.py --target macos-arm64" in commands
    assert '--expect-team "$APPLE_TEAM_ID"' in commands
    for step in steps:
        if step.get("uses", "").startswith("actions/upload-artifact"):
            # Evidence only: the notarized DMG is distributable and stays on the runner.
            assert ".dmg" not in step["with"]["path"] and "dist" not in step["with"]["path"]


def test_rehearsal_covers_apple_silicon_ubuntu_and_supported_pythons():
    jobs = _workflow()["jobs"]
    assert jobs["macos-installer"]["runs-on"] == "macos-26"
    assert jobs["linux-installer"]["runs-on"] == "ubuntu-22.04"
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
    include = build["strategy"]["matrix"]["include"]
    # The matrix is chosen by expression: rehearsal targets, then the full release set last.
    rows = json.loads("[" + include.rsplit("'[", 1)[1].split("]'", 1)[0] + "]") if isinstance(include, str) else include
    targets = {row["target"]: row["os"] for row in rows}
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
    entry = rehearsal.desktop_entry(PurePosixPath("/home/scientist/Applications/SpectraSherpa.AppImage"))
    assert 'Exec="/home/scientist/Applications/SpectraSherpa.AppImage" %U' in entry
    assert "--no-sandbox" not in entry


@pytest.fixture(autouse=True)
def _stand_in_adapter(request, monkeypatch):
    if not request.node.name.startswith("test_installed_adapter_must"):
        monkeypatch.setattr(rehearsal, "adapter_starts_alone", lambda executable: None)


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
                "distributions": ["spectra-sherpa", "keyring", "mcp", "mcp-types"],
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
    assert result["present_optional_distributions"] == ["keyring", "mcp", "mcp-types"]
    assert not (tmp_path / "mcp").exists(), "each profile environment is released after measurement"
    assert set(profiles._platform()) == {"machine", "release", "system"}


def _completed(stdout: str = "", stderr: str = ""):
    import subprocess

    return subprocess.CompletedProcess([], 0, stdout, stderr)


CODESIGN_DISPLAY = (
    "CodeDirectory v=20500 size=646 flags=0x10000(runtime) hashes=9+7 location=embedded\n"
    "Authority=Developer ID Application: Spectra Scientific LLC (ABCDE12345)\n"
    "Authority=Developer ID Certification Authority\n"
    "Authority=Apple Root CA\n"
    "TeamIdentifier=ABCDE12345\n"
)


def _fake_codesign(display: str, assessment: str):
    def run(*command, **kwargs):
        if command[:2] == ("codesign", "--display"):
            return _completed(stderr=display)
        if command[0] == "spctl":
            return _completed(stderr=assessment)
        return _completed()

    return run


def test_signed_identity_requires_team_developer_id_runtime_and_notarization(monkeypatch):
    notarized = "/x/SpectraSherpa.app: accepted\nsource=Notarized Developer ID\n"
    monkeypatch.setattr(rehearsal, "run", _fake_codesign(CODESIGN_DISPLAY, notarized))
    signature = rehearsal.signed_identity(Path("/x/SpectraSherpa.app"), "ABCDE12345")
    assert signature["gatekeeper"] == "Notarized Developer ID" and signature["hardened_runtime"]
    with pytest.raises(RuntimeError, match="expected Apple team"):
        rehearsal.signed_identity(Path("/x/SpectraSherpa.app"), "ZZZZZ99999")
    no_runtime = CODESIGN_DISPLAY.replace("flags=0x10000(runtime)", "flags=0x0(none)")
    monkeypatch.setattr(rehearsal, "run", _fake_codesign(no_runtime, notarized))
    with pytest.raises(RuntimeError, match="hardened runtime"):
        rehearsal.signed_identity(Path("/x/SpectraSherpa.app"), "ABCDE12345")
    development = CODESIGN_DISPLAY.replace("Developer ID Application:", "Apple Development:")
    monkeypatch.setattr(rehearsal, "run", _fake_codesign(development, notarized))
    with pytest.raises(RuntimeError, match="Developer ID Application"):
        rehearsal.signed_identity(Path("/x/SpectraSherpa.app"), "ABCDE12345")
    monkeypatch.setattr(rehearsal, "run", _fake_codesign(CODESIGN_DISPLAY, "source=Developer ID\n"))
    with pytest.raises(RuntimeError, match="notarized"):
        rehearsal.signed_identity(Path("/x/SpectraSherpa.app"), "ABCDE12345")


def _macos_signed_options(tmp_path: Path) -> Namespace:
    dmg = tmp_path / "SpectraSherpa.dmg"
    dmg.write_bytes(b"signed image")
    return Namespace(
        target="macos",
        home=tmp_path / "home",
        install_root=None,
        app=None,
        dmg=dmg,
        expect_team="ABCDE12345",
        work_dir=tmp_path / "work",
        source_revision="0" * 40,
    )


def _fake_install(dmg: Path, install_root: Path) -> Path:
    app = install_root / "SpectraSherpa.app"
    (app / "Contents/MacOS").mkdir(parents=True)
    (app / "Contents/MacOS/SpectraSherpa").write_bytes(b"\xcf\xfa\xed\xfe")
    return app


def _fake_macos_smoke(executable: Path, data_dir: Path) -> None:
    (data_dir / "logs").mkdir(parents=True)
    (data_dir / "logs/desktop.log").write_text("Application startup complete\n")


def test_signed_macos_rehearsal_records_signature_and_never_rebuilds_the_dmg(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(rehearsal, "verify_signed_dmg", lambda dmg: calls.append(("dmg", dmg.name)))
    monkeypatch.setattr(rehearsal, "build_unsigned_dmg", lambda *a: pytest.fail("signed rehearsal rebuilt the DMG"))
    monkeypatch.setattr(rehearsal, "install_from_dmg", _fake_install)
    monkeypatch.setattr(rehearsal, "macos_identity", lambda app, version: {"version": version})
    monkeypatch.setattr(
        rehearsal, "signed_identity", lambda app, team: calls.append(("app", team)) or {"team_identifier": team}
    )
    monkeypatch.setattr(rehearsal, "hardened_smoke", _fake_macos_smoke)
    receipt = rehearsal.rehearse(_macos_signed_options(tmp_path))
    assert calls == [("dmg", "SpectraSherpa.dmg"), ("app", "ABCDE12345")]
    assert receipt["signed"] is receipt["notarized"] is True and receipt["published"] is False
    assert receipt["signature"] == {"team_identifier": "ABCDE12345"}
    assert receipt["application_removed"] and receipt["default_profile_preserved"]
    assert not (tmp_path / "home/Applications/SpectraSherpa.app").exists()


def test_unaccepted_signed_dmg_is_never_installed(tmp_path, monkeypatch):
    def reject(dmg):
        raise RuntimeError("stapler validate failed")

    monkeypatch.setattr(rehearsal, "verify_signed_dmg", reject)
    monkeypatch.setattr(rehearsal, "install_from_dmg", lambda *a: pytest.fail("installed an unaccepted DMG"))
    options = _macos_signed_options(tmp_path)
    with pytest.raises(RuntimeError, match="stapler"):
        rehearsal.rehearse(options)
    assert not (options.home / ".spectra_sherpa").exists()


def test_bundle_links_must_be_relative_and_stay_inside(tmp_path):
    app = tmp_path / "SpectraSherpa.app"
    versions = app / "Contents/Resources/backend/_internal/Python.framework/Versions/3.11"
    versions.mkdir(parents=True)
    (versions / "Python").write_bytes(b"\xcf\xfa\xed\xfe")
    (versions.parent / "Current").symlink_to("3.11")
    internal = app / "Contents/Resources/backend/_internal"
    (internal / "Python").symlink_to("Python.framework/Versions/3.11/Python")
    assert rehearsal.portable_symlinks(app) == 2
    # What fs.cpSync produced by default: a link into the build machine's dist.
    (internal / "libsodium.26.dylib").symlink_to(versions / "Python")
    with pytest.raises(RuntimeError, match="absolute"):
        rehearsal.portable_symlinks(app)
    (internal / "libsodium.26.dylib").unlink()
    (internal / "escape").symlink_to("../../../../../outside")
    with pytest.raises(RuntimeError, match="leaves the bundle"):
        rehearsal.portable_symlinks(app)


def test_packager_keeps_the_backend_links_relative():
    source = (PACKAGE / "desktop/electron/package.cjs").read_text(encoding="utf-8")
    copy = re.search(r"fs\.cpSync\(source, backend, \{([^}]*)\}\)", source)
    assert copy and "verbatimSymlinks: true" in copy.group(1)
    # The packager's extraResource copy makes them absolute again; they must be
    # restored before the staged folder they point into is deleted.
    restore = source.index("for (const output of outputs) relativizeBackendLinks(output, backend);")
    assert restore < source.index("fs.rmSync(staged")
    steps = _workflow()["jobs"]["linux-installer"]["steps"]
    assert any("check-symlinks desktop/electron/out/SpectraSherpa-linux-x64" in step.get("run", "") for step in steps)


def test_installed_app_must_carry_the_spectra_logo_icon(tmp_path, monkeypatch):
    import plistlib

    monkeypatch.setattr(rehearsal, "run", lambda *command, **kwargs: _completed(stdout="arm64\n"))
    app = tmp_path / "SpectraSherpa.app"
    (app / "Contents/MacOS").mkdir(parents=True)
    (app / "Contents/MacOS/SpectraSherpa").write_bytes(b"\xcf\xfa\xed\xfe")
    (app / "Contents/Resources").mkdir()
    info = {"CFBundleIdentifier": rehearsal.BUNDLE_ID, "CFBundleShortVersionString": "0.7.0"}
    info |= {"CFBundleExecutable": "SpectraSherpa", "CFBundleIconFile": "electron.icns"}
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
    (app / "Contents/Resources/electron.icns").write_bytes(b"icns default atom")
    with pytest.raises(RuntimeError, match="Spectra logo icon"):
        rehearsal.macos_identity(app, "0.7.0")
    logo = (PACKAGE / "desktop/electron/assets/logo.icns").read_bytes()
    (app / "Contents/Resources/electron.icns").write_bytes(logo)
    with pytest.raises(RuntimeError, match="Mac display name"):
        rehearsal.macos_identity(app, "0.7.0")
    info.update(CFBundleDisplayName="Spectra Sherpa", CFBundleName="Spectra Sherpa")
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
    with pytest.raises(RuntimeError, match="Electron helper prefix"):
        rehearsal.macos_identity(app, "0.7.0")
    info["CFBundleName"] = "SpectraSherpa"
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
    identity = rehearsal.macos_identity(app, "0.7.0")
    assert identity["icon_sha256"] == rehearsal.sha256(PACKAGE / "desktop/electron/assets/logo.icns")


def _policy_host(tmp_path: Path, monkeypatch, *, existing: bytes | None):
    """Stand in for sudo, install and apparmor_parser against a temporary policy path."""
    policy = tmp_path / "etc/apparmor.d/spectrasherpa-appimage"
    policy.parent.mkdir(parents=True)
    if existing is not None:
        policy.write_bytes(existing)
    monkeypatch.setattr(rehearsal, "APPARMOR_POLICY", policy)
    # These cases describe a host that restricts user namespaces, such as Ubuntu 24.04.
    restriction = tmp_path / "restricted"
    restriction.write_text("1\n")
    monkeypatch.setattr(rehearsal, "USERNS_RESTRICTION", restriction)
    calls: list[tuple[str, ...]] = []

    def fake_run(*command, **kwargs):
        calls.append(command)
        if command[-1] == "--print-sandbox-policy":
            return Namespace(
                stdout=f'abi <abi/4.0>,\nprofile spectrasherpa "{command[0]}" flags=(unconfined) {{\n  userns,\n}}\n'
            )
        if command[:2] == ("sudo", "install"):
            Path(command[-1]).write_bytes(kwargs["input"].encode("utf-8"))
        elif command[:3] == ("sudo", "rm", "-f"):
            Path(command[-1]).unlink(missing_ok=True)
        return Namespace(stdout="")

    monkeypatch.setattr(rehearsal, "run", fake_run)
    return policy, calls


def _failing_smoke(executable: Path, data_dir: Path) -> None:
    raise RuntimeError("hardened smoke failed")


@pytest.mark.parametrize("smoke", [_fake_smoke, _failing_smoke], ids=["success", "smoke-failure"])
def test_a_preexisting_sandbox_policy_survives_the_rehearsal(tmp_path, monkeypatch, smoke):
    custom = b"# developer's own AppArmor customization\n"
    policy, _calls = _policy_host(tmp_path, monkeypatch, existing=custom)
    monkeypatch.setattr(rehearsal, "hardened_smoke", smoke)
    options = _linux_options(tmp_path)
    options.install_sandbox_policy = True
    if smoke is _failing_smoke:
        with pytest.raises(RuntimeError, match="hardened smoke failed"):
            rehearsal.rehearse(options)
    else:
        receipt = rehearsal.rehearse(options)
        assert receipt["sandbox_policy_installed"] is True and receipt["sandbox_policy_preexisting"] is True
    assert policy.read_bytes() == custom
    assert not (options.home / "Applications/SpectraSherpa.AppImage").exists()
    assert not (options.home / ".local/share/applications/spectrasherpa.desktop").exists()


def test_smoke_failure_removes_the_installed_app_and_the_new_policy(tmp_path, monkeypatch):
    policy, calls = _policy_host(tmp_path, monkeypatch, existing=None)
    monkeypatch.setattr(rehearsal, "hardened_smoke", _failing_smoke)
    options = _linux_options(tmp_path)
    options.install_sandbox_policy = True
    with pytest.raises(RuntimeError, match="hardened smoke failed"):
        rehearsal.rehearse(options)
    assert not policy.exists()
    assert ("sudo", "apparmor_parser", "-R", str(policy)) in calls
    assert not (options.home / "Applications/SpectraSherpa.AppImage").exists()
    assert not (options.home / ".local/share/applications/spectrasherpa.desktop").exists()
    assert not (options.home / ".spectra_sherpa").exists()


@pytest.mark.parametrize("existing", [None, b"# kept\n"], ids=["new-policy", "preexisting-policy"])
def test_uninstall_failure_still_restores_the_sandbox_policy(tmp_path, monkeypatch, existing):
    policy, _calls = _policy_host(tmp_path, monkeypatch, existing=existing)
    monkeypatch.setattr(rehearsal, "hardened_smoke", _fake_smoke)

    def broken_uninstall(paths, roots):
        raise RuntimeError("uninstaller failed")

    monkeypatch.setattr(rehearsal, "remove_installed", broken_uninstall)
    options = _linux_options(tmp_path)
    options.install_sandbox_policy = True
    with pytest.raises(RuntimeError, match="uninstaller failed"):
        rehearsal.rehearse(options)
    if existing is None:
        assert not policy.exists()
    else:
        assert policy.read_bytes() == existing


def test_every_macos_rehearsal_job_builds_the_offline_guide_before_packaging():
    # package.cjs refuses to package without assets/documentation.json and the
    # guide ZIP; the Ubuntu job gets them from desktop/ubuntu/build.sh.
    jobs = _workflow()["jobs"]
    for name in ("macos-installer", "macos-signed-installer"):
        steps = [step.get("run", "") for step in jobs[name]["steps"]]
        built = next(i for i, run in enumerate(steps) if "python desktop/build_documentation.py" in run)
        packaged = next(
            i
            for i, run in enumerate(steps)
            if "npm --prefix desktop/electron run package" in run or "node package.cjs" in run or "run package" in run
        )
        assert built < packaged, name
    assert "python desktop/build_documentation.py" in (PACKAGE / "desktop/ubuntu/build.sh").read_text()


def test_every_macos_rehearsal_job_bundles_provenance_before_packaging():
    # audit_oss_bundle.py, run by package.cjs, reads backend/_internal/provenance.json.
    jobs = _workflow()["jobs"]
    for name in ("macos-installer", "macos-signed-installer"):
        steps = jobs[name]["steps"]
        runs = [step.get("run", "") for step in steps]
        written = next(
            i
            for i, run in enumerate(runs)
            if "desktop/ubuntu/provenance.py" in run or "_internal/provenance.json" in run
        )
        packaged = next(i for i, run in enumerate(runs) if "run package" in run)
        assert written < packaged, name
        assert steps[written].get("env", {}).get("BUILD_COMMIT") == "${{ github.sha }}", name


@pytest.mark.parametrize("replace_installed", [False, True])
def test_linux_rehearsal_refuses_modified_installer_or_installed_image(tmp_path, monkeypatch, replace_installed):
    options = _linux_options(tmp_path)

    def changed(executable, data_dir):
        _fake_smoke(executable, data_dir)
        (executable if replace_installed else options.appimage).write_bytes(b"replaced")

    monkeypatch.setattr(rehearsal, "hardened_smoke", changed)
    with pytest.raises(RuntimeError, match="changed during rehearsal"):
        rehearsal.rehearse(options)
    assert not (options.home / "Applications/SpectraSherpa.AppImage").exists()


def test_unsigned_image_stays_in_the_rehearsal_lane():
    steps = _workflow()["jobs"]["macos-installer"]["steps"]
    images = [
        s["with"]
        for s in steps
        if s.get("uses", "").startswith("actions/upload-artifact") and ".dmg" in s["with"]["path"]
    ]
    assert len(images) == 1
    assert images[0]["name"] == "internal-unsigned-macos-arm64-dmg"
    assert images[0]["path"] == "desktop/dist/SpectraSherpa-macos-arm64-unsigned.dmg"
    assert images[0]["if-no-files-found"] == "error"


def test_signed_dmg_cannot_change_between_verification_and_uninstall(tmp_path, monkeypatch):
    options = _macos_signed_options(tmp_path)
    monkeypatch.setattr(rehearsal, "verify_signed_dmg", lambda dmg: None)
    monkeypatch.setattr(rehearsal, "install_from_dmg", _fake_install)
    monkeypatch.setattr(rehearsal, "macos_identity", lambda app, version: {"version": version})
    monkeypatch.setattr(rehearsal, "signed_identity", lambda app, team: {"team_identifier": team})

    def changed(executable, data_dir):
        _fake_macos_smoke(executable, data_dir)
        options.dmg.write_bytes(b"changed image")

    monkeypatch.setattr(rehearsal, "hardened_smoke", changed)
    with pytest.raises(RuntimeError, match="Installer changed"):
        rehearsal.rehearse(options)
    assert not (options.home / "Applications/SpectraSherpa.app").exists()


@pytest.mark.parametrize("setting", [None, "0\n"])
def test_ubuntu_22_04_gets_no_sandbox_policy(tmp_path, monkeypatch, setting):
    policy, calls = _policy_host(tmp_path, monkeypatch, existing=None)
    restriction = tmp_path / "unrestricted"
    if setting is not None:
        restriction.write_text(setting)
    monkeypatch.setattr(rehearsal, "USERNS_RESTRICTION", restriction)
    monkeypatch.setattr(rehearsal, "hardened_smoke", _fake_smoke)
    options = _linux_options(tmp_path)
    options.install_sandbox_policy = True
    receipt = rehearsal.rehearse(options)
    assert receipt["userns_restricted"] is False and receipt["sandbox_policy_installed"] is False
    assert not policy.exists() and not any(call[0] == "sudo" for call in calls)


@pytest.mark.skipif(os.name == "nt", reason="The AppImage launcher needs a POSIX shell")
@pytest.mark.parametrize(
    "body,accepted",
    [
        ("echo 'Invalid inspection connection configuration' >&2; exit 1", True),
        ("echo 'Invalid inspection connection configuration' >&2; echo noise; exit 1", False),
        ("echo 'cannot open display' >&2; exit 1", False),
        ("exit 0", False),
    ],
)
def test_installed_adapter_must_refuse_cleanly_without_the_window(tmp_path, body, accepted):
    image = tmp_path / "SpectraSherpa.AppImage"
    image.write_text(f'#!/bin/sh\n[ "$1" = mcp ] || exit 9\n{body}\n')
    image.chmod(0o755)
    if accepted:
        rehearsal.adapter_starts_alone(image)
    else:
        with pytest.raises(RuntimeError, match="did not start cleanly"):
            rehearsal.adapter_starts_alone(image)


def test_tested_appimage_is_kept_for_clean_desktop_acceptance():
    """The retained file must be the one the rehearsal installed, kept only after it passed."""
    steps = _workflow()["jobs"]["linux-installer"]["steps"]
    kept = [
        (i, s)
        for i, s in enumerate(steps)
        if s.get("uses", "").startswith("actions/upload-artifact") and ".AppImage" in s["with"]["path"]
    ]
    assert len(kept) == 1
    index, step = kept[0]
    assert step["with"]["name"] == "internal-unsigned-linux-x86_64-appimage"
    assert step["with"]["if-no-files-found"] == "error"
    assert "if" not in step
    rehearsed = next(i for i, s in enumerate(steps) if "installer_rehearsal.py linux" in s.get("run", ""))
    assert rehearsed < index
    assert f"--appimage {step['with']['path']}" in steps[rehearsed]["run"]
