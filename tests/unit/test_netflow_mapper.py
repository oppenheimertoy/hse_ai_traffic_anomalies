from pathlib import Path

import orjson

from tap.common.models import ocsf
from tap.common.models.netflow import GoflowRecord
from tap.normalizer.mappers.netflow import map_goflow

FIXTURE = Path(__file__).parent.parent / "fixtures" / "goflow2_sample.json"


def load_records() -> list[GoflowRecord]:
    lines = FIXTURE.read_bytes().splitlines()
    return [GoflowRecord.model_validate(orjson.loads(line)) for line in lines if line]


def test_netflow_v9_record() -> None:
    rec = load_records()[0]
    event = map_goflow(rec, tenant_id="default")

    assert event.activity_id == ocsf.ACTIVITY_TRAFFIC
    assert event.time == 1681295463000
    assert event.end_time == 1681295465000
    assert event.duration_ms == 2000
    assert event.src_endpoint.ip == "192.168.88.10"
    assert event.src_endpoint.is_local is True
    assert event.dst_endpoint.ip == "8.8.8.8"
    assert event.dst_endpoint.is_local is False
    assert event.src_endpoint.mac == "aa:bb:cc:dd:ee:ff"
    assert event.connection_info.protocol_num == 6
    assert event.connection_info.protocol_name == "tcp"
    assert event.connection_info.direction_id == 2
    assert event.connection_info.tcp_flags == 16
    assert event.traffic.bytes_out == 1500
    assert event.traffic.packets_out == 3
    assert event.traffic.bytes_in == 0
    assert event.unmapped["flow_type"] == "NETFLOW_V9"


def test_sflow_record_without_flow_times() -> None:
    # time_flow_start_ns == 0 — берём time_received_ns
    rec = load_records()[1]
    event = map_goflow(rec, tenant_id="default")

    assert event.time == 1681295470000
    assert event.end_time is None
    assert event.duration_ms is None
    assert event.connection_info.protocol_num == 17
    assert event.connection_info.direction_id == 3
    assert event.unmapped["sampling_rate"] == "1024"


def test_proto_as_int() -> None:
    rec = GoflowRecord.model_validate(
        {"src_addr": "1.2.3.4", "dst_addr": "5.6.7.8", "proto": 6},
    )
    assert rec.proto_num() == 6
    assert rec.proto_name() == "tcp"
