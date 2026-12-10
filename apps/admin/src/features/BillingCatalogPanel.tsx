import { useEffect, useState } from 'react';
import { api } from '../api';
import { useResource } from '../useResource';
import type { AdminBillingCatalog, BillingProfile, BillingSku } from '../types';

type DraftProfile = Omit<BillingProfile, 'features_json' | 'benefits_json'> & {
  benefits_zh_text: string;
  benefits_en_text: string;
  knowledge_graph: boolean;
  auto_research: boolean;
  private_paper_limit: string;
  extra_features: Record<string, unknown>;
};

type DraftSku = Omit<BillingSku, 'duration_months' | 'amount_fen' | 'original_amount_fen'> & {
  _key: string;
  duration_months: string;
  amount_yuan: string;
  original_amount_yuan: string;
};

const fenToYuan = (fen: number | null | undefined) => (fen == null ? '' : (fen / 100).toFixed(2));

export function BillingCatalogPanel() {
  const q = useResource<AdminBillingCatalog>('/billing/catalog');
  const [activePlan, setActivePlan] = useState<'basic' | 'pro' | 'research'>('basic');
  const [profiles, setProfiles] = useState<DraftProfile[]>([]);
  const [skus, setSkus] = useState<DraftSku[]>([]);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    if (!q.data) return;
    setProfiles(
      q.data.profiles.map((p) => {
        const { knowledge_graph, auto_research, private_paper_limit, ...rest } = p.features_json || {};
        return {
          plan_id: p.plan_id,
          display_name_zh: p.display_name_zh,
          display_name_en: p.display_name_en,
          description_zh: p.description_zh,
          description_en: p.description_en,
          benefits_zh_text: (p.benefits_json?.zh ?? []).join('\n'),
          benefits_en_text: (p.benefits_json?.en ?? []).join('\n'),
          knowledge_graph: Boolean(knowledge_graph),
          auto_research: Boolean(auto_research),
          private_paper_limit: String(private_paper_limit ?? 50),
          extra_features: rest,
        };
      }),
    );
    setSkus(
      q.data.skus.map((s) => ({
        ...s,
        _key: s.sku_id,
        duration_months: String(s.duration_months),
        amount_yuan: fenToYuan(s.amount_fen),
        original_amount_yuan: fenToYuan(s.original_amount_fen),
      })),
    );
  }, [q.data]);

  function updateProfile(planId: 'basic' | 'pro' | 'research', patch: Partial<DraftProfile>) {
    setProfiles(profiles.map((p) => (p.plan_id === planId ? { ...p, ...patch } : p)));
  }

  function updateSku(key: string, patch: Partial<DraftSku>) {
    setSkus(skus.map((s) => {
      if (s._key === key) return { ...s, ...patch };
      if (patch.is_standard_monthly === true) {
        const target = skus.find((item) => item._key === key);
        const targetPlan = patch.plan_id ?? target?.plan_id;
        if (targetPlan && s.plan_id === targetPlan) {
          return { ...s, is_standard_monthly: false };
        }
      }
      return s;
    }));
  }

  function addSku(planId: 'pro' | 'research') {
    const uid = `${planId}_quarterly_${Date.now().toString(36).slice(-4)}`;
    setSkus([
      ...skus,
      {
        _key: uid,
        sku_id: uid,
        plan_id: planId,
        billing_cycle: 'quarterly',
        duration_months: '3',
        amount_yuan: planId === 'pro' ? '49.90' : '129.90',
        original_amount_yuan: '',
        currency: 'CNY',
        badge_text: '季度优惠',
        enabled: true,
        is_standard_monthly: false,
        sort_order: 20,
      },
    ]);
  }

  async function saveCatalog() {
    if (!reason.trim()) return;
    setError('');
    setMessage('');
    let payloadProfiles: BillingProfile[];
    let payloadSkus: BillingSku[];
    try {
      payloadProfiles = profiles.map((p) => {
        const limit = Number(p.private_paper_limit);
        if (!Number.isInteger(limit) || limit < 0) {
          throw new Error(`${p.plan_id.toUpperCase()} 私有文献库上限必须为非负整数`);
        }
        return {
          plan_id: p.plan_id,
          display_name_zh: p.display_name_zh.trim(),
          display_name_en: p.display_name_en.trim(),
          description_zh: p.description_zh.trim(),
          description_en: p.description_en.trim(),
          benefits_json: {
            zh: p.benefits_zh_text.split('\n').map((s) => s.trim()).filter(Boolean),
            en: p.benefits_en_text.split('\n').map((s) => s.trim()).filter(Boolean),
          },
          features_json: {
            ...p.extra_features,
            knowledge_graph: p.knowledge_graph,
            auto_research: p.auto_research,
            private_paper_limit: limit,
          },
        };
      });
      payloadSkus = skus.map((s) => {
        const months = Number(s.duration_months);
        if (!Number.isInteger(months) || months < 1 || months > 12) {
          throw new Error(`SKU ${s.sku_id} 的时长必须为 1–12 的整数`);
        }
        const priceNum = Number(s.amount_yuan);
        if (!s.amount_yuan.trim() || !Number.isFinite(priceNum) || priceNum <= 0) {
          throw new Error(`SKU ${s.sku_id} 的现价必须大于 0`);
        }
        let origFen: number | null = null;
        if (s.original_amount_yuan.trim()) {
          const origNum = Number(s.original_amount_yuan);
          if (!Number.isFinite(origNum) || origNum <= 0) {
            throw new Error(`SKU ${s.sku_id} 的划线原价必须大于 0`);
          }
          origFen = Math.round(origNum * 100);
        }
        return {
          sku_id: s.sku_id.trim(),
          plan_id: s.plan_id,
          billing_cycle: s.billing_cycle,
          duration_months: months,
          amount_fen: Math.round(priceNum * 100),
          original_amount_fen: origFen,
          currency: s.currency,
          badge_text: s.badge_text?.trim() || null,
          enabled: s.enabled,
          is_standard_monthly: s.is_standard_monthly,
          sort_order: s.sort_order,
        };
      });
    } catch (e) {
      setError((e as Error).message);
      return;
    }

    setBusy(true);
    try {
      await api('/billing/catalog', {
        method: 'PUT',
        body: JSON.stringify({
          operation_id: crypto.randomUUID(),
          reason: reason.trim(),
          profiles: payloadProfiles,
          skus: payloadSkus,
        }),
      });
      setMessage('商品文案、平台功能开关与多周期 SKU 已保存生效（改价仅影响新订单）。');
      setReason('');
      q.refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const currentProfile = profiles.find((p) => p.plan_id === activePlan);

  return (
    <article>
      <header>
        <h2>商品定价、展示文案与平台功能配置</h2>
        <button type="button" onClick={q.refresh} disabled={q.loading}>刷新</button>
      </header>
      {q.loading && <p role="status">正在读取商品目录…</p>}
      {q.error && <p role="alert" className="error">{q.error}</p>}
      {profiles.length > 0 && currentProfile && (
        <>
          <h3>1. 套餐展示文案与平台 Feature 权益</h3>
          <div className="pill-tabs" role="tablist" aria-label="选择编辑套餐档位">
            {(['basic', 'pro', 'research'] as const).map((pid) => (
              <button
                key={pid}
                type="button"
                role="tab"
                aria-selected={activePlan === pid}
                onClick={() => setActivePlan(pid)}
              >
                {pid === 'basic' ? 'Basic 基础版' : pid === 'pro' ? 'Pro 专业版' : 'Research 研究版'}
              </button>
            ))}
          </div>

          <div className="section-block" style={{ marginTop: 0 }}>
            <div className="form-grid-2" style={{ marginTop: 0 }}>
              <label className="field">
                <span>中文名称</span>
                <input value={currentProfile.display_name_zh} onChange={(e) => updateProfile(activePlan, { display_name_zh: e.target.value })} />
              </label>
              <label className="field">
                <span>英文名称</span>
                <input value={currentProfile.display_name_en} onChange={(e) => updateProfile(activePlan, { display_name_en: e.target.value })} />
              </label>
              <label className="field">
                <span>中文简介</span>
                <input value={currentProfile.description_zh} onChange={(e) => updateProfile(activePlan, { description_zh: e.target.value })} />
              </label>
              <label className="field">
                <span>英文简介</span>
                <input value={currentProfile.description_en} onChange={(e) => updateProfile(activePlan, { description_en: e.target.value })} />
              </label>
              <label className="field">
                <span>中文权益亮点（每行一条）</span>
                <textarea
                  value={currentProfile.benefits_zh_text}
                  onChange={(e) => updateProfile(activePlan, { benefits_zh_text: e.target.value })}
                />
              </label>
              <label className="field">
                <span>英文权益亮点（每行一条）</span>
                <textarea
                  value={currentProfile.benefits_en_text}
                  onChange={(e) => updateProfile(activePlan, { benefits_en_text: e.target.value })}
                />
              </label>
            </div>
            <div className="check-row" style={{ marginBottom: 0 }}>
              <label className="check-label">
                <input
                  type="checkbox"
                  checked={currentProfile.knowledge_graph}
                  onChange={(e) => updateProfile(activePlan, { knowledge_graph: e.target.checked })}
                />
                <span>开放知识图谱（knowledge_graph）</span>
              </label>
              <label className="check-label">
                <input
                  type="checkbox"
                  checked={currentProfile.auto_research}
                  onChange={(e) => updateProfile(activePlan, { auto_research: e.target.checked })}
                />
                <span>开放 Auto Research（auto_research）</span>
              </label>
              <label className="check-label">
                <span>私有文献库上限</span>
                <input
                  type="number"
                  min={0}
                  step={100}
                  style={{ width: 110 }}
                  value={currentProfile.private_paper_limit}
                  onChange={(e) => updateProfile(activePlan, { private_paper_limit: e.target.value })}
                />
              </label>
            </div>
          </div>

          <h3>2. 多周期售卖 SKU（每个付费档位须保留 1 个启用的标准月付 SKU）</h3>
          <div className="actions">
            <button type="button" onClick={() => addSku('pro')}>+ 新增 Pro 周期 SKU</button>
            <button type="button" onClick={() => addSku('research')}>+ 新增 Research 周期 SKU</button>
          </div>
          {skus.map((s) => (
            <div key={s._key} className="sku-card">
              <div className="sku-grid">
                <label className="field">
                  <span>SKU ID</span>
                  <input value={s.sku_id} onChange={(e) => updateSku(s._key, { sku_id: e.target.value })} />
                </label>
                <label className="field">
                  <span>所属套餐</span>
                  <select value={s.plan_id} onChange={(e) => updateSku(s._key, { plan_id: e.target.value as DraftSku['plan_id'] })}>
                    <option value="pro">Pro 专业版</option>
                    <option value="research">Research 研究版</option>
                  </select>
                </label>
                <label className="field">
                  <span>计费周期</span>
                  <select value={s.billing_cycle} onChange={(e) => updateSku(s._key, { billing_cycle: e.target.value as DraftSku['billing_cycle'] })}>
                    <option value="monthly">月付</option>
                    <option value="quarterly">季付</option>
                    <option value="yearly">年付</option>
                    <option value="custom">自定义</option>
                  </select>
                </label>
                <label className="field">
                  <span>时长（月）</span>
                  <input type="number" min={1} max={12} value={s.duration_months} onChange={(e) => updateSku(s._key, { duration_months: e.target.value })} />
                </label>
                <label className="field">
                  <span>现价（元）</span>
                  <input type="number" min={0.01} step={1} value={s.amount_yuan} onChange={(e) => updateSku(s._key, { amount_yuan: e.target.value })} />
                </label>
                <label className="field">
                  <span>划线原价（元，选填）</span>
                  <input type="number" min={0.01} step={1} placeholder="不填则无划线价" value={s.original_amount_yuan} onChange={(e) => updateSku(s._key, { original_amount_yuan: e.target.value })} />
                </label>
              </div>
              <div className="sku-footer">
                <div className="check-row" style={{ margin: 0 }}>
                  <label className="check-label">
                    <span>角标文案</span>
                    <input style={{ width: 140 }} placeholder="如：省 20%" value={s.badge_text ?? ''} onChange={(e) => updateSku(s._key, { badge_text: e.target.value || null })} />
                  </label>
                  <label className="check-label">
                    <input type="checkbox" checked={s.is_standard_monthly} onChange={(e) => updateSku(s._key, { is_standard_monthly: e.target.checked })} />
                    <span>标准月付（升级折价基准）</span>
                  </label>
                  <label className="check-label">
                    <input type="checkbox" checked={s.enabled} onChange={(e) => updateSku(s._key, { enabled: e.target.checked })} />
                    <span>启用售卖</span>
                  </label>
                </div>
                {!s.is_standard_monthly && (
                  <button type="button" className="btn-danger" onClick={() => setSkus(skus.filter((x) => x._key !== s._key))}>删除 SKU</button>
                )}
              </div>
            </div>
          ))}

          <div className="form-grid-2" style={{ alignItems: 'end' }}>
            <label className="field">
              <span>本次修改原因（必填）</span>
              <input placeholder="例如：新增 Pro 年付 SKU 并调整季度优惠价" value={reason} maxLength={255} onChange={(e) => setReason(e.target.value)} />
            </label>
            <div className="actions" style={{ margin: 0 }}>
              <button type="button" className="btn-primary" disabled={busy || !reason.trim()} onClick={() => void saveCatalog()}>保存商品配置</button>
            </div>
          </div>
          {error && <p role="alert" className="error">{error}</p>}
          {message && <p role="status">{message}</p>}
        </>
      )}
    </article>
  );
}
