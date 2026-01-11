from typing import Callable

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.adapters.repository.sqlalchemy.file import SqlaFileRepository
from src.adapters.repository.sqlalchemy.history import SqlaHistoryRepository
from src.adapters.repository.sqlalchemy.project import (
    ProjectRepository,
    TestRunRepository,
    TrainingConfigRepository,
    TrainingRunRepository,
)
from src.adapters.repository.sqlalchemy.token import SqlaTokenRepository
from src.adapters.repository.sqlalchemy.user import SqlaUserRepository
from src.domain.uow import AbstractUnitOfWork


class UnitOfWork(AbstractUnitOfWork):
    def __init__(
        self,
        session_factory: Callable[[], async_sessionmaker[AsyncSession]],
    ):
        self.session_factory = session_factory

    async def __aenter__(self):
        self.session: AsyncSession = self.session_factory()

        self.users = SqlaUserRepository(self.session)
        self.tokens = SqlaTokenRepository(self.session)
        self.files = SqlaFileRepository(self.session)
        self.history = SqlaHistoryRepository(self.session)
        
        # new repositories
        self.projects = ProjectRepository(self.session)
        self.training_configs = TrainingConfigRepository(self.session)
        self.training_runs = TrainingRunRepository(self.session)
        self.test_runs = TestRunRepository(self.session)

        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if exc_type:
            await self.rollback()
        await self.session.close()

    async def commit(self):
        await self.session.commit()

    async def rollback(self):
        await self.session.rollback()
