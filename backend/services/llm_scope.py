"""Request-scoped LLM context (which organization and member a generation is for).

Route handlers call ``set_llm_scope(tenant_id, user_id)`` once; every LLM call made
while serving that request (SQL generation, summaries, synthesis) then routes
through the right AI-credential keys without each service threading tenant/user ids
through its signature. Sync handlers run in a worker thread, so the value lives in
that thread's context; ``LLMGateway.generate_sync`` copies it into its helper thread.
"""
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class LLMScope:
    tenant_id: Optional[int]
    user_id: Optional[int] = None


_current_scope: ContextVar[Optional[LLMScope]] = ContextVar("dataspeak_llm_scope", default=None)


def set_llm_scope(tenant_id: Optional[int], user_id: Optional[int] = None) -> None:
    """Bind the organization (and signed-in member, if any) for LLM calls in this context."""
    _current_scope.set(LLMScope(tenant_id=tenant_id, user_id=user_id))


def get_llm_scope() -> Optional[LLMScope]:
    return _current_scope.get()


def clear_llm_scope() -> None:
    _current_scope.set(None)
