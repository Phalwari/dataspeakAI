"""
Pluggable EmbeddingProvider interface for DataSpeakAI (CE-2.1-A-T03).

Keeps LocalMiniLMProvider (all-MiniLM-L6-v2) as the $0 / 4GB-RAM-safe default
while allowing optional Gemini or OpenAI embedding providers keyed by model_name.
"""

from __future__ import annotations

import math
import os
import threading
from abc import ABC, abstractmethod
from typing import Dict, List, Optional

import requests
from langchain_core.embeddings import Embeddings

DEFAULT_EMBEDDING_PROVIDER = "local_minilm"
DEFAULT_LOCAL_MODEL = "BAAI/bge-small-en-v1.5"
LEGACY_LOCAL_MODEL = "all-MiniLM-L6-v2"
DEFAULT_GEMINI_MODEL = "gemini-embedding-001"
DEFAULT_OPENAI_MODEL = "text-embedding-3-small"
SUPPORTED_LOCAL_ONNX_MODELS = (
    "BAAI/bge-small-en-v1.5",
    "Snowflake/snowflake-arctic-embed-s",
    "intfloat/multilingual-e5-small",
)

_FASTEMBED_MODEL_ALIASES = {
    "all-MiniLM-L6-v2": "sentence-transformers/all-MiniLM-L6-v2",
}

_BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

_local_lock = threading.RLock()
_local_instances: Dict[str, "EmbeddingProvider"] = {}


def _l2_normalize(vec: List[float]) -> List[float]:
    norm = math.sqrt(sum(float(x) * float(x) for x in vec))
    if norm <= 0.0:
        return [float(x) for x in vec]
    return [float(x) / norm for x in vec]


def _apply_query_prefix(model_name: str, text: str) -> str:
    lower = (model_name or "").lower()
    raw = text or ""
    if "bge-" in lower and not raw.startswith(_BGE_QUERY_PREFIX):
        return f"{_BGE_QUERY_PREFIX}{raw}"
    if "e5-" in lower and not raw.startswith("query: "):
        return f"query: {raw}"
    if "arctic-embed" in lower and not raw.startswith("Represent this sentence for searching relevant passages: "):
        return f"{_BGE_QUERY_PREFIX}{raw}"
    return raw


def _apply_document_prefix(model_name: str, text: str) -> str:
    lower = (model_name or "").lower()
    raw = text or ""
    if "e5-" in lower and not raw.startswith("passage: "):
        return f"passage: {raw}"
    return raw


class EmbeddingProvider(Embeddings, ABC):
    """Base interface compatible with LangChain FAISS vectorstores."""

    provider_name: str
    model_name: str

    @abstractmethod
    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        """Embed a batch of document texts."""

    @abstractmethod
    def embed_query(self, text: str) -> List[float]:
        """Embed a single query string."""


class OnnxFastEmbedProvider(EmbeddingProvider):
    """4 GB-safe ONNX INT8 local bi-encoder powered by fastembed (512 tokens, zero torch)."""

    provider_name = "onnx_int8"

    def __init__(self, model_name: str = DEFAULT_LOCAL_MODEL):
        self.model_name = (model_name or DEFAULT_LOCAL_MODEL).strip() or DEFAULT_LOCAL_MODEL
        self._model = None
        self._lock = threading.Lock()

    def _get_model(self):
        if self._model is None:
            with self._lock:
                if self._model is None:
                    from fastembed import TextEmbedding

                    resolved_fe_model = _FASTEMBED_MODEL_ALIASES.get(self.model_name, self.model_name)
                    self._model = TextEmbedding(model_name=resolved_fe_model)
        return self._model

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        prepared = [_apply_document_prefix(self.model_name, t) for t in texts]
        vectors = list(self._get_model().embed(prepared))
        return [_l2_normalize([float(x) for x in v]) for v in vectors]

    def embed_query(self, text: str) -> List[float]:
        prepared = _apply_query_prefix(self.model_name, text)
        vectors = list(self._get_model().embed([prepared]))
        if not vectors:
            raise RuntimeError("ONNX fastembed returned empty vector")
        return _l2_normalize([float(x) for x in vectors[0]])


class LocalMiniLMProvider(EmbeddingProvider):
    """Default $0 local SentenceTransformer/HuggingFace embedding provider."""

    provider_name = "local_minilm"

    def __init__(self, model_name: str = DEFAULT_LOCAL_MODEL):
        self.model_name = (model_name or DEFAULT_LOCAL_MODEL).strip() or DEFAULT_LOCAL_MODEL
        self._hf_model = None
        self._lock = threading.Lock()

    def _get_model(self):
        if self._hf_model is None:
            with self._lock:
                if self._hf_model is None:
                    try:
                        from langchain_huggingface import HuggingFaceEmbeddings
                    except ImportError:
                        from langchain_community.embeddings import HuggingFaceEmbeddings
                    self._hf_model = HuggingFaceEmbeddings(model_name=self.model_name)
        return self._hf_model

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return self._get_model().embed_documents(texts)

    def embed_query(self, text: str) -> List[float]:
        return self._get_model().embed_query(text)


