"""Optional stdio adapter for the closed local inspection interface."""

from __future__ import annotations

import asyncio
import json

from spectra_sherpa.mcp.bridge_client import BridgeUnavailable, Connection, DesktopRestarting, inspect


def _navigation(*, managed: bool) -> str:
    # Initialization precedes authorization. Never include names, IDs or grant state.
    scope = (
        "Use list_projects and pass the chosen project_id on project reads."
        if managed
        else "This connection reads one fixed project."
    )
    return (
        f"Sherpa is read-only here. {scope} "
        "Use list_workflows to find sheets and list_runs with workflow_id to find saved runs. "
        "Follow next_offset for more results. Names can repeat. If a target is ambiguous, ask which one "
        "the scientist means. Never choose by active tab or recency alone. "
        "Use list_models, then pass artifact_uid to inspect_model. Use training.run_id for "
        "get_run_settings and get_results. Match training.node_id within that run. "
        "Missing links are unknown. Never substitute the current graph. "
        "Compare within one project. For compare_models quote metrics only where state is comparable, "
        "separate calibration from held-out results and report limitations."
    )


def create_server(connection: Connection):
    # Kept behind the CLI subcommand: base Workbench imports never require MCP.
    import mcp.types as types
    from mcp.server import Server

    from spectra_sherpa import __version__
    from spectra_sherpa.mcp.catalog import paired_registry, read_catalog

    # Run readers require a trusted project context absent from ordinary
    # provider ToolContext; the shared catalog keeps them out of that registry.
    registry = paired_registry() if connection.discover else None
    tools = [tool for _, tool in read_catalog(registry=registry)]

    listed_once = False

    async def list_tools(context, params):
        nonlocal listed_once
        try:
            await inspect(connection, "list_node_types", {"limit": 1})
            listed_once = True
        except DesktopRestarting:
            # Preserve only the public tool descriptions of an established session.
            # Calls always reauthenticate with the current Workbench.
            if not listed_once:
                raise
        except BridgeUnavailable:
            listed_once = False
            raise
        return types.ListToolsResult(tools=tools)

    async def call_tool(context, params):
        try:
            try:
                result = await inspect(connection, params.name, params.arguments or {})
            except DesktopRestarting:
                if not listed_once:
                    raise
                # A short grace period for the desktop to publish its new endpoint.
                # Only retry failures that occurred before sending the request.
                for attempt in range(4):
                    await asyncio.sleep(0.5)
                    try:
                        result = await inspect(connection, params.name, params.arguments or {})
                        break
                    except DesktopRestarting:
                        if attempt == 3:
                            raise
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=json.dumps(result, ensure_ascii=False))],
                structuredContent=result,
            )
        except BridgeUnavailable as exc:
            return types.CallToolResult(content=[types.TextContent(type="text", text=str(exc))], isError=True)

    from spectra_sherpa.mcp.guidance import guidance_prompt_handlers

    list_prompts, get_prompt = guidance_prompt_handlers()
    return Server(
        "spectra-sherpa-inspection",
        version=__version__,
        instructions=_navigation(managed=connection.discover),
        on_list_tools=list_tools,
        on_call_tool=call_tool,
        on_list_prompts=list_prompts,
        on_get_prompt=get_prompt,
    )


async def serve(connection: Connection) -> None:
    import sys

    import anyio
    from mcp.server.stdio import stdio_server

    class BoundedInput:
        """Bound each JSON-RPC line before the SDK parses or allocates a model."""

        def __init__(self):
            self.stream = sys.stdin.buffer

        def __aiter__(self):
            return self

        async def __anext__(self):
            line = await anyio.to_thread.run_sync(self.stream.readline, 16385)
            if not line:
                raise StopAsyncIteration
            if len(line) > 16384:
                raise ValueError("MCP message exceeds limit")
            return line.decode("utf-8")

    server = create_server(connection)
    async with stdio_server(stdin=BoundedInput()) as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())
