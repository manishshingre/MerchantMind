from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from merchantmind.database import get_engine
from merchantmind.main import app


@pytest.fixture
def client():
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


def test_readiness_executes_query(client):
    engine = create_engine("sqlite://", poolclass=NullPool)
    app.dependency_overrides[get_engine] = lambda: engine
    try:
        response = client.get("/api/v1/health/ready")
    finally:
        engine.dispose()

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "ok"}


@pytest.mark.parametrize("failure", ["connect", "query"])
def test_database_failure_only_affects_readiness(client, failure):
    engine = MagicMock()
    error = OperationalError(None, None, Exception("private driver details"))
    if failure == "connect":
        engine.connect.side_effect = error
    else:
        connection = engine.connect.return_value.__enter__.return_value
        connection.execute.side_effect = error

    app.dependency_overrides[get_engine] = lambda: engine
    response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "unavailable"}
    assert client.get("/api/v1/health/live").json() == {"status": "ok"}
