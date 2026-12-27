"""Manage Sherpa entries in Claude Desktop's local server settings.

The file belongs to the user and to Claude. It can hold preferences, other
servers and their secrets. Every other value is kept, a file that cannot be
understood is never rewritten, and the managed entry carries no credential: it
names a pairing whose secret stays in the operating system's protected storage.

Outside an explicit reset, an existing entry is changed only when it is proven to be Sherpa's: it equals
what this installation writes, or an entry Sherpa recorded when it wrote it. A
familiar name, program or argument proves nothing.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import stat
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

CONFIG_NAME = "claude_desktop_config.json"
# Claude shows this name beside its other connectors. It also prefixes each tool
# name, where spaces are not allowed.
SERVER_NAME = "Spectra-Sherpa-Local-MCP"
MAX_CONFIG_BYTES = 4 * 1024 * 1024

Problem = Literal["not_installed", "unreadable", "invalid", "conflict", "not_writable", "unstable_location", "changed"]

RECORD_NAME = "claude-desktop-entries.json"
MAX_RECORD_BYTES = 1024 * 1024


class ClaudeConfigError(ValueError):
    """Closed reasons only. Never carry file content or a path into a response."""

    def __init__(self, problem: Problem):
        self.problem = problem
        super().__init__(problem)


@dataclass(frozen=True)
class Entry:
    command: str
    args: tuple[str, ...]

    def as_json(self) -> dict[str, Any]:
        return {"command": self.command, "args": list(self.args)}


@dataclass(frozen=True)
class Owner:
    """What proves that an existing entry is Sherpa's."""

    command: str  # how this installation starts its adapter
    args: tuple[str, ...]
    pairings: frozenset[str]  # every Claude pairing issued to this user here, active or not
    record: Path  # entries that Sherpa wrote from this data folder

    def entry(self, pairing_id: str) -> Entry:
        return Entry(self.command, (*self.args, "--pairing-id", pairing_id))

    def pairing_of(self, entry: Any) -> str | None:
        """The pairing of an entry that Sherpa wrote for this user, or None.

        The whole entry must match. A moved application is recognised only by the
        record of what it wrote before, never by how its program looks.
        """
        args = entry.get("args") if isinstance(entry, dict) else None
        pairing = args[-1] if isinstance(args, list) and args else None
        if not isinstance(pairing, str) or pairing not in self.pairings:
            return None
        entry = _without_empty_env(entry)
        if entry == self.entry(pairing).as_json() or entry in _recorded(self.record).get(pairing, []):
            return pairing
        return None


# One shell word, a comment, or an operator. A comment can start only where a word can.
_SHELL = re.compile(
    r"""(?P<comment>\#[^\n]*)|(?P<end>[;&|()<>\n]+)|(?P<space>[^\S\n]+)"""
    r"""|(?P<word>(?:[^\s"'\\;&|()<>]|\\.|"(?:\\.|[^"\\])*"|'[^']*')+)""",
    re.DOTALL,
)
_SHERPA_NAMES = {"sherpa", "spectrasherpa", "spectra-sherpa"}
_SHELL_NAMES = {"sh", "bash", "dash", "zsh", "ksh", "cmd", "powershell", "pwsh"}
_SHELL_FLAGS = {"-c", "-lc", "-command", "/c", "/k"}


def _shell_commands(line: str) -> list[list[str]] | None:
    """The words of each command in a shell string, or None if it cannot be read."""
    commands: list[list[str]] = [[]]
    line, position = line.replace("\\\n", ""), 0
    while position < len(line):
        found = _SHELL.match(line, position)
        if found is None:
            return None
        position = found.end()
        if found.lastgroup == "end":
            commands.append([])
        elif found.lastgroup == "word":
            commands[-1].append("".join(shlex.split(found.group())))
    return commands


def _pairing_argument(words: list[Any]) -> str | None:
    """The value of --pairing-id. The adapter uses the last one when it is repeated."""
    value = None
    for index, word in enumerate(words):
        if word == "--pairing-id":
            value = words[index + 1] if index + 1 < len(words) else None
        elif isinstance(word, str) and word.startswith("--pairing-id="):
            value = word.partition("=")[2]
    return value if isinstance(value, str) else None


def _program(command: str) -> str:
    return command.replace("\\", "/").rsplit("/", 1)[-1].lower().removesuffix(".exe")


