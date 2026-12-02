"""Hardened public supplier catalog adapters used by Admin model metadata refresh."""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
import math
from typing import Any

import httpx


class UpstreamMetadataError(Exception):
    """Safe upstream fetch/parse failure without leaking internal details."""


@dataclass(frozen=True)
class ProviderFetchResult:
    models: dict[str, dict[str, Any]]
    skipped_models: int = 0


_REQUEST_TIMEOUT = httpx.Timeout(connect=5.0, read=10.0, write=5.0, pool=5.0)
_REQUEST_HEADERS = {
    'Accept': 'application/json',
    'User-Agent': 'ShenZhi-Admin/1.0',
}
_AUTODL_PAGE_SIZE = 100
_AUTODL_MAX_PAGES = 10
_AUTODL_MARKET_URL = 'https://www.autodl.art/large-model/market'
_AUTODL_LIST_URL = 'https://www.autodl.art/api/v1/mllm/model/list'
_OPENLUX_SOURCE_URL = 'https://www.openlux.ai/console/models?view=table'
_OPENLUX_PRICING_NEW_URL = 'https://www.openlux.ai/api/pricing_new?view=table'
_OPENLUX_PRICING_FALLBACK_URL = 'https://www.openlux.ai/api/pricing'


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _non_negative_float(value: Any) -> float | None:
    if not _is_finite_number(value):
        return None
    number = float(value)
    return number if number >= 0 else None


def _positive_float(value: Any) -> float | None:
    if not _is_finite_number(value):
        return None
    number = float(value)
    return number if number > 0 else None


def _http_url_or_none(value: Any) -> str | None:
    if isinstance(value, str):
        text = value.strip()
        if text.startswith(('https://', 'http://')):
            return text
    return None


