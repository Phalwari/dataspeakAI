import jwt
from fastapi.testclient import TestClient

from auth import (
    ALGORITHM,
    SECRET_KEY,
    create_access_token,
    get_password_hash,
    verify_password,
)
from main import app

client = TestClient(app)


def test_password_hash_and_verify():
    raw = "StrongPassword123!"
    hashed = get_password_hash(raw)
    assert hashed != raw
    assert verify_password(raw, hashed) is True
    assert verify_password("WrongPassword", hashed) is False


def test_create_access_token_roundtrip():
    token = create_access_token({"sub": "user@example.com", "tenant_id": 42})
    decoded = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    assert decoded["sub"] == "user@example.com"
    assert decoded["tenant_id"] == 42
    assert "exp" in decoded


def test_root_endpoint():
    response = client.get("/")
    assert response.status_code == 200


def test_llm_metrics_requires_auth():
    response = client.get("/api/system/llm-metrics")
    assert response.status_code == 401
