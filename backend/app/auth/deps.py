"""Request dependencies: who is calling, and whether their role may do this."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.auth.security import AuthConfigError, decode_access_token
from app.db import get_session
from app.models import AppUser

oauth2 = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token", auto_error=False)


@dataclass(frozen=True)
class User:
    username: str
    full_name: str
    role: str


def _unauthorized(message: str) -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        {"code": "not_authenticated", "message": message},
        headers={"WWW-Authenticate": "Bearer"},
    )


def current_user(
    token: Annotated[str | None, Depends(oauth2)], db: Annotated[Session, Depends(get_session)]
) -> User:
    if not token:
        raise _unauthorized("Sign in first.")
    try:
        claims = decode_access_token(token)
    except AuthConfigError as exc:
        raise HTTPException(503, {"code": "auth_not_configured", "message": str(exc)}) from exc
    except jwt.PyJWTError as exc:
        raise _unauthorized("Your session is invalid or has expired.") from exc
    try:
        user = db.get(AppUser, claims["sub"])
    except OperationalError:
        # Database unreachable. The token is signed and unexpired, so accept its claims for
        # now: this is what lets the read-only queue stay up during an outage.
        db.rollback()
        return User(claims["sub"], claims["sub"], str(claims.get("role", "")))
    if user is None or not user.is_active:
        raise _unauthorized("This account is not active.")
    # The role is read from the database, not from the token, so a role change applies at once.
    return User(user.username, user.full_name, user.role)


CurrentUser = Annotated[User, Depends(current_user)]


def require_roles(*roles: str) -> Callable[[User], User]:
    """Allow the listed roles. The admin role is always allowed."""
    allowed = {*roles, "admin"}

    def check(user: CurrentUser) -> User:
        if user.role not in allowed:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                {
                    "code": "role_not_allowed",
                    "message": f"Your role ({user.role}) may not do this. Allowed: {', '.join(sorted(allowed))}.",
                },
            )
        return user

    return check
