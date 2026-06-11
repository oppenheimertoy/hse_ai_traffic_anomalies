import asyncio
import os
from pathlib import Path

import mlflow
from mlflow.exceptions import MlflowException
from mlflow.tracking import MlflowClient

from tap.settings import Settings


def setup_mlflow_env(settings: Settings) -> None:
    """Артефакты MLflow лежат в MinIO — boto3 берёт доступ из env."""
    scheme = "https" if settings.s3_secure else "http"
    os.environ.setdefault(
        "MLFLOW_S3_ENDPOINT_URL",
        f"{scheme}://{settings.s3_endpoint}",
    )
    os.environ.setdefault("AWS_ACCESS_KEY_ID", settings.s3_access_key)
    os.environ.setdefault("AWS_SECRET_ACCESS_KEY", settings.s3_secret_key)


def base_model_name(label: str) -> str:
    return f"tap-base-{label}"


def tenant_model_name(tenant_id: str, label: str) -> str:
    return f"tap-tenant-{tenant_id}-{label}"


class ModelRegistry:
    """Обёртка над Model Registry: версия по alias + скачивание бандла."""

    def __init__(self, settings: Settings) -> None:
        setup_mlflow_env(settings)
        self._client = MlflowClient(tracking_uri=settings.mlflow_tracking_uri)

    def current_version_sync(self, name: str) -> str | None:
        try:
            return self._client.get_model_version_by_alias(name, "current").version
        except MlflowException:
            return None

    async def current_version(self, name: str) -> str | None:
        return await asyncio.to_thread(self.current_version_sync, name)

    def download_bundle_sync(self, name: str, version: str, dest: Path) -> Path:
        local = mlflow.artifacts.download_artifacts(
            artifact_uri=f"models:/{name}/{version}",
            dst_path=str(dest),
        )
        return Path(local)

    async def download_bundle(self, name: str, version: str, dest: Path) -> Path:
        return await asyncio.to_thread(self.download_bundle_sync, name, version, dest)


def register_bundle(
    settings: Settings,
    experiment: str,
    model_name: str,
    bundle_dir: Path,
    params: dict,
    metrics: dict,
) -> str:
    """Логирует бандл как run-артефакт и двигает alias current."""
    setup_mlflow_env(settings)
    mlflow.set_tracking_uri(settings.mlflow_tracking_uri)
    mlflow.set_experiment(experiment)
    with mlflow.start_run() as run:
        if params:
            mlflow.log_params(params)
        if metrics:
            mlflow.log_metrics(metrics)
        mlflow.log_artifacts(str(bundle_dir), artifact_path="bundle")
        version = mlflow.register_model(
            f"runs:/{run.info.run_id}/bundle",
            model_name,
        ).version
    client = MlflowClient(tracking_uri=settings.mlflow_tracking_uri)
    client.set_registered_model_alias(model_name, "current", version)
    return version
