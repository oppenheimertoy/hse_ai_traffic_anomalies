from datetime import datetime
import enum
from uuid import UUID

from pydantic import BaseModel, Field
from pydantic.config import ConfigDict


class Base(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: datetime
    updated_at: datetime
    deleted: bool
    deleted_at: datetime | None


class User(BaseModel):
    id: str
    username: str
    created_at: str
    updated_at: str


class JWTToken(BaseModel):
    access_token: str
    refresh_token: str


class Token(BaseModel):
    id: str
    user_id: str
    token: str
    expires_at: str


class TokenCreate(BaseModel):
    expires_at: datetime


class File(Base): 
    created_by: UUID
    file_url: str
    file: bytes


class History(BaseModel):
    id: str
    file_id: str
    status: str
    result: dict | None


class HistoryIds(BaseModel): 
    ids: list[str]


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    project_type: str = Field(..., pattern="^(quick|custom)$")
    description: str | None = None
    window_size: int = Field(default=10, gt=0)
    target_column: str = Field(default="packet_count")


class ProjectResponse(BaseModel):
    id: str
    name: str
    project_type: str
    status: str
    description: str | None
    window_size: int
    target_column: str
    models_path: str | None
    created_at: str
    updated_at: str


class QuickAnalysisCreate(BaseModel):
    name: str | None = None


class TrainingConfigCreate(BaseModel):
    models: list[str] = Field(..., min_items=1)
    contamination: float = Field(default=0.05, gt=0, lt=1)
    arima_order: tuple[int, int, int] = (2, 1, 2)
    sarima_order: tuple[int, int, int] = (1, 1, 1)
    sarima_seasonal_order: tuple[int, int, int, int] = (1, 0, 1, 6)


class TrainingRunResponse(BaseModel):
    id: str
    project_id: str
    status: str
    progress: float
    error: str | None
    metrics: dict | None
    started_at: str | None
    completed_at: str | None


class TestRunResponse(BaseModel):
    id: str
    project_id: str
    file_id: str
    status: str
    models_used: list[str]
    results: dict | None
    error: str | None
    completed_at: str | None