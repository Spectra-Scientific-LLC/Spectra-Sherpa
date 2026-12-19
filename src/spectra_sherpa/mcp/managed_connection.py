"""User-protected local MCP identities. Never use a configured or fallback keyring."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from uuid import UUID

from spectra_sherpa.mcp.bridge_client import Connection


class ProtectionUnavailable(ValueError):
    def __init__(self):
        super().__init__("Protected assistant connection unavailable")


class WriteLocked(ProtectionUnavailable):
    """The native backend could not unlock to start the write."""


def _locked(exc: Exception) -> bool:
    try:
        from keyring.errors import KeyringLocked
    except ImportError:
        return False
    return isinstance(exc, KeyringLocked)


def _vault():
    # Explicit native backends only. A third-party fallback could persist plaintext.
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring

        return Keyring()
    if sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring

        return WinVaultKeyring()
    if sys.platform == "linux":
        from keyring.backends.SecretService import Keyring as SecretService

        return SecretService()
    raise ProtectionUnavailable()


def _service(pairing_id: str) -> str:
    if str(UUID(pairing_id)) != pairing_id:
        raise ProtectionUnavailable()
    return "SpectraSherpa.MCP." + pairing_id


def forget(pairing_id: str) -> bool:
    """Confirm absence after server-side revocation or failed issuance."""
    try:
        service = _service(pairing_id)
        vault = _vault()
        # A backend can raise for an already absent entry or return normally
        # while another matching item remains. Only a successful read can tell.
        try:
            vault.delete_password(service, pairing_id)
        except Exception as exc:
            if _locked(exc):
                # A second lookup would reopen the dismissed native unlock dialog.
                return False
        return vault.get_password(service, pairing_id) is None
    except Exception:
        return False


def store(pairing_id: str, token: str, origin: str, profile: Path | None) -> None:
    """Bind the destination at pairing. The adapter cannot supply a different origin."""
    try:
        service = _service(pairing_id)
        vault = _vault()
        value = json.dumps(
            {"id": pairing_id, "token": token, "origin": origin, "profile": str(profile) if profile else None}
        )
        try:
            vault.set_password(service, pairing_id, value)
        except Exception as exc:
            if _locked(exc):
                raise WriteLocked() from None
            raise
        if vault.get_password(service, pairing_id) != value:
            raise ProtectionUnavailable()
    except WriteLocked:
        raise
    except Exception:
        raise ProtectionUnavailable() from None


def load(pairing_id: str, project_id: int | None = None) -> Connection:
    try:
        service = _service(pairing_id)
        data = json.loads(_vault().get_password(service, pairing_id))
        if data["id"] != pairing_id:
            raise ProtectionUnavailable()
        profile = Path(data["profile"]) if data["profile"] is not None else None
        if profile is not None and not profile.is_absolute():
            raise ProtectionUnavailable()
        if getattr(sys, "frozen", False) and profile is None:
            raise ProtectionUnavailable()
        return Connection(
            data["origin"], project_id, pairing_id, data["token"], desktop_profile=profile, discover=project_id is None
        )
    except Exception:
        raise ProtectionUnavailable() from None
