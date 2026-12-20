"""Claude's settings file belongs to the user. Sherpa may change one entry in it and nothing else."""

from __future__ import annotations

import json
import os
import stat
import sys

import pytest

from spectra_sherpa.mcp import claude_desktop as claude

PAIR, OTHER = "6f1d7e1a-0000-4000-8000-000000000001", "6f1d7e1a-0000-4000-8000-000000000002"
USER = {
    "preferences": {"theme": "dark", "größe": 1.5, "nested": {"keep": [1, None, True]}},
    "mcpServers": {"lab-files": {"command": "npx", "env": {"TOKEN": "private"}}},
    "z-last": "order",
}


APP = "/Applications/SpectraSherpa.app/Contents/SpectraSherpa"
OWNER = claude.Owner(APP, frozenset({PAIR, OTHER}))


def entry(pairing=PAIR, command=APP):
    return claude.Entry(command, ("mcp", "--pairing-id", pairing))


@pytest.fixture
def config(tmp_path, monkeypatch):
    folder = tmp_path / "Claude"
    folder.mkdir()
    path = folder / claude.CONFIG_NAME
    monkeypatch.setattr(claude, "config_files", lambda: [path] if folder.is_dir() else [])
    return path


def test_entry_is_added_without_touching_anything_else(config):
    config.write_text(json.dumps(USER, ensure_ascii=False), encoding="utf-8")
    os.chmod(config, 0o640)
    claude.configure(entry(), OWNER)
    saved = json.loads(config.read_text(encoding="utf-8"))
    assert saved["mcpServers"].pop(claude.SERVER_NAME) == entry().as_json()
    assert saved == USER and list(saved) == list(USER)
    assert "größe" in config.read_text(encoding="utf-8")
    if sys.platform != "win32":
        assert stat.S_IMODE(config.stat().st_mode) == 0o640
    assert [p.name for p in config.parent.iterdir()] == [claude.CONFIG_NAME]


def test_repeating_setup_keeps_one_entry_and_does_not_rewrite(config):
    claude.configure(entry(), OWNER)
    first = config.stat().st_mtime_ns, config.read_bytes()
    claude.configure(entry(), OWNER)
    assert (config.stat().st_mtime_ns, config.read_bytes()) == first
    claude.configure(entry(OTHER), OWNER)
    assert list(json.loads(config.read_bytes())["mcpServers"]) == [claude.SERVER_NAME]
    assert claude.configured_pairings(OWNER) == {OTHER}


def test_new_or_empty_file_is_private(config):
    claude.configure(entry(), OWNER)
    if sys.platform != "win32":
        assert stat.S_IMODE(config.stat().st_mode) == 0o600
    config.write_bytes(b" \n")
    claude.configure(entry(), OWNER)
    assert claude.configured_pairings(OWNER) == {PAIR}


@pytest.mark.parametrize(
    "content",
    [
        b'{"mcpServers": {},}',
        b'{"preferences": 1, "preferences": 2}',
        b'{"mcpServers": []}',
        b"[]",
        b"\xff\xfe\x00",
        b'// comment\n{"mcpServers": {}}',
    ],
)
def test_a_file_that_is_not_understood_is_never_changed(config, content):
    config.write_bytes(content)
    with pytest.raises(claude.ClaudeConfigError, match="invalid"):
        claude.configure(entry(), OWNER)
    assert config.read_bytes() == content


def test_a_change_made_during_setup_is_not_overwritten(config, monkeypatch):
    config.write_text(json.dumps(USER), encoding="utf-8")
    real = os.fsync

    def claude_saves(handle):
        real(handle)
        config.write_text('{"preferences": "new"}', encoding="utf-8")

    monkeypatch.setattr(claude.os, "fsync", claude_saves)
    with pytest.raises(claude.ClaudeConfigError, match="changed"):
        claude.configure(entry(), OWNER)
    assert config.read_text(encoding="utf-8") == '{"preferences": "new"}'
    assert [p.name for p in config.parent.iterdir()] == [claude.CONFIG_NAME]


def test_removal_takes_only_the_matching_entry(config):
    config.write_text(json.dumps(USER), encoding="utf-8")
    claude.configure(entry(), OWNER)
    assert claude.remove(OTHER, APP) and claude.configured_pairings(OWNER) == {PAIR}
    assert claude.remove(PAIR, APP)
    assert json.loads(config.read_bytes()) == USER


def test_a_second_installation_that_fails_restores_the_first(tmp_path, monkeypatch):
    paths = []
    for name in ("store", "classic"):
        (tmp_path / name).mkdir()
        paths.append(tmp_path / name / claude.CONFIG_NAME)
        paths[-1].write_text(json.dumps(USER), encoding="utf-8")
    before = [p.read_bytes() for p in paths]
    monkeypatch.setattr(claude, "config_files", lambda: paths)
    real = claude._replace

    def fail_second(path, old, new):
        if path == paths[1]:
            raise claude.ClaudeConfigError("not_writable")
        real(path, old, new)

    monkeypatch.setattr(claude, "_replace", fail_second)
    with pytest.raises(claude.ClaudeConfigError, match="not_writable"):
        claude.configure(entry(), OWNER)
    assert [p.read_bytes() for p in paths] == before


@pytest.mark.parametrize(
    "command",
    [
        "/Volumes/Sherpa/Sherpa.app/Contents/backend",
        "/private/var/folders/x/AppTranslocation/y/Sherpa.app/backend",
        "/tmp/.mount_SherpaAb12/backend",
    ],
)
def test_a_launch_path_that_will_disappear_is_refused(config, command):
    with pytest.raises(claude.ClaudeConfigError, match="unstable_location"):
        claude.configure(entry(command=command), OWNER)
    assert not config.exists()


