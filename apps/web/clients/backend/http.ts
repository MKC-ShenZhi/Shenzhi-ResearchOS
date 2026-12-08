import type { ApiEnvelope } from "./types";

/** 浏览器一律打同源 `/api/v1`，由 Next 微后端转发到 FastAPI（BUSINESS_BACKEND_URL） */
export const API_PREFIX = "/api/v1";

export interface ApiErrorOptions {
  retryable?: boolean;
  requestId?: string | null;
}

export class ApiError extends Error {
  code: number | string;
  status: number;
  retryable: boolean | undefined;
  requestId: string | null;

  constructor(
    code: number | string,
    message: string,
    status = 400,
    options: ApiErrorOptions = {},
  ) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
    this.retryable = options.retryable;
    this.requestId = options.requestId ?? null;
  }
}

export function isAbortError(error: unknown): boolean {
  return error instanceof Error && error.name === "AbortError";
}

export function requestIdForApiError(error: unknown): string | undefined {
  return error instanceof ApiError ? error.requestId ?? undefined : undefined;
}

export function apiPath(path: string, version: "v1" | "v2" = "v1") {
  const p = path.startsWith("/") ? path : `/${path}`;
  return `/api/${version}${p}`;
}

export function agentApiPath(path: string) {
  return apiPath(path, "v2");
}

/** Backend identity is supplied only by the same-origin BFF. */
export function requestHeaders(extra?: HeadersInit): Headers {
  return new Headers(extra);
}

/** Reject a request if cookies changed accounts before the BFF resolved them.
 * This is a precondition, never an authentication credential.
 */
export function expectedUserHeaders(userId: string): HeadersInit {
  return { "x-shenzhi-expected-user-id": userId };
}

// Serialize first contact so parallel config/history/upload requests cannot issue
// different anonymous cookies. This is transport bootstrap, not an account system.
let identityReady: Promise<void> | undefined;
async function ensureBackendIdentity() {
  if (typeof window === "undefined") return;
  identityReady ??= fetch(apiPath("/identity/bootstrap"), { cache: "no-store", signal: AbortSignal.timeout(30000) }).then((response) => {
    if (!response.ok) throw new ApiError(20004, "无法连接生成服务", response.status, {
      requestId: response.headers.get("X-Request-ID"),
    });
  }).catch((error) => { identityReady = undefined; throw error; });
  await identityReady;
}

export async function apiJson<T>(
  path: string,
  init: RequestInit = {},
  version: "v1" | "v2" = "v1",
  timeoutMs = 30_000,
): Promise<T> {
  init.signal?.throwIfAborted();
  await ensureBackendIdentity();
  init.signal?.throwIfAborted();
  const headers = requestHeaders(init.headers);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(apiPath(path, version), { ...init, headers, signal: init.signal ? AbortSignal.any([init.signal, AbortSignal.timeout(timeoutMs)]) : AbortSignal.timeout(timeoutMs) });
  const requestId = res.headers.get("X-Request-ID");
  if (res.status === 204) return undefined as T;
  let payload: unknown;
  try {
    payload = await res.json();
  } catch {
    throw new ApiError(
      20004,
      res.ok ? "响应无法解析" : `请求失败 (${res.status})`,
      res.status,
      { requestId },
    );
  }

  if (isKnowledgeErrorPayload(payload)) {
    throw new ApiError(payload.code, payload.message, res.status, {
      retryable: payload.retryable,
      requestId: payload.requestId ?? requestId,
    });
  }

  const envelope = isRecord(payload) ? (payload as Partial<ApiEnvelope<T>>) : null;
  if (!res.ok || !envelope || envelope.code !== 0 || envelope.data === undefined) {
    throw new ApiError(
      envelope?.code ?? 20004,
      envelope?.message || "生成服务暂不可用",
      res.status,
      { requestId },
    );
  }

  return envelope.data;
}

/** Binary Backend request using the same identity bootstrap and error contract as apiJson. */
export async function apiBlob(path: string, init: RequestInit = {}, version: "v1" | "v2" = "v1"): Promise<Blob> {
  init.signal?.throwIfAborted();
  await ensureBackendIdentity();
  init.signal?.throwIfAborted();
  const headers = requestHeaders(init.headers);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const res = await fetch(apiPath(path, version), {
    ...init, headers, cache: init.cache ?? "no-store",
    signal: init.signal ? AbortSignal.any([init.signal, AbortSignal.timeout(90_000)]) : AbortSignal.timeout(90_000),
  });
  const requestId = res.headers.get("X-Request-ID");
  if (!res.ok) {
    let payload: unknown;
    try { payload = await res.json(); } catch { payload = null; }
    const body = isRecord(payload) ? payload : null;
    const code = typeof body?.code === "number" || typeof body?.code === "string" ? body.code : 20004;
    throw new ApiError(code, typeof body?.message === "string" ? body.message : `请求失败 (${res.status})`, res.status, { requestId });
  }
  const blob = await res.blob();
  if (!blob.size) throw new ApiError(20004, "语音合成服务未返回音频", res.status, { requestId });
  return blob;
}

export function agentApiJson<T>(path: string, init: RequestInit = {}) {
  return apiJson<T>(path, init, "v2");
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isKnowledgeErrorPayload(
  value: unknown,
): value is {
  code: string;
  message: string;
  retryable: boolean;
  requestId: string | null;
} {
  if (!isRecord(value)) return false;
  return typeof value.code === "string" &&
    typeof value.message === "string" &&
    typeof value.retryable === "boolean" &&
    (value.requestId === null || typeof value.requestId === "string");
}
