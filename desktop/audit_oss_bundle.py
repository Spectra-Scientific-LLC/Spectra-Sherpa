"""Audit the actual Electron resources before the build can reach release signing."""

import argparse
import hashlib
import json
import marshal
import re
import subprocess
import zipfile
from pathlib import Path

from optional_exclusions import HOSTED_SERVICE_MODULES

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src" / "spectra_sherpa"
PRIVATE_PATH = re.compile(
    r"(?:^|/)(?:spectra[-_]hybrid(?:[-_]contracts)?|spectrasherpa[-_]server|spectra[-_](?:ops|server))"
    r"(?:$|/|\.|-\d)",
    re.IGNORECASE,
)
PRIVATE_UI = (
    b"/hybrid/",
    b"/config/activate-hybrid",
    b"/config/deactivate-hybrid",
    b"/config/spectrasherpa",
    b"spectra-hybrid-advisor-context/1",
    b"/ui/campaign.js",
    b"/harness/canonical-campaigns",
)


def check_path(name: str) -> None:
    if PRIVATE_PATH.search(name.replace("\\", "/")):
        raise ValueError(f"Private package in desktop payload: {name}")


def check_module(name: str) -> None:
    if any(name == mod or name.startswith(mod + ".") for mod in HOSTED_SERVICE_MODULES):
        raise ValueError(f"Private module in frozen backend: {name}")
    check_path(name.replace(".", "/"))


def check_fingerprint(data: bytes, name: str, fingerprints: set[str]) -> None:
    if len(data) >= 100 and hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest() in fingerprints:
        raise ValueError(f"Private file content in desktop payload: {name}")


def verify_code(name, code, source):
    if code is None or not source.is_file():
        raise ValueError(f"No public source for {name}")
    expected = compile(source.read_bytes(), code.co_filename, "exec", dont_inherit=True, optimize=0)
    if expected != code:
        raise ValueError(f"Frozen code differs from public source: {name}")


def audit_python(binary: Path, tracked: set[str]) -> int:
    from PyInstaller.archive.readers import CArchiveReader

    reader = CArchiveReader(str(binary))
    verify_code("desktop_entry", marshal.loads(reader.extract("desktop_entry")), ROOT / "desktop/desktop_entry.py")
    count = 0
    for entry, fields in reader.toc.items():
        check_path(entry)
        check_module(entry)
        if fields[-1] == "s" and entry != "desktop_entry" and not entry.startswith(("pyi_rth_", "pyiboot")):
            raise ValueError(f"Unexpected Python entry point: {entry}")
        if fields[-1] != "z":
            continue
        archive = reader.open_embedded_archive(entry)
        for name in archive.toc:
            check_module(name)
            if name.split(".")[0] != "spectra_sherpa":
                continue
            source = ROOT.joinpath("src", *name.split("."))
            code = archive.extract(name)
            if code is None and source.is_dir():
                continue
            reference = source / "__init__.py" if source.is_dir() else source.with_suffix(".py")
            if reference.relative_to(ROOT).as_posix() not in tracked:
                raise ValueError(f"Untracked source for frozen module: {name}")
            verify_code(name, code, reference)
            count += 1
    if not count:
        raise ValueError("Frozen archive contains no verifiable Sherpa code")
    return count


def audit_resources(resources: Path) -> dict:
    backend = resources / "backend"
    binary = backend / ("SpectraSherpa.exe" if (backend / "SpectraSherpa.exe").exists() else "SpectraSherpa")
    package = backend / "_internal/spectra_sherpa"
    if not (package / "static/index.html").is_file():
        raise ValueError("Missing packaged public frontend")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    provenance = json.loads((backend / "_internal/provenance.json").read_text(encoding="utf-8"))
    if provenance["build_commit"] != revision:
        raise ValueError("Packaged backend is from a different source revision")
    subprocess.run(
        ["git", "diff", "--exit-code", "--quiet", "HEAD", "--", "src", "desktop", "frontend"], cwd=ROOT, check=True
    )
    tracked = set(
        subprocess.check_output(["git", "ls-files", "-z", "--", "src/spectra_sherpa"], cwd=ROOT).decode().split("\0")
    )
    modules = audit_python(binary, tracked)
    fingerprints = set((ROOT / "desktop/private-file-sha256.txt").read_text().splitlines())
    if not fingerprints or any(not re.fullmatch("[a-f0-9]{64}", digest) for digest in fingerprints):
        raise ValueError("Missing or invalid private file fingerprints")
    compared = set()
    if {p.name for p in backend.iterdir()} != {binary.name, "_internal"}:
        raise ValueError("Unexpected frozen backend payload")
    for path in resources.rglob("*"):
        relative = path.relative_to(resources).as_posix()
        check_path(relative)
        if not path.is_file():
            continue
        data = path.read_bytes()
        check_fingerprint(data, relative, fingerprints)
        if path.suffix.lower() in {".zip", ".whl", ".egg"}:
            with zipfile.ZipFile(path) as archive:
                for member in archive.namelist():
                    check_path(member)
                    check_fingerprint(archive.read(member), member, fingerprints)
        if not path.is_relative_to(package):
            continue
        rel = path.relative_to(package)
        ref = SOURCE / rel
        if rel.parts[0] != "static" and ref.relative_to(ROOT).as_posix() not in tracked:
            raise ValueError(f"Untracked application file: {relative}")
        if not ref.is_file() or ref.read_bytes() != data:
            raise ValueError(f"Packaged file differs from public build: {relative}")
        if (
            rel.parts[:2] == ("static", "assets")
            and path.suffix == ".js"
            and any(marker in data for marker in PRIVATE_UI)
        ):
            raise ValueError(f"Private frontend implementation marker: {relative}")
        compared.add(rel)
    expected_static = {p.relative_to(SOURCE) for p in (SOURCE / "static").rglob("*") if p.is_file()}
    if not expected_static or not expected_static.issubset(compared):
        raise ValueError("Public frontend build was not fully packaged")
    shell = subprocess.check_output(["node", str(ROOT / "desktop/audit_shell.mjs"), str(resources.resolve())], cwd=ROOT)
    with binary.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "public_commit": revision,
        "backend_sha256": digest,
        "public_python_modules": modules,
        "public_application_files": len(compared),
        "public_shell_files": int(shell),
        "private_fingerprints_checked": len(fingerprints),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("resources", type=Path)
    parser.add_argument("receipt", type=Path)
    args = parser.parse_args()
    result = audit_resources(args.resources)
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    args.receipt.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result))