class GeminiEmbeddingProvider(EmbeddingProvider):
    """Optional Google Gemini REST embedding provider."""

    provider_name = "gemini"

    def __init__(self, model_name: str = DEFAULT_GEMINI_MODEL, api_key: Optional[str] = None):
        self.model_name = (model_name or DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
        self._api_key = api_key

    def _require_key(self) -> str:
        key = (self._api_key or os.getenv("GEMINI_API_KEY") or "").strip()
        if not key:
            raise RuntimeError("GEMINI_API_KEY is required when EMBEDDING_PROVIDER=gemini")
        return key

    def embed_query(self, text: str) -> List[float]:
        api_key = self._require_key()
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model_name}:embedContent"
        )
        payload = {
            "content": {"parts": [{"text": text or ""}]},
            "taskType": "RETRIEVAL_QUERY",
        }
        try:
            resp = requests.post(
                url,
                json=payload,
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                timeout=30,
            )
            resp.raise_for_status()
        except requests.RequestException as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            raise RuntimeError(
                f"Gemini embedContent request failed (status={status_code or 'error'})"
            ) from None
        data = resp.json()
        values = data.get("embedding", {}).get("values")
        if not isinstance(values, list):
            raise RuntimeError("Gemini embedContent response missing embedding values")
        return _l2_normalize([float(x) for x in values])

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        api_key = self._require_key()
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model_name}:batchEmbedContents"
        )
        model_ref = f"models/{self.model_name}"
        all_vectors: List[List[float]] = []
        for start in range(0, len(texts), 100):
            batch = texts[start : start + 100]
            requests_body = [
                {
                    "model": model_ref,
                    "content": {"parts": [{"text": t or ""}]},
                    "taskType": "RETRIEVAL_DOCUMENT",
                }
                for t in batch
            ]
            try:
                resp = requests.post(
                    url,
                    json={"requests": requests_body},
                    headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                    timeout=60,
                )
                resp.raise_for_status()
            except requests.RequestException as exc:
                status_code = getattr(getattr(exc, "response", None), "status_code", None)
                raise RuntimeError(
                    f"Gemini batchEmbedContents request failed (status={status_code or 'error'})"
                ) from None
            data = resp.json()
            embeddings = data.get("embeddings") or []
            all_vectors.extend([_l2_normalize([float(x) for x in item.get("values", [])]) for item in embeddings])
        return all_vectors


