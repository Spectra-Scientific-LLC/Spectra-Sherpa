"""Add or remove Sherpa's one entry in Claude Desktop's local server settings.

The file belongs to the user and to Claude. It can hold preferences, other
servers and their secrets. Every other value is kept, a file that cannot be
understood is never rewritten, and the entry itself carries no credential: it
names a pairing whose secret stays in the operating system's protected storage.
"""

from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

CONFIG_NAME = "claude_desktop_config.json"
SERVER_NAME = "spectra-sherpa"
MAX_CONFIG_BYTES = 4 * 1024 * 1024

Problem = Literal["not_installed", "unreadable", "invalid", "not_writable", "unstable_location", "changed"]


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


def _pairing(entry: Any) -> str | None:
    args = entry.get("args") if isinstance(entry, dict) else None
    if not isinstance(args, list) or "--pairing-id" not in args[:-1]:
        return None
    value = args[args.index("--pairing-id") + 1]
    return value if isinstance(value, str) else None


def configured_pairings() -> set[str]:
    """Pairings that Claude's files name right now. Claude can rewrite them, so always read again."""
    found = set()
    for path in config_files():
        pairing = _pairing(_read(path)[1].get("mcpServers", {}).get(SERVER_NAME))
        if pairing:
            found.add(pairing)
    return found


def check() -> list[Path]:
    """Prove that every file can be understood before any access is created."""
    files = config_files()
    if not files:
        raise ClaudeConfigError("not_installed")
    for path in files:
        _, config = _read(path)
        entry = config.get("mcpServers", {}).get(SERVER_NAME)
        if entry is not None and _pairing(entry) is None:
            # Another tool or the user owns this name.
            raise ClaudeConfigError("invalid")
        if not os.access(path.resolve().parent, os.W_OK):
            raise ClaudeConfigError("not_writable")
    return files


def configure(entry: Entry) -> None:
    """Write the entry to every installation, or restore the files already written."""
    require_stable(entry.command)
    written: list[tuple[Path, bytes | None, bytes]] = []
    try:
        for path in check():
            before, config = _read(path)
            servers = config.setdefault("mcpServers", {})
            if servers.get(SERVER_NAME) == entry.as_json():
                continue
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


def remove(pairing_id: str) -> bool:
    """Remove only the entry for this pairing. Return whether none remains."""
    clean = True
    for path in config_files():
        try:
            before, config = _read(path)
            servers = config.get("mcpServers", {})
            if _pairing(servers.get(SERVER_NAME)) != pairing_id:
                continue
            del servers[SERVER_NAME]
            _replace(path, before, _encode(config))
        except ClaudeConfigError:
            clean = False
    return clean
