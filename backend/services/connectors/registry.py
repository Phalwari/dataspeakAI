"""Provider registry for pluggable SaaS connectors (FE-3)."""
from __future__ import annotations

from typing import Dict, List, Type

from services.connectors.base import BaseConnector


class ConnectorRegistry:
    """Case-insensitive registry mapping provider names to BaseConnector classes."""

    def __init__(self) -> None:
        self._providers: Dict[str, Type[BaseConnector]] = {}

    def register(self, provider: str, connector_cls: Type[BaseConnector]) -> None:
        key = (provider or "").strip().lower()
        if not key:
            raise ValueError("Provider name cannot be empty.")
        if not issubclass(connector_cls, BaseConnector):
            raise TypeError(f"{connector_cls!r} must inherit from BaseConnector.")
        self._providers[key] = connector_cls

    def get(self, provider: str) -> Type[BaseConnector]:
        key = (provider or "").strip().lower()
        if key not in self._providers:
            raise KeyError(f"Unknown connector provider: '{provider}'")
        return self._providers[key]

    def list_providers(self) -> List[str]:
        return sorted(self._providers.keys())


default_registry = ConnectorRegistry()
