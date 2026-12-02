import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { BarChart3, ExternalLink as ExternalLinkIcon, CircleHelp, X, Layers, ShieldCheck, Wrench } from 'lucide-react';
import { api } from '../../api';
import { useResource } from '../../useResource';
import {
  AgentCapabilitiesPanel,
  TOOL_LAYER_META,
  type ToolInspectionStatus,
  type ToolLayer,
} from './AgentCapabilitiesPanel';
import { AgentUsagePanel } from './AgentUsagePanel';
import './agent.css';

type State = 'yes' | 'no' | 'unknown' | 'not_applicable';
type Page<T> = { items: T[]; next_cursor: string | null };
type CatalogEntry = {
  provider_id?: string; model_id?: string; tool_id?: string; name?: string; label?: string; brand?: string;
  protocol?: string; base_url?: string; credential_present?: boolean; enabled?: boolean; model_ids?: string[];
  upstream_model_id?: string; capabilities?: Record<string, boolean | number | string | null>; default_purposes?: string[];
  parameters_schema?: object | null; conditions?: string[]; registration?: string;
  description?: string; source?: string; request_params?: Record<string, unknown>;
  layer?: ToolLayer; owner_skill?: string | null; used_by_skills?: string[];
  resource_digest?: string | null; integrity?: State; dependency_healthy?: State;
  dependencies?: string[] | null; owned_tools?: string[]; missing_dependencies?: string[];
  dependency_error?: string | null; tool_inspection_status?: ToolInspectionStatus;
  resources?: { name: string; size: number; kind: string }[]; configuration_source?: string;
};

const UNKNOWN = '未知';
const display = (value: ReactNode) => value === null || value === undefined || value === '' ? UNKNOWN : value;
const flag = (state: State | undefined) => ({ yes: '是', no: '否', unknown: UNKNOWN, not_applicable: '不适用' }[state ?? 'unknown']);
const segment = (value: string) => encodeURIComponent(value);
const link = (section: string, id: string) => '#/agent/' + section + '/' + segment(id);
const apiPath = (path: string) => '/agent/' + path;
const catalogNames = { providers: 'Provider', models: 'Model', tools: 'Tools', skills: 'Skills' } as const;
type Catalog = keyof typeof catalogNames;
type Provider = { provider_id: string; base_url: string | null; credential_present: boolean; enabled: boolean };
type Model = CatalogEntry & {
  model_id: string; provider_id: string; upstream_model_id: string; label: string; enabled: boolean;
  capabilities: Record<'chat' | 'streaming' | 'tool_calling' | 'reasoning', boolean>;
};

