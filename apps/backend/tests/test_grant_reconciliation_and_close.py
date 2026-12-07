"""Regression tests for auto-closing sealed failed-unknown grants and missing-usage reconciliation."""
from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from agent_contracts.canonical import digest
from agent_contracts.v2 import (
    Allocation,
    ModelIdentity,
    TaskCloseManifest,
    UsageDelta,
    WindowRef,
)

from app.schemas.admin_plans import ReconcileGrant
from app.services.agent_entitlements import plans, reconciliation
from app.services.agent_entitlements.service import EntitlementError, now_utc
from app.services.agent_entitlements.usage import UsageSettlement


def _sample_policy_payload():
    d = digest('reconcile-test')
    model = ModelIdentity(
        schema_version=1,
        kind='model',
        capability_id='model:openlux/deepseek-v4.1-flash',
        provider_id='openlux',
        registry_model_id='openlux/deepseek-v4.1-flash',
        upstream_model='deepseek-v4.1-flash',
        configuration_release_digest=d,
        dependency_digests=[],
    )
    raw_model = model.model_dump(mode='json')
    caps = {
        'implementation_build_digest': d,
        'skill_metadata': {},
        'capabilities': [{'identity': raw_model, 'version': digest(raw_model)}],
    }
    bundle = plans.build(caps, release='20261207')
    return bundle['policies'][2]  # research