def test_missing_claude_is_reported(config):
    config.parent.rmdir()
    with pytest.raises(claude.ClaudeConfigError, match="not_installed"):
        claude.configure(entry(), OWNER)


def test_windows_uses_the_packaged_app_folder_and_the_classic_one(tmp_path, monkeypatch):
    packaged = tmp_path / "Local/Packages/Claude_pzs8sxrjxfjjc/LocalCache/Roaming/Claude"
    classic = tmp_path / "Roaming/Claude"
    packaged.mkdir(parents=True), classic.mkdir(parents=True)
    monkeypatch.setattr(claude.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    assert claude.config_files() == [packaged / claude.CONFIG_NAME, classic / claude.CONFIG_NAME]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX links")
def test_a_linked_settings_file_stays_linked(config, tmp_path):
    synced = tmp_path / "synced.json"
    synced.write_text(json.dumps(USER), encoding="utf-8")
    config.symlink_to(synced)
    claude.configure(entry(), OWNER)
    assert config.is_symlink() and claude.SERVER_NAME in json.loads(synced.read_bytes())["mcpServers"]


def test_the_suite_cannot_reach_installed_settings(_installed_claude_settings):
    assert not set(claude.config_files()) & _installed_claude_settings


STRANGE = "0a0a0a0a-0000-4000-8000-00000000000f"


@pytest.mark.parametrize(
    "existing",
    [
        # The case found in review: another program that happens to take the same argument.
        {"command": "/usr/local/bin/lab-bridge", "args": ["--pairing-id", "lab-7"]},
        {"command": "/usr/local/bin/lab-bridge", "args": ["mcp", "--pairing-id", STRANGE]},
        # Right program, but the pairing belongs to another Sherpa profile or user.
        {"command": APP, "args": ["mcp", "--pairing-id", STRANGE]},
        # This pairing, wrapped or extended by someone.
        {"command": "/usr/local/bin/lab-wrapper", "args": ["mcp", "--pairing-id", PAIR]},
        {"command": APP, "args": ["mcp", "--pairing-id", PAIR], "env": {"HTTPS_PROXY": "http://lab"}},
        {"command": APP, "args": ["mcp", "--pairing-id", PAIR], "disabled": True},
        {"command": APP, "args": ["mcp", "--verbose", "--pairing-id", PAIR]},
        {"command": APP, "args": ["mcp", "--pairing-id", PAIR, "--pairing-id", OTHER]},
        # The older manual connection.
        {"command": APP, "args": ["mcp", "--project-id", "1", "--client-id", "x"], "env": {"TOKEN": "private"}},
        {"command": "someone-else"},
        {"command": ["list"], "args": ["mcp", "--pairing-id", PAIR]},
        {"command": APP, "args": [["mcp"], "--pairing-id", PAIR]},
        {"command": APP, "args": ["mcp", "--pairing-id", [PAIR]]},
        "text",
        None,
    ],
)
def test_an_entry_that_is_not_proven_to_be_sherpas_is_never_changed(config, existing):
    content = json.dumps({**USER, "mcpServers": {claude.SERVER_NAME: existing, **USER["mcpServers"]}}).encode()
    config.write_bytes(content)
    for action in (lambda: claude.check(OWNER), lambda: claude.configure(entry(), OWNER)):
        with pytest.raises(claude.ClaudeConfigError, match="conflict"):
            action()
    assert claude.configured_pairings(OWNER) == set()
    # Disconnecting leaves it too, and says so when the entry still names the pairing.
    assert claude.remove(PAIR, APP) is (PAIR not in json.dumps(existing))
    assert config.read_bytes() == content


def test_an_entry_added_after_the_check_is_not_replaced(config, monkeypatch):
    config.write_text(json.dumps(USER), encoding="utf-8")
    theirs = {"mcpServers": {claude.SERVER_NAME: {"command": "lab-bridge", "args": ["--pairing-id", "lab-7"]}}}
    real = claude.check

    def then_user_saves(owner):
        files = real(owner)
        config.write_text(json.dumps(theirs), encoding="utf-8")
        return files

    monkeypatch.setattr(claude, "check", then_user_saves)
    with pytest.raises(claude.ClaudeConfigError, match="conflict"):
        claude.configure(entry(), OWNER)
    assert json.loads(config.read_bytes()) == theirs


@pytest.mark.parametrize(
    "before",
    [
        entry(OTHER),
        entry(command="/Applications/Old/SpectraSherpa.app/Contents/SpectraSherpa"),
        entry(command="C:\\Program Files\\SpectraSherpa\\SpectraSherpa.exe"),
        entry(command="/home/me/Apps/SpectraSherpa-0.7.9-x86_64.AppImage"),
        claude.Entry("/home/me/venv/bin/python3.11", ("-m", "spectra_sherpa", "mcp", "--pairing-id", PAIR)),
    ],
)
def test_sherpas_own_entry_is_repaired_after_a_move_or_a_new_pairing(config, before):
    config.write_text(json.dumps({"mcpServers": {claude.SERVER_NAME: before.as_json()}}), encoding="utf-8")
    claude.configure(entry(), OWNER)
    assert json.loads(config.read_bytes())["mcpServers"] == {claude.SERVER_NAME: entry().as_json()}


def test_a_renamed_program_still_recognises_its_own_entry(config):
    """An AppImage can have any file name. The command that this installation writes is always known."""
    renamed = claude.Owner("/home/me/lab.AppImage", frozenset({PAIR}))
    claude.configure(entry(command=renamed.command), renamed)
    assert claude.configured_pairings(renamed) == {PAIR}
    assert (
        claude.remove(PAIR, renamed.command) and claude.SERVER_NAME not in json.loads(config.read_bytes())["mcpServers"]
    )
