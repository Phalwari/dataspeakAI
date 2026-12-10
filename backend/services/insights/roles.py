"""Deterministic column roles with confidence and explainable, value-free evidence."""

from __future__ import annotations

import re
from dataclasses import dataclass
from services.insights.catalog import Column
from services.insights.profiling import ColumnProfile


ROLE_RULES_VERSION = "3"
_PII_NAME = re.compile(
    r"(^|_)(email|e_mail|phone|mobile|fax|ssn|password|passwd|token|secret|"
    r"address|first_name|last_name|full_name|customer_name|person_name|contact_name|"
    r"dob|birth_date|home_phone)(_|$)",
    re.IGNORECASE,
)
_RATE_NAME = re.compile(r"(^|_)(rate|ratio|percent|percentage|pct)(_|$)", re.IGNORECASE)
_DATE_NAME = re.compile(
    r"(^|_)(date|time|timestamp|datetime|dt|created|updated|modified|period|at|on)(_|$)",
    re.IGNORECASE,
)
_ID_NAME = re.compile(r"(^|_)(id|key|uuid|guid|ref|fk|pk)(_|$)", re.IGNORECASE)
_PRICE_NAME = re.compile(r"(^|_)(unit_price|price_per|price|list_price|unit_cost)(_|$)", re.IGNORECASE)
_QUANTITY_NAME = re.compile(r"(^|_)(qty|quantity|units)(_|$)", re.IGNORECASE)
# Money that is real but is not income: never the "revenue" headline.
_NON_REVENUE_MONEY = {
    "salary", "payroll", "cost", "costs", "fee", "fees", "balance", "expense", "expenses",
    "debt", "discount", "tax", "taxes", "refund", "refunds", "refunded", "freight",
    "shipping", "budget", "target", "quota", "limit", "credit", "commission", "deposit",
    "profit", "margin", "spend", "spent", "wage", "wages", "bonus", "fine", "penalty",
}
_MONEY_TERMS = {
    "amount", "revenue", "sales", "sale", "price", "subtotal", "gross", "net", "total",
    "grand", "income", "payment", "paid", "spend", "spent", "charge", "charges",
    "billing", "billed", "invoice", "mrr", "arr", "ltv", "due", "value", *(_NON_REVENUE_MONEY - {"limit"}),
}
_MONEY_MODIFIERS = {"total", "gross", "net", "grand"}
_REVENUE_TERMS = {
    "revenue", "sales", "sale", "amount", "subtotal", "gross", "net", "total", "grand",
    "income", "payment", "paid", "charge", "billed", "mrr", "arr", "due",
}
_COUNT_NOUNS = {
    "orders", "order", "count", "counts", "items", "item", "units", "unit", "qty", "quantity",
    "visits", "users", "customers", "clicks", "views", "sessions", "tickets", "calls",
    "patients", "events", "transactions", "seats", "licenses", "lines",
}
# Numbers that identify or locate something: never summed or averaged.
_CODE_TOKENS = {
    "year", "yr", "zip", "zipcode", "postal", "postcode", "lat", "latitude", "lon", "lng",
    "longitude", "code", "number", "num", "no", "version", "phone", "fax", "ext",
    "extension", "seq", "sequence", "position", "sort", "ordinal", "index", "idx", "port",
    "month", "week", "day", "hour", "quarter",
}
# Scores and attributes: averaged, never summed.
_STATUS_LIKE_TOKENS = {
    "status", "state", "stage", "type", "kind", "flag", "exists", "enabled", "active",
    "deleted", "visible", "is", "has", "bool", "boolean",
}
_ATTRIBUTE_TOKENS = {
    "score", "rating", "rank", "ranking", "level", "grade", "stars", "nps", "age",
    "satisfaction", "temperature", "temp", "priority", "severity", "tier", "percentile",
}
# Date columns that name a business event (preferred) or a later lifecycle step (demoted).
_EVENT_DATE_TOKENS = {
    "order", "ordered", "invoice", "invoiced", "transaction", "txn", "created", "creation",
    "released", "release", "published", "publish",
    "payment", "paid", "purchase", "purchased", "sale", "sold", "booking", "booked", "placed",
    "posted", "issued", "signup", "registered", "registration", "event", "visit", "admission",
    "admitted", "appointment", "encounter", "service", "billing", "billed", "start", "started",
    "opened", "submitted", "received", "recorded", "occurred", "activity",
}
_LOW_DATE_STEMS = ("updated", "modified", "deleted", "synced", "expire", "refreshed")
_LOW_DATE_TOKENS = {
    "updated", "modified", "deleted", "required", "due", "shipped", "ship", "delivered",
    "delivery", "expiry", "expires", "expiration", "expired", "end", "ended", "closed",
    "last", "cancelled", "canceled", "archived", "birth", "dob", "hire", "hired",
    "synced", "sync", "imported", "loaded", "etl", "refreshed",
}
# Text columns that carry labels or prose: never treated as a low-cardinality category.
_NON_CATEGORY_TEXT = {
    "name", "names", "description", "desc", "comment", "comments", "notes", "note",
    "address", "url", "uri", "path", "summary", "message", "body", "text", "remarks",
    "subject", "content", "details", "picture", "photo", "image", "homepage",
}
_LABEL_TOKENS = {"name", "title", "label", "description", "desc"}


