import hashlib
from uuid import UUID

from src.adapters.storage.minio import MinioStorage
from src.domain.auth.dto import TokenCreateDTO
from src.domain.auth.entity import Token
from src.domain.auth.service import AuthService
from src.domain.file.dto import FileCreateDTO
from src.domain.file.entity import File
from src.domain.file.service import FileService
from src.domain.project.dto import (
    ProjectCreateDTO,
    QuickAnalysisDTO,
    TestRunDTO,
    TrainingConfigDTO,
)
from src.domain.project.entity import ProjectType, RunStatus
from src.domain.project.error import ProjectAccessDeniedError, ProjectNotFoundError
from src.domain.project.service import ProjectService
from src.domain.uow import AbstractUnitOfWork
from src.domain.user.dto import UserCreateDTO
from src.domain.user.entity import User
from src.domain.user.error import UserNotFoundError, UserValidationError
from src.domain.user.service import UserService


class Usecase:
    def __init__(
        self,
        uow: AbstractUnitOfWork,
        storage: MinioStorage,
        user_service: UserService,
        auth_service: AuthService,
        file_service: FileService,
    ):
        self.uow = uow
        self.storage = storage
        self.user_service = user_service
        self.auth_service = auth_service
        self.file_service = file_service

    # User methods
    async def create_user(self, username: str, password: str) -> User:
        """Create new user with hashed password"""
        # Hash password before storing
        hashed_password = hashlib.sha256(password.encode()).hexdigest()

        dto = UserCreateDTO(username=username, password=hashed_password)
        async with self.uow as uow:
            user = await self.user_service.create_user(uow, dto)
            await uow.commit()
        return user

    async def login_user(self, username: str, password: str) -> User:
        """Login user with password verification"""
        async with self.uow as uow:
            user = await self.user_service.get_user_by_username(uow, username)

            if not user:
                raise UserNotFoundError(f"User {username} not found")

            # Hash password and compare
            hashed_password = hashlib.sha256(password.encode()).hexdigest()
            if user.password != hashed_password:
                raise UserValidationError("Invalid password")

            return user

    async def get_user_by_id(self, user_id: UUID) -> User | None:
        async with self.uow as uow:
            return await self.user_service.get_user_by_id(uow, user_id)

    async def get_user_by_username(self, username: str) -> User | None:
        async with self.uow as uow:
            return await self.user_service.get_user_by_username(uow, username)

    # Auth methods
    async def authenticate(self, method: str, content: str):
        """Authenticate using AuthService.authenticate"""
        return await self.auth_service.authenticate(method, content)

    def create_access_token(self, username: str, user_id: str) -> str:
        return self.auth_service.create_access_token(username, user_id)

    def create_refresh_token(self, username: str, user_id: str) -> str:
        return self.auth_service.create_refresh_token(username, user_id)

    async def create_basic_token(self, dto: TokenCreateDTO) -> Token:
        async with self.uow as uow:
            token = await self.auth_service.create_basic_token(uow, dto)
            await uow.commit()
        return token

    async def get_user_tokens(self, user_id: UUID) -> list[Token]:
        async with self.uow as uow:
            return await self.auth_service.get_user_tokens(uow, user_id)

    # File methods
    async def save_file(self, user_id: UUID, filename: str, content: bytes) -> File:
        """Save file using FileService.store_file_meta"""
        dto = FileCreateDTO(
            user_id=user_id,
            filename=filename,
            file=content,
            file_url=None,  # will be set by service
        )
        async with self.uow as uow:
            file_entity = await self.file_service.store_file_meta(uow, self.storage, dto)
            await uow.commit()
        return file_entity

    async def get_file_by_id(self, file_id: UUID) -> File | None:
        async with self.uow as uow:
            return await self.file_service.get_file_meta(uow, self.storage, file_id)

    async def get_user_files(self, user_id: UUID) -> list[File]:
        async with self.uow as uow:
            return await uow.files.get_by_user(user_id)

    # Project methods
    async def create_project(
        self,
        user_id: UUID,
        name: str,
        project_type: str,
        description: str | None = None,
        window_size: int = 10,
        target_column: str = "packet_count",
    ):
        dto = ProjectCreateDTO(
            user_id=user_id,
            name=name,
            project_type=ProjectType(project_type),
            description=description,
            window_size=window_size,
            target_column=target_column,
        )
        return await ProjectService.create_project(self.uow, dto)

    async def create_quick_analysis(
        self, user_id: UUID, file_id: UUID, name: str | None = None
    ):
        dto = QuickAnalysisDTO(user_id=user_id, file_id=file_id, name=name)
        return await ProjectService.create_quick_analysis(self.uow, dto)

    async def get_project(self, project_id: UUID, user_id: UUID):
        return await ProjectService.get_project(self.uow, project_id, user_id)

    async def get_user_projects(self, user_id: UUID):
        async with self.uow as uow:
            return await uow.projects.get_user_projects(user_id)

    async def start_training(
        self,
        project_id: UUID,
        user_id: UUID,
        models: list[str],
        contamination: float = 0.05,
    ):
        # verify access
        await self.get_project(project_id, user_id)

        # create config
        config_dto = TrainingConfigDTO(
            project_id=project_id,
            models=models,
            contamination=contamination,
        )
        config = await ProjectService.create_training_config(self.uow, config_dto)

        # start run
        run = await ProjectService.start_training_run(
            self.uow,
            project_id,
            config.id,
        )

        return run

    async def create_test_run(
        self,
        project_id: UUID,
        user_id: UUID,
        file_id: UUID,
        models_used: list[str],
    ):
        # verify access
        await self.get_project(project_id, user_id)

        dto = TestRunDTO(
            project_id=project_id,
            file_id=file_id,
            models_used=models_used,
        )
        return await ProjectService.create_test_run(self.uow, dto)

    async def get_test_run_results(self, run_id: UUID, user_id: UUID):
        async with self.uow as uow:
            run = await uow.test_runs.get_by_id(run_id)
            if not run:
                raise ProjectNotFoundError(f"Test run {run_id} not found")

            # verify access
            project = await uow.projects.get_by_id(run.project_id)
            if project.user_id != user_id:
                raise ProjectAccessDeniedError("Access denied")

            return run

    async def update_training_run_progress(
        self,
        run_id: UUID,
        progress: float,
        status: str | None = None,
    ):
        return await ProjectService.update_training_run_progress(
            self.uow,
            run_id,
            progress,
            RunStatus(status) if status else None,
        )
