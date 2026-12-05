"""
Pluggable EmbeddingProvider interface for DataSpeakAI (CE-2.1-A-T03).

Keeps LocalMiniLMProvider (all-MiniLM-L6-v2) as the $0 / 4GB-RAM-safe default
while allowing optional Gemini or OpenAI embedding providers keyed by model_name.
"""

from __future__ import annotations

import os
import threading
from abc import ABC, abstractmethod
from typing import Dict, List, Optional

import requests
from langchain_core.embeddings import Embeddings

DEFAULT_EMBEDDING_PROVIDER = "local_minilm"
DEFAULT_LOCAL_MODEL = "all-MiniLM-L6-v2"
DEFAULT_GEMINI_MODEL = "text-embedding-004"
DEFAULT_OPENAI_MODEL = "text-embedding-3-small"

_local_lock = threading.RLock()
_local_instances: Dict[str, "LocalMiniLMProvider"] = {}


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
        payload = {"content": {"parts": [{"text": text or ""}]}}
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
        return [float(x) for x in values]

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
                {"model": model_ref, "content": {"parts": [{"text": t or ""}]}}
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
            all_vectors.extend([[float(x) for x in item.get("values", [])] for item in embeddings])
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
        return [[float(x) for x in item.get("embedding", [])] for item in data_sorted]

    def embed_query(self, text: str) -> List[float]:
        vectors = self.embed_documents([text or ""])
        if not vectors:
            raise RuntimeError("OpenAI embeddings response returned empty vector")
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
    return DEFAULT_LOCAL_MODEL


def get_embedding_provider(
    provider_name: Optional[str] = None,
    model_name: Optional[str] = None,
    force_reload: bool = False,
) -> EmbeddingProvider:
    prov = (provider_name or get_active_embedding_provider_name()).strip().lower()
    resolved_model = (model_name or get_active_embedding_model_name(prov)).strip()

    if prov in ("local", "local_minilm", "huggingface", "minilm"):
        if force_reload:
            return LocalMiniLMProvider(model_name=resolved_model)
        with _local_lock:
            inst = _local_instances.get(resolved_model)
            if inst is None:
                inst = LocalMiniLMProvider(model_name=resolved_model)
                _local_instances[resolved_model] = inst
            return inst
    if prov == "gemini":
        return GeminiEmbeddingProvider(model_name=resolved_model)
    if prov == "openai":
        return OpenAIEmbeddingProvider(model_name=resolved_model)
    raise ValueError(f"Unsupported EMBEDDING_PROVIDER: {prov!r}")
