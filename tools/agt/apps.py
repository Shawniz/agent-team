"""The team's GitHub Apps (SPEC 10): one per role, used through short-lived installation tokens.

`~/.config/agt/apps.toml` names, per role, the App ID, the installation ID and the macOS
keychain item that holds the App's private key (base64 on one line; docs/setup.md). The key
is read from the keychain only to sign the App's JWT; it is never printed or written out.
"""

from __future__ import annotations

import base64
import binascii
import json
import subprocess
import time
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from agt import github
from agt.errors import AgtError

ROLES = ("lead", "engineer", "reviewer")
SETUP = "see docs/setup.md, phase 4"
# Each App's repository permissions (SPEC 10); `metadata: read` comes with every App.
_GRANTED = {
    "lead": {"contents": "read", "pull_requests": "write", "issues": "write", "checks": "read"},
    "engineer": {
        "contents": "write",
        "pull_requests": "write",
        "issues": "write",
        "checks": "read",
    },
    "reviewer": {"contents": "write", "pull_requests": "write", "issues": "read", "checks": "read"},
}
PERMISSIONS = {role: {**p, "metadata": "read"} for role, p in _GRANTED.items()}
_ITEM_NOT_FOUND = 44  # `security` exit code for a missing keychain item


@dataclass(frozen=True)
class App:
    role: str
    app_id: int
    installation_id: int
    keychain_item: str


@dataclass(frozen=True)
class Identity:
    """What a command needs to act as a role's bot."""

    token: str
    login: str  # <slug>[bot]
    email: str  # the bot's noreply address, so commits are attributed to it
    expires_at: str


def config_path() -> Path:
    return Path.home() / ".config" / "agt" / "apps.toml"


def load(path: Path | None = None) -> dict[str, App]:
    """Every role's App from apps.toml; an error if any role is missing or malformed."""
    path = path or config_path()
    if not path.is_file():
        raise AgtError(f"no {path}: {SETUP}")
    try:
        data = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as e:
        raise AgtError(f"cannot parse {path}: {e}") from e
    loaded = {}
    for role in ROLES:
        entry = data.get(role)
        if not isinstance(entry, dict):
            raise AgtError(f"{path}: {role}: missing ({SETUP})")
        for field in ("app_id", "installation_id"):
            value = entry.get(field)
            if type(value) is not int or value <= 0:
                raise AgtError(f"{path}: {role}: {field} must be a positive integer")
        item = entry.get("keychain_item")
        if not isinstance(item, str) or not item:
            raise AgtError(f"{path}: {role}: keychain_item must be a non-empty string")
        loaded[role] = App(role, entry["app_id"], entry["installation_id"], item)
    return loaded


# ------------------------------------------------------------------- keychain


def _security(*args: str) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(["security", *args], capture_output=True, text=True, check=False)
    except FileNotFoundError as e:
        raise AgtError("macOS `security` not found: App keys live in the keychain") from e


def has_item(item: str) -> bool:
    """Whether the keychain holds `item`, without reading its secret."""
    r = _security("find-generic-password", "-s", item)
    if r.returncode not in (0, _ITEM_NOT_FOUND):
        raise AgtError(f"cannot query keychain item {item}: {r.stderr.strip()}")
    return r.returncode == 0


def private_key(item: str) -> bytes:
    """The PEM key stored base64-encoded in keychain item `item`."""
    r = _security("find-generic-password", "-s", item, "-w")
    if r.returncode == _ITEM_NOT_FOUND:
        raise AgtError(f"no keychain item {item}: {SETUP}")
    if r.returncode != 0:
        raise AgtError(f"cannot read keychain item {item}: {r.stderr.strip()}")
    not_pem = AgtError(f"keychain item {item} is not a base64-encoded PEM key ({SETUP})")
    try:
        key = base64.b64decode(r.stdout.strip(), validate=True)
    except binascii.Error as e:
        raise not_pem from e
    if not key.startswith(b"-----BEGIN "):
        raise not_pem
    return key


# ------------------------------------------------------------------------ JWT


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def jwt(app_id: int, key_pem: bytes, now: float) -> str:
    """The App's JWT: valid from a minute ago (clock drift) for 10 minutes in all."""
    try:
        key = serialization.load_pem_private_key(key_pem, password=None)
    except (ValueError, TypeError, UnsupportedAlgorithm) as e:
        raise AgtError(f"App {app_id}: not a PEM private key") from e
    if not isinstance(key, rsa.RSAPrivateKey):
        raise AgtError(f"App {app_id}: not an RSA key")
    header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claims = {"iat": int(now) - 60, "exp": int(now) + 540, "iss": str(app_id)}
    payload = _b64url(json.dumps(claims).encode())
    signing_input = f"{header}.{payload}".encode()
    signature = key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    return f"{header}.{payload}.{_b64url(signature)}"


# ---------------------------------------------------------------- the token


def as_app(app: App, client: Callable[[str], github.GitHub] = github.GitHub) -> github.GitHub:
    """A client authenticated as the App itself (its JWT), for the /app endpoints."""
    return client(jwt(app.app_id, private_key(app.keychain_item), now=time.time()))


def bot_login(
    role: str,
    *,
    config: Path | None = None,
    client: Callable[[str], github.GitHub] = github.GitHub,
) -> str:
    """The login of `role`'s bot, `<slug>[bot]` (no installation token needed)."""
    if role not in ROLES:
        raise AgtError(f"unknown role {role!r}: one of {', '.join(ROLES)}")
    return as_app(load(config)[role], client).get("/app")["slug"] + "[bot]"


def identity(
    role: str,
    repo: str,
    *,
    config: Path | None = None,
    client: Callable[[str], github.GitHub] = github.GitHub,
) -> Identity:
    """Mint `role`'s installation token, limited to `repo` (owner/name), and its bot identity."""
    if role not in ROLES:
        raise AgtError(f"unknown role {role!r}: one of {', '.join(ROLES)}")
    app = load(config)[role]
    signed = as_app(app, client)
    slug = signed.get("/app")["slug"]
    minted = signed.post(
        f"/app/installations/{app.installation_id}/access_tokens",
        {"repositories": [repo.split("/", 1)[1]]},
    )
    login = f"{slug}[bot]"
    user_id = client(minted["token"]).get(f"/users/{login}")["id"]
    return Identity(
        token=minted["token"],
        login=login,
        email=f"{user_id}+{login}@users.noreply.github.com",
        expires_at=minted["expires_at"],
    )
