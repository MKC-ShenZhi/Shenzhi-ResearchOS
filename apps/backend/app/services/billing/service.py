"""Durable payment confirmation followed by independently retryable fulfillment."""
from datetime import datetime, timedelta
from fractions import Fraction
from hashlib import sha256
import json
import os
from sqlalchemy import select, func, or_, text
from app.core.database import session_scope
from app.models.billing import BillingOrderRow, BillingPlanProfileRow, BillingPlanSkuRow
from app.models.agent_entitlements import OwnerEntitlementRow, EntitlementAuditRow, PlanReleaseRow, EntitlementPolicyRow
from app.services.agent_entitlements.admin import admin_lock, _policy_summary, replay
from app.services.agent_entitlements.assignment import assign_policy
from app.services.agent_entitlements.plans import PLANS
from app.services.agent_entitlements.policy import EntitlementPolicy
from app.services.agent_entitlements.service import require, uid, now_utc, EntitlementError
from app.integrations.payment.base import provider, mode, PaymentFact
from .catalog import CATALOG, DEFAULT_PROFILES, ensure_default_catalog
from app.services.agent_entitlements.dates import add_calendar_months
from app.services.agent_entitlements.lifecycle import reconcile_owner


async def lock_owner(db, user_id):
    return await db.scalar(select(OwnerEntitlementRow).where(
        OwnerEntitlementRow.owner_id == 'user:' + user_id).with_for_update().execution_options(populate_existing=True))


def owner_snapshot(owner):
    if owner is None:
        return None
    return dict(plan_id=owner.plan_id, policy_revision=owner.policy_revision,
                enabled=owner.enabled, source=owner.source,
                expires_at=owner.expires_at.isoformat() if owner.expires_at else None)


def check_purchase(owner, plan_id, at=None):
    at = at or now_utc()
    if not owner:
        return 'purchase'
    require(owner.enabled, 'ENTITLEMENT_DISABLED', 409)
    if owner.plan_id in ('pro', 'research'):
        require(owner.expires_at is not None, 'LEGACY_PERMANENT_ENTITLEMENT_REQUIRES_ADMIN')
        if owner.expires_at > at:
            if owner.plan_id == 'pro' and plan_id == 'research':
                return 'upgrade'
            require(owner.plan_id == plan_id, 'PLAN_CHANGE_NOT_SUPPORTED')
            return 'renew'
    return 'purchase'