const fieldHelp: Record<string, string> = {
  'Provider ID': '系统内用于识别供应商的唯一标识，模型通过它关联调用渠道。',
  'Provider': '提供该模型调用服务的供应商。同一模型在不同渠道可能使用不同的地址和价格。',
  'API 地址': '服务端向供应商发送模型请求时使用的基础地址。点击在新标签页打开。',
  'Base URL': '服务端向供应商发送模型请求时使用的基础地址。点击在新标签页打开。',
  '凭据状态': '表示服务端是否读取到非空 API Key。已配置仅说明凭据存在，有效性、余额和模型权限需通过实际请求验证。',
  '凭据存在': '表示服务端是否读取到非空 API Key。有效性、余额和模型权限需通过实际请求验证。',
  '启用状态': '当前配置是否启用此供应商或模型。实际调用还受凭据、模型能力和用户权益限制。',
  '配置启用': '当前配置是否启用此供应商或模型。实际调用还受凭据、模型能力和用户权益限制。',
  '协议': '与供应商通信时使用的 API 协议。',
  '关联模型': '当前 Registry 中归属于该供应商的模型。',
  '模型名称': '用于展示的模型名称。',
  '内部 Model ID': '深知内部识别、选择和路由模型使用的唯一标识。',
  '上游 Model ID': '发送给供应商 API 的实际模型名称，可能与内部 Model ID 不同。',
  '上下文长度': '优先显示供应商官网公布的上下文规格，K 表示千 Token，M 表示百万 Token。实际调用仍受运行配置与预算限制。',
  '最大输出 Token': '当前运行配置允许的输出上限。实际输出还受调用预算和供应商限制。',
  'Tool Calling': '模型是否声明支持结构化工具调用，由 Agent 执行工具并返回结果。',
  'Reasoning': '当前模型配置是否声明支持推理能力。',
  '流式输出': '是否支持在生成过程中逐步返回内容。',
  '默认用途': '该模型被显式指定为默认模型的用途。未指定时按 Registry 规则自动选择。',
  '数据来源': '参考价格资料的来源页面，点击可核对供应商公布的信息。',
  '资料状态': '在线缓存表示当前读取内存中的实时价格缓存；过期缓存表示刷新失败时降级保留的旧缓存；静态快照表示使用随包预置资料。',
  '核验时间': '最近一次核对价格资料的时间。尚未核验表示没有已核验资料。',
  '生效时间': '这份价格资料开始适用的时间。',
  '来源': '工具或技能目录记录的来源。',
  '所属层级': '工具按目录约定自动归属的层级：共享业务工具、平台底座原语或 Skill 专属工具。',
  '归属 Skill': '当工具属于 Skill 专属工具（skills/<name>/tools.py）时对应的所属技能。',
  '被复用 Skill': '在 SKILL.md 依赖清单中声明引用了该工具的技能列表。',
  '完整性通过': '技能资源是否通过内容摘要等完整性校验。',
  '声明完整性': '仅校验技能声明的依赖工具是否已在当前目录登记，不等同于运行态条件满足或 Worker 已加载。',
  '依赖工具': '技能在 SKILL.md frontmatter 中声明编排复用的共享/底座工具。',
  '专属工具': '由该技能目录 tools.py 经只读 AST 静态扫描发现的专属工具。',
  '依赖': '技能声明需要的其他资源或能力。',
  'Tool ID': '系统内识别工具的唯一标识。',
  '注册类型': '工具在目录中的登记方式，例如静态注册或从调用记录中观测。',
  '可用条件': '组装或使用该工具所需的条件。',
};

function FieldLabel({ label }: { label: string }) {
  const id = useId();
  const [dismissed, setDismissed] = useState(false);
  const help = fieldHelp[label];
  if (!help) return <>{label}</>;
  return <span className="agent-field-help" onMouseEnter={() => setDismissed(false)}>
    <button type="button" className="agent-field-label" aria-describedby={dismissed ? undefined : id}
      onFocus={() => setDismissed(false)} onKeyDown={event => {
        if (event.key === 'Escape') setDismissed(true);
      }}>
      {label}<CircleHelp size={12} aria-hidden="true" />
    </button>
    {!dismissed && <span id={id} role="tooltip" className="agent-field-tooltip">{help}</span>}
  </span>;
}

function Fields({ rows }: { rows: [string, ReactNode][] }) {
  return <dl className="agent-fields">{rows.map(([label, value]) =>
    <div key={label}><dt><FieldLabel label={label} /></dt><dd>{display(value)}</dd></div>)}</dl>;
}

function Table({ headers, rows }: { headers: string[]; rows: { key: string; cells: ReactNode[] }[] }) {
  return rows.length ? <div className="table-wrap"><table className="agent-table">
    <thead><tr>{headers.map(header => <th scope="col" key={header}>{header}</th>)}</tr></thead>
    <tbody>{rows.map(({ key, cells }) => <tr key={key}>{cells.map((cell, i) => <td key={i}>{display(cell)}</td>)}</tr>)}</tbody>
  </table></div> : <p className="empty">暂无匹配记录</p>;
}

function Resource<T>({ path, children }: { path: string; children: (data: T) => ReactNode }) {
  const query = useResource<T>(apiPath(path));
  return <div className="agent-resource">
    <div className="actions"><button type="button" onClick={query.refresh} disabled={query.loading}>刷新</button></div>
    {query.loading && <p role="status">正在读取…</p>}
    {query.error && <p className="error" role="alert">{query.error}</p>}
    {query.data && children(query.data)}
  </div>;
}

