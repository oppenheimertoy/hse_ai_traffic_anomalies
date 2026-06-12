from typing import Any

import httpx

from tap.logging import get_logger
from tap.settings import Settings

log = get_logger(__name__)


class MikroTikError(Exception):
    pass


def _flag(value: Any) -> bool:
    # RouterOS REST отдаёт булевы значения строками "true"/"yes"
    return str(value).lower() in {"true", "yes"}


class MikroTikClient:
    """Клиент RouterOS v7 REST API (/rest/...), basic auth.

    Требует включённого сервиса www-ssl (или www) и пользователя
    с policy read,write,rest-api."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        scheme = "https" if settings.mikrotik_use_tls else "http"
        self._configured = bool(settings.mikrotik_host)
        self._target_host = settings.mikrotik_flow_target_host
        self._target_port = settings.mikrotik_flow_target_port
        self._client = httpx.AsyncClient(
            base_url=f"{scheme}://{settings.mikrotik_host}/rest",
            auth=(settings.mikrotik_user, settings.mikrotik_password),
            verify=settings.mikrotik_verify_ssl,
            timeout=settings.mikrotik_timeout_s,
            transport=transport,
        )

    @property
    def configured(self) -> bool:
        return self._configured

    async def close(self) -> None:
        await self._client.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        json: dict[str, Any] | None = None,
    ) -> Any:
        try:
            res = await self._client.request(method, path, json=json)
        except httpx.HTTPError as exc:
            raise MikroTikError(f"router unreachable: {exc}") from exc  # noqa: TRY003
        if res.status_code >= 400:
            raise MikroTikError(f"routeros {res.status_code}: {res.text}")  # noqa: TRY003
        return res.json() if res.content else None

    async def list_interfaces(self) -> list[dict[str, Any]]:
        rows = await self._request("GET", "/interface")
        return [
            {
                "id": row[".id"],
                "name": row["name"],
                "type": row.get("type"),
                "running": _flag(row.get("running", "false")),
                "disabled": _flag(row.get("disabled", "false")),
                "comment": row.get("comment"),
            }
            for row in rows
        ]

    async def get_traffic_flow(self) -> dict[str, Any]:
        row = await self._request("GET", "/ip/traffic-flow")
        interfaces = row.get("interfaces", "")
        return {
            "enabled": _flag(row.get("enabled", "false")),
            "interfaces": [i for i in interfaces.split(",") if i],
        }

    async def set_traffic_flow(self, enabled: bool, interfaces: list[str]) -> None:
        payload: dict[str, Any] = {"enabled": "yes" if enabled else "no"}
        if interfaces:
            payload["interfaces"] = ",".join(interfaces)
        await self._request("POST", "/ip/traffic-flow/set", json=payload)
        log.info("traffic_flow_set", enabled=enabled, interfaces=interfaces)

    async def list_targets(self) -> list[dict[str, Any]]:
        return await self._request("GET", "/ip/traffic-flow/target")

    async def ensure_target(self) -> None:
        """Гарантирует IPFIX-target на goflow2 (host:port из настроек)."""
        if not self._target_host:
            raise MikroTikError("mikrotik_flow_target_host is not configured")  # noqa: TRY003
        targets = await self.list_targets()
        for t in targets:
            if (
                t.get("dst-address") == self._target_host
                and str(t.get("port")) == str(self._target_port)
            ):
                if t.get("disabled") and _flag(t["disabled"]):
                    await self._request(
                        "PATCH",
                        f"/ip/traffic-flow/target/{t['.id']}",
                        json={"disabled": "no"},
                    )
                return
        await self._request(
            "PUT",
            "/ip/traffic-flow/target",
            json={
                "dst-address": self._target_host,
                "port": str(self._target_port),
                "version": "ipfix",
            },
        )
        log.info(
            "traffic_flow_target_added",
            host=self._target_host,
            port=self._target_port,
        )
