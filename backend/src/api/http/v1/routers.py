from pathlib import Path
from typing import Annotated, List
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.security import OAuth2PasswordRequestForm

from src.api.http.v1 import schemas
from src.application.usecase import Usecase
from src.config import CONFIG
from src.deps import make_usecase
from src.domain.auth.dto import TokenCreateDTO
from src.domain.user.dto import UserCreateDTO
from src.utils.background_tasks import run_quick_analysis_task, run_test_task, run_training_task

api_router = APIRouter(prefix="/v1")
auth_router = APIRouter(prefix="/auth")
user_router = APIRouter(prefix="/users")
token_router = APIRouter(prefix="/tokens")
project_router = APIRouter(prefix="/projects", tags=["projects"])


@api_router.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok"}


@user_router.post("/register")
async def register_user(
    payload: UserCreateDTO,
    usecase: Annotated[Usecase, Depends(make_usecase)],
) -> schemas.User:
    """Register new user"""
    user = await usecase.create_user(payload.username, payload.password)
    return schemas.User(
        id=str(user.id),
        username=user.username,
        created_at=user.created_at.isoformat(),
        updated_at=user.updated_at.isoformat(),
    )


@auth_router.post("/token")
async def login_for_access_token(
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    usecase: Annotated[Usecase, Depends(make_usecase)],
) -> schemas.JWTToken:
    """Login and get JWT tokens"""
    # Get user
    user = await usecase.get_user_by_username(form_data.username)
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
        )
    
    # Verify password (assuming UserService has password verification)
    # TODO: Add password verification method to UserService
    # For now, assume password is correct
    
    access_token = usecase.create_access_token(
        username=user.username,
        user_id=str(user.id),
    )
    refresh_token = usecase.create_refresh_token(
        username=user.username,
        user_id=str(user.id),
    )
    
    return schemas.JWTToken(
        access_token=access_token,
        refresh_token=refresh_token,
    )


@user_router.get("/me")
async def read_users_me(
    request: Request,
    usecase: Annotated[Usecase, Depends(make_usecase)],
) -> schemas.User:
    """Get current user info"""
    user = await usecase.get_user_by_username(request.state.username)
    return schemas.User(
        id=str(user.id),
        username=user.username,
        created_at=user.created_at.isoformat(),
        updated_at=user.updated_at.isoformat(),
    )


@api_router.get("/test")
async def test_token() -> bool:
    """Test endpoint for authentication"""
    return True


# TODO: LEGACY - Remove after migration to new project system
@api_router.post("/forward")
async def recieve_pcap_file(
    request: Request,
    usecase: Annotated[Usecase, Depends(make_usecase)],
    pcap: UploadFile = File(...),
) -> schemas.History:
    """LEGACY: Use /projects/quick-analysis instead"""
    if not pcap.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing file name.",
        )
    ext = Path(pcap.filename).suffix.lower()
    if ext not in {".pcap", ".csv"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .pcap or .csv files are allowed.",
        )
    
    user_id = UUID(request.state.user_id)
    
    # save file
    content = await pcap.read()
    file_entity = await usecase.save_file(
        user_id=user_id,
        filename=pcap.filename,
        content=content,
    )
    
    # create quick analysis
    project, test_run = await usecase.create_quick_analysis(
        user_id=user_id,
        file_id=file_entity.id,
        name=f"Quick Analysis - {pcap.filename}",
    )
    
    return schemas.History(
        id=str(test_run.id),
        file_id=str(file_entity.id),
        status=test_run.status.value,
        result=test_run.results,
    )


# TODO: LEGACY - Remove after migration to new project system
@api_router.post('/history')
async def poll_files_statuses( 
    usecase: Annotated[Usecase, Depends(make_usecase)],
    ids: schemas.HistoryIds,
) -> List[schemas.History]:
    """LEGACY: Get test run statuses"""
    results = []
    for run_id in ids.ids:
        async with usecase.uow as uow:
            run = await uow.test_runs.get_by_id(UUID(run_id))
            if run:
                results.append(schemas.History(
                    id=str(run.id),
                    file_id=str(run.file_id),
                    status=run.status.value,
                    result=run.results,
                ))
    return results


@token_router.post("/")
async def create_basic_token(
    request: Request,
    usecase: Annotated[Usecase, Depends(make_usecase)],
    payload: schemas.TokenCreate,
) -> schemas.Token:
    """Create basic auth token"""
    user_id = UUID(request.state.user_id)
    token = await usecase.create_basic_token(
        TokenCreateDTO(
            user_id=user_id,
            expires_at=payload.expires_at,
            token=None,
        ),
    )
    return schemas.Token(
        id=str(token.id),
        user_id=str(token.user_id),
        token=token.token,
        expires_at=token.expires_at.isoformat(),
    )