async function readCatalog<T>(kind: 'providers' | 'models', signal: AbortSignal) {
  const items: T[] = [];
  const params = new URLSearchParams({ limit: '100' });
  for (;;) {
    const page = await api<Page<T>>(apiPath(kind) + '?' + params, { signal });
    items.push(...page.items);
    if (!page.next_cursor) return items;
    if (params.get('cursor') === page.next_cursor) throw new Error('目录分页异常，请刷新重试');
    params.set('cursor', page.next_cursor);
  }
}

function ProviderCatalog() {
  const [revision, setRevision] = useState(0);
  const [results, setResults] = useState<[Provider[], Model[]]>();
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const [order, setOrder] = useState('asc');
  const [refreshing, setRefreshing] = useState(false);
  const [refreshNotice, setRefreshNotice] = useState('');
  const [refreshWarn, setRefreshWarn] = useState(false);

  async function syncOnlineMetadata() {
    setRefreshing(true);
    setRefreshNotice('');
    setRefreshWarn(false);
    try {
      const result = await api<ModelMetadataRefreshResponse>('/agent/model-metadata/refresh', {
        method: 'POST',
        body: JSON.stringify({}),
      });
      const feedback = formatRefreshFeedback(result);
      setRefreshNotice(feedback.text);
      setRefreshWarn(feedback.hasFailure);
    } catch (failure) {
      setRefreshNotice((failure as Error).message);
      setRefreshWarn(true);
    } finally {
      setRefreshing(false);
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      readCatalog<Provider>('providers', controller.signal),
      readCatalog<Model>('models', controller.signal),
    ]).then(data => {
      if (!controller.signal.aborted) setResults(data);
    }).catch(failure => {
      if (!controller.signal.aborted) setError((failure as Error).message);
      controller.abort();
    });
    return () => controller.abort();
  }, [revision]);

  const loading = !results && !error;
  const term = search.trim().toLowerCase();
  const [providers, models] = results ?? [[], []];
  const groups = new Map<string, { provider?: Provider; models: Model[] }>(
    providers.map(provider => [provider.provider_id, { provider, models: [] }]),
  );
  for (const model of models) {
    const group = groups.get(model.provider_id) ?? { models: [] };
    group.models.push(model);
    groups.set(model.provider_id, group);
  }
  const compare = (left: string, right: string) => order === 'asc' ? left.localeCompare(right) : right.localeCompare(left);
  const visible = Array.from(groups, ([id, group]) => ({
    id, provider: group.provider, models: id.toLowerCase().includes(term) ? group.models :
      group.models.filter(model => [model.model_id, model.upstream_model_id, model.label]
        .some(value => value.toLowerCase().includes(term))),
  })).filter(group => group.id.toLowerCase().includes(term) || group.models.length)
    .sort((left, right) => compare(left.id, right.id));

  return <>
    <h2>供应商与模型目录</h2>
    <div className="agent-filters">
      <label>搜索供应商或模型<input type="search" value={search} maxLength={100} onChange={event => setSearch(event.target.value)} /></label>
      <label>ID 排序<select value={order} onChange={event => setOrder(event.target.value)}>
        <option value="asc">升序</option><option value="desc">降序</option>
      </select></label>
      <button type="button" disabled={loading} onClick={() => {
        setResults(undefined);
        setError('');
        setRevision(value => value + 1);
      }}>刷新</button>
      <button type="button" disabled={refreshing} onClick={syncOnlineMetadata}>
        {refreshing ? '同步中…' : '同步在线价格'}
      </button>
    </div>
    {refreshNotice && (
      <p className={`agent-refresh-notice${refreshWarn ? ' is-warn' : ''}`} role={refreshWarn ? 'alert' : 'status'}>
        {refreshNotice}
      </p>
    )}
    {loading && <p role="status">正在读取…</p>}
    {error && <p className="error" role="alert">{error}</p>}
    {results && (visible.length ? <div className="agent-provider-groups">{visible.map(({ id, provider, models: entries }) =>
      <details className="agent-provider-group" key={id + term} open={!!term}>
        <summary><strong>{id}</strong><span>{entries.length} 个模型</span></summary>
        {provider && <p><a href={link('providers', id)}>供应商详情</a></p>}
        <Fields rows={[['Provider ID', id], ['API 地址', provider?.base_url && <ExternalLink url={provider.base_url}>{provider.base_url}</ExternalLink>],
          ['凭据状态', provider && (provider.credential_present ? '已配置' : '未配置')],
          ['启用状态', provider && (provider.enabled ? '启用' : '停用')]]} />
        {entries.length ? <ul>{entries.slice().sort((left, right) => compare(left.model_id, right.model_id)).map(model =>
          <li key={model.model_id}>
            <InlineModelDetails model={model} />
          </li>)}</ul> : <p>{term && models.some(model => model.provider_id === id) ? '暂无匹配模型' : '暂无模型'}</p>}
      </details>)}</div> : <p className="empty">暂无匹配记录</p>)}
  </>;
}

