"""BYOK (Bring Your Own Key) credential vault tests for DataSpeakAI.

Adapted to DataSpeakAI's Integer primary keys, SQLAlchemy models, and Fernet
encryption service.
"""
from datetime import datetime
from unittest.mock import patch

import pytest
from sqlalchemy.orm import Session, sessionmaker

import models
from services.byok_service import (
    _provider_retry_seconds,
    create_credential,
    managed_usage_allowance,
    mask_credential,
    routing_credentials,
    usage_report,
)
from services.encryption_service import encryption_service


@pytest.fixture
def byok_user(isolated_db: Session) -> models.User:
    user = models.User(
        email="byok-test@dataspeak.local",
        hashed_password="not-used",
        full_name="BYOK Test",
        is_active=True,
        role="Admin",
    )
    isolated_db.add(user)
    isolated_db.commit()
    isolated_db.refresh(user)
    return user


@pytest.fixture
def fresh_session_local(isolated_db: Session):
    return sessionmaker(bind=isolated_db.get_bind())


def _mock_validation(valid: bool = True):
    return {
        "valid": valid,
        "provider": "groq",
        "available_models": ["test-model"],
        "model_count": 1,
    }


def test_key_is_encrypted_and_masked(byok_user, isolated_db: Session):
    raw_key = "gsk_enterprise_test_secret_123456"
    with patch("services.byok_service.validate_provider_key", return_value=_mock_validation()):
        row, result = create_credential(
            isolated_db,
            user_id=byok_user.id,
            provider="groq",
            label="Production Groq",
            secret=raw_key,
            priority=10,
            make_default=True,
        )
    masked = mask_credential(row)
    assert row.encrypted_secret != raw_key
    assert encryption_service.decrypt(row.encrypted_secret) == raw_key
    assert masked["masked_key"] == "••••••••3456"
    assert raw_key not in str(masked)
    assert result["model_count"] == 1


def test_provider_retry_windows_are_parsed_and_bounded():
    assert _provider_retry_seconds({"retry-after": "45"}) == 45
    assert _provider_retry_seconds({"x-ratelimit-reset-tokens": "1m30s"}) == 90
    assert _provider_retry_seconds({"retry-after": "999999"}) == 86400
    assert _provider_retry_seconds({}) == 60


def test_saved_byok_never_silently_falls_back_to_system_key(byok_user, fresh_session_local):
    with fresh_session_local() as db:
        with patch("services.byok_service.validate_provider_key", return_value=_mock_validation()):
            create_credential(
                db,
                user_id=byok_user.id,
                provider="groq",
                label="Primary",
                secret="gsk_customer_owned_key_1234",
                validate=True,
            )

    with patch("services.byok_service.SessionLocal", fresh_session_local), \
            patch.dict("os.environ", {"GROQ_API_KEY": "gsk_system_key"}, clear=False):
        routed = routing_credentials(byok_user.id, "groq")

    assert routed
    assert all(source == "byok" for _, source, _ in routed)
    assert "gsk_system_key" not in [secret for _, _, secret in routed]

    with patch("services.byok_service.SessionLocal", fresh_session_local), \
            patch.dict("os.environ", {"GEMINI_API_KEY": "AIza-system-key"}, clear=False):
        cross_provider = routing_credentials(byok_user.id, "gemini")
    assert cross_provider == []


def test_free_managed_allowance_is_enforced_per_distinct_request(byok_user, isolated_db: Session):
    isolated_db.query(models.LlmRequestUsage).filter_by(user_id=byok_user.id).delete()
    now = datetime.utcnow()
    for index in range(6):
        isolated_db.add(models.LlmRequestUsage(
            request_id=f"managed-{index}",
            user_id=byok_user.id,
            key_source="system",
            provider="groq",
            feature="test",
            status="success",
            total_tokens=10,
            created_at=now,
        ))
    isolated_db.commit()
    with patch.dict("os.environ", {"AI_FREE_DAILY_REQUEST_LIMIT": "5"}, clear=False):
        allowance = managed_usage_allowance(byok_user.id, isolated_db)
    assert allowance["allowed"] is False
    assert allowance["limit"] == 5
    assert allowance["used"] == 6
    assert allowance["remaining"] == 0


def test_usage_separates_rate_limit_window_from_account_balance(byok_user, isolated_db: Session):
    with patch("services.byok_service.validate_provider_key", return_value=_mock_validation()):
        row, _ = create_credential(
            isolated_db,
            user_id=byok_user.id,
            provider="groq",
            label="Quota Credential",
            secret="gsk_quota_key_1234",
            validate=True,
        )
    import uuid as uuid_mod
    isolated_db.add(models.LlmRequestUsage(
        request_id=f"quota-{uuid_mod.uuid4()}",
        user_id=byok_user.id,
        credential_id=row.id,
        key_source="byok",
        provider="groq",
        feature="test",
        status="success",
        total_tokens=25,
        rate_limit={
            "x-ratelimit-remaining-requests": "998",
            "x-ratelimit-remaining-tokens": "5975",
            "x-ratelimit-reset-tokens": "42s",
        },
        created_at=datetime.utcnow(),
    ))
    isolated_db.commit()
    report = usage_report(
        isolated_db, user_id=byok_user.id, credential_id=row.id, days=1
    )

    quota = report["by_key"][0]["provider_quota"]
    assert quota["reported"] is True
    assert quota["scope"] == "rate_limit_window"
    assert quota["remaining_tokens"] == "5975"
    assert quota["account_balance_reported"] is False
    assert quota["account_balance_remaining"] is None


