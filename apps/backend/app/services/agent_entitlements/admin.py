"""Audited Admin-only plan operations. Each caller owns a database transaction."""
from datetime import datetime
from sqlalchemy import bindparam, or_, select, text
from agent_contracts.canonical import digest
from app.models.agent_entitlements import (PlanReleaseRow, EntitlementPolicyRow, OwnerEntitlementRow,
    EntitlementAuditRow, GrantRootRow, SubmissionRow, WindowCounterRow)
from .policy import EntitlementPolicy
from .plans import PLANS, POOL, build
from .service import require, uid, now_utc
from .dates import add_calendar_months


async def list_audit(db, *, page, page_size):
    rows = (await db.scalars(select(EntitlementAuditRow).where(
        or_(EntitlementAuditRow.principal.startswith('local-admin:'),
            EntitlementAuditRow.principal.startswith('ssh-admin:'))).order_by(
        EntitlementAuditRow.created_at.desc(), EntitlementAuditRow.audit_id.desc())
        .offset((page - 1) * page_size).limit(page_size))).all()
    targets = []
    for row in rows:
        payload = row.payload if isinstance(row.payload, dict) else {}
        request = payload.get('request')
        request = request if isinstance(request, dict) else {}
        ids = request.get('user_ids', [])
        ids = [value for value in ids if isinstance(value, str) and value] if isinstance(ids, list) else []
        owner = payload.get('owner_id')
        if not ids and isinstance(owner, str) and owner.startswith('user:') and owner[5:]:
            ids = [owner[5:]]
        targets.append(list(dict.fromkeys(ids)))
    user_ids = sorted({user_id for ids in targets for user_id in ids})
    emails = {}
    if user_ids:
        users = (await db.execute(text('SELECT id, email FROM "user" WHERE id IN :ids')
            .bindparams(bindparam('ids', expanding=True)), {'ids': user_ids})).mappings().all()
        emails = {user['id']: user['email'] for user in users}
    return {'items': [dict(operation_id=row.operation_id, principal=row.principal, reason=row.reason,
        created_at=row.created_at.isoformat(), payload=row.payload,
        target_accounts=[{'user_id': user_id, 'email': emails.get(user_id)} for user_id in ids])
        for row, ids in zip(rows, targets)], 'page': page}


async def admin_lock(db):
    # Serializes publication, initial assignment and operation-id replay on PostgreSQL.
    # Quota/settlement operations still use the owner -> grant lock order.
    if db.bind.dialect.name == 'postgresql':
        await db.execute(text('SELECT pg_advisory_xact_lock(739201120)'))


async def replay(db, operation_id, principal, request):
    old = await db.scalar(select(EntitlementAuditRow).where(EntitlementAuditRow.operation_id == operation_id))
    if old:
        require(old.principal == principal and old.payload.get('request') == request, 'IDEMPOTENCY_CONFLICT')
        return old.payload['result']


async def pool_balance(db, owner_id, rule_id, window):
    """Aggregate used/held for a shared quota_pool rule within the exact window."""
    rows = (await db.scalars(select(WindowCounterRow).where(
        WindowCounterRow.owner_id == owner_id, WindowCounterRow.rule_id == rule_id))).all()
    start_val = window.get('start') if isinstance(window, dict) else window.start
    end_val = window.get('end') if isinstance(window, dict) else window.end
    wtype = window.get('window_type') if isinstance(window, dict) else window.window_type
    tz = window.get('timezone') if isinstance(window, dict) else window.timezone
    start_dt = datetime.fromisoformat(start_val.replace('Z', '+00:00')) if isinstance(start_val, str) else start_val
    end_dt = datetime.fromisoformat(end_val.replace('Z', '+00:00')) if isinstance(end_val, str) else end_val
    used = held = 0
    for row in rows:
        ref = row.window_ref
        if ref.get('window_type') != wtype or ref.get('timezone') != tz or not ref.get('start'):
            continue
        if datetime.fromisoformat(ref['start'].replace('Z', '+00:00')) != start_dt:
            continue
        if end_dt is not None and ref.get('end'):
            if datetime.fromisoformat(ref['end'].replace('Z', '+00:00')) != end_dt:
                continue
        used += row.used
        held += row.held
    return used, held


async def daily_balance(db, owner_id, window):
    """One daily Token bucket across revisions; legacy daily-tokens debt remains."""
    return await pool_balance(db, owner_id, 'daily-tokens', window)


