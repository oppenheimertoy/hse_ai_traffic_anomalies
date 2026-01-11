from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.database.models import Project, TestRun, TrainingConfig, TrainingRun
from src.domain.project.entity import (
    Project as ProjectEntity,
    ProjectStatus,
    ProjectType,
    RunStatus,
    TestRun as TestRunEntity,
    TrainingConfig as TrainingConfigEntity,
    TrainingRun as TrainingRunEntity,
)
from src.domain.project.repository import (
    AbstractProjectRepository,
    AbstractTestRunRepository,
    AbstractTrainingConfigRepository,
    AbstractTrainingRunRepository,
)


class ProjectRepository(AbstractProjectRepository):
    def __init__(self, session: AsyncSession):
        self.session = session

    async def add(self, project: ProjectEntity) -> ProjectEntity:
        model = Project(
            id=project.id,
            user_id=project.user_id,
            name=project.name,
            project_type=project.project_type.value,
            status=project.status.value,
            description=project.description,
            window_size=project.window_size,
            target_column=project.target_column,
            models_path=project.models_path,
            training_metrics=project.training_metrics,
            created_at=project.created_at,
            updated_at=project.updated_at,
        )
        self.session.add(model)
        await self.session.flush()
        return project

    async def get_by_id(self, project_id: UUID) -> ProjectEntity | None:
        stmt = select(Project).where(
            Project.id == project_id,
            Project.deleted == False,
        )
        result = await self.session.execute(stmt)
        model = result.scalar_one_or_none()
        
        if not model:
            return None
        
        return ProjectEntity(
            id=model.id,
            user_id=model.user_id,
            name=model.name,
            project_type=ProjectType(model.project_type),
            status=ProjectStatus(model.status),
            description=model.description,
            window_size=model.window_size,
            target_column=model.target_column,
            models_path=model.models_path,
            training_metrics=model.training_metrics,
            created_at=model.created_at,
            updated_at=model.updated_at,
            deleted=model.deleted,
            deleted_at=model.deleted_at,
        )

    async def get_user_projects(self, user_id: UUID) -> list[ProjectEntity]:
        stmt = select(Project).where(
            Project.user_id == user_id,
            Project.deleted == False,
        ).order_by(Project.created_at.desc())
        
        result = await self.session.execute(stmt)
        models = result.scalars().all()
        
        return [
            ProjectEntity(
                id=m.id,
                user_id=m.user_id,
                name=m.name,
                project_type=ProjectType(m.project_type),
                status=ProjectStatus(m.status),
                description=m.description,
                window_size=m.window_size,
                target_column=m.target_column,
                models_path=m.models_path,
                training_metrics=m.training_metrics,
                created_at=m.created_at,
                updated_at=m.updated_at,
                deleted=m.deleted,
                deleted_at=m.deleted_at,
            )
            for m in models
        ]

    async def update(self, project: ProjectEntity) -> ProjectEntity:
        stmt = select(Project).where(Project.id == project.id)
        result = await self.session.execute(stmt)
        model = result.scalar_one()
        
        model.status = project.status.value
        model.models_path = project.models_path
        model.training_metrics = project.training_metrics
        model.description = project.description
        
        await self.session.flush()
        return project


class TrainingConfigRepository(AbstractTrainingConfigRepository):
    def __init__(self, session: AsyncSession):
        self.session = session

    async def add(self, config: TrainingConfigEntity) -> TrainingConfigEntity:
        model = TrainingConfig(
            id=config.id,
            project_id=config.project_id,
            models=config.models,
            contamination=config.contamination,
            arima_order=list(config.arima_order) if config.arima_order else None,
            sarima_order=list(config.sarima_order) if config.sarima_order else None,
            sarima_seasonal_order=list(config.sarima_seasonal_order) if config.sarima_seasonal_order else None,
            created_at=config.created_at,
            updated_at=config.updated_at,
        )
        self.session.add(model)
        await self.session.flush()
        return config

    async def get_by_project_id(self, project_id: UUID) -> list[TrainingConfigEntity]:
        stmt = select(TrainingConfig).where(
            TrainingConfig.project_id == project_id,
            TrainingConfig.deleted == False,
        )
        result = await self.session.execute(stmt)
        models = result.scalars().all()
        
        return [
            TrainingConfigEntity(
                id=m.id,
                project_id=m.project_id,
                models=m.models,
                contamination=m.contamination,
                arima_order=tuple(m.arima_order) if m.arima_order else (2, 1, 2),
                sarima_order=tuple(m.sarima_order) if m.sarima_order else (1, 1, 1),
                sarima_seasonal_order=tuple(m.sarima_seasonal_order) if m.sarima_seasonal_order else (1, 0, 1, 6),
                created_at=m.created_at,
                updated_at=m.updated_at,
                deleted=m.deleted,
                deleted_at=m.deleted_at,
            )
            for m in models
        ]


