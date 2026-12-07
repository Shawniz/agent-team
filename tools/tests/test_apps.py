"""agt.apps: role Apps from apps.toml, keys from the keychain, installation tokens."""

from __future__ import annotations

import base64
import json
import os

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fakeapi import Reply

from agt import apps, github
from agt.errors import AgtError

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


@pytest.fixture(scope="module")
def key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def pem(key: rsa.RSAPrivateKey) -> bytes:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    )


@pytest.fixture
def config_file(tmp_path):
    path = tmp_path / ".config" / "agt" / "apps.toml"
    path.parent.mkdir(parents=True)
    path.write_text(CONFIG)
    return path


@pytest.fixture
def keychain(tmp_path, monkeypatch):
    """A fake `security`: `install(item, value)` stores a value; missing items exit 44."""
    bin_dir = tmp_path / "fake-security"
    bin_dir.mkdir()
    store = tmp_path / "keychain"
    store.mkdir()
    script = bin_dir / "security"
    script.write_text(
        "#!/bin/sh\n"
        f'echo "$@" >> "{store}/calls"\n'
        '[ "$1" = find-generic-password ] && [ "$2" = -s ] || exit 2\n'
        f'f="{store}/$3"\n'
        '[ -f "$f" ] || { echo "The specified item could not be found." >&2; exit 44; }\n'
        '[ "$4" = -w ] && cat "$f"\n'
        "exit 0\n"
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")

    def install(item: str, value: str) -> None:
        (store / item).write_text(value + "\n")

    install.calls = lambda: (store / "calls").read_text().splitlines()
    return install


# ------------------------------------------------------------------ apps.toml


def test_load_reads_every_role(config_file):
    loaded = apps.load(config_file)
    assert loaded["engineer"] == apps.App("engineer", 12, 22, "agt-engineer")
    assert set(loaded) == {"lead", "engineer", "reviewer"}


def test_default_path_is_under_home(config_file, monkeypatch):
    monkeypatch.setenv("HOME", str(config_file.parents[2]))
    assert apps.load()["lead"].app_id == 11


def test_missing_file_points_to_setup(tmp_path):
    with pytest.raises(AgtError, match=r"no .*apps\.toml.*docs/setup\.md"):
        apps.load(tmp_path / "apps.toml")


def test_missing_role_is_an_error(config_file):
    config_file.write_text(CONFIG.split("[reviewer]")[0])
    with pytest.raises(AgtError, match="reviewer: missing"):
        apps.load(config_file)


@pytest.mark.parametrize(
    "old, new, message",
    [
        ("app_id = 12", 'app_id = "12"', "engineer: app_id must be a positive integer"),
        ("installation_id = 22", "", "engineer: installation_id must be a positive integer"),
        (
            'keychain_item = "agt-engineer"',
            'keychain_item = ""',
            "engineer: keychain_item must be a non-empty string",
        ),
    ],
)
def test_bad_values_are_errors(config_file, old, new, message):
    config_file.write_text(CONFIG.replace(old, new))
    with pytest.raises(AgtError, match=message):
        apps.load(config_file)


def test_invalid_toml_is_an_error(config_file):
    config_file.write_text("[lead\n")
    with pytest.raises(AgtError, match="cannot parse"):
        apps.load(config_file)


# ------------------------------------------------------------------- keychain


def test_private_key_decodes_base64_from_keychain(keychain, key):
    keychain("agt-lead", base64.b64encode(pem(key)).decode())
    assert apps.private_key("agt-lead") == pem(key)
    assert keychain.calls() == ["find-generic-password -s agt-lead -w"]


def test_missing_keychain_item_points_to_setup(keychain):
    with pytest.raises(AgtError, match=r"no keychain item agt-lead.*docs/setup\.md"):
        apps.private_key("agt-lead")


def test_raw_pem_in_keychain_is_refused_without_echoing_it(keychain, key):
    keychain("agt-lead", pem(key).hex())  # what `security -w` returns for a multi-line PEM
    with pytest.raises(AgtError, match="not a base64-encoded PEM key") as e:
        apps.private_key("agt-lead")
    assert pem(key).hex()[:40] not in str(e.value)


def test_has_item_never_reads_the_secret(keychain):
    keychain("agt-lead", "c2VjcmV0")
    assert apps.has_item("agt-lead")
    assert not apps.has_item("agt-other")
    assert all(" -w" not in call for call in keychain.calls())


# ------------------------------------------------------------------------ JWT


def b64url_decode(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def test_jwt_is_rs256_signed_for_the_app(key):
    token = apps.jwt(12, pem(key), now=1_000_000)
    header, payload, signature = token.split(".")
    assert json.loads(b64url_decode(header)) == {"alg": "RS256", "typ": "JWT"}
    claims = json.loads(b64url_decode(payload))
    assert claims == {"iat": 1_000_000 - 60, "exp": 1_000_000 + 540, "iss": "12"}
    key.public_key().verify(
        b64url_decode(signature),
        f"{header}.{payload}".encode(),
        padding.PKCS1v15(),
        hashes.SHA256(),
    )


def test_jwt_refuses_a_non_rsa_key():
    with pytest.raises(AgtError, match="not a PEM private key"):
        apps.jwt(12, b"-----BEGIN NOTHING-----\n", now=0)


# ---------------------------------------------------------------- the token


def test_identity_mints_a_token_for_the_one_repo(api, keychain, key, config_file):
    keychain("agt-engineer", base64.b64encode(pem(key)).decode())
    api.on("GET /app", Reply(body={"slug": "x-agt-engineer"}))
    api.on(
        "POST /app/installations/22/access_tokens",
        Reply(201, {"token": "ghs_minted", "expires_at": "2026-12-07T13:00:00Z"}),
    )
    api.on("GET /users/x-agt-engineer[bot]", Reply(body={"id": 4242}))

    def client(token: str) -> github.GitHub:
        return github.GitHub(token, api_url=api.url, sleep=lambda s: None)

    ident = apps.identity("engineer", "o/r", config=config_file, client=client)

    assert ident == apps.Identity(
        token="ghs_minted",
        login="x-agt-engineer[bot]",
        email="4242+x-agt-engineer[bot]@users.noreply.github.com",
        expires_at="2026-12-07T13:00:00Z",
    )
    get_app, mint, user = api.requests
    assert get_app["headers"]["authorization"].startswith("Bearer ey")  # the App JWT
    assert mint["headers"]["authorization"] == get_app["headers"]["authorization"]
    assert mint["body"] == {"repositories": ["r"]}
    assert user["headers"]["authorization"] == "Bearer ghs_minted"


def test_identity_refuses_an_unknown_role(config_file):
    with pytest.raises(AgtError, match="unknown role 'boss'.*lead, engineer, reviewer"):
        apps.identity("boss", "o/r", config=config_file)
