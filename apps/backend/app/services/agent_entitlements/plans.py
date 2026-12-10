"""Fixed product plans built from an actual reviewed Worker capability export.

No default model risk approval; the operator supplies evidence separately.
"""
import argparse
import json
from pathlib import Path
from agent_contracts.canonical import digest
from agent_contracts.v2 import ModelIdentity, ToolIdentity, SkillIdentity
from .policy import EntitlementPolicy

PLANS = {'basic': ('Basic 基础版', 2_000_000), 'pro': ('Pro 专业版', 5_000_000), 'research': ('Research 研究版', 10_000_000)}
POOL = 'formal-daily-tokens-v1'


def _normalize_skill_plans(skill_plans: dict[str, list[str] | tuple[str, ...]] | None) -> dict[str, set[str]]:
    normalized: dict[str, set[str]] = {}
    for raw_key, plans in (skill_plans or {}).items():
        key = raw_key if raw_key.startswith('skill:') else f'skill:{raw_key}'
        selected = {p.strip() for p in plans if p.strip()}
        unknown = selected - set(PLANS)
        if unknown:
            raise ValueError(f'unknown plan(s) for {key}: {", ".join(sorted(unknown))}')
        normalized[key] = selected
    return normalized


def _normalize_model_plans(model_plans: dict[str, list[str] | tuple[str, ...] | set[str]] | None,
                           model_ids: set[str]) -> dict[str, set[str]] | None:
    if model_plans is None:
        return None
    normalized: dict[str, set[str]] = {}
    for plan in PLANS:
        raw_items = model_plans.get(plan) or ()
        selected = {m if m.startswith('model:') else f'model:{m}' for m in raw_items if str(m).strip()}
        if not selected:
            raise ValueError(f'plan {plan} requires at least one model')
        unknown = selected - model_ids
        if unknown:
            raise ValueError(f'model_plans for {plan} has unknown model(s): {", ".join(sorted(unknown))}')
        normalized[plan] = selected
    return normalized


