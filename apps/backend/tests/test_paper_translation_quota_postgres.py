"""PostgreSQL quota concurrency test; requires an explicit disposable empty DB."""

import asyncio
import os
import unittest

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.database import dispose_engine, session_scope
from app.core.errors import BusinessError
from app.services.library.paper_annotation_migration_test import (
    validate_migration_test_url,
)
from app.services.paper_translation_quota import (
    reserve_translation_qps_slot,
    reserve_translation_provider_usage,
    settle_translation_provider_usage,
    reserve_translation_usage,
    settle_translation_usage,
)


TEST_DATABASE_ENV = 'SHENZHI_PAPER_TRANSLATION_QUOTA_TEST_URL'


async def assert_empty_test_database(url: str) -> None:
    async_url = url.replace('postgresql://', 'postgresql+asyncpg://', 1)
    engine = create_async_engine(async_url)
    try:
        async with engine.connect() as connection:
            tables = await connection.execute(text(
                "SELECT tablename FROM pg_catalog.pg_tables WHERE schemaname = 'public'"
            ))
            if tables.scalars().all():
                raise ValueError('quota test database must contain no tables')
    finally:
        await engine.dispose()


class PaperTranslationQuotaPostgresTests(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_reservations_settlement_and_global_qps(self):
        raw_url = os.getenv(TEST_DATABASE_ENV, '').strip()
        if not raw_url:
            self.skipTest(f'{TEST_DATABASE_ENV} is not configured')
        url = validate_migration_test_url(raw_url)
        await assert_empty_test_database(url)
        async_url = url.replace('postgresql://', 'postgresql+asyncpg://', 1)
        previous_database_url = os.environ.get('CHAT_DATABASE_URL')
        await dispose_engine()
        os.environ['CHAT_DATABASE_URL'] = url
        setup_engine = create_async_engine(async_url)
        try:
            async with setup_engine.begin() as connection:
                await connection.execute(text("""
                    CREATE TABLE paper_translation_usage (
                        id varchar(36) PRIMARY KEY,
                        user_id text NOT NULL,
                        characters integer NOT NULL,
                        attempted_characters integer NOT NULL DEFAULT 0,
                        succeeded_characters integer NOT NULL DEFAULT 0,
                        status varchar(16) NOT NULL,
                        created_at timestamptz NOT NULL DEFAULT now()
                    )
                """))
                await connection.execute(text("""
                    CREATE TABLE paper_translation_rate_limit (
                        id smallint PRIMARY KEY CHECK (id = 1),
                        next_allowed_at timestamptz NOT NULL
                    )
                """))
                await connection.execute(text(
                    'INSERT INTO paper_translation_rate_limit (id, next_allowed_at) VALUES (1, clock_timestamp())'
                ))
                await connection.execute(text("""
                    CREATE TABLE paper_translation_provider_qps_limit (
                        provider varchar(32) PRIMARY KEY,
                        next_allowed_at timestamptz NOT NULL
                    )
                """))
                await connection.execute(text("""
                    INSERT INTO paper_translation_provider_qps_limit (provider, next_allowed_at)
                    VALUES ('baidu', clock_timestamp()), ('youdao', clock_timestamp()), ('microsoft', clock_timestamp())
                """))
                await connection.execute(text("""
                    CREATE TABLE paper_translation_provider_usage (
                        id varchar(36) PRIMARY KEY,
                        provider varchar(32) NOT NULL,
                        billing_month date NOT NULL,
                        characters integer NOT NULL,
                        attempted_characters integer NOT NULL DEFAULT 0,
                        succeeded_characters integer NOT NULL DEFAULT 0,
                        status varchar(16) NOT NULL,
                        created_at timestamptz NOT NULL DEFAULT now()
                    )
                """))
                await connection.execute(text("""
                    CREATE TABLE paper_translation_provider_rate_usage (
                        id varchar(36) PRIMARY KEY,
                        provider varchar(32) NOT NULL,
                        characters integer NOT NULL,
                        created_at timestamptz NOT NULL
                    )
                """))

            outcomes = await asyncio.gather(*(
                reserve_translation_usage('quota-concurrency-user', 10, hourly_request_limit=3, daily_character_limit=100)
                for _ in range(10)
            ), return_exceptions=True)
            reservations = [value for value in outcomes if isinstance(value, str)]
            rejected = [value for value in outcomes if isinstance(value, BusinessError)]
            self.assertEqual(len(reservations), 3)
            self.assertEqual(len(rejected), 7)
            self.assertTrue(all(error.status == 429 for error in rejected))

            await settle_translation_usage(
                reservations[0], attempted_characters=10, succeeded_characters=6, succeeded=False,
            )
            async with session_scope() as session:
                row = (await session.execute(text("""
                    SELECT characters, attempted_characters, succeeded_characters, status
                    FROM paper_translation_usage WHERE id = :id
                """), {'id': reservations[0]})).one()
                self.assertEqual(tuple(row), (10, 10, 6, 'attempted'))
                await session.execute(text('DELETE FROM paper_translation_usage'))

            successful = await reserve_translation_usage(
                'quota-success-user', 5, hourly_request_limit=10, daily_character_limit=5,
            )
            await settle_translation_usage(
                successful, attempted_characters=5, succeeded_characters=5, succeeded=True,
            )
            with self.assertRaises(BusinessError) as caught:
                await reserve_translation_usage(
                    'quota-success-user', 1, hourly_request_limit=10, daily_character_limit=5,
                )
            self.assertEqual(caught.exception.status, 429)
            async with session_scope() as session:
                await session.execute(text('DELETE FROM paper_translation_usage'))

            provider_reservations = await asyncio.gather(*(
                reserve_translation_provider_usage('microsoft', 40, monthly_character_limit=100)
                for _ in range(5)
            ), return_exceptions=True)
            self.assertEqual(sum(isinstance(value, str) for value in provider_reservations), 2)
            self.assertEqual(sum(isinstance(value, BusinessError) for value in provider_reservations), 3)
            successful_provider_reservation = next(value for value in provider_reservations if isinstance(value, str))
            await settle_translation_provider_usage(
                successful_provider_reservation, attempted_characters=40,
                succeeded_characters=20, succeeded=False,
            )
            with self.assertRaises(BusinessError):
                await reserve_translation_provider_usage('microsoft', 21, monthly_character_limit=100)

            first_delay = await reserve_translation_qps_slot(
                provider='microsoft', characters=60, characters_per_minute=100,
                qps=2.0, max_queue_seconds=2.0,
            )
            other_provider_delay = await reserve_translation_qps_slot(
                provider='baidu', qps=2.0, max_queue_seconds=0.1,
            )
            self.assertLessEqual(other_provider_delay, 0.02)
            with self.assertRaises(BusinessError):
                await reserve_translation_qps_slot(
                    provider='microsoft', characters=50, characters_per_minute=100,
                    qps=2.0, max_queue_seconds=0.1,
                )
            async with session_scope() as session:
                await session.execute(text("""
                    UPDATE paper_translation_provider_rate_usage
                    SET created_at = clock_timestamp() - interval '59 seconds'
                    WHERE provider = 'microsoft'
                """))
            second_delay = await reserve_translation_qps_slot(
                provider='microsoft', characters=50, characters_per_minute=100,
                qps=2.0, max_queue_seconds=2.0,
            )
            self.assertLessEqual(first_delay, 0.02)
            self.assertGreaterEqual(second_delay, 1.0)
            self.assertLessEqual(second_delay, 1.2)
        finally:
            await dispose_engine()
            async with setup_engine.begin() as connection:
                await connection.execute(text('DROP TABLE IF EXISTS paper_translation_usage'))
                await connection.execute(text('DROP TABLE IF EXISTS paper_translation_rate_limit'))
                await connection.execute(text('DROP TABLE IF EXISTS paper_translation_provider_qps_limit'))
                await connection.execute(text('DROP TABLE IF EXISTS paper_translation_provider_usage'))
                await connection.execute(text('DROP TABLE IF EXISTS paper_translation_provider_rate_usage'))
            await setup_engine.dispose()
            if previous_database_url is None:
                os.environ.pop('CHAT_DATABASE_URL', None)
            else:
                os.environ['CHAT_DATABASE_URL'] = previous_database_url


if __name__ == '__main__':
    unittest.main()
