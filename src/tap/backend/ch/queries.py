from datetime import datetime
from typing import Any

WINDOW_TABLES = {10: "windows_10s", 60: "windows_60s", 3600: "windows_1h"}


def window_table(window_size_s: int) -> str:
    if window_size_s not in WINDOW_TABLES:
        raise ValueError(f"unsupported window size: {window_size_s}")  # noqa: TRY003
    return WINDOW_TABLES[window_size_s]


def windows_query(
    tenant_id: str,
    window_size_s: int,
    ts_from: datetime,
    ts_to: datetime,
    source_key: str | None = None,
) -> tuple[str, dict[str, Any]]:
    table = window_table(window_size_s)
    params: dict[str, Any] = {
        "tenant_id": tenant_id,
        "ts_from": ts_from,
        "ts_to": ts_to,
    }
    key_filter = ""
    if source_key:
        key_filter = " AND source_key = %(source_key)s"
        params["source_key"] = source_key
    sql = (
        # table из белого списка, значения через параметры
        "SELECT timestamp, source_key, n_flows, unique_dst_ips, unique_dst_ports,"  # noqa: S608
        " entropy_dst_port, entropy_dst_ip, failed_conn_ratio, avg_bytes_per_flow,"
        " n_bytes_orig + n_bytes_resp AS total_bytes"
        f" FROM {table} FINAL"
        " WHERE tenant_id = %(tenant_id)s"
        " AND timestamp >= %(ts_from)s AND timestamp < %(ts_to)s"
        f"{key_filter}"
        " ORDER BY timestamp"
    )
    return sql, params


def detections_query(
    tenant_id: str,
    ts_from: datetime,
    ts_to: datetime,
    min_score: float = 0.0,
    window_size_s: int | None = None,
    limit: int = 1000,
) -> tuple[str, dict[str, Any]]:
    params: dict[str, Any] = {
        "tenant_id": tenant_id,
        "ts_from": ts_from,
        "ts_to": ts_to,
        "min_score": min_score,
        "limit": limit,
    }
    size_filter = ""
    if window_size_s is not None:
        size_filter = " AND window_size_s = %(window_size_s)s"
        params["window_size_s"] = window_size_s
    sql = (
        "SELECT detection_id, timestamp, source_key, window_size_s,"  # noqa: S608
        " final_score, threshold, is_anomaly, tier_scores, model_version"
        " FROM detections FINAL"
        " WHERE tenant_id = %(tenant_id)s"
        " AND timestamp >= %(ts_from)s AND timestamp < %(ts_to)s"
        " AND final_score >= %(min_score)s"
        f"{size_filter}"
        " ORDER BY timestamp DESC"
        " LIMIT %(limit)s"
    )
    return sql, params


def status_query(tenant_id: str, rate_window_s: int) -> tuple[str, dict[str, Any]]:
    """Скорость потока по 10s-окнам за последние rate_window_s секунд."""
    sql = (
        "SELECT sum(n_flows) AS flows, count() AS windows,"
        " max(timestamp) AS last_window_at"
        " FROM windows_10s"
        " WHERE tenant_id = %(tenant_id)s"
        " AND timestamp >= now() - INTERVAL %(rate_window_s)s SECOND"
    )
    return sql, {"tenant_id": tenant_id, "rate_window_s": rate_window_s}


def last_detection_query(tenant_id: str) -> tuple[str, dict[str, Any]]:
    sql = (
        "SELECT max(timestamp) AS last_detection_at, count() AS n"
        " FROM detections WHERE tenant_id = %(tenant_id)s"
    )
    return sql, {"tenant_id": tenant_id}
