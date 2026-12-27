"""Claude's settings file belongs to the user. Preserve unrelated entries and preferences."""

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


MODULE = ("-m", "spectra_sherpa", "mcp")
APP = "/Applications/SpectraSherpa.app/Contents/SpectraSherpa"


def owner(config, command=APP, args=("mcp",)):
    """An installation whose record lies outside Claude's folder."""
    return claude.Owner(command, args, frozenset({PAIR, OTHER}), config.parent.parent / claude.RECORD_NAME)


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
    claude.configure(PAIR, owner(config))
    saved = json.loads(config.read_text(encoding="utf-8"))
    assert saved["mcpServers"].pop(claude.SERVER_NAME) == entry().as_json()
    assert saved == USER and list(saved) == list(USER)
    assert "größe" in config.read_text(encoding="utf-8")
    if sys.platform != "win32":
        assert stat.S_IMODE(config.stat().st_mode) == 0o640
    assert [p.name for p in config.parent.iterdir()] == [claude.CONFIG_NAME]


def test_repeating_setup_keeps_one_entry_and_does_not_rewrite(config):
    claude.configure(PAIR, owner(config))
    first = config.stat().st_mtime_ns, config.read_bytes()
    claude.configure(PAIR, owner(config))
    assert (config.stat().st_mtime_ns, config.read_bytes()) == first
    claude.configure(OTHER, owner(config))
    assert list(json.loads(config.read_bytes())["mcpServers"]) == [claude.SERVER_NAME]
    assert claude.configured_pairings(owner(config)) == {OTHER}


def test_new_or_empty_file_is_private(config):
    claude.configure(PAIR, owner(config))
    if sys.platform != "win32":
        assert stat.S_IMODE(config.stat().st_mode) == 0o600
    config.write_bytes(b" \n")
    claude.configure(PAIR, owner(config))
    assert claude.configured_pairings(owner(config)) == {PAIR}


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
        claude.configure(PAIR, owner(config))
    assert config.read_bytes() == content


def test_a_change_made_during_setup_is_not_overwritten(config, monkeypatch):
    claude.configure(PAIR, owner(config))  # leaves a record, so only the settings file is written below
    config.write_text(json.dumps(USER), encoding="utf-8")
    real = os.fsync

    def claude_saves(handle):
        real(handle)
        config.write_text('{"preferences": "new"}', encoding="utf-8")

    monkeypatch.setattr(claude.os, "fsync", claude_saves)
    with pytest.raises(claude.ClaudeConfigError, match="changed"):
        claude.configure(PAIR, owner(config))
    assert config.read_text(encoding="utf-8") == '{"preferences": "new"}'
    assert [p.name for p in config.parent.iterdir()] == [claude.CONFIG_NAME]


def test_removal_takes_only_the_matching_entry(config):
    config.write_text(json.dumps(USER), encoding="utf-8")
    claude.configure(PAIR, owner(config))
    assert claude.remove(OTHER, owner(config)) and claude.configured_pairings(owner(config)) == {PAIR}
    assert claude.remove(PAIR, owner(config))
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
        claude.configure(PAIR, owner(paths[0]))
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
        claude.configure(PAIR, owner(config, command))
    assert not config.exists()


def test_missing_claude_is_reported(config):
    config.parent.rmdir()
    with pytest.raises(claude.ClaudeConfigError, match="not_installed"):
        claude.configure(PAIR, owner(config))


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
    claude.configure(PAIR, owner(config))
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
        {"command": "/lab/lab-wrapper", "args": ["mcp", "--pairing-id", PAIR]},
        # A wrapper may well carry Sherpa's or Python's name.
        {"command": "/lab/sherpa-wrapper", "args": ["mcp", "--pairing-id", PAIR]},
        {"command": "/lab/SpectraSherpa", "args": ["mcp", "--pairing-id", PAIR]},
        {"command": "/lab/python-wrapper", "args": ["-m", "spectra_sherpa", "mcp", "--pairing-id", PAIR]},
        {"command": "/lab/python3.11", "args": ["-m", "spectra_sherpa", "mcp", "--pairing-id", PAIR]},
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
    for action in (lambda: claude.check(owner(config)), lambda: claude.configure(PAIR, owner(config))):
        with pytest.raises(claude.ClaudeConfigError, match="conflict"):
            action()
    assert claude.configured_pairings(owner(config)) == set()
    # Disconnecting leaves it too, and says so when the entry still names the pairing.
    assert claude.remove(PAIR, owner(config)) is (PAIR not in json.dumps(existing))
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
        claude.configure(PAIR, owner(config))
    assert json.loads(config.read_bytes()) == theirs


