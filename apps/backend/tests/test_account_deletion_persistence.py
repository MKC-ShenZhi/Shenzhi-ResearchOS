"""Live PostgreSQL acceptance for complete, isolated, idempotent account cleanup."""

import os
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, text

from app.core.database import session_scope
from app.models.agent_session import AgentSessionRow
from app.models.agent_upload import AgentUploadRow
from app.models.collections import CollectionFolderRow, CollectionItemRow, CollectionUserStateRow
from app.models.profile import UserProfileRow
from app.models.reading_history import ReadingHistoryRow
from app.models.settings import UserSettingsRow
from app.services.user.account_deletion import AccountDeletionService


@unittest.skipUnless(os.getenv('CHAT_DATABASE_URL'), 'CHAT_DATABASE_URL not set')
class AccountDeletionPersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.core.database import dispose_engine

        await dispose_engine()

    async def asyncTearDown(self):
        from app.core.database import dispose_engine

        await dispose_engine()

    async def test_deletes_all_target_data_preserves_other_user_and_is_idempotent(self):
        target_user = f'delete-test-{uuid.uuid4()}'
        other_user = f'keep-test-{uuid.uuid4()}'
        target_session_id = str(uuid.uuid4())
        other_session_id = str(uuid.uuid4())
        target_upload_id = uuid.uuid4()
        other_upload_id = uuid.uuid4()

        async with session_scope() as db:
            db.add_all([
                UserProfileRow(user_id=target_user, avatar_key='avatar-01'),
                UserProfileRow(user_id=other_user, avatar_key='avatar-01'),
                UserSettingsRow(user_id=target_user),
                UserSettingsRow(user_id=other_user),
                CollectionUserStateRow(user_id=target_user),
                CollectionUserStateRow(user_id=other_user),
                ReadingHistoryRow(user_id=target_user, paper_id='paper-a'),
                ReadingHistoryRow(user_id=other_user, paper_id='paper-b'),
                AgentSessionRow(id=target_session_id, owner=f'user:{target_user}', title='delete', settings={}),
                AgentSessionRow(id=other_session_id, owner=f'user:{other_user}', title='keep', settings={}),
                AgentUploadRow(id=target_upload_id, owner=f'user:{target_user}',
                               filename='target.md', text='delete', original_length=6,
                               final_length=6, truncated=False,
                               expires_at=datetime.now(timezone.utc) + timedelta(hours=1)),
                AgentUploadRow(id=other_upload_id, owner=f'user:{other_user}',
                               filename='other.md', text='keep', original_length=4,
                               final_length=4, truncated=False,
                               expires_at=datetime.now(timezone.utc) + timedelta(hours=1)),
            ])
            await db.execute(text("""
                INSERT INTO paper_translation_usage (id, user_id, characters, status)
                VALUES (:id, :user_id, 12, 'succeeded')
            """), {'id': str(uuid.uuid4()), 'user_id': target_user})
            await db.execute(text("""
                INSERT INTO paper_translation_usage (id, user_id, characters, status)
                VALUES (:id, :user_id, 16, 'succeeded')
            """), {'id': str(uuid.uuid4()), 'user_id': other_user})
            target_folder = CollectionFolderRow(user_id=target_user, name='target')
            other_folder = CollectionFolderRow(user_id=other_user, name='other')
            db.add_all([target_folder, other_folder])
            await db.flush()
            db.add_all([
                CollectionItemRow(folder_id=target_folder.id, source_type='platform', source_id='paper-a'),
                CollectionItemRow(folder_id=other_folder.id, source_type='platform', source_id='paper-b'),
            ])

        target_folder_id = target_folder.id
        other_folder_id = other_folder.id

        try:
            result = await AccountDeletionService().delete_all_for_user(target_user)
            self.assertEqual(result.paper_translation_usage_deleted, 1)
            self.assertEqual((result.profiles_deleted, result.settings_deleted, result.agent_sessions_deleted), (1, 1, 1))

            async with session_scope() as db:
                self.assertIsNone(await db.get(UserProfileRow, target_user))
                self.assertIsNone(await db.get(UserSettingsRow, target_user))
                self.assertIsNone(await db.get(AgentSessionRow, target_session_id))
                self.assertIsNone(await db.get(AgentUploadRow, target_upload_id))
                self.assertIsNotNone(await db.get(AgentUploadRow, other_upload_id))
                self.assertIsNone(await db.get(CollectionUserStateRow, target_user))
                self.assertIsNone(await db.get(CollectionFolderRow, target_folder_id))
                self.assertEqual(len((await db.scalars(select(CollectionItemRow).where(CollectionItemRow.folder_id == target_folder_id))).all()), 0)
                self.assertIsNotNone(await db.get(CollectionUserStateRow, other_user))
                self.assertIsNotNone(await db.get(CollectionFolderRow, other_folder_id))
                self.assertEqual(len((await db.scalars(select(ReadingHistoryRow).where(ReadingHistoryRow.user_id == target_user))).all()), 0)
                self.assertEqual(len((await db.scalars(select(ReadingHistoryRow).where(ReadingHistoryRow.user_id == other_user))).all()), 1)
                self.assertEqual((await db.execute(text(
                    'SELECT count(*) FROM paper_translation_usage WHERE user_id = :user_id'
                ), {'user_id': target_user})).scalar_one(), 0)
                self.assertEqual((await db.execute(text(
                    'SELECT count(*) FROM paper_translation_usage WHERE user_id = :user_id'
                ), {'user_id': other_user})).scalar_one(), 1)
                self.assertIsNotNone(await db.get(UserProfileRow, other_user))
                self.assertIsNotNone(await db.get(UserSettingsRow, other_user))
                self.assertIsNotNone(await db.get(AgentSessionRow, other_session_id))

            repeated = await AccountDeletionService().delete_all_for_user(target_user)
            self.assertEqual((repeated.profiles_deleted, repeated.settings_deleted, repeated.agent_sessions_deleted), (0, 0, 0))
        finally:
            async with session_scope() as db:
                for model, key in (
                    (AgentUploadRow, other_upload_id),
                    (AgentSessionRow, target_session_id),
                    (AgentSessionRow, other_session_id),
                    (UserProfileRow, target_user),
                    (UserProfileRow, other_user),
                    (UserSettingsRow, target_user),
                    (UserSettingsRow, other_user),
                    (CollectionUserStateRow, other_user),
                    (CollectionFolderRow, other_folder_id),
                ):
                    row = await db.get(model, key)
                    if row is not None:
                        await db.delete(row)
                for row in (await db.scalars(select(ReadingHistoryRow).where(ReadingHistoryRow.user_id == other_user))).all():
                    await db.delete(row)
                await db.execute(text('DELETE FROM paper_translation_usage WHERE user_id IN (:target, :other)'), {'target': target_user, 'other': other_user})


if __name__ == '__main__':
    unittest.main()