def test_create_duplicate_credential_is_rejected(byok_user, isolated_db: Session):
    with patch("services.byok_service.validate_provider_key", return_value=_mock_validation()):
        create_credential(
            isolated_db,
            user_id=byok_user.id,
            provider="groq",
            label="First",
            secret="gsk_duplicate_key_1234",
            validate=True,
        )
    with patch("services.byok_service.validate_provider_key", return_value=_mock_validation()):
        with pytest.raises(ValueError, match="already saved"):
            create_credential(
                isolated_db,
                user_id=byok_user.id,
                provider="groq",
                label="Second",
                secret="gsk_duplicate_key_1234",
                validate=True,
            )


def test_routing_prefers_byok_over_system(byok_user, isolated_db: Session, fresh_session_local):
    with fresh_session_local() as db:
        with patch("services.byok_service.validate_provider_key", return_value=_mock_validation()):
            create_credential(
                db,
                user_id=byok_user.id,
                provider="groq",
                label="Customer Key",
                secret="gsk_customer_key_1234",
                validate=True,
            )

    with patch("services.byok_service.SessionLocal", fresh_session_local), \
            patch.dict("os.environ", {"GROQ_API_KEY": "gsk_system_key"}, clear=False):
        routed = routing_credentials(byok_user.id, "groq")
    secrets = [secret for _, _, secret in routed]
    assert "gsk_customer_key_1234" in secrets
    assert "gsk_system_key" not in secrets


def test_active_byok_key_serves_and_paused_key_falls_back_to_system(byok_user, fresh_session_local):
    """Active BYOK credential is routed first; pausing it reverts to platform keys."""
    from services.llm_generation_service import _key_meta, _resolve_key_entries

    with fresh_session_local() as db:
        with patch("services.byok_service.validate_provider_key", return_value=_mock_validation()):
            row, _ = create_credential(
                db,
                user_id=byok_user.id,
                provider="groq",
                label="Switchable",
                secret="gsk_switchable_byok_7777",
                validate=True,
            )
        credential_id = row.id

    with patch("services.byok_service.SessionLocal", fresh_session_local), \
            patch.dict("os.environ", {"GROQ_API_KEY": "gsk_system_fallback"}, clear=False):
        active_keys = _resolve_key_entries("groq", None, None, byok_user.id)
        assert active_keys == ["gsk_switchable_byok_7777"]
        assert _key_meta.get("gsk_switchable_byok_7777") == (credential_id, "byok")
        assert "gsk_system_fallback" not in active_keys

        with fresh_session_local() as db:
            db.get(models.LlmCredential, credential_id).status = "paused"
            db.commit()

        paused_keys = _resolve_key_entries("groq", None, None, byok_user.id)
        assert "gsk_switchable_byok_7777" not in paused_keys
        assert "gsk_system_fallback" in paused_keys
        assert _key_meta.get("gsk_system_fallback") == (None, "system")

        with fresh_session_local() as db:
            db.get(models.LlmCredential, credential_id).status = "active"
            db.commit()


def test_widget_traffic_resolves_to_tenant_credential_owner(byok_user, isolated_db: Session):
    """Anonymous widget traffic is attributed to the tenant's active BYOK owner."""
    from services.byok_service import resolve_tenant_billing_user

    tenant = models.Tenant(name="Widget BYOK Tenant")
    isolated_db.add(tenant)
    isolated_db.commit()
    isolated_db.refresh(tenant)

    byok_user.tenant_id = tenant.id
    isolated_db.commit()

    with patch("services.byok_service.validate_provider_key", return_value=_mock_validation()):
        create_credential(
            isolated_db,
            user_id=byok_user.id,
            provider="groq",
            label="Widget Tenant Key",
            secret="gsk_widget_tenant_1234",
            make_default=True,
        )

    assert resolve_tenant_billing_user(isolated_db, tenant.id) == byok_user.id


def test_widget_traffic_falls_back_to_tenant_owner(byok_user, isolated_db: Session):
    """Without a BYOK credential, widget traffic is attributed to the tenant owner."""
    from services.byok_service import resolve_tenant_billing_user

    tenant = models.Tenant(name="Widget Owner Tenant")
    isolated_db.add(tenant)
    isolated_db.commit()
    isolated_db.refresh(tenant)

    owner = models.User(
        email="widget-owner@dataspeak.local",
        hashed_password="not-used",
        full_name="Widget Owner",
        role="Admin",
        tenant_id=tenant.id,
    )
    isolated_db.add(owner)
    isolated_db.commit()
    isolated_db.refresh(owner)

    isolated_db.add(models.Membership(user_id=owner.id, tenant_id=tenant.id, is_owner=True))
    isolated_db.commit()

    assert resolve_tenant_billing_user(isolated_db, tenant.id) == owner.id


def test_widget_gemini_call_forwards_resolved_user(byok_user):
    """Widget LLM calls carry the resolved user so BYOK routing and metering see it."""
    from routers.widget import call_gemini_api

    captured = {}

    def fake_generate_sync(**kwargs):
        captured.update(kwargs)
        return "answer"

    with patch.dict("os.environ", {"PYTEST_CURRENT_TEST": ""}), \
            patch("services.llm_generation_service.llm_gateway.generate_sync", fake_generate_sync):
        call_gemini_api("hello", tenant_id=1, user_id=byok_user.id)

    assert captured.get("user_id") == byok_user.id
