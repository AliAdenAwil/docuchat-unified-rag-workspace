from fastapi.testclient import TestClient

from backend.app.main import app


import pytest


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)
