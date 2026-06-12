from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"  # noqa: S105


class UserOut(BaseModel):
    id: str
    username: str
    created_at: datetime
    updated_at: datetime
    deleted: bool = False
    deleted_at: datetime | None = None


class ApiTokenOut(BaseModel):
    id: str
    user_id: str
    token: str
    expires_at: datetime
    # фронт при создании читает expired_at, при листинге — expires_at
    expired_at: datetime
    created_at: datetime
    updated_at: datetime
    deleted: bool = False
    deleted_at: datetime | None = None


class ApiTokenCreate(BaseModel):
    expires_at: datetime


class AnalyzedFileOut(BaseModel):
    id: str
    user_id: str
    file_url: str
    status: str
    result: dict[str, Any] | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime
    deleted: bool = False
    deleted_at: datetime | None = None


class HistoryRequest(BaseModel):
    ids: list[str] | None = None


class RouterInterface(BaseModel):
    id: str
    name: str
    type: str | None = None
    running: bool = False
    disabled: bool = False
    comment: str | None = None


class TrafficFlowState(BaseModel):
    enabled: bool
    interfaces: list[str]
    target_host: str | None = None
    target_port: int | None = None


class TrafficFlowUpdate(BaseModel):
    enabled: bool
    interfaces: list[str] = Field(default_factory=list)


class ExperimentPhaseOut(BaseModel):
    phase_id: str
    kind: str
    note: str | None = None
    started_at: datetime
    ended_at: datetime | None = None


class ExperimentOut(BaseModel):
    experiment_id: str
    tenant_id: str
    name: str
    status: str
    router_interfaces: list[str]
    started_at: datetime
    finished_at: datetime | None = None
    phases: list[ExperimentPhaseOut] = Field(default_factory=list)


class ExperimentCreate(BaseModel):
    name: str
    interfaces: list[str] = Field(default_factory=list)
    # включить traffic-flow на роутере при старте
    enable_router_export: bool = True


class PhaseCreate(BaseModel):
    kind: str
    note: str | None = None


class ExperimentFinish(BaseModel):
    disable_router_export: bool = False


class WindowPoint(BaseModel):
    timestamp: datetime
    source_key: str
    n_flows: int
    unique_dst_ips: int
    unique_dst_ports: int
    entropy_dst_port: float
    entropy_dst_ip: float
    failed_conn_ratio: float
    avg_bytes_per_flow: float
    total_bytes: int


class DetectionOut(BaseModel):
    detection_id: str
    timestamp: datetime
    source_key: str
    window_size_s: int
    final_score: float
    threshold: float
    is_anomaly: bool
    tier_scores: dict[str, float]
    model_version: str | None = None


class TelemetryStatus(BaseModel):
    flows_per_sec: float
    windows_last_min: int
    last_window_at: datetime | None = None
    last_detection_at: datetime | None = None


class AssetOut(BaseModel):
    host_ip: str
    mac: str | None = None
    vendor: str | None = None
    role: str | None = None
    network_zone: str | None = None
    first_seen: datetime
    last_seen: datetime