function SkillResources({ entry }: { entry: CatalogEntry }) {
  const [open, setOpen] = useState(false);
  const deps = entry.dependencies ?? [];
  const missingSet = new Set(entry.missing_dependencies ?? []);
  const owned = entry.owned_tools ?? [];
  return <>
    <Fields rows={[
      ['来源', entry.configuration_source ?? entry.source],
      ['完整性通过', flag(entry.integrity)],
      ['声明完整性', entry.dependency_error
        ? <span className="cap-badge is-danger">依赖声明格式错误</span>
        : entry.dependency_healthy === 'no'
          ? <span className="cap-badge is-danger">存在缺失声明</span>
          : entry.dependency_healthy === 'yes'
            ? <span className="cap-badge is-ok">声明完整（{deps.length}）</span>
            : flag(entry.dependency_healthy)],
    ]} />

    {entry.dependency_error && <p className="error" role="alert">{entry.dependency_error}</p>}
    {(entry.missing_dependencies?.length ?? 0) > 0 && (
      <p className="error" role="alert">缺失未注册的声明依赖：{entry.missing_dependencies!.join('、')}</p>
    )}
    {entry.tool_inspection_status === 'failed' && (
      <p className="error" role="alert">检测到 tools.py，但只读 AST 静态扫描失败或未识别到静态工具声明。</p>
    )}

    <details className="cap-detail-fold" open>
      <summary>
        <span className="cap-detail-fold-title">
          <FieldLabel label="依赖工具" />
        </span>
        <span className="cap-badge is-muted">{deps.length} 个</span>
      </summary>
      <div className="cap-detail-fold-body">
        {deps.length ? (
          <div className="cap-chip-list">
            {deps.map(dep => missingSet.has(dep)
              ? <span key={dep} className="cap-chip is-missing"><code>{dep}</code><em>未注册</em></span>
              : <a key={dep} href={link('tools', dep)} className="cap-chip is-shared"><code>{dep}</code></a>)}
          </div>
        ) : <span className="cap-muted-text">未声明 Tool 依赖</span>}
      </div>
    </details>

    {owned.length > 0 && (
      <details className="cap-detail-fold" open>
        <summary>
          <span className="cap-detail-fold-title">
            <FieldLabel label="专属工具" />
          </span>
          <span className="cap-badge is-muted">{owned.length} 个</span>
        </summary>
        <div className="cap-detail-fold-body">
          <div className="cap-chip-list">
            {owned.map(toolId => <a key={toolId} href={link('tools', toolId)} className="cap-chip is-skill_local"><code>{toolId}</code></a>)}
          </div>
        </div>
      </details>
    )}

    <h3>资源文件</h3>
    <Table headers={['文件', '类型', '字节']} rows={(entry.resources ?? []).map(row =>
      ({ key: row.name, cells: [row.name, row.kind, row.size] }))} />
    <div className="actions"><button onClick={() => setOpen(!open)} disabled={!entry.resource_digest || entry.integrity !== 'yes'}>
      {open ? '收起' : '预览'} SKILL.md
    </button></div>
    {open && entry.resource_digest && <Resource<{ render_safe_markdown: string }>
      path={'skills/' + segment(entry.name ?? '') + '/document?resource_digest=' + segment(entry.resource_digest)}>
      {doc => <pre className="agent-preview">{doc.render_safe_markdown}</pre>}
    </Resource>}
  </>;
}

