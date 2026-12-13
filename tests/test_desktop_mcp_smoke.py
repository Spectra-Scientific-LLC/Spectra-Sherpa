"""The packaging smoke fixture must satisfy the real SDK's output contract."""

import importlib.util
import sys
from pathlib import Path

import pytest

pytest.importorskip("mcp")


async def test_packaging_smoke_with_real_source_adapter():
    path = Path(__file__).resolve().parents[1] / "desktop/verify_mcp_adapter.py"
    spec = importlib.util.spec_from_file_location("verify_mcp_adapter", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    result = await module.verify(Path(sys.executable), ("-m", "spectra_sherpa"))
    assert result["passed"] is True
    assert result["tool_count"] > 0
    assert result["electron_token_disclosed"] is False
