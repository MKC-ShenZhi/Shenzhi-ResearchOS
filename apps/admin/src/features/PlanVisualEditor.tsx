import { useEffect, useState } from 'react';
import { api } from '../api';
import { useResource } from '../useResource';
import type { PlanEditorState, VisualPublishDiff } from '../types';

type PlanId = 'basic' | 'pro' | 'research';
type DraftSkillLimit = { period: 'day' | 'month'; limit: string };
type DraftPlan = { daily_tokens: string; models: string[]; skills: string[]; skill_limits: Record<string, DraftSkillLimit> };

const PLAN_IDS: PlanId[] = ['basic', 'pro', 'research'];
const PLAN_LABELS: Record<PlanId, string> = { basic: 'Basic 基础版', pro: 'Pro 专业版', research: 'Research 研究版' };

function formatReadableTokens(raw: string): string {
  const n = Number(raw);
  if (!raw.trim() || !Number.isFinite(n) || n <= 0) return '请输入大于 0 的整数';
  if (n >= 10000) return `= ${(n / 10000).toFixed(n % 10000 === 0 ? 0 : 1)} 万 Token / 日`;
  return `= ${n.toLocaleString('zh-CN')} Token / 日`;
}

export function PlanVisualEditor({ onPublished }: { onPublished: () => void }) {
  const editor = useResource<PlanEditorState>('/plans/editor');
  const [draft, setDraft] = useState<Record<PlanId, DraftPlan>>();
  const [driftDismissed, setDriftDismissed] = useState(false);
  const [autoRollout, setAutoRollout] = useState(true);
  const [reason, setReason] = useState('');
  const [approvalRef, setApprovalRef] = useState('');
  const [riskApprovalRef, setRiskApprovalRef] = useState('');
  const [diffs, setDiffs] = useState<{ release: string; diffs: VisualPublishDiff[] }>();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    if (!editor.data) return;
    const validModels = new Set(editor.data.export_models.map((m) => m.capability_id));
    const validSkills = new Set(editor.data.export_skills.map((s) => s.capability_id));
    const next = {} as Record<PlanId, DraftPlan>;
    for (const pid of PLAN_IDS) {
      const p = editor.data.plans.find((item) => item.plan_id === pid);
      const models = (p?.models ?? []).filter((m) => validModels.has(m));
      const limits: Record<string, DraftSkillLimit> = {};
      for (const [k, v] of Object.entries(p?.skill_limits ?? {})) {
        limits[k] = { period: v.period, limit: String(v.limit) };
      }
      next[pid] = {
        daily_tokens: String(p?.daily_tokens ?? (pid === 'basic' ? 200000 : pid === 'pro' ? 1000000 : 3000000)),
        models: models.length ? models : editor.data.export_models.map((m) => m.capability_id),
        skills: (p?.skills ?? []).filter((s) => validSkills.has(s)),
        skill_limits: limits,
      };
    }
    setDraft(next);
    setDiffs(undefined);
    setDriftDismissed(false);
  }, [editor.data]);

  function toPayloadPlans() {
    if (!draft) return null;
    const out = {} as Record<PlanId, { daily_tokens: number; models: string[]; skills: string[]; skill_limits: Record<string, { period: 'day' | 'month'; limit: number }> }>;
    for (const pid of PLAN_IDS) {
      const tokens = Number(draft[pid].daily_tokens);
      if (!Number.isInteger(tokens) || tokens < 1) {
        throw new Error(`${PLAN_LABELS[pid]} 的每日 Token 限额必须为正整数`);
      }
      if (draft[pid].models.length === 0) {
        throw new Error(`${PLAN_LABELS[pid]} 至少需要勾选 1 个模型`);
      }
      const limits: Record<string, { period: 'day' | 'month'; limit: number }> = {};
      for (const [sid, cfg] of Object.entries(draft[pid].skill_limits)) {
        const lim = Number(cfg.limit);
        if (!Number.isInteger(lim) || lim < 1) {
          throw new Error(`${PLAN_LABELS[pid]} 的 ${sid} 次数上限必须为正整数`);
        }
        limits[sid] = { period: cfg.period, limit: lim };
      }
      out[pid] = {
        daily_tokens: tokens,
        models: draft[pid].models,
        skills: draft[pid].skills,
        skill_limits: limits,
      };
    }
    return out;
  }

  function toggleModel(planId: PlanId, capId: string) {
    if (!draft) return;
    const cur = draft[planId].models;
    const next = cur.includes(capId) ? cur.filter((x) => x !== capId) : [...cur, capId];
    setDraft({ ...draft, [planId]: { ...draft[planId], models: next } });
    setDiffs(undefined);
  }

  function toggleSkill(planId: PlanId, capId: string) {
    if (!draft) return;
    const cur = draft[planId].skills;
    const enabled = cur.includes(capId);
    const nextSkills = enabled ? cur.filter((x) => x !== capId) : [...cur, capId];
    const nextLimits = { ...draft[planId].skill_limits };
    if (enabled) delete nextLimits[capId];
    setDraft({ ...draft, [planId]: { ...draft[planId], skills: nextSkills, skill_limits: nextLimits } });
    setDiffs(undefined);
  }

  function setSkillLimitMode(planId: PlanId, capId: string, mode: 'unlimited' | 'day' | 'month') {
    if (!draft) return;
    const nextLimits = { ...draft[planId].skill_limits };
    if (mode === 'unlimited') {
      delete nextLimits[capId];
    } else {
      nextLimits[capId] = { period: mode, limit: nextLimits[capId]?.limit ?? '10' };
    }
    setDraft({ ...draft, [planId]: { ...draft[planId], skill_limits: nextLimits } });
    setDiffs(undefined);
  }

  function setSkillLimitValue(planId: PlanId, capId: string, val: string) {
    if (!draft) return;
    const cur = draft[planId].skill_limits[capId];
    if (!cur) return;
    setDraft({
      ...draft,
      [planId]: {
        ...draft[planId],
        skill_limits: { ...draft[planId].skill_limits, [capId]: { ...cur, limit: val } },
      },
    });
    setDiffs(undefined);
  }

  async function runPreview() {
    if (!draft || !editor.data) return;
    setError('');
    setMessage('');
    let plansPayload;
    try {
      plansPayload = toPayloadPlans();
    } catch (e) {
      setError((e as Error).message);
      return;
    }
    setBusy(true);
    try {
      const res = await api<{ release: string; diffs: VisualPublishDiff[] }>('/plans/preview-publish', {
        method: 'POST',
        body: JSON.stringify({
          plans: plansPayload,
          model_budgets: editor.data.model_budgets,
          risk_profile: editor.data.risk_profile,
        }),
      });
      setDiffs(res);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function runPublish() {
    if (!draft || !editor.data || !diffs || !reason.trim()) return;
    setError('');
    setMessage('');
    let plansPayload;
    try {
      plansPayload = toPayloadPlans();
    } catch (e) {
      setError((e as Error).message);
      return;
    }
    if (!window.confirm('确认发布三档套餐的新版本？')) return;
    setBusy(true);
    try {
      const res = await api<{ release: string; revisions: Record<string, string> }>('/plans/publish-visual', {
        method: 'POST',
        body: JSON.stringify({
          operation_id: crypto.randomUUID(),
          reason: reason.trim(),
          approval_ref: approvalRef.trim() || null,
          risk_approval_ref: riskApprovalRef.trim() || null,
          release: diffs.release,
          plans: plansPayload,
          model_budgets: editor.data.model_budgets,
          risk_profile: editor.data.risk_profile,
          auto_rollout: autoRollout,
        }),
      });
      setMessage(`已发布新版本 ${res.release}。${autoRollout ? '存量用户将在无活跃任务时自动无感追平。' : '未开启自动追平，存量用户保留原版本。'}`);
      setDiffs(undefined);
      setReason('');
      editor.refresh();
      onPublished();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const d = editor.data;
  const hasDrift = Boolean(
    d && (d.drift.added_models.length || d.drift.removed_models.length || d.drift.added_skills.length || d.drift.removed_skills.length),
  );

  return (
    <article>
      <header>
        <h2>可视化配置与发布</h2>
        <button type="button" onClick={editor.refresh} disabled={editor.loading}>同步 Agent 能力</button>
      </header>
      {editor.loading && <p role="status">正在读取在线能力目录…</p>}
      {editor.error && <p role="alert" className="error">{editor.error}</p>}
      {hasDrift && !driftDismissed && d && (
        <div role="status" className="drift-banner">
          <span>
            检测到 Agent 能力目录与线上已发布版本存在差异：
            {d.drift.added_models.length > 0 && ` 新增模型(${d.drift.added_models.join(', ')})`}
            {d.drift.removed_models.length > 0 && ` 下线模型(${d.drift.removed_models.join(', ')})`}
            {d.drift.added_skills.length > 0 && ` 新增 Skill(${d.drift.added_skills.join(', ')})`}
            {d.drift.removed_skills.length > 0 && ` 下线 Skill(${d.drift.removed_skills.join(', ')})`}
            。请确认下方各档位勾选后发布新版本。
          </span>
          <button type="button" onClick={() => setDriftDismissed(true)}>暂不处理</button>
        </div>
      )}
      {d && draft && (
        <>
          <div className="section-block">
            <h3>1. 每日总 Token 限额</h3>
            <div className="form-grid-3">
              {PLAN_IDS.map((pid) => (
                <label key={pid} className="field">
                  <span>{PLAN_LABELS[pid]}（Token / 日）</span>
                  <input
                    type="number"
                    min={0}
                    step={10000}
                    value={draft[pid].daily_tokens}
                    onChange={(e) => {
                      setDraft({ ...draft, [pid]: { ...draft[pid], daily_tokens: e.target.value } });
                      setDiffs(undefined);
                    }}
                  />
                  <span className="helper-text">{formatReadableTokens(draft[pid].daily_tokens)}</span>
                </label>
              ))}
            </div>
          </div>

          <h3>2. 模型授权矩阵（每档至少保留 1 个模型）</h3>
          <div className="table-wrap">
            <table>
              <thead><tr><th>模型</th><th>供应商</th>{PLAN_IDS.map((pid) => <th key={pid}>{PLAN_LABELS[pid]}</th>)}</tr></thead>
              <tbody>
                {d.export_models.map((m) => (
                  <tr key={m.capability_id}>
                    <td>{m.label} <small><code>{m.model_id}</code></small></td>
                    <td>{m.provider_id}</td>
                    {PLAN_IDS.map((pid) => (
                      <td key={pid}>
                        <input
                          type="checkbox"
                          aria-label={`${PLAN_LABELS[pid]} 允许 ${m.label}`}
                          checked={draft[pid].models.includes(m.capability_id)}
                          onChange={() => toggleModel(pid, m.capability_id)}
                        />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <h3>3. Business Skills 授权与次数限额</h3>
          <div className="table-wrap">
            <table className="skill-matrix-table">
              <thead><tr><th>Skill</th>{PLAN_IDS.map((pid) => <th key={pid}>{PLAN_LABELS[pid]}</th>)}</tr></thead>
              <tbody>
                {d.export_skills.map((s) => (
                  <tr key={s.capability_id}>
                    <td>
                      <strong>{s.label || s.name}</strong>
                      <small>{s.capability_id}</small>
                    </td>
                    {PLAN_IDS.map((pid) => {
                      const enabled = draft[pid].skills.includes(s.capability_id);
                      const lim = draft[pid].skill_limits[s.capability_id];
                      const mode = !lim ? 'unlimited' : lim.period;
                      return (
                        <td key={pid}>
                          <label className="check-label">
                            <input
                              type="checkbox"
                              checked={enabled}
                              onChange={() => toggleSkill(pid, s.capability_id)}
                            />
                            <span>启用</span>
                          </label>
                          <div className="skill-limit-slot">
                            {enabled ? (
                              <>
                                <select
                                  aria-label={`${PLAN_LABELS[pid]} ${s.name} 限次模式`}
                                  value={mode}
                                  onChange={(e) => setSkillLimitMode(pid, s.capability_id, e.target.value as 'unlimited' | 'day' | 'month')}
                                >
                                  <option value="unlimited">不限次</option>
                                  <option value="day">按自然日限次</option>
                                  <option value="month">按自然月限次</option>
                                </select>
                                {mode !== 'unlimited' && (
                                  <input
                                    type="number"
                                    min={1}
                                    max={100000}
                                    style={{ width: 88 }}
                                    aria-label={`${PLAN_LABELS[pid]} ${s.name} 次数上限`}
                                    value={lim?.limit ?? '10'}
                                    onChange={(e) => setSkillLimitValue(pid, s.capability_id, e.target.value)}
                                  />
                                )}
                              </>
                            ) : (
                              <span className="helper-text">未授权</span>
                            )}
                          </div>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <details>
            <summary>System 默认通用工具（三档默认全开 · 共 {d.export_tools.filter((t) => t.layer !== 'skill_local').length} 个）</summary>
            <p className="note">{d.export_tools.filter((t) => t.layer !== 'skill_local').map((t) => t.name).join('、')}</p>
          </details>

          <div className="section-block">
            <div className="check-row" style={{ marginTop: 0 }}>
              <label className="check-label">
                <input type="checkbox" checked={autoRollout} onChange={(e) => setAutoRollout(e.target.checked)} />
                <span>开启存量同档用户无感自动追平（保留原到期日，运行中思考任务零打断）</span>
              </label>
            </div>

            <div className="form-grid-3">
              <label className="field">
                <span>变更原因（必填）</span>
                <input value={reason} onChange={(e) => setReason(e.target.value)} maxLength={255} placeholder="例如：开放新模型给 Pro/Research" />
              </label>
              <label className="field">
                <span>审批记录（选填）</span>
                <input value={approvalRef} onChange={(e) => setApprovalRef(e.target.value)} maxLength={255} placeholder="审批单号或链接" />
              </label>
              <label className="field">
                <span>风险审批记录（选填）</span>
                <input value={riskApprovalRef} onChange={(e) => setRiskApprovalRef(e.target.value)} maxLength={255} placeholder="模型风险审批引用" />
              </label>
            </div>

            <div className="actions" style={{ marginBottom: 0 }}>
              <button type="button" disabled={busy} onClick={() => void runPreview()}>1. 预览变更 Diff</button>
              <button type="button" className="btn-primary" disabled={busy || !diffs || !reason.trim()} onClick={() => void runPublish()}>2. 确认发布新版本</button>
              {!diffs && <span className="helper-text">请先点击「预览变更 Diff」确认改动内容</span>}
              {diffs && !reason.trim() && <span className="helper-text">请填写「变更原因」后即可发布</span>}
            </div>
          </div>

          {diffs && (
            <section>
              <h3>发布变更预览（版本号：{diffs.release}）</h3>
              {diffs.diffs.map((item) => (
                <p key={item.plan_id}>
                  <strong>{PLAN_LABELS[item.plan_id]}</strong>：
                  日 Token {(item.daily_tokens_before ?? 0).toLocaleString('zh-CN')} → {item.daily_tokens_after.toLocaleString('zh-CN')}
                  {item.added_models.length > 0 && ` · +模型(${item.added_models.join(', ')})`}
                  {item.removed_models.length > 0 && ` · -模型(${item.removed_models.join(', ')})`}
                  {item.added_skills.length > 0 && ` · +Skill(${item.added_skills.join(', ')})`}
                  {item.removed_skills.length > 0 && ` · -Skill(${item.removed_skills.join(', ')})`}
                </p>
              ))}
            </section>
          )}
          {error && <p role="alert" className="error">{error}</p>}
          {message && <p role="status">{message}</p>}
        </>
      )}
    </article>
  );
}
