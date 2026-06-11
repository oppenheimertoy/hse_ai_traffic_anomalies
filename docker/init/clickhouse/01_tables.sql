CREATE DATABASE IF NOT EXISTS tap;

CREATE TABLE IF NOT EXISTS tap.windows_10s
(
    tenant_id LowCardinality(String),
    source_key String,
    key_type Enum8('HOST' = 1, 'FILE' = 2),
    timestamp DateTime64(3),
    window_end DateTime64(3),
    source_file Nullable(String),
    n_late_dropped UInt64,
    computed_at DateTime64(3),
    n_flows UInt64,
    n_bytes_orig UInt64,
    n_bytes_resp UInt64,
    n_packets UInt64,
    avg_duration Float64,
    max_duration Float64,
    avg_bytes_per_flow Float64,
    bytes_out_in_ratio Float64,
    failed_conn_ratio Float64,
    syn_scan_ratio Float64,
    rst_ratio Float64,
    unique_dst_ips UInt64,
    unique_dst_ports UInt64,
    unique_src_ports UInt64,
    entropy_dst_ip Float64,
    entropy_dst_port Float64,
    entropy_src_port Float64,
    tcp_ratio Float64,
    udp_ratio Float64,
    well_known_port_ratio Float64
)
ENGINE = ReplacingMergeTree(computed_at)
PARTITION BY toYYYYMMDD(timestamp)
ORDER BY (tenant_id, source_key, timestamp)
TTL toDateTime(timestamp) + INTERVAL 7 DAY;

CREATE TABLE IF NOT EXISTS tap.windows_60s AS tap.windows_10s
ENGINE = ReplacingMergeTree(computed_at)
PARTITION BY toYYYYMMDD(timestamp)
ORDER BY (tenant_id, source_key, timestamp)
TTL toDateTime(timestamp) + INTERVAL 30 DAY;

CREATE TABLE IF NOT EXISTS tap.windows_1h AS tap.windows_10s
ENGINE = ReplacingMergeTree(computed_at)
PARTITION BY toYYYYMMDD(timestamp)
ORDER BY (tenant_id, source_key, timestamp)
TTL toDateTime(timestamp) + INTERVAL 365 DAY;

CREATE TABLE IF NOT EXISTS tap.detections
(
    tenant_id LowCardinality(String),
    detection_id String,
    source_key String,
    key_type Enum8('HOST' = 1, 'FILE' = 2),
    timestamp DateTime64(3),
    window_end DateTime64(3),
    window_size_s UInt32,
    final_score Float64,
    threshold Float64,
    is_anomaly UInt8,
    tier_scores String,
    model_version LowCardinality(String),
    computed_at DateTime64(3)
)
ENGINE = ReplacingMergeTree(computed_at)
PARTITION BY toYYYYMMDD(timestamp)
-- window_size_s в ключе: одно окно скорится на разных разрешениях
ORDER BY (tenant_id, source_key, window_size_s, timestamp)
TTL toDateTime(timestamp) + INTERVAL 90 DAY;
