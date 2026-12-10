"use client";

import { useEffect, useId, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Check, CreditCard, LoaderCircle, X } from "lucide-react";
import { billing, type BillingOrder, type BillingPlan, type BillingSku } from "@/clients/backend/billing";
import type { SettingsLocale } from "@/clients/settings";
import { PaymentCode } from "./payment-code";
import { billingMessage } from "./billing-state";
import { Button } from "@/components/ui/button";

export function CheckoutDialog({ plan, sku, pendingOrder, upgrade = false, now = 0, paymentMode, userId, locale, onClose, onUpdated, onViewOrders }: {
  plan: BillingPlan;
  sku?: BillingSku;
  pendingOrder?: BillingOrder;
  upgrade?: boolean;
  now?: number;
  paymentMode: string;
  userId: string;
  locale: SettingsLocale;
  onClose: () => void;
  onUpdated: () => void;
  onViewOrders: () => void;
}) {
  const zh = locale === "zh-CN";
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const descriptionId = useId();
  const [channel, setChannel] = useState<"alipay" | "wechat">(pendingOrder?.channel ?? "alipay");
  const quote = useQuery({
    queryKey: ["billing-quote", userId, plan.plan_id],
    queryFn: () => billing.quote(userId, plan.plan_id),
    enabled: upgrade && !pendingOrder,
    staleTime: 0,
    gcTime: 0,
    retry: false,
    refetchOnWindowFocus: false,
  });
  const mutation = useMutation({
    mutationFn: (existingOrder?: BillingOrder) => {
      const existing = existingOrder ?? pendingOrder;
      if (existing) return billing.action(userId, existing.order_id, "payment");
      if (upgrade) {
        if (!quote.data) throw new Error("QUOTE_REQUIRED");
        if (Date.now() >= Date.parse(quote.data.quote_expires_at)) throw new Error("QUOTE_EXPIRED");
        return billing.create(userId, plan.plan_id, channel, { quoted_at: quote.data.quoted_at, quote_token: quote.data.quote_token });
      }
      return sku?.sku_id
        ? billing.create(userId, plan.plan_id, channel, undefined, sku.sku_id)
        : billing.create(userId, plan.plan_id, channel);
    },
    onSuccess: (order) => {
      onUpdated();
      if (order.mode === "live" && order.payment_status === "pending" && order.channel === "alipay" && order.payment.redirect_url) {
        // Same-tab navigation also works after an async request without a popup permission.
        window.location.assign(order.payment.redirect_url);
      }
    },
    onError: () => {
      // A provider error can leave a persisted order. Refresh the recovery list.
      onUpdated();
    },
  });
  const order = mutation.data ?? pendingOrder;
  const activeChannel = order?.channel ?? channel;
  const channelName = activeChannel === "alipay" ? (zh ? "支付宝" : "Alipay") : (zh ? "微信支付" : "WeChat Pay");
  const channelStyle = activeChannel === "alipay" ? "border-sky-200 bg-sky-50 text-sky-700" : "border-emerald-200 bg-emerald-50 text-emerald-700";
  const status = useQuery({
    queryKey: ["checkout-payment", userId, order?.order_id],
    queryFn: () => billing.order(userId, order!.order_id),
    enabled: !!order && order.payment_status !== "closed" && order.fulfillment_status !== "completed",
    refetchInterval: (query) => query.state.data && (query.state.data.payment_status === "closed" || query.state.data.fulfillment_status === "completed") ? false : 5000,
    retry: false,
  });
  const displayedOrder = status.data ?? order;
  const completed = displayedOrder?.payment_status === "paid" && displayedOrder.fulfillment_status === "completed";
  const paid = displayedOrder?.payment_status === "paid";
  const entryExpired = !!order?.payment.code_url && (!order.payment.expires_at || now >= Date.parse(order.payment.expires_at));
  const reportedStatus = useRef<string | null>(null);
  useEffect(() => {
    if (!status.data || (status.data.payment_status === "pending" && !status.data.fulfillment_error)) return;
    const key = `${status.data.order_id}:${status.data.payment_status}:${status.data.fulfillment_status}:${status.data.fulfillment_error ?? ""}`;
    if (reportedStatus.current === key) return;
    reportedStatus.current = key;
    onUpdated();
  }, [status.data, onUpdated]);
  const quoted = upgrade && !order ? quote.data : undefined;
  const quoteExpired = !!quoted && now >= Date.parse(quoted.quote_expires_at);
  const unitAmount = sku?.amount_fen ?? plan.amount;
  const unitCurrency = sku?.currency ?? plan.currency;
  const unitMonths = sku?.duration_months ?? plan.duration_months;
  const amount = upgrade && !order && !quoted ? "—" : new Intl.NumberFormat(locale, { style: "currency", currency: order?.currency ?? quoted?.currency ?? unitCurrency }).format((order?.amount ?? quoted?.amount ?? unitAmount) / 100);
  const expiresAt = order?.subscription_expires_at ?? quoted?.subscription_expires_at;
  const isUpgrade = upgrade || order?.action === "upgrade";
  const busy = mutation.isPending;

  useEffect(() => {
    const element = dialog.current;
    const previousFocus = document.activeElement;
    const overflow = document.body.style.overflow;
    element?.showModal();
    document.body.style.overflow = "hidden";
    return () => {
      element?.close();
      document.body.style.overflow = overflow;
      if (previousFocus instanceof HTMLElement && previousFocus.isConnected) previousFocus.focus({ preventScroll: true });
    };
  }, []);

  return <dialog ref={dialog} aria-labelledby={titleId} aria-describedby={descriptionId}
    onCancel={(event) => { event.preventDefault(); if (!busy) onClose(); }}
    onClick={(event) => { if (event.target === event.currentTarget && !busy) onClose(); }}
    onKeyDown={(event) => {
      if (event.key !== "Tab") return;
      const controls = event.currentTarget.querySelectorAll<HTMLElement>("button:not(:disabled), input:not(:disabled), a[href]");
      const first = controls[0];
      const last = controls[controls.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last?.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first?.focus();
      }
    }}
    className="fixed inset-0 m-0 h-dvh max-h-none w-screen max-w-none border-0 bg-transparent p-4 text-ink backdrop:bg-black/45 backdrop:backdrop-blur-[3px] open:flex open:items-center open:justify-center sm:p-6">
    <div className="max-h-full w-full max-w-[460px] overflow-y-auto rounded-2xl border border-line bg-card shadow-pop" aria-busy={busy}>
      {completed ? <div className="px-6 py-8 text-center" role="status" aria-live="polite">
        <span className="mx-auto flex size-16 items-center justify-center rounded-full bg-emerald-50 text-emerald-600"><Check className="size-8" aria-hidden="true" /></span>
        <h2 id={titleId} className="mt-5 text-xl font-semibold">{zh ? "支付成功" : "Payment successful"}</h2>
        <p id={descriptionId} className="mt-2 text-sm text-muted">{zh ? "付款完成，权益已到账。" : "Payment complete. Access delivered."}</p>
        <div className="my-6 rounded-xl border border-line bg-primary-soft/30 p-4">
          <p className="text-sm font-medium">{locale === "en" ? plan.plan_id : plan.name}</p>
          <p className="mt-2 text-2xl font-semibold tabular-nums">{amount}</p>
          <p className="mt-2 text-xs text-muted">{channelName}{zh ? " · 已支付" : " · Paid"}</p>
        </div>
        <div className="flex justify-center gap-2"><Button variant="outline" onClick={onViewOrders}>{zh ? "查看订单" : "View orders"}</Button><Button autoFocus onClick={onClose}>{zh ? "完成" : "Done"}</Button></div>
      </div> : <>
      <div className="flex items-start justify-between gap-4 px-6 pt-6">
        <div><h2 id={titleId} className="text-lg font-semibold tracking-tight">{zh ? "确认订阅" : "Confirm subscription"}</h2><p id={descriptionId} className="mt-2 text-xs leading-5 text-muted">{zh ? "核对套餐与金额，再继续完成付款。" : "Review your plan and amount before continuing to payment."}</p></div>
        <Button autoFocus size="icon" variant="ghost" className="-mr-2 -mt-2 shrink-0" disabled={busy} aria-label={zh ? "关闭确认" : "Close review"} onClick={onClose}><X aria-hidden="true" /></Button>
      </div>

      <div className="px-6 pb-6">
        <div className="mt-5 rounded-xl border border-primary/10 bg-primary-soft/50 p-4">
          <div className="flex items-center gap-2"><span className="flex size-7 items-center justify-center rounded-lg bg-card text-primary"><CreditCard className="size-4" aria-hidden="true" /></span><h3 className="text-sm font-semibold">{locale === "en" ? plan.plan_id : plan.name}</h3></div>
          <div className="mt-3 flex flex-wrap items-baseline justify-between gap-2"><span className="text-xs text-muted">{isUpgrade ? (zh ? "Pro → Research 差价升级" : "Pro → Research upgrade") : `${unitMonths} ${zh ? "个月使用权益" : "month of access"}`}</span><span className="text-2xl font-semibold tabular-nums tracking-tight">{amount}</span></div>
          <p className="mt-3 border-t border-primary/10 pt-3 text-xs text-ink-2">{plan.daily_tokens.toLocaleString(locale)} Token / {zh ? "天" : "day"}</p>
        </div>

        <fieldset className="mt-5"><legend className="mb-2.5 text-xs font-medium text-ink-2">{zh ? "支付方式" : "Payment method"}</legend>
          <div className="grid grid-cols-2 gap-3">
            {(["alipay", "wechat"] as const).map((method) => <label key={method} className={`flex items-center justify-between gap-2 rounded-lg border px-3 py-3 text-sm transition-colors ${activeChannel === method ? (method === "alipay" ? "border-sky-300 bg-sky-50 text-sky-700" : "border-emerald-300 bg-emerald-50 text-emerald-700") : "border-line"}`}><span className="flex items-center gap-2"><input type="radio" name="checkout-channel" checked={activeChannel === method} disabled={busy || !!order} onChange={() => setChannel(method)} className="accent-primary" /><span>{method === "alipay" ? (zh ? "支付宝" : "Alipay") : (zh ? "微信支付" : "WeChat Pay")}</span></span>{activeChannel === method && <Check className="size-3.5" aria-hidden="true" />}</label>)}
          </div>
        </fieldset>

        <div className="mt-4 space-y-2 text-[11px] leading-5 text-muted">
          <p>{paymentMode === "mock" ? (zh ? "开发测试模式，不会真实扣款。" : "Development mode. No real charge.") : (zh ? "单次购买，不会自动续费。" : "One-time purchase. No automatic renewal.")}</p>
          <p>{order ? (paid ? (zh ? "付款已收到，正在处理权益。" : "Payment received. Preparing access.") : (zh ? "将继续已有待支付订单，无需重复下单。" : "Continue your pending order without creating another.")) : isUpgrade ? (zh ? "本次支付后即可使用 Research 研究版。" : "Access Research features after payment.") : (zh ? "同套餐续费延长当前有效期；新购从权益实际到账时起按月计算。" : "Same-plan renewals extend your term. New purchases start at fulfillment, measured in months.")}</p>
        </div>

        {expiresAt && <p className="mt-2 text-xs text-muted">{zh ? "预计有效期至：" : "Expected expiry: "}{new Date(expiresAt).toLocaleString(locale)}</p>}
        {isUpgrade && <p className="mt-2 text-xs text-muted">{zh ? "支付成功后立即升级，保留原到期时间，不重置当日 Token 用量。" : "Upgrade after payment, keeping your expiry and today's token usage."}</p>}
        {upgrade && !order && <div className="mt-3 text-xs text-muted">
          {quote.isPending ? <p role="status">{zh ? "正在获取升级报价…" : "Getting upgrade quote…"}</p> : quote.error ? <p role="alert">{billingMessage(quote.error.message, zh)}</p> : quoted && <p>{quoteExpired ? billingMessage("QUOTE_EXPIRED", zh) : `${zh ? "报价有效期至：" : "Quote valid until: "}${new Date(quoted.quote_expires_at).toLocaleString(locale)}`}</p>}
          <Button variant="ghost" size="sm" disabled={quote.isFetching || busy} onClick={() => { mutation.reset(); void quote.refetch(); }}>{zh ? "重新获取报价" : "Get a new quote"}</Button>
        </div>}
        {order?.payment.code_url && displayedOrder?.payment_status === "pending" && <div className="mt-4 space-y-3">
          {entryExpired ? <><p role="status" className="text-xs">{zh ? "支付二维码已过期或有效期未知，请重新获取。" : "The payment QR code has expired or its validity is unknown. Get it again."}</p><Button variant="outline" disabled={busy} onClick={() => mutation.mutate(order)}>{zh ? "重新获取支付二维码" : "Get payment QR code again"}</Button></> : <div className={`rounded-xl border p-4 ${channelStyle}`}><p className="mb-3 text-center text-sm font-semibold">{zh ? `请打开${channelName}扫一扫` : `Scan with ${channelName}`}</p><div className="mx-auto w-fit rounded-lg bg-white p-2"><PaymentCode value={order.payment.code_url} label={activeChannel === "alipay" ? (zh ? "使用支付宝扫码" : "Scan with Alipay") : (zh ? "使用微信扫码" : "Scan with WeChat")} /></div><p className="mt-3 flex items-center justify-center gap-2 text-xs"><LoaderCircle className="size-3.5 animate-spin motion-reduce:animate-none" aria-hidden="true" />{zh ? "等待付款，支付后将自动更新" : "Waiting for payment. Updates automatically."}</p></div>}
          <Button variant="outline" disabled={status.isFetching} onClick={() => { void status.refetch(); }}>{zh ? "查询支付状态" : "Check payment status"}</Button>
          {status.error && <p role="alert" className="text-xs">{billingMessage(status.error.message, zh)}</p>}
        </div>}
        {displayedOrder && displayedOrder.payment_status !== "pending" && <p role="status" className="mt-3 text-xs">{paid ? (zh ? "付款成功，正在确认权益到账，请勿重复付款。" : "Payment received. Preparing your access; please do not pay again.") : (zh ? "订单已关闭，请查看订单。" : "Order closed. View your orders.")}</p>}
        {mutation.error && <p role="alert" className="mt-3 rounded-lg bg-danger-soft p-3 text-xs leading-5 text-danger">{billingMessage(mutation.error.message, zh)}</p>}
        {mutation.data && !mutation.data.payment.redirect_url && !mutation.data.payment.code_url && <p role="status" className="mt-3 text-xs leading-5 text-muted">{zh ? "订单已保存，请在近期订单中查看支付或权益到账状态。" : "Order saved. Check payment and entitlement status in your orders."}</p>}

        <div className="mt-5 flex items-center justify-between border-t border-line pt-4"><span className="text-xs text-muted">{paid ? (zh ? "实付金额" : "Amount paid") : (zh ? "本次应付" : "Amount due")}</span><strong className="text-lg tabular-nums">{amount}</strong></div>
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="ghost" disabled={busy} onClick={onClose}>{zh ? "取消" : "Cancel"}</Button>
          {displayedOrder && displayedOrder.payment_status !== "pending" ? <Button onClick={onViewOrders}>{zh ? "查看订单" : "View orders"}</Button> : (mutation.data && (mutation.data.payment_status !== "pending" || !mutation.data.payment.redirect_url)) ? <Button onClick={onViewOrders}>{zh ? "查看订单" : "View orders"}</Button> : mutation.data?.payment.redirect_url ? <a href={mutation.data.payment.redirect_url} className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-primary px-4 text-sm font-medium text-primary-foreground outline-none hover:bg-primary-deep focus-visible:ring-2 focus-visible:ring-primary">{zh ? "继续前往支付宝" : "Continue to Alipay"}<ArrowUpRight className="size-4" aria-hidden="true" /></a> : <Button disabled={busy || paymentMode === "disabled" || (upgrade && !pendingOrder && (!quoted || quote.isFetching || !!quote.error || quoteExpired))} onClick={() => mutation.mutate(order)}>{busy ? <><LoaderCircle className="animate-spin motion-reduce:animate-none" aria-hidden="true" />{zh ? "正在获取支付入口…" : "Preparing payment…"}</> : <>{paymentMode === "mock" ? (zh ? "创建测试订单" : "Create test order") : (zh ? "获取支付二维码" : "Get payment QR code")}<ArrowUpRight aria-hidden="true" /></>}</Button>}
        </div>
      </div>
      </>}
    </div>
  </dialog>;
}
