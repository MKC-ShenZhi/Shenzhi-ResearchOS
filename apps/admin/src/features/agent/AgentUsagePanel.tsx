import { useMemo, useState } from 'react';
import { RefreshCw, SlidersHorizontal } from 'lucide-react';
import { useResource } from '../../useResource';

type UsageWindow = { from_at: string; to_at: string; granularity: string };
type UsageSummary = {
  window: UsageWindow;
  totals: {
    calls: number;
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
    partial_calls: number;
    unknown_calls: number;
    estimated_calls: number;
    disclaimer: string;
  };
  trend: {
    date: string;
    calls: number;
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
  }[];
  by_provider: {
    provider_id: string;
    calls: number;
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
  }[];
  by_model: {
    model_id: string;
    provider_id: string;
    label: string;
    calls: number;
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
  }[];
  by_purpose: {
    purpose: string;
    calls: number;
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
  }[];
};

type UserUsagePage = {
  window: UsageWindow;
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
    partial_calls: number;
    unknown_calls: number;
    estimated_calls: number;
  }[];
  total: number;
  page: number;
  page_size: number;
};

const fmtInt = (value: number) => value.toLocaleString('zh-CN');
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

function compactAxisValue(value: number, metric: 'total_tokens' | 'calls'): string {
  if (metric === 'calls') {
    return fmtInt(Math.round(value));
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
  metric: 'total_tokens' | 'calls';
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
  const maxVal = rawMax > 0 ? rawMax * 1.15 : 10;
  const ticks = [0, 0.33, 0.67, 1];
  const step = plotW / points.length;
  const barW = Math.max(10, Math.min(34, step * 0.56));
  const labelStride = Math.max(1, Math.ceil(points.length / 10));

  return (
    <div className="usage-chart-wrap">
      <svg className="usage-chart-svg" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="按天 Token 用量趋势图">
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
          const tooltip = `${point.date} · ${point.calls} 次 · ${fmtInt(point.total_tokens)} Token`;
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

export function AgentUsagePanel() {
  const [windowRange, setWindowRange] = useState<{ from: string; to: string }>(() => presetRange(7));
  const [presetDays, setPresetDays] = useState<number | null>(7);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [purpose, setPurpose] = useState('');
  const [metric, setMetric] = useState<'total_tokens' | 'calls'>('total_tokens');
  const [breakdownTab, setBreakdownTab] = useState<'model' | 'provider' | 'purpose'>('model');

  const [searchDraft, setSearchDraft] = useState('');
  const [search, setSearch] = useState('');
  const [sortBy, setSortBy] = useState<'total_tokens' | 'calls'>('total_tokens');
  const [page, setPage] = useState(1);

  const sharedParams = useMemo(() => {
    const params = new URLSearchParams({
      from_at: windowRange.from,
      to_at: windowRange.to,
    });
    if (purpose) params.set('purpose', purpose);
    return params;
  }, [windowRange, purpose]);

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
    setPage(1);
  }

  const totals = summary.data?.totals;
  const abnormalCount = totals ? totals.unknown_calls + totals.estimated_calls : 0;
  const inputRatioPct = totals && totals.total_tokens > 0 ? (totals.prompt_tokens / totals.total_tokens) * 100 : 50;
  const totalShareDenominator = totals ? totals.total_tokens : 0;

  return (
    <div className="usage-panel">
      <div className="usage-topbar">
        <div className="usage-topbar-title">
          <h2>Token 用量</h2>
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
            筛选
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
          <div>
            <button type="button" onClick={resetFilters}>重置默认</button>
          </div>
        </div>
      )}

      {summary.loading && <p role="status">正在统计 Token 用量…</p>}
      {summary.error && <p className="error" role="alert">{summary.error}</p>}

      {summary.data && totals && (
        <>
          <div className="usage-kpi-grid">
            <div className="usage-kpi-card is-primary">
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
              <p className="usage-kpi-label">计量异常调用</p>
              <strong className="usage-kpi-value">{fmtInt(abnormalCount)}</strong>
              <p className="usage-kpi-sub">
                Unknown {fmtInt(totals.unknown_calls)} · 估算 {fmtInt(totals.estimated_calls)}
              </p>
            </div>
          </div>

          <div className="usage-card">
            <div className="usage-card-head">
              <h3>每日趋势</h3>
              <div className="usage-segmented" role="group" aria-label="趋势指标">
                <button type="button" aria-pressed={metric === 'total_tokens'}
                  onClick={() => setMetric('total_tokens')}>按总 Token</button>
                <button type="button" aria-pressed={metric === 'calls'}
                  onClick={() => setMetric('calls')}>按调用次数</button>
              </div>
            </div>
            <TrendChart points={summary.data.trend} metric={metric} />
          </div>

          <div className="usage-card">
            <div className="usage-card-head">
              <h3>用量构成</h3>
              <div className="usage-tabs" role="tablist" aria-label="用量构成维度">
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
                        <th className="num">占比</th>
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
                          <td className="num"><strong>{fmtInt(row.total_tokens)}</strong></td>
                          <td className="num"><ShareBar value={row.total_tokens} total={totalShareDenominator} /></td>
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
                        <th className="num">占比</th>
                      </tr>
                    </thead>
                    <tbody>
                      {summary.data.by_provider.map(row => (
                        <tr key={row.provider_id}>
                          <td><strong>{row.provider_id}</strong></td>
                          <td className="num">{fmtInt(row.calls)}</td>
                          <td className="num">{fmtInt(row.prompt_tokens)}</td>
                          <td className="num">{fmtInt(row.completion_tokens)}</td>
                          <td className="num"><strong>{fmtInt(row.total_tokens)}</strong></td>
                          <td className="num"><ShareBar value={row.total_tokens} total={totalShareDenominator} /></td>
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
                      </tr>
                    </thead>
                    <tbody>
                      {summary.data.by_purpose.map(row => (
                        <tr key={row.purpose}>
                          <td><strong>{row.purpose === 'main' ? '主对话 (main)' : row.purpose === 'summary' ? '上下文摘要 (summary)' : row.purpose}</strong></td>
                          <td className="num">{fmtInt(row.calls)}</td>
                          <td className="num">{fmtInt(row.prompt_tokens)}</td>
                          <td className="num">{fmtInt(row.completion_tokens)}</td>
                          <td className="num"><strong>{fmtInt(row.total_tokens)}</strong></td>
                          <td className="num"><ShareBar value={row.total_tokens} total={totalShareDenominator} /></td>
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
          <h3>用户用量排行</h3>
          <div className="usage-card-tools">
            <form onSubmit={e => {
              e.preventDefault();
              setSearch(searchDraft.trim());
              setPage(1);
            }}>
              <input aria-label="搜索用户" placeholder="搜索邮箱、昵称或用户 ID" maxLength={255} value={searchDraft}
                onChange={e => setSearchDraft(e.target.value)} />
              <select aria-label="排序依据" value={sortBy} onChange={e => { setSortBy(e.target.value as typeof sortBy); setPage(1); }}>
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
                        <td className="num"><strong>{fmtInt(row.total_tokens)}</strong></td>
                        <td className="num">{fmtInt(row.partial_calls)} / {fmtInt(row.estimated_calls)} / {fmtInt(row.unknown_calls)}</td>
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

      {totals && (
        <div className="usage-footer-note">
          <p>{totals.disclaimer}</p>
        </div>
      )}
    </div>
  );
}
