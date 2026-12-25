"""Which connection's attribute policy My Dataset and the tick list show for a project.

Locally it is the project's Claude Desktop connection. A server extension can
inject a provider for its own connections, for example Pro MCP connections, so
the same screens show the codes those assistants see.

Usage (in server extension startup)::

    from spectra_sherpa.app.contracts.attribute_codes import set_attribute_policy_provider

    async def pro_policy(session, user, project_id) -> dict | None:
        ...  # {"policy": stored policy or None} for the current connection, or None without one

    set_attribute_policy_provider(pro_policy)
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable

# Protocol: async (session, user, project_id) -> {"policy": stored policy or None}, or None without a connection.
# A connection made before attribute policies existed has policy None and sends no attribute values.
AttributePolicyProvider = Callable[[Any, Any, int], Awaitable[dict[str, Any] | None]]

_provider: AttributePolicyProvider | None = None


def get_attribute_policy_provider() -> AttributePolicyProvider | None:
    return _provider


def set_attribute_policy_provider(provider: AttributePolicyProvider | None) -> None:
    global _provider
    _provider = provider
