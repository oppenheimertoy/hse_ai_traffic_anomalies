import asyncpg
from cachetools import TTLCache
from fastapi import HTTPException, Request

from tap.settings import Settings


class SensorAuth:
    """Аутентификация edge-сенсоров: mTLS терминируется на nginx,
    доверяем заголовкам X-SSL-Client-Verify / X-SSL-Client-CN."""

    def __init__(self, pool: asyncpg.Pool, settings: Settings) -> None:
        self._pool = pool
        self._cache: TTLCache = TTLCache(
            maxsize=10_000,
            ttl=settings.sensor_cache_ttl_s,
        )

    async def tenant_for_cn(self, sensor_cn: str) -> str | None:
        if sensor_cn in self._cache:
            return self._cache[sensor_cn]
        tenant_id = await self._pool.fetchval(
            "SELECT tenant_id FROM sensors"
            " WHERE sensor_cn = $1 AND kind = 'zeek' AND enabled",
            sensor_cn,
        )
        self._cache[sensor_cn] = tenant_id
        return tenant_id


async def authenticate(request: Request) -> tuple[str, str]:
    """Возвращает (tenant_id, sensor_cn) или бросает 401/403."""
    if request.headers.get("x-ssl-client-verify") != "SUCCESS":
        raise HTTPException(status_code=401, detail="client certificate required")
    sensor_cn = request.headers.get("x-ssl-client-cn")
    if not sensor_cn:
        raise HTTPException(status_code=401, detail="client CN missing")
    auth: SensorAuth = request.app.state.auth
    tenant_id = await auth.tenant_for_cn(sensor_cn)
    if tenant_id is None:
        raise HTTPException(status_code=403, detail="unknown sensor")
    return tenant_id, sensor_cn
