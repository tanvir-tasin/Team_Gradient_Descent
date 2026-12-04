import os

# Unit tests run without a database: point at a closed port so readiness fails fast.
os.environ.setdefault("POSTGRES_HOST", "127.0.0.1")
os.environ.setdefault("POSTGRES_PORT", "1")
os.environ.setdefault("DB_CONNECT_TIMEOUT_S", "1")
os.environ.setdefault("INTELLIGENCE_URL", "http://127.0.0.1:1")
os.environ.setdefault(
    "DATA_PACK_DIR", os.path.join(os.path.dirname(__file__), "..", "..", "Data_Pack")
)

import pytest  # noqa: E402

INTEGRATION = os.environ.get("RUN_INTEGRATION") == "1"


def pytest_collection_modifyitems(config, items):
    if INTEGRATION:
        return
    skip = pytest.mark.skip(reason="set RUN_INTEGRATION=1 with a PostgreSQL to run")
    for item in items:
        if "integration" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def _migrated_engine():
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    from app.db import get_engine

    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    command.upgrade(Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini")), "head")
    return engine


@pytest.fixture
def db(_migrated_engine):
    """A session on an empty, migrated database."""
    from sqlalchemy import text
    from sqlalchemy.orm import Session

    from app.db import Base

    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with _migrated_engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        conn.execute(text("INSERT INTO system_state (id) VALUES (1)"))
    with Session(_migrated_engine, expire_on_commit=False) as session:
        yield session
