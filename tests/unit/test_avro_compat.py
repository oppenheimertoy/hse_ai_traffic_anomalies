import io
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import fastavro

from tap.common.avro.registry import load_schema
from tap.common.models.ocsf import Endpoint, Metadata, NetworkActivity
from tap.common.models.windows import FlowWindow
from tap.common.models.zeek import ZeekConn

SCHEMAS_DIR = Path(__file__).parent.parent.parent / "schemas" / "avro"


def roundtrip(topic: str, record: dict[str, Any]) -> dict[str, Any]:
    schema = load_schema(SCHEMAS_DIR, topic).schema
    buf = io.BytesIO()
    fastavro.schemaless_writer(buf, schema, record)
    buf.seek(0)
    return fastavro.schemaless_reader(buf, schema)


def to_millis(value: Any) -> Any:
    # fastavro декодирует timestamp-millis в datetime
    if isinstance(value, datetime):
        return int(value.timestamp() * 1000)
    if isinstance(value, dict):
        return {k: to_millis(v) for k, v in value.items()}
    return value


def test_network_activity_matches_ocsf_schema() -> None:
    event = NetworkActivity(
        time=1591367999305,
        start_time=1591367999305,
        end_time=1591367999371,
        duration_ms=66,
        metadata=Metadata(uid=str(uuid.uuid4()), original_event_uid="Cuid1"),
        tenant_id="default",
        source_file="sample.pcap",
        src_endpoint=Endpoint(ip="192.168.4.76", port=36844, is_local=True),
        dst_endpoint=Endpoint(ip="8.8.8.8", port=53, country="US"),
        status_id=1,
        status_code="SF",
        app_name="dns",
        unmapped={"uid": "Cuid1", "history": "Dd"},
    )
    decoded = to_millis(roundtrip("flows.ocsf.v1", event.model_dump()))
    assert NetworkActivity.model_validate(decoded) == event


def test_flow_window_matches_windows_schema() -> None:
    window = FlowWindow(
        tenant_id="default",
        source_key="192.168.4.76",
        key_type="HOST",
        window_size_s=60,
        window_start=1591367940000,
        window_end=1591368000000,
        computed_at=1591368005000,
        n_flows=12,
        unique_dst_ports=4,
        entropy_dst_port=1.5,
        tcp_ratio=0.75,
    )
    decoded = to_millis(roundtrip("windows.60s.v1", window.model_dump()))
    assert FlowWindow.model_validate(decoded) == window


def test_window_topics_share_schema() -> None:
    s10 = load_schema(SCHEMAS_DIR, "windows.10s.v1").raw_schema
    s1h = load_schema(SCHEMAS_DIR, "windows.1h.v1").raw_schema
    assert s10 == s1h


def test_zeek_conn_payload_matches_raw_envelope_schema() -> None:
    conn = ZeekConn.model_validate(
        {
            "ts": 1591367999.3,
            "uid": "Cuid1",
            "id.orig_h": "192.168.4.76",
            "id.orig_p": 36844,
            "id.resp_h": "192.168.4.1",
            "id.resp_p": 53,
            "proto": "udp",
            "conn_state": "SF",
            "orig_pkts": 2,
            "resp_pkts": 2,
        },
    )
    envelope = {
        "event_id": str(uuid.uuid4()),
        "tenant_id": "default",
        "source_type": "ZEEK_CONN",
        "source_id": "dev-sensor-01",
        "source_file": None,
        "ingested_at": int(datetime.now(UTC).timestamp() * 1000),
        # union-ветка указывается явно: ZeekDns/ZeekSsl тоже матчатся по полям
        "payload": ("tap.v1.ZeekConn", conn.model_dump()),
    }
    decoded = roundtrip("flows.raw.v1", envelope)
    assert decoded["source_type"] == "ZEEK_CONN"
    assert ZeekConn.model_validate(decoded["payload"]) == conn
