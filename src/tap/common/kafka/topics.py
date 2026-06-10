UPLOADS_PCAP = "uploads.pcap.v1"
UPLOADS_PCAP_DLQ = "uploads.pcap.dlq.v1"
FLOWS_RAW = "flows.raw.v1"
FLOWS_RAW_DLQ = "flows.raw.dlq.v1"
FLOWS_NETFLOW_RAW = "flows.netflow.raw.v1"
FLOWS_OCSF = "flows.ocsf.v1"
WINDOWS_10S = "windows.10s.v1"
WINDOWS_60S = "windows.60s.v1"
WINDOWS_1H = "windows.1h.v1"
DETECTIONS = "detections.v1"
FEEDBACK = "feedback.v1"
DRIFT_ALERTS = "drift.alerts.v1"

WINDOW_TOPICS = {10: WINDOWS_10S, 60: WINDOWS_60S, 3600: WINDOWS_1H}


def windows_topic(window_size_s: int) -> str:
    return WINDOW_TOPICS[window_size_s]
