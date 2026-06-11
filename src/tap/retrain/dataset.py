from datetime import UTC, datetime, timedelta
from typing import Any

import clickhouse_connect
import pandas as pd

from tap.common.models.windows import FEATURE_NAMES, WINDOW_LABELS
from tap.settings import Settings


def _query(settings: Settings, sql: str, params: dict[str, Any]) -> list[dict]:
    client = clickhouse_connect.get_client(
        host=settings.clickhouse_host,
        port=settings.clickhouse_port,
        username=settings.clickhouse_user,
        password=settings.clickhouse_password,
        database=settings.clickhouse_database,
    )
    try:
        return list(client.query(sql, parameters=params).named_results())
    finally:
        client.close()


def _since(lookback_days: int) -> datetime:
    return datetime.now(UTC) - timedelta(days=lookback_days)


def load_windows_sync(
    settings: Settings,
    tenant_id: str,
    label: str,
    lookback_days: int,
) -> pd.DataFrame:
    """Окна тенанта за lookback из ClickHouse, отсортированные по времени."""
    if label not in WINDOW_LABELS.values():
        msg = f"unknown window label: {label}"
        raise ValueError(msg)
    # label провалидирован по WINDOW_LABELS — подстановка имени таблицы безопасна
    sql = (
        "SELECT source_key, toUnixTimestamp64Milli(timestamp) AS window_start, "  # noqa: S608
        f"{', '.join(FEATURE_NAMES)} "
        f"FROM windows_{label} "
        "WHERE tenant_id = %(tenant_id)s AND timestamp >= %(since)s "
        "ORDER BY window_start"
    )
    rows = _query(
        settings,
        sql,
        {"tenant_id": tenant_id, "since": _since(lookback_days)},
    )
    return pd.DataFrame(rows)


def list_tenants_sync(
    settings: Settings,
    label: str,
    lookback_days: int,
) -> list[str]:
    if label not in WINDOW_LABELS.values():
        msg = f"unknown window label: {label}"
        raise ValueError(msg)
    # label провалидирован по WINDOW_LABELS
    sql = (
        f"SELECT DISTINCT tenant_id FROM windows_{label} "  # noqa: S608
        "WHERE timestamp >= %(since)s"
    )
    rows = _query(settings, sql, {"since": _since(lookback_days)})
    return [row["tenant_id"] for row in rows]
