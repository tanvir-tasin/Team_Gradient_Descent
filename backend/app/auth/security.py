"""Password hashing (Argon2) and signed access tokens (JWT, HS256)."""

from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from pwdlib import PasswordHash

from app.config import get_settings

ALGORITHM = "HS256"
ROLES = ("coordinator", "crew_lead", "analyst", "admin")
_hasher = PasswordHash.recommended()
# Verified against when the username is unknown, so both failures take the same time.
_DUMMY_HASH = _hasher.hash("not-a-real-password")


class AuthConfigError(RuntimeError):
    pass


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    return _hasher.verify(password, password_hash or _DUMMY_HASH) and password_hash is not None


def _secret() -> str:
    secret = get_settings().jwt_secret.get_secret_value()
    if len(secret) < 32:
        raise AuthConfigError("JWT_SECRET is missing or shorter than 32 characters.")
    return secret


def create_access_token(username: str, role: str) -> tuple[str, int]:
    ttl = get_settings().access_token_ttl_min * 60
    now = datetime.now(UTC)
    claims = {"sub": username, "role": role, "iat": now, "exp": now + timedelta(seconds=ttl)}
    return jwt.encode(claims, _secret(), algorithm=ALGORITHM), ttl


def decode_access_token(token: str) -> dict[str, Any]:
    """Raises jwt.PyJWTError when the token is expired, malformed or signed with another key."""
    return jwt.decode(token, _secret(), algorithms=[ALGORITHM], options={"require": ["exp", "sub"]})