class TrainingRunRepository(AbstractTrainingRunRepository):
    def __init__(self, session: AsyncSession):
        self.session = session

    async def add(self, run: TrainingRunEntity) -> TrainingRunEntity:
        model = TrainingRun(
            id=run.id,
            project_id=run.project_id,
            config_id=run.config_id,
            status=run.status.value,
            progress=run.progress,
            error=run.error,
            started_at=run.started_at,
            completed_at=run.completed_at,
            trained_models=run.trained_models,
            metrics=run.metrics,
            created_at=run.created_at,
            updated_at=run.updated_at,
        )
        self.session.add(model)
        await self.session.flush()
        return run

    async def get_by_id(self, run_id: UUID) -> TrainingRunEntity | None:
        stmt = select(TrainingRun).where(TrainingRun.id == run_id)
        result = await self.session.execute(stmt)
        model = result.scalar_one_or_none()
        
        if not model:
            return None
        
        return TrainingRunEntity(
            id=model.id,
            project_id=model.project_id,
            config_id=model.config_id,
            status=RunStatus(model.status),
            progress=model.progress,
            error=model.error,
            started_at=model.started_at,
            completed_at=model.completed_at,
            trained_models=model.trained_models,
            metrics=model.metrics,
            created_at=model.created_at,
            updated_at=model.updated_at,
            deleted=model.deleted,
            deleted_at=model.deleted_at,
        )

    async def get_latest_by_project(self, project_id: UUID) -> TrainingRunEntity | None:
        stmt = (
            select(TrainingRun)
            .where(TrainingRun.project_id == project_id)
            .order_by(TrainingRun.created_at.desc())
            .limit(1)
        )
        result = await self.session.execute(stmt)
        model = result.scalar_one_or_none()
        
        if not model:
            return None
        
        return TrainingRunEntity(
            id=model.id,
            project_id=model.project_id,
            config_id=model.config_id,
            status=RunStatus(model.status),
            progress=model.progress,
            error=model.error,
            started_at=model.started_at,
            completed_at=model.completed_at,
            trained_models=model.trained_models,
            metrics=model.metrics,
            created_at=model.created_at,
            updated_at=model.updated_at,
            deleted=model.deleted,
            deleted_at=model.deleted_at,
        )

    async def update(self, run: TrainingRunEntity) -> TrainingRunEntity:
        stmt = select(TrainingRun).where(TrainingRun.id == run.id)
        result = await self.session.execute(stmt)
        model = result.scalar_one()
        
        model.status = run.status.value
        model.progress = run.progress
        model.error = run.error
        model.started_at = run.started_at
        model.completed_at = run.completed_at
        model.trained_models = run.trained_models
        model.metrics = run.metrics
        
        await self.session.flush()
        return run


class TestRunRepository(AbstractTestRunRepository):
    def __init__(self, session: AsyncSession):
        self.session = session

    async def add(self, run: TestRunEntity) -> TestRunEntity:
        model = TestRun(
            id=run.id,
            project_id=run.project_id,
            file_id=run.file_id,
            status=run.status.value,
            models_used=run.models_used,
            results=run.results,
            error=run.error,
            started_at=run.started_at,
            completed_at=run.completed_at,
            created_at=run.created_at,
            updated_at=run.updated_at,
        )
        self.session.add(model)
        await self.session.flush()
        return run

    async def get_by_id(self, run_id: UUID) -> TestRunEntity | None:
        stmt = select(TestRun).where(TestRun.id == run_id)
        result = await self.session.execute(stmt)
        model = result.scalar_one_or_none()
        
        if not model:
            return None
        
        return TestRunEntity(
            id=model.id,
            project_id=model.project_id,
            file_id=model.file_id,
            status=RunStatus(model.status),
            models_used=model.models_used,
            results=model.results,
            error=model.error,
            started_at=model.started_at,
            completed_at=model.completed_at,
            created_at=model.created_at,
            updated_at=model.updated_at,
            deleted=model.deleted,
            deleted_at=model.deleted_at,
        )

    async def get_by_project_id(self, project_id: UUID) -> list[TestRunEntity]:
        stmt = (
            select(TestRun)
            .where(TestRun.project_id == project_id)
            .order_by(TestRun.created_at.desc())
        )
        result = await self.session.execute(stmt)
        models = result.scalars().all()
        
        return [
            TestRunEntity(
                id=m.id,
                project_id=m.project_id,
                file_id=m.file_id,
                status=RunStatus(m.status),
                models_used=m.models_used,
                results=m.results,
                error=m.error,
                started_at=m.started_at,
                completed_at=m.completed_at,
                created_at=m.created_at,
                updated_at=m.updated_at,
                deleted=m.deleted,
                deleted_at=m.deleted_at,
            )
            for m in models
        ]

    async def update(self, run: TestRunEntity) -> TestRunEntity:
        stmt = select(TestRun).where(TestRun.id == run.id)
        result = await self.session.execute(stmt)
        model = result.scalar_one()
        
        model.status = run.status.value
        model.results = run.results
        model.error = run.error
        model.completed_at = run.completed_at
        
        await self.session.flush()
        return run