@pytest.mark.parametrize("launcher", [("/lab/sherpa-wrapper", ("mcp",)), ("/lab/python-sherpa", MODULE)])
def test_a_wrapper_around_a_recorded_entry_stays_the_users(config, launcher):
    """The pairing is known and Sherpa wrote the entry once. The user then wrapped its launcher."""
    command, args = launcher
    ours = owner(config, "/home/me/venv/bin/python", args) if args == MODULE else owner(config)
    claude.configure(PAIR, ours)
    wrapped = {"command": command, "args": [*args, "--pairing-id", PAIR]}
    content = json.dumps({"mcpServers": {claude.SERVER_NAME: wrapped}}).encode()
    config.write_bytes(content)
    for pairing in (PAIR, OTHER):
        with pytest.raises(claude.ClaudeConfigError, match="conflict"):
            claude.configure(pairing, ours)
    assert claude.remove(PAIR, ours) is False
    assert config.read_bytes() == content


def test_a_recorded_entry_is_repaired_after_the_application_moves(config):
    """The record proves what Sherpa wrote. Without it the same entry is a conflict."""
    old, new = owner(config, "/old/SpectraSherpa-0.7.9.AppImage"), owner(config, "/new/SpectraSherpa-0.8.0.AppImage")
    claude.configure(PAIR, old)
    written = config.read_bytes()
    record = new.record.read_bytes()
    assert b"credential" not in record and b"token" not in record

    for damage in (None, b"", b"{broken", b"[]", b'{"%s": "text"}' % PAIR.encode()):
        new.record.unlink(missing_ok=True) if damage is None else new.record.write_bytes(damage)
        with pytest.raises(claude.ClaudeConfigError, match="conflict"):
            claude.configure(PAIR, new)
        assert claude.remove(PAIR, new) is False and config.read_bytes() == written

    new.record.write_bytes(record)
    claude.configure(PAIR, new)
    assert json.loads(config.read_bytes())["mcpServers"] == {claude.SERVER_NAME: new.entry(PAIR).as_json()}
    # The second path is recorded too, and disconnecting forgets both.
    assert claude.remove(PAIR, owner(config, "/third/app"))
    assert json.loads(new.record.read_bytes()) == {}


def test_a_record_for_one_pairing_proves_nothing_about_another(config):
    old = owner(config, "/old/SpectraSherpa")
    claude.configure(PAIR, old)
    other = old.entry(OTHER).as_json()
    config.write_text(json.dumps({"mcpServers": {claude.SERVER_NAME: other}}), encoding="utf-8")
    with pytest.raises(claude.ClaudeConfigError, match="conflict"):
        claude.configure(PAIR, owner(config))


def test_setup_works_when_the_record_cannot_be_written(config, tmp_path):
    (tmp_path / "file").write_text("not a folder", encoding="utf-8")
    blocked = claude.Owner(APP, ("mcp",), frozenset({PAIR}), tmp_path / "file" / claude.RECORD_NAME)
    claude.configure(PAIR, blocked)
    assert claude.configured_pairings(blocked) == {PAIR}
    assert claude.remove(PAIR, blocked)


def test_empty_env_is_equivalent_including_after_a_move(config):
    original = owner(config)
    claude.configure(PAIR, original)
    settings = json.loads(config.read_bytes())
    settings["mcpServers"][claude.SERVER_NAME]["env"] = {}
    before = json.dumps(settings).encode()
    config.write_bytes(before)
    claude.configure(PAIR, original)
    assert config.read_bytes() == before
    moved = owner(config, "/new/location/sherpa")
    assert claude.configured_pairings(moved) == {PAIR}
    assert claude.remove(PAIR, moved)
    assert claude.SERVER_NAME not in json.loads(config.read_bytes())["mcpServers"]


@pytest.mark.parametrize("env", [None, False, "", [], {"EXTRA": "1"}])
def test_only_empty_environment_object_is_ignored(config, env):
    existing = {**entry().as_json(), "env": env}
    assert owner(config).pairing_of(existing) is None


@pytest.mark.parametrize(
    "launcher",
    [
        {"command": "/lab/python-sherpa-wrapper", "args": ["mcp", "--pairing-id", PAIR]},
        {"command": APP, "args": ["mcp", "--pairing-id", PAIR, "--verbose"]},
        {"command": "sh", "args": ["-c", f"sherpa mcp --pairing-id={PAIR}"]},
    ],
)
def test_reset_names_the_pairing_behind_a_changed_launcher(config, launcher):
    config.write_text(json.dumps({"mcpServers": {claude.SERVER_NAME: launcher}}), encoding="utf-8")
    assert claude.reset_plan(owner(config)).pairings == {PAIR}


