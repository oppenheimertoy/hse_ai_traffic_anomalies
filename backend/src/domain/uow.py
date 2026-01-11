import abc

from src.domain.auth.repository import AbstractTokenRepository
from src.domain.file.repository import AbstractFileRepository
from src.domain.history.repository import AbstractHistoryRepository
from src.domain.project.repository import (
    AbstractProjectRepository,
    AbstractTestRunRepository,
    AbstractTrainingConfigRepository,
    AbstractTrainingRunRepository,
)
from src.domain.user.repository import AbstractUserRepository


class AbstractUnitOfWork(abc.ABC):
    users: AbstractUserRepository
    tokens: AbstractTokenRepository
    files: AbstractFileRepository
    history: AbstractHistoryRepository  # keep for backward compatibility
    
    # new project entities
    projects: AbstractProjectRepository
    training_configs: AbstractTrainingConfigRepository
    training_runs: AbstractTrainingRunRepository
    test_runs: AbstractTestRunRepository

    @abc.abstractmethod
    async def __aenter__(self):
        raise NotImplementedError

    @abc.abstractmethod
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        raise NotImplementedError

    @abc.abstractmethod
    async def commit(self):
        raise NotImplementedError

    @abc.abstractmethod
    async def rollback(self):
        raise NotImplementedError