class OpenAIEmbeddingProvider(EmbeddingProvider):
    """Optional OpenAI REST embedding provider."""

    provider_name = "openai"

    def __init__(self, model_name: str = DEFAULT_OPENAI_MODEL, api_key: Optional[str] = None):
        self.model_name = (model_name or DEFAULT_OPENAI_MODEL).strip() or DEFAULT_OPENAI_MODEL
        self._api_key = api_key

    def _require_key(self) -> str:
        key = (self._api_key or os.getenv("OPENAI_API_KEY") or "").strip()
        if not key:
            raise RuntimeError("OPENAI_API_KEY is required when EMBEDDING_PROVIDER=openai")
        return key

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        api_key = self._require_key()
        base_url = (os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        resp = requests.post(
            f"{base_url}/embeddings",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={"model": self.model_name, "input": texts},
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json().get("data") or []
        data_sorted = sorted(data, key=lambda item: item.get("index", 0))
        return [_l2_normalize([float(x) for x in item.get("embedding", [])]) for item in data_sorted]

    def embed_query(self, text: str) -> List[float]:
        vectors = self.embed_documents([text or ""])
        if not vectors:
            raise RuntimeError("OpenAI embeddings response returned empty vector")
        return vectors[0]


class AzureOpenAIEmbeddingProvider(EmbeddingProvider):
    """Per-tenant BYOK Azure OpenAI embedding provider (Matryoshka dimensions=512)."""

    provider_name = "azure_openai"

    def __init__(
        self,
        model_name: str = DEFAULT_OPENAI_MODEL,
        api_key: Optional[str] = None,
        endpoint: Optional[str] = None,
        dimensions: int = 512,
        api_version: str = "2024-06-01",
    ):
        self.model_name = (model_name or DEFAULT_OPENAI_MODEL).strip() or DEFAULT_OPENAI_MODEL
        self._api_key = api_key
        self.endpoint = (endpoint or os.getenv("AZURE_OPENAI_ENDPOINT") or "").rstrip("/")
        self.dimensions = int(dimensions or 512)
        self.api_version = api_version

    def _require_key_and_endpoint(self) -> tuple[str, str]:
        key = (self._api_key or os.getenv("AZURE_OPENAI_API_KEY") or "").strip()
        if not key or not self.endpoint:
            raise RuntimeError("Azure OpenAI endpoint and API key are required for Azure embeddings")
        return key, self.endpoint

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        api_key, endpoint = self._require_key_and_endpoint()
        url = f"{endpoint}/openai/deployments/{self.model_name}/embeddings?api-version={self.api_version}"
        resp = requests.post(
            url,
            headers={"api-key": api_key, "Content-Type": "application/json"},
            json={"input": texts, "dimensions": self.dimensions},
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json().get("data") or []
        data_sorted = sorted(data, key=lambda item: item.get("index", 0))
        return [_l2_normalize([float(x) for x in item.get("embedding", [])]) for item in data_sorted]

    def embed_query(self, text: str) -> List[float]:
        vectors = self.embed_documents([text or ""])
        if not vectors:
            raise RuntimeError("Azure OpenAI embeddings response returned empty vector")
        return vectors[0]


def get_active_embedding_provider_name() -> str:
    raw = (os.getenv("EMBEDDING_PROVIDER") or DEFAULT_EMBEDDING_PROVIDER).strip().lower()
    return raw or DEFAULT_EMBEDDING_PROVIDER


def get_active_embedding_model_name(provider_name: Optional[str] = None) -> str:
    explicit = (os.getenv("EMBEDDING_MODEL") or "").strip()
    if explicit:
        return explicit
    prov = (provider_name or get_active_embedding_provider_name()).strip().lower()
    if prov == "gemini":
        return DEFAULT_GEMINI_MODEL
    if prov == "openai":
        return DEFAULT_OPENAI_MODEL
    local_override = (os.getenv("DEFAULT_LOCAL_EMBEDDING_MODEL") or "").strip()
    if local_override:
        return local_override
    return DEFAULT_LOCAL_MODEL


def get_embedding_runtime_backend() -> str:
    raw = (os.getenv("EMBEDDING_RUNTIME_BACKEND") or "onnx_int8").strip().lower()
    return raw or "onnx_int8"


def get_embedding_provider(
    provider_name: Optional[str] = None,
    model_name: Optional[str] = None,
    force_reload: bool = False,
) -> EmbeddingProvider:
    prov = (provider_name or get_active_embedding_provider_name()).strip().lower()
    resolved_model = (model_name or get_active_embedding_model_name(prov)).strip()

    if prov in ("local", "local_minilm", "huggingface", "minilm", "onnx_int8"):
        backend = "onnx_int8" if prov == "onnx_int8" else get_embedding_runtime_backend()
        use_onnx = backend != "torch"
        cache_key = f"{backend}:{resolved_model}"
        cls = OnnxFastEmbedProvider if use_onnx else LocalMiniLMProvider
        if force_reload:
            return cls(model_name=resolved_model)
        with _local_lock:
            inst = _local_instances.get(cache_key)
            if inst is None:
                inst = cls(model_name=resolved_model)
                _local_instances[cache_key] = inst
            return inst
    if prov == "gemini":
        return GeminiEmbeddingProvider(model_name=resolved_model)
    if prov == "openai":
        return OpenAIEmbeddingProvider(model_name=resolved_model)
    if prov in ("azure", "azure_openai"):
        return AzureOpenAIEmbeddingProvider(model_name=resolved_model)
    raise ValueError(f"Unsupported EMBEDDING_PROVIDER: {prov!r}")


def resolve_tenant_embedding_provider(db, tenant_id: int) -> EmbeddingProvider:
    """Resolve per-tenant BYOK embedding provider from TenantSettings & tenant_llm_providers."""
    import crypto
    import models

    settings = (
        db.query(models.TenantSettings)
        .filter(models.TenantSettings.tenant_id == tenant_id)
        .first()
    )
    if settings is None or not settings.embedding_provider_override:
        return get_embedding_provider()

    override_prov = settings.embedding_provider_override.strip().lower()
    override_model = (settings.embedding_model_override or "").strip() or None
    dims = int(settings.embedding_dimensions or 512)

    if override_prov in ("azure", "azure_openai"):
        key_row = (
            db.query(models.TenantLLMProvider)
            .filter(
                models.TenantLLMProvider.tenant_id == tenant_id,
                models.TenantLLMProvider.user_id.is_(None),
                models.TenantLLMProvider.provider == "azure",
                models.TenantLLMProvider.is_enabled.is_(True),
                models.TenantLLMProvider.status == "active",
            )
            .order_by(models.TenantLLMProvider.priority.asc())
            .first()
        )
        if key_row is not None:
            api_key = crypto.decrypt_password(key_row.api_key_encrypted)
            return AzureOpenAIEmbeddingProvider(
                model_name=override_model or key_row.model or DEFAULT_OPENAI_MODEL,
                api_key=api_key,
                endpoint=key_row.base_url,
                dimensions=dims,
            )
        if settings.strict_privacy_mode:
            raise RuntimeError(
                f"Tenant {tenant_id} requires strict_privacy_mode Azure BYOK embedding key."
            )

    return get_embedding_provider(provider_name=override_prov, model_name=override_model)
