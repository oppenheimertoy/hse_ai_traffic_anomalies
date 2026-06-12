import time
from typing import Any

import jwt

ACCESS = "access"
REFRESH = "refresh"


def create_token(
    secret: str,
    kind: str,
    user_id: int,
    tenant_id: str,
    ttl_s: int,
    now: float | None = None,
) -> str:
    issued = now if now is not None else time.time()
    payload = {
        "sub": str(user_id),
        "tenant_id": tenant_id,
        "kind": kind,
        "iat": int(issued),
        "exp": int(issued) + ttl_s,
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def decode_token(secret: str, token: str, kind: str) -> dict[str, Any]:
    """Бросает jwt.InvalidTokenError (в т.ч. ExpiredSignatureError)."""
    payload = jwt.decode(token, secret, algorithms=["HS256"])
    if payload.get("kind") != kind:
        raise jwt.InvalidTokenError(f"expected {kind} token")  # noqa: TRY003
    return payload
