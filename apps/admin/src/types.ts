export type UsageWindow = {
  rule_id: string; metric: string; purpose: string; capability_id: string | null;
  limit: number; used: number; held: number; remaining: number;
  window_start: string | null; window_end: string | null;
  window_type: string; duration_seconds: number | null; accounting_basis: string;
};
export type UnclosedGrant = {
  grant_id: string; task_id: string | null; status: string;
  overage: boolean; settlement_status: string; created_at: string | null;
};
export type AdminUser = {
  user_id: string; name: string | null; email: string; created_at: string;
  plan_id: string | null; policy_revision: string | null;
  expires_at: string | null; source: string | null;
  entitlement_enabled: boolean | null; entitlement_status: string; model_calls_enabled: boolean; usage_windows: UsageWindow[];
  unclosed_grants?: UnclosedGrant[];
};
export type AdminUsers = {
  items: AdminUser[]; total: number; page: number; page_size: number; plans: string[];
  stats: { total_users: number; free_users: number; abnormal_users: number };
  updated_at: string; usage_status: string; usage_note: string;
};
export type SkillLimit = { period: 'day' | 'month'; limit: number };
export type RolloutStats = { latest_users: number; outdated_users: number; blocked_users: number };
export type Plan = {
  plan_id: 'basic' | 'pro' | 'research';
  name: string;
  daily_tokens: number;
  deep_research: boolean;
  models?: string[];
  skills?: string[];
  skill_limits?: Record<string, SkillLimit>;
  policy_revision: string | null;
  published: boolean;
  model_risk_ready: boolean;
  capabilities: string[];
  published_at: string | null;
  auto_rollout?: boolean;
  rollout_stats?: RolloutStats;
};

export type ExportModel = { capability_id: string; model_id: string; label: string; provider_id: string; enabled: boolean; version: string };
export type ExportSkill = { capability_id: string; name: string; label: string | null; description: string; owned_tools: string[]; dependencies: string[]; version: string };
export type ExportTool = { capability_id: string; name: string; layer: string; owner_skill?: string; description: string; version: string };
export type PlanEditorState = {
  plans: Plan[];
  export_models: ExportModel[];
  export_skills: ExportSkill[];
  export_tools: ExportTool[];
  model_budgets: Record<string, {
    schema_version: number;
    input_basis: 'risk_assessed_utf8_v1';
    input_overhead_tokens: number;
    input_bytes_per_token: 1 | 2;
    context_window_tokens: number;
    max_output_tokens: number;
    output_limit_semantics: 'completion_including_reasoning';
  }>;
  risk_profile: string;
  drift: { added_models: string[]; removed_models: string[]; added_skills: string[]; removed_skills: string[] };
};

export type VisualPublishDiff = {
  plan_id: 'basic' | 'pro' | 'research';
  old_revision: string | null;
  new_revision: string;
  daily_tokens_before: number | null;
  daily_tokens_after: number;
  added_models: string[];
  removed_models: string[];
  added_skills: string[];
  removed_skills: string[];
  skill_limits_before: Record<string, SkillLimit>;
  skill_limits_after: Record<string, SkillLimit>;
};

export type BillingProfile = {
  plan_id: 'basic' | 'pro' | 'research';
  display_name_zh: string;
  display_name_en: string;
  description_zh: string;
  description_en: string;
  benefits_json: { zh?: string[]; en?: string[] };
  features_json: Record<string, unknown>;
};

export type BillingSku = {
  sku_id: string;
  plan_id: 'pro' | 'research';
  billing_cycle: 'monthly' | 'quarterly' | 'yearly' | 'custom';
  duration_months: number;
  amount_fen: number;
  original_amount_fen: number | null;
  currency: 'CNY';
  badge_text: string | null;
  enabled: boolean;
  is_standard_monthly: boolean;
  sort_order: number;
};

export type AdminBillingCatalog = { profiles: BillingProfile[]; skus: BillingSku[] };

export type AdminBillingOrder = {
  order_id: string;
  user_id: string;
  user_email: string | null;
  plan_id: string;
  sku_id: string | null;
  amount: number;
  currency: string;
  channel: string;
  mode: string;
  payment_status: string;
  fulfillment_status: string;
  fulfillment_error: string | null;
  transaction_id: string | null;
  created_at: string;
  paid_at: string | null;
  fulfilled_at: string | null;
  subscription_expires_at: string | null;
};
