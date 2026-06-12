from typing import Annotated

import asyncpg
from fastapi import APIRouter, Depends

from tap.backend.deps import CurrentUser, get_current_user, get_pool
from tap.backend.repo import tokens as tokens_repo
from tap.backend.schemas import ApiTokenCreate, ApiTokenOut, UserOut

router = APIRouter(tags=["users"])


def _token_out(row: asyncpg.Record) -> ApiTokenOut:
    return ApiTokenOut(
        id=str(row["token_id"]),
        user_id=str(row["user_id"]),
        token=row["token"],
        expires_at=row["expires_at"],
        expired_at=row["expires_at"],
        created_at=row["created_at"],
        updated_at=row["created_at"],
    )


@router.get("/users/me")
async def me(user: Annotated[CurrentUser, Depends(get_current_user)]) -> UserOut:
    return UserOut(
        id=str(user.user_id),
        username=user.email,
        created_at=user.created_at,
        updated_at=user.created_at,
    )


@router.get("/users/tokens")
async def list_tokens(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    pool: Annotated[asyncpg.Pool, Depends(get_pool)],
) -> list[ApiTokenOut]:
    rows = await tokens_repo.list_for_user(pool, user.user_id)
    return [_token_out(row) for row in rows]


@router.post("/users/tokens")
async def create_token(
    body: ApiTokenCreate,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    pool: Annotated[asyncpg.Pool, Depends(get_pool)],
) -> ApiTokenOut:
    row = await tokens_repo.create(pool, user.user_id, body.expires_at)
    return _token_out(row)
