import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { runInNewContext } from "node:vm";
import test from "node:test";
import ts from "typescript";

test("real query polling reads local state through channel-query restrictions and renders notification completion", async () => {
  const load = createRequire(__filename);
  const { JSDOM } = load("jsdom");
  const dom = new JSDOM("<div id='root'></div>", { url: "https://web.example.test" });
  const globals = globalThis as unknown as Record<string, unknown>;
  const previous = new Map<string, PropertyDescriptor | undefined>();
  for (const [key, value] of Object.entries({ window: dom.window, document: dom.window.document,
    HTMLElement: dom.window.HTMLElement, IS_REACT_ACT_ENVIRONMENT: true })) {
    previous.set(key, Object.getOwnPropertyDescriptor(globalThis, key));
    Object.defineProperty(globalThis, key, { value, configurable: true, writable: true });
  }
  dom.window.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  dom.window.HTMLDialogElement.prototype.close = function () { this.open = false; };
  const React = load("react");
  const { createRoot } = load("react-dom/client");
  const query = load("@tanstack/react-query");
  const client = new query.QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  const root = createRoot(dom.window.document.getElementById("root"));
  let confirmed = false, delivered = false, reads = 0, channelQueries = 0, updates = 0;
  const order = { order_id: "a".repeat(32), plan_id: "pro", amount: 123, currency: "CNY", channel: "alipay",
    mode: "live", payment_status: "pending", fulfillment_status: "pending", payment: { code_url: "test://qr", expires_at: "2099-01-01T00:00:00Z" } };
  const deps: Record<string, unknown> = {
    react: React, "react/jsx-runtime": load("react/jsx-runtime"),
    "@tanstack/react-query": { ...query, useQuery: (options: Record<string, unknown>) => query.useQuery({ ...options,
      refetchInterval: options.refetchInterval ? (state: unknown) => typeof options.refetchInterval === "function" && options.refetchInterval(state) === false ? false : 20 : false }) },
    "lucide-react": { ArrowUpRight: () => null, Check: () => null, CreditCard: () => null, LoaderCircle: () => null, X: () => null },
    "./payment-code": { PaymentCode: () => React.createElement("span", null, "test QR") },
    "./billing-state": { billingMessage: (code: string) => code },
    "@/components/ui/button": { Button: ({ children, variant: _variant, size: _size, ...props }: Record<string, unknown>) => React.createElement("button", props, children) },
    "@/clients/backend/billing": { billing: {
      order: async () => { reads++; return { ...order, payment_status: confirmed ? "paid" : "pending", fulfillment_status: delivered ? "completed" : "pending" }; },
      action: async () => { channelQueries++; throw new Error("PAYMENT_QUERY_IDENTITY_UNVERIFIED"); },
    } },
  };
  const exports: Record<string, unknown> = {};
  runInNewContext(ts.transpileModule(readFileSync("features/settings/components/subscription/checkout-dialog.tsx", "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
  }).outputText, { exports, document: dom.window.document, window: dom.window, HTMLElement: dom.window.HTMLElement,
    require: (id: string) => { assert.ok(id in deps, id); return deps[id]; } });
  try {
    await React.act(async () => root.render(React.createElement(query.QueryClientProvider, { client },
      React.createElement(exports.CheckoutDialog, { plan: { plan_id: "pro", name: "Pro", daily_tokens: 100 },
        pendingOrder: order, paymentMode: "live", userId: "test", locale: "zh-CN", now: Date.now(),
        onClose() {}, onViewOrders() {}, onUpdated() { updates++; } }))));
    await React.act(async () => { await new Promise((resolve) => setTimeout(resolve, 100)); });
    assert.ok(reads >= 2, "local reads continue while the channel query would reject identity");
    assert.equal(channelQueries, 0);
    confirmed = true; // The server has committed a verified notification and fulfilled the order.
    for (let attempt = 0; attempt < 20 && !dom.window.document.body.textContent.includes("请勿重复付款"); attempt++) {
      await React.act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    }
    assert.match(dom.window.document.body.textContent, /请勿重复付款/);
    assert.ok(!dom.window.document.body.textContent.includes("test QR"));
    assert.ok(!dom.window.document.body.textContent.includes("权益已到账"));
    delivered = true;
    for (let attempt = 0; attempt < 20 && !dom.window.document.body.textContent.includes("权益已到账"); attempt++) {
      await React.act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    }
    assert.match(dom.window.document.body.textContent, /付款完成，权益已到账/);
    assert.match(dom.window.document.body.textContent, /支付成功/);
    assert.ok(!dom.window.document.body.textContent.includes("test QR"));
    assert.ok(!dom.window.document.body.textContent.includes("取消"));
    assert.ok(!dom.window.document.body.textContent.includes("获取支付二维码"));
    const readsAtCompletion = reads;
    await React.act(async () => { await new Promise((resolve) => setTimeout(resolve, 80)); });
    assert.equal(reads, readsAtCompletion, "completion stops polling");
    assert.ok(updates > 0);
    assert.equal(channelQueries, 0);
  } finally {
    await React.act(async () => root.unmount());
    client.clear(); dom.window.close();
    for (const [key, descriptor] of previous) {
      if (descriptor) Object.defineProperty(globalThis, key, descriptor);
      else delete globals[key];
    }
  }
});
