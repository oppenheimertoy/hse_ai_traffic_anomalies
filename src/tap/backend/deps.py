from dataclasses import dataclass
from datetime import datetime

import asyncpg
import jwt as pyjwt
from fastapi import HTTPException, Request, Response

from tap.backend.auth.jwt import ACCESS, REFRESH, create_token, decode_token
from tap.backend.repo import tokens as tokens_repo
from tap.backend.repo import users as users_repo
from tap.settings import Settings


@dataclass(slots=True)
class CurrentUser:
    user_id: int
    tenant_id: str
    email: str
    created_at: datetime


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_pool(request: Request) -> asyncpg.Pool:
    return request.app.state.pool


def _bearer(value: str | None) -> str | None:
    if value is None:
        return None
    scheme, _, token = value.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    return token


async def _load_user(pool: asyncpg.Pool, user_id: int) -> CurrentUser:
    row = await users_repo.get_by_id(pool, user_id)
    if row is None:
        raise HTTPException(status_code=401, detail="user not found")
    return CurrentUser(
        user_id=row["user_id"],
        tenant_id=row["tenant_id"],
        email=row["email"],
        created_at=row["created_at"],
    )


async def _try_refresh(
    request: Request,
    response: Response,
    settings: Settings,
) -> int:
    """Выпускает новую пару токенов по Refresh-Token заголовку.

    Фронт повторяет упавший запрос с этим заголовком и забирает
    новые токены из X-Access-Token / X-Refresh-Token ответа."""
    refresh = _bearer(request.headers.get("refresh-token"))
    if refresh is None:
        raise HTTPException(status_code=401, detail="token expired")
    try:
        payload = decode_token(settings.jwt_secret, refresh, REFRESH)
    except pyjwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="invalid refresh token") from exc
    user_id = int(payload["sub"])
    tenant_id = payload["tenant_id"]
    response.headers["X-Access-Token"] = create_token(
        settings.jwt_secret, ACCESS, user_id, tenant_id, settings.jwt_access_ttl_s,
    )
    response.headers["X-Refresh-Token"] = create_token(
        settings.jwt_secret, REFRESH, user_id, tenant_id, settings.jwt_refresh_ttl_s,
    )
    return user_id


async def get_current_user(request: Request, response: Response) -> CurrentUser:
    token = _bearer(request.headers.get("authorization"))
    if token is None:
        raise HTTPException(status_code=401, detail="not authenticated")
    settings = get_settings(request)
    pool = get_pool(request)
    try:
        payload = decode_token(settings.jwt_secret, token, ACCESS)
        return await _load_user(pool, int(payload["sub"]))
    except pyjwt.ExpiredSignatureError:
        user_id = await _try_refresh(request, response, settings)
        return await _load_user(pool, user_id)
    except pyjwt.InvalidTokenError:
        # не JWT — возможно, opaque api-токен
        user_id = await tokens_repo.user_id_for_token(pool, token)
        if user_id is None:
            raise HTTPException(  # noqa: B904
                status_code=401, detail="invalid token",
            )
        return await _load_user(pool, user_id)
