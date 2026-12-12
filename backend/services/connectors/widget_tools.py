"""Deterministic widget connector tool router & 2-turn pending lookup state machine (FE-3)."""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

import models
from services.connectors.lookup_guard import LookupGuard, default_lookup_guard
from services.connectors.shopify_connector import ShopifyConnector, is_shopify_enabled
from services.connectors.warehouse import ConnectorWarehouseManager


EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
ORDER_NUM_RE = re.compile(r"(?:#|order(?:\s*(?:number|no|#))?\s*[:#]?\s*)(\d{3,10})\b", re.IGNORECASE)
PHONE_LAST4_RE = re.compile(r"(?<!\d)(\d{4})(?!\d)")
ORDER_INTENT_RE = re.compile(
    r"\b(?:where\s+is\s+my\s+order|check\s+my\s+order|track\s+(?:my\s+)?order|my\s+order\s+status|order\s+status|track\s+(?:my\s+)?(?:shipment|package)|where\s+is\s+my\s+(?:package|shipment))\b",
    re.IGNORECASE,
)
STOCK_INTENT_RE = re.compile(
    r"\b(?:in\s+stock|out\s+of\s+stock|stock\s+(?:level|check|of|for)|check\s+stock|inventory\s+(?:of|for|level)|available\s+(?:to\s+buy|in\s+stock|for\s+purchase|now)|how\s+many\s+.+\s+left|any\s+.+\s+left)\b",
    re.IGNORECASE,
)

LOCKED_MESSAGE = (
    "Too many unsuccessful verification attempts. For your security, order lookup is "
    "temporarily locked. Please try again in 15 minutes."
)
ASK_VERIFIER_TEMPLATE = (
    "I can look up order #{order_number} for you. To verify your identity, please share "
    "the email address on the order or the last 4 digits of your phone number."
)
ASK_BOTH_MESSAGE = (
    "I'd be happy to check your order status. Please share your order number (for example #1001) "
    "along with the email address or last 4 digits of the phone number used on the order."
)


@dataclass
class WidgetToolOutcome:
    handled: bool
    answer: str
    tool_name: str
    ok: bool


def _extract_verifier(
    text: str,
    *,
    exclude_order_number: Optional[str] = None,
    pending_turn: bool = False,
) -> Optional[str]:
    m_email = EMAIL_RE.search(text or "")
    if m_email:
        return m_email.group(0)
    # Remove explicit order number tokens so #1001 isn't mistaken for phone last-4
    cleaned = ORDER_NUM_RE.sub(" ", text or "")
    if exclude_order_number:
        cleaned = re.sub(rf"#?\b{re.escape(exclude_order_number)}\b", " ", cleaned)
    # On Turn 2, accept short replies, explicit phone cues, or polite replies with a 4-digit code;
    # avoid treating a 4-digit year in an unrelated topic-switch question as a phone suffix.
    if pending_turn:
        word_count = len(re.findall(r"[A-Za-z0-9]+", cleaned))
        has_phone_cue = bool(re.search(r"\b(phone|last\s*4|digits|ending|number|verify)\b", cleaned, re.IGNORECASE))
        is_polite_reply = bool(
            re.search(
                r"\b(sure|yes|yeah|yep|ok|okay|here|it\s+is|it's|its|mine\s+is|thanks|thank\s+you|please)\b",
                cleaned,
                re.IGNORECASE,
            )
            and "?" not in cleaned
            and not re.search(
                r"\b(policy|return|refund|shipping|price|cost|hours|warranty|year)\b",
                cleaned,
                re.IGNORECASE,
            )
        )
        if word_count > 4 and not has_phone_cue and not is_polite_reply:
            return None
    m_4 = PHONE_LAST4_RE.search(cleaned)
    if m_4:
        return m_4.group(1)
    # Also accept a full phone number (>= 7 digits) and take last 4
    digits_groups = re.findall(r"\b\d{7,15}\b", cleaned)
    if digits_groups:
        return digits_groups[0][-4:]
    return None


def _extract_stock_query(text: str) -> str:
    cleaned = re.sub(
        r"\b(is|are|do\s+you\s+have|any|in\s+stock|stock|available|availability|inventory|the|a|an|for|of|check|how\s+many)\b",
        " ",
        text or "",
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"[?!.,]+", " ", cleaned).strip()
    return re.sub(r"\s+", " ", cleaned)


