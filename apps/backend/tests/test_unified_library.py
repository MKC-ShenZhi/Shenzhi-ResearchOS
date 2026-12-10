"""PostgreSQL regression tests for unified collection and reading invariants."""
import asyncio
import os
import unittest
from io import BytesIO
from uuid import uuid4
from unittest.mock import patch

import httpx
from pypdf import PdfWriter
from sqlalchemy import delete, func, select

from app.core.database import dispose_engine, session_scope
from app.core.errors import BusinessError
from app.models.collections import CollectionFolderRow, CollectionItemRow
from app.models.private_paper import PrivatePaperRow
from app.models.discovery_pool import DiscoveryPoolPaperRow
from app.models.reading_history import ReadingHistoryRow
from app.models.recommendation import BehaviorEventRow
from app.schemas.knowledge import PaperSummary, Provenance
from app.schemas.library import LibraryQuery
from app.schemas.collections import FolderAppearance
from app.services.library.collections import CollectionService
from app.services.library.private_papers import PrivatePaperService
from app.services.library.reading_history import ReadingHistoryService
from app.services.user.account_deletion import AccountDeletionService


def pdf_bytes():
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


class Knowledge:
    def __init__(self):
        self.requested = []

    async def batch_get_papers(self, ids):
        self.requested.append(ids)
        return [PaperSummary(id=paper_id, title=f'Paper {paper_id}', provenance=Provenance(external_id=paper_id)) for paper_id in ids]


