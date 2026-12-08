"""Opt-in destructive migration check; always targets a dedicated empty DB."""
import os
import asyncio
import subprocess
import sys
import unittest
from pathlib import Path

from app.services.library.paper_annotation_migration_test import (
    TEST_DATABASE_ENV,
    assert_empty_migration_database,
    explicit_migration_test_url,
)


class PaperAnnotationMigrationIntegrationTests(unittest.TestCase):
    def test_upgrade_schema_and_downgrade_on_explicit_empty_isolated_database(self):
        url = explicit_migration_test_url()
        if not url:
            self.skipTest(f'{TEST_DATABASE_ENV} is not configured')
        assert_empty_migration_database(url)
        root = Path(__file__).resolve().parents[1]
        env = os.environ.copy()
        env['CHAT_DATABASE_URL'] = url
        env.pop('SHENZHI_PAPER_ANNOTATION_MIGRATION_TEST_URL', None)
        config = str(root / 'alembic.ini')
        subprocess.run(
            [sys.executable, '-m', 'alembic', '-c', config, 'upgrade', '031_paper_annotations'],
            cwd=root, env=env, check=True,
        )
        try:
            from sqlalchemy import inspect
            from sqlalchemy.ext.asyncio import create_async_engine
            async_url = url.replace('postgresql://', 'postgresql+asyncpg://', 1)
            async def check_schema():
                engine = create_async_engine(async_url)
                try:
                    async with engine.connect() as connection:
                        def inspect_schema(sync_connection):
                            inspector = inspect(sync_connection)
                            self.assertIn('paper_annotations', inspector.get_table_names())
                            checks = {item['name'] for item in inspector.get_check_constraints('paper_annotations')}
                            self.assertIn('ck_paper_annotations_kind', checks)
                            self.assertIn('ck_paper_annotations_color', checks)
                        await connection.run_sync(inspect_schema)
                finally:
                    await engine.dispose()
            asyncio.run(check_schema())
        finally:
            subprocess.run(
                [sys.executable, '-m', 'alembic', '-c', config, 'downgrade', '030_merge_billing_message'],
                cwd=root, env=env, check=True,
            )


if __name__ == '__main__':
    unittest.main()
