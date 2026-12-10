"""Collection and history routes keep the authenticated user boundary."""

import os
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.main import app
from app.schemas.collections import CollectionFolder, FolderListResponse
from app.schemas.library import LibraryListResponse, LibraryQuery
from app.schemas.history import ReadingHistoryItem, ReadingHistoryResponse
from app.schemas.knowledge import KnowledgeError, PaperDetail, Provenance
from app.services.knowledge.service import KnowledgeServiceError


class LibraryApiTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'BACKEND_BFF_SECRET': 'test-secret'})
        self.env.start()
        self.client = TestClient(app)
        self.user_headers = {'x-shenzhi-bff-secret': 'test-secret', 'x-shenzhi-user-id': 'user-a'}
        self.anonymous_headers = {
            'x-shenzhi-bff-secret': 'test-secret',
            'x-shenzhi-anonymous-id': '00000000-0000-4000-8000-000000000001',
        }

    def tearDown(self):
        self.env.stop()

    def test_collections_and_history_reject_anonymous_access(self):
        for method, path in (
            ('get', '/api/v1/collections/folders'),
            ('get', '/api/v1/library/items'),
            ('put', '/api/v1/papers/paper-a/collections'),
            ('delete', '/api/v1/collections/folders/1/papers/paper-a'),
            ('delete', '/api/v1/collections/folders/1'),
            ('post', '/api/v1/collections/folders'),
            ('post', '/api/v1/collections/folders/1/papers/paper-a/move'),
            ('get', '/api/v1/history'),
            ('post', '/api/v1/papers/paper-a/view'),
            ('post', '/api/v1/papers/view'),
            ('post', '/api/v1/papers/read-status'),
            ('post', '/api/v1/papers/read'),
        ):
            with self.subTest(path=path):
                self.assertEqual(getattr(self.client, method)(path, headers=self.anonymous_headers).status_code, 401)

    def test_authenticated_routes_use_trusted_user(self):
        folders = FolderListResponse(folders=[CollectionFolder(id=1, name='想读', is_default=True, paper_count=0)])
        collected = LibraryListResponse(items=[], total=0, page=2, page_size=10)
        history = ReadingHistoryResponse(items=[], total=0, page=1, page_size=20)
        with (
            patch('app.api.collections.service.folders', new=AsyncMock(return_value=folders)) as get_folders,
            patch('app.api.library.service.documents', new=AsyncMock(return_value=collected)) as get_collected,
            patch('app.api.history.service.list', new=AsyncMock(return_value=history)) as get_history,
            patch('app.api.history.service.record', new=AsyncMock(return_value=None)) as record,
            patch('app.api.history.service.mark_read', new=AsyncMock()) as mark_read,
        ):
            self.assertEqual(self.client.get('/api/v1/collections/folders', headers=self.user_headers).json()['data']['folders'][0]['name'], '想读')
            self.assertEqual(self.client.get('/api/v1/library/items?page=2&page_size=10', headers=self.user_headers).json()['data']['total'], 0)
            self.assertEqual(self.client.get('/api/v1/history', headers=self.user_headers).json()['data']['total'], 0)
            self.assertEqual(self.client.post('/api/v1/papers/paper-a/view', headers=self.user_headers).status_code, 200)
            self.assertEqual(self.client.post(
                '/api/v1/papers/view', headers=self.user_headers,
                json={'paper_id': 'doi:10.1/example/paper'},
            ).status_code, 200)
            self.assertEqual(self.client.post(
                '/api/v1/papers/read', headers=self.user_headers,
                json={'paper_id': 'doi:10.1/example/paper'},
            ).status_code, 200)
        get_folders.assert_awaited_once_with('user-a')
        get_collected.assert_awaited_once_with('user-a', LibraryQuery(page=2, page_size=10))
        get_history.assert_awaited_once_with('user-a', 1, 20, '')
        self.assertEqual(record.await_args_list[0].args, ('user-a', 'paper-a'))
        self.assertEqual(record.await_args_list[1].args, ('user-a', 'doi:10.1/example/paper'))
        mark_read.assert_awaited_once_with('user-a', 'doi:10.1/example/paper')

    def test_folder_appearance_requests_and_old_name_only_updates(self):
        folder = CollectionFolder(id=4, name='研究', is_default=False, paper_count=0,
                                  icon_key='brain', color_key='purple')
        with (
            patch('app.api.collections.service.create_folder', new=AsyncMock(return_value=folder)) as create,
            patch('app.api.collections.service.rename_folder', new=AsyncMock(return_value=folder)) as update,
        ):
            created = self.client.post('/api/v1/collections/folders', headers=self.user_headers,
                json={'name': '研究', 'icon_key': 'brain', 'color_key': 'purple'})
            self.assertEqual(created.status_code, 200)
            self.assertEqual(created.json()['data']['icon_key'], 'brain')
            self.assertEqual(created.json()['data']['color_key'], 'purple')
            self.assertEqual(create.await_args.args, ('user-a', '研究'))
            self.assertEqual(create.await_args.kwargs['appearance'].icon_key, 'brain')
            renamed = self.client.patch('/api/v1/collections/folders/4', headers=self.user_headers, json={'name': '改名'})
            self.assertEqual(renamed.status_code, 200)
            self.assertEqual(update.await_args.kwargs['appearance'].model_fields_set, {'name'})
            reset = self.client.patch('/api/v1/collections/folders/4', headers=self.user_headers,
                json={'name': '研究', 'color_key': None})
            self.assertEqual(reset.status_code, 200)
            self.assertEqual(update.await_args.kwargs['appearance'].model_fields_set, {'name', 'color_key'})

    def test_folder_appearance_only_accepts_preset_identifiers(self):
        for fields in ({'icon_key': 'custom-svg'}, {'icon_key': ''}, {'color_key': '#528db9'}, {'color_key': 'unknown'}):
            with self.subTest(fields=fields):
                for method, path in [('post', '/api/v1/collections/folders'), ('patch', '/api/v1/collections/folders/4')]:
                    response = getattr(self.client, method)(path, headers=self.user_headers, json={'name': '研究', **fields})
                    self.assertEqual(response.status_code, 422)

    def test_read_status_batch_uses_authenticated_user_and_limits_input(self):
        with patch(
            'app.api.history.service.paper_status_ids',
            new=AsyncMock(return_value=(['paper:a'], ['paper:b'])),
        ) as paper_status_ids:
            response = self.client.post(
                '/api/v1/papers/read-status',
                headers=self.user_headers,
                json={'paper_ids': ['paper:a', 'paper:b', 'paper:a']},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data'], {
            'user_id': 'user-a', 'read_paper_ids': ['paper:a'], 'reading_paper_ids': ['paper:b'],
        })
        paper_status_ids.assert_awaited_once_with('user-a', ['paper:a', 'paper:b'])

        for paper_ids in ([''], [f'paper-{index}' for index in range(101)]):
            with self.subTest(count=len(paper_ids)):
                response = self.client.post(
                    '/api/v1/papers/read-status',
                    headers=self.user_headers,
                    json={'paper_ids': paper_ids},
                )
                self.assertEqual(response.status_code, 422)

    def test_unified_query_rejects_invalid_filters_and_removed_get_routes_are_absent(self):
        for query in ('page=0', 'page_size=0', 'page_size=101', 'source_type=unknown',
                      'reading_status=done', 'sort_by=id', 'order=down', 'folder_id=-1', 'query=' + 'x' * 201):
            with self.subTest(query=query):
                self.assertEqual(self.client.get('/api/v1/library/items?' + query, headers=self.user_headers).status_code, 422)
        for route in ('/api/v1/collections/folders/1/papers', '/api/v1/collections/papers',
                      '/api/v1/private-papers?folder_id=1', '/api/v1/collections/items'):
            with self.subTest(route=route):
                self.assertIn(self.client.get(route, headers=self.user_headers).status_code, (404, 405))

    def test_all_query_parameters_reach_service_and_upstream_failure_is_not_empty_success(self):
        result = LibraryListResponse(items=[], total=0, page=2, page_size=50)
        with patch('app.api.library.service.documents', new=AsyncMock(return_value=result)) as query:
            response = self.client.get('/api/v1/library/items?page=2&page_size=50&source_type=private_upload&folder_id=4&reading_status=read&query=Title&sort_by=year&order=asc', headers=self.user_headers)
        self.assertEqual(response.status_code, 200)
        query.assert_awaited_once_with('user-a', LibraryQuery(page=2, page_size=50, source_type='private_upload', folder_id=4,
            reading_status='read', query='Title', sort_by='year', order='asc'))
        failure = KnowledgeServiceError(KnowledgeError(code='UPSTREAM_UNAVAILABLE', message='知识服务暂不可用', retryable=True, request_id=''), 503)
        with patch('app.api.library.service.documents', new=AsyncMock(side_effect=failure)):
            response = self.client.get('/api/v1/library/items', headers=self.user_headers)
        self.assertEqual(response.status_code, 503)
        self.assertNotEqual(response.json()['code'], 0)

    def test_personal_overview_maps_real_reading_history_items(self):
        history_item = ReadingHistoryItem.model_validate({
            **PaperDetail(
                id='paper:real:1',
                title='A real paper',
                provenance=Provenance(external_id='paper:real:1'),
            ).model_dump(),
            'paper_id': 'paper:real:1',
            'last_viewed_at': '2026-09-23T07:42:06Z',
        })
        folders = FolderListResponse(folders=[])
        history = ReadingHistoryResponse(items=[history_item], total=1, page=1, page_size=5)
        with (
            patch('app.api.knowledge.collection_service.folders', new=AsyncMock(return_value=folders)),
            patch('app.api.knowledge.reading_history_service.list', new=AsyncMock(return_value=history)),
        ):
            response = self.client.get('/api/v1/knowledge/personal-overview', headers=self.user_headers)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['recentPapers'][0]['id'], 'paper:real:1')
        self.assertEqual(response.json()['data']['recentPapers'][0]['paper_id'], 'paper:real:1')


if __name__ == '__main__':
    unittest.main()