def _mcp_args(words: list[str]) -> list[str] | None:
    if words[:1] == ["mcp"]:
        return words[1:]
    if words[:3] == ["-m", "spectra_sherpa", "mcp"]:
        return words[3:]
    return None


def _named_pairing(entry: Any, owner: Owner) -> str | None:
    """Only a direct MCP launch or a recognized shell invocation identifies access.

    Never interpret diagnostic text, arbitrary interpreter options or unused
    positional parameters as the connection to disconnect.
    """
    if not isinstance(entry, dict) or not isinstance(entry.get("command"), str):
        return None
    args = entry.get("args")
    if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
        return None
    program = _program(entry["command"])
    if program not in _SHELL_NAMES:
        # The installed adapter, a relocated Sherpa binary or a Sherpa wrapper.
        # A different program can take the very same words as ordinary data.
        if (
            entry["command"] != owner.command
            and program not in _SHERPA_NAMES
            and not program.endswith("-sherpa-wrapper")
        ):
            return None
        return _pairing_argument(_mcp_args(args) or [])

    if len(args) < 2 or args[0].lower() not in _SHELL_FLAGS:
        return None
    commands = _shell_commands(args[1])
    if not commands:
        return None
    launch = None
    for words in commands:
        if words[:1] == ["exec"]:
            words = words[1:]
        if not words:
            continue
        if _program(words[0]) not in _SHERPA_NAMES:
            # Accept only a simple directory change before the launch or
            # a trailing message. Do not guess which branch of a script runs.
            if launch is None and words[0] == "cd" and len(words) == 2:
                continue
            if launch is not None and words[0] == "echo" and _pairing_argument(words) is None:
                continue
            return None
        if launch is not None:
            return None
        # In sh -c the first argument after the script is $0. Only forward
        # the remaining arguments when the launcher explicitly uses "$@".
        if words[-1] == "$@" and args[1].rstrip().endswith('"$@"'):
            words = words[:-1] + args[3:]
        launch = _mcp_args(words[1:])
        if launch is None:
            return None
    return _pairing_argument(launch or [])


def _without_empty_env(entry: Any) -> Any:
    """An empty environment supplies no overrides. All other fields remain significant."""
    if isinstance(entry, dict) and entry.get("env") == {}:
        return {key: value for key, value in entry.items() if key != "env"}
    return entry


