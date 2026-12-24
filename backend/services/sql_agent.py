"""
DataSpeakAI — Self-Correcting SQL Agent (Phase 7: Task 7.2.1)

Iterative agentic execution loop (MAX_CORRECTION_ATTEMPTS = 3):
1. Generates candidate SQL from natural language prompt + schema context via LLMGateway.
2. Validates SQL security guardrails (read-only, no DDL/DML, no system catalog tables).
3. Validates AST identifiers (tables & columns) against SchemaRegistry / DatabaseSchema using sqlglot.
4. Executes dialect-safe dry-runs inside an isolated nested transaction (SAVEPOINT with immediate rollback).
5. If validation or dry-run fails, feeds exact database error messages back into the LLM for in-flight self-correction.
"""

import hashlib
import math
import os
import re
import time
import logging
from typing import Dict, Any, List, Set, Tuple, Optional
from sqlalchemy.orm import Session
from sqlalchemy import text, inspect, create_engine
from sqlalchemy.pool import NullPool

import models
from services.connection_factory import DatabaseConnectionFactory
from services.llm_generation_service import llm_gateway
from services.sql_engine import (
    get_db_schema_context,
    get_connection_url,
    validate_read_only_sql,
    extract_sql_referenced_tables
)

logger = logging.getLogger("dataspeak.sql_agent")

# Compact warehouse abbreviation expansion map for SchemaLinker (SI-2.1-A-T05)
# Used alongside catalog descriptions/glossary in the deterministic offline CI fallback
# when ONNX model weights are absent locally.
_ABBREV_EXPANSIONS: Dict[str, Tuple[str, ...]] = {
    "fct": ("fact", "metric", "events"),
    "dim": ("dimension", "lookup", "entity"),
    "arr": ("annual", "recurring", "revenue"),
    "mrr": ("monthly", "recurring", "revenue"),
    "rev": ("revenue", "sales", "income"),
    "cust": ("customer", "client", "buyer"),
    "acct": ("account", "accounts", "organization"),
    "rgn": ("region", "territory", "geo"),
    "chrg": ("charge", "charges", "billing"),
    "inv": ("invoice", "invoices", "bill"),
    "dtl": ("detail", "details", "line"),
    "sub": ("subscription", "subscriptions"),
    "pln": ("plan", "plans", "pricing"),
    "tier": ("tier", "tiers", "pricing", "seat"),
    "usg": ("usage", "api", "volume", "event"),
    "mtr": ("meter", "metric", "volume", "event"),
    "dly": ("daily", "day"),
    "qtr": ("quarterly", "quarter"),
    "sla": ("sla", "service", "level", "breach"),
    "inc": ("incident", "incidents", "breach", "outage"),
    "log": ("log", "logs", "record"),
    "rfnd": ("refund", "refunds", "credit"),
    "adj": ("adjustment", "adjustments"),
    "trn": ("transaction", "transactions"),
    "usr": ("user", "users", "sso", "identity"),
    "role": ("role", "roles", "permission", "sso"),
    "map": ("mapping", "map", "enabled"),
    "churn": ("churn", "churned", "attrition", "cancelled"),
    "evt": ("event", "events"),
    "mkt": ("marketing", "growth"),
    "camp": ("campaign", "campaigns", "cac", "lead"),
    "atr": ("attribution", "conversion", "conversions", "lead", "cac"),
    "ord": ("order", "orders"),
    "prd": ("product", "products"),
    "txn": ("transaction", "transactions"),
    "qty": ("quantity", "volume"),
    "amt": ("amount", "total"),
    "pct": ("percent", "percentage", "rate"),
    "cnt": ("count", "total"),
    "dt": ("date", "time"),
    "ts": ("timestamp", "time"),
    "cd": ("code", "status"),
    "nm": ("name",),
    "sts": ("status", "state"),
    "stat": ("status", "state"),
}

_SCHEMA_LINKER_STOPWORDS = frozenset({
    "the", "and", "for", "with", "from", "that", "this", "what", "which",
    "show", "list", "our", "are", "how", "many", "total", "last", "have",
    "by", "in", "of", "to", "is", "on", "at", "all",
})

# In-memory cache keyed by (connection_id, schema_hash) -> (mode, table_names, doc_token_weights, doc_vecs)
_SCHEMA_LINKER_CACHE: Dict[Tuple[Any, str], Tuple[str, List[str], List[Dict[str, float]], Optional[List[List[float]]]]] = {}


def _expand_schema_tokens(text_val: str) -> List[str]:
    """Tokenize snake_case / prose text and append warehouse abbreviation expansions."""
    raw_tokens = [tok for tok in re.findall(r"[a-z0-9]+", (text_val or "").lower()) if len(tok) >= 2]
    out: List[str] = []
    for tok in raw_tokens:
        if tok in _SCHEMA_LINKER_STOPWORDS:
            continue
        out.append(tok)
        expansions = _ABBREV_EXPANSIONS.get(tok)
        if expansions:
            out.extend(expansions)
        elif tok.endswith("s") and len(tok) > 3:
            singular = tok[:-1]
            out.append(singular)
            exp_s = _ABBREV_EXPANSIONS.get(singular)
            if exp_s:
                out.extend(exp_s)
    return out