def _phrase_with_llm(raw_message: str, user_query: str, tenant_id: int) -> str:
    """Optionally phrase masked tool output via llm_gateway; always fall back to raw_message."""
    try:
        from services.llm_generation_service import llm_gateway
        if os.getenv("PYTEST_CURRENT_TEST") and getattr(llm_gateway.generate_sync, "__func__", None) is not None:
            return raw_message
        prompt = (
            "Rewrite the verified store-support result below in 1-2 friendly, concise sentences. "
            "Do NOT invent any details, tracking links, or personal information not present in the result.\n\n"
            f"Customer question: {user_query}\n"
            f"Verified result: {raw_message}"
        )
        phrased = llm_gateway.generate_sync(
            prompt,
            tenant_id=tenant_id,
            purpose="widget_chat",
        )
        if isinstance(phrased, str) and phrased.strip():
            return phrased.strip()
    except Exception:
        pass
    return raw_message


def _active_shopify_installations(db: Session, tenant_id: int) -> List[models.ConnectorInstallation]:
    return (
        db.query(models.ConnectorInstallation)
        .filter(
            models.ConnectorInstallation.tenant_id == tenant_id,
            models.ConnectorInstallation.provider == "shopify",
            models.ConnectorInstallation.status == "active",
        )
        .order_by(models.ConnectorInstallation.id.asc())
        .all()
    )


def _set_pending_lookup(
    db: Session,
    conv: models.Conversation,
    order_number: Optional[str],
    *,
    awaiting_both: bool = False,
) -> None:
    state = dict(conv.context_state or {})
    if order_number is None and not awaiting_both:
        if "pending_order_lookup" in state:
            state.pop("pending_order_lookup", None)
            conv.context_state = state
            flag_modified(conv, "context_state")
            db.commit()
    else:
        state["pending_order_lookup"] = {
            "order_number": order_number or "",
            "awaiting": "order_and_verifier" if awaiting_both else "verifier",
            "created_at": time.time(),
        }
        conv.context_state = state
        flag_modified(conv, "context_state")
        db.commit()


def _execute_lookup_across_stores(
    db: Session,
    *,
    tenant_id: int,
    installations: List[models.ConnectorInstallation],
    widget_key_id: int,
    client_ip: str,
    session_id: str,
    order_number: str,
    verifier: str,
    guard: LookupGuard,
) -> tuple[bool, str]:
    if guard.is_locked(
        tenant_id=tenant_id,
        widget_key_id=widget_key_id,
        client_ip=client_ip,
        session_id=session_id,
        order_number=order_number,
    ):
        return False, LOCKED_MESSAGE

    wh_mgr = ConnectorWarehouseManager()
    last_failure_msg = (
        "I couldn't verify an order with that order number and email or phone number. "
        "Please double-check your details and try again."
    )
    for inst in installations:
        connector = ShopifyConnector(
            shop_domain=inst.external_account_id,
            warehouse_manager=wh_mgr,
            tenant_id=tenant_id,
            installation_id=inst.id,
        )
        res = connector.get_agent_tools()["lookup_order"](order_number, verifier)
        if res.ok:
            guard.reset_on_success(
                tenant_id=tenant_id,
                widget_key_id=widget_key_id,
                client_ip=client_ip,
                session_id=session_id,
                order_number=order_number,
            )
            return True, res.message
        last_failure_msg = res.message

    locked_now = guard.record_failure(
        db,
        tenant_id=tenant_id,
        widget_key_id=widget_key_id,
        client_ip=client_ip,
        session_id=session_id,
        order_number=order_number,
    )
    return False, LOCKED_MESSAGE if locked_now else last_failure_msg


