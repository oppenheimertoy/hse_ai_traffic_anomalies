import httpx
import pytest
from aiokafka.errors import KafkaError
from fastapi import FastAPI

from tap.collector_api.routes.ingest import parse_records
from tap.collector_api.routes.ingest import router as ingest_router
from tap.settings import Settings

CONN_LINE = (
    b'{"ts":1591367999.3,"uid":"C1","id.orig_h":"192.168.4.76","id.orig_p":1,'
    b'"id.resp_h":"192.168.4.1","id.resp_p":53,"proto":"udp"}'
)


class FakeAuth:
    def __init__(self, sensors: dict[str, str]) -> None:
        self._sensors = sensors

    async def tenant_for_cn(self, sensor_cn: str) -> str | None:
        return self._sensors.get(sensor_cn)


class FakeProducer:
    def __init__(self, fail: Exception | None = None) -> None:
        self.sent: list[tuple[str, dict, str | None]] = []
        self._fail = fail

    async def send(self, topic: str, record: dict, key: str | None = None) -> None:
        if self._fail is not None:
            raise self._fail
        self.sent.append((topic, record, key))


def make_client(producer: FakeProducer) -> httpx.AsyncClient:
    app = FastAPI()
    app.include_router(ingest_router)
    app.state.settings = Settings()
    app.state.producer = producer
    app.state.auth = FakeAuth({"dev-sensor-01": "default"})
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://test")


AUTH_HEADERS = {
    "X-SSL-Client-Verify": "SUCCESS",
    "X-SSL-Client-CN": "dev-sensor-01",
}


def test_parse_records_ndjson() -> None:
    body = CONN_LINE + b"\n" + CONN_LINE + b"\n"
    assert len(parse_records(body)) == 2


def test_parse_records_json_array() -> None:
    body = b"[" + CONN_LINE + b"," + CONN_LINE + b"]"
    assert len(parse_records(body)) == 2


def test_parse_records_empty() -> None:
    assert parse_records(b"") == []
    assert parse_records(b"\n\n") == []


async def test_ingest_accepted() -> None:
    producer = FakeProducer()
    async with make_client(producer) as client:
        resp = await client.post(
            "/v1/ingest/zeek_conn",
            content=CONN_LINE + b"\n" + CONN_LINE,
            headers=AUTH_HEADERS,
        )
    assert resp.status_code == 202
    assert resp.json() == {"accepted": 2}
    assert len(producer.sent) == 2
    topic, envelope, key = producer.sent[0]
    assert topic == "flows.raw.v1"
    assert key == "default"
    assert envelope["source_type"] == "ZEEK_CONN"
    assert envelope["source_id"] == "dev-sensor-01"
    assert envelope["payload"][0] == "tap.v1.ZeekConn"


async def test_ingest_requires_client_cert() -> None:
    async with make_client(FakeProducer()) as client:
        resp = await client.post("/v1/ingest/zeek_conn", content=CONN_LINE)
    assert resp.status_code == 401


async def test_ingest_unknown_sensor() -> None:
    headers = {"X-SSL-Client-Verify": "SUCCESS", "X-SSL-Client-CN": "intruder"}
    async with make_client(FakeProducer()) as client:
        resp = await client.post(
            "/v1/ingest/zeek_conn",
            content=CONN_LINE,
            headers=headers,
        )
    assert resp.status_code == 403


async def test_ingest_invalid_payload() -> None:
    async with make_client(FakeProducer()) as client:
        resp = await client.post(
            "/v1/ingest/zeek_conn",
            content=b'{"ts": "not-a-record"}',
            headers=AUTH_HEADERS,
        )
    assert resp.status_code == 400


@pytest.mark.parametrize("exc", [KafkaError("broker down"), TimeoutError()])
async def test_ingest_backpressure(exc: Exception) -> None:
    async with make_client(FakeProducer(fail=exc)) as client:
        resp = await client.post(
            "/v1/ingest/zeek_conn",
            content=CONN_LINE,
            headers=AUTH_HEADERS,
        )
    assert resp.status_code == 503
    assert resp.headers["Retry-After"] == "5"


async def test_ingest_body_too_large() -> None:
    producer = FakeProducer()
    async with make_client(producer) as client:
        big = CONN_LINE * (6 * 1024 * 1024 // len(CONN_LINE))
        resp = await client.post(
            "/v1/ingest/zeek_conn",
            content=big,
            headers=AUTH_HEADERS,
        )
    assert resp.status_code == 413
    assert producer.sent == []