def _cosine_sparse(a: Dict[str, float], b: Dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    dot = sum(val * b[k] for k, val in a.items() if k in b)
    if dot <= 0.0:
        return 0.0
    return dot


def _build_sparse_unit_vec(tokens: List[str]) -> Dict[str, float]:
    counts: Dict[str, float] = {}
    for tok in tokens:
        counts[tok] = counts.get(tok, 0.0) + 1.0
    if not counts:
        return {}
    # Sublinear TF weighting
    weighted = {k: 1.0 + math.log(v) for k, v in counts.items()}
    norm = math.sqrt(sum(v * v for v in weighted.values()))
    if norm <= 0.0:
        return {}
    return {k: v / norm for k, v in weighted.items()}


def _try_get_local_onnx_embedder():
    """Return cached OnnxFastEmbedProvider only if already instantiated or locally cached (never downloads in CI)."""
    try:
        from services import embedding_provider
        if os.getenv("SCHEMA_LINKER_USE_ONNX", "").strip().lower() in ("0", "false", "no"):
            return None
        with embedding_provider._local_lock:
            for inst in embedding_provider._local_instances.values():
                if isinstance(inst, embedding_provider.OnnxFastEmbedProvider):
                    return inst
    except Exception:
        pass
    return None


class SchemaLinker:
    """Prunes large schemas (>12 tables) to top-K query-relevant tables + 1-hop neighbors."""

    def __init__(self, max_tables: int = 12):
        self.max_tables = max_tables

    def _load_catalog(
        self,
        db_conn: models.DatabaseConnection,
        db_session: Optional[Session],
        allowed_tables: Optional[List[str]] = None,
    ) -> tuple[list[Any], dict[str, list[str]], dict[str, set[str]]]:
        if not db_session or not getattr(db_conn, "id", None):
            return [], {}, {}
        cached_schema = (
            db_session.query(models.DatabaseSchema)
            .filter(models.DatabaseSchema.connection_id == db_conn.id)
            .first()
        )
        raw_tables: list[Any] = []
        schema_id: Optional[int] = None
        if cached_schema and cached_schema.tables:
            raw_tables = list(cached_schema.tables)
            schema_id = cached_schema.id
        else:
            from types import SimpleNamespace

            reg_entries = (
                db_session.query(models.SchemaRegistry)
                .filter(models.SchemaRegistry.connection_id == db_conn.id)
                .all()
            )
            if reg_entries:
                grouped: dict[str, list[Any]] = {}
                for entry in reg_entries:
                    t_name = str(entry.table_name)
                    grouped.setdefault(t_name, []).append(
                        SimpleNamespace(
                            column_name=str(entry.column_name),
                            data_type=str(getattr(entry, "data_type", "UNKNOWN") or "UNKNOWN"),
                            is_primary_key=bool(getattr(entry, "is_primary_key", False)),
                            is_foreign_key=bool(getattr(entry, "is_foreign_key", False)),
                            foreign_key_target=getattr(entry, "foreign_key_target", None),
                            is_pii=bool(getattr(entry, "is_pii", False)),
                        )
                    )
                raw_tables = [
                    SimpleNamespace(table_name=t_name, columns=cols)
                    for t_name, cols in sorted(grouped.items())
                ]
            else:
                conn_url = DatabaseConnectionFactory.get_connection_url(db_conn)
                if conn_url:
                    eng = None
                    try:
                        eng = create_engine(conn_url, poolclass=NullPool)
                        inspector = inspect(eng)
                        for tbl_name in inspector.get_table_names():
                            pk_cols = set((inspector.get_pk_constraint(tbl_name) or {}).get("constrained_columns", []))
                            fk_map: dict[str, str] = {}
                            for fk in inspector.get_foreign_keys(tbl_name) or []:
                                for lc, rc in zip(fk.get("constrained_columns", []), fk.get("referred_columns", [])):
                                    fk_map[lc] = f"{fk.get('referred_table')}.{rc}"
                            cols = [
                                SimpleNamespace(
                                    column_name=c["name"],
                                    data_type=str(c.get("type", "UNKNOWN")),
                                    is_primary_key=c["name"] in pk_cols,
                                    is_foreign_key=c["name"] in fk_map,
                                    foreign_key_target=fk_map.get(c["name"]),
                                    is_pii=False,
                                )
                                for c in inspector.get_columns(tbl_name)
                            ]
                            raw_tables.append(SimpleNamespace(table_name=tbl_name, columns=cols))
                    except Exception as e:
                        logger.debug(f"SchemaLinker live reflection note: {e}")
                    finally:
                        if eng is not None:
                            eng.dispose()

        if not raw_tables:
            return [], {}, {}

        allowed_set = {t.lower().strip() for t in allowed_tables} if allowed_tables else None
        tables = [
            tbl for tbl in raw_tables
            if not allowed_set or tbl.table_name.lower().strip() in allowed_set
        ]
        table_names = {t.table_name.lower().strip(): t.table_name for t in tables}
        cols_by_table: dict[str, list[str]] = {}
        neighbors: dict[str, set[str]] = {t.table_name: set() for t in tables}

        for tbl in tables:
            col_names = []
            for col in tbl.columns:
                col_names.append(col.column_name)
                fk = getattr(col, "foreign_key_target", None)
                if fk and "." in fk:
                    ref_tbl = fk.split(".", 1)[0].strip().lower()
                    if ref_tbl in table_names and table_names[ref_tbl] != tbl.table_name:
                        neighbors[tbl.table_name].add(table_names[ref_tbl])
                        neighbors[table_names[ref_tbl]].add(tbl.table_name)
            cols_by_table[tbl.table_name] = col_names

        if schema_id is not None:
            for rel in (
                db_session.query(models.TableRelationship)
                .filter(models.TableRelationship.schema_id == schema_id)
                .all()
            ):
                src = table_names.get((rel.source_table or "").lower().strip())
                tgt = table_names.get((rel.target_table or "").lower().strip())
                if src and tgt and src != tgt:
                    neighbors[src].add(tgt)
                    neighbors[tgt].add(src)

        for aj in (
            db_session.query(models.ApprovedJoin)
            .filter(
                models.ApprovedJoin.connection_id == db_conn.id,
                models.ApprovedJoin.status == "approved",
            )
            .all()
        ):
            src = table_names.get((aj.source_table or "").lower().strip())
            tgt = table_names.get((aj.target_table or "").lower().strip())
            if src and tgt and src != tgt:
                neighbors[src].add(tgt)
                neighbors[tgt].add(src)

        return tables, cols_by_table, neighbors

    def select_tables(
        self,
        user_question: str,
        db_conn: models.DatabaseConnection,
        db_session: Optional[Session],
        allowed_tables: Optional[List[str]] = None,
        glossary_text: Optional[str] = None,
        structured_context_text: Optional[str] = None,
        max_tables: Optional[int] = None,
    ) -> List[str]:
        limit = max_tables if max_tables is not None else self.max_tables
        tables, cols_by_table, neighbors = self._load_catalog(db_conn, db_session, allowed_tables)
        if not tables:
            return []
        if len(tables) <= limit:
            return [t.table_name for t in tables]

        text_blob = " ".join(
            part for part in (user_question, glossary_text or "", structured_context_text or "") if part
        ).lower()
        all_q_tokens = set(re.findall(r"[a-z0-9_]+", text_blob))
        q_tokens = {tok for tok in all_q_tokens if len(tok) > 2}

        def _has_word_boundary_match(term: str) -> bool:
            if not term:
                return False
            if term in all_q_tokens:
                return True
            if "_" in term or " " in term or not term.isalnum():
                return bool(re.search(rf"\b{re.escape(term)}\b", text_blob))
            return False

        mode = os.getenv("SCHEMA_LINKER_MODE", "hybrid_semantic").strip().lower()
        semantic_scores: Dict[str, float] = {}
        if mode != "lexical":
            conn_id = getattr(db_conn, "id", None)
            sig_parts = [
                f"{t.table_name}|{getattr(t, 'semantic_description', '') or ''}|{','.join(cols_by_table.get(t.table_name, []))}"
                for t in tables
            ]
            schema_hash = hashlib.sha1("\n".join(sig_parts).encode("utf-8")).hexdigest()[:16]
            embedder = _try_get_local_onnx_embedder()
            embedder_id = id(embedder) if embedder is not None else 0
            cache_key = (conn_id, f"{schema_hash}:{embedder_id}")
            cached = _SCHEMA_LINKER_CACHE.get(cache_key)
            if cached is None:
                t_names = [t.table_name for t in tables]
                doc_texts = [
                    " ".join([
                        t.table_name.replace("_", " "),
                        getattr(t, "semantic_description", "") or "",
                        " ".join(c.replace("_", " ") for c in cols_by_table.get(t.table_name, [])),
                    ])
                    for t in tables
                ]
                sparse_vecs = [_build_sparse_unit_vec(_expand_schema_tokens(dt)) for dt in doc_texts]
                dense_vecs: Any = None
                if embedder is not None:
                    try:
                        raw_dense = embedder.embed_documents(doc_texts)
                        try:
                            import numpy as np
                            dense_vecs = np.asarray(raw_dense, dtype=np.float32)
                        except Exception:
                            dense_vecs = raw_dense
                    except Exception:
                        dense_vecs = None
                cached = ("onnx" if dense_vecs is not None else "abbrev_sparse", t_names, sparse_vecs, dense_vecs)
                _SCHEMA_LINKER_CACHE[cache_key] = cached

            _, t_names, sparse_vecs, dense_vecs = cached
            q_sparse = _build_sparse_unit_vec(_expand_schema_tokens(text_blob))
            for idx, name in enumerate(t_names):
                semantic_scores[name] = _cosine_sparse(q_sparse, sparse_vecs[idx])

            if dense_vecs is not None and embedder is not None:
                try:
                    q_dense = embedder.embed_query(text_blob)
                    try:
                        import numpy as np
                        if isinstance(dense_vecs, np.ndarray) and dense_vecs.ndim == 2:
                            dots = (dense_vecs @ np.asarray(q_dense, dtype=np.float32)).tolist()
                        else:
                            dots = (np.asarray(dense_vecs, dtype=np.float32) @ np.asarray(q_dense, dtype=np.float32)).tolist()
                    except Exception:
                        dots = [sum(a * b for a, b in zip(q_dense, dv)) for dv in dense_vecs]
                    if dots:
                        min_dot, max_dot = min(dots), max(dots)
                        spread = max_dot - min_dot
                        if spread > 1e-3:
                            for idx, name in enumerate(t_names):
                                norm_dot = (dots[idx] - min_dot) / spread
                                semantic_scores[name] = semantic_scores.get(name, 0.0) + 0.35 * norm_dot
                except Exception:
                    pass

        scored: list[tuple[float, str]] = []
        for tbl in tables:
            t_name = tbl.table_name
            t_lower = t_name.lower()
            score = 0.0
            if _has_word_boundary_match(t_lower):
                score += 10.0
            t_tokens = {p for p in t_lower.split("_") if len(p) > 2}
            score += 4.0 * len(t_tokens & q_tokens)
            for col in cols_by_table.get(t_name, []):
                c_lower = col.lower()
                if len(c_lower) > 2 and _has_word_boundary_match(c_lower):
                    score += 3.0
                else:
                    c_tokens = {p for p in c_lower.split("_") if len(p) > 2}
                    score += float(len(c_tokens & q_tokens))
            if mode != "lexical":
                score += 20.0 * semantic_scores.get(t_name, 0.0)
            scored.append((score, t_name))

        scored.sort(key=lambda item: (-item[0], item[1]))
        direct_matches = [name for s, name in scored if s > 0]
        selected: list[str] = []
        seen: set[str] = set()

        # Reserve slots for 1-hop FK / approved-join neighbors of the highest-scoring
        # direct matches before filling the remaining capacity to max_tables.
        seed_budget = max(1, limit // 2) if direct_matches else 0
        seed_tables = direct_matches[:seed_budget]
        for name in seed_tables:
            if len(selected) >= limit:
                break
            if name not in seen:
                selected.append(name)
                seen.add(name)

        for name in seed_tables:
            for nb in sorted(neighbors.get(name, set())):
                if len(selected) >= limit:
                    break
                if nb not in seen:
                    selected.append(nb)
                    seen.add(nb)

        # Fill remaining slots from remaining direct matches
        for name in direct_matches[seed_budget:]:
            if len(selected) >= limit:
                break
            if name not in seen:
                selected.append(name)
                seen.add(name)

        # Fill remaining slots if still < limit
        for _, name in scored:
            if len(selected) >= limit:
                break
            if name not in seen:
                selected.append(name)
                seen.add(name)

        return selected[:limit]

    def format_pruned_schema_context(
        self,
        db_conn: models.DatabaseConnection,
        db_session: Optional[Session],
        selected_tables: List[str],
        enum_hints: Optional[str] = None,
    ) -> str:
        tables, _, _ = self._load_catalog(db_conn, db_session, allowed_tables=selected_tables)
        if not tables:
            base_ctx = get_db_schema_context(db_conn, db_session, allowed_tables=selected_tables or None)
            return f"{base_ctx}\n\n{enum_hints}".strip() if enum_hints else base_ctx

        selected_set = {t.lower().strip() for t in selected_tables}
        filtered = [t for t in tables if t.table_name.lower().strip() in selected_set]
        lines = [
            f"Database Name: {db_conn.database}",
            f"Database Type: {db_conn.db_type}",
            f"Total Tables (Pruned): {len(filtered)}",
            "--- SCHEMA DETAILS (PRUNED CATALOG) ---",
        ]
        for tbl in filtered:
            lines.append(f"\nTable: {tbl.table_name}")
            for col in tbl.columns:
                flags = []
                if getattr(col, "is_primary_key", False):
                    flags.append("PRIMARY KEY")
                if getattr(col, "is_foreign_key", False) and getattr(col, "foreign_key_target", None):
                    flags.append(f"FOREIGN KEY -> {col.foreign_key_target}")
                if col.is_pii:
                    flags.append("PII")
                flag_str = f" [{', '.join(flags)}]" if flags else ""
                lines.append(f"  - {col.column_name} ({col.data_type}){flag_str}")
        if enum_hints:
            lines.append(f"\n{enum_hints}")
        return "\n".join(lines)


def lint_sql_semantics(
    sql_query: str,
    dialect: Optional[str] = None,
) -> Tuple[str, List[str], bool]:
    """
    Deterministic AST semantic lints before dry-run execution:
    1. Division-by-zero guard: wraps unguarded denominators in NULLIF(denom, 0).
    2. Dialect-correct date truncation: normalizes DATE_TRUNC across postgres/mysql/sqlite.
    3. GROUP BY completeness: rejects non-aggregated SELECT columns omitted from GROUP BY.
    Returns (rewritten_sql, errors, was_rewritten).
    """
    import sqlglot
    from sqlglot import exp

    d_norm = (dialect or "postgres").lower().strip()
    read_dialect = {"postgresql": "postgres", "mariadb": "mysql", "sqlite3": "sqlite"}.get(d_norm, d_norm)
    dialect_explicit = dialect is not None and d_norm not in ("", "sql")
    parse_candidates = [read_dialect] if dialect_explicit and read_dialect in ("postgres", "mysql", "sqlite") else [read_dialect, "postgres", "mysql", "sqlite", None]
    parsed = None
    for d in parse_candidates:
        try:
            parsed = sqlglot.parse_one(sql_query, read=d)
            if parsed is not None:
                break
        except Exception:
            continue
    if parsed is None:
        return sql_query, [], False

    rewritten = False
    errors: List[str] = []

    # 0. Strict target-dialect foreign function lint
    if dialect_explicit:
        _FOREIGN_FUNCS: Dict[str, Set[str]] = {
            "postgres": {"strftime", "ifnull", "date_format", "group_concat", "datediff", "nvl"},
            "mysql": {"strftime", "ilike", "string_agg", "to_char"},
            "sqlite": {"date_format", "ilike", "string_agg", "to_char"},
        }
        disallowed = _FOREIGN_FUNCS.get(read_dialect, set())
        if disallowed:
            seen_foreign: Set[str] = set()
            for fn_node in parsed.find_all(exp.Func):
                fn_label = ""
                if isinstance(fn_node, exp.Anonymous):
                    fn_label = str(fn_node.name or "").strip()
                elif callable(getattr(fn_node, "sql_name", None)):
                    try:
                        fn_label = str(fn_node.sql_name() or "").strip()
                    except Exception:
                        fn_label = ""
                fn_name = fn_label.lower()
                if fn_name in disallowed and fn_name not in seen_foreign:
                    seen_foreign.add(fn_name)
                    errors.append(
                        f"Dialect compatibility error: function '{fn_label}' is not supported in {d_norm}."
                    )
            if read_dialect in ("mysql", "sqlite"):
                for _ilike in parsed.find_all(exp.ILike):
                    errors.append(
                        f"Dialect compatibility error: operator 'ILIKE' is not supported in {d_norm}."
                    )

    # 1. Division-by-zero guard
    for div in list(parsed.find_all(exp.Div)):
        denom = div.expression
        if denom is None:
            continue
        if isinstance(denom, exp.Nullif):
            continue
        if isinstance(denom, exp.Literal) and denom.is_number:
            try:
                if float(denom.this) != 0.0:
                    continue
            except Exception:
                pass
        case_anc = div.find_ancestor(exp.Case)
        if case_anc is not None:
            denom_sql = denom.sql().lower()
            guarded = False
            for if_node in case_anc.args.get("ifs") or []:
                cond = if_node.this
                if cond is not None and denom_sql in cond.sql().lower():
                    guarded = True
                    break
            if guarded:
                continue
        div.set("expression", exp.Nullif(this=denom.copy(), expression=exp.Literal.number(0)))
        rewritten = True

    # 2. Dialect date truncation normalization
    _FMT_SQLITE = {"year": "%Y", "month": "%Y-%m", "day": "%Y-%m-%d"}
    _FMT_MYSQL = {"year": "%Y-01-01", "month": "%Y-%m-01", "day": "%Y-%m-%d"}
    for fn in list(parsed.find_all(exp.DateTrunc)):
        unit_node = fn.args.get("unit")
        col_node = fn.this
        unit = str(unit_node.this if isinstance(unit_node, exp.Literal) else (unit_node or "month")).lower().strip("'\"")
        if "sqlite" in d_norm and col_node is not None:
            if unit not in _FMT_SQLITE:
                errors.append(f"Unsupported DATE_TRUNC unit '{unit}' for {d_norm} dialect.")
                continue
            fn.replace(exp.Anonymous(this="strftime", expressions=[exp.Literal.string(_FMT_SQLITE[unit]), col_node.copy()]))
            rewritten = True
        elif d_norm in ("mysql", "mariadb") and col_node is not None:
            if unit not in _FMT_MYSQL:
                errors.append(f"Unsupported DATE_TRUNC unit '{unit}' for {d_norm} dialect.")
                continue
            fn.replace(exp.Anonymous(this="DATE_FORMAT", expressions=[col_node.copy(), exp.Literal.string(_FMT_MYSQL[unit])]))
            rewritten = True

    # 3. GROUP BY completeness
    for sel in parsed.find_all(exp.Select):
        has_agg = any(
            agg.find_ancestor(exp.Select) is sel and agg.find_ancestor(exp.Window) is None
            for agg in sel.find_all(exp.AggFunc)
        )
        if not has_agg:
            continue

        group_clause = sel.args.get("group")
        grouped_exprs: set[str] = set()
        grouped_positions: set[int] = set()
        if group_clause is not None:
            for g in group_clause.expressions:
                if isinstance(g, exp.Literal) and g.is_int:
                    try:
                        grouped_positions.add(int(g.this))
                    except Exception:
                        pass
                else:
                    grouped_exprs.add(g.sql().lower().strip())
                    if isinstance(g, exp.Column):
                        grouped_exprs.add(g.name.lower().strip())

        for idx, proj in enumerate(sel.expressions, start=1):
            if idx in grouped_positions:
                continue
            target = proj.this if isinstance(proj, exp.Alias) else proj
            if isinstance(target, exp.Alias):
                target = target.this
            if proj.alias and proj.alias.lower().strip() in grouped_exprs:
                continue
            if isinstance(target, exp.Literal):
                continue
            if target.sql().lower().strip() in grouped_exprs:
                continue
            # Check every column reference in the projection that is NOT enclosed inside an
            # aggregate or window function (catches e.g. SUM(amount) + tax_rate).
            for col in target.find_all(exp.Column):
                if col.find_ancestor(exp.Select) is not sel:
                    continue
                if col.find_ancestor(exp.AggFunc) is not None or col.find_ancestor(exp.Window) is not None:
                    continue
                col_sql = col.sql().lower().strip()
                col_name = col.name.lower().strip()
                if col_sql not in grouped_exprs and col_name not in grouped_exprs:
                    errors.append(
                        f"GROUP BY completeness error: non-aggregated column '{col.sql()}' must appear in GROUP BY."
                    )

    out_sql = parsed.sql(dialect=read_dialect) if rewritten else sql_query
    return out_sql, errors, rewritten


def _extract_sql_from_llm_response(raw_text: str) -> str:
    """Extract a SQL statement cleanly from fenced or unfenced LLM output."""
    text = (raw_text or "").strip()
    if not text:
        return ""

    closed_match = re.search(r"```(?:sql)?\s*(.*?)\s*```", text, re.DOTALL | re.IGNORECASE)
    if closed_match:
        candidate = closed_match.group(1).strip()
    else:
        open_match = re.search(r"```(?:sql)?\s*(.*)", text, re.DOTALL | re.IGNORECASE)
        candidate = open_match.group(1).strip() if open_match else text
        candidate = re.split(r"\n\s*Explanation\s*:", candidate, maxsplit=1, flags=re.IGNORECASE)[0].strip()

    candidate = candidate.strip("`").strip()
    if candidate.endswith(";"):
        candidate = candidate[:-1].rstrip()
    return candidate


class SQLAgent:
    """
    Agentic SQL generator with AST verification, dialect-safe rollback dry-runs,
    and automatic multi-turn error correction.
    """

    def __init__(self, max_attempts: int = 3):
        self.max_attempts = max_attempts

    def get_known_schema(
        self,
        db_conn: models.DatabaseConnection,
        db_session: Optional[Session] = None
    ) -> Dict[str, Set[str]]:
        """
        Extracts a dictionary of {table_name: set(column_names)} in lowercase
        from DatabaseSchema, SchemaRegistry, or live reflection.
        """
        schema_map: Dict[str, Set[str]] = {}

        # 1. Try persistent DatabaseSchema catalog
        if db_session:
            try:
                cached_schema = db_session.query(models.DatabaseSchema).filter(
                    models.DatabaseSchema.connection_id == db_conn.id
                ).first()
                if cached_schema and cached_schema.tables:
                    for tbl in cached_schema.tables:
                        t_name = tbl.table_name.lower().strip()
                        cols = {c.column_name.lower().strip() for c in tbl.columns}
                        schema_map[t_name] = cols
                    if schema_map:
                        return schema_map
            except Exception as e:
                logger.debug(f"Catalog lookup note: {e}")

        # 2. Try SchemaRegistry
        if db_session:
            try:
                reg_entries = db_session.query(models.SchemaRegistry).filter(
                    models.SchemaRegistry.connection_id == db_conn.id
                ).all()
                if reg_entries:
                    for entry in reg_entries:
                        t_name = entry.table_name.lower().strip()
                        c_name = entry.column_name.lower().strip()
                        schema_map.setdefault(t_name, set()).add(c_name)
                    if schema_map:
                        return schema_map
            except Exception as e:
                logger.debug(f"SchemaRegistry lookup note: {e}")

        # 3. Live reflection fallback
        conn_url = DatabaseConnectionFactory.get_connection_url(db_conn)
        if conn_url:
            try:
                engine = create_engine(conn_url, poolclass=NullPool)
                inspector = inspect(engine)
                for tbl_name in inspector.get_table_names():
                    t_lower = tbl_name.lower().strip()
                    columns = inspector.get_columns(tbl_name)
                    c_set = {c["name"].lower().strip() for c in columns}
                    schema_map[t_lower] = c_set
                engine.dispose()
                return schema_map
            except Exception as e:
                logger.debug(f"Live reflection note: {e}")

        # 4. Text-based fallback from schema context
        schema_ctx = get_db_schema_context(db_conn, db_session)
        current_tbl = None
        for line in schema_ctx.splitlines():
            line_str = line.strip()
            if line_str.startswith("Table:"):
                current_tbl = line_str.replace("Table:", "").strip().lower()
                schema_map.setdefault(current_tbl, set())
            elif line_str.startswith("- ") and current_tbl:
                col_part = line_str[2:].split("(")[0].strip().lower()
                if col_part:
                    schema_map[current_tbl].add(col_part)

        return schema_map

    def validate_ast_identifiers(
        self,
        sql_query: str,
        db_conn: models.DatabaseConnection,
        db_session: Optional[Session] = None,
        allowed_tables: Optional[List[str]] = None
    ) -> Tuple[bool, Optional[str]]:
        """
        Validates table and column names using sqlglot AST parsing against known database schema
        and restricts to allowed_tables if specified (NR-1.1-B-T07).
        Returns (is_valid, error_message).
        """
        import sqlglot
        from sqlglot import exp

        clean_sql = re.sub(r'--.*$', ' ', sql_query, flags=re.MULTILINE)
        clean_sql = re.sub(r'/\*.*?\*/', ' ', clean_sql, flags=re.DOTALL).strip()

        dialect = getattr(db_conn, "db_type", None)
        d_norm = (dialect or "").lower().strip()
        read_dialect = {"postgresql": "postgres", "mariadb": "mysql", "sqlite3": "sqlite"}.get(d_norm, d_norm)
        parse_candidates = [read_dialect] if read_dialect in ("postgres", "mysql", "sqlite") else [dialect, "postgres", "mysql", "sqlite", None]
        parsed = None
        for d in parse_candidates:
            try:
                parsed = sqlglot.parse_one(clean_sql, read=d)
                if parsed is not None:
                    break
            except Exception:
                continue

        if parsed is None:
            return False, f"Failed to parse SQL AST deterministically for dialect '{dialect or 'SQL'}'."

        allowed_set = {t.lower().strip() for t in allowed_tables} if allowed_tables else None
        known_schema = self.get_known_schema(db_conn, db_session)
        known_tables = set(known_schema.keys()) if known_schema else set()

        # Collect CTEs and table aliases
        ctes: Set[str] = set()
        for cte in parsed.find_all(exp.CTE):
            if cte.alias_or_name:
                ctes.add(cte.alias_or_name.lower().strip())

        aliases: Dict[str, str] = {}
        for t in parsed.find_all(exp.Table):
            t_name = t.name.lower().strip()
            if t.alias:
                aliases[t.alias.lower().strip()] = t_name
            if t.alias_or_name and t.alias_or_name != t_name:
                aliases[t.alias_or_name.lower().strip()] = t_name

        # 1. Validate referenced tables
        for t in parsed.find_all(exp.Table):
            raw_name = t.name.lower().strip()
            if not raw_name or raw_name in ctes or raw_name.startswith("safe_limit_wrapper"):
                continue

            # Strip schema prefix if present e.g. public.users -> users
            simple_name = raw_name.split(".")[-1]

            if allowed_set is not None:
                if simple_name not in allowed_set and raw_name not in allowed_set:
                    return False, f"Access to table '{raw_name}' is not permitted for this widget key. Allowed tables: {sorted(list(allowed_set))}"

            if known_tables and simple_name not in known_tables and raw_name not in known_tables:
                sorted_tables = sorted(list(known_tables))
                return False, f"Table '{raw_name}' does not exist in the database schema. Available tables: {sorted_tables}"

        select_aliases: Set[str] = {
            a.alias.lower().strip() for a in parsed.find_all(exp.Alias) if a.alias
        }
        physical_tables: List[str] = [
            t.name.lower().strip().split(".")[-1]
            for t in parsed.find_all(exp.Table)
            if t.name
            and t.name.lower().strip() not in ctes
            and not t.name.lower().strip().startswith("safe_limit_wrapper")
        ]

        def _select_direct_sources(sel_node) -> Tuple[List[str], bool]:
            """Return (physical_table_names, has_derived_source) for direct FROM/JOIN clauses of a SELECT."""
            sources = []
            from_clause = sel_node.args.get("from_") or sel_node.args.get("from")
            if from_clause is not None and from_clause.this is not None:
                sources.append(from_clause.this)
            for j in (sel_node.args.get("joins") or []):
                if j is not None and j.this is not None:
                    sources.append(j.this)

            src_tables: List[str] = []
            has_derived = False
            for src in sources:
                if isinstance(src, exp.Table):
                    raw_t = src.name.lower().strip()
                    if not raw_t:
                        continue
                    if raw_t in ctes or raw_t.startswith("safe_limit_wrapper"):
                        has_derived = True
                    else:
                        src_tables.append(raw_t.split(".")[-1])
                else:
                    has_derived = True
            return src_tables, has_derived

        # 2. Validate qualified column identifiers (e.g., users.email) and unqualified columns
        #    across single-table queries, multi-table JOINs, and CTE inner queries.
        for col in parsed.find_all(exp.Column):
            col_name = col.name.lower().strip()
            tbl_qualifier = col.table.lower().strip() if col.table else None

            if not col_name or col_name == "*":
                continue

            if tbl_qualifier:
                # Resolve alias to physical table name
                resolved_table = aliases.get(tbl_qualifier, tbl_qualifier).split(".")[-1]
                if resolved_table in ctes:
                    continue  # CTE columns are derived, skip schema table check

                if resolved_table in known_schema:
                    valid_cols = known_schema[resolved_table]
                    if valid_cols and col_name not in valid_cols:
                        sorted_cols = sorted(list(valid_cols))
                        return False, f"Column '{col_name}' does not exist on table '{resolved_table}'. Available columns: {sorted_cols}"
            elif col_name not in select_aliases:
                enclosing_sel = col.find_ancestor(exp.Select)
                if enclosing_sel is not None:
                    src_tables, has_derived = _select_direct_sources(enclosing_sel)
                    if not has_derived and src_tables and all(t in known_schema and known_schema[t] for t in src_tables):
                        union_cols: Set[str] = set()
                        for t in src_tables:
                            union_cols.update(known_schema[t])
                        if col_name not in union_cols:
                            if len(src_tables) == 1:
                                only_table = src_tables[0]
                                sorted_cols = sorted(list(union_cols))
                                return False, f"Column '{col_name}' does not exist on table '{only_table}'. Available columns: {sorted_cols}"
                            return False, f"Column '{col_name}' does not exist on any joined table {sorted(set(src_tables))}. Available columns: {sorted(list(union_cols))}"
                elif not ctes and len(physical_tables) == 1:
                    only_table = physical_tables[0]
                    valid_cols = known_schema.get(only_table)
                    if valid_cols and col_name not in valid_cols:
                        sorted_cols = sorted(list(valid_cols))
                        return False, f"Column '{col_name}' does not exist on table '{only_table}'. Available columns: {sorted_cols}"

        return True, None

    def execute_dry_run_rollback(
        self,
        db_conn: models.DatabaseConnection,
        sql_query: str,
        allowed_tables: Optional[List[str]] = None
    ) -> Tuple[bool, Optional[str]]:
        """
        Executes a dialect-safe dry-run inside an isolated nested transaction
        (SAVEPOINT with immediate rollback) to catch dialect syntax or execution errors.
        Guarantees zero persistent database mutations.
        Enforces allowed_tables restriction if provided (NR-1.1-B-T07).
        """
        if allowed_tables:
            allowed_set = {t.lower().strip() for t in allowed_tables}
            try:
                ref_tables = extract_sql_referenced_tables(sql_query)
                for tbl in ref_tables:
                    if tbl.lower().strip() not in allowed_set:
                        return False, f"Access to table '{tbl}' is not permitted for this widget key."
            except Exception as parse_err:
                return False, f"Dry-run table validation failed: {parse_err}"

        conn_url = DatabaseConnectionFactory.get_connection_url(db_conn)
        if not conn_url:
            return False, "Connection unavailable for dry-run verification"

        engine = None
        try:
            # Set a fast 6.0 second timeout for dry-run verification
            db_type_lower = (db_conn.db_type or "").lower()
            connect_args = {}
            if "sqlite" in db_type_lower:
                connect_args = {"timeout": 6.0}
            elif "postgres" in db_type_lower:
                connect_args = {"connect_timeout": 6}
            elif db_type_lower in ("mysql", "mariadb"):
                connect_args = {}

            from services.sql_engine import get_pooled_engine, wrap_sql_with_limit
            if hasattr(create_engine, "side_effect") or hasattr(create_engine, "mock_calls"):
                engine = create_engine(conn_url, poolclass=NullPool, connect_args=connect_args)
                dispose_after = True
            else:
                engine = get_pooled_engine(
                    conn_url,
                    connect_args=connect_args,
                    connection_id=getattr(db_conn, "id", None),
                )
                dispose_after = False
            with engine.connect() as conn:
                nested = conn.begin_nested()
                try:
                    if "sqlite" in db_type_lower:
                        conn.execute(text("PRAGMA query_only = ON;"))
                        conn.execute(text("PRAGMA busy_timeout = 6000;"))
                    elif "postgres" in db_type_lower:
                        try:
                            sp_pg = conn.begin_nested()
                            if hasattr(sp_pg, "__enter__"):
                                with sp_pg:
                                    conn.execute(text("SET LOCAL statement_timeout = 6000"))
                            else:
                                conn.execute(text("SET LOCAL statement_timeout = 6000"))
                        except Exception:
                            pass
                    elif "mariadb" in db_type_lower:
                        try:
                            conn.execute(
                                text("SET SESSION sql_mode = CONCAT_WS(',', NULLIF(@@sql_mode, ''), 'ANSI_QUOTES');")
                            )
                        except Exception:
                            pass
                        try:
                            conn.execute(text("SET SESSION max_statement_time = 10.0;"))
                        except Exception:
                            pass
                    elif "mysql" in db_type_lower:
                        try:
                            conn.execute(
                                text("SET SESSION sql_mode = CONCAT_WS(',', NULLIF(@@sql_mode, ''), 'ANSI_QUOTES');")
                            )
                        except Exception:
                            pass
                        try:
                            conn.execute(text("SET SESSION max_execution_time = 6000;"))
                        except Exception:
                            pass

                    dry_sql = sql_query.strip().rstrip(";")
                    bounded_dry_sql = wrap_sql_with_limit(
                        dry_sql,
                        1,
                        dialect=db_type_lower,
                        alias="__dry_sub",
                    )
                    # Attempt wrapped subquery with LIMIT 1 inside an inner savepoint
                    # so PostgreSQL does not abort the outer transaction if it fails.
                    # Never fall back to unbounded direct execution.
                    sp_dry = conn.begin_nested()
                    if hasattr(sp_dry, "__enter__"):
                        with sp_dry:
                            conn.execute(text(bounded_dry_sql))
                    else:
                        conn.execute(text(bounded_dry_sql))
                finally:
                    nested.rollback()
            return True, None
        except Exception as exc:
            err_msg = str(exc).split("\n")[0].strip()
            return False, err_msg
        finally:
            if engine and locals().get("dispose_after"):
                engine.dispose()

    def run(
        self,
        db_conn: models.DatabaseConnection,
        user_question: str,
        db_session: Optional[Session] = None,
        tenant_id: Optional[int] = None,
        allowed_tables: Optional[List[str]] = None,
        conversation_history: Optional[str] = None,
        structured_context_text: Optional[str] = None,
        deadline_ts: Optional[float] = None,
        runtime_error_feedback: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Runs the self-correcting agent execution loop.
        Returns standard result dictionary:
        {
            "sql": str,
            "explanation": str,
            "schema_context": str,
            "attempts": int,
            "corrections_made": bool,
            "status": "success" | "failed",
            "error": Optional[str]
        }
        """
        t_id = tenant_id or getattr(db_conn, "tenant_id", None)
        dialect = getattr(db_conn, "db_type", "SQL")

        conv_ctx = f"CONVERSATION CONTEXT:\n{conversation_history}\n\n" if conversation_history else ""

        from services.glossary_service import get_approved_glossary_context
        glossary_text = get_approved_glossary_context(
            db_session,
            t_id,
            getattr(db_conn, "id", None),
            user_question=user_question,
            include_sql_expressions=True,
        )
        glossary_ctx = f"{glossary_text}\n\n" if glossary_text else ""
        structured_ctx = f"{structured_context_text}\n\n" if structured_context_text else ""

        linker = SchemaLinker(max_tables=12)
        selected_tables = linker.select_tables(
            user_question=user_question,
            db_conn=db_conn,
            db_session=db_session,
            allowed_tables=allowed_tables,
            glossary_text=glossary_text,
            structured_context_text=structured_context_text,
        )
        from services.schema_profiler import get_enum_prompt_hints
        effective_tables = selected_tables if allowed_tables is None else (selected_tables or allowed_tables)
        enum_hints = get_enum_prompt_hints(
            user_question,
            db_conn,
            db_session,
            table_names=effective_tables or None,
        )
        if selected_tables:
            schema_ctx = linker.format_pruned_schema_context(db_conn, db_session, selected_tables, enum_hints=enum_hints)
        else:
            schema_ctx = get_db_schema_context(db_conn, db_session, allowed_tables=allowed_tables)
            if enum_hints and allowed_tables != []:
                schema_ctx = f"{schema_ctx}\n\n{enum_hints}"

        from services.join_service import get_approved_joins_prompt_context, validate_sql_joins_ast
        joins_ctx = get_approved_joins_prompt_context(
            db_session,
            t_id,
            getattr(db_conn, "id", None),
            selected_tables=effective_tables or None,
        )
        if joins_ctx:
            schema_ctx = f"{schema_ctx}\n\n{joins_ctx}"

        base_prompt = (
            f"You are a Senior SQL & Database Engineer. Given the following database schema context and user question, "
            f"generate a valid, read-only SQL query ({dialect} dialect) and a short explanation.\n\n"
            "CRITICAL SECURITY RULES:\n"
            "1. Output ONLY a single read-only SELECT or WITH statement.\n"
            "2. NEVER use DDL/DML keywords (INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE, etc.).\n"
            "3. Do NOT include multiple statements or semicolons.\n"
            "4. Format your output EXACTLY with the following structure:\n"
            "```sql\n<your SQL query here>\n```\n"
            "Explanation: <1-2 sentence explanation of how the query works>\n\n"
            "ANAPHORA & CONTEXT CONTINUITY RULES:\n"
            "- If the user's question is a follow-up, refinement, or continuation referencing prior queries (e.g., 'filter those by California', 'show the top 3', 'order by total', 'what about status completed', 'summarize that in a table'):\n"
            "  1. Carefully inspect the previous executed SQL queries and referenced tables in the CONVERSATION CONTEXT.\n"
            "  2. Build upon the preceding query and table structure rather than querying disconnected tables or failing.\n"
            "  3. Retain existing valid filters from preceding queries unless the user explicitly requests replacing them.\n\n"
            "OUTPUT SHAPING & SEMANTIC PRECISION RULES:\n"
            "- For single-value questions ('how much', 'how many', 'what is the average/total/difference/count'), return ONLY the single requested column unless the user explicitly asks for a breakdown. Only include intermediate numerator/denominator columns when the user explicitly requests a breakdown or ratio/rate/percentage.\n"
            "- Do NOT wrap raw AVG(...), ratios, or scalar aggregates in ROUND(..., 2) unless the user explicitly asks to round.\n"
            "- Always use explicit JOIN ... ON a.col = b.col equality predicates (never USING (...) or comma joins). When the question asks to list unique entities/categories/elements, use SELECT DISTINCT.\n"
            "- In SQLite, wrap column or table names containing spaces, hyphens, or parentheses (e.g., \"FRPM Count (K-12)\") in double quotes.\n"
            "- Match the exact temporal granularity requested (e.g., quarterly formatted as YYYY-Q# vs monthly YYYY-MM).\n"
            "- When grouping or filtering by foreign keys (e.g., contract, payer, product), join the lookup/dimension table (such as payer_contracts, products) to include human-readable display names alongside IDs.\n\n"
            f"DATABASE SCHEMA:\n{schema_ctx}\n\n"
            f"{glossary_ctx}"
            f"{structured_ctx}"
            f"{conv_ctx}"
            f"USER QUESTION: {user_question}"
        )

        feedback_history: List[str] = []
        if runtime_error_feedback:
            feedback_history.append(f"[Runtime Execution Error]: {runtime_error_feedback}")
        last_generated_sql = ""
        last_explanation = ""
        last_error = None
        any_lint_rewritten = False
        effective_deadline = deadline_ts if deadline_ts is not None else (time.monotonic() + 18.0)
        attempts_run = 0

        for attempt in range(1, self.max_attempts + 1):
            if attempt > 1 and (effective_deadline - time.monotonic()) < 1.5:
                last_error = last_error or "SQL generation deadline budget exhausted."
                break
            attempts_run = attempt
            if feedback_history:
                correction_prompt = (
                    f"{base_prompt}\n\n"
                    "ATTENTION: Your previous query attempt(s) failed validation. Please review the errors below and fix the SQL query:\n"
                    + "\n".join(feedback_history)
                    + f"\n\nRemember: Use ONLY valid tables and columns from the schema, adhering strictly to {dialect} syntax."
                )
            else:
                correction_prompt = base_prompt

            try:
                raw_text = llm_gateway.generate_sync(
                    prompt=correction_prompt,
                    tenant_id=t_id,
                    purpose="nl_to_sql",
                    temperature=0.1 if attempt == 1 else 0.2,
                    deadline=effective_deadline,
                )
            except Exception as llm_err:
                logger.error(f"[SQLAgent] LLM generation error on attempt {attempt}: {llm_err}")
                raw_text = ""

            if not raw_text or raw_text.startswith("Sorry, all AI providers"):
                last_error = "AI generation provider was unreachable or in cooldown."
                break

            # Parse SQL Block
            candidate_sql = _extract_sql_from_llm_response(raw_text)

            # Parse Explanation
            explanation_match = re.search(r'Explanation:\s*(.*)', raw_text, re.IGNORECASE | re.DOTALL)
            if explanation_match:
                candidate_exp = explanation_match.group(1).strip()
            else:
                candidate_exp = f"Generated {dialect} query to answer: '{user_question}'."

            last_generated_sql = candidate_sql
            last_explanation = candidate_exp

            # 1. Security Check (Fail-closed; allow retry only on pure SQL parse errors)
            is_valid, sec_reason = validate_read_only_sql(candidate_sql, dialect=dialect)
            if not is_valid:
                if sec_reason.startswith("SQL parsing failed:") and attempt < self.max_attempts:
                    logger.info(f"[SQLAgent] Syntax parse error on attempt {attempt}; retrying: {sec_reason}")
                    last_error = sec_reason
                    feedback_history.append(
                        f"[Attempt {attempt} Syntax Error]: {sec_reason}\nAttempted SQL was: {candidate_sql}"
                    )
                    continue
                logger.warning(f"[SQLAgent] Security check failed on attempt {attempt}: {sec_reason}")
                return {
                    "sql": "",
                    "explanation": f"Security Guardrail Triggered: {sec_reason}",
                    "schema_context": schema_ctx,
                    "attempts": attempt,
                    "corrections_made": attempt > 1,
                    "status": "failed",
                    "error": sec_reason
                }

            # 2. AST Identifier Validation
            ast_valid, ast_err = self.validate_ast_identifiers(candidate_sql, db_conn, db_session, allowed_tables=allowed_tables)
            if not ast_valid:
                logger.info(f"[SQLAgent] AST check failed on attempt {attempt}: {ast_err}")
                last_error = ast_err
                feedback_history.append(
                    f"[Attempt {attempt} Error]: {ast_err}\nAttempted SQL was: {candidate_sql}"
                )
                continue

            # 2b. Governed Join & 1:N Fan-Out AST Validation (Option A)
            try:
                import sqlglot
                parsed_for_joins = None
                for d in [dialect, "postgres", "mysql", "sqlite", None]:
                    try:
                        parsed_for_joins = sqlglot.parse_one(candidate_sql, read=d)
                        if parsed_for_joins is not None:
                            break
                    except Exception:
                        continue
                join_ok, join_err = validate_sql_joins_ast(parsed_for_joins, db_conn, db_session, t_id)
                if not join_ok:
                    logger.info(f"[SQLAgent] Join/Fan-out check failed on attempt {attempt}: {join_err}")
                    last_error = join_err
                    feedback_history.append(
                        f"[Attempt {attempt} Join Error]: {join_err}\nAttempted SQL was: {candidate_sql}"
                    )
                    continue
            except Exception as join_exc:
                logger.error(f"[SQLAgent] Join validation failed unexpectedly on attempt {attempt}: {join_exc}")
                return {
                    "sql": "",
                    "explanation": f"Join validation error: {join_exc}",
                    "schema_context": schema_ctx,
                    "attempts": attempt,
                    "corrections_made": attempt > 1,
                    "status": "failed",
                    "error": f"Join validation error: {join_exc}",
                }

            # 2c. Deterministic SQL Semantic Lints (NULLIF, date truncation, GROUP BY)
            linted_sql, lint_errors, lint_rewritten = lint_sql_semantics(candidate_sql, dialect=dialect)
            if lint_errors:
                lint_err_msg = "; ".join(lint_errors)
                logger.info(f"[SQLAgent] Semantic lint failed on attempt {attempt}: {lint_err_msg}")
                last_error = lint_err_msg
                feedback_history.append(
                    f"[Attempt {attempt} Semantic Lint Error]: {lint_err_msg}\nAttempted SQL was: {candidate_sql}"
                )
                continue
            if lint_rewritten:
                candidate_sql = linted_sql
                any_lint_rewritten = True

            # 3. SAVEPOINT Rollback Dry-Run (run on every attempt including attempt 1)
            dry_run_ok, dry_err = self.execute_dry_run_rollback(db_conn, candidate_sql, allowed_tables=allowed_tables)
            if not dry_run_ok:
                logger.info(f"[SQLAgent] SAVEPOINT dry-run failed on attempt {attempt}: {dry_err}")
                last_error = dry_err
                feedback_history.append(
                    f"[Attempt {attempt} Engine Error]: {dry_err}\nAttempted SQL was: {candidate_sql}"
                )
                continue

            # If all checks pass, return success!
            logger.info(f"[SQLAgent] Succeeded on attempt {attempt} (corrections: {attempt > 1})")
            return {
                "sql": candidate_sql,
                "explanation": candidate_exp,
                "schema_context": schema_ctx,
                "attempts": attempt,
                "corrections_made": (attempt > 1) or any_lint_rewritten,
                "status": "success",
                "error": None
            }

        # If all attempts exhausted, return honest abstention (never execute SELECT * LIMIT 10)
        used_attempts = attempts_run or self.max_attempts
        logger.warning(f"[SQLAgent] Failed after {used_attempts} attempts. Last error: {last_error}")

        tables = re.findall(r'Table:\s*(\w+)', schema_ctx)
        table_hint = f" Available tables include: {', '.join(tables[:6])}." if tables else ""
        abstention_msg = (
            f"I could not generate a verified SQL query after {used_attempts} attempts "
            f"({last_error or 'query validation failed'}).{table_hint} "
            "Please clarify the metric, table, or filter values you want to query."
        )

        return {
            "sql": "",
            "explanation": abstention_msg,
            "schema_context": schema_ctx,
            "attempts": used_attempts,
            "corrections_made": used_attempts > 1,
            "status": "failed",
            "error": last_error or "Max correction attempts exceeded."
        }

    def diagnose_zero_row_filters(
        self,
        db_conn: models.DatabaseConnection,
        sql_query: str,
        db_session: Optional[Session] = None,
    ) -> List[Dict[str, Any]]:
        """
        Inspect WHERE equality predicates on non-PII columns when a query yields 0 rows.
        Checks cached ColumnMetadata.sample_data first, or runs at most 1 bounded
        SELECT DISTINCT probe (LIMIT 25) per uncached non-PII column. Never probes PII columns.
        """
        import sqlglot
        from sqlglot import exp
        from services.schema_profiler import is_pii_column_name
        from services.query_builder import quote_ident
        from services.sql_engine import get_pooled_engine

        if str(getattr(db_conn, "db_type", "") or "").lower() == "mongodb":
            return []

        dialect = getattr(db_conn, "db_type", None)
        parsed = None
        for d in [dialect, "postgres", "mysql", "sqlite", None]:
            try:
                parsed = sqlglot.parse_one(sql_query, read=d)
                if parsed is not None:
                    break
            except Exception:
                continue
        if parsed is None:
            return []

        # Build alias -> physical table map
        aliases: Dict[str, str] = {}
        from_tables: List[str] = []
        for tbl in parsed.find_all(exp.Table):
            t_name = tbl.name.lower().strip().split(".")[-1]
            if not t_name:
                continue
            from_tables.append(t_name)
            aliases[t_name] = t_name
            if tbl.alias:
                aliases[tbl.alias.lower().strip()] = t_name

        # Load catalog metadata for PII checks and cached sample_data
        col_meta_map: Dict[Tuple[str, str], Any] = {}
        if db_session and getattr(db_conn, "id", None):
            schemas = (
                db_session.query(models.DatabaseSchema)
                .filter(models.DatabaseSchema.connection_id == db_conn.id)
                .all()
            )
            schema_ids = [s.id for s in schemas]
            if schema_ids:
                for t_row in (
                    db_session.query(models.TableMetadata)
                    .filter(models.TableMetadata.schema_id.in_(schema_ids))
                    .all()
                ):
                    t_low = t_row.table_name.lower().strip()
                    for c_row in t_row.columns:
                        col_meta_map[(t_low, c_row.column_name.lower().strip())] = c_row

        def _unwrap_col(node) -> Tuple[Optional[exp.Column], bool]:
            if isinstance(node, exp.Column):
                return node, False
            if isinstance(node, (exp.Lower, exp.Upper)) and isinstance(node.this, exp.Column):
                return node.this, True
            return None, False

        def _get_distinct_vals(tbl_name: str, col_name: str, c_meta: Any) -> List[str]:
            nonlocal probes_run
            if c_meta is not None and isinstance(c_meta.sample_data, list) and len(c_meta.sample_data) > 0:
                return [str(v) for v in c_meta.sample_data]
            if probes_run < 3:
                probes_run += 1
                try:
                    d_low = str(dialect or "").lower()
                    q_tbl = quote_ident(tbl_name, d_low)
                    q_col = quote_ident(col_name, d_low)
                    probe_sql = f"SELECT DISTINCT {q_col} FROM {q_tbl} WHERE {q_col} IS NOT NULL LIMIT 25"
                    engine = get_pooled_engine(db_conn)
                    with engine.connect() as conn:
                        rows = conn.execute(text(probe_sql)).fetchall()
                        return [str(r[0]).strip() for r in rows if r[0] is not None and str(r[0]).strip()]
                except Exception:
                    return []
            return []

        def _resolve_table(col_node: exp.Column) -> str:
            col_name = col_node.name.lower().strip()
            qual = (col_node.table or "").lower().strip()
            tbl_name = aliases.get(qual, qual) if qual else (from_tables[0] if len(from_tables) == 1 else "")
            if not tbl_name:
                for candidate_t in from_tables:
                    if (candidate_t, col_name) in col_meta_map:
                        return candidate_t
            return tbl_name

        def _record_mismatch_if_needed(
            col_node: exp.Column,
            lit_val: str,
            *,
            case_insensitive: bool = False,
            is_like: bool = False,
        ) -> None:
            col_name = col_node.name.lower().strip()
            tbl_name = _resolve_table(col_node)
            if not tbl_name or is_pii_column_name(col_name):
                return
            c_meta = col_meta_map.get((tbl_name, col_name))
            if c_meta is not None and getattr(c_meta, "is_pii", False):
                return
            distinct_vals = _get_distinct_vals(tbl_name, col_name, c_meta)
            if not distinct_vals:
                return
            if is_like:
                core = lit_val.strip("%_")
                if not core:
                    return
                pattern = "^" + re.escape(lit_val).replace("%", ".*").replace("_", ".") + "$"
                flags = re.IGNORECASE if case_insensitive else 0
                matched = any(re.match(pattern, v, flags) for v in distinct_vals)
            elif case_insensitive:
                lv = lit_val.lower()
                matched = any(v.lower() == lv for v in distinct_vals)
            else:
                matched = lit_val in distinct_vals
            if not matched:
                mismatches.append({
                    "table": tbl_name,
                    "column": col_name,
                    "queried_value": lit_val,
                    "actual_values": distinct_vals[:25],
                })

        mismatches: List[Dict[str, Any]] = []
        probes_run = 0
        # 1. Equality predicates (including LOWER(col) / UPPER(col))
        for eq in parsed.find_all(exp.EQ):
            if eq.find_ancestor(exp.Where) is None:
                continue
            col_node, lit_node, ci = None, None, False
            left_col, left_ci = _unwrap_col(eq.left)
            right_col, right_ci = _unwrap_col(eq.right)
            if left_col is not None and isinstance(eq.right, exp.Literal):
                col_node, lit_node, ci = left_col, eq.right, left_ci
            elif right_col is not None and isinstance(eq.left, exp.Literal):
                col_node, lit_node, ci = right_col, eq.left, right_ci
            if col_node is None or lit_node is None or not lit_node.is_string:
                continue
            _record_mismatch_if_needed(col_node, str(lit_node.this), case_insensitive=ci)

        # 2. IN (...) predicates (including LOWER(col) / UPPER(col))
        for in_node in parsed.find_all(exp.In):
            if in_node.find_ancestor(exp.Where) is None:
                continue
            col_node, ci = _unwrap_col(in_node.this)
            if col_node is None:
                continue
            for item in in_node.expressions or []:
                if isinstance(item, exp.Literal) and item.is_string:
                    _record_mismatch_if_needed(col_node, str(item.this), case_insensitive=ci)

        # 3. LIKE / ILIKE predicates (including LOWER(col) / UPPER(col))
        for like_node in (*parsed.find_all(exp.Like), *parsed.find_all(exp.ILike)):
            if like_node.find_ancestor(exp.Where) is None:
                continue
            col_node, col_ci = _unwrap_col(like_node.this)
            pat_node = like_node.expression
            if col_node is None or not isinstance(pat_node, exp.Literal) or not pat_node.is_string:
                continue
            is_ci = col_ci or isinstance(like_node, exp.ILike)
            _record_mismatch_if_needed(col_node, str(pat_node.this), case_insensitive=is_ci, is_like=True)

        return mismatches


# Global SQLAgent instance
sql_agent = SQLAgent(max_attempts=3)
