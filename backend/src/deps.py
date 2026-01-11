from fastapi import APIRouter, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from core.time_series.wrapper import AnomaliesDetector
from src.adapters.database.sqlalchemy import make_sqla_session
from src.adapters.storage.minio import MinioStorage
from src.adapters.uow import UnitOfWork
from src.api.http.v1.middleware import JwtAuthMiddleware, add_exception_handlers
from src.application.usecase import Usecase
from src.config import CONFIG
from src.domain.auth.service import AuthService
from src.domain.file.service import FileService
from src.domain.user.service import UserService


def make_storage() -> MinioStorage:
    return MinioStorage(
        endpoint=CONFIG.MINIO_ENDPOINT,
        access_key=CONFIG.MINIO_ACCESS_KEY,
        secret_key=CONFIG.MINIO_SECRET_KEY,
    )


def make_uow() -> UnitOfWork:
    return UnitOfWork(session_factory=make_sqla_session)


def make_user_service() -> UserService:
    return UserService()


def make_auth_service() -> AuthService:
    return AuthService()


def make_file_service() -> FileService:
    return FileService()


def make_usecase() -> Usecase:
    return Usecase(
        uow=make_uow(),
        storage=make_storage(),
        user_service=make_user_service(),
        auth_service=make_auth_service(),
        file_service=make_file_service(),
    )


def make_app(api_router: APIRouter) -> FastAPI:
    app = FastAPI()
    app.include_router(api_router)
    add_exception_handlers(app)
    app.add_middleware(
        JwtAuthMiddleware,
        authentication_service=make_auth_service(),
        excluded_paths=(
            "/api/v1/health",
            "/api/v1/auth/token",
            "/api/v1/auth/refresh",
            "/api/v1/users/register",
            "/docs",
            "/openapi.json",
            "/redoc",
        ),
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Access-Token", "X-Refresh-Token"],
    )

    return app
