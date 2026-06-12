import json
from datetime import UTC, datetime, timedelta
from typing import Annotated

import asyncpg
from fastapi import APIRouter, Depends, Query

from tap.backend.ch import queries
from tap.backend.deps import CurrentUser, get_current_user, get_pool, get_settings
from tap.backend.schemas import AssetOut, DetectionOut, TelemetryStatus, WindowPoint
from tap.common.storage.clickhouse import query_rows
from tap.settings import Settings

router = APIRouter(tags=["telemetry"])


def _default_range(
    ts_from: datetime | None,
    ts_to: datetime | None,
) -> tuple[datetime, datetime]:
    now = datetime.now(tz=UTC)
    return ts_from or now - timedelta(hours=1), ts_to or now


@router.get("/telemetry/windows")
async def windows(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
    window: Annotated[int, Query(description="размер окна, сек")] = 60,
    ts_from: Annotated[datetime | None, Query(alias="from")] = None,
    ts_to: Annotated[datetime | None, Query(alias="to")] = None,
    source_key: str | None = None,
) -> list[WindowPoint]:
    ts_from, ts_to = _default_range(ts_from, ts_to)
    sql, params = queries.windows_query(
        user.tenant_id, window, ts_from, ts_to, source_key,
    )
    rows = await query_rows(settings, sql, params)
    return [WindowPoint(**row) for row in rows]


@router.get("/telemetry/detections")
async def detections(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
    ts_from: Annotated[datetime | None, Query(alias="from")] = None,
    ts_to: Annotated[datetime | None, Query(alias="to")] = None,
    min_score: float = 0.0,
    window: Annotated[int | None, Query()] = None,
    limit: int = 1000,
) -> list[DetectionOut]:
    ts_from, ts_to = _default_range(ts_from, ts_to)
    sql, params = queries.detections_query(
        user.tenant_id, ts_from, ts_to, min_score, window, limit,
    )
    rows = await query_rows(settings, sql, params)
    out = []
    for row in rows:
        try:
            tier_scores = {
                k: float(v) for k, v in json.loads(row["tier_scores"]).items()
            }
        except (ValueError, AttributeError):
            tier_scores = {}
        out.append(
            DetectionOut(
                detection_id=row["detection_id"],
                timestamp=row["timestamp"],
                source_key=row["source_key"],
                window_size_s=row["window_size_s"],
                final_score=row["final_score"],
                threshold=row["threshold"],
                is_anomaly=bool(row["is_anomaly"]),
                tier_scores=tier_scores,
                model_version=row["model_version"] or None,
            ),
        )
    return out


@router.get("/telemetry/status")
async def status(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TelemetryStatus:
    sql, params = queries.status_query(
        user.tenant_id, settings.telemetry_rate_window_s,
    )
    rows = await query_rows(settings, sql, params)
    flows = int(rows[0]["flows"] or 0) if rows else 0
    n_windows = int(rows[0]["windows"] or 0) if rows else 0
    last_window_at = rows[0]["last_window_at"] if rows and n_windows else None

    sql, params = queries.last_detection_query(user.tenant_id)
    det_rows = await query_rows(settings, sql, params)
    last_detection_at = (
        det_rows[0]["last_detection_at"]
        if det_rows and int(det_rows[0]["n"] or 0)
        else None
    )
    # окна доезжают с задержкой window_grace_s, поэтому скорость считаем
    # по фактически закрытым 10s-окнам, а не по wall clock
    return TelemetryStatus(
        flows_per_sec=round(flows / (n_windows * 10), 2) if n_windows else 0.0,
        windows_last_min=n_windows,
        last_window_at=last_window_at,
        last_detection_at=last_detection_at,
    )


@router.get("/telemetry/assets")
async def assets(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    pool: Annotated[asyncpg.Pool, Depends(get_pool)],
) -> list[AssetOut]:
    rows = await pool.fetch(
        "SELECT host_ip, mac, vendor, role, network_zone, first_seen, last_seen"
        " FROM assets WHERE tenant_id = $1 ORDER BY last_seen DESC LIMIT 500",
        user.tenant_id,
    )
    return [
        AssetOut(
            host_ip=str(row["host_ip"]),
            mac=row["mac"],
            vendor=row["vendor"],
            role=row["role"],
            network_zone=row["network_zone"],
            first_seen=row["first_seen"],
            last_seen=row["last_seen"],
        )
        for row in rows
    ]
