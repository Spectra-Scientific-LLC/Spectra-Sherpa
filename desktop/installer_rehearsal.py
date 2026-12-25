#!/usr/bin/env python3
"""Rehearse macOS DMG and Linux AppImage installation; never publishes.

This is the macOS/Linux counterpart of the Windows silent install/uninstall
qualification in ``desktop-release.yml``. It installs one already hardened
native candidate per user, verifies the installed identity, launches the
installed copy through ``hardened-smoke.cjs``, uninstalls it, and proves that
both the default profile and the smoke's workflow data are byte-identical
afterwards. Nothing is signed, notarized, tagged, attested or uploaded here;
the receipt states that explicitly.

With ``--expect-team`` the macOS rehearsal instead installs a DMG that
``sign_macos.py`` already signed, notarized and stapled. Before launch it
proves the Developer ID team, the hardened runtime, the stapled tickets and
the Gatekeeper verdict on the image and on the installed app.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCHEMA_VERSION = "spectra-desktop-installer-rehearsal/1"
BUNDLE_ID = "ai.spectrascientific.sherpa"
SENTINEL_NAME = "installer-preservation.txt"
APPARMOR_POLICY = Path("/etc/apparmor.d/spectrasherpa-appimage")
USERNS_RESTRICTION = Path("/proc/sys/kernel/apparmor_restrict_unprivileged_userns")
DESKTOP_ENTRY_NAME = "spectrasherpa.desktop"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def tree_digest(root: Path) -> dict[str, str]:
    """Map every regular file below ``root`` to its SHA-256 (symlinks are not followed)."""
    return {
        path.relative_to(root).as_posix(): sha256(path)
        for path in sorted(root.rglob("*"))
        if path.is_file() and not path.is_symlink()
    }


def run(*command: str, **kwargs) -> subprocess.CompletedProcess[str]:
    kwargs.setdefault("check", True)
    return subprocess.run(command, text=True, capture_output=True, **kwargs)


def plant_sentinel(default_profile: Path) -> tuple[Path, str]:
    default_profile.mkdir(parents=True, exist_ok=True)
    sentinel = default_profile / SENTINEL_NAME
    if sentinel.exists():
        raise RuntimeError(f"Refusing to overwrite an existing preservation sentinel: {sentinel}")
    value = str(uuid.uuid4())
    sentinel.write_text(value + "\n", encoding="utf-8")
    return sentinel, value


def remove_installed(paths: list[Path], roots: list[Path]) -> None:
    """Delete only what this installer created, never anything outside its install roots."""
    resolved_roots = [root.resolve() for root in roots]
    for path in paths:
        parent = path.parent.resolve()
        if not any(parent == root or root in parent.parents for root in resolved_roots):
            raise RuntimeError(f"Refusing to uninstall outside the install roots: {path}")
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        elif path.exists() or path.is_symlink():
            path.unlink()


def portable_symlinks(root: Path) -> int:
    """Every link must be relative and stay inside the bundle.

    An absolute link, such as one into the build machine's ``desktop/dist``,
    still resolves on the runner that built the app, so an installed launch
    there passes while the same app cannot start on any other machine.
    """
    root = root.resolve()
    count = 0
    for link in root.rglob("*"):
        if not link.is_symlink():
            continue
        count += 1
        target = Path(link.readlink())
        if target.is_absolute():
            raise RuntimeError(f"Bundle link is absolute: {link.relative_to(root)} -> {target}")
        resolved = (link.parent / target).resolve()
        if resolved != root and root not in resolved.parents:
            raise RuntimeError(f"Bundle link leaves the bundle: {link.relative_to(root)} -> {target}")
    return count


def hardened_smoke(executable: Path, data_dir: Path) -> None:
    """Crash, recover and gracefully close the installed copy on a new disposable profile."""
    if data_dir.exists():
        raise RuntimeError("The smoke profile must be a new path")
    subprocess.run(
        ["node", str(HERE / "electron/hardened-smoke.cjs"), str(executable), str(data_dir)],
        check=True,
    )


# --- macOS -------------------------------------------------------------------


def build_unsigned_dmg(app: Path, dmg: Path) -> None:
    """Same image layout as the signed lane in sign_macos.py, without signing."""
    if not (app / "Contents/MacOS/SpectraSherpa").is_file():
        raise RuntimeError("Missing native application bundle")
    subprocess.run([sys.executable, str(HERE / "check_bundle_logs.py"), str(app)], check=True)
    with tempfile.TemporaryDirectory(prefix="spectra-dmg-") as temp:
        staging = Path(temp) / "image"
        staging.mkdir()
        shutil.copytree(app, staging / app.name, symlinks=True)
        (staging / "Applications").symlink_to("/Applications", target_is_directory=True)
        dmg.parent.mkdir(parents=True, exist_ok=True)
        run(
            "hdiutil",
            "create",
            "-volname",
            "SpectraSherpa",
            "-srcfolder",
            str(staging),
            "-ov",
            "-format",
            "UDZO",
            str(dmg),
        )


def install_from_dmg(dmg: Path, install_root: Path) -> Path:
    """Drag-install equivalent: copy the app out of the mounted image, then eject it."""
    target = install_root / "SpectraSherpa.app"
    if target.exists():
        raise RuntimeError(f"Refusing to replace an existing installation: {target}")
    install_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="spectra-dmg-mount-") as mount:
        run("hdiutil", "attach", str(dmg), "-nobrowse", "-readonly", "-noautoopen", "-mountpoint", mount)
        try:
            source = Path(mount) / "SpectraSherpa.app"
            if not source.is_dir() or not (Path(mount) / "Applications").is_symlink():
                raise RuntimeError("DMG does not contain the expected drag-install layout")
            run("ditto", str(source), str(target))
        finally:
            run("hdiutil", "detach", mount)
    return target


def macos_identity(app: Path, expected_version: str) -> dict[str, object]:
    with (app / "Contents/Info.plist").open("rb") as stream:
        info = plistlib.load(stream)
    executable = app / "Contents/MacOS" / info.get("CFBundleExecutable", "")
    identity = {
        "bundle_identifier": info.get("CFBundleIdentifier"),
        "version": info.get("CFBundleShortVersionString"),
        "executable": executable.name,
        "architectures": run("lipo", "-archs", str(executable)).stdout.split(),
    }
    # The Spectra logo, not Electron's default atom, must be the bundle icon.
    icon = app / "Contents/Resources" / info.get("CFBundleIconFile", "")
    if icon.suffix != ".icns" or not icon.is_file() or sha256(icon) != sha256(HERE / "electron/assets/logo.icns"):
        raise RuntimeError("Installed app does not carry the Spectra logo icon")
    if info.get("CFBundleDisplayName") != "Spectra Sherpa":
        raise RuntimeError("Unexpected Mac display name")
    if info.get("CFBundleName") != "SpectraSherpa":
        raise RuntimeError("Mac bundle name must match the Electron helper prefix")
    identity["icon_sha256"] = sha256(icon)
    if identity["bundle_identifier"] != BUNDLE_ID or identity["version"] != expected_version:
        raise RuntimeError(f"Installed app identity mismatch: {identity}")
    if not executable.is_file() or "arm64" not in identity["architectures"]:
        raise RuntimeError(f"Installed app is not an Apple Silicon executable: {identity}")
    return identity


def verify_signed_dmg(dmg: Path) -> None:
    """The outer image must carry its own signature and stapled ticket."""
    run("codesign", "--verify", "--strict", str(dmg))
    run("xcrun", "stapler", "validate", str(dmg))
    run("spctl", "--assess", "--type", "open", "--context", "context:primary-signature", str(dmg))


def signed_identity(app: Path, team: str) -> dict[str, object]:
    """Prove the installed copy is Developer ID signed, hardened, stapled and notarized."""
    run("codesign", "--verify", "--deep", "--strict", str(app))
    display = run("codesign", "--display", "--verbose=4", str(app))
    details = display.stdout + display.stderr
    authorities = re.findall(r"^Authority=(.+)$", details, re.MULTILINE)
    team_identifier = re.search(r"^TeamIdentifier=(\S+)$", details, re.MULTILINE)
    if not team_identifier or team_identifier.group(1) != team:
        raise RuntimeError("Installed app is not signed by the expected Apple team")
    if not authorities or not re.fullmatch(rf"Developer ID Application: .+ \({team}\)", authorities[0]):
        raise RuntimeError("Installed app is not signed with a Developer ID Application certificate")
    if not re.search(r"flags=0x[0-9a-f]+\([^)]*\bruntime\b", details):
        raise RuntimeError("Installed app does not enable the hardened runtime")
    run("xcrun", "stapler", "validate", str(app))
    assessment = run("spctl", "--assess", "--type", "execute", "--verbose=2", str(app))
    if "source=Notarized Developer ID" not in assessment.stdout + assessment.stderr:
        raise RuntimeError("Gatekeeper does not accept the installed app as notarized Developer ID")
    return {
        "team_identifier": team,
        "authority": authorities[0],
        "hardened_runtime": True,
        "stapled": True,
        "gatekeeper": "Notarized Developer ID",
    }


# --- Linux -------------------------------------------------------------------


def desktop_entry(executable: Path) -> str:
    return (
        "[Desktop Entry]\nType=Application\nName=Spectra Sherpa\n"
        f'TryExec={executable}\nExec="{executable}" %U\n'
        "Icon=spectrasherpa\nCategories=Science;Education;\nTerminal=false\n"
    )


def install_appimage(appimage: Path, install_root: Path, applications: Path) -> tuple[Path, Path]:
    """Per-user AppImage install: executable image plus a desktop menu entry."""
    target = install_root / "SpectraSherpa.AppImage"
    entry = applications / DESKTOP_ENTRY_NAME
    for path in (target, entry):
        if path.exists():
            raise RuntimeError(f"Refusing to replace an existing installation: {path}")
    install_root.mkdir(parents=True, exist_ok=True)
    applications.mkdir(parents=True, exist_ok=True)
    shutil.copy2(appimage, target)
    target.chmod(0o755)
    entry.write_text(desktop_entry(target), encoding="utf-8")
    return target, entry


def userns_restricted() -> bool:
    """Ubuntu 24.04 restricts user namespaces. Ubuntu 22.04 does not and cannot parse the grant."""
    try:
        return USERNS_RESTRICTION.read_text(encoding="ascii").strip() == "1"
    except OSError:
        return False


class SandboxPolicy:
    """The rehearsal's AppArmor grant, restoring exactly what was there before.

    A developer machine may already have a customized policy at this path. Keep
    its bytes before writing ours, and on success or failure put them back (or
    remove ours when nothing was there), so the rehearsal leaves no privileged
    policy behind and loses no customization.
    """

    def __init__(self) -> None:
        self.previous: bytes | None = None
        self.installed = False

    def install(self, installed: Path) -> str:
        """The documented user step: the AppImage prints its own user-namespace grant."""
        policy = run(str(installed), "--print-sandbox-policy").stdout
        if f'"{installed}"' not in policy or "userns," not in policy:
            raise RuntimeError("AppImage printed an unexpected sandbox policy")
        self.previous = APPARMOR_POLICY.read_bytes() if APPARMOR_POLICY.exists() else None
        # Mark first: a failed write or parse is still restored by restore().
        self.installed = True
        run("sudo", "install", "-m", "644", "/dev/stdin", str(APPARMOR_POLICY), input=policy)
        run("sudo", "apparmor_parser", "-r", str(APPARMOR_POLICY))
        return policy

    def restore(self) -> None:
        if not self.installed:
            return
        if self.previous is None:
            run("sudo", "apparmor_parser", "-R", str(APPARMOR_POLICY), check=False)
            run("sudo", "rm", "-f", str(APPARMOR_POLICY))
        else:
            run("sudo", "install", "-m", "644", "/dev/stdin", str(APPARMOR_POLICY), input=self.previous.decode("utf-8"))
            run("sudo", "apparmor_parser", "-r", str(APPARMOR_POLICY))
        self.installed = False


def adapter_starts_alone(executable: Path) -> None:
    """Start the installed AppImage as Claude Desktop does, with a connection that does not exist.

    A clean refusal proves that the launcher reached the bundled adapter without
    opening the application. Standard output must stay free for protocol messages.
    """
    unknown = "00000000-0000-4000-8000-000000000000"
    result = subprocess.run(
        [str(executable), "mcp", "--pairing-id", unknown],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=120,
        check=False,
    )
    if result.returncode == 0 or result.stdout or "Invalid inspection connection" not in result.stderr:
        raise RuntimeError(f"Installed adapter did not start cleanly: {result.returncode} {result.stderr[-400:]}")


# --- Rehearsal ----------------------------------------------------------------


def rehearse(options: argparse.Namespace) -> dict[str, object]:
    home = options.home.resolve()
    default_profile = home / ".spectra_sherpa"
    install_root = (options.install_root or home / "Applications").resolve()
    version = json.loads((HERE / "electron/package.json").read_text(encoding="utf-8"))["version"]
    receipt: dict[str, object] = {
        "schema_version": SCHEMA_VERSION,
        "source_revision": options.source_revision,
        "platform": {"system": platform.system(), "machine": platform.machine(), "release": platform.release()},
        "signed": False,
        "notarized": False,
        "published": False,
    }
    created_profile = not default_profile.exists()
    sentinel, sentinel_value = plant_sentinel(default_profile)
    roots = [install_root]
    installed: list[Path] = []
    policy = SandboxPolicy()
    try:
        if options.target == "macos":
            artifact = options.dmg.resolve()
            team = getattr(options, "expect_team", None)
            if team:
                original_digest = sha256(artifact)
                verify_signed_dmg(artifact)
            else:
                build_unsigned_dmg(options.app.resolve(), artifact)
                original_digest = sha256(artifact)
            app = install_from_dmg(artifact, install_root)
            installed.append(app)
            receipt["identity"] = macos_identity(app, version)
            receipt["identity"]["portable_symlinks"] = portable_symlinks(app)
            executable = app / "Contents/MacOS/SpectraSherpa"
            if team:
                receipt["signature"] = signed_identity(app, team)
                receipt["signed"] = receipt["notarized"] = True
                receipt["installer"] = "Developer ID signed, notarized and stapled UDZO DMG, drag-install"
            else:
                receipt["installer"] = "unsigned UDZO DMG, drag-install to per-user Applications"
        else:
            artifact = options.appimage.resolve()
            original_digest = sha256(artifact)
            applications = home / ".local/share/applications"
            roots.append(applications)
            executable, entry = install_appimage(artifact, install_root, applications)
            installed.extend([executable, entry])
            if sha256(executable) != original_digest:
                raise RuntimeError("Installed AppImage differs from candidate")
            receipt["identity"] = {"desktop_entry": DESKTOP_ENTRY_NAME, "version": version}
            receipt["installer"] = "per-user AppImage with desktop entry"
            receipt["userns_restricted"] = userns_restricted()
            if options.install_sandbox_policy and receipt["userns_restricted"]:
                policy.install(executable)
                receipt["sandbox_policy_preexisting"] = policy.previous is not None
            receipt["sandbox_policy_installed"] = policy.installed
        receipt["artifact"] = {"name": artifact.name, "bytes": artifact.stat().st_size, "sha256": original_digest}

        smoke_data = options.work_dir.resolve() / "installed-profile"
        hardened_smoke(executable, smoke_data)
        if options.target == "linux" and sha256(executable) != original_digest:
            raise RuntimeError("Installed AppImage changed during rehearsal")
        receipt["installed_smoke"] = "passed"
        if options.target == "linux":
            adapter_starts_alone(executable)
            receipt["installed_adapter"] = "starts without the application window"
        before = tree_digest(smoke_data)
        if not before:
            raise RuntimeError("The installed smoke created no persisted data")

        remove_installed(installed, roots)
        policy.restore()
        if any(path.exists() for path in installed):
            raise RuntimeError("Uninstall left the application installed")
        if tree_digest(smoke_data) != before:
            raise RuntimeError("Uninstall changed persisted workflow data")
        if sentinel.read_text(encoding="utf-8").strip() != sentinel_value:
            raise RuntimeError("Uninstall removed or modified the default profile")
        if sha256(artifact) != original_digest:
            raise RuntimeError("Installer changed during rehearsal")
        receipt.update(
            {
                "application_removed": True,
                "default_profile_preserved": True,
                "workflow_data_preserved": True,
                "workflow_data_files": len(before),
            }
        )
        return receipt
    finally:
        # On any failure, remove only what this rehearsal created: the installed
        # application and its desktop entry, then the policy it wrote. Each step
        # runs even if another fails, without hiding the original error.
        cleanup_errors: list[str] = []
        leftover = [path for path in installed if path.exists() or path.is_symlink()]
        if leftover:
            try:
                remove_installed(leftover, roots)
            except Exception as exc:  # noqa: BLE001 - reported below, never masks the cause
                cleanup_errors.append(f"application cleanup failed: {exc}")
        try:
            policy.restore()
        except Exception as exc:  # noqa: BLE001
            cleanup_errors.append(f"sandbox policy restore failed: {exc}")
        sentinel.unlink(missing_ok=True)
        if created_profile and default_profile.is_dir() and not any(default_profile.iterdir()):
            default_profile.rmdir()
        for error in cleanup_errors:
            print(f"installer rehearsal cleanup: {error}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="target", required=True)
    check = sub.add_parser("check-symlinks", help="Refuse absolute or escaping links in a packaged app tree")
    check.add_argument("root", type=Path)
    for name in ("macos", "linux"):
        command = sub.add_parser(name)
        command.add_argument("--receipt", type=Path, required=True)
        command.add_argument("--source-revision", required=True)
        command.add_argument("--work-dir", type=Path, required=True, help="New directory for the smoke profile")
        command.add_argument("--home", type=Path, default=Path.home())
        command.add_argument("--install-root", type=Path)
        if name == "macos":
            command.add_argument("--app", type=Path, help="Hardened SpectraSherpa.app (unsigned rehearsal)")
            command.add_argument(
                "--dmg", type=Path, required=True, help="Unsigned: where to write the DMG; signed: the notarized DMG"
            )
            command.add_argument(
                "--expect-team",
                help="Install an already signed, notarized DMG and require this 10-character Apple team",
            )
        else:
            command.add_argument("--appimage", type=Path, required=True)
            command.add_argument(
                "--install-sandbox-policy",
                action="store_true",
                help="Install the AppImage's printed AppArmor userns grant with sudo (CI runners)",
            )
    options = parser.parse_args(argv)
    if options.target == "check-symlinks":
        print(f"{portable_symlinks(options.root)} portable links in {options.root}")
        return 0
    if options.target == "macos":
        if options.expect_team is not None and not re.fullmatch(r"[A-Z0-9]{10}", options.expect_team):
            parser.error("--expect-team must be a 10-character Apple team identifier")
        if options.expect_team is None and options.app is None:
            parser.error("the unsigned rehearsal needs --app")
        if options.expect_team is not None and not options.dmg.is_file():
            parser.error("the signed rehearsal needs an existing notarized --dmg")
    expected = {"macos": ("Darwin", "arm64"), "linux": ("Linux", "x86_64")}[options.target]
    if (platform.system(), platform.machine()) != expected:
        parser.error(f"{options.target} rehearsal runs on {expected[0]} {expected[1]} only")
    options.work_dir.mkdir(parents=True, exist_ok=False)
    receipt = rehearse(options)
    options.receipt.parent.mkdir(parents=True, exist_ok=True)
    options.receipt.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