@pytest.mark.parametrize(
    "existing",
    [
        {"command": APP, "args": ["mcp", "--pairing-id", PAIR], "env": {"NOTE": OTHER}},
        {"command": APP, "args": ["mcp", "--pairing-id", PAIR, "--label", OTHER]},
        {"command": APP, "args": ["mcp", "--pairing-id", PAIR], "env": {"X": f"--pairing-id {OTHER}"}},
        {"command": APP, "args": ["mcp", "--pairing-id", OTHER, "--pairing-id", PAIR]},
    ],
)
def test_reset_revokes_only_the_pairing_the_entry_starts(config, existing):
    config.write_text(json.dumps({"mcpServers": {claude.SERVER_NAME: existing}}), encoding="utf-8")
    assert claude.reset_plan(owner(config)).pairings == {PAIR}


def _shell(line, *rest, flag="-c"):
    return {"command": "sh", "args": [flag, line, *rest]}


@pytest.mark.parametrize(
    "existing, expected",
    [
        # Found in review: an ID in a comment, and quoted arguments.
        (_shell(f"sherpa mcp --pairing-id {PAIR} # was --pairing-id {OTHER}"), PAIR),
        (_shell(f"# --pairing-id {OTHER}\nsherpa mcp --pairing-id {PAIR}"), PAIR),
        (_shell(f"# sherpa mcp --pairing-id {OTHER}"), None),
        (_shell(f'sherpa mcp "--pairing-id" "{PAIR}"'), PAIR),
        (_shell(f"sherpa mcp '--pairing-id={PAIR}'"), PAIR),
        (_shell(f'sherpa mcp --pairing-id="{PAIR}"'), PAIR),
        # A number sign inside a word or quotes is not a comment.
        (_shell(f"/lab/a#1/sherpa mcp --pairing-id {PAIR}"), PAIR),
        (_shell(f'"/lab/#1/sherpa" mcp --pairing-id {PAIR}'), PAIR),
        (_shell(f"cd /lab && exec sherpa mcp \\\n  --pairing-id {PAIR}; echo done"), PAIR),
        (_shell(f"sherpa mcp --pairing-id {PAIR}", flag="-lc"), PAIR),
        (_shell(f"sherpa mcp --pairing-id {PAIR}", flag="/C"), PAIR),
        (_shell('exec sherpa "$@"', "sh", "mcp", "--pairing-id", PAIR), PAIR),
        # Output, unused positional parameters and opaque scripts do not prove ownership.
        (_shell(f"echo --pairing-id {OTHER}"), None),
        (_shell("exit 0", "sh", "--pairing-id", OTHER), None),
        (_shell(f'echo --pairing-id {OTHER} >&2; exec sherpa mcp "$@"', "sh", "--pairing-id", PAIR), None),
        (_shell(f"exit 0; sherpa mcp --pairing-id {OTHER}"), None),
        ({"command": "sherpa-log", "args": ["mcp", "--pairing-id", OTHER]}, None),
        ({"command": "echo", "args": ["mcp", "--pairing-id", OTHER]}, None),
        ({"command": "wrapper", "args": ["-c", f"note --pairing-id {OTHER}", "mcp", "--pairing-id", PAIR]}, None),
        # Text in an argument that no shell runs.
        ({"command": APP, "args": ["mcp", "--note", f"see --pairing-id {OTHER}"]}, None),
        ({"command": APP, "args": ["mcp", "--note", f"x --pairing-id {OTHER}", "--pairing-id", PAIR]}, PAIR),
        # Unclear, so nothing is revoked.
        (_shell(f"echo --pairing-id {OTHER}; sherpa mcp --pairing-id {PAIR}"), None),
        (_shell(f"sherpa mcp --pairing-id {PAIR} 'unclosed"), None),
        (_shell('sherpa mcp --pairing-id "$PAIRING"'), None),
        ({"command": APP, "args": ["mcp", "--pairing-id"]}, None),
        ({"command": APP, "args": ["mcp", "--pairing-id", [PAIR]]}, None),
        ({"command": APP, "args": [None, 1, "-c"]}, None),
    ],
)
def test_reset_reads_the_launcher_as_the_system_would(config, existing, expected):
    config.write_text(json.dumps({"mcpServers": {claude.SERVER_NAME: existing}}), encoding="utf-8")
    assert claude.reset_plan(owner(config)).pairings == ({expected} if expected else set())