def upgrade_quote(user_id, owner, revision, at, *, pro_monthly_amount=None, research_monthly_amount=None):
    """Value remaining natural months, anchored backwards from the retained expiry.

    Recalculation at the submitted timestamp validates every value: the client
    supplies no price, owner, policy or expiry. No stored quote/session is needed.
    """
    require(at.tzinfo is not None and at.utcoffset() is not None, 'QUOTE_INVALID')
    require(check_purchase(owner, 'research', at) == 'upgrade', 'UPGRADE_NOT_AVAILABLE')
    end = owner.expires_at
    remaining = Fraction(0)
    months = 1
    while end > at:
        start = add_calendar_months(owner.expires_at, -months)
        remaining += Fraction((end - max(start, at)) // timedelta(microseconds=1),
                              (end - start) // timedelta(microseconds=1))
        end = start
        months += 1
    pro_amt = pro_monthly_amount if pro_monthly_amount is not None else CATALOG['pro']['amount']
    res_amt = research_monthly_amount if research_monthly_amount is not None else CATALOG['research']['amount']
    value = (res_amt - pro_amt) * remaining
    # Round once, half-up to integer fen; a positive remaining term costs >= 1 fen.
    amount = max(1, (2 * value.numerator + value.denominator) // (2 * value.denominator))
    result = dict(action='upgrade', plan_id='research', policy_revision=revision,
                  owner_snapshot=owner_snapshot(owner), amount=amount, currency=CATALOG['research']['currency'],
                  quoted_at=at.isoformat(), quote_expires_at=min(at + timedelta(minutes=5), owner.expires_at).isoformat(),
                  subscription_expires_at=owner.expires_at.isoformat())
    result['quote_token'] = sha256(json.dumps({'user_id': user_id, **result}, sort_keys=True).encode()).hexdigest()
    return result


async def _standard_monthly_amounts(db) -> tuple[int, int]:
    rows = (await db.scalars(select(BillingPlanSkuRow).where(
        BillingPlanSkuRow.enabled == True,
        BillingPlanSkuRow.is_standard_monthly == True,
    ))).all()
    by_plan = {r.plan_id: r.amount_fen for r in rows}
    return (
        by_plan.get('pro', CATALOG['pro']['amount']),
        by_plan.get('research', CATALOG['research']['amount']),
    )


async def quote(user_id, plan_id):
    require(plan_id == 'research', 'UPGRADE_NOT_AVAILABLE')
    async with session_scope() as db:
        await admin_lock(db)
        await ensure_default_catalog(db)
        owner, pending = await reconcile_owner(db, 'user:' + user_id)
        require(pending is None, pending or 'ENTITLEMENT_CHANGED')
        release = await db.get(PlanReleaseRow, plan_id)
        require(release is not None, 'PLAN_NOT_PUBLISHED')
        await assign_policy(db, owner, 'user:' + user_id, plan_id, release.policy_revision, preview=True)
        pro_amt, res_amt = await _standard_monthly_amounts(db)
        return upgrade_quote(user_id, owner, release.policy_revision, now_utc(),
                             pro_monthly_amount=pro_amt, research_monthly_amount=res_amt)


def check_upgrade_snapshot(order, owner, at, *, payment=False):
    snapshot = order.snapshot
    require(snapshot.get('owner_snapshot') is not None and
            snapshot.get('subscription_expires_at') and snapshot.get('quote_expires_at') and
            snapshot.get('quote_token'), 'QUOTE_SNAPSHOT_INVALID')
    require(owner_snapshot(owner) == snapshot['owner_snapshot'], 'ENTITLEMENT_CHANGED')
    require(check_purchase(owner, order.plan_id, at) == 'upgrade', 'UPGRADE_NOT_AVAILABLE')
    require(snapshot['subscription_expires_at'] == owner.expires_at.isoformat(), 'QUOTE_SNAPSHOT_INVALID')
    if payment:
        require(at < datetime.fromisoformat(snapshot['quote_expires_at']), 'QUOTE_EXPIRED')
    return datetime.fromisoformat(snapshot['subscription_expires_at'])


async def plans():
    async with session_scope() as db:
        await ensure_default_catalog(db)
        profiles = {p.plan_id: p for p in (await db.scalars(select(BillingPlanProfileRow))).all()}
        sku_rows = (await db.scalars(
            select(BillingPlanSkuRow).where(BillingPlanSkuRow.enabled == True)
            .order_by(BillingPlanSkuRow.sort_order, BillingPlanSkuRow.duration_months)
        )).all()
        skus_by_plan: dict[str, list[dict]] = {}
        for s in sku_rows:
            skus_by_plan.setdefault(s.plan_id, []).append({
                'sku_id': s.sku_id,
                'plan_id': s.plan_id,
                'billing_cycle': s.billing_cycle,
                'duration_months': s.duration_months,
                'amount_fen': s.amount_fen,
                'original_amount_fen': s.original_amount_fen,
                'currency': s.currency,
                'badge_text': s.badge_text,
                'is_standard_monthly': s.is_standard_monthly,
            })

        items = []
        for plan_id, (default_name, default_tokens) in PLANS.items():
            release = await db.get(PlanReleaseRow, plan_id)
            policy_row = await db.get(EntitlementPolicyRow, release.policy_revision) if release else None
            policy = EntitlementPolicy.model_validate(policy_row.payload) if policy_row else None
            summary = _policy_summary(policy, default_tokens)
            profile = profiles.get(plan_id)
            fallback_profile = DEFAULT_PROFILES[plan_id]
            plan_skus = skus_by_plan.get(plan_id, [])
            std_sku = next((s for s in plan_skus if s['is_standard_monthly']), plan_skus[0] if plan_skus else None)
            base_plan = CATALOG[plan_id]
            items.append({
                'plan_id': plan_id,
                'name': profile.display_name_zh if profile else default_name,
                'display_name_zh': profile.display_name_zh if profile else fallback_profile['display_name_zh'],
                'display_name_en': profile.display_name_en if profile else fallback_profile['display_name_en'],
                'description_zh': profile.description_zh if profile else fallback_profile['description_zh'],
                'description_en': profile.description_en if profile else fallback_profile['description_en'],
                'benefits': profile.benefits_json if profile else fallback_profile['benefits_json'],
                'features': profile.features_json if profile else fallback_profile['features_json'],
                'daily_tokens': summary['daily_tokens'],
                'skills': summary['skills'],
                'skill_limits': summary['skill_limits'],
                'amount': 0 if plan_id == 'basic' else (std_sku['amount_fen'] if std_sku else base_plan['amount']),
                'currency': std_sku['currency'] if std_sku else base_plan['currency'],
                'duration_months': std_sku['duration_months'] if std_sku else base_plan['duration_months'],
                'skus': plan_skus,
                'policy_revision': release.policy_revision if release else None,
                'purchasable': bool(plan_id != 'basic' and plan_skus and policy_row and policy_row.approved and not policy_row.test_only),
                'test_price': base_plan['test_price'],
            })
    # Disabled installations may still display the catalog.
    try:
        payment_mode = mode()
    except EntitlementError:
        payment_mode = 'disabled'
    return {'items': items, 'payment_mode': payment_mode}


async def subscription(user_id):
    async with session_scope() as db:
        owner, pending = await reconcile_owner(db, 'user:' + user_id)
        if not owner:
            return {'plan_id': None, 'status': 'unassigned', 'expires_at': None, 'source': None}
        expired = owner.expires_at is not None and owner.expires_at <= now_utc()
        return dict(plan_id=owner.plan_id, policy_revision=owner.policy_revision, source=owner.source,
                    status='disabled' if not owner.enabled else 'expired' if expired else 'active',
                    expires_at=owner.expires_at.isoformat() if owner.expires_at else None,
                    transition_pending_reason=pending)


def view(order):
    fields = ('order_id', 'plan_id', 'policy_revision', 'amount', 'currency', 'channel', 'mode',
              'payment_status', 'fulfillment_status', 'fulfillment_error', 'transaction_id', 'payment')
    result = {name: getattr(order, name) for name in fields}
    result['action'] = order.snapshot.get('action', 'purchase')
    result['sku_id'] = getattr(order, 'sku_id', None) or order.snapshot.get('sku_id')
    result['duration_months'] = order.snapshot.get('duration_months')
    result['quote_expires_at'] = order.snapshot.get('quote_expires_at') if result['action'] == 'upgrade' else None
    for name in ('created_at', 'paid_at', 'fulfilled_at', 'subscription_expires_at'):
        value = getattr(order, name)
        result[name] = value.isoformat() if value else None
    if result['action'] == 'upgrade' and result['subscription_expires_at'] is None:
        result['subscription_expires_at'] = order.snapshot.get('subscription_expires_at')
    return result


async def owned(db, user_id, order_id):
    order = await db.get(BillingOrderRow, order_id)
    require(order is not None and order.user_id == user_id, 'ORDER_NOT_FOUND', 404)
    return order


async def get_order(user_id, order_id):
    async with session_scope() as db:
        return view(await owned(db, user_id, order_id))


async def list_orders(user_id):
    async with session_scope() as db:
        rows = (await db.scalars(select(BillingOrderRow).where(BillingOrderRow.user_id == user_id)
                                .order_by(BillingOrderRow.created_at.desc()).limit(20))).all()
        return {'items': [view(row) for row in rows]}


async def create_order(user_id, body):
    require(os.getenv('BILLING_CHECKOUT_ENABLED', 'true') == 'true', 'PAYMENT_CHECKOUT_PAUSED', 503)
    payment_mode = mode()
    adapter = provider(body.channel)
    plan = CATALOG[body.plan_id]
    require(plan['purchasable'], 'PLAN_NOT_PURCHASABLE')
    async with session_scope() as db:
        await admin_lock(db)
        await ensure_default_catalog(db)
        now = now_utc()
        if body.sku_id:
            sku = await db.get(BillingPlanSkuRow, body.sku_id)
            require(sku is not None and sku.enabled and sku.plan_id == body.plan_id, 'SKU_NOT_AVAILABLE')
        else:
            sku = await db.scalar(
                select(BillingPlanSkuRow).where(
                    BillingPlanSkuRow.plan_id == body.plan_id,
                    BillingPlanSkuRow.enabled == True,
                    BillingPlanSkuRow.is_standard_monthly == True,
                )
            )
            if sku is None:
                sku = await db.scalar(
                    select(BillingPlanSkuRow).where(
                        BillingPlanSkuRow.plan_id == body.plan_id,
                        BillingPlanSkuRow.enabled == True,
                    ).order_by(BillingPlanSkuRow.sort_order)
                )
        resolved_sku_id = sku.sku_id if sku else None
        resolved_amount = sku.amount_fen if sku else plan['amount']
        resolved_months = sku.duration_months if sku else plan['duration_months']
        resolved_currency = sku.currency if sku else plan['currency']

        unfinished = (await db.scalars(select(BillingOrderRow).where(
            BillingOrderRow.user_id == user_id,
            (BillingOrderRow.payment_status == 'pending') |
            ((BillingOrderRow.payment_status == 'paid') & (BillingOrderRow.fulfillment_status != 'completed'))
        ).order_by(BillingOrderRow.created_at).with_for_update())).all()
        # Retain expired upgrade orders and all payment facts. A delayed verified
        # payment can still be recorded; fulfillment must pass the owner snapshot.
        for previous in unfinished:
            if (previous.payment_status == 'pending' and previous.snapshot.get('action') == 'upgrade'
                    and previous.snapshot.get('quote_expires_at')
                    and datetime.fromisoformat(previous.snapshot['quote_expires_at']) <= now):
                previous.payment_status = 'closed'
        unfinished = [order for order in unfinished if order.payment_status != 'closed']
        require(all(order.plan_id == body.plan_id for order in unfinished), 'UNFINISHED_ORDER_PLAN_CONFLICT')
        require(not any(order.payment_status == 'paid' for order in unfinished), 'PAID_ORDER_REQUIRES_FULFILLMENT')
        owner, pending = await reconcile_owner(db, 'user:' + user_id)
        require(pending is None, pending or 'ENTITLEMENT_CHANGED')
        action = check_purchase(owner, body.plan_id)
        # An expired/changed upgrade must never silently become a full-price
        # purchase or renewal after the user confirmed a discounted quote.
        if body.expected_quote is not None:
            require(action == 'upgrade', 'UPGRADE_NOT_AVAILABLE')
        release = await db.get(PlanReleaseRow, body.plan_id)
        policy = await db.get(EntitlementPolicyRow, release.policy_revision) if release else None
        require(policy and policy.approved and not policy.test_only, 'PLAN_NOT_PUBLISHED')
        revision = owner.policy_revision if action == 'renew' else release.policy_revision
        await assign_policy(db, owner, 'user:' + user_id, body.plan_id, revision, preview=True)
        order = next((order for order in unfinished if order.payment_status == 'pending'), None)
        if order is not None and action != 'upgrade' and resolved_sku_id and getattr(order, 'sku_id', None) != resolved_sku_id and not order.payment:
            order.payment_status = 'closed'
            order = None
        if order is not None:
            require((order.snapshot.get('action') == 'upgrade') == (action == 'upgrade'), 'ENTITLEMENT_CHANGED')
            if action == 'upgrade':
                check_upgrade_snapshot(order, owner, now, payment=True)
                if body.expected_quote is not None:
                    require(body.expected_quote.quote_token == order.snapshot['quote_token'], 'QUOTE_CHANGED')
            if 'owner_snapshot' in order.snapshot:
                require(order.snapshot['owner_snapshot'] == owner_snapshot(owner), 'ENTITLEMENT_CHANGED')
        if order is None:
            snapshot = {
                **plan,
                'sku_id': resolved_sku_id,
                'amount': resolved_amount,
                'duration_months': resolved_months,
                'currency': resolved_currency,
                'action': action,
                'owner_snapshot': owner_snapshot(owner),
            }
            if action == 'upgrade':
                expected = body.expected_quote
                require(expected is not None, 'QUOTE_REQUIRED')
                require(expected.quoted_at.tzinfo is not None and expected.quoted_at <= now, 'QUOTE_INVALID')
                require(now < expected.quoted_at + timedelta(minutes=5), 'QUOTE_EXPIRED')
                pro_amt, res_amt = await _standard_monthly_amounts(db)
                quoted = upgrade_quote(user_id, owner, revision, expected.quoted_at,
                                       pro_monthly_amount=pro_amt, research_monthly_amount=res_amt)
                require(quoted['quote_token'] == expected.quote_token, 'QUOTE_CHANGED')
                snapshot.update(quoted)
            order = BillingOrderRow(order_id=uid(), user_id=user_id, plan_id=body.plan_id,
                sku_id=resolved_sku_id, policy_revision=revision, snapshot=snapshot,
                amount=snapshot['amount'], currency=resolved_currency,
                channel=body.channel, mode=payment_mode, merchant_id=adapter.merchant_id, app_id=adapter.app_id,
                payment_status='pending', fulfillment_status='pending', payment={}, created_at=now_utc())
            db.add(order)
            await db.flush()
        order_id = order.order_id
    # Provider failure leaves a visible order which can safely retry payment creation.
    return await prepare_payment(user_id, order_id)


async def prepare_payment(user_id, order_id):
    require(os.getenv('BILLING_CHECKOUT_ENABLED', 'true') == 'true', 'PAYMENT_CHECKOUT_PAUSED', 503)
    async with session_scope() as db:
        order = await owned(db, user_id, order_id)
        if order.payment_status != 'pending':
            return view(order)
        if order.snapshot.get('action') == 'upgrade':
            owner = await lock_owner(db, user_id)
            check_upgrade_snapshot(order, owner, now_utc(), payment=True)
        if 'owner_snapshot' in order.snapshot:
            owner = await lock_owner(db, user_id)
            require(owner_snapshot(owner) == order.snapshot['owner_snapshot'], 'ENTITLEMENT_CHANGED')
        if payment_entry_current(order):
            return view(order)
    # Serialize entry recovery for this order. The bounded channel call stays under
    # the row lock so concurrent retries cannot invalidate each other's QR codes.
    async with session_scope() as db:
        order = await db.scalar(select(BillingOrderRow).where(
            BillingOrderRow.order_id == order_id).with_for_update())
        require(order is not None and order.user_id == user_id, 'ORDER_NOT_FOUND', 404)
        if order.payment_status != 'pending' or payment_entry_current(order):
            return view(order)
        adapter = provider(order.channel, order.mode)
        require(adapter.app_id == order.app_id and ((order.channel == 'alipay' and order.mode == 'live') or
                adapter.merchant_id == order.merchant_id), 'PAYMENT_MERCHANT_CHANGED')
        started = now_utc()
        payment = await adapter.create_order(order)  # Always the persisted UUID, including an unknown prior result.
        if order.mode == 'live' and payment.get('code_url'):
            seconds = 600 if order.channel == 'alipay' else 7200
            payment = {**payment, 'expires_at': (started + timedelta(seconds=seconds)).isoformat()}
        order.payment = payment
        return view(order)


def payment_entry_current(order):
    if not order.payment:
        return False
    if order.mode != 'live' or not order.payment.get('code_url'):
        return True  # Preserve historical redirect entries and Mock behavior.
    expires = order.payment.get('expires_at')
    # Old QR entries have no generation timestamp: recover under the same UUID.
    return bool(expires and datetime.fromisoformat(expires) > now_utc())


async def confirm(channel, payment_mode, fact: PaymentFact):
    # Payment commit survives any later fulfillment error.
    require(fact.status in ('paid', 'pending', 'closed'), 'PAYMENT_STATE_INVALID', 400)
    async with session_scope() as db:
        order = await db.scalar(select(BillingOrderRow).where(BillingOrderRow.order_id == fact.order_id).with_for_update())
        require(order is not None, 'ORDER_NOT_FOUND', 404)
        require((order.channel, order.mode, order.amount, order.currency, order.app_id) ==
                (channel, payment_mode, fact.amount, fact.currency, fact.app_id), 'PAYMENT_FACT_MISMATCH', 400)
        if channel == 'alipay' and payment_mode == 'live':
            require(bool(fact.merchant_id), 'PAYMENT_FACT_MISMATCH', 400)
            order.merchant_id = fact.merchant_id  # Actual signed seller fact, never expected configuration.
        else:
            require(order.merchant_id == fact.merchant_id, 'PAYMENT_FACT_MISMATCH', 400)
        if fact.status == 'paid':
            require(bool(fact.transaction_id), 'TRANSACTION_ID_REQUIRED', 400)
            require(order.transaction_id in (None, fact.transaction_id), 'TRANSACTION_CONFLICT', 400)
            order.payment_status = 'paid'
            order.transaction_id = fact.transaction_id
            order.paid_at = order.paid_at or now_utc()
        elif fact.status == 'closed' and order.payment_status == 'pending':
            order.payment_status = 'closed'
    if fact.status == 'paid':
        await fulfill(fact.order_id)


async def fulfill(order_id):
    async with session_scope() as db:
        await admin_lock(db)  # Same initial-assignment/publication lock as Admin.
        order = await db.scalar(select(BillingOrderRow).where(BillingOrderRow.order_id == order_id).with_for_update())
        require(order is not None, 'ORDER_NOT_FOUND', 404)
        if order.payment_status != 'paid' or order.fulfillment_status == 'completed':
            return
        try:
            async with db.begin_nested():
                if order.mode == 'mock':
                    require(mode() == 'mock', 'MOCK_PAYMENT_DISABLED', 503)
                owner = await lock_owner(db, order.user_id)
                now = now_utc()
                if 'owner_snapshot' in order.snapshot:
                    require(owner_snapshot(owner) == order.snapshot['owner_snapshot'], 'ENTITLEMENT_CHANGED')
                if order.snapshot.get('action') == 'upgrade':
                    # Quote TTL gates checkout, never delayed callbacks/retries.
                    expires = check_upgrade_snapshot(order, owner, now)
                else:
                    require(check_purchase(owner, order.plan_id) != 'upgrade', 'ENTITLEMENT_CHANGED')
                    base = max(now, owner.expires_at) if owner and owner.expires_at else now
                    if 'duration_months' in order.snapshot:
                        expires = add_calendar_months(base, order.snapshot['duration_months'])
                    else:
                        # Historical paid orders retain their original fixed-day contract.
                        expires = base + timedelta(days=order.snapshot['duration_days'])
                owner, _ = await assign_policy(db, owner, 'user:' + order.user_id, order.plan_id,
                    order.policy_revision, expires_at=expires, source='billing')
                db.add(EntitlementAuditRow(audit_id=uid(), operation_id='billing:' + order.order_id,
                    principal='billing', reason='paid_order', created_at=now,
                    payload={'source': 'billing', 'order_id': order.order_id, 'owner_id': owner.owner_id,
                             'policy_revision': order.policy_revision, 'expires_at': expires.isoformat()}))
                order.fulfillment_status = 'completed'
                order.fulfillment_error = None
                order.fulfilled_at = now
                order.subscription_expires_at = expires
                await db.flush()
        except EntitlementError as exc:
            # Reload after savepoint rollback (SQLAlchemy expires changed attributes).
            order = await db.get(BillingOrderRow, order_id, populate_existing=True)
            order.fulfillment_error = exc.reason


async def refresh(user_id, order_id):
    async with session_scope() as db:
        order = await owned(db, user_id, order_id)
    if order.payment_status == 'pending':
        fact = await provider(order.channel, order.mode).query_order(order)
        if fact:
            require(fact.order_id == order.order_id, 'PAYMENT_ORDER_MISMATCH', 400)
            await confirm(order.channel, order.mode, fact)
    elif order.payment_status == 'paid':
        await fulfill(order_id)
    return await get_order(user_id, order_id)


async def mock_pay(user_id, order_id):
    require(mode() == 'mock', 'MOCK_PAYMENT_DISABLED', 404)
    async with session_scope() as db:
        order = await owned(db, user_id, order_id)
        require(order.mode == 'mock' and order.payment_status in ('pending', 'paid'), 'MOCK_ORDER_REQUIRED')
    adapter = provider(order.channel, order.mode)
    await confirm(order.channel, 'mock', adapter.success(order))
    return await get_order(user_id, order_id)


async def get_admin_catalog(db) -> dict:
    await ensure_default_catalog(db)
    profiles = (await db.scalars(select(BillingPlanProfileRow))).all()
    by_plan = {p.plan_id: p for p in profiles}
    ordered_profiles = []
    for pid in ('basic', 'pro', 'research'):
        p = by_plan[pid]
        ordered_profiles.append({
            'plan_id': p.plan_id,
            'display_name_zh': p.display_name_zh,
            'display_name_en': p.display_name_en,
            'description_zh': p.description_zh,
            'description_en': p.description_en,
            'benefits_json': p.benefits_json,
            'features_json': p.features_json,
            'updated_at': p.updated_at.isoformat(),
            'updated_by': p.updated_by,
        })
    skus = (await db.scalars(
        select(BillingPlanSkuRow).order_by(BillingPlanSkuRow.plan_id, BillingPlanSkuRow.sort_order, BillingPlanSkuRow.duration_months)
    )).all()
    return {
        'profiles': ordered_profiles,
        'skus': [{
            'sku_id': s.sku_id,
            'plan_id': s.plan_id,
            'billing_cycle': s.billing_cycle,
            'duration_months': s.duration_months,
            'amount_fen': s.amount_fen,
            'original_amount_fen': s.original_amount_fen,
            'currency': s.currency,
            'badge_text': s.badge_text,
            'enabled': s.enabled,
            'is_standard_monthly': s.is_standard_monthly,
            'sort_order': s.sort_order,
            'updated_at': s.updated_at.isoformat(),
        } for s in skus],
    }


async def update_admin_catalog(db, body, principal: str) -> dict:
    await admin_lock(db)
    request = body.model_dump(mode='json')
    old = await replay(db, body.operation_id, principal, request)
    if old is not None:
        return old

    profile_ids = {p.plan_id for p in body.profiles}
    require(profile_ids == {'basic', 'pro', 'research'}, 'CATALOG_PROFILES_INVALID', 422)
    sku_ids = [s.sku_id for s in body.skus]
    require(len(sku_ids) == len(set(sku_ids)), 'DUPLICATE_SKU_ID', 422)
    for pid in ('pro', 'research'):
        std = [s for s in body.skus if s.plan_id == pid and s.enabled and s.is_standard_monthly]
        require(len(std) == 1, f'STANDARD_MONTHLY_SKU_REQUIRED_{pid.upper()}', 422)
        require(std[0].duration_months == 1 and std[0].billing_cycle == 'monthly',
                f'STANDARD_MONTHLY_SKU_INVALID_{pid.upper()}', 422)
    for s in body.skus:
        if s.original_amount_fen is not None:
            require(s.original_amount_fen >= s.amount_fen, 'ORIGINAL_AMOUNT_INVALID', 422)

    now = now_utc()
    for p in body.profiles:
        row = await db.get(BillingPlanProfileRow, p.plan_id)
        if row is None:
            row = BillingPlanProfileRow(plan_id=p.plan_id, **p.model_dump(exclude={'plan_id'}), updated_at=now, updated_by=principal)
            db.add(row)
        else:
            row.display_name_zh = p.display_name_zh
            row.display_name_en = p.display_name_en
            row.description_zh = p.description_zh
            row.description_en = p.description_en
            row.benefits_json = p.benefits_json
            row.features_json = p.features_json
            row.updated_at = now
            row.updated_by = principal

    existing_skus = (await db.scalars(select(BillingPlanSkuRow))).all()
    incoming_ids = set(sku_ids)
    for existing in existing_skus:
        if existing.sku_id not in incoming_ids:
            await db.delete(existing)
    for s in body.skus:
        row = await db.get(BillingPlanSkuRow, s.sku_id)
        if row is None:
            db.add(BillingPlanSkuRow(**s.model_dump(), updated_at=now))
        else:
            row.plan_id = s.plan_id
            row.billing_cycle = s.billing_cycle
            row.duration_months = s.duration_months
            row.amount_fen = s.amount_fen
            row.original_amount_fen = s.original_amount_fen
            row.currency = s.currency
            row.badge_text = s.badge_text
            row.enabled = s.enabled
            row.is_standard_monthly = s.is_standard_monthly
            row.sort_order = s.sort_order
            row.updated_at = now

    await db.flush()
    result = await get_admin_catalog(db)
    db.add(EntitlementAuditRow(
        audit_id=uid(),
        operation_id=body.operation_id,
        principal=principal,
        reason=body.reason,
        payload={'action': 'update_billing_catalog', 'request': request, 'result': {'sku_count': len(sku_ids)}},
        created_at=now,
    ))
    return result


async def list_admin_orders(db, *, page: int = 1, page_size: int = 20, search: str = '',
                            payment_status: str | None = None, fulfillment_status: str | None = None) -> dict:
    stmt = select(BillingOrderRow)
    if payment_status:
        stmt = stmt.where(BillingOrderRow.payment_status == payment_status)
    if fulfillment_status:
        stmt = stmt.where(BillingOrderRow.fulfillment_status == fulfillment_status)
    matched_user_ids: list[str] = []
    if search:
        escaped = search.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        like = f'%{escaped}%'
        users = (await db.execute(
            text('SELECT id FROM "user" WHERE email ILIKE :q ESCAPE \'\\\' OR id ILIKE :q ESCAPE \'\\\' LIMIT 100'),
            {'q': like},
        )).scalars().all()
        matched_user_ids = list(users)
        if matched_user_ids:
            stmt = stmt.where(or_(
                BillingOrderRow.order_id.ilike(like, escape='\\'),
                BillingOrderRow.user_id.ilike(like, escape='\\'),
                BillingOrderRow.user_id.in_(matched_user_ids),
            ))
        else:
            stmt = stmt.where(or_(
                BillingOrderRow.order_id.ilike(like, escape='\\'),
                BillingOrderRow.user_id.ilike(like, escape='\\'),
            ))

    total = await db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = (await db.scalars(
        stmt.order_by(BillingOrderRow.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    )).all()
    uids = sorted({r.user_id for r in rows})
    emails = {}
    if uids:
        from sqlalchemy import bindparam
        urows = (await db.execute(
            text('SELECT id, email FROM "user" WHERE id IN :ids').bindparams(bindparam('ids', expanding=True)),
            {'ids': uids},
        )).mappings().all()
        emails = {u['id']: u['email'] for u in urows}
    return {
        'items': [{**view(r), 'user_id': r.user_id, 'user_email': emails.get(r.user_id)} for r in rows],
        'total': total,
        'page': page,
        'page_size': page_size,
    }
