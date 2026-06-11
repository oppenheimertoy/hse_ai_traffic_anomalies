from pydantic import BaseModel

WINDOW_LABELS = {10: "10s", 60: "60s", 3600: "1h"}

FEATURE_NAMES = [
    "n_flows",
    "n_bytes_orig",
    "n_bytes_resp",
    "n_packets",
    "avg_duration",
    "max_duration",
    "avg_bytes_per_flow",
    "bytes_out_in_ratio",
    "failed_conn_ratio",
    "syn_scan_ratio",
    "rst_ratio",
    "unique_dst_ips",
    "unique_dst_ports",
    "unique_src_ports",
    "entropy_dst_ip",
    "entropy_dst_port",
    "entropy_src_port",
    "tcp_ratio",
    "udp_ratio",
    "well_known_port_ratio",
]


class FlowWindow(BaseModel):
    """Агрегированное окно фичей по ключу (tenant_id, source_key)."""

    tenant_id: str
    source_key: str
    key_type: str  # HOST | FILE
    window_size_s: int
    window_start: int  # unix millis
    window_end: int
    n_late_dropped: int = 0
    computed_at: int

    n_flows: int = 0
    n_bytes_orig: int = 0
    n_bytes_resp: int = 0
    n_packets: int = 0
    avg_duration: float = 0.0
    max_duration: float = 0.0
    avg_bytes_per_flow: float = 0.0
    bytes_out_in_ratio: float = 0.0
    failed_conn_ratio: float = 0.0
    syn_scan_ratio: float = 0.0
    rst_ratio: float = 0.0
    unique_dst_ips: int = 0
    unique_dst_ports: int = 0
    unique_src_ports: int = 0
    entropy_dst_ip: float = 0.0
    entropy_dst_port: float = 0.0
    entropy_src_port: float = 0.0
    tcp_ratio: float = 0.0
    udp_ratio: float = 0.0
    well_known_port_ratio: float = 0.0
