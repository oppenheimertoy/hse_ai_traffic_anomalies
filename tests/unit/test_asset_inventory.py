from collections import Counter

from tap.asset_inventory.roles import infer_role
from tap.asset_inventory.service import AssetInventoryService, HostState


def test_infer_role_empty() -> None:
    assert infer_role(Counter()) is None


def test_infer_role_unknown_ports() -> None:
    assert infer_role(Counter({12345: 100, 54321: 50})) is None


def test_infer_role_below_threshold() -> None:
    assert infer_role(Counter({443: 4})) is None


def test_infer_role_web() -> None:
    assert infer_role(Counter({443: 10, 80: 3})) == "web"


def test_infer_role_votes_aggregate_by_role() -> None:
    # 3+3 на web-портах перевешивают 5 на dns
    assert infer_role(Counter({80: 3, 443: 3, 53: 5})) == "web"


def test_infer_role_ignores_unknown_in_votes() -> None:
    assert infer_role(Counter({5432: 6, 9999: 100})) == "db"


def make_event(
    *,
    tenant: str = "t1",
    time_ms: int = 1_700_000_000_000,
    src_ip: str | None = "10.0.0.1",
    src_local: bool = True,
    dst_ip: str | None = "10.0.0.2",
    dst_local: bool = True,
    dst_port: int | None = 443,
    status_id: int = 1,
    src_mac: str | None = None,
) -> dict:
    return {
        "tenant_id": tenant,
        "time": time_ms,
        "status_id": status_id,
        "src_endpoint": {"ip": src_ip, "is_local": src_local, "mac": src_mac},
        "dst_endpoint": {"ip": dst_ip, "is_local": dst_local, "port": dst_port},
    }


def make_service() -> AssetInventoryService:
    svc = AssetInventoryService.__new__(AssetInventoryService)
    svc._hosts = {}
    return svc


def test_observe_tracks_local_hosts() -> None:
    svc = make_service()
    svc._observe(make_event())
    assert set(svc._hosts) == {("t1", "10.0.0.1"), ("t1", "10.0.0.2")}
    assert all(s.dirty for s in svc._hosts.values())


def test_observe_skips_external() -> None:
    svc = make_service()
    svc._observe(make_event(dst_ip="8.8.8.8", dst_local=False))
    assert set(svc._hosts) == {("t1", "10.0.0.1")}


def test_observe_responder_ports_only_on_success() -> None:
    svc = make_service()
    svc._observe(make_event(status_id=1))
    svc._observe(make_event(status_id=2))
    state = svc._hosts[("t1", "10.0.0.2")]
    assert state.responder_ports == Counter({443: 1})
    # инициатор порты-ответчики не копит
    assert svc._hosts[("t1", "10.0.0.1")].responder_ports == Counter()


def test_observe_first_last_seen() -> None:
    svc = make_service()
    svc._observe(make_event(time_ms=2000))
    svc._observe(make_event(time_ms=1000))
    svc._observe(make_event(time_ms=3000))
    state = svc._hosts[("t1", "10.0.0.1")]
    assert state.first_seen_ms == 1000
    assert state.last_seen_ms == 3000


def test_observe_keeps_mac() -> None:
    svc = make_service()
    svc._observe(make_event(src_mac="aa:bb:cc:dd:ee:ff"))
    svc._observe(make_event(src_mac=None))
    assert svc._hosts[("t1", "10.0.0.1")].mac == "aa:bb:cc:dd:ee:ff"


def test_host_state_defaults() -> None:
    state = HostState()
    assert state.dirty is False
    assert state.last_flush == 0.0
