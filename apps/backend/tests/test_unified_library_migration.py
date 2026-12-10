"""Exercise legacy data on a separately supplied EMPTY local migration database."""
import asyncio
import os
from pathlib import Path
import subprocess
import sys
import unittest

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

ROOT = Path(__file__).resolve().parents[1]
URL = os.getenv('SHENZHI_LIBRARY_MIGRATION_TEST_URL', '')


@unittest.skipUnless(URL, 'SHENZHI_LIBRARY_MIGRATION_TEST_URL not set')
class UnifiedLibraryMigrationTests(unittest.TestCase):
    def test_legacy_upgrade_constraints_and_guarded_roundtrip(self):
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

        def alembic(*args, success=True):
            result = subprocess.run([sys.executable, '-m', 'alembic', *args], cwd=ROOT,
                env={**os.environ, 'CHAT_DATABASE_URL': URL}, text=True, capture_output=True)
            output = result.stdout + result.stderr
            self.assertEqual(result.returncode == 0, success, output[-6000:])
            return output

        self.assertEqual(execute(lambda conn: conn.run_sync(lambda sync: inspect(sync).get_table_names())), [],
                         'Refusing to migrate an already populated database')
        alembic('upgrade', '037_merge_usage_translation')

        async def seed(conn):
            for owner, names in [('legacy-a', [('想读', True), ('在读', True), ('已读', True), ('项目', False), ('改名旧默认', True), ('未分类（迁移）', False)]),
                                 ('legacy-b', [('想读', False)])]:
                for name, default in names:
                    await conn.execute(text('INSERT INTO collection_folders(user_id, name, is_default) VALUES (:u, :n, :d)'),
                                       {'u': owner, 'n': name, 'd': default})
            await conn.execute(text("INSERT INTO collection_user_states(user_id) VALUES ('deleted-defaults')"))
            for name, paper in [('想读', 'conflict'), ('在读', 'conflict'), ('已读', 'conflict'), ('项目', 'explicit-read'),
                                ('项目', 'view-after-collect'), ('项目', 'view-before-collect'), ('改名旧默认', 'opaque/id:1'), ('未分类（迁移）', 'name-sentinel')]:
                await conn.execute(text("""INSERT INTO collection_items(folder_id, paper_id, created_at)
                    SELECT id, :paper, '2026-01-01' FROM collection_folders WHERE user_id = 'legacy-a' AND name = :name"""),
                    {'paper': paper, 'name': name})
            # Force recovery chunking while keeping the old per-folder 100 cap.
            await conn.execute(text("""INSERT INTO collection_items(folder_id, paper_id, created_at)
                SELECT f.id, 'want-' || n, '2026-01-01' FROM collection_folders f CROSS JOIN generate_series(1, 99) n
                WHERE f.user_id = 'legacy-a' AND f.name = '想读'"""))
            await conn.execute(text("""INSERT INTO collection_items(folder_id, paper_id, created_at)
                SELECT f.id, 'reading-' || n, '2026-01-01' FROM collection_folders f CROSS JOIN generate_series(1, 99) n
                WHERE f.user_id = 'legacy-a' AND f.name = '在读'"""))
            for paper, read in [('explicit-read', True), ('view-after-collect', False), ('history-only', True)]:
                await conn.execute(text("""INSERT INTO reading_history(user_id, paper_id, last_viewed_at, read_at)
                    VALUES ('legacy-a', :paper, '2026-02-01', CASE WHEN :read THEN '2026-02-02'::timestamptz ELSE NULL END)"""),
                    {'paper': paper, 'read': read})
            await conn.execute(text("INSERT INTO reading_history(user_id,paper_id,last_viewed_at) VALUES ('legacy-a','view-before-collect','2000-01-01')"))
            for owner, folder_owner, name in [('legacy-a', 'legacy-a', '在读'), ('legacy-a', 'legacy-a', '项目'),
                                               ('legacy-a', 'legacy-b', '想读')]:
                await conn.execute(text("""INSERT INTO private_papers(user_id, folder_id, filename, title, content, size_bytes)
                    SELECT :owner, id, 'legacy.pdf', 'Legacy PDF', :content, 9 FROM collection_folders
                    WHERE user_id = :folder_owner AND name = :name"""),
                    {'owner': owner, 'folder_owner': folder_owner, 'name': name, 'content': b'%PDF-test'})
            return await conn.scalar(text("SELECT id FROM collection_folders WHERE user_id = 'legacy-a' AND name = '项目'"))

        project_id = execute(seed)
        alembic('upgrade', 'head')

        async def validate(conn):
            columns = await conn.run_sync(lambda sync: {table: {col['name'] for col in inspect(sync).get_columns(table)}
                                                       for table in ['collection_items', 'private_papers', 'reading_history']})
            self.assertNotIn('paper_id', columns['collection_items'])
            self.assertNotIn('folder_id', columns['private_papers'])
            self.assertNotIn('read_at', columns['reading_history'])
            self.assertTrue({'source_type', 'source_id'} <= columns['collection_items'])
            self.assertEqual(await conn.scalar(text("SELECT count(*) FROM collection_folders WHERE user_id = 'deleted-defaults' AND system_key IS NOT NULL")), 3)
            self.assertEqual(await conn.scalar(text("SELECT count(*) FROM collection_folders WHERE user_id = 'legacy-b' AND system_key IS NOT NULL")), 3)
            self.assertEqual(await conn.scalar(text("SELECT is_default FROM collection_folders WHERE user_id = 'legacy-a' AND name = '改名旧默认'")), False)
            self.assertEqual(await conn.scalar(text("""SELECT count(*) FROM collection_items i JOIN collection_folders f ON i.folder_id = f.id
                WHERE i.source_id = 'history-only'""")), 0)
            for source_id, status in [('conflict', 'read'), ('explicit-read', 'read'), ('view-after-collect', 'reading'), ('view-before-collect', 'reading'), ('opaque/id:1', 'want_to_read')]:
                self.assertEqual(await conn.scalar(text("""SELECT f.system_key FROM collection_items i JOIN collection_folders f ON i.folder_id = f.id
                    WHERE f.user_id = 'legacy-a' AND i.source_type = 'platform' AND i.source_id = :id AND f.system_key IS NOT NULL"""), {'id': source_id}), status)
            self.assertEqual(await conn.scalar(text("""SELECT count(*) FROM collection_items WHERE folder_id = :id AND source_type = 'platform'
                AND source_id IN ('explicit-read', 'view-after-collect')"""), {'id': project_id}), 2)
            self.assertEqual(await conn.scalar(text("""SELECT count(*) FROM (SELECT i.source_type, i.source_id,
                count(*) FILTER (WHERE f.system_key IS NOT NULL) states, count(*) FILTER (WHERE f.system_key IS NULL) custom
                FROM collection_items i JOIN collection_folders f ON i.folder_id = f.id GROUP BY f.user_id, i.source_type, i.source_id
                HAVING count(*) FILTER (WHERE f.system_key IS NOT NULL) != 1 OR count(*) FILTER (WHERE f.system_key IS NULL) < 1) bad""")), 0)
            self.assertEqual(await conn.scalar(text("""SELECT max(n) FROM (SELECT count(*) n FROM collection_items i JOIN collection_folders f ON f.id = i.folder_id
                WHERE f.name LIKE '未分类（迁移%' GROUP BY f.id) counts""")), 100)
            self.assertEqual(list(await conn.scalars(text('SELECT content FROM private_papers ORDER BY id'))), [b'%PDF-test'] * 3)
            self.assertEqual(await conn.scalar(text("""SELECT count(*) FROM collection_items i JOIN collection_folders f ON f.id = i.folder_id
                WHERE i.source_type = 'private_upload' AND f.user_id != 'legacy-a'""")), 0)
            # Model constraints, not just service validation, reject bad sources
            # and duplicate system keys / same-folder source memberships.
            for statement in [
                "INSERT INTO collection_folders(user_id,name,is_default,system_key) VALUES ('legacy-a','duplicate',true,'read')",
                "INSERT INTO collection_folders(user_id,name,is_default,system_key) VALUES ('legacy-a','invalid',false,'read')",
                f"INSERT INTO collection_items(folder_id,source_type,source_id) VALUES ({project_id},'unknown','x')",
                f"INSERT INTO collection_items(folder_id,source_type,source_id) VALUES ({project_id},'private_upload','01')",
                f"INSERT INTO collection_items(folder_id,source_type,source_id) VALUES ({project_id},'platform','explicit-read')",
            ]:
                with self.assertRaises(Exception):
                    async with conn.begin_nested():
                        await conn.execute(text(statement))
        execute(validate)
        self.assertIn('old schema cannot preserve private PDF reading states', alembic('downgrade', '037_merge_usage_translation', success=False))

        async def reset_private_state(conn):
            await conn.execute(text("""UPDATE collection_items i SET folder_id = target.id FROM collection_folders old, collection_folders target
                WHERE i.folder_id = old.id AND old.system_key IN ('reading','read') AND i.source_type = 'private_upload'
                AND target.user_id = old.user_id AND target.system_key = 'want_to_read'"""))
        execute(reset_private_state)
        alembic('downgrade', '037_merge_usage_translation')
        self.assertEqual(execute(lambda conn: conn.scalar(text('SELECT count(*) FROM private_papers WHERE folder_id IS NOT NULL'))), 3)
        self.assertEqual(execute(lambda conn: conn.scalar(text("SELECT read_at IS NOT NULL FROM reading_history WHERE paper_id = 'explicit-read'"))), True)
        alembic('upgrade', 'head')
        config = Config(str(ROOT / 'alembic.ini'))
        config.set_main_option('script_location', str(ROOT / 'migrations'))
        expected_heads = set(ScriptDirectory.from_config(config).get_heads())
        current_heads = execute(lambda conn: conn.run_sync(lambda sync: MigrationContext.configure(sync).get_current_heads()))
        self.assertEqual(set(current_heads), expected_heads)
        columns = execute(lambda conn: conn.run_sync(lambda sync: {column['name'] for column in inspect(sync).get_columns('collection_items')}))
        self.assertTrue({'source_type', 'source_id'} <= columns)
        self.assertEqual(execute(lambda conn: conn.scalar(text('SELECT count(*) FROM private_papers'))), 3)