async def _request_json(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    json_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    last_error = '官网数据读取失败，请稍后重试'
    for attempt in range(2):
        try:
            if method == 'POST':
                response = await client.post(url, json=json_body)
            else:
                response = await client.get(url)
            if response.status_code == 429 or 500 <= response.status_code < 600:
                last_error = f'官网服务暂时不可用（HTTP {response.status_code}）'
                if attempt == 0:
                    await asyncio.sleep(0.4)
                    continue
                raise UpstreamMetadataError(last_error)
            if not 200 <= response.status_code < 300:
                raise UpstreamMetadataError(f'官网接口返回异常状态（HTTP {response.status_code}）')
            payload = response.json()
            if not isinstance(payload, dict):
                raise UpstreamMetadataError('官网返回数据格式异常')
            return payload
        except (httpx.TimeoutException, httpx.ConnectError, httpx.RemoteProtocolError):
            last_error = '连接官网超时或网络异常，请稍后重试'
            if attempt == 0:
                await asyncio.sleep(0.4)
                continue
            raise UpstreamMetadataError(last_error) from None
        except httpx.HTTPError:
            raise UpstreamMetadataError('请求官网接口失败，请稍后重试') from None
        except ValueError:
            raise UpstreamMetadataError('官网返回内容无法解析为 JSON') from None
    raise UpstreamMetadataError(last_error)


def _autodl_row_metadata(model: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(model, dict):
        raise ValueError('Invalid AutoDL model row')
    price_type = model.get('price_type')
    config = model.get('price_config')
    if not isinstance(config, dict):
        raise ValueError('Missing AutoDL price_config')

    prices: list[dict[str, Any]] = []

    def append_tier(
        price_obj: Any,
        label: str,
        *,
        schedule: str | None = None,
        lower: int = 0,
        upper: int | None = None,
    ) -> None:
        if not isinstance(price_obj, dict):
            return
        if upper is not None and upper <= lower:
            return
        variants = (('标准价', price_obj), ('会员价', price_obj.get('member_price')))
        for kind, values in variants:
            if not isinstance(values, dict):
                continue
            input_val = _non_negative_float(values.get('input_price'))
            output_val = _non_negative_float(values.get('output_price'))
            if input_val is None or output_val is None:
                continue
            tier: dict[str, Any] = {
                'label': f'{label} · {kind}',
                'currency': 'CNY',
                'input_min_tokens': lower,
                'input_max_tokens': upper,
                'schedule': schedule,
                'input': round(input_val / 1000.0, 8),
                'output': round(output_val / 1000.0, 8),
            }
            cache_val = _non_negative_float(values.get('input_cached_price'))
            if cache_val is not None:
                tier['cache_read'] = round(cache_val / 1000.0, 8)
            prices.append(tier)

    if price_type == 'json_unit':
        unit = config.get('json_unit')
        if not isinstance(unit, dict) or unit.get('price_type') != 'simple_token':
            raise ValueError('Unsupported json_unit pricing structure')
        tiers = unit.get('tiers')
        if not isinstance(tiers, list):
            raise ValueError('Missing json_unit tiers')
        description = unit.get('description') if isinstance(unit.get('description'), str) else None
        tier_labels = {'peak': '高峰', 'valley': '空闲'}
        for tier in tiers:
            if not isinstance(tier, dict):
                continue
            tier_name = tier.get('tier_name')
            if tier_name not in tier_labels:
                continue
            append_tier(tier.get('price'), tier_labels[tier_name], schedule=description)
    elif price_type == 'context_tiered_token':
        tiers = config.get('context_tiered_token')
        if not isinstance(tiers, list):
            raise ValueError('Missing context_tiered_token tiers')
        for tier in tiers:
            if not isinstance(tier, dict):
                continue
            raw_min = tier.get('min_context_length')
            raw_max = tier.get('max_context_length')
            if not isinstance(raw_min, int) or isinstance(raw_min, bool) or raw_min < 0:
                continue
            if raw_max is not None and (not isinstance(raw_max, int) or isinstance(raw_max, bool)):
                continue
            upper = None if raw_max in (-1, None) else raw_max
            append_tier(tier, '输入长度阶梯', lower=raw_min, upper=upper)
    elif price_type == 'simple_token':
        append_tier(config.get('simple_token'), '全天')
    else:
        raise ValueError('Unsupported pricing structure')

    if not prices:
        raise ValueError('Empty prices')

    model_id_part = model.get('id')
    source_url = f'{_AUTODL_MARKET_URL}/{model_id_part}' if model_id_part not in (None, '') else _AUTODL_MARKET_URL
    result: dict[str, Any] = {
        'source_url': source_url,
        'pricing': prices,
    }
    ctx_len = model.get('context_length')
    if isinstance(ctx_len, int) and not isinstance(ctx_len, bool) and ctx_len > 0:
        result['context_length_display'] = f'{ctx_len}K'
    elif isinstance(ctx_len, str) and ctx_len.strip():
        text = ctx_len.strip()
        result['context_length_display'] = text if text.endswith(('K', 'M')) else f'{text}K'
    doc_url = _http_url_or_none(model.get('api_reference_url'))
    if doc_url:
        result['documentation_url'] = doc_url
    return result


def autodl_catalog_metadata(rows: list[dict[str, Any]]) -> ProviderFetchResult:
    models: dict[str, dict[str, Any]] = {}
    skipped = 0
    for row in rows:
        name = row.get('model_name') if isinstance(row, dict) else None
        if not isinstance(name, str) or not name.strip():
            skipped += 1
            continue
        try:
            models[name.strip()] = _autodl_row_metadata(row)
        except (ValueError, KeyError, TypeError):
            skipped += 1
    if not models:
        raise UpstreamMetadataError('AutoDL 官网未返回可解析的模型定价')
    return ProviderFetchResult(models=models, skipped_models=skipped)


def _has_group_model_override(overrides: Any, *, model_name: str, group: str) -> bool:
    """Detect group/model ratio overrides in either NewAPI layout ({group: {model: ...}} or {model: {group: ...}})."""
    if not isinstance(overrides, dict) or not overrides:
        return False
    group_map = overrides.get(group)
    if isinstance(group_map, dict) and model_name in group_map and _positive_float(group_map[model_name]) is not None:
        return True
    model_map = overrides.get(model_name)
    if isinstance(model_map, dict) and group in model_map and _positive_float(model_map[group]) is not None:
        return True
    return False


def _newapi_row_metadata(
    model: dict[str, Any],
    group_ratio: dict[str, Any],
    group_model_ratio: Any,
    *,
    source_url: str,
    currency: str = 'USD',
) -> dict[str, Any]:
    if not isinstance(model, dict):
        raise ValueError('Invalid NewAPI model row')
    name = model.get('model_name')
    if not isinstance(name, str) or not name.strip():
        raise ValueError('Missing model_name')
    enable_groups = model.get('enable_groups')
    if not isinstance(enable_groups, list):
        raise ValueError('Missing enable_groups')
    model_ratio = _non_negative_float(model.get('model_ratio'))
    completion_ratio = _non_negative_float(model.get('completion_ratio'))
    if model_ratio is None or completion_ratio is None:
        raise ValueError('Invalid model ratios')
    cache_ratio = _non_negative_float(model.get('cache_ratio'))
    cache_creation_ratio = _non_negative_float(model.get('cache_creation_ratio'))

    prices: list[dict[str, Any]] = []
    for group in enable_groups:
        if not isinstance(group, str) or group not in group_ratio:
            continue
        if _has_group_model_override(group_model_ratio, model_name=name, group=group):
            # Isolate overridden group tiers rather than fabricating an unverified ratio or failing the whole catalog.
            continue
        grp_val = _non_negative_float(group_ratio.get(group))
        if grp_val is None:
            continue
        rate = 2.0 * model_ratio * grp_val
        tier: dict[str, Any] = {
            'label': group,
            'currency': currency,
            'input': round(rate, 8),
            'output': round(rate * completion_ratio, 8),
        }
        if cache_ratio is not None:
            tier['cache_read'] = round(rate * cache_ratio, 8)
        if cache_creation_ratio is not None:
            tier['cache_write'] = round(rate * cache_creation_ratio, 8)
        prices.append(tier)
    if not prices:
        raise ValueError('Empty prices')
    return {'pricing': prices, 'source_url': source_url}


def newapi_catalog_metadata(
    payload: dict[str, Any],
    *,
    source_url: str,
    currency: str = 'USD',
) -> ProviderFetchResult:
    if not isinstance(payload, dict) or not payload.get('success'):
        raise UpstreamMetadataError('供应商定价接口返回不可用状态')
    group_ratio = payload.get('group_ratio')
    rows = payload.get('data')
    if not isinstance(group_ratio, dict) or not isinstance(rows, list):
        raise UpstreamMetadataError('供应商定价数据结构已变化')
    group_model_ratio = payload.get('group_model_ratio')

    models: dict[str, dict[str, Any]] = {}
    skipped = 0
    for row in rows:
        if not isinstance(row, dict):
            skipped += 1
            continue
        name = row.get('model_name')
        if not isinstance(name, str) or not name.strip():
            skipped += 1
            continue
        if row.get('quota_type') != 0:
            continue
        try:
            models[name.strip()] = _newapi_row_metadata(
                row,
                group_ratio,
                group_model_ratio,
                source_url=source_url,
                currency=currency,
            )
        except (ValueError, KeyError, TypeError):
            skipped += 1
    if not models:
        raise UpstreamMetadataError('供应商未返回可解析的模型定价')
    return ProviderFetchResult(models=models, skipped_models=skipped)


async def fetch_autodl_catalog() -> ProviderFetchResult:
    all_rows: list[dict[str, Any]] = []
    completed = False
    async with httpx.AsyncClient(
        timeout=_REQUEST_TIMEOUT,
        trust_env=False,
        follow_redirects=False,
        headers=_REQUEST_HEADERS,
    ) as client:
        for page in range(1, _AUTODL_MAX_PAGES + 1):
            payload = await _request_json(
                client,
                'POST',
                _AUTODL_LIST_URL,
                json_body={'page_index': page, 'page_size': _AUTODL_PAGE_SIZE},
            )
            data = payload.get('data')
            if not isinstance(data, dict) or not isinstance(data.get('list'), list):
                raise UpstreamMetadataError('AutoDL 官网返回数据结构已变化')
            rows = data['list']
            all_rows.extend(rows)
            total = data.get('result_total')
            has_valid_total = isinstance(total, int) and not isinstance(total, bool) and total >= 0
            if has_valid_total:
                if len(all_rows) >= total:
                    completed = True
                    break
                if not rows:
                    break
            elif not rows or len(rows) < _AUTODL_PAGE_SIZE:
                completed = True
                break
    if not completed:
        raise UpstreamMetadataError('AutoDL 官网分页未完整返回，已中止刷新')
    return autodl_catalog_metadata(all_rows)


async def fetch_openlux_catalog() -> ProviderFetchResult:
    async with httpx.AsyncClient(
        timeout=_REQUEST_TIMEOUT,
        trust_env=False,
        follow_redirects=False,
        headers=_REQUEST_HEADERS,
    ) as client:
        last_error: UpstreamMetadataError | None = None
        for url in (_OPENLUX_PRICING_NEW_URL, _OPENLUX_PRICING_FALLBACK_URL):
            try:
                payload = await _request_json(client, 'GET', url)
                return newapi_catalog_metadata(
                    payload,
                    source_url=_OPENLUX_SOURCE_URL,
                    currency='USD',
                )
            except UpstreamMetadataError as exc:
                last_error = exc
        raise last_error or UpstreamMetadataError('OpenLux 官网定价读取失败')


PROVIDER_FETCHERS: dict[str, Callable[[], Awaitable[ProviderFetchResult]]] = {
    'autodl': fetch_autodl_catalog,
    'openlux': fetch_openlux_catalog,
}


def is_refreshable_provider(provider_id: str) -> bool:
    return provider_id in PROVIDER_FETCHERS


def refreshable_providers() -> list[str]:
    return sorted(PROVIDER_FETCHERS)


async def fetch_provider_metadata(provider_id: str) -> ProviderFetchResult:
    fetcher = PROVIDER_FETCHERS.get(provider_id)
    if fetcher is None:
        raise UpstreamMetadataError('该供应商暂未接入官网在线刷新')
    return await fetcher()
