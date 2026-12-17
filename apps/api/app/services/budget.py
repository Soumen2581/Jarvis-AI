"""DB-backed AI budget enforcement — Phase 9 M4.

Uses transactions + row locks. Never treats unknown pricing as zero.
Model output cannot change limits.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.base import LLMMessage
from app.ai.registry import ModelSpec, get_model_registry
from app.core.config import Settings, get_settings
from app.models.budget import AiBudgetLimit, AiBudgetReservation
from app.models.usage import UsageEvent


class BudgetError(Exception):
    pass


class BudgetDenied(BudgetError):
    pass


def _d(value: float | Decimal | int | None) -> Decimal:
    if value is None:
        return Decimal("0")
    return Decimal(str(value))


def estimate_tokens_from_messages(messages: list[LLMMessage]) -> int:
    # Rough chars/4 heuristic — deterministic, not billed as truth
    total = sum(len(m.content or "") for m in messages)
    return max(1, total // 4)


def estimate_cost_usd(
    spec: ModelSpec,
    *,
    tokens_in: int,
    tokens_out: int,
    settings: Settings | None = None,
) -> tuple[Decimal, bool]:
    """Return (estimated_usd, pricing_unknown).

    Unknown prices use AI_UNKNOWN_TOKEN_COST_USD_PER_1K conservatively.
    """
    settings = settings or get_settings()
    unknown = spec.input_price_per_1k is None or (
        tokens_out > 0 and spec.output_price_per_1k is None
    )
    if unknown:
        rate = _d(settings.ai_unknown_token_cost_usd_per_1k)
        est = (rate * _d(tokens_in + tokens_out)) / Decimal("1000")
        # Floor to at least a small positive amount so unknown ≠ free
        return max(est, _d("0.001")), True

    inp = _d(spec.input_price_per_1k) * _d(tokens_in) / Decimal("1000")
    out = _d(spec.output_price_per_1k or 0) * _d(tokens_out) / Decimal("1000")
    return inp + out, False


def actual_cost_usd(
    spec: ModelSpec,
    *,
    tokens_in: int,
    tokens_out: int,
    settings: Settings | None = None,
) -> tuple[Decimal, bool]:
    return estimate_cost_usd(spec, tokens_in=tokens_in, tokens_out=tokens_out, settings=settings)


@dataclass
class BudgetScope:
    user_id: UUID | None = None
    project_id: UUID | None = None
    execution_session_id: UUID | None = None
    conversation_id: UUID | None = None


def _period_start(period: str, now: datetime) -> datetime:
    if period == "monthly":
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if period == "total":
        # Epoch-ish lower bound for lifetime limits
        return datetime(1970, 1, 1, tzinfo=UTC)
    # daily default
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


async def _spent_usd(
    db: AsyncSession,
    *,
    scope_type: str,
    scope_id: UUID | None,
    since: datetime,
) -> Decimal:
    """Committed spend + outstanding reservations in period."""
    usage_filters = [UsageEvent.created_at >= since, UsageEvent.status == "ok"]
    res_filters = [
        AiBudgetReservation.created_at >= since,
        AiBudgetReservation.status == "reserved",
    ]
    if scope_type == "user" and scope_id:
        usage_filters.append(UsageEvent.user_id == scope_id)
        res_filters.append(AiBudgetReservation.user_id == scope_id)
    elif scope_type == "project" and scope_id:
        usage_filters.append(UsageEvent.project_id == scope_id)
        res_filters.append(AiBudgetReservation.project_id == scope_id)
    elif scope_type == "execution" and scope_id:
        usage_filters.append(UsageEvent.execution_session_id == scope_id)
        res_filters.append(AiBudgetReservation.execution_session_id == scope_id)
    elif scope_type == "conversation" and scope_id:
        usage_filters.append(UsageEvent.conversation_id == scope_id)
        res_filters.append(AiBudgetReservation.conversation_id == scope_id)
    # global: no extra filter

    used = await db.scalar(
        select(func.coalesce(func.sum(UsageEvent.cost_usd), 0)).where(and_(*usage_filters))
    )
    reserved = await db.scalar(
        select(func.coalesce(func.sum(AiBudgetReservation.estimated_usd), 0)).where(
            and_(*res_filters)
        )
    )
    return _d(used) + _d(reserved)


async def ensure_default_global_limits(db: AsyncSession, settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    for period, amount in (
        ("daily", settings.ai_daily_budget_usd),
        ("monthly", settings.ai_monthly_budget_usd),
    ):
        existing = await db.scalar(
            select(AiBudgetLimit).where(
                AiBudgetLimit.scope_type == "global",
                AiBudgetLimit.scope_id.is_(None),
                AiBudgetLimit.period == period,
            )
        )
        if existing is None:
            db.add(
                AiBudgetLimit(
                    scope_type="global",
                    scope_id=None,
                    period=period,
                    limit_usd=_d(amount),
                    warn_ratio=_d(settings.ai_budget_warn_ratio),
                    max_request_usd=_d(settings.ai_max_request_usd),
                    enabled="true",
                )
            )
            await db.flush()


async def list_applicable_limits(
    db: AsyncSession, scope: BudgetScope
) -> list[AiBudgetLimit]:
    await ensure_default_global_limits(db)
    clauses = [
        and_(AiBudgetLimit.scope_type == "global", AiBudgetLimit.scope_id.is_(None)),
    ]
    if scope.user_id:
        clauses.append(
            and_(AiBudgetLimit.scope_type == "user", AiBudgetLimit.scope_id == scope.user_id)
        )
    if scope.project_id:
        clauses.append(
            and_(
                AiBudgetLimit.scope_type == "project",
                AiBudgetLimit.scope_id == scope.project_id,
            )
        )
    if scope.execution_session_id:
        clauses.append(
            and_(
                AiBudgetLimit.scope_type == "execution",
                AiBudgetLimit.scope_id == scope.execution_session_id,
            )
        )
    if scope.conversation_id:
        clauses.append(
            and_(
                AiBudgetLimit.scope_type == "conversation",
                AiBudgetLimit.scope_id == scope.conversation_id,
            )
        )
    result = await db.execute(
        select(AiBudgetLimit)
        .where(AiBudgetLimit.enabled == "true", or_(*clauses))
        .with_for_update()
    )
    return list(result.scalars().all())


async def reserve_budget(
    db: AsyncSession,
    *,
    spec: ModelSpec,
    estimated_usd: Decimal,
    pricing_unknown: bool,
    task_class: str,
    routing_tier: str | None,
    routing_rationale: str | None,
    scope: BudgetScope,
    client_request_id: str | None = None,
    settings: Settings | None = None,
) -> AiBudgetReservation:
    settings = settings or get_settings()
    if client_request_id:
        prior = await db.scalar(
            select(AiBudgetReservation).where(
                AiBudgetReservation.client_request_id == client_request_id
            )
        )
        if prior is not None:
            if prior.status == "committed":
                raise BudgetDenied("Request already completed (idempotent)")
            if prior.status == "reserved":
                return prior
            if prior.status == "denied":
                raise BudgetDenied(prior.denial_reason or "Previously denied")

    if estimated_usd <= 0 and pricing_unknown:
        estimated_usd = _d("0.001")

    max_req = _d(settings.ai_max_request_usd)
    if estimated_usd > max_req:
        denial = (
            f"Estimated cost ${estimated_usd} exceeds max request ${max_req}"
            + (" (pricing unknown — conservative estimate)" if pricing_unknown else "")
        )
        res = AiBudgetReservation(
            client_request_id=client_request_id,
            status="denied",
            estimated_usd=estimated_usd,
            provider=spec.provider,
            model=spec.model,
            task_class=task_class,
            routing_tier=routing_tier,
            routing_rationale=routing_rationale,
            user_id=scope.user_id,
            project_id=scope.project_id,
            execution_session_id=scope.execution_session_id,
            conversation_id=scope.conversation_id,
            denial_reason=denial,
            pricing_unknown="true" if pricing_unknown else "false",
        )
        db.add(res)
        await db.flush()
        await _record_denial_event(db, res, denial)
        raise BudgetDenied(denial)

    now = datetime.now(UTC)
    limits = await list_applicable_limits(db, scope)
    for limit in limits:
        since = _period_start(limit.period, now)
        spent = await _spent_usd(
            db, scope_type=limit.scope_type, scope_id=limit.scope_id, since=since
        )
        if limit.max_request_usd is not None and estimated_usd > _d(limit.max_request_usd):
            denial = (
                f"Estimated ${estimated_usd} exceeds {limit.scope_type} max_request "
                f"${limit.max_request_usd}"
            )
            res = AiBudgetReservation(
                client_request_id=client_request_id,
                status="denied",
                estimated_usd=estimated_usd,
                provider=spec.provider,
                model=spec.model,
                task_class=task_class,
                routing_tier=routing_tier,
                routing_rationale=routing_rationale,
                user_id=scope.user_id,
                project_id=scope.project_id,
                execution_session_id=scope.execution_session_id,
                conversation_id=scope.conversation_id,
                denial_reason=denial,
                pricing_unknown="true" if pricing_unknown else "false",
            )
            db.add(res)
            await db.flush()
            await _record_denial_event(db, res, denial)
            raise BudgetDenied(denial)
        if spent + estimated_usd > _d(limit.limit_usd):
            denial = (
                f"Hard budget exceeded for {limit.scope_type}/{limit.period}: "
                f"spent=${spent} + est=${estimated_usd} > limit=${limit.limit_usd}"
            )
            res = AiBudgetReservation(
                client_request_id=client_request_id,
                status="denied",
                estimated_usd=estimated_usd,
                provider=spec.provider,
                model=spec.model,
                task_class=task_class,
                routing_tier=routing_tier,
                routing_rationale=routing_rationale,
                user_id=scope.user_id,
                project_id=scope.project_id,
                execution_session_id=scope.execution_session_id,
                conversation_id=scope.conversation_id,
                denial_reason=denial,
                pricing_unknown="true" if pricing_unknown else "false",
            )
            db.add(res)
            await db.flush()
            await _record_denial_event(db, res, denial)
            raise BudgetDenied(denial)

    res = AiBudgetReservation(
        client_request_id=client_request_id,
        status="reserved",
        estimated_usd=estimated_usd,
        provider=spec.provider,
        model=spec.model,
        task_class=task_class,
        routing_tier=routing_tier,
        routing_rationale=routing_rationale,
        user_id=scope.user_id,
        project_id=scope.project_id,
        execution_session_id=scope.execution_session_id,
        conversation_id=scope.conversation_id,
        pricing_unknown="true" if pricing_unknown else "false",
    )
    db.add(res)
    await db.flush()
    return res


async def _record_denial_event(
    db: AsyncSession, reservation: AiBudgetReservation, denial: str
) -> None:
    event = UsageEvent(
        provider=reservation.provider,
        model=reservation.model,
        tokens_in=0,
        tokens_out=0,
        cost_usd=Decimal("0"),
        task_class=reservation.task_class,
        routing_tier=reservation.routing_tier,
        routing_rationale=reservation.routing_rationale,
        estimated_cost_usd=reservation.estimated_usd,
        reservation_id=reservation.id,
        user_id=reservation.user_id,
        project_id=reservation.project_id,
        execution_session_id=reservation.execution_session_id,
        conversation_id=reservation.conversation_id,
        client_request_id=reservation.client_request_id,
        status="denied",
        failure_reason=denial,
        pricing_unknown=reservation.pricing_unknown,
    )
    db.add(event)
    await db.flush()
    reservation.usage_event_id = event.id
    await db.flush()


async def release_reservation(
    db: AsyncSession, reservation: AiBudgetReservation, *, reason: str | None = None
) -> None:
    if reservation.status != "reserved":
        return
    reservation.status = "released"
    reservation.denial_reason = reason
    reservation.updated_at = datetime.now(UTC)
    await db.flush()


async def commit_reservation(
    db: AsyncSession,
    reservation: AiBudgetReservation,
    *,
    actual_usd: Decimal,
    tokens_in: int,
    tokens_out: int,
    task_id: UUID | None = None,
    failure: bool = False,
    failure_reason: str | None = None,
) -> UsageEvent:
    if reservation.client_request_id:
        existing = await db.scalar(
            select(UsageEvent).where(
                UsageEvent.client_request_id == reservation.client_request_id,
                UsageEvent.status == "ok",
            )
        )
        if existing is not None:
            reservation.status = "committed"
            reservation.usage_event_id = existing.id
            reservation.actual_usd = existing.cost_usd
            await db.flush()
            return existing

    event = UsageEvent(
        provider=reservation.provider,
        model=reservation.model,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        cost_usd=actual_usd if not failure else Decimal("0"),
        task_id=task_id,
        task_class=reservation.task_class,
        routing_tier=reservation.routing_tier,
        routing_rationale=reservation.routing_rationale,
        estimated_cost_usd=reservation.estimated_usd,
        reservation_id=reservation.id,
        user_id=reservation.user_id,
        project_id=reservation.project_id,
        execution_session_id=reservation.execution_session_id,
        conversation_id=reservation.conversation_id,
        client_request_id=reservation.client_request_id,
        status="failed" if failure else "ok",
        failure_reason=failure_reason,
        pricing_unknown=reservation.pricing_unknown,
        extra_data={"reconciled": True},
    )
    db.add(event)
    await db.flush()
    reservation.status = "released" if failure else "committed"
    reservation.actual_usd = actual_usd if not failure else Decimal("0")
    reservation.usage_event_id = event.id
    reservation.updated_at = datetime.now(UTC)
    await db.flush()
    return event


async def metered_embedding(
    db: AsyncSession,
    *,
    texts: list[str],
    provider_name: str,
    model: str,
    embed_fn,
    project_id: UUID | None = None,
    user_id: UUID | None = None,
    client_request_id: str | None = None,
    settings: Settings | None = None,
) -> list[list[float]]:
    """Reserve budget around an embedding provider call (bypass audit for raw OpenAI)."""
    settings = settings or get_settings()
    registry = get_model_registry()
    spec = registry.get(provider_name, model) or ModelSpec(
        provider=provider_name,
        model=model,
        capabilities=["embed"],
        input_price_per_1k=None,
        output_price_per_1k=None,
        suitable_tasks=["embedding"],
        pricing_source="unknown_model",
    )
    tokens_in = max(1, sum(len(t or "") for t in texts) // 4)
    estimated, pricing_unknown = estimate_cost_usd(
        spec, tokens_in=tokens_in, tokens_out=0, settings=settings
    )
    scope = BudgetScope(user_id=user_id, project_id=project_id)
    reservation = None
    if settings.ai_budget_enforcement:
        reservation = await reserve_budget(
            db,
            spec=spec,
            estimated_usd=estimated,
            pricing_unknown=pricing_unknown,
            task_class="embedding",
            routing_tier="economy",
            routing_rationale="embedding via metered_embedding",
            scope=scope,
            client_request_id=client_request_id,
            settings=settings,
        )
    try:
        vectors = await embed_fn(texts)
    except Exception as exc:
        if reservation is not None:
            await commit_reservation(
                db,
                reservation,
                actual_usd=Decimal("0"),
                tokens_in=0,
                tokens_out=0,
                failure=True,
                failure_reason=str(exc),
            )
        raise
    actual, _ = actual_cost_usd(spec, tokens_in=tokens_in, tokens_out=0, settings=settings)
    if reservation is not None:
        await commit_reservation(
            db,
            reservation,
            actual_usd=actual,
            tokens_in=tokens_in,
            tokens_out=0,
        )
    elif not settings.ai_budget_enforcement:
        db.add(
            UsageEvent(
                provider=provider_name,
                model=model,
                tokens_in=tokens_in,
                tokens_out=0,
                cost_usd=actual,
                task_class="embedding",
                routing_tier="economy",
                estimated_cost_usd=estimated,
                user_id=user_id,
                project_id=project_id,
                client_request_id=client_request_id,
                status="ok",
                pricing_unknown="true" if pricing_unknown else "false",
            )
        )
        await db.flush()
    return vectors


async def metered_audio(
    db: AsyncSession,
    *,
    task_class: str,
    provider_name: str,
    model: str,
    estimated_tokens: int,
    call_fn,
    project_id: UUID | None = None,
    client_request_id: str | None = None,
    settings: Settings | None = None,
) -> Any:
    """Budget gate for STT/TTS (unknown audio pricing → conservative)."""
    settings = settings or get_settings()
    registry = get_model_registry()
    spec = registry.get(provider_name if provider_name != "openai_whisper" else "openai", model)
    if spec is None:
        spec = registry.get("openai", model) or ModelSpec(
            provider="openai",
            model=model,
            capabilities=[task_class],
            input_price_per_1k=None,
            output_price_per_1k=None,
            suitable_tasks=[task_class],
            pricing_source="unknown_model",
        )
    estimated, pricing_unknown = estimate_cost_usd(
        spec, tokens_in=max(1, estimated_tokens), tokens_out=0, settings=settings
    )
    scope = BudgetScope(project_id=project_id)
    reservation = None
    if settings.ai_budget_enforcement:
        reservation = await reserve_budget(
            db,
            spec=spec,
            estimated_usd=estimated,
            pricing_unknown=pricing_unknown,
            task_class=task_class,
            routing_tier="standard",
            routing_rationale=f"{task_class} via metered_audio",
            scope=scope,
            client_request_id=client_request_id,
            settings=settings,
        )
    try:
        result = await call_fn()
    except Exception as exc:
        if reservation is not None:
            await commit_reservation(
                db,
                reservation,
                actual_usd=Decimal("0"),
                tokens_in=0,
                tokens_out=0,
                failure=True,
                failure_reason=str(exc),
            )
        raise
    actual, _ = actual_cost_usd(
        spec, tokens_in=max(1, estimated_tokens), tokens_out=0, settings=settings
    )
    if reservation is not None:
        await commit_reservation(
            db,
            reservation,
            actual_usd=actual,
            tokens_in=max(1, estimated_tokens),
            tokens_out=0,
        )
    return result


async def upsert_budget_limit(
    db: AsyncSession,
    *,
    scope_type: str,
    scope_id: UUID | None,
    period: str,
    limit_usd: Decimal,
    warn_ratio: Decimal | None = None,
    max_request_usd: Decimal | None = None,
    enabled: bool = True,
    actor_user_id: UUID | None = None,
    target_user_id: UUID | None = None,
) -> AiBudgetLimit:
    """Upsert budget limit. Cross-user authorization is enforced at the API layer."""
    del actor_user_id, target_user_id  # reserved for audit trail
    settings = get_settings()
    scope_clause = (
        AiBudgetLimit.scope_id == scope_id
        if scope_id is not None
        else AiBudgetLimit.scope_id.is_(None)
    )
    existing = await db.scalar(
        select(AiBudgetLimit).where(
            AiBudgetLimit.scope_type == scope_type,
            scope_clause,
            AiBudgetLimit.period == period,
        )
    )
    if existing is None:
        existing = AiBudgetLimit(
            scope_type=scope_type,
            scope_id=scope_id,
            period=period,
            limit_usd=_d(limit_usd),
            warn_ratio=_d(warn_ratio if warn_ratio is not None else settings.ai_budget_warn_ratio),
            max_request_usd=_d(max_request_usd) if max_request_usd is not None else _d(settings.ai_max_request_usd),
            enabled="true" if enabled else "false",
        )
        db.add(existing)
    else:
        existing.limit_usd = _d(limit_usd)
        if warn_ratio is not None:
            existing.warn_ratio = _d(warn_ratio)
        if max_request_usd is not None:
            existing.max_request_usd = _d(max_request_usd)
        existing.enabled = "true" if enabled else "false"
        existing.updated_at = datetime.now(UTC)
    await db.flush()
    return existing


async def usage_summary(
    db: AsyncSession,
    *,
    project_id: UUID | None = None,
    user_id: UUID | None = None,
    days: int = 30,
) -> dict[str, Any]:
    since = datetime.now(UTC) - timedelta(days=days)
    filters = [UsageEvent.created_at >= since]
    if project_id:
        filters.append(UsageEvent.project_id == project_id)
    if user_id:
        filters.append(UsageEvent.user_id == user_id)

    rows = list(
        (
            await db.execute(select(UsageEvent).where(and_(*filters)).order_by(UsageEvent.created_at.desc()).limit(500))
        ).scalars().all()
    )
    by_model: dict[str, dict[str, Any]] = {}
    total_cost = Decimal("0")
    total_tokens = 0
    denied = 0
    for r in rows:
        key = f"{r.provider}/{r.model}"
        bucket = by_model.setdefault(
            key, {"provider": r.provider, "model": r.model, "cost_usd": 0.0, "tokens": 0, "calls": 0}
        )
        if r.status == "ok":
            bucket["cost_usd"] = float(_d(bucket["cost_usd"]) + _d(r.cost_usd))
            bucket["tokens"] += int(r.tokens_in) + int(r.tokens_out)
            total_cost += _d(r.cost_usd)
            total_tokens += int(r.tokens_in) + int(r.tokens_out)
        bucket["calls"] += 1
        if r.status == "denied":
            denied += 1

    day_start = _period_start("daily", datetime.now(UTC))
    month_start = _period_start("monthly", datetime.now(UTC))
    day_spend = await _spent_usd(db, scope_type="global", scope_id=None, since=day_start)
    # For day_spend, outstanding reservations counted — for display of committed only:
    day_committed = await db.scalar(
        select(func.coalesce(func.sum(UsageEvent.cost_usd), 0)).where(
            UsageEvent.created_at >= day_start, UsageEvent.status == "ok"
        )
    )
    month_committed = await db.scalar(
        select(func.coalesce(func.sum(UsageEvent.cost_usd), 0)).where(
            UsageEvent.created_at >= month_start, UsageEvent.status == "ok"
        )
    )
    settings = get_settings()
    await ensure_default_global_limits(db, settings)
    limits = list(
        (
            await db.execute(
                select(AiBudgetLimit).where(AiBudgetLimit.scope_type == "global")
            )
        ).scalars().all()
    )
    return {
        "total_cost_usd": float(total_cost),
        "total_tokens": total_tokens,
        "denied_or_failed_events": denied,
        "by_model": list(by_model.values()),
        "daily_spend_usd": float(_d(day_committed)),
        "monthly_spend_usd": float(_d(month_committed)),
        "daily_budget_usd": settings.ai_daily_budget_usd,
        "monthly_budget_usd": settings.ai_monthly_budget_usd,
        "daily_remaining_usd": max(0.0, settings.ai_daily_budget_usd - float(_d(day_committed))),
        "monthly_remaining_usd": max(
            0.0, settings.ai_monthly_budget_usd - float(_d(month_committed))
        ),
        "warn_ratio": settings.ai_budget_warn_ratio,
        "max_request_usd": settings.ai_max_request_usd,
        "limits": [
            {
                "id": str(lim.id),
                "scope_type": lim.scope_type,
                "scope_id": str(lim.scope_id) if lim.scope_id else None,
                "period": lim.period,
                "limit_usd": float(lim.limit_usd),
                "warn_ratio": float(lim.warn_ratio),
                "max_request_usd": float(lim.max_request_usd) if lim.max_request_usd else None,
                "enabled": lim.enabled == "true",
            }
            for lim in limits
        ],
        "outstanding_reservations_usd": float(day_spend - _d(day_committed)),
        "pricing_note": "Configured estimate prices — not live market quotes.",
    }
