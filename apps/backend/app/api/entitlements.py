"""Unified read-only entitlement output for Web, Agent, and future business modules."""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from app.core.database import session_scope
from app.core.identity import require_user
from app.core.responses import ok
from app.models.agent_entitlements import EntitlementPolicyRow, WindowCounterRow
from app.models.billing import BillingPlanProfileRow
from app.services.agent_entitlements.admin import pool_balance
from app.services.agent_entitlements.lifecycle import reconcile_owner
from app.services.agent_entitlements.plans import PLANS
from app.services.agent_entitlements.policy import EntitlementPolicy
from app.services.agent_entitlements.service import now_utc
from app.services.billing.catalog import DEFAULT_PROFILES

router = APIRouter(prefix='/api/v1/entitlements', tags=['entitlements'])


@router.get('/me')
async def my_entitlements(identity=Depends(require_user)):
    owner_id = 'user:' + identity.subject_id
    now = now_utc()
    async with session_scope() as db:
        owner, pending = await reconcile_owner(db, owner_id)
        if owner is None:
            return ok({
                'plan': {
                    'id': None,
                    'name': None,
                    'status': 'unassigned',
                    'expires_at': None,
                    'source': None,
                },
                'quotas': [],
                'capabilities': {'models': [], 'skills': []},
                'features': {},
                'rollout_status': {'pending_upgrade': False, 'reason': None},
            })

        expired = owner.expires_at is not None and owner.expires_at <= now
        status = 'disabled' if not owner.enabled else 'expired' if expired else 'active'

        profile_row = await db.get(BillingPlanProfileRow, owner.plan_id)
        default_profile = DEFAULT_PROFILES.get(owner.plan_id, {})
        plan_name = (
            profile_row.display_name_zh if profile_row
            else default_profile.get('display_name_zh') or (PLANS[owner.plan_id][0] if owner.plan_id in PLANS else owner.plan_id)
        )
        features = dict(profile_row.features_json) if profile_row and isinstance(profile_row.features_json, dict) else dict(default_profile.get('features_json') or {})

        policy_row = await db.get(EntitlementPolicyRow, owner.policy_revision)
        quotas = []
        models: list[str] = []
        skills: list[str] = []
        if policy_row is not None:
            policy = EntitlementPolicy.model_validate(policy_row.payload)
            caps = [c.capability_id for c in policy.permission_snapshot.capabilities]
            models = [c for c in caps if c.startswith('model:')]
            skills = [c for c in caps if c.startswith('skill:')]
            for rule in policy.rules:
                if rule.accounting_basis == 'free':
                    continue
                window = rule.window(owner_id, policy.policy_revision, now)
                if rule.quota_pool:
                    used, held = await pool_balance(db, owner_id, rule.rule_id, window)
                else:
                    counter = await db.get(WindowCounterRow, window.window_id)
                    used, held = (counter.used, counter.held) if counter else (0, 0)
                quotas.append({
                    'key': rule.rule_id,
                    'metric': rule.metric,
                    'unit': rule.unit,
                    'capability_id': rule.capability_id,
                    'limit': rule.limit_units,
                    'used': used,
                    'held': held,
                    'remaining': max(0, rule.limit_units - used - held),
                    'period': getattr(rule, 'natural_period', 'day') if rule.window_type == 'natural' else rule.window_type,
                    'reset_at': window.end.isoformat() if window.end else None,
                    'timezone': window.timezone,
                })

        return ok({
            'plan': {
                'id': owner.plan_id,
                'name': plan_name,
                'status': status,
                'expires_at': owner.expires_at.isoformat() if owner.expires_at else None,
                'source': owner.source,
                'policy_revision': owner.policy_revision,
            },
            'quotas': quotas,
            'capabilities': {'models': models, 'skills': skills},
            'features': features,
            'rollout_status': {
                'pending_upgrade': pending in ('ROLLOUT_PENDING_DRAIN', 'ACTIVE_GRANTS_REQUIRE_DRAIN'),
                'reason': pending,
            },
        })