def _policy_summary(policy: EntitlementPolicy | None, default_limit: int):
    if policy is None:
        return dict(daily_tokens=default_limit, models=[], skills=[], skill_limits={})
    daily_rule = next((r for r in policy.rules if r.rule_id == 'daily-tokens'), None)
    daily_tokens = daily_rule.limit_units if daily_rule else default_limit
    caps = [c.capability_id for c in policy.permission_snapshot.capabilities]
    models = [c for c in caps if c.startswith('model:')]
    skills = [c for c in caps if c.startswith('skill:')]
    skill_limits = {
        r.capability_id: {'period': getattr(r, 'natural_period', 'day'), 'limit': r.limit_units}
        for r in policy.rules
        if r.rule_id.startswith('skill-limit:') and r.capability_id
    }
    return dict(daily_tokens=daily_tokens, models=models, skills=skills, skill_limits=skill_limits)


async def _rollout_stats(db, plan_id: str, latest_revision: str | None) -> dict:
    if not latest_revision:
        return {'latest_users': 0, 'outdated_users': 0, 'blocked_users': 0}
    owners = (await db.scalars(select(OwnerEntitlementRow).where(
        OwnerEntitlementRow.plan_id == plan_id,
        OwnerEntitlementRow.enabled == True,
    ))).all()
    now = now_utc()
    active_owners = [o for o in owners if o.expires_at is None or o.expires_at > now]
    latest_users = sum(1 for o in active_owners if o.policy_revision == latest_revision)
    outdated = [o.owner_id for o in active_owners if o.policy_revision != latest_revision]
    blocked_users = 0
    if outdated:
        blocked_ids = (await db.scalars(
            select(SubmissionRow.owner_id)
            .join(GrantRootRow, GrantRootRow.submission_id == SubmissionRow.submission_id)
            .where(SubmissionRow.owner_id.in_(outdated), GrantRootRow.status != 'closed')
            .distinct()
        )).all()
        blocked_users = len(blocked_ids)
    return {'latest_users': latest_users, 'outdated_users': len(outdated), 'blocked_users': blocked_users}


async def plans_view(db):
    items = []
    for plan_id, (name, default_limit) in PLANS.items():
        release = await db.get(PlanReleaseRow, plan_id)
        row = await db.get(EntitlementPolicyRow, release.policy_revision) if release else None
        policy = EntitlementPolicy.model_validate(row.payload) if row else None
        summary = _policy_summary(policy, default_limit)
        stats = await _rollout_stats(db, plan_id, release.policy_revision if release else None)
        items.append(dict(
            plan_id=plan_id,
            name=name,
            daily_tokens=summary['daily_tokens'],
            price=0,
            deep_research='skill:deep-research' in summary['skills'],
            models=summary['models'],
            skills=summary['skills'],
            skill_limits=summary['skill_limits'],
            policy_revision=release.policy_revision if release else None,
            published=bool(row and row.approved and not row.test_only),
            model_risk_ready=bool(policy and policy.model_risk_profile and (not policy.dynamic_model_budget or policy.model_budget_profiles)),
            capabilities=[c.capability_id for c in policy.permission_snapshot.capabilities] if policy else [],
            published_at=release.published_at.isoformat() if release else None,
            auto_rollout=bool(getattr(release, 'auto_rollout', True)) if release else True,
            rollout_stats=stats,
        ))
    return {'items': items}


def _default_budget_for_model() -> dict:
    return {
        'schema_version': 1,
        'input_basis': 'risk_assessed_utf8_v1',
        'input_overhead_tokens': 1024,
        'input_bytes_per_token': 2,
        'context_window_tokens': 4096,
        'max_output_tokens': 4096,
        'output_limit_semantics': 'completion_including_reasoning',
    }


async def editor_state(db, export: dict) -> dict:
    current_plans = (await plans_view(db))['items']
    inherited_budgets: dict[str, dict] = {}
    risk_profile: str | None = None
    for item in current_plans:
        rev = item.get('policy_revision')
        if rev:
            row = await db.get(EntitlementPolicyRow, rev)
            if row:
                policy = EntitlementPolicy.model_validate(row.payload)
                if policy.model_risk_profile and not risk_profile:
                    risk_profile = policy.model_risk_profile
                for k, v in policy.model_budget_profiles.items():
                    inherited_budgets.setdefault(k, v.model_dump(mode='json'))

    export_models = export.get('models') or []
    export_skills = export.get('skills') or []
    export_tools = export.get('tools') or []
    export_model_ids = {m['capability_id'] for m in export_models}
    export_skill_ids = {s['capability_id'] for s in export_skills}

    published_model_ids = {m for item in current_plans for m in item.get('models', [])}
    published_skill_ids = {s for item in current_plans for s in item.get('skills', [])}

    model_budgets = {}
    for mid in sorted(export_model_ids):
        model_budgets[mid] = inherited_budgets.get(mid, _default_budget_for_model())

    drift = {
        'added_models': sorted(export_model_ids - published_model_ids),
        'removed_models': sorted(published_model_ids - export_model_ids),
        'added_skills': sorted(export_skill_ids - published_skill_ids),
        'removed_skills': sorted(published_skill_ids - export_skill_ids),
    }
    return {
        'plans': current_plans,
        'export_models': export_models,
        'export_skills': export_skills,
        'export_tools': export_tools,
        'model_budgets': model_budgets,
        'risk_profile': risk_profile or 'openlux-local-dev-completion-bounded-v1',
        'drift': drift,
    }


