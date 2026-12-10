"""Live PostgreSQL acceptance for atomic daily snapshots and the read contract."""

import asyncio
import os
import unittest
import uuid
from datetime import date, timedelta
from unittest.mock import AsyncMock, patch

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.user.account_deletion import AccountDeletionService

from app.core.database import session_scope
from app.core.errors import BusinessError
from app.models.collections import CollectionFolderRow, CollectionItemRow, CollectionUserStateRow
from app.models.interactions import PaperLikeRow, TopicFollowRow
from app.models.stats import PaperStatDailyRow, StatsSnapshotRunRow, TopicStatDailyRow
from app.services.library.collections import CollectionService
from app.services.library.paper_likes import PaperLikeService
from app.services.library.topic_follows import TopicFollowService
from app.services.stats.service import PlatformStatsService
from app.services.stats.snapshot import SNAPSHOT_VERSION, SnapshotService


@unittest.skipUnless(os.getenv('CHAT_DATABASE_URL'), 'CHAT_DATABASE_URL not set')
class SnapshotPersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.core.database import dispose_engine

        await dispose_engine()
        self.user_a = f'snapshot-a-{uuid.uuid4()}'
        self.user_b = f'snapshot-b-{uuid.uuid4()}'
        self.paper_id = f'paper:snapshot:{uuid.uuid4()}'
        self.absent_paper_id = f'paper:absent:{uuid.uuid4()}'
        self.topic_id = 'deep-learning'
        self.day = date(2001, 1, 1) + timedelta(days=uuid.uuid4().int % 7000)
        self.unpublished_day = date(1990, 1, 1) + timedelta(days=uuid.uuid4().int % 300)
        self.service = PlatformStatsService()
        await self._cleanup()
        # 主题来自真实目录，本地库可能已有真实关注者；断言只看本测试新增的关注。
        self.topic_base = (await TopicFollowService().follower_counts([self.topic_id])).get(self.topic_id, 0)

    async def asyncTearDown(self):
        await self._cleanup()
        from app.core.database import dispose_engine

        await dispose_engine()

    async def _cleanup(self):
        async with session_scope() as db:
            for day in (self.day, self.unpublished_day):
                await db.execute(delete(StatsSnapshotRunRow).where(StatsSnapshotRunRow.snapshot_date == day))
            folder_ids = select(CollectionFolderRow.id).where(
                CollectionFolderRow.user_id.in_([self.user_a, self.user_b]),
            )
            await db.execute(delete(CollectionItemRow).where(CollectionItemRow.folder_id.in_(folder_ids)))
            await db.execute(delete(CollectionFolderRow).where(
                CollectionFolderRow.user_id.in_([self.user_a, self.user_b]),
            ))
            await db.execute(delete(CollectionUserStateRow).where(
                CollectionUserStateRow.user_id.in_([self.user_a, self.user_b]),
            ))
            await db.execute(delete(PaperLikeRow).where(PaperLikeRow.user_id.in_([self.user_a, self.user_b])))
            await db.execute(delete(TopicFollowRow).where(
                TopicFollowRow.user_id.in_([self.user_a, self.user_b]),
            ))

    async def _seed(self) -> None:
        collections = CollectionService()
        folders_a = [await collections.create_folder(self.user_a, f'custom-{index}') for index in range(2)]
        folders_b = [await collections.create_folder(self.user_b, 'custom')]
        await collections.update_paper_folders(
            self.user_a, self.paper_id, [folders_a[0].id, folders_a[1].id],
        )
        await collections.update_paper_folders(self.user_b, self.paper_id, [folders_b[0].id])
        likes = PaperLikeService()
        await likes.like(self.user_a, self.paper_id)
        await likes.like(self.user_b, self.paper_id)
        async with session_scope() as session:
            for user_id in (self.user_a, self.user_b):
                session.add(TopicFollowRow(user_id=user_id, topic_id=self.topic_id))

    async def test_snapshot_records_distinct_counts_for_the_whole_catalog(self):
        await self._seed()

        openalex_id = 'openalex:topic:T10028'
        async with session_scope() as session:
            session.add(TopicFollowRow(user_id=self.user_a, topic_id=openalex_id))

        result = await SnapshotService().build(self.day)
        self.assertEqual(result.snapshot_date, self.day)
        self.assertEqual(result.snapshot_version, SNAPSHOT_VERSION)
        self.assertEqual(result.topic_count, 294)
        self.assertGreaterEqual(result.paper_count, 1)

        page = await self.service.papers_page(snapshot_date=self.day, limit=500)
        self.assertEqual(page.snapshot_date, self.day)
        self.assertEqual(page.snapshot_version, SNAPSHOT_VERSION)
        rows = {item.paper_id: item for item in page.items}
        self.assertEqual(rows[self.paper_id].collector_count, 2)
        self.assertEqual(rows[self.paper_id].like_count, 2)

        topics = await self.service.topics_page(snapshot_date=self.day, limit=500)
        self.assertEqual(len(topics.items), 294)
        counts = {item.topic_id: item.follower_count for item in topics.items}
        self.assertEqual(counts[self.topic_id], self.topic_base + 2)
        self.assertEqual(counts[openalex_id], 1)

        meta = await self.service.meta()
        self.assertTrue(meta.published)
        self.assertIsNotNone(meta.computed_at)
        self.assertEqual(meta.snapshot_version, SNAPSHOT_VERSION)

    async def test_same_day_rebuild_replaces_rows_without_duplicates(self):
        await self._seed()
        await SnapshotService().build(self.day)
        await TopicFollowService().unfollow(self.user_b, self.topic_id)

        await SnapshotService().build(self.day)

        async with session_scope() as db:
            self.assertEqual(await db.scalar(
                select(func.count()).select_from(PaperStatDailyRow).where(
                    PaperStatDailyRow.snapshot_date == self.day,
                    PaperStatDailyRow.paper_id == self.paper_id,
                )
            ), 1)
            self.assertEqual(await db.scalar(
                select(func.count()).select_from(TopicStatDailyRow).where(
                    TopicStatDailyRow.snapshot_date == self.day,
                    TopicStatDailyRow.topic_id == self.topic_id,
                )
            ), 1)

        topics = await self.service.topics_page(snapshot_date=self.day, limit=500)
        self.assertEqual({item.topic_id: item.follower_count for item in topics.items}[self.topic_id], self.topic_base + 1)

    async def test_failed_rebuild_keeps_the_previous_complete_publication(self):
        await self._seed()
        await SnapshotService().build(self.day)

        with patch(
            'app.services.stats.snapshot.SnapshotService._like_counts',
            new=AsyncMock(side_effect=RuntimeError('boom')),
        ):
            with self.assertRaises(RuntimeError):
                await SnapshotService().build(self.day)

        async with session_scope() as db:
            run = await db.get(StatsSnapshotRunRow, self.day)
            self.assertIsNotNone(run)
            self.assertEqual(run.status, 'completed')
            self.assertEqual(run.failure_reason, 'RuntimeError')

        page = await self.service.papers_page(snapshot_date=self.day, limit=500)
        rows = {item.paper_id: item for item in page.items}
        self.assertEqual(rows[self.paper_id].collector_count, 2)
        self.assertEqual(rows[self.paper_id].like_count, 2)

    async def test_failed_first_build_is_not_published(self):
        with patch(
            'app.services.stats.snapshot.SnapshotService._like_counts',
            new=AsyncMock(side_effect=RuntimeError('boom')),
        ):
            with self.assertRaises(RuntimeError):
                await SnapshotService().build(self.unpublished_day)

        async with session_scope() as db:
            run = await db.get(StatsSnapshotRunRow, self.unpublished_day)
            self.assertIsNotNone(run)
            self.assertEqual(run.status, 'failed')
            self.assertIsNone(run.computed_at)

        with self.assertRaises(BusinessError) as caught:
            await self.service.papers_page(snapshot_date=self.unpublished_day, limit=10)
        self.assertEqual(caught.exception.status, 404)

    async def test_pagination_and_explicit_lookup(self):
        await self._seed()
        await PaperLikeService().like(self.user_a, self.absent_paper_id + "-page")
        await SnapshotService().build(self.day)

        first = await self.service.papers_page(snapshot_date=self.day, limit=1)
        self.assertTrue(first.has_more)
        self.assertIsNotNone(first.next_cursor)
        second = await self.service.papers_page(snapshot_date=self.day, limit=1, cursor=first.next_cursor)
        self.assertNotEqual(first.items[0].paper_id, second.items[0].paper_id)

        lookup = await self.service.papers_page(
            snapshot_date=self.day, limit=10, paper_ids=[self.paper_id, self.absent_paper_id],
        )
        self.assertEqual([item.paper_id for item in lookup.items], [self.paper_id])
        self.assertEqual(lookup.missing_paper_ids, [self.absent_paper_id])
        self.assertIsNone(lookup.next_cursor)

        with self.assertRaises(BusinessError):
            await self.service.papers_page(
                snapshot_date=self.day, limit=10, paper_ids=[self.paper_id], cursor=first.next_cursor,
            )
        with self.assertRaises(BusinessError):
            await self.service.papers_page(snapshot_date=None, limit=10, cursor='not-a-cursor')
        with self.assertRaises(BusinessError):
            await self.service.topics_page(snapshot_date=self.unpublished_day, limit=10)

    async def test_source_counts_share_one_snapshot_during_account_deletion(self):
        await self._seed()
        original = SnapshotService._collector_counts

        async def delete_after_collectors(session):
            counts = await original(session)
            await AccountDeletionService().delete_all_for_user(self.user_b)
            return counts

        with patch.object(SnapshotService, '_collector_counts', side_effect=delete_after_collectors):
            await SnapshotService().build(self.day)
        page = await self.service.papers_page(snapshot_date=self.day, limit=10, paper_ids=[self.paper_id])
        self.assertEqual((page.items[0].collector_count, page.items[0].like_count), (2, 2))
        topics = await self.service.topics_page(snapshot_date=self.day, limit=10, topic_ids=[self.topic_id])
        self.assertEqual(topics.items[0].follower_count, self.topic_base + 2)
        self.assertEqual(await PaperLikeService().like_counts([self.paper_id]), {self.paper_id: 1})
        await SnapshotService().build(self.day)
        page = await self.service.papers_page(snapshot_date=self.day, limit=10, paper_ids=[self.paper_id])
        self.assertEqual((page.items[0].collector_count, page.items[0].like_count), (1, 1))
        topics = await self.service.topics_page(snapshot_date=self.day, limit=10, topic_ids=[self.topic_id])
        self.assertEqual(topics.items[0].follower_count, self.topic_base + 1)

    async def test_reader_keeps_run_and_rows_consistent_during_rebuild(self):
        await self._seed()
        old = await SnapshotService().build(self.day)
        await AccountDeletionService().delete_all_for_user(self.user_b)
        original = PlatformStatsService._count

        async def rebuild_after_resolving_run(session, model, day):
            await SnapshotService().build(day)
            return await original(session, model, day)

        with patch.object(PlatformStatsService, '_count', side_effect=rebuild_after_resolving_run):
            page = await self.service.papers_page(snapshot_date=self.day, limit=500)
        self.assertEqual(page.computed_at, old.computed_at)
        row = next(item for item in page.items if item.paper_id == self.paper_id)
        self.assertEqual((row.collector_count, row.like_count), (2, 2))

    async def test_concurrent_first_builds_and_rebuilds_are_serialized(self):
        await self._seed()
        for _ in range(2):
            results = await asyncio.gather(*(SnapshotService().build(self.day) for _ in range(4)))
            self.assertEqual(len(results), 4)
        page = await self.service.papers_page(snapshot_date=self.day, limit=10, paper_ids=[self.paper_id])
        self.assertEqual((page.total, page.items[0].collector_count, page.items[0].like_count), (1, 2, 2))

    async def test_failure_after_writing_rows_rolls_back_the_whole_publication(self):
        await self._seed()
        old = await SnapshotService().build(self.day)
        await PaperLikeService().unlike(self.user_b, self.paper_id)
        original = AsyncSession.execute

        async def fail_on_topic_insert(session, statement, *args, **kwargs):
            if getattr(statement, 'is_insert', False) and statement.table.name == 'topic_stats_daily':
                raise RuntimeError('fail after paper rows were replaced')
            return await original(session, statement, *args, **kwargs)

        with patch.object(AsyncSession, 'execute', new=fail_on_topic_insert):
            with self.assertRaises(RuntimeError):
                await SnapshotService().build(self.day)
        page = await self.service.papers_page(snapshot_date=self.day, limit=10, paper_ids=[self.paper_id])
        self.assertEqual(page.computed_at, old.computed_at)
        self.assertEqual(page.items[0].like_count, 2)

    async def test_cursor_rejects_another_resource_and_a_rebuilt_publication(self):
        await self._seed()
        await PaperLikeService().like(self.user_a, self.absent_paper_id + '-page')
        await SnapshotService().build(self.day)
        first = await self.service.papers_page(snapshot_date=self.day, limit=1)
        self.assertIsNotNone(first.next_cursor)
        with self.assertRaises(BusinessError) as caught:
            await self.service.topics_page(snapshot_date=self.day, limit=1, cursor=first.next_cursor)
        self.assertEqual(caught.exception.status, 400)
        await SnapshotService().build(self.day)
        with self.assertRaises(BusinessError) as caught:
            await self.service.papers_page(snapshot_date=self.day, limit=1, cursor=first.next_cursor)
        self.assertEqual(caught.exception.status, 409)


if __name__ == '__main__':
    unittest.main()
