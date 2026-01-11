from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from uuid import UUID

from src.domain.entity import BaseEntity


class ProjectType(str, Enum):
    QUICK = "quick"
    CUSTOM = "custom"


class ProjectStatus(str, Enum):
    CREATED = "created"
    TRAINING = "training"
    TRAINED = "trained"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class RunStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class Project(BaseEntity):
    """unified entity for both quick and custom analysis"""
    user_id: UUID
    name: str
    project_type: ProjectType
    status: ProjectStatus
    description: str | None = None
    
    window_size: int = 10
    target_column: str = "packet_count"
    models_path: str | None = None
    training_metrics: dict | None = None


@dataclass
class TrainingConfig(BaseEntity):
    """configuration for custom model training"""
    project_id: UUID
    models: list[str]
    contamination: float = 0.05
    
    arima_order: tuple[int, int, int] = (2, 1, 2)
    sarima_order: tuple[int, int, int] = (1, 1, 1)
    sarima_seasonal_order: tuple[int, int, int, int] = (1, 0, 1, 6)


@dataclass
class TrainingRun(BaseEntity):
    """execution of training process"""
    project_id: UUID
    config_id: UUID
    status: RunStatus
    
    progress: float = 0.0
    error: str | None = None
    
    started_at: datetime | None = None
    completed_at: datetime | None = None
    
    trained_models: dict[str, str] | None = None
    metrics: dict | None = None


@dataclass
class TestRun(BaseEntity):
    """anomaly detection result"""
    project_id: UUID
    file_id: UUID
    status: RunStatus
    
    models_used: list[str]
    results: dict | None = None
    error: str | None = None
    
    started_at: datetime | None = None
    completed_at: datetime | None = None