def _make_state(*, outcome: str = 'failed', phase: str = 'completed', usage_status: str = 'unknown',
                overage: bool = False, settlement_status: str = 'reconciliation_required'):
    now = now_utc()
    started_at = now - timedelta(seconds=10)
    ended_at = now - timedelta(seconds=5)
    policy_payload = _sample_policy_payload()
    policy_rev = policy_payload['policy_revision']
    owner = SimpleNamespace(owner_id='user:u1', plan_id='research', policy_revision=policy_rev, enabled=True)
    root = SimpleNamespace(
        grant_id='grant-1',
        submission_id='sub-1',
        bound_task_id='task-1',
        reservation_id='res-1',
        status='active',
        overage=overage,
        settlement_status=settlement_status,
    )
    grant = SimpleNamespace(policy_revision=policy_rev)
    policy_row = SimpleNamespace(approved=True, test_only=False, payload=policy_payload)

    window_ref = WindowRef(
        schema_version=1,
        window_id='win-1',
        rule_revision=policy_rev,
        window_type='natural',
        accounting_basis='trusted_start',
        start=now - timedelta(hours=1),
        end=now + timedelta(hours=23),
        duration_seconds=None,
        timezone='Asia/Shanghai',
        anchor=None,
        ledger_ref=None,
    )
    alloc_obj = Allocation(
        schema_version=1,
        allocation_id='alloc-1',
        rule_id='daily-tokens',
        metric='tokens',
        unit='token',
        scope='owner_window',
        capability_id=None,
        purpose='all',
        reserved_units=0,
        window_ref=window_ref,
    )
    allocation = SimpleNamespace(
        allocation_id='alloc-1',
        grant_id='grant-1',
        window_id='win-1',
        allocation=alloc_obj.model_dump(mode='json'),
        task_held=0,
    )
    counter = SimpleNamespace(
        window_id='win-1',
        owner_id='user:u1',
        rule_id='daily-tokens',
        window_ref=window_ref.model_dump(mode='json'),
        used=0,
        held=1000,
        limit_units=3000000,
    )
    permit = SimpleNamespace(
        permit_id='permit-1',
        call_id='call-1',
        grant_id='grant-1',
        state='unknown',
        held={'alloc-1': 1000},
        adopted={},
        start={'committed_at': started_at.isoformat()},
        request={'run_id': 'run-1', 'execution_id': 'exec-1'},
        response={'permit': {'allocations': [{'allocation_id': 'alloc-1', 'held_units': 1000}]}},
    )
    d = digest('reconcile-test')
    model_identity = ModelIdentity(
        schema_version=1,
        kind='model',
        capability_id='model:openlux/deepseek-v4.1-flash',
        provider_id='openlux',
        registry_model_id='openlux/deepseek-v4.1-flash',
        upstream_model='deepseek-v4.1-flash',
        configuration_release_digest=d,
        dependency_digests=[],
    )
    delta = UsageDelta(
        schema_version=1,
        agent_audience='shenzhi-docker',
        task_id='task-1',
        run_id='run-1',
        execution_id='exec-1',
        call_id='call-1',
        logical_call_id='lcall-1',
        metering_profile_id='mp-1',
        metering_context='authorized',
        submission_id_source='backend',
        submission_id='sub-1',
        owner_id='user:u1',
        control_attestation_id='call-1',
        started_at=started_at,
        capability_id='model:openlux/deepseek-v4.1-flash',
        capability_version=digest(model_identity.model_dump(mode='json')),
        capability_identity_profile='capability_identity_v1',
        capability_identity=model_identity,
        invocation_mode='internal',
        purpose='main',
        parent_call_id=None,
        activation_id=None,
        grant_id='grant-1',
        grant_revision=1,
        reservation_id='res-1',
        permit_id='permit-1',
        measurement_id='meas-1',
        observation_revision=1,
        supersedes_measurement_id=None,
        logical_attempt=1,
        transport_attempt=1,
        provider_id='openlux',
        provider_request_id=None,
        phase=phase,
        outcome=outcome,
        prompt_tokens=None,
        completion_tokens=None,
        usage_status=usage_status,
        usage_source=None,
        missing_reason='no_usage' if usage_status == 'unknown' else None,
        attempted_units=1,
        successful_units=None if outcome != 'succeeded' else 1,
        ended_at=None if phase == 'started' else ended_at,
        observed_at=now,
        task_usage_sequence=1,
    )
    raw_delta = delta.model_dump(mode='json')
    inbox = SimpleNamespace(
        measurement_id='meas-1',
        call_id='call-1',
        task_id='task-1',
        revision=1,
        sequence=1,
        payload=raw_delta,
        content_digest=digest(raw_delta),
        verification_status='verified',
    )
    projection = SimpleNamespace(
        call_id='call-1',
        task_id='task-1',
        revision=1,
        payload=raw_delta,
        settlement_status='reconciliation_required',
    )
    manifest = TaskCloseManifest(
        schema_version=1,
        manifest_id='manifest-1',
        agent_audience='shenzhi-docker',
        owner_id='user:u1',
        submission_id='sub-1',
        task_id='task-1',
        grant_id='grant-1',
        run_ids=['run-1'],
        execution_ids=['exec-1'],
        permit_ids=['permit-1'],
        call_ids=['call-1'],
        call_count=1,
        all_executions_sealed=True,
        no_startable_permits=True,
        last_task_usage_sequence=1,
        outbox_ack_high_watermark=1,
        unknown_call_ids=['call-1'],
        missing_sequences=[],
        closed_at=now,
    )
    ledger_entry = SimpleNamespace(
        entry_id='led-1',
        owner_id='user:u1',
        grant_id='grant-1',
        allocation_id='alloc-1',
        held_delta=1000,
        used_delta=0,
        evidence={'started_at': started_at.isoformat()},
    )
    close_row = SimpleNamespace(
        manifest_id='manifest-1',
        grant_id='grant-1',
        payload=manifest.model_dump(mode='json'),
        status='reconciliation_required',
    )

    class _FakeDb:
        def __init__(self):
            self.added = []
            self._scalars_queue = []

        def queue_scalars(self, *batches):
            self._scalars_queue = [list(b) for b in batches]

        async def get(self, model_cls, key):
            name = getattr(model_cls, '__name__', '')
            if name == 'TaskCloseRow':
                return None if key == 'manifest-1' and not any(isinstance(x, tuple) for x in [key]) else None
            if name == 'EntitlementPolicyRow':
                return policy_row
            if name == 'UsageInboxRow':
                return inbox
            if name == 'WindowCounterRow':
                return counter
            return None

        async def scalars(self, _stmt):
            batch = self._scalars_queue.pop(0) if self._scalars_queue else []
            return SimpleNamespace(all=lambda: batch)

        def add(self, obj):
            self.added.append(obj)

    return SimpleNamespace(
        owner=owner,
        root=root,
        grant=grant,
        policy_row=policy_row,
        allocation=allocation,
        counter=counter,
        permit=permit,
        inbox=inbox,
        projection=projection,
        manifest=manifest,
        ledger_entry=ledger_entry,
        close_row=close_row,
        db=_FakeDb(),
    )