function InlineModelDetails({ model }: { model: Model }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [opened, setOpened] = useState(false);
  useEffect(() => {
    if (!opened) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => { document.body.style.overflow = previous; };
  }, [opened]);
  return <div className="agent-model-panel">
    <button className="agent-model-trigger" type="button" aria-haspopup="dialog" onClick={() => {
      setOpened(true);
      dialog.current?.showModal();
    }}>
      <span className="agent-model-title"><strong>{model.label || model.model_id}</strong><small>{model.model_id}</small></span>
      <span className="agent-model-status">{model.enabled ? '启用' : '停用'}</span>
      <span className="agent-expand-label">查看详情 →</span>
    </button>
    <dialog ref={dialog} className="agent-model-drawer" aria-labelledby={titleId} onClose={() => setOpened(false)}
      onClick={event => {
        const bounds = event.currentTarget.getBoundingClientRect();
        if (event.target === event.currentTarget && (event.clientX < bounds.left || event.clientX > bounds.right ||
          event.clientY < bounds.top || event.clientY > bounds.bottom)) event.currentTarget.close();
      }}>
      <div className="agent-drawer-heading">
        <div><h2 id={titleId}>{model.label || model.model_id}</h2><p>{model.provider_id} · {model.upstream_model_id}</p></div>
        <button type="button" aria-label="关闭模型详情" onClick={() => dialog.current?.close()}><X size={20} /></button>
      </div>
      <div className="agent-drawer-content">{opened && <ModelDetails item={model} id={model.model_id} />}</div>
    </dialog>
  </div>;
}

type SourceState = 'live' | 'stale' | 'snapshot';
type ProviderRefreshStatus = {
  provider_id: string;
  status: 'updated' | 'cached' | 'failed';
  source_state: SourceState;
  updated_models: number;
  skipped_models: number;
  verified_at?: string | null;
  error?: string | null;
};
type ModelMetadataRefreshResponse = {
  refreshed_at: string;
  providers: ProviderRefreshStatus[];
};
type ModelMetadata = {
  context_length_display?: string; notes: string[];
  description?: string; documentation_url?: string; source_url?: string;
  verified_at?: string; effective_from?: string; valid_until?: string;
  source_state?: SourceState; refreshable?: boolean;
  pricing: {
    label: string; currency: string; input_min_tokens?: number; input_max_tokens?: number;
    schedule?: string; input?: number; cache_read?: number; cache_write?: number; output?: number;
  }[];
};

function sourceStateBadge(state?: SourceState) {
  if (state === 'live') return <span className="cap-badge is-ok">在线缓存</span>;
  if (state === 'stale') return <span className="cap-badge is-danger">过期缓存</span>;
  return <span className="cap-badge is-muted">静态快照</span>;
}

function formatRefreshFeedback(result: ModelMetadataRefreshResponse): { text: string; hasFailure: boolean } {
  const parts = result.providers.map(p => {
    if (p.status === 'updated') {
      const skippedNote = p.skipped_models > 0 ? `，跳过 ${p.skipped_models} 个` : '';
      return `${p.provider_id} 已更新（${p.updated_models} 个模型${skippedNote}）`;
    }
    if (p.status === 'cached') return `${p.provider_id} 冷却中沿用缓存（${p.updated_models} 个模型）`;
    return `${p.provider_id} 刷新失败（已回退${p.source_state === 'live' ? '在线缓存' : p.source_state === 'stale' ? '过期缓存' : '静态快照'}：${p.error || '未知原因'}）`;
  });
  return {
    text: parts.join('；') || '已完成在线价格同步',
    hasFailure: result.providers.some(p => p.status === 'failed'),
  };
}

