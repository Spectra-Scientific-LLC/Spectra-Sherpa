"""Verify a frozen adapter's stdio and loopback transport before signing.

The HTTP fixture is synthetic; this is packaging proof, not scientific or
Claude Desktop acceptance. The installed-app exercise supplies that evidence.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import secrets
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4


async def verify(executable: Path, prefix: tuple[str, ...] = ()) -> dict:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    credential = "ssmcp_" + secrets.token_urlsafe(32)
    client_id = str(uuid4())
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass  # Never log connection headers.

        def do_POST(self):
            if (
                self.path != f"/api/v1/inspection/1/{client_id}/call"
                or self.headers.get("Authorization") != f"Bearer {credential}"
                or self.headers.get("X-Spectra-Desktop-Token") is not None
            ):
                self.send_error(403)
                return
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 8192:
                self.send_error(413)
                return
            body = json.loads(self.rfile.read(size))
            calls.append(body["operation"])
            payload = json.dumps({"items": [], "next_offset": None}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    from spectra_sherpa.mcp.desktop_discovery import DISCOVERY_FILE, publish, server_identity

    directory = tempfile.TemporaryDirectory()
    profile = Path(directory.name)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    tls, certificate = server_identity(profile)
    server.socket = tls.wrap_socket(server.socket, server_side=True)
    publish(profile, server.server_port, certificate)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    params = StdioServerParameters(
        # Resolving a venv interpreter symlink bypasses its installed dependencies.
        command=str(executable.absolute() if prefix else executable.resolve()),
        args=[
            *prefix,
            "mcp",
            "--desktop-profile",
            str(profile),
            "--workbench-url",
            "http://127.0.0.1:1",
            "--project-id",
            "1",
            "--client-id",
            client_id,
        ],
        env={"SPECTRA_INSPECTION_CREDENTIAL": credential},
    )
    try:
        async with asyncio.timeout(90):
            async with stdio_client(params) as streams, ClientSession(*streams) as session:
                await session.initialize()
                listed = await session.list_tools()
                assert any(tool.name == "list_node_types" for tool in listed.tools)
                result = await session.call_tool("list_node_types", {"limit": 1})
                assert not result.is_error
                assert result.structured_content == {"items": [], "next_offset": None}
                assert calls.count("list_node_types") >= 2
                next_server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
                next_tls, next_certificate = server_identity(profile)
                next_server.socket = next_tls.wrap_socket(next_server.socket, server_side=True)
                next_thread = threading.Thread(target=next_server.serve_forever, daemon=True)
                next_thread.start()
                try:
                    count = len(calls)
                    (profile / DISCOVERY_FILE).unlink()
                    during_restart = await session.list_tools()
                    assert during_restart.tools == listed.tools
                    offline = await session.call_tool("list_node_types", {"limit": 1})
                    assert offline.is_error and len(calls) == count
                    pending = asyncio.create_task(session.call_tool("list_node_types", {"limit": 1}))
                    await asyncio.sleep(0.3)
                    publish(profile, next_server.server_port, next_certificate)
                    assert not (await pending).is_error and len(calls) == count + 1
                    count = len(calls)
                    publish(profile, next_server.server_port, certificate)
                    refused = await session.call_tool("list_node_types", {"limit": 1})
                    assert refused.is_error and len(calls) == count
                    publish(profile, next_server.server_port, next_certificate)
                    recovered = await session.call_tool("list_node_types", {"limit": 1})
                    assert not recovered.is_error and len(calls) == count + 1
                finally:
                    next_server.shutdown()
                    next_server.server_close()
                    next_thread.join(timeout=5)
                return {
                    "scope": "frozen_adapter_synthetic_transport",
                    "passed": True,
                    "tool_count": len(listed.tools),
                    "electron_token_disclosed": False,
                    "rediscovered_endpoint": True,
                    "untrusted_listener_refused": True,
                }
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        directory.cleanup()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # Preserve a failed packaging verdict even if the child exits before MCP
    # initialization; do not put credentials or exception details in receipts.
    args.output.write_text(
        json.dumps({"scope": "frozen_adapter_synthetic_transport", "passed": False}) + "\n", encoding="utf-8"
    )
    result = asyncio.run(verify(args.executable))
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("Frozen MCP adapter transport passed")
