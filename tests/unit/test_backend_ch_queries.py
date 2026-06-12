from datetime import UTC, datetime

import pytest

from tap.backend.ch.queries import (
    detections_query,
    status_query,
    window_table,
    windows_query,
)

TS_FROM = datetime(2026, 6, 1, tzinfo=UTC)
TS_TO = datetime(2026, 6, 2, tzinfo=UTC)


def test_window_table_whitelist() -> None:
    assert window_table(10) == "windows_10s"
    assert window_table(60) == "windows_60s"
    assert window_table(3600) == "windows_1h"
    with pytest.raises(ValueError, match="unsupported"):
        window_table(300)


def test_windows_query_basic() -> None:
    sql, params = windows_query("default", 60, TS_FROM, TS_TO)
    assert "FROM windows_60s FINAL" in sql
    assert "source_key = " not in sql.split("WHERE")[1].split("ORDER")[0].replace(
        "source_key,", "",
    )
    assert params == {"tenant_id": "default", "ts_from": TS_FROM, "ts_to": TS_TO}


def test_windows_query_source_key_filter() -> None:
    sql, params = windows_query("default", 10, TS_FROM, TS_TO, source_key="10.0.0.5")
    assert "AND source_key = %(source_key)s" in sql
    assert params["source_key"] == "10.0.0.5"


def test_detections_query_filters() -> None:
    sql, params = detections_query(
        "default", TS_FROM, TS_TO, min_score=0.7, window_size_s=60, limit=10,
    )
    assert "FROM detections FINAL" in sql
    assert "AND window_size_s = %(window_size_s)s" in sql
    assert params["min_score"] == 0.7
    assert params["limit"] == 10


def test_detections_query_no_size_filter() -> None:
    sql, _ = detections_query("default", TS_FROM, TS_TO)
    assert "window_size_s = %(window_size_s)s" not in sql


def test_status_query_params() -> None:
    sql, params = status_query("default", 60)
    assert "windows_10s" in sql
    assert params == {"tenant_id": "default", "rate_window_s": 60}
