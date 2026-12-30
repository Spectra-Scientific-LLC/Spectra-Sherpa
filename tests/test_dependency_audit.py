"""Dependency audits include test and delivery tools and fail closed on scanner errors."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest

PACKAGE_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def audit():
    spec = importlib.util.spec_from_file_location("dependency_audit", PACKAGE_ROOT / "scripts/audit_dependencies.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("expires", "error"),
    [
        ("", "requires.*expires"),
        ('expires = ""', "requires.*expires"),
        ('expires = "2027-02-29"', "invalid expires"),
        ("expires = 20270131", "invalid expires"),
        ('expires = "2027-01-30"', "expired on 2027-01-30"),
        ('expires = "2027-01-31"', "expired on 2027-01-31"),
    ],
)
def test_invalid_python_waiver_stops_before_scanning(audit, tmp_path, monkeypatch, expires, error):
    path = tmp_path / "audit-ignore.toml"
    path.write_text(f'[[pip-audit.ignore]]\nid="CVE-2026-137940"\nreason="fixture"\n{expires}\n')
    (tmp_path / "requirements.txt").touch()
    monkeypatch.setattr(audit, "_require_tool", lambda name: None)
    with patch.object(audit, "date", wraps=date) as clock, patch.object(audit, "_run") as run:
        clock.today.return_value = date(2027, 1, 31)
        with pytest.raises(SystemExit, match=error):
            audit.audit_python(tmp_path, ignore_file=path, all_extras_mode="warn")
        run.assert_not_called()


@pytest.mark.parametrize("expiry", ['"2027-01-31"', "2027-01-31"])
def test_python_waiver_applies_until_day_before_expiry(audit, tmp_path, expiry):
    path = tmp_path / "audit-ignore.toml"
    path.write_text(f'[[pip-audit.ignore]]\nid="CVE-2026-137940"\nreason="fixture"\nexpires={expiry}\n')
    with patch.object(audit, "date", wraps=date) as clock:
        clock.today.return_value = date(2027, 1, 30)
        assert audit._load_pip_audit_ignores(path) == ["CVE-2026-137940"]


@pytest.fixture
def npm_tree(tmp_path):
    for path in ("frontend", "desktop/electron"):
        directory = tmp_path / path
        directory.mkdir(parents=True)
        (directory / "package-lock.json").write_text("{}", encoding="utf-8")
    return tmp_path


def _report(advisory=None):
    return json.dumps(
        {
            "auditReportVersion": 2,
            "vulnerabilities": (
                {}
                if advisory is None
                else {"tool": {"severity": "high", "via": [{"url": advisory, "severity": "high"}]}}
            ),
        }
    )


def test_default_cli_audits_both_complete_locks(audit, npm_tree, monkeypatch):
    calls = []
    # npm's offline mode returns a misleading empty success report. Both this
    # inherited setting and a project's .npmrc must lose to the explicit flag.
    monkeypatch.setenv("NPM_CONFIG_OFFLINE", "true")
    monkeypatch.setattr(sys, "argv", ["audit", "--repo", str(npm_tree), "--skip-python"])
    monkeypatch.setattr(audit, "_require_tool", lambda name: None)

    def run(args, **kwargs):
        calls.append((args, kwargs["cwd"]))
        return subprocess.CompletedProcess(args, 0, _report(), "")

    monkeypatch.setattr(audit.subprocess, "run", run)
    assert audit.main() == 0
    assert [directory for _, directory in calls] == [npm_tree / "frontend", npm_tree / "desktop/electron"]
    for args, _ in calls:
        assert "--package-lock-only" in args
        assert "--offline=false" in args
        assert "--omit=dev" not in args
        assert "--include=dev" in args
        assert "--include=optional" in args
        assert "--json" in args


@pytest.mark.parametrize("path", ["frontend", "desktop/electron"])
@pytest.mark.parametrize(
    "advisory",
    ["GHSA-834v-8h66-3h79", "GHSA-xjj6-f33q-929c", "GHSA-jr5w-w6x2-84p9"],
)
def test_dev_advisories_block_each_lock(audit, npm_tree, monkeypatch, path, advisory):
    monkeypatch.setattr(audit, "_require_tool", lambda name: None)
    monkeypatch.setattr(
        audit.subprocess,
        "run",
        lambda args, **kwargs: subprocess.CompletedProcess(
            args, 1, _report(f"https://github.com/advisories/{advisory}"), ""
        ),
    )
    with pytest.raises(SystemExit, match=advisory):
        audit.audit_npm(npm_tree / path, scope="full", ignore_file=npm_tree / "no-waivers.toml")


@pytest.mark.parametrize("path", ["frontend", "desktop/electron"])
def test_missing_lock_fails_instead_of_skipping(audit, tmp_path, monkeypatch, path):
    monkeypatch.setattr(audit, "_require_tool", lambda name: None)
    with pytest.raises(SystemExit, match="required npm audit lockfile missing"):
        audit.audit_npm(tmp_path / path, scope="full", ignore_file=tmp_path / "ignore.toml")


@pytest.mark.parametrize("returncode", [0, 1])
@pytest.mark.parametrize(
    "report",
    ["not json", "[]", "{}", '{"auditReportVersion":2,"vulnerabilities":{},"error":{"code":"E503"}}'],
)
def test_scanner_errors_fail_closed(audit, npm_tree, monkeypatch, report, returncode):
    monkeypatch.setattr(audit, "_require_tool", lambda name: None)
    monkeypatch.setattr(
        audit.subprocess, "run", lambda args, **kwargs: subprocess.CompletedProcess(args, returncode, report, "")
    )
    with pytest.raises(SystemExit, match="npm audit returned"):
        audit.audit_desktop(npm_tree, ignore_file=npm_tree / "ignore.toml")


def test_runtime_diagnostic_does_not_narrow_desktop(audit, npm_tree, monkeypatch):
    calls = []
    monkeypatch.setattr(sys, "argv", ["audit", "--repo", str(npm_tree), "--skip-python", "--frontend-scope", "runtime"])
    monkeypatch.setattr(audit, "audit_frontend", lambda repo, **kwargs: calls.append(("frontend", kwargs["scope"])))
    monkeypatch.setattr(audit, "audit_desktop", lambda repo, **kwargs: calls.append(("desktop", "full")))
    assert audit.main() == 0
    assert calls == [("frontend", "runtime"), ("desktop", "full")]


def test_runtime_diagnostic_also_forces_online_audit(audit, npm_tree, monkeypatch):
    calls = []
    monkeypatch.setenv("NPM_CONFIG_OFFLINE", "true")
    monkeypatch.setattr(audit, "_require_tool", lambda name: None)
    monkeypatch.setattr(audit, "_run", lambda args, **kwargs: calls.append(args) or 0)
    audit.audit_frontend(npm_tree, scope="runtime", ignore_file=npm_tree / "ignore.toml")
    assert len(calls) == 1
    assert "--offline=false" in calls[0]


def test_explicit_python_only_mode_skips_both_npm_locks(audit, npm_tree, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["audit", "--repo", str(npm_tree), "--skip-frontend", "--skip-desktop"])
    monkeypatch.setattr(audit, "audit_python", lambda repo, **kwargs: None)
    monkeypatch.setattr(audit, "audit_npm", lambda *args, **kwargs: pytest.fail("explicitly skipped npm audit ran"))
    assert audit.main() == 0


def test_reviewed_waiver_cannot_hide_another_advisory(audit, npm_tree, monkeypatch):
    monkeypatch.setattr(audit, "_require_tool", lambda name: None)
    monkeypatch.setattr(audit, "_load_npm_audit_ignores", lambda path: {"GHSA-834v-8h66-3h79": "test-only waiver"})
    report = json.loads(_report("https://github.com/advisories/GHSA-834v-8h66-3h79"))
    report["vulnerabilities"]["second"] = {
        "severity": "high",
        "via": [{"url": "https://github.com/advisories/GHSA-xjj6-f33q-929c", "severity": "high"}],
    }
    monkeypatch.setattr(
        audit.subprocess, "run", lambda args, **kwargs: subprocess.CompletedProcess(args, 1, json.dumps(report), "")
    )
    with pytest.raises(SystemExit, match="GHSA-xjj6-f33q-929c"):
        audit.audit_desktop(npm_tree, ignore_file=npm_tree / "ignore.toml")


def test_expired_waiver_fails(audit, npm_tree):
    path = npm_tree / "ignore.toml"
    path.write_text(
        '[[npm-audit.ignore]]\nid="GHSA-834v-8h66-3h79"\nreason="test"\nexpires="2000-01-01"\n', encoding="utf-8"
    )
    with pytest.raises(SystemExit, match="expired"):
        audit._load_npm_audit_ignores(path)


def test_scanner_failure_cannot_be_waived(audit, npm_tree, monkeypatch):
    monkeypatch.setattr(audit, "_require_tool", lambda name: None)
    monkeypatch.setattr(audit, "_load_npm_audit_ignores", lambda path: {"GHSA-834v-8h66-3h79": "test-only waiver"})
    monkeypatch.setattr(
        audit.subprocess,
        "run",
        lambda args, **kwargs: subprocess.CompletedProcess(
            args, 2, _report("https://github.com/advisories/GHSA-834v-8h66-3h79"), "scanner failed"
        ),
    )
    with pytest.raises(SystemExit, match="incomplete or failed report"):
        audit.audit_desktop(npm_tree, ignore_file=npm_tree / "ignore.toml")


@pytest.mark.parametrize("case", ["exact", "critical", "other-package", "private-lock", "non-ghsa", "low", "mixed-low"])
def test_waivers_are_individual_severity_and_lock_scoped(audit, npm_tree, monkeypatch, case):
    identity = "GHSA-834v-8h66-3h79"
    monkeypatch.setattr(audit, "_require_tool", lambda name: None)
    monkeypatch.setattr(
        audit,
        "_load_npm_audit_ignores",
        lambda path: {identity: {"package": "tool", "lockfile": "frontend/package-lock.json", "severity": "high"}},
    )
    report = json.loads(_report(f"https://github.com/advisories/{identity}"))
    issue = report["vulnerabilities"]["tool"]
    directory = npm_tree / "frontend"
    if case in {"critical", "low"}:
        issue["severity"] = issue["via"][0]["severity"] = case
    if case == "other-package":
        report["vulnerabilities"] = {"different-tool": issue}
    if case == "non-ghsa":
        issue["via"].append({"url": "https://nvd.nist.gov/vuln/detail/CVE-2026-999999", "severity": "high"})
    if case == "mixed-low":
        issue["via"].append({"url": "https://nvd.nist.gov/vuln/detail/CVE-2026-111111", "severity": "low"})
    if case == "private-lock":
        directory = npm_tree / "private" / "frontend"
        directory.mkdir(parents=True)
        (directory / "package-lock.json").write_text("{}")
    monkeypatch.setattr(
        audit.subprocess, "run", lambda args, **kwargs: subprocess.CompletedProcess(args, 1, json.dumps(report), "")
    )
    if case in {"exact", "low", "mixed-low"}:
        audit.audit_npm(directory, scope="full", ignore_file=npm_tree / "scripts/audit-ignore.toml")
    else:
        with pytest.raises(SystemExit, match="without a reviewed suppression"):
            audit.audit_npm(directory, scope="full", ignore_file=npm_tree / "scripts/audit-ignore.toml")


@pytest.mark.parametrize(
    "case",
    ["exact", "affected-version", "missing-node", "missing-nodes", "invalid-lock", "packages-list", "packages-null"],
)
def test_version_scoped_nonapplicability_never_waives_other_versions(audit, npm_tree, monkeypatch, case):
    identity = "GHSA-g3hv-75wg-m249"
    directory = npm_tree / "frontend"
    packages = {"node_modules/legacy/minimatch": {"version": "3.1.5"}}
    if case == "affected-version":
        packages["node_modules/modern/minimatch"] = {"version": "10.2.5"}
    nodes = list(packages)
    if case in {"packages-list", "packages-null"}:
        packages = [] if case == "packages-list" else None
    if case == "missing-node":
        nodes.append("node_modules/unrecorded/minimatch")
    (directory / "package-lock.json").write_text(
        "bad" if case == "invalid-lock" else json.dumps({"packages": packages})
    )
    monkeypatch.setattr(audit, "_require_tool", lambda name: None)
    monkeypatch.setattr(
        audit,
        "_load_npm_audit_ignores",
        lambda path: {
            identity: {
                "package": "minimatch",
                "lockfile": "frontend/package-lock.json",
                "severity": "moderate",
                "versions": ["3.1.5", "5.1.9"],
            }
        },
    )
    issue = {
        "severity": "moderate",
        "nodes": nodes,
        "via": [{"url": f"https://github.com/advisories/{identity}", "severity": "moderate"}],
    }
    if case == "missing-nodes":
        issue.pop("nodes")
    report = {"auditReportVersion": 2, "vulnerabilities": {"minimatch": issue}}
    monkeypatch.setattr(
        audit.subprocess, "run", lambda args, **kwargs: subprocess.CompletedProcess(args, 1, json.dumps(report), "")
    )
    if case == "exact":
        audit.audit_npm(directory, scope="full", ignore_file=npm_tree / "scripts/audit-ignore.toml")
    else:
        with pytest.raises(SystemExit, match="without a reviewed suppression"):
            audit.audit_npm(directory, scope="full", ignore_file=npm_tree / "scripts/audit-ignore.toml")


@pytest.mark.parametrize("versions", ["[]", '["3.1.5", "3.1.5"]', '[">=3"]', "[false]", '[["3.1.5"]]'])
def test_nonapplicability_versions_must_be_distinct_exact_releases(audit, tmp_path, versions):
    path = tmp_path / "audit-ignore.toml"
    path.write_text(
        '[[npm-audit.ignore]]\nid="GHSA-g3hv-75wg-m249"\nreason="fixture"\nexpires="2099-01-01"\npackage="minimatch"\nlockfile="frontend/package-lock.json"\nseverity="moderate"\nversions='
        + versions
    )
    with pytest.raises(SystemExit, match="distinct exact versions"):
        audit._load_npm_audit_ignores(path)


@pytest.mark.parametrize("case", ["dev", "runtime", "absent-dev", "unreported-runtime", "other-version"])
def test_development_only_disposition_checks_every_installed_copy(audit, npm_tree, monkeypatch, case):
    identity = "GHSA-fc5q-39xc-vjpf"
    directory = npm_tree / "frontend"
    node = "node_modules/picomatch"
    packages = {node: {"version": "4.0.7", "dev": True}}
    if case == "runtime":
        packages[node]["dev"] = False
    elif case == "absent-dev":
        packages[node].pop("dev")
    elif case == "unreported-runtime":
        packages["node_modules/other/node_modules/picomatch"] = {"version": "4.0.7"}
    elif case == "other-version":
        packages[node]["version"] = "4.0.6"
    (directory / "package-lock.json").write_text(json.dumps({"packages": packages}))
    monkeypatch.setattr(audit, "_require_tool", lambda name: None)
    monkeypatch.setattr(
        audit,
        "_load_npm_audit_ignores",
        lambda path: {
            identity: {
                "package": "picomatch",
                "lockfile": "frontend/package-lock.json",
                "severity": "high",
                "versions": ["4.0.4", "4.0.7"],
                "dev_only": True,
            }
        },
    )
    report = {
        "auditReportVersion": 2,
        "vulnerabilities": {
            "picomatch": {
                "severity": "high",
                "nodes": [node],
                "via": [{"url": f"https://github.com/advisories/{identity}", "severity": "high"}],
            }
        },
    }
    monkeypatch.setattr(
        audit.subprocess, "run", lambda args, **kwargs: subprocess.CompletedProcess(args, 1, json.dumps(report), "")
    )
    if case == "dev":
        audit.audit_npm(directory, scope="full", ignore_file=npm_tree / "scripts/audit-ignore.toml")
    else:
        with pytest.raises(SystemExit, match="without a reviewed suppression"):
            audit.audit_npm(directory, scope="full", ignore_file=npm_tree / "scripts/audit-ignore.toml")


@pytest.mark.parametrize("flag,versions", [("false", '["4.0.7"]'), ('"true"', '["4.0.7"]'), ("true", None)])
def test_development_only_requires_true_and_exact_versions(audit, tmp_path, flag, versions):
    path = tmp_path / "ignore.toml"
    value = (
        '[[npm-audit.ignore]]\nid="GHSA-fc5q-39xc-vjpf"\nreason="fixture"\nexpires="2099-01-01"\n'
        'package="picomatch"\nlockfile="frontend/package-lock.json"\nseverity="high"\ndev_only=' + flag
    )
    if versions is not None:
        value += "\nversions=" + versions
    path.write_text(value)
    with pytest.raises(SystemExit, match="dev_only suppression"):
        audit._load_npm_audit_ignores(path)
