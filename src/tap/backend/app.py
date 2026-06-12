from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from tap.backend.mikrotik.client import MikroTikClient
from tap.backend.routes.auth import router as auth_router
from tap.backend.routes.experiments import router as experiments_router
from tap.backend.routes.files import router as files_router
from tap.backend.routes.router import router as router_router
from tap.backend.routes.telemetry import router as telemetry_router
from tap.backend.routes.users import router as users_router
from tap.common.avro.serde import AvroSerde
from tap.common.kafka.producer import AvroProducer
from tap.common.storage.pg import create_pool
from tap.settings import Settings


def create_app(settings: Settings) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):  # noqa: ANN202
        serde = AvroSerde(settings.schema_registry_url, settings.schemas_dir)
        producer = AvroProducer(settings, serde)
        await producer.start()
        pool = await create_pool(settings)
        mikrotik = MikroTikClient(settings)
        app.state.settings = settings
        app.state.producer = producer
        app.state.pool = pool
        app.state.mikrotik = mikrotik
        app.state.ready = True
        try:
            yield
        finally:
            app.state.ready = False
            await mikrotik.close()
            await producer.flush()
            await producer.stop()
            await pool.close()

    app = FastAPI(title="tap backend api", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.backend_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        # фронт забирает обновлённые токены из этих заголовков
        expose_headers=["X-Access-Token", "X-Refresh-Token"],
    )
    for router in (
        auth_router,
        users_router,
        files_router,
        router_router,
        experiments_router,
        telemetry_router,
    ):
        app.include_router(router, prefix="/api/v1")

    @app.get("/healthz")
    async def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz(request: Request, response: Response) -> dict:
        if not getattr(request.app.state, "ready", False):
            response.status_code = 503
            return {"status": "not ready"}
        return {"status": "ok"}

    return app
