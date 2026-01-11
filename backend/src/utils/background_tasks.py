import asyncio
from pathlib import Path
from uuid import UUID

from core.time_series.wrapper import AnomaliesDetector

from src.application.usecase import Usecase
from src.config import CONFIG


async def run_quick_analysis_task(
    test_run_id: UUID,
    file_url: str,
    usecase: Usecase,
):
    """background task for quick analysis"""
    local_path = Path(f"/tmp/{test_run_id}.pcap")

    try:
        # download file from minio
        await usecase.storage.download_file(file_url, str(local_path))

        # run quick analysis
        detector = AnomaliesDetector(window_size=CONFIG.DEFAULT_WINDOW_SIZE)

        results = await asyncio.to_thread(
            detector.quick_detect,
            pcap_path=local_path,
            models=CONFIG.DEFAULT_MODELS,
            target_col=CONFIG.DEFAULT_TARGET_COLUMN,
        )

        # save results
        from src.domain.project.service import ProjectService

        await ProjectService.complete_test_run(
            usecase.uow,
            test_run_id,
            results,
        )

    except Exception as e:
        # mark as failed
        async with usecase.uow as uow:
            run = await uow.test_runs.get_by_id(test_run_id)
            run.status = "failed"
            run.error = str(e)
            await uow.test_runs.update(run)
            await uow.commit()

    finally:
        if local_path.exists():
            local_path.unlink()


async def run_training_task(
    run_id: UUID,
    project_id: UUID,
    config: dict,
    usecase: Usecase,
):
    """background task for training custom models"""
    temp_dir = Path(f"/tmp/project_{project_id}_training")
    temp_dir.mkdir(exist_ok=True)

    try:
        # update status
        from src.domain.project.entity import RunStatus

        await usecase.update_training_run_progress(run_id, 0.1, RunStatus.RUNNING.value)

        # get training files
        async with usecase.uow as uow:
            project = await uow.projects.get_by_id(project_id)

            # get project files with type="training"
            from sqlalchemy import select

            from src.adapters.database.models import FileModel, ProjectFileModel

            stmt = (
                select(FileModel)
                .join(ProjectFileModel)
                .where(
                    ProjectFileModel.project_id == project_id,
                    ProjectFileModel.file_type == "training",
                )
            )
            result = await uow.session.execute(stmt)
            training_files = result.scalars().all()

        if not training_files:
            raise ValueError("No training files found")

        # download all training files
        train_pcap_paths = []
        for idx, file_model in enumerate(training_files):
            local_path = temp_dir / f"train_{idx}.pcap"
            await usecase.storage.download_file(file_model.file_url, str(local_path))
            train_pcap_paths.append(local_path)

        await usecase.update_training_run_progress(run_id, 0.3, None)

        # train models
        detector = AnomaliesDetector(window_size=project.window_size)

        training_result = await asyncio.to_thread(
            detector.train_models,
            train_pcap_paths=train_pcap_paths,
            models=config["models"],
            target_col=config.get("target_col", "packet_count"),
            contamination=config.get("contamination", 0.05),
            output_dir=temp_dir / "models",
        )

        await usecase.update_training_run_progress(run_id, 0.8, None)

        # upload models to minio
        trained_models_paths = {}
        models_dir = temp_dir / "models"

        for model_name, local_model_path in training_result["trained_models"].items():
            minio_path = f"projects/{project_id}/models/{model_name}/{Path(local_model_path).name}"
            await usecase.storage.upload_file(local_model_path, minio_path)
            trained_models_paths[model_name] = minio_path

        # complete training
        from src.domain.project.service import ProjectService

        await ProjectService.complete_training_run(
            usecase.uow,
            run_id,
            trained_models_paths,
            training_result["metrics"],
        )

    except Exception as e:
        async with usecase.uow as uow:
            run = await uow.training_runs.get_by_id(run_id)
            run.status = "failed"
            run.error = str(e)
            await uow.training_runs.update(run)
            await uow.commit()

    finally:
        # cleanup
        import shutil

        if temp_dir.exists():
            shutil.rmtree(temp_dir)


async def run_test_task(
    test_run_id: UUID,
    project_id: UUID,
    file_url: str,
    usecase: Usecase,
):
    """background task for testing with trained models"""
    local_path = Path(f"/tmp/{test_run_id}_test.pcap")

    try:
        # get project
        async with usecase.uow as uow:
            project = await uow.projects.get_by_id(project_id)
            test_run = await uow.test_runs.get_by_id(test_run_id)

        # download test file
        await usecase.storage.download_file(file_url, str(local_path))

        # download trained models
        models_dir = Path(f"/tmp/project_{project_id}_models")
        models_dir.mkdir(exist_ok=True)

        for model_name in test_run.models_used:
            # list files in minio for this model
            model_prefix = f"projects/{project_id}/models/{model_name}/"
            model_files = await usecase.storage.list_files(model_prefix)

            for minio_path in model_files:
                filename = Path(minio_path).name
                local_model_path = models_dir / f"{model_name}.{filename.split('.')[-1]}"
                await usecase.storage.download_file(minio_path, str(local_model_path))

        # run prediction
        detector = AnomaliesDetector(window_size=project.window_size)

        results = await asyncio.to_thread(
            detector.predict_with_trained_models,
            test_pcap_path=local_path,
            models_dir=models_dir,
            model_names=test_run.models_used,
            target_col=project.target_column,
        )

        # save results
        from src.domain.project.service import ProjectService

        await ProjectService.complete_test_run(
            usecase.uow,
            test_run_id,
            results,
        )

    except Exception as e:
        async with usecase.uow as uow:
            run = await uow.test_runs.get_by_id(test_run_id)
            run.status = "failed"
            run.error = str(e)
            await uow.test_runs.update(run)
            await uow.commit()

    finally:
        # cleanup
        if local_path.exists():
            local_path.unlink()
        models_dir_path = Path(f"/tmp/project_{project_id}_models")
        if models_dir_path.exists():
            import shutil

            shutil.rmtree(models_dir_path)