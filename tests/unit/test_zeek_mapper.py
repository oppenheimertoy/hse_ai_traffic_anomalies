from pathlib import Path

import orjson

from tap.common.models import ocsf
from tap.common.models.zeek import ZeekConn
from tap.normalizer.mappers.zeek_conn import direction_id, is_private_ip, map_zeek_conn

FIXTURE = Path(__file__).parent.parent / "fixtures" / "conn_log_sample.json"


def load_conns() -> list[ZeekConn]:
    lines = FIXTURE.read_bytes().splitlines()
    return [ZeekConn.model_validate(orjson.loads(line)) for line in lines if line]


def test_sf_dns_flow() -> None:
    conn = load_conns()[0]
    event = map_zeek_conn(conn, tenant_id="default", source_file="sample.pcap")

    assert event.activity_id == ocsf.ACTIVITY_CLOSE
    assert event.status_id == ocsf.STATUS_SUCCESS
    assert event.status_code == "SF"
    assert event.type_uid == 4001 * 100 + ocsf.ACTIVITY_CLOSE
    assert event.time == 1591367999305
    assert event.duration_ms == 66
    assert event.end_time == event.time + 66
    assert event.src_endpoint.ip == "192.168.4.76"
    assert event.src_endpoint.port == 36844
    assert event.src_endpoint.is_local is True
    assert event.dst_endpoint.is_local is True
    assert event.connection_info.protocol_num == 17
    assert event.connection_info.direction_id == 3
    assert event.traffic.bytes_out == 62
    assert event.traffic.bytes_in == 141
    assert event.traffic.packets_out == 2
    assert event.traffic.packets_in == 2
    assert event.app_name == "dns"
    assert event.tenant_id == "default"
    assert event.source_file == "sample.pcap"
    assert event.unmapped["uid"] == "CMdzit1AMNsmfAIiQc"
    assert event.metadata.original_event_uid == "CMdzit1AMNsmfAIiQc"


def test_outbound_tcp_flow() -> None:
    conn = load_conns()[1]
    event = map_zeek_conn(conn, tenant_id="default", source_file=None)

    assert event.connection_info.protocol_num == 6
    assert event.connection_info.direction_id == 2
    assert event.src_endpoint.is_local is True
    assert event.dst_endpoint.is_local is False
    assert event.app_name is None


def test_s0_scan_without_local_flags() -> None:
    # У записи нет local_orig/local_resp — fallback на RFC1918
    conn = load_conns()[2]
    event = map_zeek_conn(conn, tenant_id="default", source_file=None)

    assert event.activity_id == ocsf.ACTIVITY_OPEN
    assert event.status_id == ocsf.STATUS_FAILURE
    assert event.duration_ms is None
    assert event.end_time is None
    assert event.src_endpoint.is_local is True
    assert event.dst_endpoint.is_local is True
    assert event.connection_info.direction_id == 3


def test_rej_flow() -> None:
    conn = load_conns()[3]
    event = map_zeek_conn(conn, tenant_id="default", source_file=None)

    assert event.activity_id == ocsf.ACTIVITY_REFUSE
    assert event.status_id == ocsf.STATUS_FAILURE


def test_unknown_conn_state_is_traffic() -> None:
    conn = load_conns()[0].model_copy(update={"conn_state": None})
    event = map_zeek_conn(conn, tenant_id="default", source_file=None)

    assert event.activity_id == ocsf.ACTIVITY_TRAFFIC
    assert event.status_id == ocsf.STATUS_UNKNOWN


def test_is_private_ip() -> None:
    assert is_private_ip("10.0.0.1")
    assert is_private_ip("192.168.1.1")
    assert not is_private_ip("8.8.8.8")
    assert not is_private_ip("not-an-ip")


def test_direction_id() -> None:
    assert direction_id(True, True) == 3
    assert direction_id(True, False) == 2
    assert direction_id(False, True) == 1
    assert direction_id(False, False) == 0
