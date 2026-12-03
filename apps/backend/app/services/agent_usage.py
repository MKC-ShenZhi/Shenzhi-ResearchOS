"""Read-only Token usage aggregation over agent_usage_projections."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import and_, bindparam, or_, select, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.errors import BusinessError
from app.core.time import utc_now
from app.models.agent_entitlements import OwnerEntitlementRow, UsageProjectionRow

SHANGHAI_TZ = ZoneInfo('Asia/Shanghai')

DISCLAIMER_TEXT = (
    'Token 统计基于已观测输入/输出 Token（measured + partial）；'
    'unknown 与 estimated 状态调用仅计入调用次数，不计入有效 Token 用量。'
)


class UsageWindowView(BaseModel):
    from_at: datetime
    to_at: datetime
    granularity: Literal['day'] = 'day'


class UsageTotalsView(BaseModel):
    calls: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    partial_calls: int
    unknown_calls: int
    estimated_calls: int
    disclaimer: str = DISCLAIMER_TEXT


class UsageTrendPoint(BaseModel):
    date: str
    calls: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class ProviderUsageRow(BaseModel):
    provider_id: str
    calls: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class ModelUsageRow(BaseModel):
    model_id: str
    provider_id: str
    label: str
    calls: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class PurposeUsageRow(BaseModel):
    purpose: str
    calls: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class UsageSummaryResponse(BaseModel):
    window: UsageWindowView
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
    partial_calls: int
    unknown_calls: int
    estimated_calls: int = 0


class UserUsagePageResponse(BaseModel):
    window: UsageWindowView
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
    prompt_tokens: int
    completion_tokens: int


def resolve_usage_window(from_at: datetime | None, to_at: datetime | None) -> tuple[datetime, datetime]:
    if any(value is not None and value.utcoffset() is None for value in (from_at, to_at)):
        raise BusinessError(20001, 'TIMEZONE_REQUIRED', 422)
    end = to_at.astimezone(timezone.utc) if to_at is not None else utc_now()
    start = from_at.astimezone(timezone.utc) if from_at is not None else end - timedelta(days=7)
    if start >= end or end - start > timedelta(days=31):
        raise BusinessError(20001, 'TIME_WINDOW_INVALID', 422)
    return start, end


def validate_usage_params(
    *,
    from_at: datetime | None = None,
    to_at: datetime | None = None,
    purpose: str | None = None,
    sort_by: str = 'total_tokens',
    order: str = 'desc',
) -> None:
    resolve_usage_window(from_at, to_at)
    clean_purpose = purpose.strip() if purpose and purpose.strip() else None
    if clean_purpose is not None and clean_purpose not in ('main', 'summary'):
        raise BusinessError(20001, '用途参数不合法', 422)
    if sort_by not in ('total_tokens', 'calls'):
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
) -> list[_EvaluatedCall]:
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
    calls: list[_EvaluatedCall] = []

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
        if status in ('measured', 'partial'):
            raw_prompt = payload.get('prompt_tokens')
            raw_completion = payload.get('completion_tokens')
            prompt = raw_prompt if isinstance(raw_prompt, int) and raw_prompt >= 0 else 0
            completion = raw_completion if isinstance(raw_completion, int) and raw_completion >= 0 else 0
        else:
            prompt = 0
            completion = 0

        calls.append(_EvaluatedCall(
            owner_id=str(payload.get('owner_id') or ''),
            provider_id=call_provider,
            model_id=call_model,
            purpose=call_purpose,
            started_at=started_at,
            usage_status=status,
            prompt_tokens=prompt,
            completion_tokens=completion,
        ))
    return calls


async def usage_summary(
    db,
    *,
    from_at: datetime | None = None,
    to_at: datetime | None = None,
    provider_id: str | None = None,
    model_id: str | None = None,
    purpose: str | None = None,
) -> UsageSummaryResponse:
    start, end = resolve_usage_window(from_at, to_at)
    calls = await _load_evaluated_calls(
        db,
        start,
        end,
        provider_id=provider_id,
        model_id=model_id,
        purpose=purpose,
    )

    total_prompt = 0
    total_completion = 0
    partial_calls = 0
    unknown_calls = 0
    estimated_calls = 0

    trend_agg: dict[str, dict] = {}
    day_cursor = start.astimezone(SHANGHAI_TZ).date()
    end_day = (end - timedelta(microseconds=1)).astimezone(SHANGHAI_TZ).date()
    while day_cursor <= end_day:
        trend_agg[day_cursor.isoformat()] = {'calls': 0, 'prompt': 0, 'completion': 0}
        day_cursor += timedelta(days=1)

    provider_agg: dict[str, dict] = defaultdict(lambda: {'calls': 0, 'prompt': 0, 'completion': 0})
    model_agg: dict[str, dict] = defaultdict(lambda: {'provider_id': '', 'calls': 0, 'prompt': 0, 'completion': 0})
    purpose_agg: dict[str, dict] = defaultdict(lambda: {'calls': 0, 'prompt': 0, 'completion': 0})

    for item in calls:
        total_prompt += item.prompt_tokens
        total_completion += item.completion_tokens
        if item.usage_status == 'partial':
            partial_calls += 1
        elif item.usage_status == 'unknown':
            unknown_calls += 1
        elif item.usage_status == 'estimated':
            estimated_calls += 1

        day_key = item.started_at.astimezone(SHANGHAI_TZ).date().isoformat()
        day_row = trend_agg.setdefault(day_key, {'calls': 0, 'prompt': 0, 'completion': 0})
        day_row['calls'] += 1
        day_row['prompt'] += item.prompt_tokens
        day_row['completion'] += item.completion_tokens

        prow = provider_agg[item.provider_id]
        prow['calls'] += 1
        prow['prompt'] += item.prompt_tokens
        prow['completion'] += item.completion_tokens

        mrow = model_agg[item.model_id]
        mrow['provider_id'] = item.provider_id
        mrow['calls'] += 1
        mrow['prompt'] += item.prompt_tokens
        mrow['completion'] += item.completion_tokens

        pur_row = purpose_agg[item.purpose]
        pur_row['calls'] += 1
        pur_row['prompt'] += item.prompt_tokens
        pur_row['completion'] += item.completion_tokens

    trend = [
        UsageTrendPoint(
            date=date_key,
            calls=row['calls'],
            prompt_tokens=row['prompt'],
            completion_tokens=row['completion'],
            total_tokens=row['prompt'] + row['completion'],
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
            )
            for pid, row in provider_agg.items()
        ),
        key=lambda r: (-r.total_tokens, -r.calls, r.provider_id),
    )

    model_rows = sorted(
        (
            ModelUsageRow(
                model_id=mid,
                provider_id=row['provider_id'],
                label=mid.partition('/')[2] or mid,
                calls=row['calls'],
                prompt_tokens=row['prompt'],
                completion_tokens=row['completion'],
                total_tokens=row['prompt'] + row['completion'],
            )
            for mid, row in model_agg.items()
        ),
        key=lambda r: (-r.total_tokens, -r.calls, r.model_id),
    )

    purpose_rows = sorted(
        (
            PurposeUsageRow(
                purpose=pur,
                calls=row['calls'],
                prompt_tokens=row['prompt'],
                completion_tokens=row['completion'],
                total_tokens=row['prompt'] + row['completion'],
            )
            for pur, row in purpose_agg.items()
        ),
        key=lambda r: (-r.total_tokens, -r.calls, r.purpose),
    )

    return UsageSummaryResponse(
        window=UsageWindowView(from_at=start, to_at=end),
        totals=UsageTotalsView(
            calls=len(calls),
            prompt_tokens=total_prompt,
            completion_tokens=total_completion,
            total_tokens=total_prompt + total_completion,
            partial_calls=partial_calls,
            unknown_calls=unknown_calls,
            estimated_calls=estimated_calls,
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
    search: str = '',
    sort_by: str = 'total_tokens',
    order: str = 'desc',
    page: int = 1,
    page_size: int = 20,
) -> UserUsagePageResponse:
    if sort_by not in ('total_tokens', 'calls'):
        raise BusinessError(20001, '排序字段不合法', 422)
    if order not in ('desc', 'asc'):
        raise BusinessError(20001, '排序方向不合法', 422)

    start, end = resolve_usage_window(from_at, to_at)
    calls = await _load_evaluated_calls(
        db,
        start,
        end,
        provider_id=provider_id,
        model_id=model_id,
        purpose=purpose,
    )

    agg: dict[str, dict] = defaultdict(lambda: {
        'calls': 0, 'prompt': 0, 'completion': 0, 'partial': 0, 'unknown': 0, 'estimated': 0,
    })
    for item in calls:
        row = agg[item.owner_id]
        row['calls'] += 1
        row['prompt'] += item.prompt_tokens
        row['completion'] += item.completion_tokens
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
        items=page_items,
        total=total,
        page=page,
        page_size=page_size,
    )
