"""Pluggable pgvector HNSW backend with parameterized ACL array overlap filtering (SI-5.1-B-T02 Option A)."""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional, Sequence, Set

from sqlalchemy import text
from sqlalchemy.orm import Session


def get_vector_store_backend() -> str:
    return (os.getenv("VECTOR_STORE_BACKEND", "faiss") or "faiss").strip().lower()


class PgVectorAclBackend:
    """Parameterized pgvector HNSW search enforcing tenant isolation and ACL overlap in SQL.

    Activated when ``VECTOR_STORE_BACKEND=pgvector`` on external Postgres VPC deployments.
    Empty ``caller_principals`` always fails closed (returns ``[]`` with zero DB hits).
    """

    @staticmethod
    def build_search_sql(
        *,
        has_allowed_doc_ids: bool = False,
    ) -> str:
        doc_filter = "AND d.id = ANY(CAST(:allowed_doc_ids AS int[]))" if has_allowed_doc_ids else ""
        return (
            "SELECT c.id AS chunk_id, c.document_id, c.content, c.page_number, "
            "c.content_type, c.parent_chunk_id, c.hierarchy_level, "
            "c.acl_principals_json, "
            "1.0 - (c.embedding <=> CAST(:qvec AS vector)) AS score "
            "FROM document_chunks c "
            "JOIN documents d ON d.id = c.document_id "
            "WHERE d.tenant_id = :tenant_id "
            "AND d.is_deleted = FALSE "
            "AND d.status = 'Completed' "
            "AND c.acl_principals && CAST(:principals AS text[]) "
            f"{doc_filter} "
            "ORDER BY c.embedding <=> CAST(:qvec AS vector) "
            "LIMIT :top_k"
        )

    def search(
        self,
        db: Session,
        *,
        tenant_id: int,
        query_embedding: Sequence[float],
        caller_principals: Set[str],
        top_k: int = 5,
        allowed_document_ids: Optional[Set[int]] = None,
    ) -> List[Dict[str, Any]]:
        if not caller_principals:
            return []
        if allowed_document_ids is not None and len(allowed_document_ids) == 0:
            return []

        has_doc_filter = allowed_document_ids is not None
        sql = text(self.build_search_sql(has_allowed_doc_ids=has_doc_filter))
        params: Dict[str, Any] = {
            "tenant_id": int(tenant_id),
            "principals": sorted(caller_principals),
            "qvec": json.dumps([float(v) for v in query_embedding]),
            "top_k": max(1, int(top_k)),
        }
        if has_doc_filter:
            params["allowed_doc_ids"] = sorted(int(d) for d in (allowed_document_ids or set()))

        rows = db.execute(sql, params).mappings().all()
        results: List[Dict[str, Any]] = []
        for row in rows:
            results.append(
                {
                    "content": row["content"],
                    "metadata": {
                        "chunk_id": row["chunk_id"],
                        "document_id": row["document_id"],
                        "page_number": row.get("page_number"),
                        "content_type": row.get("content_type"),
                        "parent_chunk_id": row.get("parent_chunk_id"),
                        "hierarchy_level": row.get("hierarchy_level"),
                        "acl_principals": row.get("acl_principals_json"),
                    },
                    "score": float(row.get("score") or 0.0),
                }
            )
        return results