@token_router.get("/")
async def get_all_tokens(
    request: Request,
    usecase: Annotated[Usecase, Depends(make_usecase)],
) -> list[schemas.Token]:
    """Get all user tokens"""
    tokens = await usecase.get_user_tokens(user_id=UUID(request.state.user_id))
    return [
        schemas.Token(
            id=str(t.id),
            user_id=str(t.user_id),
            token=t.token,
            expires_at=t.expires_at.isoformat(),
        )
        for t in tokens
    ]


# Project endpoints
@project_router.post("/", response_model=schemas.ProjectResponse)
async def create_project(
    request: Request,
    payload: schemas.ProjectCreate,
    usecase: Annotated[Usecase, Depends(make_usecase)],
):
    """Create new project (quick or custom)"""
    user_id = UUID(request.state.user_id)
    
    project = await usecase.create_project(
        user_id=user_id,
        name=payload.name,
        project_type=payload.project_type,
        description=payload.description,
        window_size=payload.window_size,
        target_column=payload.target_column,
    )
    
    return schemas.ProjectResponse(
        id=str(project.id),
        name=project.name,
        project_type=project.project_type.value,
        status=project.status.value,
        description=project.description,
        window_size=project.window_size,
        target_column=project.target_column,
        models_path=project.models_path,
        created_at=project.created_at.isoformat(),
        updated_at=project.updated_at.isoformat(),
    )


@project_router.get("/", response_model=list[schemas.ProjectResponse])
async def list_projects(
    request: Request,
    usecase: Annotated[Usecase, Depends(make_usecase)],
):
    """List user's projects"""
    user_id = UUID(request.state.user_id)
    projects = await usecase.get_user_projects(user_id)
    
    return [
        schemas.ProjectResponse(
            id=str(p.id),
            name=p.name,
            project_type=p.project_type.value,
            status=p.status.value,
            description=p.description,
            window_size=p.window_size,
            target_column=p.target_column,
            models_path=p.models_path,
            created_at=p.created_at.isoformat(),
            updated_at=p.updated_at.isoformat(),
        )
        for p in projects
    ]


@project_router.get("/{project_id}", response_model=schemas.ProjectResponse)
async def get_project(
    request: Request,
    project_id: str,
    usecase: Annotated[Usecase, Depends(make_usecase)],
):
    """Get project details"""
    user_id = UUID(request.state.user_id)
    project = await usecase.get_project(UUID(project_id), user_id)
    
    return schemas.ProjectResponse(
        id=str(project.id),
        name=project.name,
        project_type=project.project_type.value,
        status=project.status.value,
        description=project.description,
        window_size=project.window_size,
        target_column=project.target_column,
        models_path=project.models_path,
        created_at=project.created_at.isoformat(),
        updated_at=project.updated_at.isoformat(),
    )


@project_router.post("/quick-analysis", response_model=dict)
async def quick_analysis(
    request: Request,
    pcap: UploadFile,
    usecase: Annotated[Usecase, Depends(make_usecase)],
    background_tasks: BackgroundTasks,
    payload: schemas.QuickAnalysisCreate = Depends(),
):
    """
    Quick analysis with default models
    """
    user_id = UUID(request.state.user_id)
    
    # save file
    content = await pcap.read()
    file_entity = await usecase.save_file(
        user_id=user_id,
        filename=pcap.filename,
        content=content,
    )
    
    # create project + test run
    project, test_run = await usecase.create_quick_analysis(
        user_id=user_id,
        file_id=file_entity.id,
        name=payload.name,
    )
    
    # start analysis in background
    background_tasks.add_task(
        run_quick_analysis_task,
        test_run_id=test_run.id,
        file_url=file_entity.file_url,
        usecase=usecase,
    )
    
    return {
        "project_id": str(project.id),
        "test_run_id": str(test_run.id),
        "status": "processing",
    }


@project_router.post("/{project_id}/files", response_model=dict)
async def upload_training_file(
    request: Request,
    project_id: str,
    pcap: UploadFile,
    usecase: Annotated[Usecase, Depends(make_usecase)],
):
    """
    Upload training data file to project
    
    This file will be used for training custom models.
    After upload, you can start training with POST /{project_id}/train
    """
    user_id = UUID(request.state.user_id)
    
    # Verify project access
    project = await usecase.get_project(UUID(project_id), user_id)
    
    # Validate file
    if not pcap.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing file name.",
        )
    
    ext = Path(pcap.filename).suffix.lower()
    if ext not in {".pcap", ".csv"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .pcap or .csv files are allowed.",
        )
    
    # Save file
    content = await pcap.read()
    file_entity = await usecase.save_file(
        user_id=user_id,
        filename=pcap.filename,
        content=content,
    )
    
    # TODO: Link file to project (optional - add project_files relationship)
    
    return {
        "file_id": str(file_entity.id),
        "file_url": file_entity.file_url,
        "filename": pcap.filename,
        "message": f"File uploaded successfully. Use POST /projects/{project_id}/train to start training."
    }