function ModelPrices({ prices }: { prices: ModelMetadata['pricing'] }) {
  const memberLabels = new Set(prices.filter(price => price.label.endsWith(' · 会员价')).map(price => price.label.replace(' · 会员价', '')));
  return <div className="agent-price-list">{prices.filter(price =>
    !price.label.endsWith(' · 标准价') || !memberLabels.has(price.label.replace(' · 标准价', '')),
  ).map((price, index) => {
    const original = prices.find(row => row.label === price.label.replace(' · 会员价', ' · 标准价') &&
      row.input_min_tokens === price.input_min_tokens && row.input_max_tokens === price.input_max_tokens);
    const symbol = ({ CNY: '¥', USD: '$', EUR: '€', GBP: '£' } as Record<string, string>)[price.currency] ?? price.currency;
    const amount = (value: number) => symbol + value.toLocaleString('zh-CN', { maximumFractionDigits: 8 });
    return <div className="agent-price-card" key={index}>
      <h4>{price.label}</h4>
      {price.schedule && <p className="note">{price.schedule}</p>}
      {!!(price.input_min_tokens || price.input_max_tokens) && <p className="note">
        {price.input_min_tokens ?? 0} &lt; 输入 Token{price.input_max_tokens ? ' ≤ ' + price.input_max_tokens : ''}
      </p>}
      <dl>{([['input', '输入'], ['cache_read', '输入（缓存命中）'], ['cache_write', '缓存写入'], ['output', '输出']] as const)
        .filter(([key]) => price[key] != null).map(([key, label]) => <div key={key}>
          <dt>{label}</dt><dd><strong>{amount(price[key]!)} / M Token</strong>
            {original && original !== price && original[key] != null && <del>{amount(original[key]!)}</del>}
          </dd>
        </div>)}</dl>
    </div>;
  })}</div>;
}

