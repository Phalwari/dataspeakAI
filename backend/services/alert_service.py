"""KPI Alerts & Anomaly Investigation service (NR-5.1-A)."""

from datetime import datetime, timedelta, timezone
import hashlib
import logging
import math
import re
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import or_
from sqlalchemy.orm import Session

from celery_app import celery_app
from database import SessionLocal
import models
from services import email_service

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# Reason codes recorded on a failed live alert evaluation (run.error_message prefix
# and details_json["reason_code"]). Messages never contain SQL text or row data.
ALERT_REASON_MESSAGES: Dict[str, str] = {
    "guardrail": "The metric SQL was rejected by the read-only SQL guardrail.",
    "fragment_sql": "The linked metric definition is an expression fragment, not a complete SELECT statement.",
    "query_error": "The metric query failed on the source database.",
    "timeout": "The metric query timed out on the source database.",
    "non_numeric": "The metric query returned no numeric value.",
    "no_rows": "The metric query returned no rows.",
    "missing_definition": "The linked glossary term or KPI has no SQL definition.",
    "connection_missing": "The linked database connection was not found.",
}

_SELECT_START_RE = re.compile(r"^\s*(\(\s*)*(select|with)\b", re.IGNORECASE)


def _first_numeric_value(row: Any) -> Optional[float]:
    """Return the first finite numeric value in a result row (dict or sequence)."""
    cells = list(row.values()) if isinstance(row, dict) else list(row or [])
    for val in cells:
        if val is None or isinstance(val, bool):
            continue
        if isinstance(val, (int, float)):
            num = float(val)
        else:
            try:
                from decimal import Decimal
                if isinstance(val, Decimal):
                    num = float(val)
                elif isinstance(val, str):
                    num = float(val.strip().replace(",", ""))
                else:
                    continue
            except (ValueError, TypeError, ArithmeticError):
                continue
        if math.isfinite(num):
            return num
    return None


def _classify_exec_error(exc: BaseException) -> str:
    error_class = getattr(exc, "error_class", "") or type(exc).__name__
    lowered = f"{error_class} {exc}".lower()
    if "guardrail" in lowered:
        return "guardrail"
    if "timeout" in lowered or "querycanceled" in lowered or "canceled" in lowered:
        return "timeout"
    return "query_error"


def _evaluate_live_metric(db: Session, rule: models.AlertRule) -> Dict[str, Any]:
    """Run the rule's linked glossary/KPI SQL and extract one numeric observation.

    Returns ``{"value": float}`` on success or ``{"reason_code", "message", "error_class"}``.
    Order: definition present -> complete SELECT (else ``fragment_sql``) -> read-only
    guardrail (``guardrail``) -> execute (``query_error``/``timeout``) -> first numeric
    column of the first row (``no_rows``/``non_numeric``).
    """
    conn = (
        db.query(models.DatabaseConnection)
        .filter(
            models.DatabaseConnection.id == rule.connection_id,
            models.DatabaseConnection.tenant_id == rule.tenant_id,
        )
        .first()
    )
    if conn is None:
        return {"reason_code": "connection_missing"}

    sql_expr = None
    if rule.glossary_term_id:
        term = (
            db.query(models.GlossaryTerm)
            .filter(models.GlossaryTerm.id == rule.glossary_term_id, models.GlossaryTerm.tenant_id == rule.tenant_id)
            .first()
        )
        sql_expr = getattr(term, "sql_expression", None) if term else None
    elif rule.kpi_id:
        kpi = (
            db.query(models.KpiDefinition)
            .filter(models.KpiDefinition.id == rule.kpi_id, models.KpiDefinition.tenant_id == rule.tenant_id)
            .first()
        )
        sql_expr = getattr(kpi, "sql_query", None) if kpi else None

    sql_expr = (sql_expr or "").strip()
    if not sql_expr:
        return {"reason_code": "missing_definition"}

    # Glossary terms may legitimately hold expression fragments (e.g. "SUM(mrr * 12)"
    # or "breached = 1") used as LLM context; they carry no table, so they can't be
    # evaluated as a standalone metric.
    if (conn.db_type or "").lower() != "mongodb" and not _SELECT_START_RE.match(sql_expr):
        return {"reason_code": "fragment_sql"}

    from services.sql_engine import execute_safe_sql, validate_read_only_sql

    if (conn.db_type or "").lower() != "mongodb":
        try:
            is_valid, _guard_reason = validate_read_only_sql(sql_expr, dialect=conn.db_type)
        except Exception:
            is_valid = False
        if not is_valid:
            return {"reason_code": "guardrail"}

    try:
        owner_user = None
        owner_id = getattr(rule, "created_by_user_id", None) or getattr(rule, "created_by", None)
        if owner_id and db is not None:
            owner_user = db.query(models.User).filter(models.User.id == owner_id).first()
        res = execute_safe_sql(conn, sql_expr, max_rows=5, return_error_class=True, db_session=db, current_user=owner_user)
    except Exception as exc:
        code = _classify_exec_error(exc)
        error_class = getattr(exc, "error_class", None) or type(exc).__name__
        logger.warning("Alert live metric query failed (rule_id=%s, reason=%s, class=%s)", rule.id, code, error_class)
        return {"reason_code": code, "error_class": error_class}

    rows = res.get("rows") or []
    if not rows:
        return {"reason_code": "no_rows"}
    value = _first_numeric_value(rows[0])
    if value is None:
        return {"reason_code": "non_numeric"}
    return {"value": value}


