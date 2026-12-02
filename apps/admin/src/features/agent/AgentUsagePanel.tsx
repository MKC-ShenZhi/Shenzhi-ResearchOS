import { useMemo, useState } from 'react';
import { RefreshCw, SlidersHorizontal } from 'lucide-react';
import { api } from '../../api';
import { useResource } from '../../useResource';

type SourceState = 'live' | 'stale' | 'snapshot';
type ProviderRefreshStatus = {
  provider_id: string;
  status: 'updated' | 'cached' | 'failed';
  source_state: SourceState;
  updated_models: number;
  skipped_models: number;
  error?: string | null;
};
type ModelMetadataRefreshResponse = {
  refreshed_at: string;
  providers: ProviderRefreshStatus[];
};
type UsageWindow = { from_at: string; to_at: string; granularity: string };
type PricingBasis = {
  currency: string;
  usd_to_cny: number;
  price_mode: 'member' | 'standard';
  provider_groups: Record<string, string>;
  unpriced_models: string[];
  source_states?: Record<string, SourceState>;
  disclaimer: string;
};
type UsageSummary = {
  window: UsageWindow;
  pricing_basis: PricingBasis;
  totals: {
    calls: number;
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
    estimated_cost_cny: number;
    partial_calls: number;
    unknown_calls: number;
    estimated_calls: number;
    unpriced_calls: number;
  };
  trend: {
    date: string;
    calls: number;
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
    estimated_cost_cny: number;
  }[];
  by_provider: {
    provider_id: string;
    calls: number;
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
    estimated_cost_cny: number;
    unpriced_calls: number;
  }[];
  by_model: {
    model_id: string;
    provider_id: string;
    label: string;
    calls: number;
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
    estimated_cost_cny: number;
    pricing_tier_used: string | null;
    unit_currency: string | null;
    priced: boolean;
  }[];
  by_purpose: {
    purpose: string;
    calls: number;
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
    estimated_cost_cny: number;
  }[];
};

type UserUsagePage = {
  window: UsageWindow;
  pricing_basis: PricingBasis;
  items: {
    owner_id: string;
    user_id: string | null;
    email: string | null;
    name: string | null;
    plan_id: string | null;
    calls: number;
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
    estimated_cost_cny: number;
    partial_calls: number;
    unknown_calls: number;
    estimated_calls: number;
  }[];
  total: number;
  page: number;
  page_size: number;
};

const fmtInt = (value: number) => value.toLocaleString('zh-CN');
const fmtCny = (value: number) => '¥' + value.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 4 });
const fmtShortDate = (iso: string) => {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false });
};

function presetRange(days: number): { from: string; to: string } {
  const end = new Date();
  const start = new Date(end.getTime() - days * 86_400_000);
  return { from: start.toISOString(), to: end.toISOString() };
}

