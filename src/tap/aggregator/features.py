import math
from collections import Counter

WELL_KNOWN_PORT_MAX = 1023

PROTO_TCP = 6
PROTO_UDP = 17

OCSF_ACTIVITY_RESET = 3
OCSF_STATUS_FAILURE = 2


def entropy(counter: Counter) -> float:
    """Энтропия Шеннона (в битах) по распределению значений счётчика."""
    total = sum(counter.values())
    if total == 0:
        return 0.0
    return -sum(c / total * math.log2(c / total) for c in counter.values())


def _ratio(num: float, den: float) -> float:
    return num / den if den else 0.0


class WindowAccumulator:
    """Инкрементальное состояние окна: счётчики на add, фичи на flush."""

    __slots__ = (
        "dst_ips",
        "dst_ports",
        "duration_max",
        "duration_n",
        "duration_sum",
        "n_bytes_orig",
        "n_bytes_resp",
        "n_failed",
        "n_flows",
        "n_packets",
        "n_rst",
        "n_syn_scan",
        "n_tcp",
        "n_udp",
        "n_well_known",
        "src_ports",
    )

    def __init__(self) -> None:
        self.n_flows = 0
        self.n_bytes_orig = 0
        self.n_bytes_resp = 0
        self.n_packets = 0
        self.duration_sum = 0.0
        self.duration_max = 0.0
        self.duration_n = 0
        self.n_failed = 0
        self.n_syn_scan = 0
        self.n_rst = 0
        self.n_tcp = 0
        self.n_udp = 0
        self.n_well_known = 0
        self.dst_ips: Counter = Counter()
        self.dst_ports: Counter = Counter()
        self.src_ports: Counter = Counter()

    def add(self, event: dict) -> None:
        traffic = event.get("traffic") or {}
        conn = event.get("connection_info") or {}
        src = event.get("src_endpoint") or {}
        dst = event.get("dst_endpoint") or {}

        self.n_flows += 1
        self.n_bytes_orig += traffic.get("bytes_out", 0)
        self.n_bytes_resp += traffic.get("bytes_in", 0)
        self.n_packets += traffic.get("packets_in", 0) + traffic.get("packets_out", 0)

        duration_ms = event.get("duration_ms")
        if duration_ms is not None:
            duration_s = duration_ms / 1000
            self.duration_sum += duration_s
            self.duration_max = max(self.duration_max, duration_s)
            self.duration_n += 1

        if event.get("status_id") == OCSF_STATUS_FAILURE:
            self.n_failed += 1
        if event.get("status_code") == "S0":
            self.n_syn_scan += 1
        if event.get("activity_id") == OCSF_ACTIVITY_RESET:
            self.n_rst += 1

        proto = conn.get("protocol_num", 0)
        if proto == PROTO_TCP:
            self.n_tcp += 1
        elif proto == PROTO_UDP:
            self.n_udp += 1

        dst_ip = dst.get("ip")
        if dst_ip:
            self.dst_ips[dst_ip] += 1
        dst_port = dst.get("port")
        if dst_port is not None:
            self.dst_ports[dst_port] += 1
            if 0 < dst_port <= WELL_KNOWN_PORT_MAX:
                self.n_well_known += 1
        src_port = src.get("port")
        if src_port is not None:
            self.src_ports[src_port] += 1

    def features(self) -> dict[str, float | int]:
        n = self.n_flows
        return {
            "n_flows": n,
            "n_bytes_orig": self.n_bytes_orig,
            "n_bytes_resp": self.n_bytes_resp,
            "n_packets": self.n_packets,
            "avg_duration": _ratio(self.duration_sum, self.duration_n),
            "max_duration": self.duration_max,
            "avg_bytes_per_flow": _ratio(self.n_bytes_orig + self.n_bytes_resp, n),
            "bytes_out_in_ratio": _ratio(self.n_bytes_orig, self.n_bytes_resp),
            "failed_conn_ratio": _ratio(self.n_failed, n),
            "syn_scan_ratio": _ratio(self.n_syn_scan, n),
            "rst_ratio": _ratio(self.n_rst, n),
            "unique_dst_ips": len(self.dst_ips),
            "unique_dst_ports": len(self.dst_ports),
            "unique_src_ports": len(self.src_ports),
            "entropy_dst_ip": entropy(self.dst_ips),
            "entropy_dst_port": entropy(self.dst_ports),
            "entropy_src_port": entropy(self.src_ports),
            "tcp_ratio": _ratio(self.n_tcp, n),
            "udp_ratio": _ratio(self.n_udp, n),
            "well_known_port_ratio": _ratio(self.n_well_known, n),
        }
