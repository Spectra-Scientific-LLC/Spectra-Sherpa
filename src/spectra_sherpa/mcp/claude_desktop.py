"""Add or remove Sherpa's one entry in Claude Desktop's local server settings.

The file belongs to the user and to Claude. It can hold preferences, other
servers and their secrets. Every other value is kept, a file that cannot be
understood is never rewritten, and the entry itself carries no credential: it
names a pairing whose secret stays in the operating system's protected storage.

An existing entry is changed only when it is proven to be Sherpa's. Sharing the
name or an argument proves nothing.
"""

from __future__ import annotations

import json
import os
import re
import stat
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

CONFIG_NAME = "claude_desktop_config.json"
SERVER_NAME = "spectra-sherpa"
MAX_CONFIG_BYTES = 4 * 1024 * 1024

Problem = Literal["not_installed", "unreadable", "invalid", "conflict", "not_writable", "unstable_location", "changed"]

# Every form Sherpa has written, without the pairing that follows it.
LAUNCH_ARGS = (("mcp",), ("-m", "spectra_sherpa", "mcp"))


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
    pairings: frozenset[str]  # every Claude pairing issued to this user here, active or not

    def pairing_of(self, entry: Any) -> str | None:
        """The pairing of an entry that Sherpa wrote for this user, or None.

        The entry must hold exactly what Sherpa writes and name a pairing that
        this Workbench issued. An added setting, another program or a pairing
        from another Workbench means someone else depends on it.
        """
        if not isinstance(entry, dict) or set(entry) != {"command", "args"}:
            return None
        command, args = entry["command"], entry["args"]
        if not isinstance(command, str) or not isinstance(args, list) or len(args) < 3:
            return None
        launch, (flag, pairing) = tuple(args[:-2]), args[-2:]
        if launch not in LAUNCH_ARGS or flag != "--pairing-id":
            return None
        if not isinstance(pairing, str) or pairing not in self.pairings:
            return None
        if command != self.command:
            # Sherpa may have been moved or updated since. Its program keeps its name.
            program = re.split(r"[\\/]", command)[-1].lower()
            expected = "sherpa" in program if launch == ("mcp",) else program.startswith("python")
            if not expected:
                return None
        return pairing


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
    return (json.dumps(config, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _existing(config: dict[str, Any]) -> tuple[bool, Any]:
    servers = config.get("mcpServers", {})
    return SERVER_NAME in servers, servers.get(SERVER_NAME)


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


def configure(entry: Entry, owner: Owner) -> None:
    """Write the entry to every installation, or restore the files already written."""
    require_stable(entry.command)
    written: list[tuple[Path, bytes | None, bytes]] = []
    try:
        for path in check(owner):
            before, config = _read(path)
            servers = config.setdefault("mcpServers", {})
            if servers.get(SERVER_NAME) == entry.as_json():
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
        for path, before, after in reversed(written):
            try:
                if before is None:
                    if path.read_bytes() == after:
                        path.unlink()
                else:
                    _replace(path, after, before)
            except (ClaudeConfigError, OSError):
                # The entry is harmless: the caller revokes the pairing it names.
                continue
        raise


def remove(pairing_id: str, command: str) -> bool:
    """Remove only Sherpa's own entry for this pairing. Return whether none remains."""
    owner = Owner(command, frozenset({pairing_id}))
    clean = True
    for path in config_files():
        try:
            before, config = _read(path)
            _, entry = _existing(config)
            if owner.pairing_of(entry) is None:
                # Someone changed it. The pairing no longer works, so leave the entry to them.
                clean = clean and pairing_id not in json.dumps(entry)
                continue
            del config["mcpServers"][SERVER_NAME]
            _replace(path, before, _encode(config))
        except ClaudeConfigError:
            clean = False
    return clean
