from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response

from tap.collector_api.auth import SensorAuth
from tap.collector_api.routes.ingest import router as ingest_router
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
        app.state.settings = settings
        app.state.producer = producer
        app.state.auth = SensorAuth(pool, settings)
        app.state.ready = True
        try:
            yield
        finally:
            app.state.ready = False
            await producer.flush()
            await producer.stop()
            await pool.close()

    app = FastAPI(title="tap collector api", lifespan=lifespan)
    app.include_router(ingest_router)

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
