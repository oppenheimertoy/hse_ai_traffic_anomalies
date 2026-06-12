import json

import httpx
import pytest

from tap.backend.mikrotik.client import MikroTikClient, MikroTikError
from tap.settings import Settings


def make_settings() -> Settings:
    return Settings(
        mikrotik_host="192.168.88.1",
        mikrotik_user="tap",
        mikrotik_password="pw",  # noqa: S106
        mikrotik_flow_target_host="192.168.88.10",
    )


def make_client(handler: callable) -> MikroTikClient:
    return MikroTikClient(make_settings(), transport=httpx.MockTransport(handler))


async def test_list_interfaces_parses_flags() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/rest/interface"
        return httpx.Response(
            200,
            json=[
                {".id": "*1", "name": "bridge", "type": "bridge", "running": "true"},
                {".id": "*2", "name": "ether5", "disabled": "true"},
            ],
        )

    client = make_client(handler)
    rows = await client.list_interfaces()
    assert rows[0]["name"] == "bridge"
    assert rows[0]["running"] is True
    assert rows[0]["disabled"] is False
    assert rows[1]["disabled"] is True


async def test_get_traffic_flow_splits_interfaces() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"enabled": "true", "interfaces": "bridge,ether1"},
        )

    state = await make_client(handler).get_traffic_flow()
    assert state == {"enabled": True, "interfaces": ["bridge", "ether1"]}


async def test_set_traffic_flow_sends_yes_no() -> None:
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200)

    await make_client(handler).set_traffic_flow(True, ["bridge"])
    assert sent == [{"enabled": "yes", "interfaces": "bridge"}]


async def test_ensure_target_creates_when_missing() -> None:
    requests: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append((request.method, request.url.path))
        if request.method == "GET":
            return httpx.Response(200, json=[])
        body = json.loads(request.content)
        assert body["dst-address"] == "192.168.88.10"
        assert body["version"] == "ipfix"
        return httpx.Response(201, json={})

    await make_client(handler).ensure_target()
    assert ("PUT", "/rest/ip/traffic-flow/target") in requests


async def test_ensure_target_enables_disabled() -> None:
    patched: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(
                200,
                json=[
                    {
                        ".id": "*A",
                        "dst-address": "192.168.88.10",
                        "port": "2055",
                        "disabled": "true",
                    },
                ],
            )
        patched.append(request.url.path)
        return httpx.Response(200, json={})

    await make_client(handler).ensure_target()
    assert patched == ["/rest/ip/traffic-flow/target/*A"]


async def test_ensure_target_noop_when_present() -> None:
    methods: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        methods.append(request.method)
        return httpx.Response(
            200,
            json=[{".id": "*A", "dst-address": "192.168.88.10", "port": "2055"}],
        )

    await make_client(handler).ensure_target()
    assert methods == ["GET"]


async def test_error_status_raises() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="unauthorized")

    with pytest.raises(MikroTikError, match="401"):
        await make_client(handler).list_interfaces()


def test_unconfigured_without_host() -> None:
    client = MikroTikClient(Settings(mikrotik_host=""))
    assert client.configured is False