class GrantReconciliationAndCloseTests(unittest.IsolatedAsyncioTestCase):
    async def test_close_auto_closes_sealed_failed_unknown_without_releasing_hold(self):
        st = _make_state(outcome='failed', phase='completed', usage_status='unknown')
        # close() calls close_complete -> _close_sealed_facts, then close_sealed_failed_unknown -> _close_sealed_facts
        st.db.queue_scalars(
            [st.permit], [st.inbox], [st.projection],
            [st.permit], [st.inbox], [st.projection],
        )
        service = SimpleNamespace(
            audience='shenzhi-docker',
            lock_grant=AsyncMock(return_value=(st.owner, st.root, st.grant)),
        )
        status = await UsageSettlement(service).close(st.db, st.manifest)
        self.assertEqual(status, 'reconciliation_required')
        self.assertEqual(st.root.status, 'closed')
        self.assertEqual(st.root.settlement_status, 'reconciliation_required')
        self.assertEqual(st.counter.held, 1000)
        self.assertEqual(st.permit.held, {'alloc-1': 1000})

    async def test_close_keeps_active_when_unknown_call_succeeded(self):
        st = _make_state(outcome='succeeded', phase='completed', usage_status='unknown')
        st.db.queue_scalars(
            [st.permit], [st.inbox], [st.projection],
            [st.permit], [st.inbox], [st.projection],
        )
        service = SimpleNamespace(
            audience='shenzhi-docker',
            lock_grant=AsyncMock(return_value=(st.owner, st.root, st.grant)),
        )
        status = await UsageSettlement(service).close(st.db, st.manifest)
        self.assertEqual(status, 'reconciliation_required')
        self.assertEqual(st.root.status, 'active')

    async def test_reconcile_closes_non_overage_reconciliation_required_grant(self):
        st = _make_state(outcome='timed_out', phase='completed', usage_status='unknown', overage=False)
        st.db.queue_scalars(
            [st.close_row],  # TaskCloseRow
            [st.permit], [st.inbox], [st.projection],  # close_complete
            [st.permit], [st.inbox], [st.projection],  # close_sealed_failed_unknown
            [st.allocation],  # ReservationAllocationRow
            [st.permit],  # CallPermitRow
            [st.projection],  # UsageProjectionRow
            [st.inbox],  # UsageInboxRow neighbors
            [st.ledger_entry],  # UsageLedgerRow allocation
            [st.ledger_entry],  # UsageLedgerRow window
        )
        service = SimpleNamespace(audience='shenzhi-docker')
        body = ReconcileGrant(
            operation_id='op-rec-1',
            reason='close timed out missing usage',
            evidence_ref='INC-1',
            preview=False,
        )
        facts = {'task_status': 'completed', 'manifest': st.manifest.model_dump(mode='json')}
        result = await reconciliation.validate_and_close(st.db, service, st.owner, st.root, st.grant, body, facts)
        self.assertTrue(result['eligible'])
        self.assertEqual(st.root.status, 'closed')
        self.assertEqual(st.root.settlement_status, 'reconciliation_required')
        self.assertEqual(st.counter.held, 1000)

    async def test_reconcile_rejects_settled_non_overage_grant(self):
        st = _make_state(overage=False, settlement_status='settled')
        service = SimpleNamespace(audience='shenzhi-docker')
        body = ReconcileGrant(
            operation_id='op-rec-2',
            reason='should fail',
            evidence_ref='INC-2',
            preview=True,
        )
        with self.assertRaises(EntitlementError) as raised:
            await reconciliation.validate_and_close(
                st.db, service, st.owner, st.root, st.grant, body,
                {'task_status': 'completed', 'manifest': st.manifest.model_dump(mode='json')},
            )
        self.assertEqual(raised.exception.reason, 'ACTIVE_HISTORICAL_OVERAGE_REQUIRED')
