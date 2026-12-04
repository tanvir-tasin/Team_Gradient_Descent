import os

# Unit tests run without a database: point at a closed port so readiness fails fast.
os.environ.setdefault("POSTGRES_HOST", "127.0.0.1")
os.environ.setdefault("POSTGRES_PORT", "1")
os.environ.setdefault("DB_CONNECT_TIMEOUT_S", "1")
os.environ.setdefault("INTELLIGENCE_URL", "http://127.0.0.1:1")