@pytest.mark.parametrize("theirs, revoked", [(PAIR, set()), (OTHER, {OTHER}), (STRANGE, set())])
@pytest.mark.parametrize("healthy_first", [True, False])
def test_reset_leaves_a_working_installation_alone(config, monkeypatch, theirs, revoked, healthy_first):
    other = config.with_name("other.json")
    claude.configure(PAIR, owner(config))
    before = config.read_bytes()
    edited = {"command": APP, "args": ["mcp", "--pairing-id", theirs], "env": {"A": "1"}}
    other.write_text(json.dumps({"mcpServers": {claude.SERVER_NAME: edited}}), encoding="utf-8")
    files = [config, other] if healthy_first else [other, config]
    monkeypatch.setattr(claude, "config_files", lambda: files)
    plan = claude.reset_plan(owner(config))
    plan.apply()
    assert plan.pairings == revoked and config.read_bytes() == before
    assert json.loads(other.read_bytes()) == {"mcpServers": {}}
    assert claude.configured_pairings(owner(config)) == {PAIR}


def test_reset_does_not_claim_a_pairing_issued_elsewhere(config):
    theirs = {"command": APP, "args": ["mcp", "--pairing-id", STRANGE]}
    config.write_text(json.dumps({"mcpServers": {claude.SERVER_NAME: theirs}}), encoding="utf-8")
    assert claude.reset_plan(owner(config)).pairings == frozenset()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX links")
def test_reset_changes_a_file_shared_by_two_installations_once(config, monkeypatch):
    other = config.with_name("other.json")
    config.write_text(json.dumps({**USER, "mcpServers": {claude.SERVER_NAME: {"command": "custom"}}}), encoding="utf-8")
    other.symlink_to(config)
    monkeypatch.setattr(claude, "config_files", lambda: [config, other])
    claude.reset_plan(owner(config)).apply()
    assert other.is_symlink()
    assert json.loads(config.read_bytes()) == {**USER, "mcpServers": {}}


def test_reset_keeps_text_that_utf8_cannot_hold(config):
    user = {"preferences": {"note": "cut \ud83d", "größe": 1}}
    conflict = {**user, "mcpServers": {claude.SERVER_NAME: {"command": "custom"}}}
    config.write_text(json.dumps(conflict), encoding="utf-8")
    claude.reset_plan(owner(config)).apply()
    assert json.loads(config.read_bytes()) == {**user, "mcpServers": {}}


def test_reset_rolls_back_first_install_if_second_changed(config, monkeypatch):
    other = config.with_name("other.json")
    before = json.dumps({"mcpServers": {claude.SERVER_NAME: {"command": "custom"}}}).encode()
    for path in [config, other]:
        path.write_bytes(before)
    monkeypatch.setattr(claude, "config_files", lambda: [config, other])
    plan = claude.reset_plan(owner(config))
    other.write_bytes(b"{}")
    with pytest.raises(claude.ClaudeConfigError, match="changed"):
        plan.apply()
    assert config.read_bytes() == before and other.read_bytes() == b"{}"


def test_cleanup_matches_local_project_snippets_only_and_rolls_back_both_files(config, monkeypatch):
    other = config.with_name("other.json")
    monkeypatch.setattr(claude, "config_files", lambda: [config, other])
    old = {
        "command": APP,
        "args": ["mcp", "--workbench-url", "http://127.0.0.1:8000", "--project-id", "2", "--client-id", "gone"],
        "env": {"SPECTRA_INSPECTION_CREDENTIAL": "fixture"},
    }
    keep = {
        **USER["mcpServers"],
        "custom": old,
        "spectra-sherpa-project-3": old,
        "spectra-sherpa-project-4": {"command": "npx"},
        claude.SERVER_NAME: owner(config).entry(PAIR).as_json(),
    }
    before = json.dumps({**USER, "mcpServers": {**keep, "spectra-sherpa-project-2": old}})
    for path in [config, other]:
        path.write_text(before)
    plan = claude.reset_plan(owner(config), claude.legacy_clients(owner(config)))
    assert plan.revision and not plan.conflict and not plan.pairings
    other.write_text("{}")
    with pytest.raises(claude.ClaudeConfigError, match="changed"):
        plan.apply()
    assert config.read_text() == before
    assert other.read_text() == "{}"
    claude.reset_plan(owner(config), claude.legacy_clients(owner(config))).apply()
    assert json.loads(config.read_bytes()) == {**USER, "mcpServers": keep}
