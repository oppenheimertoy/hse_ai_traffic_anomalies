import asyncio

import asyncpg
import maxminddb
from cachetools import TTLCache

from tap.common.models.ocsf import NetworkActivity
from tap.settings import Settings


class AssetEnricher:
    """Обогащение endpoint'ов ролью/зоной из таблицы assets и geoip-страной."""

    def __init__(self, pool: asyncpg.Pool, settings: Settings) -> None:
        self._pool = pool
        self._cache: TTLCache = TTLCache(
            maxsize=100_000,
            ttl=settings.asset_cache_ttl_s,
        )
        self._geoip = (
            maxminddb.open_database(str(settings.geoip_mmdb_path))
            if settings.geoip_mmdb_path
            else None
        )

    async def _asset(self, tenant_id: str, ip: str) -> tuple[str | None, str | None]:
        key = (tenant_id, ip)
        if key in self._cache:
            return self._cache[key]
        row = await self._pool.fetchrow(
            "SELECT role, network_zone FROM assets"
            " WHERE tenant_id = $1 AND host_ip = $2",
            tenant_id,
            ip,
        )
        result = (row["role"], row["network_zone"]) if row else (None, None)
        self._cache[key] = result
        return result

    def _country(self, ip: str) -> str | None:
        if self._geoip is None:
            return None
        try:
            geo = self._geoip.get(ip)
        except ValueError:
            return None
        if isinstance(geo, dict):
            return geo.get("country", {}).get("iso_code")
        return None

    async def enrich(self, event: NetworkActivity) -> None:
        for endpoint in (event.src_endpoint, event.dst_endpoint):
            if endpoint.is_local:
                role, zone = await self._asset(event.tenant_id, endpoint.ip)
                endpoint.asset_role = role
                endpoint.network_zone = zone
            else:
                endpoint.country = self._country(endpoint.ip)

    async def close(self) -> None:
        if self._geoip is not None:
            await asyncio.to_thread(self._geoip.close)
