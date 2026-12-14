from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.storage import database_engine, initialize_demo


def create_demo_app(database, **options):
    engine = database_engine(database)
    try:
        initialize_demo(engine)
    finally:
        engine.dispose()
    return create_app(database, **options)


@pytest.fixture
def database(monkeypatch):
    monkeypatch.setenv("CHEMAI_JWT_SECRET", "test-secret-only-for-an-isolated-database")
    with TemporaryDirectory() as temp:
        yield Path(temp) / "test.db"


def sign_in(client: TestClient, username="teacher01"):
    response = client.post("/api/auth/login", json={"username": username, "password": "chemai123"})
    assert response.status_code == 200
    return response.json()["data"]


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def auth(client, username="teacher01"):
    return bearer(sign_in(client, username)["access_token"])
