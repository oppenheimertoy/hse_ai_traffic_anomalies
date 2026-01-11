import abc
from uuid import UUID

from src.domain.project.entity import (
    Project,
    TestRun,
    TrainingConfig,
    TrainingRun,
)


class AbstractProjectRepository(abc.ABC):
    @abc.abstractmethod
    async def add(self, project: Project) -> Project:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_by_id(self, project_id: UUID) -> Project | None:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_user_projects(self, user_id: UUID) -> list[Project]:
        raise NotImplementedError

    @abc.abstractmethod
    async def update(self, project: Project) -> Project:
        raise NotImplementedError


class AbstractTrainingConfigRepository(abc.ABC):
    @abc.abstractmethod
    async def add(self, config: TrainingConfig) -> TrainingConfig:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_by_project_id(self, project_id: UUID) -> list[TrainingConfig]:
        raise NotImplementedError


class AbstractTrainingRunRepository(abc.ABC):
    @abc.abstractmethod
    async def add(self, run: TrainingRun) -> TrainingRun:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_by_id(self, run_id: UUID) -> TrainingRun | None:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_latest_by_project(self, project_id: UUID) -> TrainingRun | None:
        raise NotImplementedError

    @abc.abstractmethod
    async def update(self, run: TrainingRun) -> TrainingRun:
        raise NotImplementedError


class AbstractTestRunRepository(abc.ABC):
    @abc.abstractmethod
    async def add(self, run: TestRun) -> TestRun:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_by_id(self, run_id: UUID) -> TestRun | None:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_by_project_id(self, project_id: UUID) -> list[TestRun]:
        raise NotImplementedError

    @abc.abstractmethod
    async def update(self, run: TestRun) -> TestRun:
        raise NotImplementedError