def _build_visual_bundle(body, export: dict, inherited_budgets: dict[str, dict], inherited_risk: str | None) -> tuple[dict, str]:
    export_model_ids = {m['capability_id'] for m in (export.get('models') or [])}
    selected_models = set()
    for plan_id in PLANS:
        for m in body.plans[plan_id].models:
            selected_models.add(m if m.startswith('model:') else f'model:{m}')
    budgets: dict[str, dict] = {}
    for mid in sorted(selected_models & export_model_ids):
        if mid in body.model_budgets:
            budgets[mid] = body.model_budgets[mid].model_dump(mode='json')
        elif mid in inherited_budgets:
            budgets[mid] = inherited_budgets[mid]
        else:
            budgets[mid] = _default_budget_for_model()

    risk_profile = body.risk_profile or inherited_risk or 'openlux-local-dev-completion-bounded-v1'
    release = (body.release or '').strip() or f'visual-{now_utc().strftime("%Y%m%d%H%M%S")}'

    skill_plans: dict[str, list[str]] = {}
    for s in (export.get('skills') or []):
        sid = s['capability_id']
        skill_plans[sid] = [
            plan_id for plan_id in PLANS
            if sid in body.plans[plan_id].skills or s['name'] in body.plans[plan_id].skills
        ]

    daily_limits = {plan_id: body.plans[plan_id].daily_tokens for plan_id in PLANS}
    model_plans = {plan_id: body.plans[plan_id].models for plan_id in PLANS}
    skill_limits = {
        plan_id: {
            k: {'period': v.period, 'limit': v.limit}
            for k, v in body.plans[plan_id].skill_limits.items()
        }
        for plan_id in PLANS
    }
    try:
        bundle = build(
            export,
            release=release,
            model_budgets=budgets,
            risk_profile=risk_profile,
            skill_plans=skill_plans,
            daily_limits=daily_limits,
            model_plans=model_plans,
            skill_limits=skill_limits,
        )
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError(str(exc)) from exc
    return bundle, release


async def preview_visual_publish(db, body, export: dict) -> dict:
    state = await editor_state(db, export)
    try:
        bundle, release = _build_visual_bundle(body, export, state['model_budgets'], state['risk_profile'])
    except ValueError as exc:
        require(False, f'VISUAL_POLICY_INVALID: {exc}', 422)
    current_by_plan = {item['plan_id']: item for item in state['plans']}
    diffs = []
    for p_dict in bundle['policies']:
        policy = EntitlementPolicy.model_validate(p_dict)
        summary = _policy_summary(policy, PLANS[policy.plan_id][1])
        old = current_by_plan.get(policy.plan_id) or {}
        old_models = set(old.get('models') or [])
        new_models = set(summary['models'])
        old_skills = set(old.get('skills') or [])
        new_skills = set(summary['skills'])
        diffs.append({
            'plan_id': policy.plan_id,
            'old_revision': old.get('policy_revision'),
            'new_revision': policy.policy_revision,
            'daily_tokens_before': old.get('daily_tokens'),
            'daily_tokens_after': summary['daily_tokens'],
            'added_models': sorted(new_models - old_models),
            'removed_models': sorted(old_models - new_models),
            'added_skills': sorted(new_skills - old_skills),
            'removed_skills': sorted(old_skills - new_skills),
            'skill_limits_before': old.get('skill_limits') or {},
            'skill_limits_after': summary['skill_limits'],
        })
    return {'release': release, 'diffs': diffs}


