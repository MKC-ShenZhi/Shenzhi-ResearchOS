"""Load Admin display metadata independently from the execution registry with hardened online refresh."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import time
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import TypeAdapter, ValidationError

from app.core.errors import BusinessError
from app.core.time import utc_now
from app.integrations.model_metadata import (
    UpstreamMetadataError,
    fetch_provider_metadata,
    is_refreshable_provider,
    refreshable_providers,
)
from app.schemas.model_metadata import (
    ModelMetadata,
    ModelMetadataCatalogResponse,
    ModelMetadataRefreshResponse,
    PriceTier,
    ProviderRefreshStatus,
)

METADATA_PATH = Path(__file__).resolve().parents[1] / 'data' / 'model_metadata.json'
SHANGHAI_TZ = ZoneInfo('Asia/Shanghai')
DEFAULT_USD_TO_CNY = 7.2
DEFAULT_TTL_SECONDS = 21600
DEFAULT_MIN_REFRESH_INTERVAL_SECONDS = 10


@dataclass(frozen=True)
class _ProviderCacheEntry:
    fetched_monotonic: float
    verified_at: datetime
    entries: dict[str, ModelMetadata]


_provider_cache: dict[str, _ProviderCacheEntry] = {}
_provider_locks: dict[str, asyncio.Lock] = {}


def reset_model_metadata_cache() -> None:
    _provider_cache.clear()
    _provider_locks.clear()


def ttl_seconds() -> int:
    raw = os.getenv('ADMIN_MODEL_METADATA_TTL_SECONDS', '').strip()
    if not raw:
        return DEFAULT_TTL_SECONDS
    try:
        return min(604800, max(60, int(raw)))
    except ValueError:
        return DEFAULT_TTL_SECONDS


def min_refresh_interval_seconds() -> int:
    raw = os.getenv('ADMIN_MODEL_METADATA_MIN_REFRESH_INTERVAL_SECONDS', '').strip()
    if not raw:
        return DEFAULT_MIN_REFRESH_INTERVAL_SECONDS
    try:
        return min(3600, max(0, int(raw)))
    except ValueError:
        return DEFAULT_MIN_REFRESH_INTERVAL_SECONDS


def _provider_state(entry: _ProviderCacheEntry) -> Literal['live', 'stale']:
    return 'live' if (time.monotonic() - entry.fetched_monotonic) < ttl_seconds() else 'stale'


def load_snapshot_entries() -> dict[str, ModelMetadata]:
    try:
        raw_entries = TypeAdapter(dict[str, ModelMetadata]).validate_python(
            json.loads(METADATA_PATH.read_text(encoding='utf-8'))
        )
    except (OSError, ValueError, ValidationError):
        raise BusinessError(10002, '模型展示资料暂不可用', 503) from None
    result: dict[str, ModelMetadata] = {}
    for model_id, item in raw_entries.items():
        provider_id = model_id.partition('/')[0]
        result[model_id] = item.model_copy(
            update={'source_state': 'snapshot', 'refreshable': is_refreshable_provider(provider_id)},
            deep=True,
        )
    return result


def load_all_model_metadata() -> dict[str, ModelMetadata]:
    merged = load_snapshot_entries()
    for provider_id, cache_entry in _provider_cache.items():
        state = _provider_state(cache_entry)
        refreshable = is_refreshable_provider(provider_id)
        for model_id, item in cache_entry.entries.items():
            merged[model_id] = item.model_copy(
                update={'source_state': state, 'refreshable': refreshable},
                deep=True,
            )
    return merged


def get_model_metadata(model_id: str) -> ModelMetadata:
    provider_id = model_id.partition('/')[0]
    return load_all_model_metadata().get(
        model_id,
        ModelMetadata(source_state='snapshot', refreshable=is_refreshable_provider(provider_id)),
    )


def get_model_metadata_catalog() -> ModelMetadataCatalogResponse:
    return ModelMetadataCatalogResponse(
        items=load_all_model_metadata(),
        refreshable_providers=refreshable_providers(),
    )


def provider_source_states() -> dict[str, Literal['live', 'stale', 'snapshot']]:
    states: dict[str, Literal['live', 'stale', 'snapshot']] = {}
    for model_id in load_snapshot_entries():
        provider_id = model_id.partition('/')[0]
        if provider_id:
            states.setdefault(provider_id, 'snapshot')
    for provider_id in refreshable_providers():
        states.setdefault(provider_id, 'snapshot')
    for provider_id, cache_entry in _provider_cache.items():
        states[provider_id] = _provider_state(cache_entry)
    return states


def _merge_model_entry(
    base: ModelMetadata | None,
    raw_patch: dict[str, Any],
    *,
    verified_at: datetime,
) -> ModelMetadata:
    merged: dict[str, Any] = {}
    if base is not None:
        merged.update(base.model_dump(mode='python'))
    merged.update({
        'pricing': raw_patch.get('pricing', []),
        'source_url': raw_patch.get('source_url') or (base.source_url if base else None),
        'verified_at': verified_at,
        'source_state': 'live',
        'refreshable': True,
    })
    if raw_patch.get('context_length_display'):
        merged['context_length_display'] = raw_patch['context_length_display']
    if raw_patch.get('documentation_url'):
        merged['documentation_url'] = raw_patch['documentation_url']
    return ModelMetadata.model_validate(merged)


async def refresh_provider_metadata(
    provider_id: str | None = None,
    *,
    force: bool = False,
) -> ModelMetadataRefreshResponse:
    pid = provider_id.strip() if provider_id else None
    if pid and not is_refreshable_provider(pid):
        raise BusinessError(20001, '该供应商暂未接入官网在线刷新', 422)

    targets = [pid] if pid else refreshable_providers()
    snapshot = load_snapshot_entries()
    statuses: list[ProviderRefreshStatus] = []

    for target in targets:
        lock = _provider_locks.setdefault(target, asyncio.Lock())
        async with lock:
            existing = _provider_cache.get(target)
            cooldown = min_refresh_interval_seconds()
            if (
                not force
                and existing is not None
                and cooldown > 0
                and (time.monotonic() - existing.fetched_monotonic) < cooldown
            ):
                statuses.append(ProviderRefreshStatus(
                    provider_id=target,
                    status='cached',
                    source_state='live',
                    updated_models=len(existing.entries),
                    skipped_models=0,
                    verified_at=existing.verified_at,
                    error=None,
                ))
                continue

            try:
                fetched = await fetch_provider_metadata(target)
            except UpstreamMetadataError as exc:
                fallback_state: Literal['live', 'stale', 'snapshot'] = (
                    _provider_state(existing) if existing is not None else 'snapshot'
                )
                statuses.append(ProviderRefreshStatus(
                    provider_id=target,
                    status='failed',
                    source_state=fallback_state,
                    updated_models=0,
                    skipped_models=0,
                    verified_at=existing.verified_at if existing is not None else None,
                    error=str(exc),
                ))
                continue

            now = utc_now()
            validated: dict[str, ModelMetadata] = {}
            skipped = fetched.skipped_models
            for upstream_name, raw_patch in fetched.models.items():
                model_id = f'{target}/{upstream_name}'
                try:
                    validated[model_id] = _merge_model_entry(
                        snapshot.get(model_id),
                        raw_patch,
                        verified_at=now,
                    )
                except ValidationError:
                    skipped += 1

            if not validated:
                fallback_state = _provider_state(existing) if existing is not None else 'snapshot'
                statuses.append(ProviderRefreshStatus(
                    provider_id=target,
                    status='failed',
                    source_state=fallback_state,
                    updated_models=0,
                    skipped_models=skipped,
                    verified_at=existing.verified_at if existing is not None else None,
                    error='官网数据未通过格式校验，已保留当前资料',
                ))
                continue

            _provider_cache[target] = _ProviderCacheEntry(
                fetched_monotonic=time.monotonic(),
                verified_at=now,
                entries=validated,
            )
            statuses.append(ProviderRefreshStatus(
                provider_id=target,
                status='updated',
                source_state='live',
                updated_models=len(validated),
                skipped_models=skipped,
                verified_at=now,
                error=None,
            ))

    return ModelMetadataRefreshResponse(refreshed_at=utc_now(), providers=statuses)


def parse_provider_groups(raw: str | None) -> dict[str, str]:
    groups: dict[str, str] = {}
    if not raw:
        return groups
    for chunk in raw.split(','):
        part = chunk.strip()
        if not part or ':' not in part:
            continue
        provider_id, group_name = part.split(':', 1)
        provider_id = provider_id.strip()
        group_name = group_name.strip()
        if provider_id and group_name:
            groups[provider_id] = group_name
    return groups


def default_pricing_options() -> tuple[Literal['member', 'standard'], float, dict[str, str]]:
    raw_mode = os.getenv('ADMIN_USAGE_DEFAULT_PRICE_MODE', 'member').strip().lower()
    mode: Literal['member', 'standard'] = 'standard' if raw_mode == 'standard' else 'member'
    raw_rate = os.getenv('ADMIN_USAGE_USD_TO_CNY', '').strip()
    try:
        rate = float(raw_rate) if raw_rate else DEFAULT_USD_TO_CNY
        if rate <= 0 or rate > 1000:
            rate = DEFAULT_USD_TO_CNY
    except ValueError:
        rate = DEFAULT_USD_TO_CNY
    groups = parse_provider_groups(os.getenv('ADMIN_USAGE_PROVIDER_GROUPS', ''))
    return mode, rate, groups


def _is_autodl_peak(started_at: datetime) -> bool:
    local = started_at.astimezone(SHANGHAI_TZ)
    if local.weekday() >= 5:
        return False
    return (9 <= local.hour < 12) or (14 <= local.hour < 18)


def match_price_tier(
    metadata: ModelMetadata,
    *,
    started_at: datetime,
    prompt_tokens: int,
    price_mode: str = 'member',
    provider_group: str | None = None,
) -> PriceTier | None:
    """Match the applicable pricing tier; fail closed (return None) when explicit constraints do not match."""
    tiers = [t for t in metadata.pricing if t.input is not None and t.output is not None]
    if not tiers:
        return None

    if provider_group:
        grouped = [t for t in tiers if t.label.lower() == provider_group.lower()]
        if not grouped:
            return None
        tiers = grouped

    if any(t.label.endswith((' · 会员价', ' · 标准价')) for t in tiers):
        suffix = ' · 会员价' if price_mode == 'member' else ' · 标准价'
        mode_matched = [t for t in tiers if t.label.endswith(suffix)]
        if not mode_matched:
            return None
        tiers = mode_matched

    if any(t.schedule for t in tiers):
        keyword = '高峰' if _is_autodl_peak(started_at) else '空闲'
        scheduled = [t for t in tiers if keyword in t.label]
        if not scheduled:
            return None
        tiers = scheduled

    if any(t.input_min_tokens > 0 or t.input_max_tokens is not None for t in tiers):
        ranged = [
            t
            for t in tiers
            if (prompt_tokens > t.input_min_tokens or (prompt_tokens == 0 and t.input_min_tokens == 0))
            and (t.input_max_tokens is None or prompt_tokens <= t.input_max_tokens)
        ]
        if not ranged:
            return None
        tiers = ranged

    if len(tiers) != 1:
        return None
    return tiers[0]


def estimate_call_cost_cny(
    tier: PriceTier | None,
    *,
    prompt_tokens: int,
    completion_tokens: int,
    usd_to_cny: float = DEFAULT_USD_TO_CNY,
) -> float:
    if tier is None or tier.input is None or tier.output is None:
        return 0.0
    raw = (prompt_tokens * tier.input + completion_tokens * tier.output) / 1_000_000.0
    if tier.currency.upper() == 'USD':
        raw *= usd_to_cny
    elif tier.currency.upper() != 'CNY':
        return 0.0
    return raw