def build(capabilities, *, release, model_budgets=None, risk_profile=None, skill_plans=None,
          daily_limits=None, model_plans=None, skill_limits=None):
    if not release:
        raise ValueError('release required')
    identities = []
    for entry in capabilities['capabilities']:
        raw = entry['identity']
        cls = {'model': ModelIdentity, 'tool': ToolIdentity, 'skill': SkillIdentity}[raw['kind']]
        identity = cls.model_validate(raw)
        if entry['version'] != digest(identity.model_dump(mode='json')):
            raise ValueError('capability digest conflict')
        identities.append((identity, entry['version']))
    ids = [i.capability_id for i, _ in identities]
    if len(ids) != len(set(ids)) or not any(i.kind == 'model' for i, _ in identities):
        raise ValueError('unique real model and capability identities required')
    if 'tool:run_command' in ids:
        raise ValueError('shell is outside this product release')
    model_ids = {i.capability_id for i, _ in identities if i.kind == 'model'}
    if risk_profile and not model_budgets:
        raise ValueError('model risk profile requires at least one reviewed model budget')
    # A model without a budget remains denied by Permit. Do not require
    # enabling unrelated models just to configure one supported model.
    if set(model_budgets or {}) - model_ids:
        raise ValueError('model budget profile has an unknown model identity')
    normalized_model_plans = _normalize_model_plans(model_plans, model_ids)
    skill_metadata = capabilities.get('skill_metadata') or {}
    normalized_skill_plans = _normalize_skill_plans(skill_plans)
    skill_ids = {i.capability_id for i, _ in identities if i.kind == 'skill'}
    if set(normalized_skill_plans) - skill_ids:
        raise ValueError('skill_plans has an unknown skill identity')
    owned_to_skill: dict[str, str] = {}
    for skill_id, meta in skill_metadata.items():
        for tool_id in (meta or {}).get('owned_tools') or ():
            if tool_id in owned_to_skill and owned_to_skill[tool_id] != skill_id:
                raise ValueError(f'tool ownership conflict for {tool_id}: {owned_to_skill[tool_id]} vs {skill_id}')
            owned_to_skill[tool_id] = skill_id

    def _skill_allowed(plan: str, skill_id: str) -> bool:
        return plan in normalized_skill_plans.get(skill_id, {'research'})

    def _included(plan: str, capability_id: str, kind: str) -> bool:
        if kind == 'model' and normalized_model_plans is not None:
            return capability_id in normalized_model_plans[plan]
        if kind == 'skill':
            return _skill_allowed(plan, capability_id)
        if kind == 'tool' and capability_id in owned_to_skill:
            return _skill_allowed(plan, owned_to_skill[capability_id])
        return True

    policies = []
    for plan, (_, default_limit) in PLANS.items():
        limit = int((daily_limits or {}).get(plan, default_limit))
        if limit < 1:
            raise ValueError(f'plan {plan} daily limit must be positive')
        revision = f'{plan}-v1-{release}'
        permissions = [dict(schema_version=1, capability_id=i.capability_id, capability_version=v,
            invocation_modes=['internal','model_selected','forced','explicit_user'],
            purposes=['main','summary'] if i.kind == 'model' else ['tool'] if i.kind == 'tool' else ['skill_activation'],
            max_attempts=None, dependency_versions={}) for i, v in identities
            if _included(plan, i.capability_id, i.kind)]
        plan_cap_ids = {p['capability_id'] for p in permissions}
        for cap_id in sorted(plan_cap_ids):
            if not cap_id.startswith('skill:'):
                continue
            meta = skill_metadata.get(cap_id) or {}
            required = [*(meta.get('owned_tools') or ()), *(meta.get('dependencies') or ())]
            missing = [dep for dep in required if dep not in plan_cap_ids]
            if missing:
                raise ValueError(f'plan {plan} includes {cap_id} but is missing dependencies: {", ".join(missing)}')
        rules = [dict(schema_version=1, rule_id='daily-tokens', metric='tokens', unit='token', capability_id=None,
            purpose='all', limit_units=limit, reservation_units=0, call_upper_bound=0,
            accounting_basis='trusted_start', window_type='natural', natural_period='day',
            duration_seconds=None, timezone='Asia/Shanghai', anchor=None, quota_pool=POOL)]
        for raw_skill_id, cfg in sorted(((skill_limits or {}).get(plan) or {}).items()):
            skill_id = raw_skill_id if raw_skill_id.startswith('skill:') else f'skill:{raw_skill_id}'
            if skill_id not in plan_cap_ids:
                raise ValueError(f'skill_limits for {plan} references unauthorized skill {skill_id}')
            period = cfg.get('period', 'day')
            if period not in ('day', 'month'):
                raise ValueError(f'invalid skill limit period {period!r}')
            skill_limit = int(cfg['limit'])
            if skill_limit < 1:
                raise ValueError(f'skill limit for {skill_id} must be positive')
            skill_name = skill_id[len('skill:'):]
            rules.append(dict(schema_version=1, rule_id=f'skill-limit:{skill_name}', metric='attempted_units',
                unit='activation', capability_id=skill_id, purpose='skill_activation',
                limit_units=skill_limit, reservation_units=1, call_upper_bound=1,
                accounting_basis='trusted_start', window_type='natural', natural_period=period,
                duration_seconds=None, timezone='Asia/Shanghai', anchor=None,
                quota_pool=f'skill-limit-{period}:{skill_name}'))
        for rule_id, unit, purpose in [('tools-free','call','tool'),('skills-free','activation','skill_activation')]:
            rules.append(dict(schema_version=1, rule_id=rule_id, metric='attempted_units', unit=unit,
                capability_id=None, purpose=purpose, limit_units=0, reservation_units=0, call_upper_bound=0,
                accounting_basis='free', window_type='natural', duration_seconds=None, timezone='Asia/Shanghai', anchor=None))
        policy = EntitlementPolicy.model_validate(dict(schema_version=1, reservation_mode='per_call', dynamic_model_budget=True,
            model_budget_profiles=model_budgets or {}, policy_revision=revision,
            plan_id=plan, permission_snapshot=dict(schema_version=1, permission_snapshot_id=revision+':snapshot',
                policy_revision=revision, catalog_revision=digest(capabilities), capabilities=permissions), rules=rules,
            grant_ttl_seconds=7200, permit_ttl_seconds=120, start_ttl_seconds=30, conservative_clock_skew_ms=1000,
            token_scope='prompt_plus_completion', missing_usage_strategy='hold_and_reconcile', overage_strategy='record_and_block',
            unused_release_strategy='sealed_complete_only', model_risk_profile=risk_profile,
            disable_scope='every_start', emergency_scope='grant_root'))
        policies.append(policy.model_dump(mode='json'))
    return {'policies':policies, 'capabilities':capabilities}


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--capabilities',required=True); p.add_argument('--release',required=True)
    p.add_argument('--model-budgets', help='Reviewed per-model deployment risk constraints JSON'); p.add_argument('--risk-profile')
    p.add_argument('--previous-bundle', help='Reuse budget/risk settings from an existing formal bundle; no database writes')
    p.add_argument('--input-bytes-per-token', type=int, choices=[1, 2],
                   help='Explicit input risk estimate: 1 preserves historical behavior, 2 reduces byte-based reservation')
    p.add_argument('--skill-plans', action='append', default=[],
                   help='Override skill plan availability as skill_name=plan1,plan2 (default: research)')
    p.add_argument('--output',required=True)
    a=p.parse_args()
    previous = None
    if a.previous_bundle:
        previous = EntitlementPolicy.model_validate(
            json.loads(Path(a.previous_bundle).read_text(encoding='utf-8'))['policies'][0])
    budgets = ({k:v.model_dump(mode='json') for k,v in previous.model_budget_profiles.items()}
               if previous else {})
    if a.model_budgets:
        budgets.update(json.loads(Path(a.model_budgets).read_text(encoding='utf-8')))
    if a.input_bytes_per_token is not None:
        for profile in budgets.values():
            profile['input_bytes_per_token'] = a.input_bytes_per_token
    risk_profile = a.risk_profile if a.risk_profile is not None else previous.model_risk_profile if previous else None
    if not risk_profile or not budgets:
        p.error('model_risk_profile/model_budget_profiles missing: provide --risk-profile and --model-budgets; '
                '--previous-bundle does not create missing risk configuration')
    parsed_skill_plans: dict[str, list[str]] = {}
    for item in a.skill_plans:
        if '=' not in item:
            p.error(f'invalid --skill-plans entry {item!r}; expected skill_name=plan1,plan2')
        skill_name, raw_plans = item.split('=', 1)
        parsed_skill_plans[skill_name.strip()] = [plan.strip() for plan in raw_plans.split(',') if plan.strip()]
    bundle=build(json.loads(Path(a.capabilities).read_text(encoding='utf-8')),release=a.release,
                 model_budgets=budgets, risk_profile=risk_profile, skill_plans=parsed_skill_plans or None)
    Path(a.output).write_text(json.dumps(bundle,ensure_ascii=False,indent=2),encoding='utf-8')