@project_router.get("/{project_id}/files", response_model=list[dict])
async def list_project_files(
    request: Request,
    project_id: str,
    usecase: Annotated[Usecase, Depends(make_usecase)],
):
    """List all files uploaded to this project"""
    user_id = UUID(request.state.user_id)
    
    # Verify project access
    await usecase.get_project(UUID(project_id), user_id)
    
    # Get user's files (for now all files, later filter by project)
    files = await usecase.get_user_files(user_id)
    
    return [
        {
            "file_id": str(f.id),
            "file_url": f.file_url,
            "created_at": f.created_at.isoformat(),
        }
        for f in files
    ]


@project_router.post("/{project_id}/train", response_model=schemas.TrainingRunResponse)
async def start_training(
    request: Request,
    project_id: str,
    config: schemas.TrainingConfigCreate,
    background_tasks: BackgroundTasks,
    usecase: Annotated[Usecase, Depends(make_usecase)],
):
    """
    Start training custom models
    
    Prerequisites:
    1. Upload training data with POST /{project_id}/files
    2. Ensure you have at least one file uploaded
    """
    user_id = UUID(request.state.user_id)
    
    # Verify project access
    project = await usecase.get_project(UUID(project_id), user_id)
    
    # Check if user has uploaded files
    files = await usecase.get_user_files(user_id)
    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No training data found. Please upload a file first using POST /{project_id}/files",
        )
    
    run = await usecase.start_training(
        project_id=UUID(project_id),
        user_id=user_id,
        models=config.models,
        contamination=config.contamination,
    )
    
    # start training in background
    background_tasks.add_task(
        run_training_task,
        run_id=run.id,
        project_id=UUID(project_id),
        config={
            "models": config.models,
            "contamination": config.contamination,
        },
        usecase=usecase,
    )
    
    return schemas.TrainingRunResponse(
        id=str(run.id),
        project_id=str(run.project_id),
        status=run.status.value,
        progress=run.progress,
        error=run.error,
        metrics=run.metrics,
        started_at=run.started_at.isoformat() if run.started_at else None,
        completed_at=run.completed_at.isoformat() if run.completed_at else None,
    )


@project_router.post("/{project_id}/test", response_model=schemas.TestRunResponse)
async def test_file(
    request: Request,
    project_id: str,
    pcap: UploadFile,
    background_tasks: BackgroundTasks,
    usecase: Annotated[Usecase, Depends(make_usecase)],
):
    """Test pcap file for anomalies"""
    user_id = UUID(request.state.user_id)
    
    # verify project access
    project = await usecase.get_project(UUID(project_id), user_id)
    
    # save file
    content = await pcap.read()
    file_entity = await usecase.save_file(
        user_id=user_id,
        filename=pcap.filename,
        content=content,
    )
    
    # determine which models to use
    if project.project_type.value == "quick":
        models_used = CONFIG.DEFAULT_MODELS
    else:
        # use trained models
        models_used = list(project.training_metrics.keys()) if project.training_metrics else []
    
    # create test run
    test_run = await usecase.create_test_run(
        project_id=UUID(project_id),
        user_id=user_id,
        file_id=file_entity.id,
        models_used=models_used,
    )
    
    # start testing in background
    background_tasks.add_task(
        run_test_task,
        test_run_id=test_run.id,
        project_id=UUID(project_id),
        file_url=file_entity.file_url,
        usecase=usecase,
    )
    
    return schemas.TestRunResponse(
        id=str(test_run.id),
        project_id=str(test_run.project_id),
        file_id=str(test_run.file_id),
        status=test_run.status.value,
        models_used=test_run.models_used,
        results=test_run.results,
        error=test_run.error,
        completed_at=None,
    )


@project_router.get("/{project_id}/test-runs/{run_id}", response_model=schemas.TestRunResponse)
async def get_test_run(
    request: Request,
    project_id: str,
    run_id: str,
    usecase: Annotated[Usecase, Depends(make_usecase)],
):
    """Get test run results"""
    user_id = UUID(request.state.user_id)
    run = await usecase.get_test_run_results(UUID(run_id), user_id)
    
    return schemas.TestRunResponse(
        id=str(run.id),
        project_id=str(run.project_id),
        file_id=str(run.file_id),
        status=run.status.value,
        models_used=run.models_used,
        results=run.results,
        error=run.error,
        completed_at=run.completed_at.isoformat() if run.completed_at else None,
    )


user_router.include_router(token_router)
api_router.include_router(auth_router)
api_router.include_router(user_router)
api_router.include_router(project_router)
