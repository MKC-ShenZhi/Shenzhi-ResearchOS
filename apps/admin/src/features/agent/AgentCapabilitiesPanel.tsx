import { useEffect, useMemo, useState } from 'react';
import { AlertTriangle, BookOpen, CheckCircle2, Filter, Layers, RefreshCw, Wrench, X } from 'lucide-react';
import { api } from '../../api';

export type ToolLayer = 'platform' | 'shared' | 'skill_local' | 'unknown';
export type ToolInspectionStatus = 'ok' | 'failed' | 'not_applicable';
type State = 'yes' | 'no' | 'unknown' | 'not_applicable';
type Page<T> = { items: T[]; next_cursor: string | null };

export type LayeredTool = {
  tool_id: string;
  name: string;
  description: string;
  source: string;
  layer?: ToolLayer;
  owner_skill?: string | null;
  used_by_skills?: string[];
  conditions?: string[];
  registration?: string;
};

export type LayeredSkill = {
  name: string;
  description: string;
  source: string;
  integrity?: State;
  dependency_healthy?: State;
  dependencies?: string[] | null;
  optional_dependencies?: string[];
  owned_tools?: string[];
  missing_dependencies?: string[];
  dependency_error?: string | null;
  tool_inspection_status?: ToolInspectionStatus;
  resources?: { name: string; size: number; kind: string }[];
};

export const TOOL_LAYER_META: Record<ToolLayer, { label: string; short: string; description: string }> = {
  shared: {
    label: '共享业务工具',
    short: '共享',
    description: '位于 capabilities/，面向科研检索、阅读与可视化等业务域，可被日常对话与多个 Skill 复用。',
  },
  platform: {
    label: '平台底座原语',
    short: '底座',
    description: '位于 extensions/ 与框架交互原语，提供文件工作区、交互提问与技能装载等通用底层能力。',
  },
  skill_local: {
    label: 'Skill 专属工具',
    short: '专属',
    description: '位于 skills/<name>/tools.py，仅归属单个 Skill；当有第二个 Skill 复用时提升为共享业务工具。',
  },
  unknown: {
    label: '历史观测工具',
    short: '历史',
    description: '仅在历史调用记录中出现、当前进程未注册的只读观测工具。',
  },
};

const LAYER_ORDER: ToolLayer[] = ['shared', 'platform', 'skill_local', 'unknown'];
const segment = (value: string) => encodeURIComponent(value);
const toolLink = (id: string) => '#/agent/tools/' + segment(id);
const skillLink = (name: string) => '#/agent/skills/' + segment(name);

async function readAll<T>(kind: 'tools' | 'skills', signal: AbortSignal): Promise<T[]> {
  const items: T[] = [];
  const params = new URLSearchParams({ limit: '100', order: 'asc' });
  for (;;) {
    const page = await api<Page<T>>('/agent/' + kind + '?' + params, { signal });
    items.push(...page.items);
    if (!page.next_cursor) return items;
    if (params.get('cursor') === page.next_cursor) throw new Error('能力目录分页异常，请刷新重试');
    params.set('cursor', page.next_cursor);
  }
}

function dependencyDeclarationBadge(skill: LayeredSkill) {
  const missing = skill.missing_dependencies?.length ?? 0;
  const total = skill.dependencies?.length ?? 0;
  if (skill.dependency_error) {
    return (
      <span className="cap-badge is-danger" title={skill.dependency_error}>
        <AlertTriangle size={12} aria-hidden="true" />
        依赖声明格式错误
      </span>
    );
  }
  if (skill.dependency_healthy === 'no' || missing > 0) {
    return (
      <span className="cap-badge is-danger" title="存在未在当前 Tool 目录中登记的声明依赖">
        <AlertTriangle size={12} aria-hidden="true" />
        缺失 {missing} 项声明
      </span>
    );
  }
  if (skill.dependency_healthy === 'yes') {
    return (
      <span
        className="cap-badge is-ok"
        title="仅表示声明的工具均已在当前目录登记，不等同于运行态条件满足或 Worker 已加载"
      >
        <CheckCircle2 size={12} aria-hidden="true" />
        声明完整 ({total})
      </span>
    );
  }
  if (skill.dependency_healthy === 'not_applicable') {
    return <span className="cap-badge is-muted">无外部依赖</span>;
  }
  return <span className="cap-badge is-muted">声明状态未知</span>;
}

