"""Sign-in. OAuth2 password flow returning a short-lived bearer token."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy.orm import Session

from app.auth.deps import CurrentUser
from app.auth.security import AuthConfigError, create_access_token, verify_password
from app.config import get_settings
from app.core.logging_config import get_logger
from app.db import get_session
from app.models import AppUser

router = APIRouter(tags=["auth"])
log = get_logger("auth")
limiter = Limiter(key_func=get_remote_address)


@router.post("/auth/token")
@limiter.limit(lambda: get_settings().login_rate_limit)
def login(
    request: Request,
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: Annotated[Session, Depends(get_session)],
) -> dict[str, Any]:
    user = db.get(AppUser, form.username[:64])
    valid = verify_password(form.password, user.password_hash if user and user.is_active else None)
    if not valid or user is None:
        log.warning("auth.login_failed", username=form.username[:64])
        # One message for both cases, so a caller cannot learn which usernames exist.
        raise HTTPException(
            401,
            {"code": "invalid_credentials", "message": "Wrong username or password."},
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        token, ttl = create_access_token(user.username, user.role)
    except AuthConfigError as exc:
        raise HTTPException(503, {"code": "auth_not_configured", "message": str(exc)}) from exc
    log.info("auth.login", username=user.username, role=user.role)
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": ttl,
        "user": {"username": user.username, "full_name": user.full_name, "role": user.role},
    }


@router.get("/auth/me")
def me(user: CurrentUser) -> dict[str, str]:
    return {"username": user.username, "full_name": user.full_name, "role": user.role}
