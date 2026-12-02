"""Load Admin display metadata from the bundled static snapshot."""
from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import TypeAdapter, ValidationError

from app.core.errors import BusinessError
from app.schemas.model_metadata import (
    ModelMetadata,
    ModelMetadataCatalogResponse,
    PriceTier,
)

METADATA_PATH = Path(__file__).resolve().parents[1] / 'data' / 'model_metadata.json'
SHANGHAI_TZ = ZoneInfo('Asia/Shanghai')
DEFAULT_USD_TO_CNY = 7.2


def load_snapshot_entries() -> dict[str, ModelMetadata]:
    try:
        return TypeAdapter(dict[str, ModelMetadata]).validate_python(
            json.loads(METADATA_PATH.read_text(encoding='utf-8'))
        )
    except (OSError, ValueError, ValidationError):
        raise BusinessError(10002, '模型展示资料暂不可用', 503) from None


def load_all_model_metadata() -> dict[str, ModelMetadata]:
    return load_snapshot_entries()


def get_model_metadata(model_id: str) -> ModelMetadata:
    return load_snapshot_entries().get(model_id, ModelMetadata())


def get_model_metadata_catalog() -> ModelMetadataCatalogResponse:
    return ModelMetadataCatalogResponse(items=load_snapshot_entries())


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
