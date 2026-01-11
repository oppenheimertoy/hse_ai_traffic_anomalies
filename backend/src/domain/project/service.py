from datetime import datetime
from uuid import UUID, uuid4

from src.config import CONFIG
from src.domain.project.dto import (
    ProjectCreateDTO,
    QuickAnalysisDTO,
    TestRunDTO,
    TrainingConfigDTO,
)
from src.domain.project.entity import (
    Project,
    ProjectStatus,
    ProjectType,
    RunStatus,
    TestRun,
    TrainingConfig,
    TrainingRun,
)
from src.domain.project.error import (
    ProjectAccessDeniedError,
    ProjectNotFoundError,
    ProjectNotTrainedError,
)
from src.domain.uow import AbstractUnitOfWork


class ProjectService:
    """business logic for project management"""

    @staticmethod
    async def create_project(
        uow: AbstractUnitOfWork,
        dto: ProjectCreateDTO,
    ) -> Project:
        """create new project (quick or custom)"""
        project = Project(
            id=uuid4(),
            user_id=dto.user_id,
            name=dto.name,
            project_type=dto.project_type,
            status=ProjectStatus.CREATED,
            description=dto.description,
            window_size=dto.window_size,
            target_column=dto.target_column,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
            deleted=False,
            deleted_at=None,
        )

        async with uow:
            project = await uow.projects.add(project)
            await uow.commit()

        return project

    @staticmethod
    async def create_quick_analysis(
        uow: AbstractUnitOfWork,
        dto: QuickAnalysisDTO,
    ) -> tuple[Project, TestRun]:
        """create quick analysis project and test run"""
        project_name = dto.name or f"Quick Analysis {datetime.utcnow().isoformat()}"

        project = Project(
            id=uuid4(),
            user_id=dto.user_id,
            name=project_name,
            project_type=ProjectType.QUICK,
            status=ProjectStatus.PROCESSING,
            window_size=CONFIG.DEFAULT_WINDOW_SIZE,
            target_column=CONFIG.DEFAULT_TARGET_COLUMN,
            models_path=CONFIG.DEFAULT_MODELS_PATH,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
            deleted=False,
            deleted_at=None,
        )

        test_run = TestRun(
            id=uuid4(),
            project_id=project.id,
            file_id=dto.file_id,
            status=RunStatus.PENDING,
            models_used=CONFIG.DEFAULT_MODELS,
            started_at=datetime.utcnow(),
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
            deleted=False,
            deleted_at=None,
        )

        async with uow:
            project = await uow.projects.add(project)
            test_run = await uow.test_runs.add(test_run)
            await uow.commit()

        return project, test_run

    @staticmethod
    async def get_project(
        uow: AbstractUnitOfWork,
        project_id: UUID,
        user_id: UUID,
    ) -> Project:
        """get project with access check"""
        async with uow:
            project = await uow.projects.get_by_id(project_id)

        if not project:
            raise ProjectNotFoundError(f"Project {project_id} not found")

        if project.user_id != user_id:
            raise ProjectAccessDeniedError("Access denied")

        return project

    @staticmethod
    async def create_training_config(
        uow: AbstractUnitOfWork,
        dto: TrainingConfigDTO,
    ) -> TrainingConfig:
        """create training configuration"""
        config = TrainingConfig(
            id=uuid4(),
            project_id=dto.project_id,
            models=dto.models,
            contamination=dto.contamination,
            arima_order=dto.arima_order,
            sarima_order=dto.sarima_order,
            sarima_seasonal_order=dto.sarima_seasonal_order,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )

        async with uow:
            config = await uow.training_configs.add(config)
            await uow.commit()

        return config

    @staticmethod
    async def start_training_run(
        uow: AbstractUnitOfWork,
        project_id: UUID,
        config_id: UUID,
    ) -> TrainingRun:
        """create and start training run"""
        run = TrainingRun(
            id=uuid4(),
            project_id=project_id,
            config_id=config_id,
            status=RunStatus.PENDING,
            progress=0.0,
            started_at=datetime.utcnow(),
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )

        async with uow:
            # update project status
            project = await uow.projects.get_by_id(project_id)
            project.status = ProjectStatus.TRAINING
            await uow.projects.update(project)

            run = await uow.training_runs.add(run)
            await uow.commit()

        return run

    @staticmethod
    async def update_training_run_progress(
        uow: AbstractUnitOfWork,
        run_id: UUID,
        progress: float,
        status: RunStatus | None = None,
    ) -> TrainingRun:
        """update training progress"""
        async with uow:
            run = await uow.training_runs.get_by_id(run_id)
            if not run:
                raise ProjectNotFoundError(f"Training run {run_id} not found")

            run.progress = progress
            if status:
                run.status = status

            if status == RunStatus.COMPLETED:
                run.completed_at = datetime.utcnow()

            run = await uow.training_runs.update(run)
            await uow.commit()

        return run

    @staticmethod
    async def complete_training_run(
        uow: AbstractUnitOfWork,
        run_id: UUID,
        trained_models: dict[str, str],
        metrics: dict,
    ) -> TrainingRun:
        """mark training as completed"""
        async with uow:
            run = await uow.training_runs.get_by_id(run_id)
            if not run:
                raise ProjectNotFoundError(f"Training run {run_id} not found")

            run.status = RunStatus.COMPLETED
            run.progress = 1.0
            run.trained_models = trained_models
            run.metrics = metrics
            run.completed_at = datetime.utcnow()

            # update project
            project = await uow.projects.get_by_id(run.project_id)
            project.status = ProjectStatus.TRAINED
            project.models_path = f"projects/{run.project_id}/models"
            project.training_metrics = metrics

            run = await uow.training_runs.update(run)
            await uow.projects.update(project)
            await uow.commit()

        return run

    @staticmethod
    async def create_test_run(
        uow: AbstractUnitOfWork,
        dto: TestRunDTO,
    ) -> TestRun:
        """create test run for anomaly detection"""
        async with uow:
            project = await uow.projects.get_by_id(dto.project_id)
            if not project:
                raise ProjectNotFoundError(f"Project {dto.project_id} not found")

            if project.project_type == ProjectType.CUSTOM:
                if project.status != ProjectStatus.TRAINED:
                    raise ProjectNotTrainedError("Project not trained yet")

            test_run = TestRun(
                id=uuid4(),
                project_id=dto.project_id,
                file_id=dto.file_id,
                status=RunStatus.PENDING,
                models_used=dto.models_used,
                started_at=datetime.utcnow(),
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )

            test_run = await uow.test_runs.add(test_run)
            await uow.commit()

        return test_run

    @staticmethod
    async def complete_test_run(
        uow: AbstractUnitOfWork,
        run_id: UUID,
        results: dict,
    ) -> TestRun:
        """save test run results"""
        async with uow:
            run = await uow.test_runs.get_by_id(run_id)
            if not run:
                raise ProjectNotFoundError(f"Test run {run_id} not found")

            run.status = RunStatus.COMPLETED
            run.results = results
            run.completed_at = datetime.utcnow()

            run = await uow.test_runs.update(run)
            await uow.commit()

        return run