import unittest
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch
from pydantic import ValidationError
from app.schemas.paper_annotation import AnnotationAnchor, AnnotationCreateRequest, AnnotationUpdateRequest
from app.models.paper_annotation import PaperAnnotationRow


def anchor():
    return {"version": 1, "prefix": "", "suffix": "", "pageWidth": 612, "pageHeight": 792, "rotation": 0, "rects": [{"x": .1, "y": .2, "width": .5, "height": .05}]}


class PaperAnnotationSchemaTests(unittest.TestCase):
    def test_model_has_scope_indexes_and_database_constraints(self):
        table = PaperAnnotationRow.__table__
        indexes = {index.name for index in table.indexes}
        constraints = {constraint.name for constraint in table.constraints}
        self.assertIn("idx_paper_annotations_user_paper_page_created", indexes)
        self.assertIn("idx_paper_annotations_user_paper_updated", indexes)
        self.assertIn("ck_paper_annotations_kind", constraints)
        self.assertIn("ck_paper_annotations_color", constraints)

    def test_create_accepts_valid_payload_and_rejects_identity_and_unknown_fields(self):
        payload = dict(page_number=1, kind="note", selected_text=" selected ", note_content=None, color="yellow", document_fingerprint="fp", anchor=anchor())
        model = AnnotationCreateRequest.model_validate(payload)
        self.assertEqual(model.selected_text, "selected")
        with self.assertRaises(ValidationError):
            AnnotationCreateRequest.model_validate({**payload, "user_id": "attacker"})

    def test_anchor_rejects_rectangles_outside_page_and_invalid_rotation(self):
        with self.assertRaises(ValidationError):
            AnnotationAnchor.model_validate({**anchor(), "rects": [{"x": .9, "y": .2, "width": .2, "height": .05}]})
        with self.assertRaises(ValidationError):
            AnnotationAnchor.model_validate({**anchor(), "rotation": 45})

    def test_update_requires_mutable_fields_and_expected_version(self):
        with self.assertRaises(ValidationError):
            AnnotationUpdateRequest.model_validate({"expected_version": 1})
        with self.assertRaises(ValidationError):
            AnnotationUpdateRequest.model_validate({"expected_version": 1, "anchor": anchor()})
        with self.assertRaises(ValidationError):
            AnnotationUpdateRequest.model_validate({"expected_version": 1, "color": None})
        self.assertIsNone(AnnotationUpdateRequest.model_validate({"expected_version": 1, "note_content": None}).note_content)
        self.assertIsNone(AnnotationUpdateRequest.model_validate({"expected_version": 1, "note_content": "memo"}).color)


class PaperAnnotationQueryServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_list_filters_before_count_and_pagination_and_scopes_owner(self):
        from datetime import UTC, datetime
        from types import SimpleNamespace
        from unittest.mock import patch
        from app.services.library.paper_annotations import PaperAnnotationService

        class Session:
            async def scalar(self, statement):
                self.count_statement = statement
                return 1
            async def scalars(self, statement):
                self.list_statement = statement
                return [SimpleNamespace(
                    id=1, user_id='u1', paper_id='p1', page_number=2,
                    kind='note', selected_text='needle', note_content='memo', color='yellow',
                    anchor=anchor(), document_fingerprint=None, version=1,
                    created_at=datetime.now(UTC), updated_at=datetime.now(UTC),
                )]

        session = Session()
        from contextlib import asynccontextmanager
        @asynccontextmanager
        async def scope():
            yield session
        with patch('app.services.library.paper_annotations.session_scope', scope):
            result = await PaperAnnotationService().list('u1', 'p1', page=1, page_size=20, query='needle', kind='all')
        params = session.list_statement.compile().params.values()
        self.assertIn('u1', params)
        self.assertIn('p1', params)
        self.assertEqual(result.total, 1)
        self.assertEqual(result.items[0].selected_text, 'needle')

    async def test_overlay_query_is_independent_and_returns_all_page_kinds(self):
        from datetime import UTC, datetime
        from types import SimpleNamespace
        from unittest.mock import patch
        from app.services.library.paper_annotations import PaperAnnotationService

        class Session:
            async def scalars(self, statement):
                self.statement = statement
                return [SimpleNamespace(
                    id=1, user_id='u1', paper_id='p1', page_number=4,
                    kind='highlight', selected_text='text', note_content=None, color='yellow',
                    anchor=anchor(), document_fingerprint=None, version=1,
                    created_at=datetime.now(UTC), updated_at=datetime.now(UTC),
                )]
        session = Session()
        from contextlib import asynccontextmanager
        @asynccontextmanager
        async def scope():
            yield session
        with patch('app.services.library.paper_annotations.session_scope', scope):
            result = await PaperAnnotationService().overlay('u1', 'p1', 4)
        params = session.statement.compile().params.values()
        self.assertEqual(result.page_number, 4)
        self.assertIn('u1', params)
        self.assertIn('p1', params)
        self.assertIn(4, params)

    async def test_stale_update_is_scoped_and_returns_integer_conflict(self):
        from contextlib import asynccontextmanager
        from unittest.mock import patch
        from app.core.errors import BusinessError
        from app.services.library.paper_annotations import PaperAnnotationService

        class Session:
            def __init__(self):
                self.statements = []
            async def scalar(self, statement):
                self.statements.append(statement)
                return None if len(self.statements) == 1 else 2

        session = Session()
        @asynccontextmanager
        async def scope():
            yield session
        with patch('app.services.library.paper_annotations.session_scope', scope):
            with self.assertRaises(BusinessError) as caught:
                await PaperAnnotationService().update('u1', 'p1', 17, AnnotationUpdateRequest(expected_version=1, color='blue'))
        self.assertEqual((caught.exception.status, caught.exception.code), (409, 20008))
        params = session.statements[0].compile().params.values()
        for expected in ('u1', 'p1', 17, 1):
            self.assertIn(expected, params)