@dataclass(frozen=True)
class ColumnRole:
    role: str
    confidence: float
    evidence: tuple[str, ...]
    measure_kind: str | None = None
    revenue_candidate: bool = False


def normalize_name(name: str) -> str:
    """`UnitPrice` -> `unit_price`, `orderDate` -> `order_date`, `HTTPStatus` -> `http_status`."""
    spaced = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", str(name))
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", spaced)
    return re.sub(r"[^a-z0-9]+", "_", spaced.casefold()).strip("_")


def _tokens(name: str) -> set[str]:
    return {part for part in normalize_name(name).split("_") if part}


def _numeric_type(declared_type: str) -> bool:
    normalized = declared_type.casefold()
    return any(token in normalized for token in (
        "int", "numeric", "decimal", "number", "real", "float", "double", "money",
    ))


def _integer_type(declared_type: str) -> bool:
    return bool(re.search(
        r"\b(smallint|integer|int|bigint|tinyint|mediumint|serial|bigserial|int\d)\b",
        declared_type.casefold(),
    ))


def _text_type(declared_type: str) -> bool:
    normalized = declared_type.casefold()
    return any(token in normalized for token in ("char", "text", "string", "clob", "enum"))


def _date_type(declared_type: str) -> bool:
    normalized = declared_type.casefold()
    return "date" in normalized or "time" in normalized


def _is_numeric(column: Column, profile: ColumnProfile) -> bool:
    if _numeric_type(column.declared_type):
        return profile.sample_count == 0 or profile.numeric_parse_rate >= 0.8
    # SQLite allows untyped columns (views, CREATE TABLE AS); trust consistent samples.
    return (
        not column.declared_type.strip() or column.declared_type.upper() == "UNKNOWN"
    ) and profile.sample_count > 0 and profile.numeric_parse_rate >= 0.95


def date_preference(name: str) -> int:
    """2 = business event date, 1 = neutral, 0 = later lifecycle/audit timestamp."""
    tokens = _tokens(name)
    if tokens & _LOW_DATE_TOKENS:
        return 0
    # All-lowercase names glue words together (`lastupdated`, `datemodified`).
    if any(stem in token for token in tokens for stem in _LOW_DATE_STEMS):
        return 0
    if tokens & _EVENT_DATE_TOKENS:
        return 2
    return 1


def _money_role(tokens: set[str], name: str) -> ColumnRole:
    normalized = normalize_name(name).split("_")
    last = normalized[-1] if normalized else ""
    # `total_orders` counts orders; `order_total` is money. The final noun decides.
    # Modifiers alone are not money: `total_matches` and `net_weight` measure the
    # final noun, so only count them when no real money word is present.
    real_money = tokens & (_MONEY_TERMS - _MONEY_MODIFIERS)
    count_like = last in _COUNT_NOUNS or (
        not real_money and last not in _MONEY_MODIFIERS and last not in _MONEY_TERMS
    )
    revenue_signal = (
        not count_like
        and bool(tokens & _REVENUE_TERMS)
        and not bool(tokens & _NON_REVENUE_MONEY)
    )
    return ColumnRole(
        "additive_measure", 0.84,
        ("numeric declared type", "additive name evidence"),
        measure_kind="count" if count_like else "money",
        revenue_candidate=revenue_signal,
    )


