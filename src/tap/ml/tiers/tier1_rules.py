from dataclasses import dataclass

from tap.ml.features import bytes_per_packet
from tap.ml.tiers.base import WindowContext

# пороги выверены на IoT-23 (research/multitier_dl_anomaly_beta.ipynb)
PORT_SCAN_ENTROPY = 2.5
PORT_SCAN_SYN_RATIO = 0.5
PORT_SCAN_DST_PORTS = 20
BRUTE_FAILED_RATIO = 0.5
BRUTE_MAX_DST_IPS = 5
BEACON_MAX_DST_IPS = 2
BEACON_MIN_FLOWS = 5
BEACON_MAX_BPP = 100.0
BURST_P99_FACTOR = 2.0


@dataclass
class SignatureRules:
    """Сигнатурные правила: скор — максимум по сработавшим."""

    # P99 n_flows из tenant-бандла; без него burst-правило выключено
    flows_p99: float | None = None
    name: str = "tier1_rules"

    def score(self, ctx: WindowContext) -> float | None:
        w = ctx.window
        score = 0.0
        if (
            w.get("entropy_dst_port", 0.0) > PORT_SCAN_ENTROPY
            and w.get("syn_scan_ratio", 0.0) > PORT_SCAN_SYN_RATIO
            and w.get("unique_dst_ports", 0) > PORT_SCAN_DST_PORTS
        ):
            score = max(score, 0.9)
        if (
            w.get("failed_conn_ratio", 0.0) > BRUTE_FAILED_RATIO
            and w.get("unique_dst_ips", 0) < BRUTE_MAX_DST_IPS
        ):
            score = max(score, 0.7)
        if (
            w.get("unique_dst_ips", 0) <= BEACON_MAX_DST_IPS
            and w.get("n_flows", 0) > BEACON_MIN_FLOWS
            and bytes_per_packet(w) < BEACON_MAX_BPP
        ):
            score = max(score, 0.6)
        if (
            self.flows_p99 is not None
            and w.get("n_flows", 0) > BURST_P99_FACTOR * self.flows_p99
        ):
            score = max(score, 0.8)
        return score
