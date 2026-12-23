import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("BUILD_DATA_DIR", str(tmp_path))
    from backend.main import app
    with TestClient(app, headers={"x-app": "1"}):
        yield app


def client(app, username, password="password-1"):
    c = TestClient(app, headers={"x-app": "1"})
    assert c.post("/api/auth/login", json={"username": username, "password": password}).status_code == 200
    return c


@pytest.fixture
def people(app):
    owner = TestClient(app, headers={"x-app": "1"})
    assert owner.post("/api/auth/setup", json={"username": "owner", "name": "Owner", "password": "password-1"}).status_code == 200
    for role in ("engineer", "estimator", "viewer"):
        assert owner.post("/api/auth/team", json={"username": role, "name": role, "password": "password-1", "role": role}).status_code == 200
    return {"owner": owner, **{r: client(app, r) for r in ("engineer", "estimator", "viewer")}}