def evaluate_threshold(observed: float, comparison_op: str, threshold: Optional[float]) -> Tuple[bool, str]:
    """Evaluate a deterministic threshold comparison (NR-5.1-A-T02)."""
    if threshold is None:
        return False, "No threshold configured"
    ops = {
        "gt": (observed > threshold, f"{observed:.4g} > {threshold:.4g}"),
        "gte": (observed >= threshold, f"{observed:.4g} >= {threshold:.4g}"),
        "lt": (observed < threshold, f"{observed:.4g} < {threshold:.4g}"),
        "lte": (observed <= threshold, f"{observed:.4g} <= {threshold:.4g}"),
        "eq": (math.isclose(observed, threshold, rel_tol=1e-6), f"{observed:.4g} == {threshold:.4g}"),
    }
    if comparison_op not in ops:
        return False, f"Unsupported comparison operator '{comparison_op}'"
    return ops[comparison_op]


def evaluate_seasonal_anomaly(
    series: List[float],
    z_threshold: float = 2.5,
    seasonal_period: int = 7,
    min_data_points: int = 7,
) -> Dict[str, Any]:
    """
    Evaluate seasonal/baseline-aware anomaly on a time series (NR-5.1-A-T03).
    Returns status ('ok' | 'triggered' | 'insufficient_data'), observed, baseline, z_score, and reason.
    """
    if len(series) < max(2, min_data_points):
        return {
            "status": "insufficient_data",
            "observed": series[-1] if series else None,
            "baseline": None,
            "anomaly_score": None,
            "sample_count": len(series),
            "reason": f"Need at least {min_data_points} data points; got {len(series)}.",
        }

    observed = float(series[-1])
    history = [float(x) for x in series[:-1]]

    # Prefer seasonal lag points if enough history exists; otherwise use full baseline window
    seasonal_points = [
        history[i]
        for i in range(len(history) - seasonal_period, -1, -seasonal_period)
    ] if seasonal_period > 0 and len(history) >= seasonal_period else []

    baseline_pool = seasonal_points if len(seasonal_points) >= 3 else history
    mean_val = sum(baseline_pool) / len(baseline_pool)
    variance = sum((x - mean_val) ** 2 for x in baseline_pool) / len(baseline_pool)
    std_val = math.sqrt(variance)

    if std_val == 0.0:
        is_diff = not math.isclose(observed, mean_val, rel_tol=1e-6)
        z_score = float("inf") if is_diff else 0.0
        triggered = is_diff
    else:
        z_score = abs(observed - mean_val) / std_val
        triggered = z_score >= z_threshold

    return {
        "status": "triggered" if triggered else "ok",
        "observed": observed,
        "baseline": round(mean_val, 4),
        "anomaly_score": round(z_score, 4) if math.isfinite(z_score) else 999.0,
        "sample_count": len(series),
        "reason": (
            f"Observed {observed:.4g} deviates from baseline {mean_val:.4g} (z={z_score:.2f} >= {z_threshold})"
            if triggered
            else f"Observed {observed:.4g} within baseline {mean_val:.4g} (z={z_score:.2f} < {z_threshold})"
        ),
    }


