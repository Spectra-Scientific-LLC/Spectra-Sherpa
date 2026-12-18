"""Per-launch TLS identity and loopback endpoint for desktop MCP clients."""

from __future__ import annotations

import ipaddress
import json
import os
import ssl
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

DISCOVERY_FILE = ".mcp-endpoint.json"


def server_identity(profile: Path) -> tuple[ssl.SSLContext, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Sherpa Desktop MCP")])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(key.public_key()), critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(x509.KeyUsage(True, False, False, False, False, True, False, False, False), critical=True)
        .sign(key, hashes.SHA256())
        .public_bytes(serialization.Encoding.PEM)
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    with tempfile.TemporaryDirectory(dir=profile) as temporary:
        pem = Path(temporary) / "identity.pem"
        pem.write_bytes(
            cert
            + key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            )
        )
        context.load_cert_chain(pem)
    return context, cert.decode("ascii")


def publish(profile: Path, port: int, certificate: str) -> None:
    with tempfile.NamedTemporaryFile(dir=profile, mode="w", encoding="ascii", delete=False) as temp:
        json.dump({"port": port, "certificate": certificate}, temp)
    try:
        os.replace(temp.name, profile / DISCOVERY_FILE)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def destination(profile: Path) -> tuple[str, ssl.SSLContext]:
    with (profile / DISCOVERY_FILE).open("rb") as f:
        raw = f.read(8193)
    if len(raw) > 8192:
        raise ValueError("Invalid desktop discovery record")
    record = json.loads(raw)
    port = record["port"]
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("Invalid desktop discovery port")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=record["certificate"])
    return f"https://127.0.0.1:{port}", context