function ExternalLink({ url, children }: { url?: string; children: ReactNode }) {
  if (!url || !/^https?:\/\//i.test(url)) return <span>—</span>;
  return <a href={url} target="_blank" rel="noopener noreferrer" className="agent-external-link">{children}<ExternalLinkIcon size={13} aria-hidden="true" /><span className="agent-sr-only">（在新标签页打开）</span></a>;
}

function ModelDetails({ item, id }: { item: CatalogEntry; id: string }) {
  const metadata = useResource<ModelMetadata>('/agent/model-metadata/' + segment(id));
  const [refreshing, setRefreshing] = useState(false);
  const [refreshNotice, setRefreshNotice] = useState('');
  const [refreshWarn, setRefreshWarn] = useState(false);
  const caps = item.capabilities ?? {};
  const support = (value: unknown) => typeof value === 'boolean' ? value ? '支持' : '不支持' : UNKNOWN;
  const info = metadata.data;
  const stale = info?.valid_until && Date.parse(info.valid_until) < Date.now();

  async function refreshProvider() {
    if (!item.provider_id) return;
    setRefreshing(true);
    setRefreshNotice('');
    setRefreshWarn(false);
    try {
      const result = await api<ModelMetadataRefreshResponse>('/agent/model-metadata/refresh', {
        method: 'POST',
        body: JSON.stringify({ provider_id: item.provider_id }),
      });
      const feedback = formatRefreshFeedback(result);
      setRefreshNotice(feedback.text);
      setRefreshWarn(feedback.hasFailure);
      metadata.refresh();
    } catch (failure) {
      setRefreshNotice((failure as Error).message);
      setRefreshWarn(true);
    } finally {
      setRefreshing(false);
    }
  }

  return <>
    <Fields rows={[
      ['模型名称', item.label], ['内部 Model ID', item.model_id],
      ['Provider', item.provider_id && <a href={link('providers', item.provider_id)}>{item.provider_id}</a>],
      ['上游 Model ID', item.upstream_model_id], ['上下文长度', info?.context_length_display ?? caps.context_window_tokens],
      ['最大输出 Token', caps.max_output_tokens], ['Tool Calling', support(caps.tool_calling)],
      ['Reasoning', support(caps.reasoning)], ['流式输出', support(caps.streaming)],
      ['默认用途', item.default_purposes?.join('、') || '自动选择'], ['启用状态', item.enabled ? '启用' : '停用'],
    ]} />
    {item.description && <p>{item.description}</p>}
    {!!Object.keys(item.request_params ?? {}).length && <><h3>Registry 请求参数</h3><pre className="agent-preview">{JSON.stringify(item.request_params, null, 2)}</pre></>}
    <h3>模型介绍与文档</h3>
    {metadata.loading && <p role="status">正在读取模型资料…</p>}
    {metadata.error && <p className="error" role="alert">{metadata.error}</p>}
    {info?.description && <p>{info.description}</p>}
    {info?.documentation_url && <ExternalLink url={info.documentation_url}>查看官方文档</ExternalLink>}
    {info?.notes.map(note => <p className="note" key={note}>{note}</p>)}
    <div className="agent-section-head">
      <h3>参考价格</h3>
      {info?.refreshable && (
        <button type="button" disabled={refreshing} onClick={refreshProvider}>
          {refreshing ? '刷新中…' : '刷新官网价格'}
        </button>
      )}
    </div>
    {refreshNotice && (
      <p className={`agent-refresh-notice${refreshWarn ? ' is-warn' : ''}`} role={refreshWarn ? 'alert' : 'status'}>
        {refreshNotice}
      </p>
    )}
    <p className="note">M = 10⁶ Token，价格仅供参考，实际费用以供应商账单为准。</p>
    <Fields rows={[
      ['资料状态', sourceStateBadge(info?.source_state)],
      ['数据来源', <ExternalLink url={info?.source_url}>查看价格来源</ExternalLink>],
      ['核验时间', info?.verified_at ? new Date(info.verified_at).toLocaleString('zh-CN') : '尚未核验'],
      ...(info?.effective_from ? [['生效时间', new Date(info.effective_from).toLocaleString('zh-CN')] as [string, ReactNode]] : []),
    ]} />
    {stale && <p role="status" className="error">价格资料已过有效期，请重新核验。</p>}
    {info?.pricing.length ? <ModelPrices prices={info.pricing} /> :
      <p>{info?.notes.length ? '请查看上述官网报价说明。' : '暂无已核验价格资料'}</p>}
    <details><summary>调用参数与预算</summary><Fields rows={Object.entries(caps)
      .filter(([key, value]) => ['temperature', 'thinking', 'stream_options', 'chat_max_tokens', 'agent_max_tokens'].includes(key) && value !== null && value !== undefined)
      .map(([key, value]) => [
        ({ chat: '对话', streaming: '流式输出', tool_calling: '工具调用', reasoning: '推理',
          temperature: '温度参数', thinking: '思考参数策略', stream_options: '流式用量参数',
          chat_max_tokens: '对话输出预算', agent_max_tokens: 'Agent 输出预算',
          max_output_tokens: '配置输出上限', context_window_tokens: '配置上下文上限',
        } as Record<string, string>)[key] ?? key,
        typeof value === 'boolean' ? support(value) : value === 'none' ? '默认' : value,
      ])} /></details>
  </>;
}

function CatalogDetail({ kind, id }: { kind: Catalog; id: string }) {
  const backHref = kind === 'tools' || kind === 'skills' ? '#/agent/capabilities' : '#/agent/' + kind;
  const backLabel = kind === 'tools' || kind === 'skills' ? '返回 Skills & Tools' : '返回列表';
  return <>
    <div className="agent-detail-topbar">
      <h2>{catalogNames[kind]} 详情</h2>
      <a href={backHref}>{backLabel}</a>
    </div>
    <Resource<CatalogEntry> path={kind + '/' + segment(id)}>{item => <>
      <h3>{item.label ?? item.name ?? id}</h3>{item.description && <p>{item.description}</p>}
        {kind === 'providers' && <Fields rows={[['Provider ID', item.provider_id], ['协议', item.protocol], ['Base URL', item.base_url && <ExternalLink url={item.base_url}>{item.base_url}</ExternalLink>],
          ['凭据存在', item.credential_present ? '是' : '否'], ['配置启用', item.enabled ? '是' : '否'],
          ['关联模型', item.model_ids?.length ? <ul>{item.model_ids.map(model =>
            <li key={model}><a href={link('models', model)}>{model}</a></li>)}</ul> : '无']]} />}
        {kind === 'models' && <ModelDetails item={item} id={id} />}
      {kind === 'tools' && <>
        <Fields rows={[
          ['Tool ID', item.tool_id],
          ['所属层级', item.layer ? TOOL_LAYER_META[item.layer]?.label ?? item.layer : UNKNOWN],
          ['来源', item.source],
          ['注册类型', item.registration],
          ['可用条件', item.conditions?.join('、') || '—'],
          ...(item.owner_skill ? [['归属 Skill', <a href={link('skills', item.owner_skill)}>{item.owner_skill}</a>] as [string, ReactNode]] : []),
        ]} />
        <details className="cap-detail-fold" open>
          <summary>
            <span className="cap-detail-fold-title">
              <FieldLabel label="被复用 Skill" />
            </span>
            <span className="cap-badge is-muted">{item.used_by_skills?.length ?? 0} 个</span>
          </summary>
          <div className="cap-detail-fold-body">
            {item.used_by_skills?.length ? (
              <div className="cap-chip-list">
                {item.used_by_skills.map(skillName => (
                  <a key={skillName} href={link('skills', skillName)} className="cap-chip is-skill-ref">{skillName}</a>
                ))}
              </div>
            ) : <span className="cap-muted-text">独立可用（未被任何 Skill 声明引用）</span>}
          </div>
        </details>
        <h3>参数 Schema</h3>
        {item.parameters_schema ? <pre className="agent-preview">{JSON.stringify(item.parameters_schema, null, 2)}</pre> : <p>{UNKNOWN}</p>}
      </>}
      {kind === 'skills' && <SkillResources entry={item} />}
    </>}</Resource>
  </>;
}

const modules = [
  { id: 'providers', title: '模型与供应商', description: 'Provider / Model', icon: Layers },
  { id: 'usage', title: '用量与花销', description: 'Token / 参考费用', icon: BarChart3 },
  { id: 'capabilities', title: 'Skills & Tools', description: '能力编排与工具池', icon: Wrench },
] as const;

export function AgentManagement({ route }: { route: string }) {
  const [, , section, encodedId, operationId, ...extra] = route.split('/');
  const catalog = Object.hasOwn(catalogNames, section) ? section as Catalog : undefined;
  const isUsage = section === 'usage' && !encodedId;
  const isCapabilities = (section === 'capabilities' && !encodedId) ||
    ((section === 'tools' || section === 'skills') && !encodedId);
  const validSection = !section || !!catalog || section === 'capabilities' || section === 'usage';
  const kind = catalog ?? 'providers';
  const activeModule = isUsage
    ? 'usage'
    : isCapabilities || kind === 'tools' || kind === 'skills'
      ? 'capabilities'
      : 'providers';
  let id: string | undefined;
  let invalidId = false;
  if (catalog && encodedId) {
    try { id = decodeURIComponent(encodedId); }
    catch { invalidId = true; }
  }
  const invalidRoute = invalidId || !!operationId || extra.length > 0 || !validSection ||
    ((section === 'capabilities' || section === 'usage') && !!encodedId);
  return <div className="agent-management">
    <div className="agent-heading">
      <h1><ShieldCheck aria-hidden="true" />深知 · Agent 目录</h1>
      <span>只读 · Agent API Registry 配置快照</span>
    </div>
    <nav className="agent-modules" aria-label="Agent 管理">
      {modules.map(({ id: module, title, description, icon: Icon }) =>
        <a key={module} href={'#/agent/' + module} aria-current={activeModule === module ? 'true' : undefined}>
          <Icon aria-hidden="true" size={24} />
          <strong>{title}</strong>
          <span>{description}</span>
        </a>)}
    </nav>
    {invalidRoute ? <p role="alert">无效的目录路径</p> :
      id ? <CatalogDetail key={route} kind={kind} id={id} /> :
        isUsage ? <AgentUsagePanel /> :
          isCapabilities ? <AgentCapabilitiesPanel initialFocus={section === 'tools' || section === 'skills' ? section : undefined} /> : <ProviderCatalog />}
  </div>;
}
