"""Roundtrip the additive appearance migration in an explicitly supplied empty DB."""
import asyncio
import os
from pathlib import Path
import subprocess
import sys
import unittest

from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.exc import IntegrityError

ROOT = Path(__file__).resolve().parents[1]
URL = os.getenv('SHENZHI_FOLDER_APPEARANCE_MIGRATION_TEST_URL', '')


@unittest.skipUnless(URL, 'SHENZHI_FOLDER_APPEARANCE_MIGRATION_TEST_URL not set')
class FolderAppearanceMigrationTests(unittest.TestCase):
    def test_existing_folders_default_to_null_and_roundtrip_preserves_library(self):
        url = make_url(URL)
        self.assertIn(url.host, ('127.0.0.1', 'localhost', '::1'))
        self.assertTrue((url.database or '').endswith('_migration_test'))

        async def run(callback):
            engine = create_async_engine(url.set(drivername='postgresql+asyncpg'))
            try:
                async with engine.begin() as connection:
                    return await callback(connection)
            finally:
                await engine.dispose()

        def execute(callback):
            return asyncio.run(run(callback))

        def alembic(*args):
            result = subprocess.run([sys.executable, '-m', 'alembic', *args], cwd=ROOT,
                env={**os.environ, 'CHAT_DATABASE_URL': URL}, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, (result.stdout + result.stderr)[-4000:])

        self.assertEqual(execute(lambda conn: conn.run_sync(lambda sync: inspect(sync).get_table_names())), [],
                         'Refusing to migrate an already populated database')
        alembic('upgrade', '038_unified_library')

        async def seed(conn):
            await conn.execute(text("""INSERT INTO collection_folders(user_id, name, is_default, system_key)
                VALUES ('appearance-user', '项目', false, NULL), ('appearance-user', '想读', true, 'want_to_read')"""))
            await conn.execute(text("""INSERT INTO collection_items(folder_id, source_type, source_id)
                SELECT id, 'platform', 'paper:1' FROM collection_folders WHERE user_id = 'appearance-user'"""))
        execute(seed)
        alembic('upgrade', '039_folder_appearance')

        async def verify(conn):
            rows = (await conn.execute(text('SELECT icon_key, color_key FROM collection_folders'))).all()
            self.assertEqual(rows, [(None, None), (None, None)])
            await conn.execute(text("UPDATE collection_folders SET icon_key = 'brain', color_key = 'purple' WHERE NOT is_default"))
            self.assertEqual(await conn.scalar(text('SELECT count(*) FROM collection_items')), 2)
            with self.assertRaises(IntegrityError):
                async with conn.begin_nested():
                    await conn.execute(text("UPDATE collection_folders SET color_key = 'red' WHERE is_default"))
        execute(verify)
        alembic('downgrade', '038_unified_library')

        async def verify_downgrade(conn):
            columns = await conn.run_sync(lambda sync: {column['name'] for column in inspect(sync).get_columns('collection_folders')})
            self.assertNotIn('icon_key', columns)
            self.assertNotIn('color_key', columns)
            self.assertEqual(await conn.scalar(text('SELECT count(*) FROM collection_items')), 2)
        execute(verify_downgrade)
        alembic('upgrade', '039_folder_appearance')
