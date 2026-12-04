"""Opt-in 033 to 034 migration roundtrip on an isolated empty database."""

import asyncio
import importlib.util
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.services.library.paper_annotation_migration_test import (
    assert_empty_migration_database,
    validate_migration_test_url,
)


class PaperTranslationMigrationTests(unittest.TestCase):
    def test_provider_usage_revision_fits_alembic_version_column(self):
        migration_path = Path(__file__).resolve().parents[1] / 'migrations/versions/035_paper_translation_provider_usage.py'
        spec = importlib.util.spec_from_file_location('paper_translation_provider_usage_migration', migration_path)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        self.assertLessEqual(len(migration.revision), 32)

    def test_provider_qps_revision_fits_alembic_version_column(self):
        migration_path = Path(__file__).resolve().parents[1] / 'migrations/versions/036_provider_translation_qps_limit.py'
        spec = importlib.util.spec_from_file_location('provider_translation_qps_migration', migration_path)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        self.assertLessEqual(len(migration.revision), 32)

    def test_attempted_usage_upgrade_and_downgrade_preserves_existing_rows(self):
        raw_url = os.getenv('SHENZHI_PAPER_TRANSLATION_MIGRATION_TEST_URL', '').strip()
        if not raw_url:
            self.skipTest('SHENZHI_PAPER_TRANSLATION_MIGRATION_TEST_URL is not configured')
        url = validate_migration_test_url(raw_url)
        assert_empty_migration_database(url)
        backend = Path(__file__).resolve().parents[1]
        config = str(backend / 'alembic.ini')
        env = os.environ.copy()
        env['CHAT_DATABASE_URL'] = url
        subprocess.run(
            [sys.executable, '-m', 'alembic', '-c', config, 'upgrade', '033_paper_translation_rate_limit'],
            cwd=backend, env=env, check=True,
        )
        async_url = url.replace('postgresql://', 'postgresql+asyncpg://', 1)

        async def seed_and_check():
            engine = create_async_engine(async_url)
            try:
                async with engine.begin() as connection:
                    await connection.execute(text("""
                        INSERT INTO paper_translation_usage (id, user_id, characters, status)
                        VALUES ('migration-sentinel', 'migration-user', 100, 'succeeded')
                    """))
            finally:
                await engine.dispose()

        try:
            asyncio.run(seed_and_check())
            subprocess.run(
                [sys.executable, '-m', 'alembic', '-c', config, 'upgrade', '034_translation_attempt_usage'],
                cwd=backend, env=env, check=True,
            )
            async def verify_upgrade():
                engine = create_async_engine(async_url)
                try:
                    async with engine.begin() as connection:
                        row = (await connection.execute(text("""
                            SELECT attempted_characters, succeeded_characters, status FROM paper_translation_usage
                            WHERE id = 'migration-sentinel'
                        """))).one()
                        self.assertEqual((row.attempted_characters, row.succeeded_characters, row.status), (0, 0, 'succeeded'))
                        await connection.execute(text("""
                            INSERT INTO paper_translation_usage
                                (id, user_id, characters, attempted_characters, succeeded_characters, status)
                            VALUES ('attempted-sentinel', 'migration-user', 100, 25, 10, 'attempted')
                        """))
                finally:
                    await engine.dispose()
            asyncio.run(verify_upgrade())
            subprocess.run(
                [sys.executable, '-m', 'alembic', '-c', config, 'downgrade', '033_paper_translation_rate_limit'],
                cwd=backend, env=env, check=True,
            )
            async def verify_downgrade():
                engine = create_async_engine(async_url)
                try:
                    async with engine.begin() as connection:
                        row = (await connection.execute(text("""
                            SELECT characters, status FROM paper_translation_usage
                            WHERE id = 'attempted-sentinel'
                        """))).one()
                        self.assertEqual((row.characters, row.status), (100, 'succeeded'))
                        await connection.execute(text("""
                            UPDATE paper_translation_usage
                            SET created_at = now() - interval '2 days'
                            WHERE id IN ('migration-sentinel', 'attempted-sentinel')
                        """))
                finally:
                    await engine.dispose()
            asyncio.run(verify_downgrade())
            subprocess.run(
                [sys.executable, '-m', 'alembic', '-c', config, 'upgrade', 'head'],
                cwd=backend, env=env, check=True,
            )
            async def verify_global_retention():
                from app.core.database import dispose_engine
                from app.services.recommendation.maintenance import purge_expired

                try:
                    await purge_expired()
                    engine = create_async_engine(async_url)
                    try:
                        async with engine.connect() as connection:
                            count = await connection.scalar(text("""
                                SELECT count(*) FROM paper_translation_usage
                                WHERE id IN ('migration-sentinel', 'attempted-sentinel')
                            """))
                            self.assertEqual(count, 0)
                    finally:
                        await engine.dispose()
                finally:
                    await dispose_engine()
            with patch.dict(os.environ, {'CHAT_DATABASE_URL': url}):
                asyncio.run(verify_global_retention())
        finally:
            subprocess.run(
                [sys.executable, '-m', 'alembic', '-c', config, 'downgrade', '033_paper_translation_rate_limit'],
                cwd=backend, env=env, check=True,
            )


if __name__ == '__main__':
    unittest.main()