def _recorded(record: Path) -> dict[str, list[Any]]:
    """Entries by pairing. An unreadable record proves nothing, so it is empty."""
    try:
        if record.stat().st_size > MAX_RECORD_BYTES:
            return {}
        saved = json.loads(record.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(saved, dict):
        return {}
    return {key: value for key, value in saved.items() if isinstance(value, list)}


def _save_record(record: Path, entries: dict[str, list[Any]]) -> None:
    """Best effort. Without a record, an entry left by a moved application becomes a conflict."""
    try:
        before = record.read_bytes() if record.exists() else None
        record.parent.mkdir(parents=True, exist_ok=True)
        _replace(record, before, _encode(entries))
    except (ClaudeConfigError, OSError):
        return


def config_files() -> list[Path]:
    """Settings files of each Claude Desktop installation found for this user."""
    if sys.platform == "darwin":
        folders = [Path.home() / "Library/Application Support/Claude"]
    elif sys.platform == "win32":
        folders = []
        local, roaming = os.environ.get("LOCALAPPDATA"), os.environ.get("APPDATA")
        if local:
            # The packaged app reads a redirected copy, not %APPDATA%. Its own
            # Edit Config button has opened the other file.
            folders += sorted(Path(local).glob("Packages/Claude_*/LocalCache/Roaming/Claude"))
        if roaming:
            folders.append(Path(roaming) / "Claude")
    else:
        base = os.environ.get("XDG_CONFIG_HOME")
        folders = [(Path(base) if base and Path(base).is_absolute() else Path.home() / ".config") / "Claude"]
    return [folder / CONFIG_NAME for folder in folders if folder.is_dir()]


def require_stable(command: str) -> None:
    """Refuse a launch path that disappears when a disk image or AppImage unmounts."""
    path = command.replace("\\", "/")
    if path.startswith("/Volumes/") or "/AppTranslocation/" in path or "/.mount_" in path:
        raise ClaudeConfigError("unstable_location")


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        # Rewriting would silently choose one of the repeated settings.
        raise ClaudeConfigError("invalid")
    return result


def _read(path: Path) -> tuple[bytes | None, dict[str, Any]]:
    try:
        if not path.exists():
            return None, {}
        if not path.is_file() or path.stat().st_size > MAX_CONFIG_BYTES:
            raise ClaudeConfigError("unreadable")
        raw = path.read_bytes()
    except OSError:
        raise ClaudeConfigError("unreadable") from None
    if not raw.strip():
        return raw, {}
    try:
        config = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        raise ClaudeConfigError("invalid") from None
    if not isinstance(config, dict) or not isinstance(config.get("mcpServers", {}), dict):
        raise ClaudeConfigError("invalid")
    return raw, config


def _replace(path: Path, before: bytes | None, content: bytes) -> None:
    """Swap the file in one step, only if nobody changed it since it was read."""
    # Keep a user's link to a synced file working by replacing what it points to.
    target = path.resolve()
    temporary = None
    try:
        mode = stat.S_IMODE(target.stat().st_mode) if target.exists() else 0o600
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".sherpa-", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        current = target.read_bytes() if target.exists() else None
        if current != before:
            raise ClaudeConfigError("changed")
        os.replace(temporary, target)
    except OSError:
        raise ClaudeConfigError("not_writable") from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _encode(config: dict[str, Any]) -> bytes:
    try:
        return (json.dumps(config, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    except UnicodeEncodeError:
        # A cut-off emoji is valid JSON only as an escape. Escaping keeps every value exact.
        return (json.dumps(config, indent=2) + "\n").encode("utf-8")


def _existing(config: dict[str, Any]) -> tuple[bool, Any]:
    servers = config.get("mcpServers", {})
    return SERVER_NAME in servers, servers.get(SERVER_NAME)


def recorded_pairings(owner: Owner) -> set[str]:
    """Only pairings this installation wrote and the signed-in user owns."""
    return set(owner.pairings.intersection(_recorded(owner.record)))


def configured_pairings(owner: Owner) -> set[str]:
    """Pairings that Claude's files name right now. Claude can rewrite them, so always read again."""
    found = set()
    for path in config_files():
        pairing = owner.pairing_of(_existing(_read(path)[1])[1])
        if pairing:
            found.add(pairing)
    return found


def check(owner: Owner) -> list[Path]:
    """Prove that every file can be understood and changed before any access is created."""
    files = config_files()
    if not files:
        raise ClaudeConfigError("not_installed")
    for path in files:
        _, config = _read(path)
        present, entry = _existing(config)
        if present and owner.pairing_of(entry) is None:
            raise ClaudeConfigError("conflict")
        if not os.access(path.resolve().parent, os.W_OK):
            raise ClaudeConfigError("not_writable")
    return files


@dataclass(frozen=True, repr=False)
class LegacyClient:
    client_id: str
    project: str
    digest: str
    same_installation: bool


def _legacy_client(owner: Owner, name: str, entry: Any) -> LegacyClient | None:
    """Match the complete local project snippet from before managed pairing."""
    match = re.fullmatch(r"spectra-sherpa-project-([0-9]+)", name)
    if not match or not isinstance(entry, dict) or set(entry) != {"command", "args", "env"}:
        return None
    command, args, env = entry["command"], entry["args"], entry["env"]
    if not isinstance(command, str) or not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        return None
    if not isinstance(env, dict) or set(env) != {"SPECTRA_INSPECTION_CREDENTIAL"}:
        return None
    if not isinstance(env["SPECTRA_INSPECTION_CREDENTIAL"], str):
        return None
    local = command == owner.command and tuple(args[:-6]) == owner.args
    if not local and args[:1] == ["mcp"] and _program(command) not in _SHERPA_NAMES:
        return None
    flags = _mcp_args(args)
    if not flags or len(flags) != 6 or flags[::2] != ["--workbench-url", "--project-id", "--client-id"]:
        return None
    if flags[3] != match[1] or not re.fullmatch(r"http://(?:127[.]0[.]0[.]1|localhost|\[::1\]):[0-9]{1,5}/?", flags[1]):
        return None
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,36}", flags[5]):
        return None
    try:
        digest = hashlib.sha256(env["SPECTRA_INSPECTION_CREDENTIAL"].encode()).hexdigest()
    except UnicodeEncodeError:
        return None
    return LegacyClient(flags[5], flags[3], digest, local)


def legacy_clients(owner: Owner) -> frozenset[LegacyClient]:
    """Only send the identities present in Claude's local files to the grant lookup."""
    return frozenset(
        client
        for path in config_files()
        for name, entry in _read(path)[1].get("mcpServers", {}).items()
        if (client := _legacy_client(owner, name, entry)) is not None
    )


@dataclass(frozen=True, repr=False)
class ResetPlan:
    revision: str | None
    conflict: bool
    legacy: frozenset[LegacyClient]
    pairings: frozenset[str]
    changes: list[tuple[Path, bytes, bytes]]

    def restore(self) -> None:
        _restore(self.changes)

    def apply(self) -> None:
        written = []
        try:
            for path, before, after in self.changes:
                _replace(path, before, after)
                written.append((path, before, after))
        except ClaudeConfigError:
            _restore(written)
            raise


def reset_plan(owner: Owner, stale: frozenset[LegacyClient] = frozenset()) -> ResetPlan:
    """Plan conflicting managed entries and obsolete local project snippets together."""
    changes = []
    snapshot = []
    pairings = set()
    healthy = set()
    seen = set()
    conflict = False
    legacy = set()
    for path in config_files():
        # Two installations can link to one file. Plan each file once.
        target = path.resolve()
        if target in seen:
            continue
        seen.add(target)
        before, config = _read(path)
        if before is None:
            continue
        servers = config.get("mcpServers", {})
        remove = {}
        if stale:
            for name, entry in servers.items():
                client = _legacy_client(owner, name, entry)
                if client is not None and client in stale:
                    legacy.add(client)
                    remove[name] = entry
        present, entry = _existing(config)
        if present:
            working = owner.pairing_of(entry)
            if working is not None:
                healthy.add(working)
            else:
                conflict = True
                remove[SERVER_NAME] = entry
                named = _named_pairing(entry, owner)
                if named in owner.pairings:
                    pairings.add(named)
        if remove:
            snapshot.append((str(target), remove))
            for name in remove:
                del servers[name]
            changes.append((path, before, _encode(config)))
    # Another installation may use the same pairing through a matching entry. It keeps working.
    pairings -= healthy
    # Bind the button to the displayed conflict and the local access being revoked.
    revision = hashlib.sha256(json.dumps([snapshot, sorted(pairings)], sort_keys=True).encode()).hexdigest()
    return ResetPlan(revision if changes else None, conflict, frozenset(legacy), frozenset(pairings), changes)


def _restore(written: Sequence[tuple[Path, bytes | None, bytes]]) -> None:
    for path, before, after in reversed(written):
        try:
            if before is None:
                if path.read_bytes() == after:
                    path.unlink()
            else:
                _replace(path, after, before)
        except (ClaudeConfigError, OSError):
            # Never overwrite a concurrent edit during rollback.
            continue


def configure(pairing_id: str, owner: Owner) -> None:
    """Write the entry to every installation, or restore the files already written."""
    entry = owner.entry(pairing_id)
    require_stable(entry.command)
    files = check(owner)
    # Record first. A stop between the two writes must not orphan Sherpa's own entry.
    entries = _recorded(owner.record)
    if entry.as_json() not in entries.setdefault(pairing_id, []):
        entries[pairing_id].append(entry.as_json())
        _save_record(owner.record, entries)
    written: list[tuple[Path, bytes | None, bytes]] = []
    try:
        for path in files:
            before, config = _read(path)
            servers = config.setdefault("mcpServers", {})
            if _without_empty_env(servers.get(SERVER_NAME)) == entry.as_json():
                continue
            # The file may have changed since the check. Judge the bytes that are replaced.
            present, existing = _existing(config)
            if present and owner.pairing_of(existing) is None:
                raise ClaudeConfigError("conflict")
            servers[SERVER_NAME] = entry.as_json()
            after = _encode(config)
            _replace(path, before, after)
            written.append((path, before, after))
    except ClaudeConfigError:
        _restore(written)
        raise


def remove(pairing_id: str, owner: Owner) -> bool:
    """Remove only Sherpa's own entry for this pairing. Return whether none remains."""
    clean = True
    for path in config_files():
        try:
            before, config = _read(path)
            _, entry = _existing(config)
            if owner.pairing_of(entry) != pairing_id:
                # Someone changed it. The pairing no longer works, so leave the entry to them.
                clean = clean and pairing_id not in json.dumps(entry)
                continue
            del config["mcpServers"][SERVER_NAME]
            _replace(path, before, _encode(config))
        except ClaudeConfigError:
            clean = False
    entries = _recorded(owner.record)
    if clean and entries.pop(pairing_id, None) is not None:
        _save_record(owner.record, entries)
    return clean
