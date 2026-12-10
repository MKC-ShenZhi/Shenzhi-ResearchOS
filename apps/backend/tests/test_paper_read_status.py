"""Legacy read endpoints delegate to collection state, never history flags."""

import unittest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

from app.services.library.reading_history import ReadingHistoryService


class CaptureSession:
    def __init__(self):
        self.parameters = {}

    async def scalars(self, statement):
        self.parameters = statement.compile().params
        return iter(['paper:b'])

    async def execute(self, statement):
        self.parameters = statement.compile().params
        self.statement = statement
        return self

    async def scalar(self, statement):
        # mark_read uses RETURNING to emit the read event only on the first
        # completion; None models "already read", so no event row is added.
        self.parameters = statement.compile().params
        self.statement = statement
        return None

    def all(self):
        return [('paper:a', 'reading'), ('paper:b', 'read')]


class PaperReadStatusTests(unittest.IsolatedAsyncioTestCase):
    async def test_explicit_completion_delegates_without_writing_history(self):
        with patch('app.services.library.reading_history.CollectionService.set_reading_status', new=AsyncMock()) as set_status:
            await ReadingHistoryService().mark_read('user-a', 'paper:a')
        set_status.assert_awaited_once_with('user-a', 'platform', 'paper:a', 'read')

    async def test_batch_is_filtered_by_user_and_requested_papers(self):
        session = CaptureSession()

        @asynccontextmanager
        async def fake_scope():
            yield session

        with patch('app.services.library.reading_history.session_scope', fake_scope):
            result = await ReadingHistoryService().paper_status_ids(
                'user-a', ['paper:a', 'paper:b'],
            )

        self.assertEqual(result, (['paper:b'], ['paper:a']))
        self.assertIn('user-a', session.parameters.values())
        self.assertIn(['paper:a', 'paper:b'], session.parameters.values())
        self.assertIn('platform', session.parameters.values())
        self.assertNotIn('reading_history', str(session.statement))


if __name__ == '__main__':
    unittest.main()