def classify_column(
    column: Column,
    profile: ColumnProfile,
    *,
    is_foreign_key: bool = False,
) -> ColumnRole:
    name = normalize_name(column.name)
    tokens = _tokens(column.name)
    declared = column.declared_type.casefold()
    if _PII_NAME.search(name) or profile.contains_email_like or profile.contains_phone_like:
        return ColumnRole("pii", 0.99, ("sensitive name or sampled value shape",))
    if any(token in declared for token in ("blob", "binary", "bytea", "large object", "image")):
        return ColumnRole("excluded", 0.99, ("non-analytical binary type",))

    if column.primary_key_position or is_foreign_key:
        key_kind = "primary-key metadata" if column.primary_key_position else "foreign-key metadata"
        return ColumnRole("identifier", 0.99, (key_kind,))

    # Key-like names win over money words: `sales_rep_id` is a reference, not sales.
    # The name alone is enough; without a profile (budget reached) `taxId` was summed as money.
    if _ID_NAME.search(name) and (
        _integer_type(column.declared_type) or _text_type(column.declared_type)
        or "uuid" in declared
    ):
        confidence = 0.85 if profile.distinct_ratio >= 0.20 else 0.75
        return ColumnRole(
            "identifier", confidence,
            ("key/reference-like token", "sample cardinality evidence"),
        )

    numeric = _is_numeric(column, profile)
    if numeric and _RATE_NAME.search(name):
        return ColumnRole("rate", 0.93, ("rate token", "non-additive role"), measure_kind="rate")

    if _date_type(column.declared_type) or (
        profile.sample_count > 0 and profile.date_parse_rate >= 0.8 and not numeric
    ):
        if _date_type(column.declared_type):
            base, evidence = 0.95, "declared date/time type"
        elif _DATE_NAME.search(name):
            base, evidence = 0.92, "date/time token with parseable values"
        else:
            base, evidence = 0.82, "sampled values are consistently date-parseable"
        preference = date_preference(column.name)
        confidence = {2: min(0.99, base + 0.03), 1: base, 0: max(0.80, base - 0.08)}[preference]
        label = {2: "business event date", 1: "date column", 0: "lifecycle/audit timestamp"}[preference]
        return ColumnRole("date", round(confidence, 2), (evidence, label))

    if numeric:
        if tokens & {"discount"} and not tokens & {"amount", "total", "value"}:
            # A discount fraction (0.05) is a rate, not money to add up.
            if profile.numeric_max is not None and profile.numeric_max <= 1.0:
                return ColumnRole("rate", 0.86, ("discount fraction",), measure_kind="rate")
        if _PRICE_NAME.search(name) and not tokens & {"total", "line", "extended", "subtotal"}:
            return ColumnRole("unit_price", 0.91, ("numeric values", "unit-price token"), measure_kind="money")
        if _QUANTITY_NAME.search(name):
            return ColumnRole("quantity", 0.91, ("numeric values", "quantity token"), measure_kind="count")
        if tokens & _MONEY_TERMS:
            return _money_role(tokens, column.name)
        if tokens & _CODE_TOKENS:
            return ColumnRole("attribute", 0.80, ("code or location number",), measure_kind="code")
        if tokens & _ATTRIBUTE_TOKENS:
            return ColumnRole("attribute", 0.82, ("score or attribute token",), measure_kind="average")
        if profile.sample_count and profile.distinct_count <= 2 and _integer_type(column.declared_type):
            return ColumnRole("flag", 0.80, ("two-valued integer",))
        if (
            _integer_type(column.declared_type)
            and profile.distinct_ratio >= 0.98
            and profile.sample_count >= 5
        ):
            return ColumnRole("identifier", 0.82, ("high distinct ratio", "numeric type"))
        if tokens & _COUNT_NOUNS:
            return ColumnRole(
                "additive_measure", 0.84, ("numeric values", "count noun"), measure_kind="count",
            )
        if tokens & _STATUS_LIKE_TOKENS:
            # Integer status/type/flag codes are labels for groups, never totals.
            return ColumnRole("attribute", 0.80, ("status or type code",), measure_kind="code")
        if not profile.sample_count:
            # No sampled values (profiling budget reached): a bare number is not
            # safe to add up without name evidence.
            return ColumnRole("attribute", 0.70, ("numeric type without sampled evidence",), measure_kind="code")
        return ColumnRole(
            "additive_measure", 0.80, ("numeric values without a money word",),
            measure_kind="neutral",
        )

    if _text_type(column.declared_type) and profile.sample_count:
        if profile.max_text_length > 256:
            return ColumnRole("free_text", 0.85, ("long text value",))

    if (
        _text_type(column.declared_type)
        and profile.distinct_count > 0 and profile.distinct_count <= 50
        and profile.lifecycle_value_ratio >= 0.80
    ):
        return ColumnRole("status", 0.88, ("sample matches configured lifecycle values", "low sampled cardinality"))
    if tokens & {"status", "state", "stage"} and _text_type(column.declared_type) and (
        profile.sample_count == 0 or profile.distinct_count <= 50
    ):
        return ColumnRole("status", 0.80, ("configured status column name",))

    if _text_type(column.declared_type) and profile.sample_count:
        label_like = bool(tokens & _LABEL_TOKENS)
        if not tokens & _NON_CATEGORY_TEXT:
            small_sample_category = profile.sample_count < 20 and profile.distinct_count <= 5
            sampled_category = profile.distinct_count <= 50 and (
                profile.distinct_ratio <= 0.3 or profile.distinct_count <= 12
            )
            if small_sample_category or sampled_category:
                return ColumnRole("categorical", 0.86, ("low sampled cardinality", "text type"))
        if label_like and profile.max_text_length <= 120:
            # A lookup table's name column labels a category when it is joined from a fact table.
            return ColumnRole("label", 0.80, ("name/title token", "short text"))
        return ColumnRole("free_text", 0.72, ("text type without confident dimension evidence",))
    if profile.sample_count == 0 and column.nullable:
        return ColumnRole("unknown", 0.0, ("no non-null sample evidence",))
    return ColumnRole("unknown", 0.0, ("insufficient role evidence",))


def classify_table_roles(
    columns: tuple[Column, ...], profiles: dict[str, ColumnProfile], foreign_key_columns: set[str] | None = None,
) -> dict[str, ColumnRole]:
    foreign_key_columns = foreign_key_columns or set()
    return {
        column.name: classify_column(
            column, profiles.get(column.name, ColumnProfile(0, 0, 0, 0, 0, 0, 0)),
            is_foreign_key=column.name in foreign_key_columns,
        )
        for column in columns
    }
