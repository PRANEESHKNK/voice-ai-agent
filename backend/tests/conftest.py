"""Tests use real PostgreSQL and MongoDB, in separate test databases."""

import os

# Must be set before the application is imported.
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", "postgresql+psycopg://voice:voice@localhost:5432/voice_agent_test")
os.environ["MONGO_DATABASE"] = "voice_agent_test"
os.environ["LLM_MODE"] = "offline"         # same result on every machine, no quota used
os.environ["LANGSMITH_TRACING"] = "false"

import pytest
from fastapi.testclient import TestClient

from app.config.settings import get_settings
from app.database.seed import reset_demo

assert "test" in get_settings().database_url, "Tests delete all data, so they need a test database"


@pytest.fixture(autouse=True)
def fresh_data() -> None:
    reset_demo()


@pytest.fixture(scope="session")
def client():
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client
