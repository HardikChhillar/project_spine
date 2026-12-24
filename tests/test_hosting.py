import importlib

import pytest
from fastapi.testclient import TestClient

import backend.main

WHO = {"username": "owner", "name": "Owner", "password": "password-1"}


@pytest.fixture
def hosted(tmp_path, monkeypatch):
    monkeypatch.setenv("BUILD_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("RENDER_EXTERNAL_HOSTNAME", "spine.onrender.com")
    monkeypatch.setenv("SPINE_SETUP_CODE", "right-code")
    app = importlib.reload(backend.main).app
    with TestClient(app, base_url="https://spine.onrender.com", headers={"x-app": "1"}) as c:
        yield c
    monkeypatch.undo()
    importlib.reload(backend.main)


def test_only_the_hosts_own_address_is_answered(hosted):
    assert hosted.get("/api/health").status_code == 200
    assert hosted.get("/api/health", headers={"host": "other.example"}).status_code == 400


def test_owner_needs_the_code_and_a_secure_cookie(hosted):
    assert hosted.get("/api/auth/status").json()["needs_code"] is True
    assert hosted.post("/api/auth/setup", json=WHO).status_code == 403
    assert hosted.post("/api/auth/setup", json={**WHO, "code": "wrong"}).status_code == 403
    made = hosted.post("/api/auth/setup", json={**WHO, "code": "right-code"})
    assert made.status_code == 200 and "secure" in made.headers["set-cookie"].lower()
    assert hosted.get("/api/auth/status").json()["user"]["role"] == "owner"


def test_no_code_set_means_no_owner(hosted, monkeypatch):
    monkeypatch.delenv("SPINE_SETUP_CODE")
    assert hosted.post("/api/auth/setup", json=WHO).status_code == 503
