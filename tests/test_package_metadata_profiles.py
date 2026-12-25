"""Public installation metadata is one Workbench plus named capabilities."""

from __future__ import annotations

import hashlib
import json
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.version import Version

from spectra_sherpa.app.services import synthesis

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
INTEGRATION_ROOT = PACKAGE_ROOT.parents[1]
QUALIFICATION_REPORT = INTEGRATION_ROOT / "docs/evidence/public-install-profiles-current.json"
PAIR_TARGET = INTEGRATION_ROOT / "tools/oss-release/pair-target.json"


def _metadata() -> dict[str, Any]:
    with (PACKAGE_ROOT / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)["tool"]["poetry"]


def test_local_scientific_ranges_match_sdk_and_keep_desktop_pins() -> None:
    sdk = tomllib.loads((PACKAGE_ROOT / "sdk/pyproject.toml").read_text())["project"]

    def requirements(lines):
        entries = [Requirement(line) for line in lines if line.strip() and not line.lstrip().startswith("#")]
        return {entry.name: entry.specifier for entry in entries}

    numerical = requirements(sdk["dependencies"])
    local = requirements((PACKAGE_ROOT / "requirements.txt").read_text().splitlines())
    desktop = requirements((PACKAGE_ROOT / "desktop/requirements.txt").read_text().splitlines())
    for name, pinned in (("scipy", "1.17.1"), ("scikit-learn", "1.9.0")):
        assert SpecifierSet(_metadata()["dependencies"][name]) == numerical[name] == local[name]
        assert desktop[name] == SpecifierSet(f"=={pinned}")
        assert pinned in local[name]


def test_default_install_is_the_complete_native_workbench() -> None:
    """The obvious install command includes the UI host and local store."""

    dependencies = _metadata()["dependencies"]
    required_workbench = {
        "fastapi",
        "starlette",
        "uvicorn",
        "sqlalchemy",
        "aiosqlite",
        "alembic",
        "python-multipart",
        "greenlet",
    }
    assert required_workbench <= set(dependencies)
    for dependency in required_workbench:
        declaration = dependencies[dependency]
        assert not isinstance(declaration, dict) or declaration.get("optional") is not True

    scripts = _metadata()["scripts"]
    assert scripts == {"spectra-sherpa": "spectra_sherpa.cli:main"}


def test_public_extras_are_closed_and_independent() -> None:
    """No compatibility aggregate or second product topology is advertised."""

    metadata = _metadata()
    dependencies = metadata["dependencies"]
    extras = metadata["extras"]
    assert extras == {
        "mcp": ["mcp", "keyring"],
        "scp": ["spectrochempy", "setuptools"],
        "hitran": ["hitran-api", "hitran-api2", "nbconvert"],
        "nist": ["beautifulsoup4"],
        "postgres": ["asyncpg", "gunicorn"],
    }
    assert "cloud" not in extras
    assert "app" not in extras
    assert "core" not in extras
    assert "workbench" not in extras
    assert "production" not in extras
    for names in extras.values():
        for name in names:
            declaration = dependencies[name]
            assert isinstance(declaration, dict)
            assert declaration.get("optional") is True


def test_default_synthesis_import_does_not_require_nist_html_parser(monkeypatch) -> None:
    """Stored-reference use and app startup do not imply acquisition authority."""

    monkeypatch.setitem(sys.modules, "bs4", None)
    with pytest.raises(synthesis.SynthesisError, match=r"spectra-sherpa\[nist\]"):
        synthesis._extract_nist_jcamp_download_url("<html></html>")


def test_retained_public_profile_qualification_is_commit_and_lock_bound() -> None:
    report = json.loads(QUALIFICATION_REPORT.read_text(encoding="utf-8"))

    assert report["schema_version"] == "spectra-public-install-qualification/1"
    assert report["source_revision"] == json.loads(PAIR_TARGET.read_text(encoding="utf-8"))["public_revision"]
    lock_bytes = (PACKAGE_ROOT / "poetry.lock").read_bytes()
    lock_hash = hashlib.sha256(lock_bytes).hexdigest()
    assert report["poetry_lock_sha256"] == lock_hash
    assert set(report["profiles"]) == {
        "default",
        "mcp",
        "scp",
        "hitran",
        "nist",
        "postgres",
        "hitran,nist",
        "scp,hitran,nist",
    }
    assert report["profiles"]["default"]["present_optional_distributions"] == []
    for name, profile in report["profiles"].items():
        assert set(profile["installer_runtime"]) == {"setuptools"}
        if "scp" in name.split(","):
            assert Version(profile["installer_runtime"]["setuptools"]) >= Version("84.1.0")
    for profile in report["profiles"].values():
        assert set(profile["expected_optional_distributions"]) <= set(profile["present_optional_distributions"])
        assert profile["renderer"]["distribution"] == "plotly"
        assert isinstance(profile["renderer"]["version"], str) and profile["renderer"]["version"]
