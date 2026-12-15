"""Shared test setup. Runs before any test module imports the app."""

import os

# Fixed test settings: tests never depend on a developer's .env.
# Real environment variables take priority over .env, so these win.
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = "postgresql+psycopg://test:test@localhost:5432/test"
os.environ["JWT_SECRET"] = "test-secret-that-is-long-enough-for-hs256-signing"
os.environ["ACCESS_TOKEN_MINUTES"] = "15"
os.environ["CORS_ORIGINS"] = '["http://testserver"]'