async def publish_visual(db, body, principal: str, export: dict) -> dict:
    await admin_lock(db)
    request = body.model_dump(mode='json')
    old = await replay(db, body.operation_id, principal, request)
    if old is not None:
        return old
    state = await editor_state(db, export)
    try:
        bundle, release_tag = _build_visual_bundle(body, export, state['model_budgets'], state['risk_profile'])
    except ValueError as exc:
        require(False, f'VISUAL_POLICY_INVALID: {exc}', 422)
    revisions = {}
    for p_dict in bundle['policies']:
        policy = EntitlementPolicy.model_validate(p_dict)
        require(await db.get(EntitlementPolicyRow, policy.policy_revision) is None, 'POLICY_REVISION_IMMUTABLE')
        db.add(EntitlementPolicyRow(
            policy_revision=policy.policy_revision,
            approved=True,
            test_only=False,
            payload=policy.model_dump(mode='json'),
        ))
        await db.flush()
        rel = await db.get(PlanReleaseRow, policy.plan_id)
        if rel:
            rel.policy_revision = policy.policy_revision
            rel.published_at = now_utc()
            rel.auto_rollout = body.auto_rollout
            rel.published_by = principal
            rel.release_note = body.release_note or body.reason
        else:
            db.add(PlanReleaseRow(
                plan_id=policy.plan_id,
                policy_revision=policy.policy_revision,
                published_at=now_utc(),
                auto_rollout=body.auto_rollout,
                published_by=principal,
                release_note=body.release_note or body.reason,
            ))
        revisions[policy.plan_id] = policy.policy_revision
    result = {'release': release_tag, 'revisions': revisions, 'auto_rollout': body.auto_rollout}
    db.add(EntitlementAuditRow(
        audit_id=uid(),
        operation_id=body.operation_id,
        principal=principal,
        reason=body.reason,
        payload={'action': 'publish_visual', 'approval_ref': body.approval_ref,
                 'risk_approval_ref': body.risk_approval_ref, 'request': request, 'result': result},
        created_at=now_utc(),
    ))
    return result


async def publish(db, body, principal, runtime):
    await admin_lock(db)
    request = body.model_dump(mode='json')
    old = await replay(db, body.operation_id, principal, request)
    if old is not None:
        return old
    require(body.approval_ref, 'POLICY_APPROVAL_REQUIRED', 422)
    supplied = {p.plan_id:p for p in body.policies}
    require(set(supplied)==set(PLANS), 'FORMAL_PLANS_REQUIRED', 422)
    first=supplied['basic']
    require(first.policy_revision.startswith('basic-v1-'), 'POLICY_REVISION_INVALID', 422)
    skill_ids_in_export = [
        e['identity']['capability_id']
        for e in (body.capabilities.get('capabilities') or [])
        if isinstance(e, dict) and isinstance(e.get('identity'), dict) and e['identity'].get('kind') == 'skill'
    ]
    supplied_skill_plans = {
        skill_id: [
            plan_id
            for plan_id in PLANS
            if any(c.capability_id == skill_id for c in supplied[plan_id].permission_snapshot.capabilities)
        ]
        for skill_id in skill_ids_in_export
    }
    try:
        expected=build(body.capabilities, release=first.policy_revision[len('basic-v1-'):],
                       model_budgets={k:v.model_dump(mode='json') for k,v in first.model_budget_profiles.items()},
                       risk_profile=first.model_risk_profile,
                       skill_plans=supplied_skill_plans)
    except (ValueError, KeyError, TypeError):
        require(False, 'CAPABILITY_EXPORT_INVALID',422)
    expected={p['plan_id']:p for p in expected['policies']}
    require(all(p.model_dump(mode='json')==expected[k] for k,p in supplied.items()), 'FORMAL_POLICY_CONFLICT', 422)
    require(not first.model_risk_profile or body.risk_approval_ref, 'MODEL_RISK_APPROVAL_REQUIRED', 422)
    # Online public config proves model/skill names currently exposed; tool build
    # identities are approved from the controlled offline export, never fabricated.
    model_ids={'model:'+m['value'] for m in runtime['models'] if m['enabled']}
    skill_ids={'skill:'+s['name'] for s in runtime['skills']}
    real_ids={e['identity']['capability_id'] for e in body.capabilities['capabilities']}
    require(model_ids == {i for i in real_ids if i.startswith('model:')} and
            skill_ids == {i for i in real_ids if i.startswith('skill:')}, 'RUNTIME_CATALOG_CHANGED', 409)
    for plan_id, policy in supplied.items():
        require(await db.get(EntitlementPolicyRow,policy.policy_revision) is None, 'POLICY_REVISION_IMMUTABLE')
        db.add(EntitlementPolicyRow(policy_revision=policy.policy_revision, approved=True, test_only=False,
                                   payload=policy.model_dump(mode='json')))
        await db.flush()
        release=await db.get(PlanReleaseRow,plan_id)
        if release:
            release.policy_revision=policy.policy_revision; release.published_at=now_utc()
        else:
            db.add(PlanReleaseRow(plan_id=plan_id,policy_revision=policy.policy_revision,published_at=now_utc()))
    result={'revisions':{k:p.policy_revision for k,p in supplied.items()}}
    db.add(EntitlementAuditRow(audit_id=uid(),operation_id=body.operation_id,principal=principal,
        reason=body.reason,payload={'action':'publish','request':request,'result':result},created_at=now_utc()))
    return result


