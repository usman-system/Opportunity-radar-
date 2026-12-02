from starlette.testclient import TestClient

from src.app import create_app
from src.store import init_db


def test_openapi_docs_enabled_in_development(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    client = TestClient(create_app())

    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200
    openapi_resp = client.get("/openapi.json")
    assert openapi_resp.status_code == 200
    assert "openapi" in openapi_resp.json()


def test_openapi_docs_enabled_when_environment_unset(monkeypatch):
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    client = TestClient(create_app())

    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_openapi_docs_disabled_in_production(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    client = TestClient(create_app())

    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_public_homepage_works_when_openapi_disabled_in_production(tmp_path, monkeypatch):
    db_file = str(tmp_path / "prod_openapi.db")
    init_db(db_file).close()
    monkeypatch.setenv("OPPORTUNITY_RADAR_DB", db_file)
    monkeypatch.setenv("ENVIRONMENT", "production")

    client = TestClient(create_app())
    assert client.get("/").status_code == 200
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404
