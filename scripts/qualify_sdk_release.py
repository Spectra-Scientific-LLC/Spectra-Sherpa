"""Bind the two standalone SDK artifacts and their tests to one release commit."""

import argparse
import hashlib
import json
import re
import tarfile
import zipfile
from email.parser import BytesParser
from pathlib import Path


def digest(path: Path) -> str:
    if path.is_symlink() or not path.is_file() or not path.stat().st_size:
        raise ValueError(f"Missing or invalid file: {path}")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(root: Path, tag: str, commit: str) -> dict:
    match = re.fullmatch(r"spectra-sherpa-v([0-9]+\.[0-9]+\.[0-9]+)", tag)
    if not match or not re.fullmatch("[a-f0-9]{40}", commit):
        raise ValueError("Expected a stable release tag and full commit SHA")
    version = match[1]
    base = f"spectra_sherpa_sdk-{version}"
    dist = root / "dist"
    wheel, source = dist / f"{base}-py3-none-any.whl", dist / f"{base}.tar.gz"
    if dist.is_symlink() or set(dist.iterdir()) != {wheel, source}:
        raise ValueError("Expected exactly one SDK wheel and matching sdist")
    paths = [wheel, source, root / "test_sdk.py", root / "verify_release_ci.py"]
    hashes = {p.relative_to(root).as_posix(): digest(p) for p in paths}
    with zipfile.ZipFile(wheel) as whl, tarfile.open(source, "r:gz") as src:
        if len(set(whl.namelist())) != len(whl.namelist()) or len(set(src.getnames())) != len(src.getnames()):
            raise ValueError("Duplicate archive entries")
        for name in [*whl.namelist(), *src.getnames()]:
            if name.startswith("/") or "\\" in name or ".." in name.split("/") or ":" in name:
                raise ValueError("Unsafe SDK member")
        if any(not (m.isfile() or m.isdir()) or m.name.split("/")[0] != base for m in src):
            raise ValueError("Unexpected source member")
        info = f"{base}.dist-info/"
        if any(not n.startswith(("spectra_sherpa_sdk/", info)) for n in whl.namelist()):
            raise ValueError("Unexpected wheel package")

        def read(name: str) -> bytes:
            stream = src.extractfile(f"{base}/{name}")
            if stream is None:
                raise ValueError(f"Missing {name}")
            return stream.read()

        for raw in (whl.read(info + "METADATA"), read("PKG-INFO")):
            meta = BytesParser().parsebytes(raw)
            if meta.get_all("Name") != ["spectra-sherpa-sdk"] or meta.get_all("Version") != [version]:
                raise ValueError("Wrong SDK name or version")
        for name in ("LICENSE", "NOTICE.md"):
            if not read(name) or read(name) != whl.read(info + "licenses/" + name):
                raise ValueError(f"Inconsistent {name}")
        modules = {n for n in whl.namelist() if n.startswith("spectra_sherpa_sdk/")}
        sources = {n[len(base) + 1 :] for n in src.getnames() if n.startswith(base + "/spectra_sherpa_sdk/")}
        if (
            "spectra_sherpa_sdk/__init__.py" not in modules
            or modules != sources
            or any(not n.endswith(".py") or whl.read(n) != read(n) for n in modules)
        ):
            raise ValueError("SDK module mismatch")
    return {"release_tag": tag, "source_commit": commit, "version": version, "sha256": hashes}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["create", "verify"])
    parser.add_argument("root", type=Path)
    parser.add_argument("tag")
    parser.add_argument("commit")
    args = parser.parse_args()
    record = manifest(args.root, args.tag, args.commit)
    path = args.root / "manifest.json"
    if args.action == "create":
        path.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    elif record != json.loads(path.read_bytes()):
        raise SystemExit("SDK release inputs differ from the qualified artifact")