async def change_one(db, body, user_id, principal):
    require(bool(user_id) and len(user_id)<=250, 'USER_ID_INVALID',422)
    exists=await db.scalar(text('SELECT id FROM "user" WHERE id = :id'),{'id':user_id})
    require(exists is not None, 'USER_NOT_FOUND',404)
    owner_id='user:'+user_id
    owner=await db.scalar(select(OwnerEntitlementRow).where(OwnerEntitlementRow.owner_id==owner_id)
                          .with_for_update().execution_options(populate_existing=True))
    before={'plan_id':owner.plan_id if owner else None,'policy_revision':owner.policy_revision if owner else None,
            'enabled':owner.enabled if owner else None,
            'expires_at':owner.expires_at.isoformat() if owner and owner.expires_at else None,
            'source':owner.source if owner else None}
    if body.initialize_only:
        require(owner is None and body.action=='assign' and body.plan_id=='basic', 'EXISTING_ASSIGNMENT_PRESERVED')
    if body.action=='assign':
        require(body.plan_id and body.policy_revision, 'PLAN_REVISION_REQUIRED',422)
        release=await db.get(PlanReleaseRow,body.plan_id)
        require(release is not None and release.policy_revision==body.policy_revision, 'PLAN_RELEASE_CHANGED')
        from .assignment import assign_policy
        expires_at = add_calendar_months(now_utc(), body.duration_months) if body.duration_months else None
        owner, after = await assign_policy(db, owner, owner_id, body.plan_id, body.policy_revision,
                                          preview=body.preview, expires_at=expires_at, source='admin')
        after={**after, 'expires_at':expires_at.isoformat() if expires_at else None, 'source':'admin'}
    else:
        require(owner is not None, 'ENTITLEMENT_UNASSIGNED',403)
        require(body.action!='restore' or owner.plan_id in PLANS, 'FORMAL_PLAN_REQUIRED',403)
        if body.action == 'restore':
            row = await db.get(EntitlementPolicyRow, owner.policy_revision)
            require(row and row.approved and not row.test_only, 'POLICY_NOT_APPROVED',403)
        after={**before,'enabled':body.action=='restore','source':'admin'}
        if not body.preview:
            owner.enabled=after['enabled']
            owner.source='admin'
    return {'user_id':user_id,'status':'preview' if body.preview else 'success','before':before,'after':after}


async def assign(db, body, principal):
    from .service import EntitlementError
    await admin_lock(db)
    request=body.model_dump(mode='json')
    old=await replay(db,body.operation_id,principal,request)
    if old is not None:return old
    require(len(body.user_ids)==len(set(body.user_ids)), 'DUPLICATE_USER_IDS',422)
    results=[]
    # Stable lock order for overlapping batches. Per-user savepoints allow honest partial success.
    for user_id in sorted(body.user_ids):
        try:
            async with db.begin_nested():
                result=await change_one(db,body,user_id,principal)
                await db.flush()
            results.append(result)
        except EntitlementError as exc:
            results.append({'user_id':user_id,'status':'failed','reason':exc.reason})
    result={'items':results,'preview':body.preview}
    if not body.preview:
        db.add(EntitlementAuditRow(audit_id=uid(),operation_id=body.operation_id,principal=principal,
            reason=body.reason,payload={'action':body.action,'approval_ref':body.approval_ref,'request':request,'result':result},created_at=now_utc()))
    return result


async def migration_preview(db, before, limit):
    require(before.tzinfo is not None,'TIMEZONE_REQUIRED',422)
    rows=(await db.execute(text('''SELECT u.id, u.email, u."createdAt" FROM "user" u
        LEFT JOIN agent_owner_entitlements e ON e.owner_id = 'user:' || u.id
        WHERE e.owner_id IS NULL AND u."createdAt" < :before ORDER BY u."createdAt",u.id LIMIT :limit'''),
        {'before':before,'limit':limit})).mappings().all()
    return {'items':[dict(r) for r in rows], 'before':before.isoformat(), 'initialize_only':True}
