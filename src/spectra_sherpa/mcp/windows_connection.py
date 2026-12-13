"""Read a project grant sealed by the Windows desktop shell for this user."""

from __future__ import annotations

import ctypes
import json
from ctypes import wintypes
from pathlib import Path

from spectra_sherpa.mcp.bridge_client import Connection


def load_connection(filename: str, project_id: int) -> Connection:
    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]

    with Path(filename).open("rb") as handle:
        sealed = handle.read(16385)
    if not 0 < len(sealed) <= 16384:
        raise ValueError("Invalid protected connection")
    buffer = ctypes.create_string_buffer(sealed)
    source = Blob(len(sealed), ctypes.addressof(buffer))
    result = Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)
    ):
        raise ValueError("Cannot open protected connection")
    try:
        data = json.loads(ctypes.string_at(result.data, result.size))
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.data))
    if data["projectId"] != project_id:
        raise ValueError("Unexpected project")
    return Connection(data["endpoint"], project_id, data["clientId"], data["credential"])
