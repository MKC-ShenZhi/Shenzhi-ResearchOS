"""Read-only Token usage and estimated cost aggregation over agent_usage_projections."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import and_, bindparam, or_, select, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.errors import BusinessError
from app.core.time import utc_now
from app.models.agent_entitlements import OwnerEntitlementRow, UsageProjectionRow
from app.schemas.model_metadata import ModelMetadata
from app.services.model_metadata import (
    SHANGHAI_TZ,
    default_pricing_options,
    estimate_call_cost_cny,
    load_all_model_metadata,
    match_price_tier,
    parse_provider_groups,
    provider_source_states,
)

DISCLAIMER_TEXT = (
    '参考花销优先基于在线刷新缓存单价（未刷新或失败时自动回退随包静态价格快照）与已观测输入/输出 Token（measured + partial）估算；'
    'unknown 与 estimated 用量调用不参与当前核价，未扣除缓存折扣，缺单价或未命中档位模型按 ¥0 折算，实际费用以供应商账单为准。'
)


class UsageWindowView(BaseModel):
    from_at: datetime
    to_at: datetime
    granularity: Literal['day'] = 'day'


class PricingBasisView(BaseModel):
    currency: Literal['CNY'] = 'CNY'
    usd_to_cny: float
    price_mode: Literal['member', 'standard']
    provider_groups: dict[str, str]
    unpriced_models: list[str]
    source_states: dict[str, Literal['live', 'stale', 'snapshot']] = Field(default_factory=dict)
    disclaimer: str = DISCLAIMER_TEXT


class UsageTotalsView(BaseModel):
    calls: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_cny: float
    partial_calls: int
    unknown_calls: int
    estimated_calls: int = 0
    estimated_calls: int
    unpriced_calls: int


class UsageTrendPoint(BaseModel):
    date: str
    calls: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_cny: float


class ProviderUsageRow(BaseModel):
    provider_id: str
    calls: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_cny: float
    unpriced_calls: int


class ModelUsageRow(BaseModel):
    model_id: str
    provider_id: str
    label: str
    calls: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_cny: float
    pricing_tier_used: str | None
    unit_currency: str | None
    priced: bool


class PurposeUsageRow(BaseModel):
    purpose: str
    calls: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_cny: float


class UsageSummaryResponse(BaseModel):
    window: UsageWindowView
    pricing_basis: PricingBasisView
    totals: UsageTotalsView
    trend: list[UsageTrendPoint]
    by_provider: list[ProviderUsageRow]
    by_model: list[ModelUsageRow]
    by_purpose: list[PurposeUsageRow]


class UserUsageRow(BaseModel):
    owner_id: str
    user_id: str | None
    email: str | None
    name: str | None
    plan_id: str | None
    calls: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_cny: float
    partial_calls: int
    unknown_calls: int
    estimated_calls: int = 0


class UserUsagePageResponse(BaseModel):
    window: UsageWindowView
    pricing_basis: PricingBasisView
    items: list[UserUsageRow]
    total: int
    page: int
    page_size: int


@dataclass
class _EvaluatedCall:
    owner_id: str
    provider_id: str
    model_id: str
    purpose: str
    started_at: datetime
    usage_status: str
    has_usage: bool
    prompt_tokens: int
    completion_tokens: int
    cost_cny: float
    priced: bool
    tier_label: str | None
    unit_currency: str | None


def resolve_usage_window(from_at: datetime | None, to_at: datetime | None) -> tuple[datetime, datetime]:
    if any(value is not None and value.utcoffset() is None for value in (from_at, to_at)):
        raise BusinessError(20001, 'TIMEZONE_REQUIRED', 422)
    end = to_at.astimezone(timezone.utc) if to_at is not None else utc_now()
    start = from_at.astimezone(timezone.utc) if from_at is not None else end - timedelta(days=7)
    if start >= end or end - start > timedelta(days=31):
        raise BusinessError(20001, 'TIME_WINDOW_INVALID', 422)
    return start, end


def resolve_pricing_params(
    price_mode: str | None,
    usd_to_cny: float | None,
    provider_groups: str | None,
) -> tuple[Literal['member', 'standard'], float, dict[str, str]]:
    default_mode, default_rate, default_groups = default_pricing_options()
    mode = (price_mode or default_mode).strip().lower()
    if mode not in ('member', 'standard'):
        raise BusinessError(20001, '计价档位必须是 member 或 standard', 422)
    rate = default_rate if usd_to_cny is None else usd_to_cny
    if rate <= 0 or rate > 1000:
        raise BusinessError(20001, '汇率必须为正数', 422)
    merged_groups = dict(default_groups)
    merged_groups.update(parse_provider_groups(provider_groups))
    return mode, rate, merged_groups  # type: ignore[return-value]


def validate_usage_params(
    *,
    from_at: datetime | None = None,
    to_at: datetime | None = None,
    purpose: str | None = None,
    price_mode: str | None = None,
    usd_to_cny: float | None = None,
    provider_groups: str | None = None,
    sort_by: str = 'estimated_cost_cny',
    order: str = 'desc',
) -> None:
    resolve_usage_window(from_at, to_at)
    resolve_pricing_params(price_mode, usd_to_cny, provider_groups)
    clean_purpose = purpose.strip() if purpose and purpose.strip() else None
    if clean_purpose is not None and clean_purpose not in ('main', 'summary'):
        raise BusinessError(20001, '用途参数不合法', 422)
    if sort_by not in ('estimated_cost_cny', 'total_tokens', 'calls'):
        raise BusinessError(20001, '排序字段不合法', 422)
    if order not in ('desc', 'asc'):
        raise BusinessError(20001, '排序方向不合法', 422)


def _parse_started_at(value: object) -> datetime | None:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and value:
        try:
            dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError:
            return None
    else:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


async def _load_evaluated_calls(
    db,
    start: datetime,
    end: datetime,
    *,
    provider_id: str | None = None,
    model_id: str | None = None,
    purpose: str | None = None,
    price_mode: Literal['member', 'standard'] = 'member',
    usd_to_cny: float = 7.2,
    provider_groups: dict[str, str] | None = None,
) -> tuple[list[_EvaluatedCall], list[str]]:
    purpose = purpose.strip() if purpose and purpose.strip() else None
    provider_id = provider_id.strip() if provider_id and provider_id.strip() else None
    model_id = model_id.strip() if model_id and model_id.strip() else None
    if purpose is not None and purpose not in ('main', 'summary'):
        raise BusinessError(20001, '用途参数不合法', 422)

    stmt = select(UsageProjectionRow.call_id, UsageProjectionRow.payload).where(
        or_(
            UsageProjectionRow.started_at.is_(None),
            and_(UsageProjectionRow.started_at >= start, UsageProjectionRow.started_at < end),
        )
    )
    rows = (await db.execute(stmt)).all()
    metadata_map = load_all_model_metadata()
    groups = provider_groups or {}
    calls: list[_EvaluatedCall] = []
    unpriced_models: set[str] = set()

    for _call_id, payload in rows:
        if not isinstance(payload, dict):
            continue
        identity = payload.get('capability_identity')
        if not isinstance(identity, dict) or identity.get('kind') != 'model':
            continue
        started_at = _parse_started_at(payload.get('started_at'))
        if started_at is None or started_at < start or started_at >= end:
            continue

        call_model = str(
            identity.get('registry_model_id')
            or str(payload.get('capability_id') or '').removeprefix('model:')
        )
        call_provider = str(
            payload.get('provider_id')
            or identity.get('provider_id')
            or call_model.partition('/')[0]
        )
        call_purpose = str(payload.get('purpose') or 'main')
        if provider_id and call_provider != provider_id:
            continue
        if model_id and call_model != model_id:
            continue
        if purpose and call_purpose != purpose:
            continue

        status = str(payload.get('usage_status') or 'unknown')
        has_usage = status in ('measured', 'partial')
        if has_usage:
            raw_prompt = payload.get('prompt_tokens')
            raw_completion = payload.get('completion_tokens')
            prompt = raw_prompt if isinstance(raw_prompt, int) and raw_prompt >= 0 else 0
            completion = raw_completion if isinstance(raw_completion, int) and raw_completion >= 0 else 0
            meta = metadata_map.get(call_model, ModelMetadata())
            tier = match_price_tier(
                meta,
                started_at=started_at,
                prompt_tokens=prompt,
                price_mode=price_mode,
                provider_group=groups.get(call_provider),
            )
            priced = tier is not None
            if not priced:
                unpriced_models.add(call_model)
            cost = estimate_call_cost_cny(
                tier,
                prompt_tokens=prompt,
                completion_tokens=completion,
                usd_to_cny=usd_to_cny,
            )
        else:
            # Unknown / estimated / unsettled usage is never marked as priced-at-0.
            prompt = 0
            completion = 0
            tier = None
            priced = False
            cost = 0.0

        calls.append(_EvaluatedCall(
            owner_id=str(payload.get('owner_id') or ''),
            provider_id=call_provider,
            model_id=call_model,
            purpose=call_purpose,
            started_at=started_at,
            usage_status=status,
            has_usage=has_usage,
            prompt_tokens=prompt,
            completion_tokens=completion,
            cost_cny=cost,
            priced=priced,
            tier_label=tier.label if tier else None,
            unit_currency=tier.currency if tier else None,
        ))
    return calls, sorted(unpriced_models)


async def usage_summary(
    db,
    *,
    from_at: datetime | None = None,
    to_at: datetime | None = None,
    provider_id: str | None = None,
    model_id: str | None = None,
    purpose: str | None = None,
    price_mode: str | None = None,
    usd_to_cny: float | None = None,
    provider_groups: str | None = None,
) -> UsageSummaryResponse:
    start, end = resolve_usage_window(from_at, to_at)
    mode, rate, groups = resolve_pricing_params(price_mode, usd_to_cny, provider_groups)
    calls, unpriced_models = await _load_evaluated_calls(
        db,
        start,
        end,
        provider_id=provider_id,
        model_id=model_id,
        purpose=purpose,
        price_mode=mode,
        usd_to_cny=rate,
        provider_groups=groups,
    )

    total_prompt = 0
    total_completion = 0
    total_cost = 0.0
    partial_calls = 0
    unknown_calls = 0
    estimated_calls = 0
    unpriced_calls = 0

    trend_agg: dict[str, dict] = {}
    day_cursor = start.astimezone(SHANGHAI_TZ).date()
    end_day = (end - timedelta(microseconds=1)).astimezone(SHANGHAI_TZ).date()
    while day_cursor <= end_day:
        trend_agg[day_cursor.isoformat()] = {'calls': 0, 'prompt': 0, 'completion': 0, 'cost': 0.0}
        day_cursor += timedelta(days=1)

    provider_agg: dict[str, dict] = defaultdict(lambda: {
        'calls': 0, 'prompt': 0, 'completion': 0, 'cost': 0.0, 'unpriced': 0,
    })
    model_agg: dict[str, dict] = defaultdict(lambda: {
        'provider_id': '', 'calls': 0, 'prompt': 0, 'completion': 0, 'cost': 0.0,
        'tier_counts': defaultdict(int), 'currency': None, 'priced_calls': 0,
    })
    purpose_agg: dict[str, dict] = defaultdict(lambda: {
        'calls': 0, 'prompt': 0, 'completion': 0, 'cost': 0.0,
    })

    for item in calls:
        total_prompt += item.prompt_tokens
        total_completion += item.completion_tokens
        total_cost += item.cost_cny
        if item.usage_status == 'partial':
            partial_calls += 1
        elif item.usage_status == 'unknown':
            unknown_calls += 1
        elif item.usage_status == 'estimated':
            estimated_calls += 1
        if item.has_usage and not item.priced:
            unpriced_calls += 1

        day_key = item.started_at.astimezone(SHANGHAI_TZ).date().isoformat()
        day_row = trend_agg.setdefault(day_key, {'calls': 0, 'prompt': 0, 'completion': 0, 'cost': 0.0})
        day_row['calls'] += 1
        day_row['prompt'] += item.prompt_tokens
        day_row['completion'] += item.completion_tokens
        day_row['cost'] += item.cost_cny

        prow = provider_agg[item.provider_id]
        prow['calls'] += 1
        prow['prompt'] += item.prompt_tokens
        prow['completion'] += item.completion_tokens
        prow['cost'] += item.cost_cny
        if item.has_usage and not item.priced:
            prow['unpriced'] += 1

        mrow = model_agg[item.model_id]
        mrow['provider_id'] = item.provider_id
        mrow['calls'] += 1
        mrow['prompt'] += item.prompt_tokens
        mrow['completion'] += item.completion_tokens
        mrow['cost'] += item.cost_cny
        if item.priced:
            mrow['priced_calls'] += 1
        if item.tier_label:
            mrow['tier_counts'][item.tier_label] += 1
        if item.unit_currency and not mrow['currency']:
            mrow['currency'] = item.unit_currency

        pur_row = purpose_agg[item.purpose]
        pur_row['calls'] += 1
        pur_row['prompt'] += item.prompt_tokens
        pur_row['completion'] += item.completion_tokens
        pur_row['cost'] += item.cost_cny

    trend = [
        UsageTrendPoint(
            date=date_key,
            calls=row['calls'],
            prompt_tokens=row['prompt'],
            completion_tokens=row['completion'],
            total_tokens=row['prompt'] + row['completion'],
            estimated_cost_cny=round(row['cost'], 4),
        )
        for date_key, row in sorted(trend_agg.items())
    ]

    provider_rows = sorted(
        (
            ProviderUsageRow(
                provider_id=pid,
                calls=row['calls'],
                prompt_tokens=row['prompt'],
                completion_tokens=row['completion'],
                total_tokens=row['prompt'] + row['completion'],
                estimated_cost_cny=round(row['cost'], 4),
                unpriced_calls=row['unpriced'],
            )
            for pid, row in provider_agg.items()
        ),
        key=lambda r: (-r.estimated_cost_cny, -r.total_tokens, r.provider_id),
    )

    model_rows = []
    for mid, row in model_agg.items():
        tier_label = None
        if row['tier_counts']:
            tier_label = max(row['tier_counts'].items(), key=lambda kv: (kv[1], kv[0]))[0]
        model_rows.append(ModelUsageRow(
            model_id=mid,
            provider_id=row['provider_id'],
            label=mid.partition('/')[2] or mid,
            calls=row['calls'],
            prompt_tokens=row['prompt'],
            completion_tokens=row['completion'],
            total_tokens=row['prompt'] + row['completion'],
            estimated_cost_cny=round(row['cost'], 4),
            pricing_tier_used=tier_label,
            unit_currency=row['currency'],
            priced=row['priced_calls'] > 0,
        ))
    model_rows.sort(key=lambda r: (-r.estimated_cost_cny, -r.total_tokens, r.model_id))

    purpose_rows = sorted(
        (
            PurposeUsageRow(
                purpose=pur,
                calls=row['calls'],
                prompt_tokens=row['prompt'],
                completion_tokens=row['completion'],
                total_tokens=row['prompt'] + row['completion'],
                estimated_cost_cny=round(row['cost'], 4),
            )
            for pur, row in purpose_agg.items()
        ),
        key=lambda r: (-r.estimated_cost_cny, -r.total_tokens, r.purpose),
    )

    return UsageSummaryResponse(
        window=UsageWindowView(from_at=start, to_at=end),
        pricing_basis=PricingBasisView(
            usd_to_cny=rate,
            price_mode=mode,
            provider_groups=groups,
            unpriced_models=unpriced_models,
            source_states=provider_source_states(),
        ),
        totals=UsageTotalsView(
            calls=len(calls),
            prompt_tokens=total_prompt,
            completion_tokens=total_completion,
            total_tokens=total_prompt + total_completion,
            estimated_cost_cny=round(total_cost, 4),
            partial_calls=partial_calls,
            unknown_calls=unknown_calls,
            estimated_calls=estimated_calls,
            unpriced_calls=unpriced_calls,
        ),
        trend=trend,
        by_provider=provider_rows,
        by_model=model_rows,
        by_purpose=purpose_rows,
    )


async def _load_owner_profiles(db, owner_ids: list[str]) -> tuple[dict[str, str], dict[str, tuple[str | None, str | None]]]:
    plans: dict[str, str] = {}
    users: dict[str, tuple[str | None, str | None]] = {}
    if not owner_ids:
        return plans, users
    entitlements = (
        await db.execute(
            select(OwnerEntitlementRow.owner_id, OwnerEntitlementRow.plan_id)
            .where(OwnerEntitlementRow.owner_id.in_(owner_ids))
        )
    ).all()
    for owner_id, plan_id in entitlements:
        plans[owner_id] = plan_id

    user_ids = [oid.removeprefix('user:') for oid in owner_ids if oid.startswith('user:')]
    if user_ids:
        try:
            stmt = text('SELECT id, email, name FROM "user" WHERE id IN :ids').bindparams(
                bindparam('ids', expanding=True)
            )
            rows = (await db.execute(stmt, {'ids': user_ids})).all()
            for uid, email, name in rows:
                users[uid] = (email, name)
        except SQLAlchemyError:
            pass
    return plans, users


async def usage_users(
    db,
    *,
    from_at: datetime | None = None,
    to_at: datetime | None = None,
    provider_id: str | None = None,
    model_id: str | None = None,
    purpose: str | None = None,
    price_mode: str | None = None,
    usd_to_cny: float | None = None,
    provider_groups: str | None = None,
    search: str = '',
    sort_by: str = 'estimated_cost_cny',
    order: str = 'desc',
    page: int = 1,
    page_size: int = 20,
) -> UserUsagePageResponse:
    if sort_by not in ('estimated_cost_cny', 'total_tokens', 'calls'):
        raise BusinessError(20001, '排序字段不合法', 422)
    if order not in ('desc', 'asc'):
        raise BusinessError(20001, '排序方向不合法', 422)

    start, end = resolve_usage_window(from_at, to_at)
    mode, rate, groups = resolve_pricing_params(price_mode, usd_to_cny, provider_groups)
    calls, unpriced_models = await _load_evaluated_calls(
        db,
        start,
        end,
        provider_id=provider_id,
        model_id=model_id,
        purpose=purpose,
        price_mode=mode,
        usd_to_cny=rate,
        provider_groups=groups,
    )

    agg: dict[str, dict] = defaultdict(lambda: {
        'calls': 0, 'prompt': 0, 'completion': 0, 'cost': 0.0, 'partial': 0, 'unknown': 0, 'estimated': 0,
    })
    for item in calls:
        row = agg[item.owner_id]
        row['calls'] += 1
        row['prompt'] += item.prompt_tokens
        row['completion'] += item.completion_tokens
        row['cost'] += item.cost_cny
        if item.usage_status == 'partial':
            row['partial'] += 1
        elif item.usage_status == 'unknown':
            row['unknown'] += 1
        elif item.usage_status == 'estimated':
            row['estimated'] += 1

    owner_ids = list(agg)
    plans, users = await _load_owner_profiles(db, owner_ids)
    term = search.strip().lower()

    entries: list[UserUsageRow] = []
    for owner_id, row in agg.items():
        user_id = owner_id.removeprefix('user:') if owner_id.startswith('user:') else None
        email, name = users.get(user_id, (None, None)) if user_id else (None, None)
        if term and not any(
            term in str(candidate).lower()
            for candidate in (owner_id, user_id or '', email or '', name or '')
        ):
            continue
        entries.append(UserUsageRow(
            owner_id=owner_id,
            user_id=user_id,
            email=email,
            name=name,
            plan_id=plans.get(owner_id),
            calls=row['calls'],
            prompt_tokens=row['prompt'],
            completion_tokens=row['completion'],
            total_tokens=row['prompt'] + row['completion'],
            estimated_cost_cny=round(row['cost'], 4),
            partial_calls=row['partial'],
            unknown_calls=row['unknown'],
            estimated_calls=row['estimated'],
        ))

    reverse = order == 'desc'
    entries.sort(key=lambda item: (getattr(item, sort_by), item.owner_id), reverse=reverse)
    total = len(entries)
    offset = (page - 1) * page_size
    page_items = entries[offset:offset + page_size]

    return UserUsagePageResponse(
        window=UsageWindowView(from_at=start, to_at=end),
        pricing_basis=PricingBasisView(
            usd_to_cny=rate,
            price_mode=mode,
            provider_groups=groups,
            unpriced_models=unpriced_models,
            source_states=provider_source_states(),
        ),
        items=page_items,
        total=total,
        page=page,
        page_size=page_size,
    )
