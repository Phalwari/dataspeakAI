"""
Track 1 Audit Remediation — RAG-04:
Private-by-default uploads, doc epoch bumping on publish/unpublish,
soft-deleted document rejection, active embedding model usage on reindex/delete,
retry parameter preservation, and duplicate filename versioning.
"""
from __future__ import annotations

import io
from unittest.mock import MagicMock, patch

import pytest

import models
from auth import create_access_token, get_password_hash


def _auth_header(user: models.User, tenant_id: int) -> dict[str, str]:
    token = create_access_token(
        {
            "sub": user.email,
            "user_id": user.id,
            "tenant_id": tenant_id,
            "tv": user.token_version,
        }
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "uploads").mkdir(exist_ok=True)
    (tmp_path / "vector_store").mkdir(exist_ok=True)
    return tmp_path


@pytest.fixture
def tenant_setup(isolated_db):
    tenant = models.Tenant(name="RAG04 Privacy Corp", industry="Software")
    isolated_db.add(tenant)
    isolated_db.flush()

    admin = models.User(
        email="admin@rag04.test",
        full_name="RAG04 Admin",
        hashed_password=get_password_hash("Pass123!"),
        role="Admin",
        is_active=True,
        is_verified=True,
        tenant_id=tenant.id,
    )
    isolated_db.add(admin)

    wk_enabled = models.WidgetKey(
        tenant_id=tenant.id,
        public_key="pk_live_rag04_enabled",
        name="Enabled Widget",
        allowed_origins=["http://localhost:5173"],
        enabled=True,
        allow_sql=False,
    )
    wk_disabled = models.WidgetKey(
        tenant_id=tenant.id,
        public_key="pk_live_rag04_disabled",
        name="Disabled Widget",
        allowed_origins=["http://localhost:5173"],
        enabled=False,
        allow_sql=False,
    )
    isolated_db.add_all([wk_enabled, wk_disabled])
    isolated_db.commit()
    isolated_db.refresh(admin)
    isolated_db.refresh(wk_enabled)
    isolated_db.refresh(wk_disabled)

    return {
        "tenant": tenant,
        "admin": admin,
        "headers": _auth_header(admin, tenant.id),
        "wk_enabled": wk_enabled,
        "wk_disabled": wk_disabled,
    }


def test_upload_is_private_by_default_and_explicit_publish_bumps_epoch(
    isolated_app, isolated_db, tenant_setup, workdir
):
    client = isolated_app
    headers = tenant_setup["headers"]
    tenant = tenant_setup["tenant"]
    wk_enabled = tenant_setup["wk_enabled"]

    with patch("routers.documents.process_document") as mock_proc, patch(
        "services.llm_cache_service.llm_cache.bump_tenant_doc_epoch"
    ) as mock_bump:
        # 1. Default upload (no publish_to_widgets) must be private: 0 WidgetKeyDocument rows
        res_private = client.post(
            "/api/documents/upload",
            headers=headers,
            files={"file": ("private_notes.txt", io.BytesIO(b"Confidential internal memo."), "text/plain")},
        )
        assert res_private.status_code == 200, res_private.text
        private_doc_id = res_private.json()["id"]
        assert (
            isolated_db.query(models.WidgetKeyDocument)
            .filter(models.WidgetKeyDocument.document_id == private_doc_id)
            .count()
            == 0
        )

        # 2. Explicit publish_to_widgets=true binds enabled WidgetKey rows only
        res_public = client.post(
            "/api/documents/upload",
            headers=headers,
            files={"file": ("public_faq.txt", io.BytesIO(b"Public support instructions."), "text/plain")},
            data={"publish_to_widgets": "true"},
        )
        assert res_public.status_code == 200, res_public.text
        public_doc_id = res_public.json()["id"]
        assocs = (
            isolated_db.query(models.WidgetKeyDocument)
            .filter(models.WidgetKeyDocument.document_id == public_doc_id)
            .all()
        )
        assert [a.widget_key_id for a in assocs] == [wk_enabled.id]
        assert mock_proc.call_count == 2

        # 3. Publishing via assign_widget_key_documents bumps tenant doc epoch
        mock_bump.reset_mock()
        res_assign = client.post(
            f"/api/keys/widget/{wk_enabled.id}/documents",
            headers=headers,
            json={"document_ids": [private_doc_id]},
        )
        assert res_assign.status_code == 200, res_assign.text
        mock_bump.assert_called_once_with(tenant.id)

        # 4. Soft-deleted documents must be rejected by assign_widget_key_documents
        deleted_doc = models.Document(
            tenant_id=tenant.id,
            name="deleted.txt",
            file_type="TXT",
            size=10,
            status="Deleted",
            is_deleted=True,
        )
        isolated_db.add(deleted_doc)
        isolated_db.commit()
        isolated_db.refresh(deleted_doc)

        mock_bump.reset_mock()
        res_deleted = client.post(
            f"/api/keys/widget/{wk_enabled.id}/documents",
            headers=headers,
            json={"document_ids": [deleted_doc.id]},
        )
        assert res_deleted.status_code == 400
        mock_bump.assert_not_called()

        # 5. Unpublishing a single document bumps tenant doc epoch
        mock_bump.reset_mock()
        res_unpub_one = client.delete(
            f"/api/keys/widget/{wk_enabled.id}/documents/{private_doc_id}",
            headers=headers,
        )
        assert res_unpub_one.status_code == 200, res_unpub_one.text
        mock_bump.assert_called_once_with(tenant.id)

        # 6. Unpublishing all documents bumps tenant doc epoch
        mock_bump.reset_mock()
        res_unpub_all = client.delete(
            f"/api/keys/widget/{wk_enabled.id}/documents",
            headers=headers,
        )
        assert res_unpub_all.status_code == 200, res_unpub_all.text
        mock_bump.assert_called_once_with(tenant.id)


