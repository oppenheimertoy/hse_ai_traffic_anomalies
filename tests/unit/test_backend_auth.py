import time
from datetime import UTC, datetime

import httpx
import jwt as pyjwt
import pytest
from fastapi import Depends, FastAPI

from tap.backend import deps
from tap.backend.auth.jwt import ACCESS, REFRESH, create_token, decode_token
from tap.backend.auth.passwords import hash_password, verify_password
from tap.settings import Settings

SECRET = "test-secret"  # noqa: S105


def test_jwt_roundtrip() -> None:
    token = create_token(SECRET, ACCESS, 7, "default", ttl_s=60)
    payload = decode_token(SECRET, token, ACCESS)
    assert payload["sub"] == "7"
    assert payload["tenant_id"] == "default"
    assert payload["kind"] == ACCESS


def test_jwt_wrong_kind() -> None:
    token = create_token(SECRET, REFRESH, 7, "default", ttl_s=60)
    with pytest.raises(pyjwt.InvalidTokenError):
        decode_token(SECRET, token, ACCESS)


def test_jwt_expired() -> None:
    token = create_token(SECRET, ACCESS, 7, "default", ttl_s=10, now=time.time() - 60)
    with pytest.raises(pyjwt.ExpiredSignatureError):
        decode_token(SECRET, token, ACCESS)


def test_password_hash_verify() -> None:
    digest = hash_password("s3cret")
    assert verify_password("s3cret", digest)
    assert not verify_password("wrong", digest)


USER_ROW = {
    "user_id": 7,
    "tenant_id": "default",
    "email": "admin@tap.local",
    "created_at": datetime(2026, 1, 1, tzinfo=UTC),
}


def make_client(monkeypatch: pytest.MonkeyPatch) -> httpx.AsyncClient:
    async def fake_get_by_id(_pool: object, user_id: int) -> dict | None:
        return USER_ROW if user_id == 7 else None

    async def fake_user_id_for_token(_pool: object, token: str) -> int | None:
        return 7 if token == "opaque-token" else None  # noqa: S105

    monkeypatch.setattr(deps.users_repo, "get_by_id", fake_get_by_id)
    monkeypatch.setattr(
        deps.tokens_repo, "user_id_for_token", fake_user_id_for_token,
    )

    app = FastAPI()

    @app.get("/me")
    async def me(user: deps.CurrentUser = Depends(deps.get_current_user)) -> dict:  # noqa: B008
        return {"email": user.email}

    app.state.settings = Settings(jwt_secret=SECRET)
    app.state.pool = object()
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://test")


async def test_no_token_unauthorized(monkeypatch: pytest.MonkeyPatch) -> None:
    async with make_client(monkeypatch) as client:
        resp = await client.get("/me")
    assert resp.status_code == 401


async def test_valid_access_token(monkeypatch: pytest.MonkeyPatch) -> None:
    token = create_token(SECRET, ACCESS, 7, "default", ttl_s=60)
    async with make_client(monkeypatch) as client:
        resp = await client.get("/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json() == {"email": "admin@tap.local"}


async def test_expired_access_with_refresh(monkeypatch: pytest.MonkeyPatch) -> None:
    expired = create_token(SECRET, ACCESS, 7, "default", ttl_s=10, now=time.time() - 60)
    refresh = create_token(SECRET, REFRESH, 7, "default", ttl_s=3600)
    async with make_client(monkeypatch) as client:
        resp = await client.get(
            "/me",
            headers={
                "Authorization": f"Bearer {expired}",
                "Refresh-Token": f"Bearer {refresh}",
            },
        )
    assert resp.status_code == 200
    new_access = resp.headers["X-Access-Token"]
    assert decode_token(SECRET, new_access, ACCESS)["sub"] == "7"
    assert "X-Refresh-Token" in resp.headers


async def test_expired_access_without_refresh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expired = create_token(SECRET, ACCESS, 7, "default", ttl_s=10, now=time.time() - 60)
    async with make_client(monkeypatch) as client:
        resp = await client.get("/me", headers={"Authorization": f"Bearer {expired}"})
    assert resp.status_code == 401


async def test_opaque_api_token(monkeypatch: pytest.MonkeyPatch) -> None:
    async with make_client(monkeypatch) as client:
        resp = await client.get(
            "/me", headers={"Authorization": "Bearer opaque-token"},
        )
    assert resp.status_code == 200


async def test_unknown_token(monkeypatch: pytest.MonkeyPatch) -> None:
    async with make_client(monkeypatch) as client:
        resp = await client.get("/me", headers={"Authorization": "Bearer garbage"})
    assert resp.status_code == 401