def maybe_handle_widget_connector_tool(
    db: Session,
    *,
    tenant_id: int,
    widget_key: models.WidgetKey,
    conv: models.Conversation,
    user_query: str,
    client_ip: str,
    session_id: str,
    guard: LookupGuard = default_lookup_guard,
) -> Optional[WidgetToolOutcome]:
    """Deterministically route order-lookup and stock-check queries when widget connector tools are enabled."""
    if not getattr(widget_key, "allow_connector_tools", False) or not is_shopify_enabled():
        return None

    installations = _active_shopify_installations(db, tenant_id)
    if not installations:
        return None

    m_order_early = ORDER_NUM_RE.search(user_query or "")
    state = conv.context_state or {}
    pending = state.get("pending_order_lookup")
    if isinstance(pending, dict):
        created_at = float(pending.get("created_at") or 0)
        pending_order = str(pending.get("order_number") or "").strip().lstrip("#")
        awaiting = str(pending.get("awaiting") or "")
        # Turn 2 after order-number-less Turn 1 ("Where is my order?"): accept bare order # (and optional verifier)
        if not pending_order and awaiting == "order_and_verifier" and (time.time() - created_at) <= 900:
            q_low = (user_query or "").strip().lower()
            looks_like_topic_switch = bool(
                re.search(
                    r"\b(policy|policies|return|returns|refund|refunds|shipping|warranty|faq|price|pricing|discount|hours|support|email|contact|sla|uptime|plan|tier)\b",
                    q_low,
                )
                or (q_low.endswith("?") and not ORDER_INTENT_RE.search(q_low) and not m_order_early)
            )
            bare_digits = [] if looks_like_topic_switch else re.findall(r"\b(\d{4,10})\b", user_query or "")
            if bare_digits:
                cand_order = m_order_early.group(1) if m_order_early else bare_digits[0]
                cand_verifier = _extract_verifier(user_query, exclude_order_number=cand_order, pending_turn=True)
                if cand_verifier:
                    _set_pending_lookup(db, conv, None)
                    ok, msg = _execute_lookup_across_stores(
                        db,
                        tenant_id=tenant_id,
                        installations=installations,
                        widget_key_id=widget_key.id,
                        client_ip=client_ip,
                        session_id=session_id,
                        order_number=cand_order,
                        verifier=cand_verifier,
                        guard=guard,
                    )
                    answer = _phrase_with_llm(msg, user_query, tenant_id) if ok else msg
                    return WidgetToolOutcome(handled=True, answer=answer, tool_name="lookup_order", ok=ok)
                _set_pending_lookup(db, conv, cand_order)
                return WidgetToolOutcome(
                    handled=True,
                    answer=ASK_VERIFIER_TEMPLATE.format(order_number=cand_order),
                    tool_name="lookup_order",
                    ok=False,
                )
        # If the user supplied a different explicit order number on Turn 2, switch to the new order
        if (
            pending_order
            and (time.time() - created_at) <= 900
            and not (m_order_early and m_order_early.group(1) != pending_order)
        ):
            verifier = _extract_verifier(user_query, exclude_order_number=pending_order, pending_turn=True)
            if verifier:
                ok, msg = _execute_lookup_across_stores(
                    db,
                    tenant_id=tenant_id,
                    installations=installations,
                    widget_key_id=widget_key.id,
                    client_ip=client_ip,
                    session_id=session_id,
                    order_number=pending_order,
                    verifier=verifier,
                    guard=guard,
                )
                if ok or msg == LOCKED_MESSAGE:
                    _set_pending_lookup(db, conv, None)
                answer = _phrase_with_llm(msg, user_query, tenant_id) if ok else msg
                return WidgetToolOutcome(handled=True, answer=answer, tool_name="lookup_order", ok=ok)
        # Topic switch, new order number, or expired pending state -> clear without counting a strike
        _set_pending_lookup(db, conv, None)

    m_order = ORDER_NUM_RE.search(user_query or "")
    order_number = m_order.group(1) if m_order else None
    verifier = _extract_verifier(user_query, exclude_order_number=order_number)

    if order_number or ORDER_INTENT_RE.search(user_query or ""):
        if order_number and verifier:
            ok, msg = _execute_lookup_across_stores(
                db,
                tenant_id=tenant_id,
                installations=installations,
                widget_key_id=widget_key.id,
                client_ip=client_ip,
                session_id=session_id,
                order_number=order_number,
                verifier=verifier,
                guard=guard,
            )
            answer = _phrase_with_llm(msg, user_query, tenant_id) if ok else msg
            return WidgetToolOutcome(handled=True, answer=answer, tool_name="lookup_order", ok=ok)

        if order_number and not verifier:
            _set_pending_lookup(db, conv, order_number)
            return WidgetToolOutcome(
                handled=True,
                answer=ASK_VERIFIER_TEMPLATE.format(order_number=order_number),
                tool_name="lookup_order",
                ok=False,
            )

        _set_pending_lookup(db, conv, None, awaiting_both=True)
        return WidgetToolOutcome(
            handled=True,
            answer=ASK_BOTH_MESSAGE,
            tool_name="lookup_order",
            ok=False,
        )

    if STOCK_INTENT_RE.search(user_query or ""):
        stock_q = _extract_stock_query(user_query)
        wh_mgr = ConnectorWarehouseManager()
        all_matches: List[str] = []
        for inst in installations:
            connector = ShopifyConnector(
                shop_domain=inst.external_account_id,
                warehouse_manager=wh_mgr,
                tenant_id=tenant_id,
                installation_id=inst.id,
            )
            res = connector.get_agent_tools()["check_product_stock"](stock_q or user_query)
            if res.ok and res.message:
                all_matches.append(res.message)
        if all_matches:
            combined = " | ".join(all_matches)
            return WidgetToolOutcome(
                handled=True,
                answer=_phrase_with_llm(combined, user_query, tenant_id),
                tool_name="check_product_stock",
                ok=True,
            )
        query_label = stock_q or user_query.strip()
        return WidgetToolOutcome(
            handled=True,
            answer=(
                f"I couldn't find any matching product or SKU in our catalog for \"{query_label}\". "
                "Please double-check the product name or SKU and try again."
            ),
            tool_name="check_product_stock",
            ok=False,
        )

    return None
