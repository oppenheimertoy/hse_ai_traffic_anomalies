from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TAP_",
        env_file=".env",
        extra="ignore",
    )

    log_level: str = "INFO"

    kafka_bootstrap_servers: str = "localhost:9092"
    schema_registry_url: str = "http://localhost:8081"
    schemas_dir: Path = Path("schemas/avro")

    postgres_dsn: str = "postgresql://tap:tap@localhost:5433/tap"

    clickhouse_host: str = "localhost"
    clickhouse_port: int = 8123
    clickhouse_user: str = "tap"
    clickhouse_password: str = "tap"  # noqa: S105 — dev-дефолт
    clickhouse_database: str = "tap"

    s3_endpoint: str = "localhost:9100"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"  # noqa: S105 — dev-дефолт MinIO
    s3_secure: bool = False
    s3_pcap_bucket: str = "pcap"

    geoip_mmdb_path: Path | None = None

    # pcap worker
    zeek_binary: str = "zeek"
    pcap_parse_dns: bool = True
    pcap_parse_ssl: bool = True

    # collector api
    collector_host: str = "0.0.0.0"  # noqa: S104
    # 8000 занят backend'ом — фронт ожидает его на этом порту
    collector_port: int = 8010
    collector_max_body_bytes: int = 5 * 1024 * 1024
    collector_send_timeout_s: float = 5.0
    sensor_cache_ttl_s: int = 60

    # backend api
    backend_host: str = "0.0.0.0"  # noqa: S104
    backend_port: int = 8000
    backend_cors_origins: list[str] = ["http://localhost:5173"]
    jwt_secret: str = "dev-secret-change-me"  # noqa: S105 — dev-дефолт
    jwt_access_ttl_s: int = 900
    jwt_refresh_ttl_s: int = 14 * 24 * 3600
    api_token_ttl_s: int = 90 * 24 * 3600
    default_tenant_id: str = "default"
    # шире window_grace_s, иначе свежих окон в интервале не будет
    telemetry_rate_window_s: int = 300

    # mikrotik routeros rest api
    mikrotik_host: str = ""
    mikrotik_user: str = ""
    mikrotik_password: str = ""
    mikrotik_use_tls: bool = True
    mikrotik_verify_ssl: bool = False
    mikrotik_timeout_s: float = 10.0
    # адрес, на который роутер шлёт IPFIX (машина с goflow2)
    mikrotik_flow_target_host: str = ""
    mikrotik_flow_target_port: int = 2055

    # aggregator
    window_grace_s: int = 120
    window_idle_flush_s: int = 300
    window_max_open: int = 100_000
    ch_batch_rows: int = 1000
    ch_batch_delay_s: float = 5.0

    # enrichment
    asset_cache_ttl_s: int = 300

    # asset inventory
    inventory_flush_interval_s: int = 30
    inventory_debounce_s: int = 300

    # drift detector
    drift_features: list[str] = [
        "n_flows",
        "failed_conn_ratio",
        "entropy_dst_port",
        "entropy_dst_ip",
        "unique_dst_ips",
        "avg_bytes_per_flow",
    ]
    drift_cooldown_s: int = 600
    drift_source_topic: str = "windows.60s.v1"

    # ml core
    mlflow_tracking_uri: str = "http://localhost:5500"
    mlflow_registry_poll_s: int = 60
    ml_seq_len: int = 24
    ml_history_len: int = 64
    ml_max_keys: int = 50_000
    ml_chronos_model: str = "amazon/chronos-t5-small"
    ml_chronos_context: int = 64
    ml_chronos_num_samples: int = 20
    # Chronos на CPU дорогой — 10s-окна по умолчанию пропускаем
    ml_tier6_window_sizes: list[int] = [60, 3600]
    ml_default_threshold: float = 0.5
    ml_hf_cache_dir: Path | None = None
    ml_unknown_tenant_ttl_s: int = 300

    # retrain orchestrator
    retrain_cron_hour: int = 3
    retrain_min_interval_s: int = 21_600
    retrain_lookback_days: int = 30
    retrain_min_windows: int = 300
    retrain_lora_epochs: int = 5
    retrain_lora_lr: float = 5e-4
