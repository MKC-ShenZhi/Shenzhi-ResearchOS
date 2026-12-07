"""Safety gates for the opt-in annotation migration integration test only."""
from __future__ import annotations

import ipaddress
import os
import asyncio
from urllib.parse import urlsplit

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


TEST_DATABASE_ENV = 'SHENZHI_PAPER_ANNOTATION_MIGRATION_TEST_URL'


def validate_migration_test_url(url: str) -> str:
    value = url.strip()
    parsed = urlsplit(value)
    if parsed.scheme not in {'postgresql', 'postgresql+psycopg', 'postgresql+asyncpg'}:
        raise ValueError('migration test URL must use PostgreSQL')
    try:
        host = parsed.hostname or ''
        if host.lower() == 'localhost':
            loopback = True
        else:
            loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = False
    if not loopback:
        raise ValueError('migration test URL must target loopback')
    if not parsed.path.lstrip('/').endswith('_migration_test'):
        raise ValueError('migration test database name must end with _migration_test')
    return value


def explicit_migration_test_url() -> str | None:
    raw = os.getenv(TEST_DATABASE_ENV, '').strip()
    return validate_migration_test_url(raw) if raw else None


def assert_empty_migration_database(url: str) -> None:
    safe_url = validate_migration_test_url(url)
    async_url = safe_url.replace('postgresql://', 'postgresql+asyncpg://', 1)
    async def check() -> None:
        engine = create_async_engine(async_url, pool_pre_ping=True)
        try:
            async with engine.connect() as connection:
                result = await connection.execute(text("SELECT tablename FROM pg_catalog.pg_tables WHERE schemaname = 'public'"))
                if result.scalars().all():
                    raise ValueError('migration test database must contain no tables')
        finally:
            await engine.dispose()
    asyncio.run(check())
