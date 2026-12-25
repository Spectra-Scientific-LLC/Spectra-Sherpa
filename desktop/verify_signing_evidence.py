#!/usr/bin/env python3
"""Refuse signed release publication without the expected, byte-bound receipts."""

import argparse
import hashlib
import json
import os
import re
from pathlib import Path

OWNED_EXECUTABLES = ("SpectraSherpa.exe", "resources/backend/SpectraSherpa.exe")


def load(directory: Path, name: str):
    return json.loads((directory / name).read_text(encoding="utf-8-sig"))


def signature(record: dict, expected_subject: str, path: Path | None = None) -> None:
    if not expected_subject or record.get("publisher") != expected_subject:
        raise ValueError("Signing receipt publisher differs")
    if any(record.get(key) is not True for key in ("timestamp_verified", "authenticode_verified", "signtool_verified")):
        raise ValueError("Incomplete signature verification")
    if not re.fullmatch(r"[A-Fa-f0-9]{40}", record.get("thumbprint", "")):
        raise ValueError("Missing signing certificate identity")
    if not re.fullmatch(r"[a-f0-9]{64}", record.get("sha256", "")):
        raise ValueError("Missing signed bytes identity")
    if path is not None and hashlib.sha256(path.read_bytes()).hexdigest() != record["sha256"]:
        raise ValueError("Signed bytes changed after verification")


def macos_identity(directory: Path, installer: Path, commit: str) -> dict:
    """Bind both Apple decisions to the verified image after stapling."""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Missing signed source identity")
    identifiers = {}
    for kind in ("app", "dmg"):
        receipt = load(directory, f"macos-{kind}-notarization.json")
        if receipt.get("status") != "Accepted" or not isinstance(receipt.get("id"), str) or not receipt["id"].strip():
            raise ValueError("Missing accepted Apple notarization receipt")
        identifiers[kind] = receipt["id"]
    if identifiers["app"] == identifiers["dmg"]:
        raise ValueError("Expected distinct Apple submission IDs")
    if installer.is_symlink() or not installer.is_file() or not installer.stat().st_size:
        raise ValueError("Missing final stapled DMG")
    with installer.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "schema_version": 1,
        "source_commit": commit,
        "notarization_ids": identifiers,
        "size": installer.stat().st_size,
        "sha256": checksum,
    }


def verify(target: str, directory: Path, bundle: Path, installer: Path, expected_subject: str) -> None:
    if target == "macos-arm64":
        recorded = load(directory, "macos-stapled-image.json")
        if recorded != macos_identity(
            directory, installer, os.environ.get("GITHUB_SHA") or recorded.get("source_commit", "")
        ):
            raise ValueError("Final DMG or notarization identity changed after verification")
        return
    if target != "windows-x86_64":
        raise ValueError("Unsupported signing evidence target")
    binaries = {name: bundle / name for name in OWNED_EXECUTABLES}
    if any(not path.is_file() for path in binaries.values()):
        raise ValueError("Missing SpectraSherpa executable")
    records = load(directory, "windows-native-signatures.json")
    paths = [record["relative_path"] for record in records]
    if not binaries or len(set(paths)) != len(paths) or set(paths) != set(binaries):
        raise ValueError("Signing receipt does not cover every SpectraSherpa executable exactly once")
    for record in records:
        signature(record, expected_subject, binaries[record["relative_path"]])
    installed = load(directory, "windows-installer-signatures.json")
    signature(installed["installer"], expected_subject, installer)
    # The installer test verified this executable before uninstall removed it.
    signature(installed["uninstaller"], expected_subject)
    for name in (
        "windows-signing.log",
        "windows-verification.log",
        "windows-installer-signing.log",
        "native-install-identity.json",
    ):
        if not (directory / name).read_text(encoding="utf-8-sig").strip():
            raise ValueError("Empty Windows signing evidence")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True)
    args = parser.parse_args()
    verify(
        args.target,
        Path("desktop/signing-evidence"),
        Path("desktop/electron/out/SpectraSherpa-win32-x64"),
        (
            Path("desktop/dist/SpectraSherpa.dmg")
            if args.target == "macos-arm64"
            else Path("desktop/Output/SpectraSherpa_Setup.exe")
        ),
        os.environ.get("EXPECTED_SUBJECT", ""),
    )
