from dataclasses import dataclass
from uuid import UUID

from src.domain.project.entity import ProjectType


@dataclass
class ProjectCreateDTO:
    user_id: UUID
    name: str
    project_type: ProjectType
    description: str | None = None
    window_size: int = 10
    target_column: str = "packet_count"


@dataclass
class QuickAnalysisDTO:
    user_id: UUID
    file_id: UUID
    name: str | None = None


@dataclass
class TrainingConfigDTO:
    project_id: UUID
    models: list[str]
    contamination: float = 0.05
    arima_order: tuple[int, int, int] = (2, 1, 2)
    sarima_order: tuple[int, int, int] = (1, 1, 1)
    sarima_seasonal_order: tuple[int, int, int, int] = (1, 0, 1, 6)


@dataclass
class TestRunDTO:
    project_id: UUID
    file_id: UUID
    models_used: list[str]