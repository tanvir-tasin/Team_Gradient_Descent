"""Demo users. Passwords come from the environment; none is written in the code."""

from sqlalchemy.orm import Session

from app.auth.security import hash_password, verify_password
from app.config import get_settings
from app.core.logging_config import get_logger
from app.models import AppUser

log = get_logger("auth")
DEMO_USERS = (
    ("coordinator", "Control Room Coordinator", "coordinator"),
    ("crew_lead", "Night Crew Lead", "crew_lead"),
    ("analyst", "NRW Analyst", "analyst"),
    ("admin", "Platform Admin", "admin"),
)


def seed_users(session: Session) -> list[str]:
    """Create or update the demo users whose password is set in the environment."""
    settings = get_settings()
    passwords = {
        "coordinator": settings.coordinator_password.get_secret_value(),
        "crew_lead": settings.crew_lead_password.get_secret_value(),
        "analyst": settings.analyst_password.get_secret_value(),
        "admin": settings.admin_password.get_secret_value(),
    }
    seeded = []
    for username, full_name, role in DEMO_USERS:
        password = passwords[username]
        if not password:
            log.warning("auth.user_not_seeded", username=username, reason="no password set")
            continue
        user = session.get(AppUser, username)
        if user is None:
            session.add(
                AppUser(
                    username=username,
                    full_name=full_name,
                    role=role,
                    password_hash=hash_password(password),
                )
            )
        elif not verify_password(password, user.password_hash):
            user.password_hash = hash_password(password)
        seeded.append(username)
    session.flush()
    return seeded
