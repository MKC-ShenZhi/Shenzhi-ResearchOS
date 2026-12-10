import { useState } from 'react';
import { useResource } from '../useResource';
import type { AdminBillingOrder } from '../types';

export function BillingOrdersPanel() {
  const [draft, setDraft] = useState('');
  const [search, setSearch] = useState('');
  const [payStatus, setPayStatus] = useState('');
  const [page, setPage] = useState(1);
  const q = useResource<{ items: AdminBillingOrder[]; total: number; page: number; page_size: number }>(
    '/billing/orders?' + new URLSearchParams({ page: String(page), search, payment_status: payStatus }),
  );

  return (
    <article>
      <header>
        <h2>用户订阅订单查询</h2>
        <button type="button" onClick={q.refresh} disabled={q.loading}>刷新</button>
      </header>
      <form className="search-bar" onSubmit={(e) => { e.preventDefault(); setSearch(draft.trim()); setPage(1); }}>
        <input aria-label="搜索订单号、用户 ID 或邮箱" placeholder="搜索订单号 / 用户 ID / 邮箱" value={draft} onChange={(e) => setDraft(e.target.value)} />
        <select aria-label="支付状态筛选" value={payStatus} onChange={(e) => { setPayStatus(e.target.value); setPage(1); }}>
          <option value="">全部支付状态</option>
          <option value="pending">待支付</option>
          <option value="paid">已支付</option>
          <option value="closed">已关闭</option>
        </select>
        <button type="submit" className="btn-primary">查询</button>
      </form>
      {q.loading && <p role="status">正在读取订单…</p>}
      {q.error && <p role="alert" className="error">{q.error}</p>}
      {q.data && (
        <>
          <div className="table-wrap">
            <table>
              <thead><tr><th>订单号</th><th>用户</th><th>套餐 / SKU</th><th>金额</th><th>支付状态</th><th>履约状态</th><th>创建时间</th></tr></thead>
              <tbody>
                {q.data.items.map((o) => (
                  <tr key={o.order_id}>
                    <td><code>{o.order_id}</code></td>
                    <td>{o.user_email || o.user_id}</td>
                    <td>{o.plan_id}{o.sku_id ? ` · ${o.sku_id}` : ''}</td>
                    <td>¥{(o.amount / 100).toFixed(2)}</td>
                    <td>{o.payment_status}</td>
                    <td>{o.fulfillment_status}{o.fulfillment_error ? ` (${o.fulfillment_error})` : ''}</td>
                    <td>{new Date(o.created_at).toLocaleString('zh-CN', { hour12: false })}</td>
                  </tr>
                ))}
                {!q.data.items.length && <tr><td colSpan={7} className="empty">暂无匹配订单</td></tr>}
              </tbody>
            </table>
          </div>
          <footer>
            <button type="button" disabled={page <= 1 || q.loading} onClick={() => setPage(page - 1)}>上一页</button>
            <span>第 {page} 页 · 共 {q.data.total} 笔</span>
            <button type="button" disabled={q.loading || page * q.data.page_size >= q.data.total} onClick={() => setPage(page + 1)}>下一页</button>
          </footer>
        </>
      )}
    </article>
  );
}