def test_reindex_and_delete_use_active_embedding_model_and_retry_preserves_params(
    isolated_app, isolated_db, tenant_setup, workdir
):
    client = isolated_app
    from routers import documents as docs_router

    headers = tenant_setup["headers"]
    tenant = tenant_setup["tenant"]

    with patch("routers.documents.process_document") as mock_proc:
        # Upload v1 with custom chunking parameters
        res_v1 = client.post(
            "/api/documents/upload",
            headers=headers,
            files={"file": ("handbook.txt", io.BytesIO(b"First version of handbook content."), "text/plain")},
            data={"chunk_size": "768", "chunk_overlap": "96", "chunking_strategy": "sentence"},
        )
        assert res_v1.status_code == 200, res_v1.text
        v1 = res_v1.json()
        assert v1["version"] == 1

        # Duplicate filename upload increments version > 1
        res_v2 = client.post(
            "/api/documents/upload",
            headers=headers,
            files={"file": ("handbook.txt", io.BytesIO(b"Second version of handbook content."), "text/plain")},
            data={"chunk_size": "640", "chunk_overlap": "80", "chunking_strategy": "line"},
        )
        assert res_v2.status_code == 200, res_v2.text
        v2 = res_v2.json()
        assert v2["version"] > 1
        assert v2["version"] == 2

        # Retry preserves stored chunk_size / chunk_overlap / chunking_strategy
        mock_proc.reset_mock()
        res_retry = client.post(f"/api/documents/{v1['id']}/retry", headers=headers)
        assert res_retry.status_code == 200, res_retry.text
        assert mock_proc.call_count == 1
        retry_args = mock_proc.call_args[0]
        # process_document(doc.id, file_to_process, tenant_id, chunk_size, chunk_overlap, strategy)
        assert retry_args[3] == 768
        assert retry_args[4] == 96
        assert retry_args[5] == "sentence"

    # Verify _reembed_stored_chunks uses get_active_embedding_model_name()
    doc_for_reembed = isolated_db.query(models.Document).filter(models.Document.id == v1["id"]).first()
    doc_for_reembed.embedding_model = "stale-legacy-model"
    chunk = models.DocumentChunk(
        document_id=doc_for_reembed.id,
        content="Stored chunk text for re-embedding.",
        overlap_chars=0,
        chunk_index=0,
        page_number=1,
        content_type="text",
        hierarchy_level=1,
    )
    isolated_db.add(chunk)
    isolated_db.commit()

    captured_models = []

    class FakeGenMgr:
        def __init__(self, tenant_id, model_name):
            captured_models.append(("reembed", model_name))

        def build_and_publish_generation(self, **kwargs):
            return None

    with patch(
        "services.embedding_provider.get_active_embedding_model_name",
        return_value="active-test-embed-v2",
    ), patch("routers.documents._document_embeddings", return_value=MagicMock()) as mock_emb, patch(
        "search.generation_manager.IndexGenerationManager",
        FakeGenMgr,
    ):
        docs_router._reembed_stored_chunks(doc_for_reembed.id, tenant.id, db=isolated_db)

    mock_emb.assert_called_once_with("active-test-embed-v2")
    assert ("reembed", "active-test-embed-v2") in captured_models

    # Verify delete_document generation cleanup uses get_active_embedding_model_name()
    captured_delete_models = []

    class FakeDeleteGenMgr:
        def __init__(self, tenant_id, model_name):
            captured_delete_models.append(model_name)

        def build_and_publish_generation(self, **kwargs):
            return None

    with patch(
        "services.embedding_provider.get_active_embedding_model_name",
        return_value="active-test-embed-v3",
    ), patch("routers.documents._document_embeddings", return_value=MagicMock()) as mock_del_emb, patch(
        "routers.documents.resolve_tenant_vector_index_path",
        return_value=(str(workdir / "vector_store"), True),
    ), patch(
        "search.generation_manager.IndexGenerationManager",
        FakeDeleteGenMgr,
    ):
        res_del = client.delete(f"/api/documents/{v2['id']}", headers=headers)
        assert res_del.status_code == 200, res_del.text

    mock_del_emb.assert_called_once_with("active-test-embed-v3")
    assert captured_delete_models == ["active-test-embed-v3"]