@unittest.skipUnless(os.getenv('CHAT_DATABASE_URL'), 'CHAT_DATABASE_URL not set')
class UnifiedLibraryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.user = f'library-test-{uuid4()}'
        self.other = f'library-test-{uuid4()}'
        self.knowledge = Knowledge()
        self.collections = CollectionService(self.knowledge)
        self.pdfs = PrivatePaperService()
        self.history = ReadingHistoryService(self.knowledge)
        self.states = {folder.system_key: folder.id for folder in (await self.collections.folders(self.user)).folders}
        self.a = (await self.collections.create_folder(self.user, 'A')).id
        self.b = (await self.collections.create_folder(self.user, 'B')).id
        self.foreign = (await self.collections.create_folder(self.other, 'other')).id

    async def asyncTearDown(self):
        await AccountDeletionService().delete_all_for_user(self.user)
        await AccountDeletionService().delete_all_for_user(self.other)
        await dispose_engine()

    async def membership(self, source_id='paper:1', source_type='platform', user=None):
        async with session_scope() as session:
            rows = list(await session.execute(select(CollectionFolderRow.id, CollectionFolderRow.system_key).join(
                CollectionItemRow, CollectionItemRow.folder_id == CollectionFolderRow.id,
            ).where(CollectionFolderRow.user_id == (user or self.user), CollectionItemRow.source_type == source_type,
                    CollectionItemRow.source_id == source_id)))
        return ({row.id for row in rows if row.system_key is None}, [row.system_key for row in rows if row.system_key])

    async def test_defaults_cannot_be_renamed_or_deleted_but_custom_folders_can(self):
        self.assertEqual(set(self.states), {'want_to_read', 'reading', 'read'})
        original = {folder.id: (folder.name, folder.system_key) for folder in (await self.collections.folders(self.user)).folders if folder.is_default}
        for folder_id in self.states.values():
            with self.assertRaises(BusinessError) as caught:
                await self.collections.rename_folder(self.user, folder_id, '重命名尝试')
            self.assertEqual(caught.exception.status, 403)
            with self.assertRaises(BusinessError) as caught:
                await self.collections.delete_folder(self.user, folder_id)
            self.assertEqual(caught.exception.status, 403)
        renamed = await self.collections.rename_folder(self.user, self.a, '我的新文件夹')
        self.assertEqual(renamed.name, '我的新文件夹')
        self.assertIsNone(renamed.system_key)
        folders = (await self.collections.folders(self.user)).folders
        self.assertEqual(len(folders), 5)
        self.assertEqual({folder.id: (folder.name, folder.system_key) for folder in folders if folder.is_default}, original)

    async def test_first_collection_gets_one_state_and_folder_changes_preserve_it(self):
        await self.collections.update_paper_folders(self.user, 'paper:1', [self.a])
        self.assertEqual(await self.membership(), ({self.a}, ['want_to_read']))
        await self.collections.set_reading_status(self.user, 'platform', 'paper:1', 'read')
        await self.collections.update_paper_folders(self.user, 'paper:1', [self.a, self.b])
        self.assertEqual(await self.membership(), ({self.a, self.b}, ['read']))
        await self.collections.move_paper(self.user, self.a, 'paper:1', self.b)
        self.assertEqual(await self.membership(), ({self.b}, ['read']))
        self.assertEqual(await self.collections.collector_counts(['paper:1']), {'paper:1': 1})

    async def test_custom_folder_appearance_roundtrip_partial_update_and_reset(self):
        created = await self.collections.create_folder(self.user, '外观',
            appearance=FolderAppearance(icon_key='brain', color_key='purple'))
        self.assertEqual((created.icon_key, created.color_key), ('brain', 'purple'))
        stored = next(folder for folder in (await self.collections.folders(self.user)).folders if folder.id == created.id)
        self.assertEqual((stored.icon_key, stored.color_key), ('brain', 'purple'))
        renamed = await self.collections.rename_folder(self.user, created.id, '改名')
        self.assertEqual((renamed.icon_key, renamed.color_key), ('brain', 'purple'))
        recolored = await self.collections.rename_folder(self.user, created.id, '改名',
            appearance=FolderAppearance(color_key='green'))
        self.assertEqual((recolored.icon_key, recolored.color_key), ('brain', 'green'))
        await self.collections.update_paper_folders(self.user, 'paper:1', [created.id])
        listed = await self.collections.documents(self.user, LibraryQuery(folder_id=created.id))
        folder = next(folder for folder in listed.items[0].folders if folder.id == created.id)
        self.assertEqual((folder.icon_key, folder.color_key), ('brain', 'green'))
        cleared = await self.collections.rename_folder(self.user, created.id, '改名',
            appearance=FolderAppearance(icon_key=None, color_key=None))
        self.assertIsNone(cleared.icon_key)
        self.assertIsNone(cleared.color_key)
        defaults = (await self.collections.folders(self.user)).folders
        self.assertTrue(all(folder.icon_key is None and folder.color_key is None for folder in defaults if folder.is_default))

    async def test_appearance_edit_protects_system_folders_and_other_owners(self):
        for folder in (await self.collections.folders(self.user)).folders:
            if not folder.is_default:
                continue
            with self.assertRaises(BusinessError) as caught:
                await self.collections.rename_folder(self.user, folder.id, folder.name,
                    appearance=FolderAppearance(icon_key='bot', color_key='red'))
            self.assertEqual(caught.exception.status, 403)
        with self.assertRaises(BusinessError) as caught:
            await self.collections.rename_folder(self.user, self.foreign, 'other',
                appearance=FolderAppearance(color_key='red'))
        self.assertEqual(caught.exception.status, 404)
        async with session_scope() as session:
            row = await session.get(CollectionFolderRow, self.foreign)
            self.assertIsNone(row.color_key)

    async def test_ambiguous_states_and_system_only_collection_are_rejected_atomically(self):
        for ids in ([self.states['reading']], [self.a, self.states['read'], self.states['reading']], [self.foreign]):
            with self.assertRaises(BusinessError):
                await self.collections.update_paper_folders(self.user, 'paper:1', ids)
            self.assertEqual(await self.membership(), (set(), []))

    async def test_browsing_uncollected_paper_only_adds_history(self):
        self.assertIsNone(await self.history.record(self.user, 'paper:1'))
        self.assertEqual(await self.membership(), (set(), []))
        self.assertEqual(await self.history.paper_status_ids(self.user, ['paper:1']), ([], []))
        with self.assertRaises(BusinessError):
            await self.history.mark_read(self.user, 'paper:1')
        async with session_scope() as session:
            self.assertEqual(await session.scalar(select(func.count()).select_from(ReadingHistoryRow).where(
                ReadingHistoryRow.user_id == self.user)), 1)

    async def test_collect_after_view_starts_reading_and_preserves_later_manual_status(self):
        await self.history.record(self.user, 'paper:1')
        await self.collections.update_paper_folders(self.user, 'paper:1', [self.a])
        self.assertEqual(await self.membership(), ({self.a}, ['reading']))
        self.assertEqual(await self.history.record(self.user, 'paper:1'), 'reading')
        await self.history.mark_read(self.user, 'paper:1')
        self.assertEqual(await self.history.record(self.user, 'paper:1'), 'read')
        self.assertEqual(await self.history.paper_status_ids(self.user, ['paper:1']), (['paper:1'], []))
        await self.collections.set_reading_status(self.user, 'platform', 'paper:1', 'want_to_read')
        self.assertEqual(await self.membership(), ({self.a}, ['want_to_read']))
        await self.collections.update_paper_folders(self.user, 'paper:1', [self.a, self.b])
        self.assertEqual(await self.membership(), ({self.a, self.b}, ['want_to_read']))

    async def test_any_prior_visit_initializes_reading_including_recollection(self):
        from datetime import UTC, datetime

        async with session_scope() as session:
            session.add(ReadingHistoryRow(user_id=self.user, paper_id='paper:1', last_viewed_at=datetime(2000, 1, 1, tzinfo=UTC)))
            session.add(ReadingHistoryRow(user_id=self.other, paper_id='paper:2'))
        await self.collections.update_paper_folders(self.user, 'paper:1', [self.a])
        self.assertEqual(await self.membership(), ({self.a}, ['reading']))
        await self.collections.update_paper_folders(self.user, 'paper:1', [])
        await self.collections.update_paper_folders(self.user, 'paper:1', [self.b])
        self.assertEqual(await self.membership(), ({self.b}, ['reading']))
        await self.collections.update_paper_folders(self.user, 'paper:2', [self.a])
        self.assertEqual(await self.membership('paper:2'), ({self.a}, ['want_to_read']))

    async def test_view_and_first_collection_race_always_finishes_reading(self):
        for index in range(4):
            paper_id = f'view-collect-race:{index}'
            await asyncio.gather(self.history.record(self.user, paper_id),
                                 self.collections.update_paper_folders(self.user, paper_id, [self.a]))
            self.assertEqual(await self.membership(paper_id), ({self.a}, ['reading']))

    async def test_last_platform_uncollect_removes_state_but_keeps_history(self):
        await self.collections.update_paper_folders(self.user, 'paper:1', [self.a, self.b])
        await self.history.record(self.user, 'paper:1')
        await self.collections.remove_paper(self.user, self.a, 'paper:1')
        self.assertEqual(await self.membership(), ({self.b}, ['reading']))
        await self.collections.delete_folder(self.user, self.b)
        self.assertEqual(await self.membership(), (set(), []))
        self.assertEqual((await self.history.list(self.user, 1, 20, '')).total, 1)

    async def test_pdf_upload_is_collected_and_file_view_changes_state(self):
        pdf = await self.pdfs.save(self.user, self.a, 'personal.pdf', pdf_bytes())
        source_id = str(pdf['id'])
        self.assertEqual(await self.membership(source_id, 'private_upload'), ({self.a}, ['want_to_read']))
        self.assertEqual(await self.pdfs.file(self.user, pdf['id']), pdf_bytes())
        self.assertEqual(await self.membership(source_id, 'private_upload'), ({self.a}, ['reading']))
        await self.collections.set_reading_status(self.user, 'private_upload', source_id, 'read')
        await self.pdfs.file(self.user, pdf['id'])
        self.assertEqual(await self.membership(source_id, 'private_upload'), ({self.a}, ['read']))
        self.assertEqual([int(item.source_id) for item in (await self.collections.documents(self.user, LibraryQuery(reading_status="read", source_type="private_upload"))).items], [pdf['id']])

    async def test_pdf_requires_custom_folder_and_ownership(self):
        for folder_id in (self.states['want_to_read'], self.foreign):
            with self.assertRaises(BusinessError):
                await self.pdfs.save(self.user, folder_id, 'personal.pdf', pdf_bytes())
        pdf = await self.pdfs.save(self.user, self.a, 'personal.pdf', pdf_bytes())
        for operation in (
            self.pdfs.file(self.other, pdf['id']), self.pdfs.delete(self.other, pdf['id']),
            self.collections.update_document_folders(self.other, 'private_upload', str(pdf['id']), [self.foreign]),
        ):
            with self.assertRaises(BusinessError):
                await operation
        self.assertEqual(await self.membership(str(pdf['id']), 'private_upload'), ({self.a}, ['want_to_read']))

    async def test_pdf_last_folder_guards_and_mixed_folder_delete_rolls_back(self):
        pdf = await self.pdfs.save(self.user, self.a, 'personal.pdf', pdf_bytes())
        source_id = str(pdf['id'])
        await self.collections.update_paper_folders(self.user, 'paper:1', [self.a])
        for operation in (
            self.collections.update_document_folders(self.user, 'private_upload', source_id, []),
            self.collections.remove_paper(self.user, self.a, source_id, 'private_upload'),
            self.collections.delete_folder(self.user, self.a),
        ):
            with self.assertRaises(BusinessError) as caught:
                await operation
            self.assertEqual(caught.exception.status, 409)
        self.assertEqual(await self.membership(), ({self.a}, ['want_to_read']))
        self.assertEqual(await self.membership(source_id, 'private_upload'), ({self.a}, ['want_to_read']))
        await self.collections.move_paper(self.user, self.a, source_id, self.b, 'private_upload')
        await self.collections.delete_folder(self.user, self.a)
        self.assertEqual(await self.membership(), (set(), []))
        self.assertEqual(await self.membership(source_id, 'private_upload'), ({self.b}, ['want_to_read']))

    async def test_unified_listing_deduplicates_sources_and_legacy_lists_stay_split(self):
        pdf = await self.pdfs.save(self.user, self.a, 'personal.pdf', pdf_bytes())
        source_id = str(pdf['id'])
        await self.collections.update_document_folders(self.user, 'private_upload', source_id, [self.a, self.b])
        await self.collections.update_paper_folders(self.user, source_id, [self.a, self.b])
        docs = await self.collections.documents(self.user, LibraryQuery())
        self.assertEqual(docs.total, 2)
        self.assertEqual({(row.source_type, row.source_id) for row in docs.items}, {('platform', source_id), ('private_upload', source_id)})
        for row in docs.items:
            self.assertEqual([folder.id for folder in row.folders if folder.system_key is None], sorted([self.a, self.b]))
            self.assertEqual(row.reading_status, 'want_to_read')
        self.assertEqual(self.knowledge.requested[-1], [source_id])
        self.assertEqual((await self.collections.documents(self.user, LibraryQuery(page_size=1))).total, 2)
        self.assertEqual(len((await self.collections.documents(self.user, LibraryQuery(page=2, page_size=1))).items), 1)
        self.assertEqual((await self.collections.documents(self.user, LibraryQuery(folder_id=self.a, source_type="platform"))).total, 1)
        self.assertEqual((await self.collections.documents(self.user, LibraryQuery(source_type="platform"))).total, 1)
        self.assertEqual((await self.collections.documents(self.user, LibraryQuery(folder_id=self.a, source_type="private_upload"))).total, 1)
        counts = {folder.id: folder.paper_count for folder in (await self.collections.folders(self.user)).folders}
        self.assertEqual((counts[self.a], counts[self.b], counts[self.states['want_to_read']]), (2, 2, 2))
        await self.pdfs.delete(self.user, pdf['id'])
        self.assertEqual(await self.membership(source_id, 'private_upload'), (set(), []))
        self.assertEqual(await self.membership(source_id), ({self.a, self.b}, ['want_to_read']))

    async def test_pdf_does_not_affect_public_platform_counts(self):
        pdf = await self.pdfs.save(self.user, self.a, 'personal.pdf', pdf_bytes())
        source_id = str(pdf['id'])
        self.assertEqual(await self.collections.collector_counts([source_id]), {})
        await self.collections.update_paper_folders(self.other, source_id, [self.foreign])
        self.assertEqual(await self.collections.collector_counts([source_id]), {source_id: 1})
        self.assertEqual((await self.collections.documents(self.other, LibraryQuery())).total, 1)
        with self.assertRaises(BusinessError):
            await self.collections.documents(self.other, LibraryQuery(folder_id=self.a))

    async def test_concurrent_replacements_and_status_updates_keep_one_state(self):
        await asyncio.gather(*[self.collections.update_paper_folders(self.user, 'paper:1', [folder]) for folder in [self.a, self.b] * 4])
        custom, states = await self.membership()
        self.assertEqual(len(custom), 1)
        self.assertEqual(states, ['want_to_read'])
        await asyncio.gather(*[self.collections.set_reading_status(self.user, 'platform', 'paper:1', status)
                              for status in ['read', 'reading', 'want_to_read'] * 3])
        custom, states = await self.membership()
        self.assertEqual(len(states), 1)
        async with session_scope() as session:
            self.assertEqual(await session.scalar(select(func.count()).select_from(BehaviorEventRow).where(
                BehaviorEventRow.user_id == self.user, BehaviorEventRow.event_type == 'paper_collect')), 1)

    async def test_private_capacity_failure_rolls_back_blob_and_system_has_no_100_limit(self):
        async with session_scope() as session:
            for index in range(100):
                for folder_id in (self.a, self.states['want_to_read']):
                    session.add(CollectionItemRow(folder_id=folder_id, source_type='platform', source_id=f'filler:{index}'))
        with self.assertRaises(BusinessError):
            await self.pdfs.save(self.user, self.a, 'personal.pdf', pdf_bytes())
        async with session_scope() as session:
            self.assertEqual(await session.scalar(select(func.count()).select_from(PrivatePaperRow).where(PrivatePaperRow.user_id == self.user)), 0)
        await self.collections.update_paper_folders(self.user, 'paper:1', [self.b])
        self.assertEqual(await self.membership(), ({self.b}, ['want_to_read']))

    async def test_account_deletion_removes_pdf_without_folder_cascade(self):
        pdf = await self.pdfs.save(self.user, self.a, 'personal.pdf', pdf_bytes())
        other_pdf = await self.pdfs.save(self.other, self.foreign, 'other.pdf', pdf_bytes())
        await AccountDeletionService().delete_all_for_user(self.user)
        async with session_scope() as session:
            self.assertIsNone(await session.get(PrivatePaperRow, pdf['id']))
            self.assertIsNotNone(await session.get(PrivatePaperRow, other_pdf['id']))

    async def seed_query_documents(self, count=35):
        from datetime import UTC, datetime, timedelta

        start = datetime(2026, 1, 1, tzinfo=UTC)
        async with session_scope() as session:
            for index in range(count):
                for folder_id in (self.a, self.states['want_to_read']):
                    session.add(CollectionItemRow(folder_id=folder_id, source_type='platform', source_id=f'query:{index:02}',
                                                  created_at=start + timedelta(days=index)))

    async def test_keyword_search_and_metadata_sort_precede_pagination(self):
        await self.seed_query_documents()
        async def metadata(ids):
            self.knowledge.requested.append(ids)
            return [PaperSummary(id=paper_id, title=f'Document {paper_id}', authors=['Rare Author' if int(paper_id[-2:]) < 3 else 'Other'],
                       year=2020 + int(paper_id[-2:]), provenance=Provenance(external_id=paper_id)) for paper_id in ids]
        self.knowledge.batch_get_papers = metadata
        result = await self.collections.documents(self.user, LibraryQuery(query='rare AUTHOR', page_size=2))
        self.assertEqual((result.total, [item.source_id for item in result.items]), (3, ['query:02', 'query:01']))
        second = await self.collections.documents(self.user, LibraryQuery(query='rare AUTHOR', page=2, page_size=2))
        self.assertEqual((second.total, [item.source_id for item in second.items]), (3, ['query:00']))
        earliest_year = await self.collections.documents(self.user, LibraryQuery(sort_by='year', order='asc', page_size=1))
        self.assertEqual((earliest_year.total, earliest_year.items[0].source_id), (35, 'query:00'))
        # These matches are outside the first date-sorted page; a client-side or
        # page-first search would incorrectly return an empty result.
        self.assertEqual(sum(map(len, self.knowledge.requested[:1])), 35)

    async def test_default_paging_enriches_only_requested_page_and_returns_exact_contract(self):
        await self.seed_query_documents(45)
        result = await self.collections.documents(self.user, LibraryQuery(page=2))
        self.assertEqual(result.total, 45)
        self.assertEqual([item.source_id for item in result.items], [f'query:{index:02}' for index in range(24, 4, -1)])
        self.assertEqual(len(self.knowledge.requested[0]), 20)
        self.assertEqual(set(result.items[0].model_dump()), {'source_type', 'source_id', 'title', 'authors', 'year', 'venue',
            'added_at', 'reading_status', 'folders', 'thumbnail_url', 'is_available'})
        self.assertEqual(set(result.items[0].folders[0].model_dump()), {'id', 'name', 'system_key', 'icon_key', 'color_key'})

    async def test_combined_filters_keep_all_folder_metadata_and_distinct_sources(self):
        pdf = await self.pdfs.save(self.user, self.a, 'Personal.pdf', pdf_bytes())
        source_id = str(pdf['id'])
        await self.collections.update_paper_folders(self.user, source_id, [self.a, self.b])
        for source in ('platform', 'private_upload'):
            await self.collections.set_reading_status(self.user, source, source_id, 'reading')
        await self.collections.update_paper_folders(self.user, 'different', [self.b])
        mixed = await self.collections.documents(self.user, LibraryQuery(folder_id=self.a, reading_status='reading'))
        self.assertEqual(mixed.total, 2)
        platform = await self.collections.documents(self.user, LibraryQuery(folder_id=self.a, reading_status='reading', source_type='platform'))
        self.assertEqual(platform.total, 1)
        self.assertEqual({folder.id for folder in platform.items[0].folders}, {self.a, self.b, self.states['reading']})
        self.assertEqual((await self.collections.documents(self.user, LibraryQuery(folder_id=self.states['reading']))).total, 2)
        self.assertEqual((await self.collections.documents(self.user, LibraryQuery(folder_id=self.b, source_type='private_upload'))).total, 0)

    async def test_first_added_at_survives_replacing_oldest_folder_and_all_status_changes(self):
        from datetime import UTC, datetime, timedelta

        first = datetime(2020, 1, 1, tzinfo=UTC)
        async with session_scope() as session:
            for folder_id, timestamp in [(self.a, first), (self.b, first + timedelta(days=7)), (self.states['want_to_read'], first)]:
                session.add(CollectionItemRow(folder_id=folder_id, source_type='platform', source_id='time:stable', created_at=timestamp))
        for status in ('reading', 'read', 'want_to_read'):
            await self.collections.set_reading_status(self.user, 'platform', 'time:stable', status)
            self.assertEqual((await self.collections.documents(self.user, LibraryQuery())).items[0].added_at, first)
        await self.collections.remove_paper(self.user, self.a, 'time:stable')
        self.assertEqual((await self.collections.documents(self.user, LibraryQuery(folder_id=self.b))).items[0].added_at, first)
        target = (await self.collections.create_folder(self.user, 'new target')).id
        await self.collections.move_paper(self.user, self.b, 'time:stable', target)
        self.assertEqual((await self.collections.documents(self.user, LibraryQuery(folder_id=target))).items[0].added_at, first)
        pdf = await self.pdfs.save(self.user, self.a, 'Private.pdf', pdf_bytes())
        private_before = (await self.collections.documents(self.user, LibraryQuery(source_type='private_upload'))).items[0].added_at
        await self.collections.move_paper(self.user, self.a, str(pdf['id']), self.b, 'private_upload')
        await self.collections.set_reading_status(self.user, 'private_upload', str(pdf['id']), 'read')
        self.assertEqual((await self.collections.documents(self.user, LibraryQuery(source_type='private_upload', folder_id=self.states['read']))).items[0].added_at, private_before)

    async def test_sort_ties_null_years_unavailable_papers_and_real_thumbnail_path(self):
        from datetime import UTC, datetime

        for paper_id in ('alpha-a', 'alpha-z', 'beta', 'missing'):
            await self.collections.update_paper_folders(self.user, paper_id, [self.a])
        async def metadata(ids):
            return [PaperSummary(id=paper_id, title='Alpha' if paper_id.startswith('alpha') else 'Beta',
                year=2026 if paper_id.startswith('alpha') else None, provenance=Provenance(external_id=paper_id))
                for paper_id in ids if paper_id != 'missing']
        self.knowledge.batch_get_papers = metadata
        unique_id = f'image:{self.user}'
        await self.collections.update_paper_folders(self.user, unique_id, [self.b])
        async with session_scope() as session:
            session.add(DiscoveryPoolPaperRow(paper_id=unique_id, title='Snapshot', abstract='Abstract', authors=[], year=2026,
                venue='Venue', image_id='/images/CVPR_2026/real.png', subjects=[], keywords=[], synced_at=datetime.now(UTC)))
        try:
            for order in ('asc', 'desc'):
                result = await self.collections.documents(self.user, LibraryQuery(folder_id=self.a, sort_by='year', order=order))
                self.assertEqual([item.source_id for item in result.items[:2]], ['alpha-a', 'alpha-z'])
                self.assertEqual([item.year for item in result.items[2:]], [None, None])
            missing = next(item for item in result.items if item.source_id == 'missing')
            self.assertFalse(missing.is_available)
            titles = await self.collections.documents(self.user, LibraryQuery(folder_id=self.a, sort_by='title', order='asc', page_size=1))
            self.assertEqual(titles.items[0].source_id, 'alpha-a')
            next_page = await self.collections.documents(self.user, LibraryQuery(folder_id=self.a, sort_by='title', order='asc', page_size=1, page=2))
            self.assertEqual(next_page.items[0].source_id, 'alpha-z')
            thumbnail = (await self.collections.documents(self.user, LibraryQuery(folder_id=self.b))).items[0]
            self.assertEqual(thumbnail.thumbnail_url, '/api/paper-images/CVPR_2026/real.png')
        finally:
            async with session_scope() as session:
                await session.execute(delete(DiscoveryPoolPaperRow).where(DiscoveryPoolPaperRow.paper_id == unique_id))

    async def test_http_unified_and_legacy_routes_share_state_and_trusted_identity(self):
        from app.main import app

        headers = {'x-shenzhi-bff-secret': 'library-test-secret', 'x-shenzhi-user-id': self.user}
        with (patch.dict(os.environ, {'BACKEND_BFF_SECRET': 'library-test-secret'}),
              patch('app.api.library.service.knowledge', self.knowledge)):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test', headers=headers) as client:
                source = {'source_type': 'platform', 'source_id': 'opaque/id:1'}
                response = await client.put('/api/v1/collections/items/folders', json={**source, 'folder_ids': [self.a], 'user_id': self.other})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(await self.membership('opaque/id:1'), ({self.a}, ['want_to_read']))
                self.assertEqual(await self.membership('opaque/id:1', user=self.other), (set(), []))
                viewed = await client.post('/api/v1/papers/view', json={'paper_id': 'opaque/id:1'})
                self.assertEqual(viewed.json()['data']['reading_status'], 'reading')
                marked = await client.post('/api/v1/papers/read', json={'paper_id': 'opaque/id:1'})
                self.assertEqual(marked.status_code, 200)
                states = await client.post('/api/v1/papers/read-status', json={'paper_ids': ['opaque/id:1', 'uncollected']})
                self.assertEqual(states.json()['data']['read_paper_ids'], ['opaque/id:1'])
                documents = await client.get('/api/v1/library/items')
                self.assertEqual(documents.json()['data']['items'][0]['reading_status'], 'read')
                reset = await client.put('/api/v1/collections/items/reading-status', json={**source, 'reading_status': 'want_to_read'})
                self.assertEqual(reset.status_code, 200)
                denied = await client.delete(f"/api/v1/collections/folders/{self.states['read']}")
                self.assertEqual(denied.status_code, 403)
                for folder_id in self.states.values():
                    denied_rename = await client.patch(f'/api/v1/collections/folders/{folder_id}', json={'name': '重命名尝试'})
                    self.assertEqual(denied_rename.status_code, 403)
                private = await client.post(f'/api/v1/private-papers?folder_id={self.a}', files={'file': ('upload.pdf', pdf_bytes(), 'application/pdf')})
                self.assertEqual(private.status_code, 200)
                private_id = str(private.json()['data']['id'])
                moved = await client.put('/api/v1/collections/items/folders', json={'source_type': 'private_upload', 'source_id': private_id, 'folder_ids': [self.b]})
                self.assertEqual(moved.status_code, 200)
                listed = await client.get(f'/api/v1/library/items?source_type=private_upload&folder_id={self.b}')
                self.assertEqual(str(listed.json()['data']['items'][0]['source_id']), private_id)
                forbidden = await client.put('/api/v1/collections/items/reading-status', json={'source_type': 'private_upload', 'source_id': private_id, 'reading_status': 'read'},
                                             headers={**headers, 'x-shenzhi-user-id': self.other})
                self.assertEqual(forbidden.status_code, 404)
                for body in ({**source, 'reading_status': 'done'}, {'source_type': 'unknown', 'source_id': 'id', 'reading_status': 'read'}):
                    invalid = await client.put('/api/v1/collections/items/reading-status', json=body)
                    self.assertEqual(invalid.status_code, 422)
                for method, path, body in [('GET', '/api/v1/library/items', None), ('PUT', '/api/v1/collections/items/folders', {**source, 'folder_ids': [self.a]}),
                                           ('PUT', '/api/v1/collections/items/reading-status', {**source, 'reading_status': 'read'})]:
                    anonymous = await client.request(method, path, json=body,
                        headers={**headers, 'x-shenzhi-user-id': '', 'x-shenzhi-anonymous-id': '00000000-0000-4000-8000-000000000001'})
                    self.assertEqual(anonymous.status_code, 401)
