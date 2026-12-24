"""Password hashing and signed session tokens for the demo sign-in.

Stdlib only (``hashlib.scrypt`` + ``hmac``): no extra dependency.  Tokens are
HS256 JWTs.  Verification pins the algorithm, so ``alg=none`` or any other
header is rejected.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Literal

Role = Literal["student", "advisor"]

TOKEN_TTL_SECONDS = 8 * 60 * 60
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_HEADER = {"alg": "HS256", "typ": "JWT"}


class TokenError(Exception):
    """Token is malformed, tampered with, or expired (never says which)."""


class RevokedTokens:
    """Tokens signed out before they expired.

    In-process like the sign-in limiter: the deployment runs one API worker, and a
    restart forgets them, so a stolen token then lives until it expires.
    """

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._until: dict[str, int] = {}

    def add(self, token: str, expires_at: int) -> None:
        now = time.time()
        with self._guard:
            self._until = {k: t for k, t in self._until.items() if t > now}
            self._until[self._key(token)] = expires_at

    def __contains__(self, token: str) -> bool:
        return self._key(token) in self._until

    @staticmethod
    def _key(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()


# ----------------------------------------------------------------- passwords
def hash_password(password: str, *, salt: bytes | None = None) -> str:
    salt = salt if salt is not None else secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P
    )
    return "scrypt${}${}${}${}${}".format(
        _SCRYPT_N,
        _SCRYPT_R,
        _SCRYPT_P,
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(digest).decode("ascii"),
    )


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, digest_b64 = encoded.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
    except (ValueError, binascii.Error):
        return False
    return hmac.compare_digest(actual, expected)


# -------------------------------------------------------------------- tokens
def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(secret: str, signing_input: bytes) -> bytes:
    return hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()


@dataclass(frozen=True, slots=True)
class TokenClaims:
    account_id: str
    role: Role
    expires_at: int


def issue_token(
    secret: str,
    *,
    account_id: str,
    role: Role,
    now: float | None = None,
    ttl_seconds: int = TOKEN_TTL_SECONDS,
) -> str:
    issued = int(now if now is not None else time.time())
    payload = {"sub": account_id, "role": role, "iat": issued, "exp": issued + ttl_seconds}
    signing_input = "{}.{}".format(
        _b64e(json.dumps(_HEADER, separators=(",", ":")).encode()),
        _b64e(json.dumps(payload, separators=(",", ":")).encode()),
    )
    return f"{signing_input}.{_b64e(_sign(secret, signing_input.encode('ascii')))}"


def verify_token(secret: str, token: str, *, now: float | None = None) -> TokenClaims:
    try:
        header_b64, payload_b64, signature_b64 = token.split(".")
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        if not hmac.compare_digest(_sign(secret, signing_input), _b64d(signature_b64)):
            raise TokenError
        if json.loads(_b64d(header_b64)) != _HEADER:
            raise TokenError
        payload = json.loads(_b64d(payload_b64))
        account_id = payload["sub"]
        role = payload["role"]
        expires_at = payload["exp"]
    except TokenError:
        raise
    except (ValueError, KeyError, TypeError, binascii.Error, UnicodeError) as exc:
        raise TokenError from exc
    if (
        not isinstance(account_id, str)
        or role not in ("student", "advisor")
        or isinstance(expires_at, bool)
        or not isinstance(expires_at, int)
    ):
        raise TokenError
    if (now if now is not None else time.time()) >= expires_at:
        raise TokenError
    return TokenClaims(account_id=account_id, role=role, expires_at=expires_at)