class PaperAnnotationApiTests(unittest.TestCase):
    def setUp(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from app.api.paper_annotations import router
        from app.core.errors import BusinessError
        from app.core.responses import fail
        self.app = FastAPI()
        self.app.include_router(router)
        self.app.add_exception_handler(BusinessError, lambda _request, error: fail(error.code, error.message, error.status))
        self.client = TestClient(self.app)

    def test_annotation_routes_require_authenticated_bff_user(self):
        with patch.dict(os.environ, {'BACKEND_BFF_SECRET': 'secret'}):
            for headers in ({}, {'x-shenzhi-bff-secret': 'secret'}, {'x-shenzhi-bff-secret': 'secret', 'x-shenzhi-anonymous-id': '11111111-1111-4111-8111-111111111111'}):
                response = self.client.get('/api/v1/papers/p1/annotations', headers=headers)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json()['code'], 10001)

    def test_annotation_list_and_overlay_validate_pagination_and_page(self):
        headers = {'x-shenzhi-user-id': 'u1', 'x-shenzhi-bff-secret': 'secret'}
        with patch.dict(os.environ, {'BACKEND_BFF_SECRET': 'secret'}):
            with patch('app.api.paper_annotations.annotation_service.list', return_value=None):
                bad_page = self.client.get('/api/v1/papers/p1/annotations?page=0', headers=headers)
                self.assertEqual(bad_page.status_code, 422)
            with patch('app.api.paper_annotations.annotation_service.overlay', return_value=None):
                bad_overlay = self.client.get('/api/v1/papers/p1/annotations/overlay?page_number=0', headers=headers)
                self.assertEqual(bad_overlay.status_code, 422)

    def test_create_rejects_spoofed_identity_and_malformed_anchor_before_storage(self):
        headers = {'x-shenzhi-user-id': 'u1', 'x-shenzhi-bff-secret': 'secret'}
        payload = dict(page_number=1, kind='note', selected_text='selected', note_content='', color='yellow', document_fingerprint=None, anchor=anchor())
        with patch.dict(os.environ, {'BACKEND_BFF_SECRET': 'secret'}):
            with patch('app.api.paper_annotations.annotation_service.create') as create:
                for invalid in ({**payload, 'user_id': 'attacker'}, {**payload, 'anchor': {**anchor(), 'rotation': 45}}):
                    response = self.client.post('/api/v1/papers/p1/annotations', headers=headers, json=invalid)
                    self.assertEqual(response.status_code, 422)
                create.assert_not_called()

    def test_create_success_uses_authenticated_owner_and_response_envelope(self):
        from datetime import UTC, datetime
        from types import SimpleNamespace
        from app.schemas.paper_annotation import AnnotationItem
        headers = {'x-shenzhi-user-id': 'u1', 'x-shenzhi-bff-secret': 'secret'}
        payload = dict(page_number=1, kind='highlight', selected_text='selected', note_content=None, color='yellow', document_fingerprint='fp', anchor=anchor())
        now = datetime.now(UTC)
        item = AnnotationItem.model_validate(SimpleNamespace(id=5, paper_id='p1', version=1, created_at=now, updated_at=now, **payload))
        with patch.dict(os.environ, {'BACKEND_BFF_SECRET': 'secret'}):
            with patch('app.api.paper_annotations.annotation_service.create', return_value=item) as create:
                response = self.client.post('/api/v1/papers/p1/annotations', headers=headers, json=payload)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['code'], 0)
        self.assertEqual(response.json()['data']['id'], 5)
        self.assertEqual(create.call_args.args[:2], ('u1', 'p1'))

    def test_delete_success_returns_204_and_passes_expected_version(self):
        headers = {'x-shenzhi-user-id': 'u1', 'x-shenzhi-bff-secret': 'secret'}
        with patch.dict(os.environ, {'BACKEND_BFF_SECRET': 'secret'}):
            with patch('app.api.paper_annotations.annotation_service.delete') as remove:
                response = self.client.delete('/api/v1/papers/p1/annotations/5?expected_version=3', headers=headers)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b'')
        self.assertEqual(remove.call_args.args, ('u1', 'p1', 5, 3))


class PaperAnnotationMigrationSafetyTests(unittest.TestCase):
    def test_migration_test_requires_explicit_safe_loopback_database(self):
        from app.services.library.paper_annotation_migration_test import validate_migration_test_url
        with self.assertRaises(ValueError):
            validate_migration_test_url("postgresql://localhost/app")
        with self.assertRaises(ValueError):
            validate_migration_test_url("postgresql://db.example/app_migration_test")
        self.assertEqual(validate_migration_test_url("postgresql://127.0.0.1/app_migration_test"), "postgresql://127.0.0.1/app_migration_test")

    def test_isolated_migration_test_skips_without_explicit_target(self):
        root = Path(__file__).resolve().parents[1]
        env = os.environ.copy()
        env.pop("SHENZHI_PAPER_ANNOTATION_MIGRATION_TEST_URL", None)
        result = subprocess.run(
            [sys.executable, "-m", "unittest", "tests.test_paper_annotations_migration", "-v"],
            cwd=root, env=env, capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("skipped", result.stdout + result.stderr)
