import json
from typing import Any
from uuid import UUID

import asyncpg


async def create(
    pool: asyncpg.Pool,
    user_id: int,
    file_url: str,
) -> asyncpg.Record:
    return await pool.fetchrow(
        "INSERT INTO analyzed_files (user_id, file_url)"
        " VALUES ($1, $2)"
        " RETURNING id, user_id, file_url, status, result, error,"
        " created_at, updated_at",
        user_id,
        file_url,
    )


async def list_for_user(
    pool: asyncpg.Pool,
    user_id: int,
    ids: list[UUID] | None = None,
) -> list[asyncpg.Record]:
    if ids:
        return await pool.fetch(
            "SELECT id, user_id, file_url, status, result, error,"
            " created_at, updated_at"
            " FROM analyzed_files WHERE user_id = $1 AND id = ANY($2)"
            " ORDER BY created_at DESC",
            user_id,
            ids,
        )
    return await pool.fetch(
        "SELECT id, user_id, file_url, status, result, error,"
        " created_at, updated_at"
        " FROM analyzed_files WHERE user_id = $1"
        " ORDER BY created_at DESC LIMIT 100",
        user_id,
    )


def parse_result(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    if isinstance(value, str):
        return json.loads(value)
    return value
