"""Test helpers for the role Apps: an apps.toml and PEM encoding of a generated key."""

from __future__ import annotations

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

CONFIG = """
[lead]
app_id = 11
installation_id = 21
keychain_item = "agt-lead"

[engineer]
app_id = 12
installation_id = 22
keychain_item = "agt-engineer"

[reviewer]
app_id = 13
installation_id = 23
keychain_item = "agt-reviewer"
"""


def pem(key: rsa.RSAPrivateKey) -> bytes:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    )
