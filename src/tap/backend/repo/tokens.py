import secrets
from datetime import datetime

import asyncpg


async def list_for_user(pool: asyncpg.Pool, user_id: int) -> list[asyncpg.Record]:
    return await pool.fetch(
        "SELECT token_id, user_id, token, expires_at, created_at, revoked"
        " FROM api_tokens WHERE user_id = $1 AND NOT revoked"
        " ORDER BY created_at DESC",
        user_id,
    )


async def create(
    pool: asyncpg.Pool,
    user_id: int,
    expires_at: datetime,
) -> asyncpg.Record:
    token = secrets.token_urlsafe(32)
    return await pool.fetchrow(
        "INSERT INTO api_tokens (user_id, token, expires_at)"
        " VALUES ($1, $2, $3)"
        " RETURNING token_id, user_id, token, expires_at, created_at, revoked",
        user_id,
        token,
        expires_at,
    )


async def user_id_for_token(pool: asyncpg.Pool, token: str) -> int | None:
    return await pool.fetchval(
        "SELECT user_id FROM api_tokens"
        " WHERE token = $1 AND NOT revoked AND expires_at > now()",
        token,
    )
