from typing import Annotated

import asyncpg
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm

from tap.backend.auth.jwt import ACCESS, REFRESH, create_token
from tap.backend.auth.passwords import verify_password_async
from tap.backend.deps import get_pool, get_settings
from tap.backend.repo import users as users_repo
from tap.backend.schemas import TokenPair
from tap.settings import Settings

router = APIRouter(tags=["auth"])


@router.post("/auth/token/")
async def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    pool: Annotated[asyncpg.Pool, Depends(get_pool)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenPair:
    # username в форме — это email
    row = await users_repo.get_by_email(pool, form.username)
    if row is None or not await verify_password_async(
        form.password, row["password_hash"],
    ):
        raise HTTPException(status_code=401, detail="invalid credentials")
    return TokenPair(
        access_token=create_token(
            settings.jwt_secret,
            ACCESS,
            row["user_id"],
            row["tenant_id"],
            settings.jwt_access_ttl_s,
        ),
        refresh_token=create_token(
            settings.jwt_secret,
            REFRESH,
            row["user_id"],
            row["tenant_id"],
            settings.jwt_refresh_ttl_s,
        ),
    )