export function AgentCapabilitiesPanel({ initialFocus }: { initialFocus?: 'tools' | 'skills' }) {
  const [revision, setRevision] = useState(0);
  const [data, setData] = useState<{ skills: LayeredSkill[]; tools: LayeredTool[] }>();
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const [layerFilter, setLayerFilter] = useState<'all' | ToolLayer>('all');
  const [selectedSkill, setSelectedSkill] = useState<string | null>(null);
  const [openLayers, setOpenLayers] = useState<Record<ToolLayer, boolean>>({
    shared: true,
    platform: true,
    skill_local: true,
    unknown: false,
  });

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      readAll<LayeredSkill>('skills', controller.signal),
      readAll<LayeredTool>('tools', controller.signal),
    ])
      .then(([skills, tools]) => {
        if (!controller.signal.aborted) {
          setData({ skills, tools });
          setError('');
        }
      })
      .catch(failure => {
        if (!controller.signal.aborted) setError((failure as Error).message);
      });
    return () => controller.abort();
  }, [revision]);

  const loading = !data && !error;
  const skills = data?.skills ?? [];
  const tools = data?.tools ?? [];

  const toolMap = useMemo(() => new Map(tools.map(t => [t.tool_id, t])), [tools]);
  const selectedSkillEntry = useMemo(
    () => (selectedSkill ? skills.find(s => s.name === selectedSkill) ?? null : null),
    [skills, selectedSkill],
  );
  const selectedToolIds = useMemo(() => {
    if (!selectedSkillEntry) return null;
    return new Set([
      ...(selectedSkillEntry.dependencies ?? []),
      ...(selectedSkillEntry.optional_dependencies ?? []),
      ...(selectedSkillEntry.owned_tools ?? []),
    ]);
  }, [selectedSkillEntry]);

  const term = search.trim().toLowerCase();

  const visibleSkills = useMemo(() => {
    if (!term) return skills;
    return skills.filter(skill => {
      const haystacks = [
        skill.name,
        skill.description,
        skill.source,
        ...(skill.dependencies ?? []),
        ...(skill.optional_dependencies ?? []),
        ...(skill.owned_tools ?? []),
      ];
      return haystacks.some(value => value.toLowerCase().includes(term));
    });
  }, [skills, term]);

  const visibleTools = useMemo(() => {
    return tools.filter(tool => {
      const layer = tool.layer ?? 'unknown';
      if (layerFilter !== 'all' && layer !== layerFilter) return false;
      if (selectedToolIds && !selectedToolIds.has(tool.tool_id)) return false;
      if (!term) return true;
      const haystacks = [
        tool.tool_id,
        tool.name,
        tool.description,
        tool.source,
        tool.owner_skill ?? '',
        ...(tool.used_by_skills ?? []),
      ];
      return haystacks.some(value => value.toLowerCase().includes(term));
    });
  }, [tools, layerFilter, selectedToolIds, term]);

  const groupedTools = useMemo(() => {
    const map = new Map<ToolLayer, LayeredTool[]>(LAYER_ORDER.map(layer => [layer, []]));
    for (const tool of visibleTools) {
      const layer: ToolLayer = tool.layer && map.has(tool.layer) ? tool.layer : 'unknown';
      map.get(layer)!.push(tool);
    }
    return LAYER_ORDER.map(layer => ({
      layer,
      meta: TOOL_LAYER_META[layer],
      items: map.get(layer) ?? [],
    })).filter(group => group.items.length > 0);
  }, [visibleTools]);

  const layerCounts = useMemo(() => {
    const counts: Record<ToolLayer, number> = { shared: 0, platform: 0, skill_local: 0, unknown: 0 };
    for (const tool of tools) {
      const layer: ToolLayer = tool.layer && Object.hasOwn(counts, tool.layer) ? tool.layer : 'unknown';
      counts[layer] += 1;
    }
    return counts;
  }, [tools]);

  const allGroupsOpen = groupedTools.length > 0 && groupedTools.every(group => openLayers[group.layer]);
  function toggleAllToolGroups() {
    const nextOpen = !allGroupsOpen;
    setOpenLayers(current => {
      const updated = { ...current };
      for (const group of groupedTools) updated[group.layer] = nextOpen;
      return updated;
    });
  }

  return (
    <div className="cap-panel">
      <div className="cap-header">
        <div>
          <h2>Skills & Tools</h2>
          <p className="cap-subtitle">
            上层 Skills 编排并复用底层 Tools；点击各层标题可向下展开或收起（声明完整性仅校验目录登记，不等同于运行态可用性）。
          </p>
        </div>
        {data && (
          <div className="cap-summary-pills" aria-label="能力统计">
            <span className="cap-stat-pill">Skills <strong>{skills.length}</strong></span>
            <span className="cap-stat-pill is-shared">共享业务工具 <strong>{layerCounts.shared}</strong></span>
            <span className="cap-stat-pill is-platform">平台底座原语 <strong>{layerCounts.platform}</strong></span>
            {layerCounts.skill_local > 0 && (
              <span className="cap-stat-pill is-local">Skill 专属工具 <strong>{layerCounts.skill_local}</strong></span>
            )}
          </div>
        )}
      </div>

      <div className="agent-filters">
        <label>
          搜索 Skill 或 Tool
          <input
            type="search"
            placeholder="输入名称、tool_id、用途或 Skill…"
            value={search}
            maxLength={100}
            onChange={event => setSearch(event.target.value)}
          />
        </label>
        <label>
          Tool 层级
          <select value={layerFilter} onChange={event => setLayerFilter(event.target.value as 'all' | ToolLayer)}>
            <option value="all">全部层级</option>
            <option value="shared">共享业务工具</option>
            <option value="platform">平台底座原语</option>
            <option value="skill_local">Skill 专属工具</option>
            {layerCounts.unknown > 0 && <option value="unknown">历史观测工具</option>}
          </select>
        </label>
        <button
          type="button"
          disabled={loading}
          onClick={() => {
            setData(undefined);
            setError('');
            setRevision(value => value + 1);
          }}
        >
          <RefreshCw size={13} aria-hidden="true" />
          刷新
        </button>
      </div>

      {loading && <p role="status">正在读取能力目录…</p>}
      {error && <p className="error" role="alert">{error}</p>}

      {data && (
        <>
          <details className={`cap-section${initialFocus === 'skills' ? ' is-focused' : ''}`} open>
            <summary className="cap-section-summary">
              <div className="cap-section-title">
                <h3 id="cap-skills-heading"><BookOpen size={16} aria-hidden="true" />Skills · 编排与收纳层</h3>
                <p>每个 Skill 声明其依赖的共享/底座 Tools，并经静态 AST 扫描收纳同目录 <code>tools.py</code> 专属工具。</p>
              </div>
              <span className="cap-section-count">{visibleSkills.length} 个 Skill</span>
            </summary>

            <div className="cap-section-body">
              {visibleSkills.length ? (
                <div className="cap-skill-list">
                  {visibleSkills.map(skill => {
                    const isFiltered = selectedSkill === skill.name;
                    const deps = [
                      ...(skill.dependencies ?? []),
                      ...(skill.optional_dependencies ?? []),
                    ];
                    const missingSet = new Set(skill.missing_dependencies ?? []);
                    const owned = skill.owned_tools ?? [];
                    const defaultOpen = visibleSkills.length <= 2 || !!term || isFiltered;

                    return (
                      <details className={`cap-skill-card${isFiltered ? ' is-selected' : ''}`} key={skill.name} open={defaultOpen}>
                        <summary>
                          <div className="cap-skill-title">
                            <strong>{skill.name}</strong>
                            <span className="cap-badge is-source">{skill.source}</span>
                            {dependencyDeclarationBadge(skill)}
                            {skill.tool_inspection_status === 'failed' && (
                              <span className="cap-badge is-danger">专属工具扫描失败</span>
                            )}
                          </div>
                          <span className="cap-skill-meta">
                            {deps.length} 个复用工具{owned.length ? ` · ${owned.length} 个专属工具` : ''}
                          </span>
                        </summary>

                        <div className="cap-skill-body">
                          <p className="cap-skill-desc">{skill.description}</p>

                          {skill.dependency_error && (
                            <div className="cap-missing-alert" role="alert">
                              <AlertTriangle size={14} aria-hidden="true" />
                              <span>{skill.dependency_error}</span>
                            </div>
                          )}

                          {(skill.missing_dependencies?.length ?? 0) > 0 && (
                            <div className="cap-missing-alert" role="alert">
                              <AlertTriangle size={14} aria-hidden="true" />
                              <span>
                                声明的依赖工具未在目录注册：
                                {skill.missing_dependencies!.map(id => <code key={id}>{id}</code>)}
                              </span>
                            </div>
                          )}

                          {skill.tool_inspection_status === 'failed' && (
                            <div className="cap-missing-alert" role="alert">
                              <AlertTriangle size={14} aria-hidden="true" />
                              <span>检测到 <code>tools.py</code>，但只读 AST 静态扫描失败或未识别到静态工具声明，请按规范使用 <code>@tool(...)</code> 静态声明。</span>
                            </div>
                          )}

                          <div className="cap-skill-group">
                            <span className="cap-skill-group-label">编排复用 Tools</span>
                            {deps.length ? (
                              <div className="cap-chip-list">
                                {deps.map(depId => {
                                  const target = toolMap.get(depId);
                                  const isMissing = missingSet.has(depId) || !target;
                                  if (isMissing) {
                                    return (
                                      <span key={depId} className="cap-chip is-missing" title="未在当前 Tool 目录中注册">
                                        <code>{depId}</code>
                                        <em>未注册</em>
                                      </span>
                                    );
                                  }
                                  const layer: ToolLayer = target.layer ?? 'unknown';
                                  return (
                                    <a key={depId} href={toolLink(depId)} className={`cap-chip is-${layer}`}>
                                      <code>{depId}</code>
                                      <em>{TOOL_LAYER_META[layer].short}</em>
                                    </a>
                                  );
                                })}
                              </div>
                            ) : (
                              <span className="cap-muted-text">未声明 Tool 依赖</span>
                            )}
                          </div>

                          {owned.length > 0 && (
                            <div className="cap-skill-group">
                              <span className="cap-skill-group-label">Skill 专属 Tools</span>
                              <div className="cap-chip-list">
                                {owned.map(toolId => (
                                  <a key={toolId} href={toolLink(toolId)} className="cap-chip is-skill_local">
                                    <code>{toolId}</code>
                                    <em>专属</em>
                                  </a>
                                ))}
                              </div>
                            </div>
                          )}

                          <div className="cap-skill-actions">
                            <button
                              type="button"
                              className={isFiltered ? 'is-active' : undefined}
                              onClick={() => setSelectedSkill(current => (current === skill.name ? null : skill.name))}
                            >
                              <Filter size={13} aria-hidden="true" />
                              {isFiltered ? '取消筛选关联工具' : '仅看该 Skill 关联工具'}
                            </button>
                            <a href={skillLink(skill.name)}>查看 Skill 详情与文档 →</a>
                          </div>
                        </div>
                      </details>
                    );
                  })}
                </div>
              ) : (
                <p className="empty">暂无匹配的 Skill</p>
              )}
            </div>
          </details>

          <details className={`cap-section${initialFocus === 'tools' ? ' is-focused' : ''}`} open>
            <summary className="cap-section-summary">
              <div className="cap-section-title">
                <h3 id="cap-tools-heading"><Wrench size={16} aria-hidden="true" />Tools · 底层原子能力池</h3>
                <p>按代码归属自动分层，每层支持向下展开/收起，并反查展示被哪些 Skill 复用。</p>
              </div>
              <div className="cap-section-right">
                {groupedTools.length > 1 && (
                  <button
                    type="button"
                    className="cap-collapse-toggle"
                    onClick={event => {
                      event.preventDefault();
                      event.stopPropagation();
                      toggleAllToolGroups();
                    }}
                  >
                    {allGroupsOpen ? '全部收起分层' : '全部展开分层'}
                  </button>
                )}
                <span className="cap-section-count">{visibleTools.length} / {tools.length} 个 Tool</span>
              </div>
            </summary>

            <div className="cap-section-body">
              {selectedSkillEntry && (
                <div className="cap-filter-banner" role="status">
                  <span>
                    <Layers size={14} aria-hidden="true" />
                    当前仅展示 Skill <strong>{selectedSkillEntry.name}</strong> 收纳的关联工具（{visibleTools.length} 个）
                  </span>
                  <button type="button" onClick={() => setSelectedSkill(null)}>
                    <X size={13} aria-hidden="true" />
                    显示全部工具
                  </button>
                </div>
              )}

              {groupedTools.length ? (
                <div className="cap-tool-groups">
                  {groupedTools.map(({ layer, meta, items }) => {
                    const isOpen = !!term || !!selectedSkillEntry || openLayers[layer];
                    return (
                      <details
                        className={`cap-tool-group is-${layer}`}
                        key={layer}
                        open={isOpen}
                        onToggle={event => {
                          if (term || selectedSkillEntry) return;
                          const next = event.currentTarget.open;
                          setOpenLayers(current => (current[layer] === next ? current : { ...current, [layer]: next }));
                        }}
                      >
                        <summary className="cap-tool-group-head">
                          <div className="cap-tool-group-title">
                            <h4>{meta.label}</h4>
                            <p>{meta.description}</p>
                          </div>
                          <span className="cap-badge is-muted">{items.length} 个</span>
                        </summary>
                        <div className="table-wrap">
                          <table className="agent-table cap-tool-table">
                            <thead>
                              <tr>
                                <th scope="col">Tool ID</th>
                                <th scope="col">说明</th>
                                <th scope="col">来源 / 条件</th>
                                <th scope="col">归属与 Skill 复用</th>
                              </tr>
                            </thead>
                            <tbody>
                              {items.map(tool => {
                                const usedBy = tool.used_by_skills ?? [];
                                return (
                                  <tr key={tool.tool_id}>
                                    <td className="cap-tool-id-cell">
                                      <a href={toolLink(tool.tool_id)}><code>{tool.tool_id}</code></a>
                                    </td>
                                    <td className="cap-tool-desc-cell">{tool.description || '—'}</td>
                                    <td>
                                      <div className="cap-meta-tags">
                                        <span className="cap-badge is-source">{tool.source}</span>
                                        {(tool.conditions ?? []).map(cond => (
                                          <span className="cap-badge is-muted" key={cond}>{cond}</span>
                                        ))}
                                      </div>
                                    </td>
                                    <td>
                                      <div className="cap-chip-list">
                                        {tool.owner_skill && (
                                          <a href={skillLink(tool.owner_skill)} className="cap-chip is-skill_local">
                                            专属：{tool.owner_skill}
                                          </a>
                                        )}
                                        {usedBy.map(skillName => (
                                          <a key={skillName} href={skillLink(skillName)} className="cap-chip is-skill-ref">
                                            {skillName}
                                          </a>
                                        ))}
                                        {!tool.owner_skill && usedBy.length === 0 && (
                                          <span className="cap-muted-text">独立可用</span>
                                        )}
                                      </div>
                                    </td>
                                  </tr>
                                );
                              })}
                            </tbody>
                          </table>
                        </div>
                      </details>
                    );
                  })}
                </div>
              ) : (
                <p className="empty">暂无匹配的 Tool</p>
              )}
            </div>
          </details>
        </>
      )}
    </div>
  );
}
