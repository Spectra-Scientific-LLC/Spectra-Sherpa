"""Ubuntu packaging preserves application bytes, sandbox and release authority."""

import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

PACKAGE = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(os.name == "nt", reason="Ubuntu AppImage tools require a POSIX filesystem and shell")


def load(name):
    spec = importlib.util.spec_from_file_location(name, PACKAGE / f"desktop/ubuntu/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_appdir_preserves_backend_and_symlinks_and_launcher_arguments(tmp_path):
    source = tmp_path / "electron"
    (source / "resources").mkdir(parents=True)
    (source / "resources/app.asar").write_bytes(b"app")
    (source / "resources/backend").write_bytes(b"exact-model-runtime")
    (source / "backend-link").symlink_to("resources/backend")
    binary = source / "SpectraSherpa"
    binary.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
    binary.chmod(0o755)
    target = tmp_path / "Application.AppDir"
    load("package").stage(source, target)
    assert (target / "backend-link").is_symlink()
    assert (target / "backend-link").read_bytes() == b"exact-model-runtime"
    result = subprocess.run(
        [str(target / "AppRun"), "argument with spaces"], capture_output=True, text=True, check=True
    )
    assert result.stdout == "argument with spaces\n"
    assert "--no-sandbox" not in result.stdout
    assert (target / "spectrasherpa.png").is_file()


def test_appimage_starts_only_the_adapter_for_claude(tmp_path):
    root = tmp_path / "App"
    (root / "resources/backend").mkdir(parents=True)
    for path, name in (("SpectraSherpa", "window"), ("resources/backend/SpectraSherpa", "adapter")):
        (root / path).write_text(f'#!/bin/sh\nprintf "{name}:%s\\n" "$*"\n')
        (root / path).chmod(0o755)
    launcher = root / "AppRun"
    launcher.write_bytes((PACKAGE / "desktop/ubuntu/AppRun").read_bytes())

    def start(*arguments):
        return subprocess.run(["sh", str(launcher), *arguments], capture_output=True, text=True, check=True).stdout

    assert start("mcp", "--pairing-id", "a b") == "adapter:mcp --pairing-id a b\n"
    assert start() == "window:\n"
    assert start("spectra://open") == "window:spectra://open\n"


def test_checksum_mismatch_refuses_cached_build_tool(tmp_path):
    path = tmp_path / "tool"
    path.write_bytes(b"untrusted")
    with pytest.raises(ValueError, match="Checksum mismatch"):
        load("package").fetch_tool({"sha256": "0" * 64}, path)


def test_ci_policy_is_path_scoped_and_rejects_policy_injection():
    policy = load("ci_policy")
    text = policy.policy(["/tmp/approved/SpectraSherpa"])
    assert f'"{Path("/tmp/approved/SpectraSherpa").resolve()}"' in text and "userns," in text
    for unsafe in ("/tmp/*", '/tmp/evil" { userns, }', "/tmp/a\nprofile other"):
        with pytest.raises(ValueError):
            policy.policy([unsafe])


def test_installer_can_print_only_its_own_policy_without_running_backend(tmp_path):
    script = PACKAGE / "desktop/ubuntu/AppRun"
    result = subprocess.run(
        ["sh", str(script), "--print-sandbox-policy"],
        env={**os.environ, "APPIMAGE": "/home/scientist/Applications/SpectraSherpa.AppImage"},
        capture_output=True,
        text=True,
        check=True,
    )
    assert '"/home/scientist/Applications/SpectraSherpa.AppImage"' in result.stdout
    assert "userns," in result.stdout and "sysctl" not in result.stdout


def test_ubuntu_precedes_signed_native_builds_and_is_part_of_release():
    public = yaml.load((PACKAGE / ".github/workflows/desktop-release.yml").read_text(), Loader=yaml.BaseLoader)
    assert public["jobs"]["build"]["needs"] == "ubuntu"
    assert set(public["jobs"]["upload"]["needs"]) == {"ubuntu", "build"}
    ubuntu = public["jobs"]["ubuntu"]
    assert ubuntu["runs-on"] == "ubuntu-22.04"
    assert "ubuntu-x86_64" in str(ubuntu)
    for name, record in json.loads((PACKAGE / "desktop/ubuntu/tools.json").read_text()).items():
        assert len(record["sha256"]) == 64
        assert "/continuous/" not in record["url"]
    source = (PACKAGE / "desktop/ubuntu/qualify.sh").read_text()
    assert 'hardened-smoke.cjs "$PWD/desktop/dist/SpectraSherpa.AppImage"' in source
    assert "--no-sandbox" not in source


def test_failed_native_qualification_retains_failure_evidence(tmp_path):
    commands = tmp_path / "bin"
    commands.mkdir()
    keyring = commands / "gnome-keyring-daemon"
    keyring.write_text("#!/bin/sh\nexit 7\n", encoding="utf-8")
    keyring.chmod(0o755)
    result = subprocess.run(
        ["bash", str(PACKAGE / "desktop/ubuntu/qualify.sh")],
        cwd=tmp_path,
        env={**os.environ, "PATH": str(commands) + os.pathsep + os.environ["PATH"]},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 7
    receipt = json.loads((tmp_path / "desktop/ubuntu-evidence/qualification.json").read_text())
    assert receipt["native_startup_and_restart"] == "failed"
    assert receipt["stage"] == "credential_store"
    assert receipt["clean_machine_acceptance"] == "pending"


@pytest.mark.parametrize("version", ["22.04", "24.04"])
def test_receipt_records_actual_userspace_and_detects_changed_image(version, tmp_path, monkeypatch):
    import hashlib

    writer = load("qualification")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BUILD_COMMIT", "c" * 40)
    monkeypatch.setattr(writer.platform, "freedesktop_os_release", lambda: {"ID": "ubuntu", "VERSION_ID": version})
    monkeypatch.setattr(writer.platform, "machine", lambda: "x86_64")
    writer.EVIDENCE.mkdir(parents=True)
    writer.IMAGE.parent.mkdir(parents=True)
    writer.IMAGE.write_bytes(b"before")
    tested = hashlib.sha256(b"before").hexdigest()
    writer.record("retained_evidence", tested)
    receipt = json.loads((writer.EVIDENCE / "qualification.json").read_text())
    assert receipt["platform"] == f"ubuntu-{version}-x86_64"
    assert receipt["appimage_sha256"] == tested
    assert receipt["source_commit"] == "c" * 40
    assert receipt["clean_machine_acceptance"] == "pending"
    assert (writer.EVIDENCE / "SHA256SUMS").read_text() == f"{tested}  {writer.IMAGE}\n"
    writer.IMAGE.write_bytes(b"after")
    with pytest.raises(ValueError, match="changed during"):
        writer.record("retained_evidence", tested)


def test_qualification_invalidates_a_previous_pass_on_appimage_change(tmp_path):
    commands = tmp_path / "bin"
    commands.mkdir()
    for command in ("gnome-keyring-daemon", "npm", "node", "sha256sum"):
        script = commands / command
        body = "exit 0"
        if command == "node":
            body = 'if [[ "$2" == *.AppImage && -n "$CHANGE_IMAGE" ]]; then echo replacement > "$2"; fi'
        if command == "sha256sum":
            body = """python3 - "$1" <<'PYTHON'
import hashlib, sys
print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest(), sys.argv[1])
PYTHON"""
        script.write_text("#!/usr/bin/env bash\n" + body + "\n")
        script.chmod(0o755)
    ubuntu = tmp_path / "desktop/ubuntu"
    ubuntu.mkdir(parents=True)
    (ubuntu / "tools.json").write_text("{}")
    (ubuntu / "package.py").write_text(
        "from pathlib import Path\nPath('desktop/dist/SpectraSherpa.AppImage').write_bytes(b'tested')\n"
    )
    (tmp_path / "desktop/dist").mkdir()
    evidence = tmp_path / "desktop/ubuntu-evidence"
    for change in ("", "yes"):
        run = subprocess.run(
            ["bash", str(PACKAGE / "desktop/ubuntu/qualify.sh")],
            cwd=tmp_path,
            env={
                **os.environ,
                "PATH": str(commands) + os.pathsep + os.environ["PATH"],
                "BUILD_COMMIT": "c" * 40,
                "CHANGE_IMAGE": change,
            },
            capture_output=True,
            text=True,
        )
        receipt = json.loads((evidence / "qualification.json").read_text())
        if change:
            assert run.returncode and "changed during" in run.stderr
            assert receipt["native_startup_and_restart"] == "failed"
            assert receipt["stage"] == "retained_evidence"
            assert "appimage_sha256" not in receipt
            assert not (evidence / "SHA256SUMS").read_text()
        else:
            assert run.returncode == 0, run.stderr
            assert receipt["native_startup_and_restart"] == "passed"
            assert (evidence / "SHA256SUMS").read_text().startswith(receipt["appimage_sha256"])


def test_a_binary_that_needs_a_newer_c_library_fails_the_build(tmp_path, capsys):
    glibc = load("glibc")
    tree = tmp_path / "app"
    (tree / "lib").mkdir(parents=True)
    (tree / "lib/ok.so").write_bytes(b"\x7fELF...\x00GLIBC_2.2.5\x00GLIBC_2.35\x00")
    (tree / "notes.txt").write_bytes(b"\x00GLIBC_2.99\x00")
    receipt = tmp_path / "evidence/glibc.json"
    assert glibc.main(str(tree), str(receipt)) == 0
    assert json.loads(receipt.read_text())["highest_needed"] == "GLIBC_2.35"
    (tree / "lib/new.so").write_bytes(b"\x7fELF...\x00GLIBC_2.4\x00GLIBC_2.38\x00")
    assert glibc.main(str(tree), str(receipt)) == 1
    assert json.loads(receipt.read_text())["newer_than_baseline"] == {"lib/new.so": "GLIBC_2.38"}
    assert glibc.main(str(tmp_path / "evidence")) == 1
    capsys.readouterr()


def test_build_checks_the_c_library_and_grants_namespaces_only_where_restricted():
    script = (PACKAGE / "desktop/ubuntu/build.sh").read_text()
    package = script.index("run package")
    check = script.index("desktop/ubuntu/glibc.py")
    guard = script.index("apparmor_restrict_unprivileged_userns")
    assert package < check < guard < script.index("sudo install") < script.index("\nfi\n") < script.index("qualify.sh")
    assert "--no-sandbox" not in script


def test_every_ubuntu_job_uses_the_supported_release():
    for path in sorted((PACKAGE / ".github/workflows").glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        assert "ubuntu-latest" not in text and "ubuntu-24.04" not in text, path.name
