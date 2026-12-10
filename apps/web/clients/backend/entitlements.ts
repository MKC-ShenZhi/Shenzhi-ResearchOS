import { useQuery } from "@tanstack/react-query";
import { ApiError, agentApiPath, apiJson, expectedUserHeaders } from "./http";

export type UsageWindow = {
  rule_id: string; metric: string; unit: string;
  limit_units: number; held_units: number; used_units: number; remaining_units: number;
  window_ref: { window_id: string; window_type: "fixed" | "natural" | "rolling"; end: string | null; timezone: string | null };
};

export type EntitlementUsage = {
  schema_version: number; plan_id: string; token_scope: string; windows: UsageWindow[];
};

export type UnifiedQuota = {
  key: string;
  metric: string;
  unit: string;
  capability_id: string | null;
  limit: number;
  used: number;
  held: number;
  remaining: number;
  period: string;
  reset_at: string | null;
  timezone: string | null;
};

export type UnifiedEntitlement = {
  plan: {
    id: string | null;
    name: string | null;
    status: "unassigned" | "active" | "expired" | "disabled";
    expires_at: string | null;
    source: string | null;
    policy_revision?: string | null;
  };
  quotas: UnifiedQuota[];
  capabilities: { models: string[]; skills: string[] };
  features: Record<string, unknown>;
  rollout_status: { pending_upgrade: boolean; reason: string | null };
};

export async function fetchUnifiedEntitlements(userId: string): Promise<UnifiedEntitlement> {
  return apiJson<UnifiedEntitlement>("/entitlements/me", { headers: expectedUserHeaders(userId) });
}

export function useEntitlements(userId?: string) {
  return useQuery({
    queryKey: ["unified-entitlements", userId],
    queryFn: () => fetchUnifiedEntitlements(userId!),
    enabled: !!userId,
    staleTime: 60_000,
    refetchOnWindowFocus: true,
    retry: false,
  });
}

/** Agent control's public read endpoint returns the v2 wire payload, not an API envelope. */
export async function fetchEntitlementUsage(userId: string): Promise<EntitlementUsage> {
  const response = await fetch(agentApiPath("/agent/entitlements"), {
    headers: expectedUserHeaders(userId), cache: "no-store", signal: AbortSignal.timeout(30000),
  });
  const payload = await response.json();
  if (!response.ok) {
    throw new ApiError(payload.error?.reason_code ?? payload.code ?? "USAGE_UNAVAILABLE",
      payload.error?.message ?? payload.message ?? "USAGE_UNAVAILABLE", response.status);
  }
  return payload as EntitlementUsage;
}
