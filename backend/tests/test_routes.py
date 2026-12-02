import pytest
from fastapi import HTTPException

from services.erd_service import validate_sqlite_path_security


def test_login_invalid_credentials_returns_401(client):
    response = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "wrong-password"},
    )
    assert response.status_code == 401


def test_databases_requires_auth(client):
    response = client.get("/api/databases")
    assert response.status_code == 401


def test_api_keys_requires_auth(client):
    response = client.get("/api/keys")
    assert response.status_code == 401


def test_validate_sqlite_path_rejects_traversal():
    with pytest.raises(HTTPException):
        validate_sqlite_path_security("../secret.db")
