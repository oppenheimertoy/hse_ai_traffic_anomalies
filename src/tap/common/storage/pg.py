import asyncpg

from tap.settings import Settings


async def create_pool(
    settings: Settings,
    min_size: int = 1,
    max_size: int = 5,
) -> asyncpg.Pool:
    return await asyncpg.create_pool(
        dsn=settings.postgres_dsn,
        min_size=min_size,
        max_size=max_size,
    )
