import asyncpg


async def get_by_email(pool: asyncpg.Pool, email: str) -> asyncpg.Record | None:
    return await pool.fetchrow(
        "SELECT user_id, tenant_id, email, password_hash, created_at"
        " FROM users WHERE email = $1",
        email,
    )


async def get_by_id(pool: asyncpg.Pool, user_id: int) -> asyncpg.Record | None:
    return await pool.fetchrow(
        "SELECT user_id, tenant_id, email, password_hash, created_at"
        " FROM users WHERE user_id = $1",
        user_id,
    )
