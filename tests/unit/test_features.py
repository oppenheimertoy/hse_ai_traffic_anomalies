import math
from collections import Counter

import pytest

from tap.aggregator.features import WindowAccumulator, entropy
from tap.common.models.windows import FEATURE_NAMES


def make_event(
    *,
    bytes_out: int = 100,
    bytes_in: int = 50,
    packets_out: int = 2,
    packets_in: int = 1,
    duration_ms: int | None = 1000,
    status_id: int = 1,
    status_code: str = "SF",
    activity_id: int = 2,
    protocol_num: int = 6,
    src_port: int = 50000,
    dst_ip: str = "10.0.0.1",
    dst_port: int = 443,
) -> dict:
    return {
        "traffic": {
            "bytes_out": bytes_out,
            "bytes_in": bytes_in,
            "packets_out": packets_out,
            "packets_in": packets_in,
        },
        "connection_info": {"protocol_num": protocol_num},
        "src_endpoint": {"ip": "192.168.0.2", "port": src_port},
        "dst_endpoint": {"ip": dst_ip, "port": dst_port},
        "duration_ms": duration_ms,
        "status_id": status_id,
        "status_code": status_code,
        "activity_id": activity_id,
    }


def test_entropy_uniform() -> None:
    assert entropy(Counter({"a": 1, "b": 1})) == pytest.approx(1.0)
    assert entropy(Counter({"a": 1, "b": 1, "c": 1, "d": 1})) == pytest.approx(2.0)


def test_entropy_single_and_empty() -> None:
    assert entropy(Counter({"a": 10})) == 0.0
    assert entropy(Counter()) == 0.0


def test_entropy_skewed() -> None:
    expected = -(0.75 * math.log2(0.75) + 0.25 * math.log2(0.25))
    assert entropy(Counter({"a": 3, "b": 1})) == pytest.approx(expected)


def test_empty_window_all_zero() -> None:
    feats = WindowAccumulator().features()
    assert set(feats) == set(FEATURE_NAMES)
    assert all(v == 0 for v in feats.values())


def test_basic_aggregation() -> None:
    acc = WindowAccumulator()
    acc.add(make_event(bytes_out=100, bytes_in=50, duration_ms=1000))
    acc.add(
        make_event(
            bytes_out=300,
            bytes_in=100,
            duration_ms=3000,
            protocol_num=17,
            dst_ip="10.0.0.2",
            dst_port=53,
            src_port=50001,
        ),
    )
    feats = acc.features()

    assert feats["n_flows"] == 2
    assert feats["n_bytes_orig"] == 400
    assert feats["n_bytes_resp"] == 150
    assert feats["n_packets"] == 6
    assert feats["avg_duration"] == pytest.approx(2.0)
    assert feats["max_duration"] == pytest.approx(3.0)
    assert feats["avg_bytes_per_flow"] == pytest.approx(275.0)
    assert feats["bytes_out_in_ratio"] == pytest.approx(400 / 150)
    assert feats["unique_dst_ips"] == 2
    assert feats["unique_dst_ports"] == 2
    assert feats["unique_src_ports"] == 2
    assert feats["entropy_dst_ip"] == pytest.approx(1.0)
    assert feats["tcp_ratio"] == 0.5
    assert feats["udp_ratio"] == 0.5
    assert feats["well_known_port_ratio"] == 1.0


def test_scan_ratios() -> None:
    acc = WindowAccumulator()
    # 3 S0-скана + 1 RST + 1 успешный
    for port in (22, 23, 445):
        acc.add(
            make_event(
                status_id=2,
                status_code="S0",
                activity_id=1,
                dst_port=port,
                duration_ms=None,
            ),
        )
    acc.add(make_event(status_id=2, status_code="RSTO", activity_id=3))
    acc.add(make_event())
    feats = acc.features()

    assert feats["n_flows"] == 5
    assert feats["failed_conn_ratio"] == pytest.approx(0.8)
    assert feats["syn_scan_ratio"] == pytest.approx(0.6)
    assert feats["rst_ratio"] == pytest.approx(0.2)
    # avg только по флоу с duration
    assert feats["avg_duration"] == pytest.approx(1.0)


def test_missing_optional_fields() -> None:
    acc = WindowAccumulator()
    acc.add(
        {
            "traffic": {},
            "connection_info": {},
            "src_endpoint": {"ip": "1.2.3.4"},
            "dst_endpoint": {"ip": "5.6.7.8"},
        },
    )
    feats = acc.features()
    assert feats["n_flows"] == 1
    assert feats["unique_dst_ports"] == 0
    assert feats["well_known_port_ratio"] == 0.0
