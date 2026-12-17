"""HP2-4 Guided System Walkthrough persistence tests."""

import models
from auth import create_access_token, get_password_hash


def _seed_user(db, suffix: str):
    tenant = models.Tenant(name=f"HP2 Walkthrough Org {suffix}", plan="free", status="active")
    db.add(tenant)
    db.flush()
    user = models.User(
        email=f"walkthrough-{suffix}@dataspeak.test",
        hashed_password=get_password_hash("StrongPass123!"),
        full_name="HP2 Walkthrough User",
        role="Admin",
        is_active=True,
        is_verified=True,
        tenant_id=tenant.id,
        token_version=1,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token(
        {
            "sub": user.email,
            "user_id": user.id,
            "tenant_id": tenant.id,
            "role": user.role,
            "tv": user.token_version,
        }
    )
    return user, {"Authorization": f"Bearer {token}"}


def test_walkthrough_endpoint_requires_auth(isolated_app):
    res = isolated_app.patch("/api/users/me/walkthrough", json={"completed": True})
    assert res.status_code == 401


def test_walkthrough_complete_and_reset_roundtrip(isolated_app, isolated_db):
    user, headers = _seed_user(isolated_db, "roundtrip")

    me_initial = isolated_app.get("/api/auth/me", headers=headers)
    assert me_initial.status_code == 200
    assert me_initial.json()["walkthrough_completed_at"] is None

    complete_res = isolated_app.patch(
        "/api/users/me/walkthrough",
        json={"completed": True},
        headers=headers,
    )
    assert complete_res.status_code == 200
    completed_at = complete_res.json()["walkthrough_completed_at"]
    assert completed_at is not None

    isolated_db.refresh(user)
    assert user.walkthrough_completed_at is not None

    me_after = isolated_app.get("/api/auth/me", headers=headers)
    assert me_after.status_code == 200
    assert me_after.json()["walkthrough_completed_at"] == completed_at

    reset_res = isolated_app.patch(
        "/api/users/me/walkthrough",
        json={"completed": False},
        headers=headers,
    )
    assert reset_res.status_code == 200
    assert reset_res.json()["walkthrough_completed_at"] is None

    isolated_db.refresh(user)
    assert user.walkthrough_completed_at is None