function toLocalInput(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function compactAxisValue(value: number, metric: 'estimated_cost_cny' | 'total_tokens'): string {
  if (metric === 'estimated_cost_cny') {
    return value === 0 ? '¥0' : '¥' + value.toLocaleString('zh-CN', { maximumFractionDigits: value < 1 ? 3 : 2 });
  }
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`;
  if (value >= 1_000) return `${(value / 1_000).toFixed(1)}K`;
  return String(Math.round(value));
}

function TrendChart({
  points,
  metric,
}: {
  points: UsageSummary['trend'];
  metric: 'estimated_cost_cny' | 'total_tokens';
}) {
  if (!points.length) return <p className="empty">当前时间窗暂无趋势数据</p>;
  const width = 820;
  const height = 230;
  const padLeft = 64;
  const padRight = 20;
  const padTop = 26;
  const padBottom = 32;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;
  const rawMax = Math.max(...points.map(p => p[metric]), 0);
  const maxVal = rawMax > 0 ? rawMax * 1.15 : metric === 'estimated_cost_cny' ? 0.01 : 10;
  const ticks = [0, 0.33, 0.67, 1];
  const step = plotW / points.length;
  const barW = Math.max(10, Math.min(34, step * 0.56));
  const labelStride = Math.max(1, Math.ceil(points.length / 10));

  return (
    <div className="usage-chart-wrap">
      <svg className="usage-chart-svg" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="按天用量与花销趋势图">
        {ticks.map(ratio => {
          const y = padTop + plotH * (1 - ratio);
          const tickVal = maxVal * ratio;
          return (
            <g key={ratio}>
              <line
                x1={padLeft}
                y1={y}
                x2={width - padRight}
                y2={y}
                stroke={ratio === 0 ? '#cbd5e1' : '#e2e8f0'}
                strokeDasharray={ratio === 0 ? undefined : '4 4'}
                strokeWidth="1"
              />
              <text x={padLeft - 8} y={y + 4} textAnchor="end" fontSize="11" fill="#64748b">
                {compactAxisValue(tickVal, metric)}
              </text>
            </g>
          );
        })}

        {points.map((point, index) => {
          const val = point[metric];
          const barH = val > 0 ? Math.max(4, (val / maxVal) * plotH) : 0;
          const x = padLeft + index * step + (step - barW) / 2;
          const y = padTop + plotH - barH;
          const tooltip = `${point.date} · ${point.calls} 次 · ${fmtInt(point.total_tokens)} Token · ${fmtCny(point.estimated_cost_cny)}`;
          const valueLabel = val > 0 ? compactAxisValue(val, metric) : '';
          return (
            <g key={point.date}>
              {barH > 0 && (
                <rect className="usage-bar" x={x} y={y} width={barW} height={barH} rx="4">
                  <title>{tooltip}</title>
                </rect>
              )}
              {valueLabel && (
                <text x={x + barW / 2} y={Math.max(12, y - 6)} textAnchor="middle" fontSize="10.5" fontWeight="600" fill="#1e293b">
                  {valueLabel}
                </text>
              )}
              {index % labelStride === 0 && (
                <text x={x + barW / 2} y={height - 10} textAnchor="middle" fontSize="11" fill="#64748b">
                  {point.date.slice(5)}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function ShareBar({ value, total }: { value: number; total: number }) {
  const pct = total > 0 ? Math.min(100, (value / total) * 100) : 0;
  return (
    <span className="usage-share-cell">
      <span>{pct.toFixed(1)}%</span>
      <span className="usage-bar-track" aria-hidden="true">
        <span className="usage-bar-fill" style={{ width: `${pct}%` }} />
      </span>
    </span>
  );
}

function formatProviderGroups(groups?: Record<string, string>): string {
  if (!groups) return '';
  return Object.entries(groups)
    .map(([providerId, groupName]) => `${providerId}:${groupName}`)
    .join(', ');
}

export function AgentUsagePanel() {
  const [windowRange, setWindowRange] = useState<{ from: string; to: string }>(() => presetRange(7));
  const [presetDays, setPresetDays] = useState<number | null>(7);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [purpose, setPurpose] = useState('');
  const [priceModeOverride, setPriceModeOverride] = useState<'' | 'member' | 'standard'>('');
  const [usdToCnyOverride, setUsdToCnyOverride] = useState('');
  const [providerGroupOverride, setProviderGroupOverride] = useState<string | null>(null);
  const [metric, setMetric] = useState<'estimated_cost_cny' | 'total_tokens'>('estimated_cost_cny');
  const [breakdownTab, setBreakdownTab] = useState<'model' | 'provider' | 'purpose'>('model');

  const [searchDraft, setSearchDraft] = useState('');
  const [search, setSearch] = useState('');
  const [sortBy, setSortBy] = useState<'estimated_cost_cny' | 'total_tokens' | 'calls'>('estimated_cost_cny');
  const [page, setPage] = useState(1);
  const [syncingPrices, setSyncingPrices] = useState(false);
  const [syncNotice, setSyncNotice] = useState('');
  const [syncWarn, setSyncWarn] = useState(false);

  async function syncOnlinePrices() {
    setSyncingPrices(true);
    setSyncNotice('');
    setSyncWarn(false);
    try {
      const result = await api<ModelMetadataRefreshResponse>('/agent/model-metadata/refresh', {
        method: 'POST',
        body: JSON.stringify({}),
      });
      const parts = result.providers.map(p => {
        if (p.status === 'updated') {
          const skippedNote = p.skipped_models > 0 ? `，跳过 ${p.skipped_models} 个` : '';
          return `${p.provider_id} 已更新（${p.updated_models} 个模型${skippedNote}）`;
        }
        if (p.status === 'cached') return `${p.provider_id} 冷却中沿用缓存`;
        return `${p.provider_id} 刷新失败（已回退${p.source_state === 'live' ? '在线缓存' : p.source_state === 'stale' ? '过期缓存' : '静态快照'}：${p.error || '未知原因'}）`;
      });
      setSyncNotice(parts.join('；') || '已完成在线价格同步');
      setSyncWarn(result.providers.some(p => p.status === 'failed'));
      summary.refresh();
      users.refresh();
    } catch (failure) {
      setSyncNotice((failure as Error).message);
      setSyncWarn(true);
    } finally {
      setSyncingPrices(false);
    }
  }

  const sharedParams = useMemo(() => {
    const params = new URLSearchParams({
      from_at: windowRange.from,
      to_at: windowRange.to,
    });
    if (priceModeOverride) {
      params.set('price_mode', priceModeOverride);
    }
    const rawRate = usdToCnyOverride.trim();
    if (rawRate) {
      const parsedRate = Number(rawRate);
      if (Number.isFinite(parsedRate) && parsedRate > 0 && parsedRate <= 1000) {
        params.set('usd_to_cny', String(parsedRate));
      }
    }
    if (purpose) params.set('purpose', purpose);
    if (providerGroupOverride !== null && providerGroupOverride.trim()) {
      params.set('provider_groups', providerGroupOverride.trim());
    }
    return params;
  }, [windowRange, priceModeOverride, usdToCnyOverride, purpose, providerGroupOverride]);

  const summary = useResource<UsageSummary>('/agent/usage/summary?' + sharedParams.toString());
  const usersParams = useMemo(() => {
    const params = new URLSearchParams(sharedParams);
    params.set('sort_by', sortBy);
    params.set('order', 'desc');
    params.set('page', String(page));
    params.set('page_size', '20');
    if (search) params.set('search', search);
    return params.toString();
  }, [sharedParams, sortBy, page, search]);
  const users = useResource<UserUsagePage>('/agent/usage/users?' + usersParams);

  function selectPreset(days: number) {
    setPresetDays(days);
    setWindowRange(presetRange(days));
    setPage(1);
  }

  function resetFilters() {
    setPresetDays(7);
    setWindowRange(presetRange(7));
    setPurpose('');
    setPriceModeOverride('');
    setUsdToCnyOverride('');
    setProviderGroupOverride(null);
    setPage(1);
  }

  const basis = summary.data?.pricing_basis;
  const totals = summary.data?.totals;
  const effectivePriceMode = priceModeOverride || basis?.price_mode || 'member';
  const effectiveUsdToCny = usdToCnyOverride !== '' ? usdToCnyOverride : (basis ? String(basis.usd_to_cny) : '');
  const effectiveProviderGroup = providerGroupOverride !== null
    ? providerGroupOverride
    : formatProviderGroups(basis?.provider_groups);
  const activeProviderGroups = formatProviderGroups(basis?.provider_groups);
  const abnormalCount = totals ? totals.unknown_calls + totals.estimated_calls + totals.unpriced_calls : 0;
  const inputRatioPct = totals && totals.total_tokens > 0 ? (totals.prompt_tokens / totals.total_tokens) * 100 : 50;
  const totalShareDenominator = totals
    ? (totals.estimated_cost_cny > 0 ? totals.estimated_cost_cny : totals.total_tokens)
    : 0;
  const shareValueOf = (cost: number, tokens: number) => (totals && totals.estimated_cost_cny > 0 ? cost : tokens);
  const priceSourceLabel = useMemo(() => {
    const stateMap = basis?.source_states ?? {};
    const activeProviders = summary.data?.by_provider.map(row => row.provider_id) ?? [];
    const relevantStates = activeProviders.length > 0
      ? activeProviders.map(pid => stateMap[pid]).filter((s): s is SourceState => Boolean(s))
      : Object.values(stateMap);
    const states = new Set(relevantStates);
    if (states.size === 0) return '静态快照';
    if (states.size > 1) return '混合来源';
    if (states.has('live')) return '在线缓存';
    if (states.has('stale')) return '过期缓存';
    return '静态快照';
  }, [basis?.source_states, summary.data?.by_provider]);

  return (
    <div className="usage-panel">
      <div className="usage-topbar">
        <div className="usage-topbar-title">
          <h2>用量与花销</h2>
          <p>统计窗口：{fmtShortDate(windowRange.from)} – {fmtShortDate(windowRange.to)}（按天聚合）</p>
        </div>
        <div className="usage-topbar-controls">
          <div className="usage-segmented" role="group" aria-label="快捷时间范围">
            {[1, 7, 30].map(days => (
              <button key={days} type="button" aria-pressed={presetDays === days} onClick={() => selectPreset(days)}>
                {days === 1 ? '近 24 小时' : `近 ${days} 天`}
              </button>
            ))}
          </div>
          <button
            type="button"
            aria-expanded={showAdvanced}
            onClick={() => setShowAdvanced(prev => !prev)}
          >
            <SlidersHorizontal size={14} aria-hidden="true" />
            筛选与试算
          </button>
          <button
            type="button"
            disabled={syncingPrices}
            onClick={syncOnlinePrices}
          >
            {syncingPrices ? '同步中…' : '同步在线价格'}
          </button>
          <button
            type="button"
            disabled={summary.loading || users.loading}
            onClick={() => { summary.refresh(); users.refresh(); }}
          >
            <RefreshCw size={14} aria-hidden="true" />
            刷新
          </button>
        </div>
      </div>

      {syncNotice && (
        <p className={`agent-refresh-notice${syncWarn ? ' is-warn' : ''}`} role={syncWarn ? 'alert' : 'status'}>
          {syncNotice}
        </p>
      )}

      <div className="usage-basis-bar">
        <span>
          当前试算口径：<strong>{effectivePriceMode === 'member' ? '会员价优先' : '标准价优先'}</strong>
          {' · '}价格来源 <strong>{priceSourceLabel}</strong>
          {' · '}汇率 <strong>1 USD = {basis?.usd_to_cny ?? (effectiveUsdToCny || '—')} CNY</strong>
          {' · '}用途 <strong>{purpose || '全部'}</strong>
          {activeProviderGroups && <> · 分组 <strong>{activeProviderGroups}</strong></>}
        </span>
        <button type="button" className="usage-link-btn" onClick={() => setShowAdvanced(prev => !prev)}>
          {showAdvanced ? '收起参数' : '调整试算参数'}
        </button>
      </div>

      {showAdvanced && (
        <div className="usage-advanced-panel">
          <label>开始时间
            <input type="datetime-local" value={toLocalInput(windowRange.from)} onChange={e => {
              if (!e.target.value) return;
              setPresetDays(null);
              setWindowRange(prev => ({ ...prev, from: new Date(e.target.value).toISOString() }));
              setPage(1);
            }} />
          </label>
          <label>结束时间
            <input type="datetime-local" value={toLocalInput(windowRange.to)} onChange={e => {
              if (!e.target.value) return;
              setPresetDays(null);
              setWindowRange(prev => ({ ...prev, to: new Date(e.target.value).toISOString() }));
              setPage(1);
            }} />
          </label>
          <label>用途
            <select value={purpose} onChange={e => { setPurpose(e.target.value); setPage(1); }}>
              <option value="">全部用途</option>
              <option value="main">主对话 (main)</option>
              <option value="summary">摘要 (summary)</option>
            </select>
          </label>
          <label>计价档位
            <select value={effectivePriceMode} onChange={e => { setPriceModeOverride(e.target.value as 'member' | 'standard'); setPage(1); }}>
              <option value="member">会员价优先</option>
              <option value="standard">标准价优先</option>
            </select>
          </label>
          <label>USD → CNY 汇率
            <input type="number" min="0.1" max="1000" step="0.1" value={effectiveUsdToCny}
              onChange={e => { setUsdToCnyOverride(e.target.value); setPage(1); }} />
          </label>
          <label>渠道分组（可选）
            <input placeholder="如 openlux:Self-Deployed-2" maxLength={120} value={effectiveProviderGroup}
              onChange={e => { setProviderGroupOverride(e.target.value); setPage(1); }}
              onBlur={() => {
                if (providerGroupOverride !== null && !providerGroupOverride.trim()) {
                  setProviderGroupOverride(null);
                }
              }} />
          </label>
          <div>
            <button type="button" onClick={resetFilters}>重置默认</button>
          </div>
        </div>
      )}

      {summary.loading && <p role="status">正在统计用量与花销…</p>}
      {summary.error && <p className="error" role="alert">{summary.error}</p>}

      {summary.data && totals && basis && (
        <>
          <div className="usage-kpi-grid">
            <div className="usage-kpi-card is-primary">
              <p className="usage-kpi-label">参考花销 ({basis.currency})</p>
              <strong className="usage-kpi-value">{fmtCny(totals.estimated_cost_cny)}</strong>
              <p className="usage-kpi-sub">{basis.price_mode === 'member' ? '会员价优先' : '标准价优先'} · 1 USD = {basis.usd_to_cny} CNY</p>
            </div>
            <div className="usage-kpi-card">
              <p className="usage-kpi-label">总 Token</p>
              <strong className="usage-kpi-value">{fmtInt(totals.total_tokens)}</strong>
              <p className="usage-kpi-sub">输入 {fmtInt(totals.prompt_tokens)} · 输出 {fmtInt(totals.completion_tokens)}</p>
              <div className="usage-ratio-bar" aria-hidden="true">
                <span className="usage-ratio-in" style={{ width: `${inputRatioPct}%` }} />
                <span className="usage-ratio-out" style={{ width: `${100 - inputRatioPct}%` }} />
              </div>
            </div>
            <div className="usage-kpi-card">
              <p className="usage-kpi-label">总调用次数</p>
              <strong className="usage-kpi-value">{fmtInt(totals.calls)}</strong>
              <p className="usage-kpi-sub">含 {fmtInt(totals.partial_calls)} 笔 Partial 计量</p>
            </div>
            <div className={`usage-kpi-card${abnormalCount > 0 ? ' is-warn' : ''}`}>
              <p className="usage-kpi-label">异常 / 缺价调用</p>
              <strong className="usage-kpi-value">{fmtInt(abnormalCount)}</strong>
              <p className="usage-kpi-sub">
                Unknown {fmtInt(totals.unknown_calls)} · 估算 {fmtInt(totals.estimated_calls)} · 缺单价 {fmtInt(totals.unpriced_calls)}
              </p>
            </div>
          </div>

          <div className="usage-card">
            <div className="usage-card-head">
              <h3>每日趋势</h3>
              <div className="usage-segmented" role="group" aria-label="趋势指标">
                <button type="button" aria-pressed={metric === 'estimated_cost_cny'}
                  onClick={() => setMetric('estimated_cost_cny')}>按参考花销 (¥)</button>
                <button type="button" aria-pressed={metric === 'total_tokens'}
                  onClick={() => setMetric('total_tokens')}>按总 Token</button>
              </div>
            </div>
            <TrendChart points={summary.data.trend} metric={metric} />
          </div>

          <div className="usage-card">
            <div className="usage-card-head">
              <h3>消费构成</h3>
              <div className="usage-tabs" role="tablist" aria-label="消费构成维度">
                {([
                  ['model', `按模型 (${summary.data.by_model.length})`],
                  ['provider', `按供应商 (${summary.data.by_provider.length})`],
                  ['purpose', `按用途 (${summary.data.by_purpose.length})`],
                ] as const).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    role="tab"
                    aria-selected={breakdownTab === key}
                    onClick={() => setBreakdownTab(key)}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            {breakdownTab === 'model' && (
              summary.data.by_model.length ? (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Model ID</th>
                        <th>Provider</th>
                        <th className="num">调用数</th>
                        <th className="num">输入 Token</th>
                        <th className="num">输出 Token</th>
                        <th className="num">总 Token</th>
                        <th>计价档位</th>
                        <th className="num">占比</th>
                        <th className="num">参考花销</th>
                      </tr>
                    </thead>
                    <tbody>
                      {summary.data.by_model.map(row => (
                        <tr key={row.model_id}>
                          <td className="id">{row.model_id}</td>
                          <td>{row.provider_id}</td>
                          <td className="num">{fmtInt(row.calls)}</td>
                          <td className="num">{fmtInt(row.prompt_tokens)}</td>
                          <td className="num">{fmtInt(row.completion_tokens)}</td>
                          <td className="num">{fmtInt(row.total_tokens)}</td>
                          <td>{row.priced
                            ? `${row.pricing_tier_used ?? '默认'} (${row.unit_currency ?? 'CNY'})`
                            : row.total_tokens === 0
                              ? '未核价（无有效用量）'
                              : '缺单价 / 未命中档位（按 ¥0）'}</td>
                          <td className="num"><ShareBar value={shareValueOf(row.estimated_cost_cny, row.total_tokens)} total={totalShareDenominator} /></td>
                          <td className="num"><strong>{fmtCny(row.estimated_cost_cny)}</strong></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <p className="empty">当前时间窗暂无模型调用记录</p>
            )}

            {breakdownTab === 'provider' && (
              summary.data.by_provider.length ? (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Provider</th>
                        <th className="num">调用数</th>
                        <th className="num">输入 Token</th>
                        <th className="num">输出 Token</th>
                        <th className="num">总 Token</th>
                        <th className="num">缺价调用</th>
                        <th className="num">占比</th>
                        <th className="num">参考花销</th>
                      </tr>
                    </thead>
                    <tbody>
                      {summary.data.by_provider.map(row => (
                        <tr key={row.provider_id}>
                          <td><strong>{row.provider_id}</strong></td>
                          <td className="num">{fmtInt(row.calls)}</td>
                          <td className="num">{fmtInt(row.prompt_tokens)}</td>
                          <td className="num">{fmtInt(row.completion_tokens)}</td>
                          <td className="num">{fmtInt(row.total_tokens)}</td>
                          <td className="num">{fmtInt(row.unpriced_calls)}</td>
                          <td className="num"><ShareBar value={shareValueOf(row.estimated_cost_cny, row.total_tokens)} total={totalShareDenominator} /></td>
                          <td className="num"><strong>{fmtCny(row.estimated_cost_cny)}</strong></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <p className="empty">暂无供应商记录</p>
            )}

            {breakdownTab === 'purpose' && (
              summary.data.by_purpose.length ? (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>用途</th>
                        <th className="num">调用数</th>
                        <th className="num">输入 Token</th>
                        <th className="num">输出 Token</th>
                        <th className="num">总 Token</th>
                        <th className="num">占比</th>
                        <th className="num">参考花销</th>
                      </tr>
                    </thead>
                    <tbody>
                      {summary.data.by_purpose.map(row => (
                        <tr key={row.purpose}>
                          <td><strong>{row.purpose === 'main' ? '主对话 (main)' : row.purpose === 'summary' ? '上下文摘要 (summary)' : row.purpose}</strong></td>
                          <td className="num">{fmtInt(row.calls)}</td>
                          <td className="num">{fmtInt(row.prompt_tokens)}</td>
                          <td className="num">{fmtInt(row.completion_tokens)}</td>
                          <td className="num">{fmtInt(row.total_tokens)}</td>
                          <td className="num"><ShareBar value={shareValueOf(row.estimated_cost_cny, row.total_tokens)} total={totalShareDenominator} /></td>
                          <td className="num"><strong>{fmtCny(row.estimated_cost_cny)}</strong></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <p className="empty">暂无用途记录</p>
            )}
          </div>
        </>
      )}

      <div className="usage-card">
        <div className="usage-card-head">
          <h3>用户用量与花销排行</h3>
          <div className="usage-card-tools">
            <form onSubmit={e => {
              e.preventDefault();
              setSearch(searchDraft.trim());
              setPage(1);
            }}>
              <input aria-label="搜索用户" placeholder="搜索邮箱、昵称或用户 ID" maxLength={255} value={searchDraft}
                onChange={e => setSearchDraft(e.target.value)} />
              <select aria-label="排序依据" value={sortBy} onChange={e => { setSortBy(e.target.value as typeof sortBy); setPage(1); }}>
                <option value="estimated_cost_cny">按参考花销</option>
                <option value="total_tokens">按总 Token</option>
                <option value="calls">按调用次数</option>
              </select>
              <button>搜索</button>
            </form>
          </div>
        </div>

        {users.loading && <p role="status">正在读取用户排行…</p>}
        {users.error && <p className="error" role="alert">{users.error}</p>}
        {users.data && (
          <>
            {users.data.items.length ? (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>用户</th>
                      <th>套餐</th>
                      <th className="num">调用</th>
                      <th className="num">输入 Token</th>
                      <th className="num">输出 Token</th>
                      <th className="num">总 Token</th>
                      <th className="num">Partial / 估算 / Unknown</th>
                      <th className="num">参考花销</th>
                    </tr>
                  </thead>
                  <tbody>
                    {users.data.items.map(row => (
                      <tr key={row.owner_id}>
                        <td>
                          <strong>{row.email || row.owner_id}</strong>
                          {(row.name || row.user_id) && <small>{[row.name, row.user_id].filter(Boolean).join(' · ')}</small>}
                        </td>
                        <td>{row.plan_id ?? '—'}</td>
                        <td className="num">{fmtInt(row.calls)}</td>
                        <td className="num">{fmtInt(row.prompt_tokens)}</td>
                        <td className="num">{fmtInt(row.completion_tokens)}</td>
                        <td className="num">{fmtInt(row.total_tokens)}</td>
                        <td className="num">{fmtInt(row.partial_calls)} / {fmtInt(row.estimated_calls)} / {fmtInt(row.unknown_calls)}</td>
                        <td className="num"><strong>{fmtCny(row.estimated_cost_cny)}</strong></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <p className="empty">暂无匹配用户的用量记录</p>}

            <footer>
              <span>共 {users.data.total} 位用户 · 第 {page} / {Math.max(1, Math.ceil(users.data.total / users.data.page_size))} 页</span>
              <span>
                <button type="button" disabled={page <= 1} onClick={() => setPage(p => p - 1)}>上一页</button>
                <button type="button" disabled={page * users.data.page_size >= users.data.total} onClick={() => setPage(p => p + 1)}>下一页</button>
              </span>
            </footer>
          </>
        )}
      </div>

      {basis && (
        <div className="usage-footer-note">
          <p>{basis.disclaimer}</p>
          {basis.unpriced_models.length > 0 && (
            <p>缺单价或未命中档位模型（已按 ¥0 折算）：{basis.unpriced_models.join('、')}</p>
          )}
        </div>
      )}
    </div>
  );
}