def compute_segment_contributors(segment_breakdown: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """
    Rank governed segment contributions by absolute delta from baseline (NR-5.1-A-T05).
    Each item may include: segment, current_value, baseline_value.
    """
    if not segment_breakdown:
        return []
    ranked: List[Dict[str, Any]] = []
    for item in segment_breakdown:
        seg = str(item.get("segment", "unknown"))
        curr = float(item.get("current_value", 0.0))
        base = float(item.get("baseline_value", 0.0))
        delta = curr - base
        pct_change = ((delta / base) * 100.0) if base != 0 else None
        ranked.append({
            "segment": seg,
            "current_value": round(curr, 4),
            "baseline_value": round(base, 4),
            "delta": round(delta, 4),
            "pct_change": round(pct_change, 2) if pct_change is not None else None,
        })
    ranked.sort(key=lambda x: abs(x["delta"]), reverse=True)
    return ranked[:10]


def is_suppressed_or_muted(rule: models.AlertRule, now: Optional[datetime] = None) -> Tuple[bool, Optional[str]]:
    """Check mute state and cooldown window to prevent alert flooding (NR-5.1-A-T04)."""
    now = now or _utc_now()
    if rule.status == "muted":
        if rule.muted_until is None or rule.muted_until > now:
            return True, "Rule is currently muted"
    if rule.last_triggered_at and rule.cooldown_minutes > 0:
        cooldown_end = rule.last_triggered_at + timedelta(minutes=rule.cooldown_minutes)
        if now < cooldown_end:
            return True, f"Within {rule.cooldown_minutes}m cooldown window"
    return False, None


def filter_authorized_recipients(
    db: Session,
    tenant_id: int,
    recipient_user_ids: Optional[List[int]],
) -> List[int]:
    """Filter out revoked, inactive, or cross-tenant recipients (NR-5.1-A-T06)."""
    if not recipient_user_ids:
        return []
    users = (
        db.query(models.User.id)
        .filter(
            models.User.tenant_id == tenant_id,
            models.User.is_active == True,  # noqa: E712
            models.User.id.in_(recipient_user_ids),
        )
        .all()
    )
    return [u.id for u in users]


def evaluate_alert_rule(
    db: Session,
    rule: models.AlertRule,
    series: Optional[List[float]] = None,
    observed_value: Optional[float] = None,
    segment_breakdown: Optional[List[Dict[str, Any]]] = None,
    source_healthy: bool = True,
    source_error: Optional[str] = None,
    preview_only: bool = False,
) -> Dict[str, Any]:
    """
    Execute an alert rule evaluation (NR-5.1-A-T02..T07).
    Stale or failed sources produce `source_unhealthy` rather than a fabricated anomaly.
    """
    # FE-0.1-A-T03: Suspended tenants execute zero alert evaluations (no SQL, events, or email).
    from dependencies import is_tenant_suspended
    if is_tenant_suspended(db, rule.tenant_id):
        logger.info(
            "Skipping alert evaluation for suspended tenant (rule_id=%s, tenant_id=%s)",
            rule.id, rule.tenant_id,
        )
        return {"run": None, "event": None, "contributors": [], "skipped_reason": "tenant_suspended"}

    now = _utc_now()
    if not source_healthy:
        run = models.AlertEvaluationRun(
            rule_id=rule.id,
            tenant_id=rule.tenant_id,
            status="source_unhealthy",
            sample_count=0,
            error_message=source_error or "Source health check failed",
            evaluated_at=now,
        )
        if not preview_only:
            db.add(run)
            rule.last_evaluated_at = now
            db.commit()
            db.refresh(run)
        return {"run": run, "event": None}

    values = list(series or [])
    if observed_value is not None and not values:
        values = [float(observed_value)]
    elif not values and rule.connection_id and (rule.glossary_term_id or rule.kpi_id):
        # Attempt live metric evaluation from linked glossary term or KPI SQL
        live = _evaluate_live_metric(db, rule)
        if live.get("reason_code"):
            reason_code = live["reason_code"]
            run = models.AlertEvaluationRun(
                rule_id=rule.id,
                tenant_id=rule.tenant_id,
                status="source_unhealthy",
                sample_count=0,
                error_message=f"{reason_code}: {live.get('message') or ALERT_REASON_MESSAGES.get(reason_code, '')}".strip(),
                details_json={
                    "reason_code": reason_code,
                    "reason": live.get("message") or ALERT_REASON_MESSAGES.get(reason_code),
                    "error_class": live.get("error_class"),
                    "preview_only": preview_only,
                },
                evaluated_at=now,
            )
            if not preview_only:
                db.add(run)
                rule.last_evaluated_at = now
                db.commit()
                db.refresh(run)
            return {"run": run, "event": None}
        if live.get("value") is not None:
            values = [float(live["value"])]

    if rule.rule_type == "anomaly":
        eval_res = evaluate_seasonal_anomaly(
            series=values,
            z_threshold=rule.anomaly_z_threshold,
            seasonal_period=rule.seasonal_period_days,
            min_data_points=rule.min_data_points,
        )
        run_status = eval_res["status"]
        obs = eval_res["observed"]
        base = eval_res["baseline"]
        score = eval_res["anomaly_score"]
        sample_count = eval_res["sample_count"]
        reason = eval_res["reason"]
    else:
        if not values:
            run_status = "insufficient_data"
            obs = None
            base = rule.threshold_value
            score = None
            sample_count = 0
            reason = "No data points available for threshold evaluation."
        else:
            obs = float(values[-1])
            base = rule.threshold_value
            score = None
            sample_count = len(values)
            triggered, reason = evaluate_threshold(obs, rule.comparison_op, rule.threshold_value)
            run_status = "triggered" if triggered else "ok"

    suppressed_reason = None
    if run_status == "triggered" and not preview_only:
        is_supp, suppressed_reason = is_suppressed_or_muted(rule, now=now)
        if is_supp:
            run_status = "suppressed"

    contributors = compute_segment_contributors(segment_breakdown)
    details = {"reason": reason, "suppressed_reason": suppressed_reason, "preview_only": preview_only}

    run = models.AlertEvaluationRun(
        rule_id=rule.id,
        tenant_id=rule.tenant_id,
        status=run_status,
        observed_value=obs,
        baseline_value=base,
        anomaly_score=score,
        sample_count=sample_count,
        details_json=details,
        evaluated_at=now,
    )

    event = None
    if not preview_only:
        db.add(run)
        db.flush()
        rule.last_evaluated_at = now

        if run_status == "triggered":
            dedup_raw = f"{rule.tenant_id}:{rule.id}:{now.strftime('%Y-%m-%d-%H')}"
            dedup_key = hashlib.sha256(dedup_raw.encode("utf-8")).hexdigest()[:32]
            authorized_recipients = filter_authorized_recipients(db, rule.tenant_id, rule.recipient_user_ids_json)
            severity = "high" if (score is not None and score >= rule.anomaly_z_threshold * 1.5) else "medium"
            event = models.AlertEvent(
                rule_id=rule.id,
                run_id=run.id,
                tenant_id=rule.tenant_id,
                dedup_key=dedup_key,
                severity=severity,
                title=f"Alert: {rule.name}",
                summary=reason,
                contributors_json=contributors,
                evidence_json={
                    "metric_version": rule.metric_version,
                    "observed_value": obs,
                    "baseline_value": base,
                    "anomaly_score": score,
                    "sample_count": sample_count,
                },
                delivery_status="delivered" if authorized_recipients else "skipped",
                delivered_to_json=authorized_recipients,
                status="open",
                created_at=now,
            )
            db.add(event)
            rule.last_triggered_at = now

        db.commit()
        db.refresh(run)
        if event is not None:
            db.refresh(event)
            # FE-0.1-B-T02: Email is best-effort and never rolls back event persistence.
            send_alert_event_emails(db, rule, event)
            # SI-4.1-A-T04: Best-effort alert delivery to enabled Slack channels.
            try:
                from services.channels import slack_adapter

                slack_adapter.deliver_alert_to_channels(
                    db,
                    tenant_id=rule.tenant_id,
                    rule_name=rule.name,
                    event=event,
                )
            except Exception:
                pass

    return {"run": run, "event": event, "contributors": contributors}


# ---------------------------------------------------------------------------
# FE-0.1-B-T02: Proactive KPI alert email delivery
# ---------------------------------------------------------------------------

def resolve_alert_recipient_emails(db: Session, tenant_id: int, delivered_to: Optional[List[Any]]) -> List[str]:
    """Resolve verified, active same-tenant recipient emails from user IDs and legacy email strings."""
    if not delivered_to:
        return []
    user_ids = [int(v) for v in delivered_to if isinstance(v, int) and not isinstance(v, bool)]
    emails = sorted({v.strip().lower() for v in delivered_to if isinstance(v, str) and v.strip()})
    criteria = []
    if user_ids:
        criteria.append(models.User.id.in_(user_ids))
    if emails:
        criteria.append(models.User.email.in_(emails))
    if not criteria:
        return []
    rows = (
        db.query(models.User.email)
        .filter(
            models.User.tenant_id == tenant_id,
            models.User.is_active == True,  # noqa: E712
            models.User.is_verified == True,  # noqa: E712
            or_(*criteria),
        )
        .all()
    )
    return sorted({r.email for r in rows if r.email})


def send_alert_event_emails(db: Session, rule: models.AlertRule, event: models.AlertEvent) -> int:
    """Send one email per verified recipient for a triggered alert event. Returns delivered count."""
    try:
        recipients = resolve_alert_recipient_emails(db, rule.tenant_id, event.delivered_to_json)
    except Exception:
        logger.warning("Failed to resolve alert recipients (event_id=%s)", event.id, exc_info=True)
        return 0
    if not recipients:
        return 0

    subject = f"[DataSpeakAI] {event.severity.upper()} alert: {rule.name}"
    lines = [
        f"Your KPI alert '{rule.name}' was triggered at {event.created_at.isoformat() if event.created_at else 'now'} UTC.",
        "",
        f"Summary: {event.summary}",
    ]
    evidence = event.evidence_json or {}
    if evidence.get("observed_value") is not None:
        lines.append(f"Observed value: {evidence.get('observed_value')}")
    if evidence.get("baseline_value") is not None:
        lines.append(f"Baseline / threshold: {evidence.get('baseline_value')}")
    lines += ["", "Sign in to DataSpeakAI to acknowledge, mute, or investigate this alert."]
    text_body = "\n".join(lines)

    delivered = 0
    for email in recipients:
        try:
            if email_service.send_email(to=email, subject=subject, text_body=text_body):
                delivered += 1
        except Exception:
            logger.warning("Alert email delivery failed (event_id=%s)", event.id, exc_info=True)
    return delivered


# ---------------------------------------------------------------------------
# FE-0.1-B-T01: Celery Beat dispatcher for active KPI alert rules
# ---------------------------------------------------------------------------

ALERT_CADENCE_INTERVALS = {
    "hourly": timedelta(hours=1),
    "daily": timedelta(days=1),
    "weekly": timedelta(days=7),
}


def _is_rule_due(rule: models.AlertRule, now: datetime) -> bool:
    if rule.last_evaluated_at is None:
        return True
    interval = ALERT_CADENCE_INTERVALS.get((rule.cadence or "daily").lower(), timedelta(days=1))
    return rule.last_evaluated_at + interval <= now


def dispatch_due_alert_rules(db: Session, now: Optional[datetime] = None) -> Dict[str, int]:
    """
    Evaluate active alert rules whose cadence window has elapsed.

    Only rules bound to a live metric source (connection + glossary term or KPI)
    are polled, and suspended tenants are excluded at query time. One failing
    rule never blocks the rest of the batch.
    """
    now = now or _utc_now()
    rules = (
        db.query(models.AlertRule)
        .join(models.Tenant, models.Tenant.id == models.AlertRule.tenant_id)
        .filter(
            models.AlertRule.status.in_(("active", "muted")),
            models.AlertRule.connection_id != None,  # noqa: E711
            or_(models.AlertRule.glossary_term_id != None, models.AlertRule.kpi_id != None),  # noqa: E711
            models.Tenant.status != "suspended",
        )
        .all()
    )
    evaluated = 0
    failed = 0
    for rule in rules:
        if not _is_rule_due(rule, now):
            continue
        try:
            evaluate_alert_rule(db, rule)
            evaluated += 1
        except Exception:
            failed += 1
            db.rollback()
            logger.exception("Scheduled alert evaluation failed (rule_id=%s)", rule.id)
    return {"candidates": len(rules), "evaluated": evaluated, "failed": failed}


@celery_app.task
def dispatch_due_alert_evaluations():
    db = SessionLocal()
    try:
        return dispatch_due_alert_rules(db)
    finally:
        db.close()
