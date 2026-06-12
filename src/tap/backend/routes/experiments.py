from typing import Annotated
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Request

from tap.backend.deps import CurrentUser, get_current_user, get_pool
from tap.backend.mikrotik.client import MikroTikError
from tap.backend.repo import experiments as exp_repo
from tap.backend.schemas import (
    ExperimentCreate,
    ExperimentFinish,
    ExperimentOut,
    ExperimentPhaseOut,
    PhaseCreate,
)
from tap.logging import get_logger

log = get_logger(__name__)

router = APIRouter(tags=["experiments"])


def _phase_out(row: asyncpg.Record) -> ExperimentPhaseOut:
    return ExperimentPhaseOut(
        phase_id=str(row["phase_id"]),
        kind=row["kind"],
        note=row["note"],
        started_at=row["started_at"],
        ended_at=row["ended_at"],
    )


def _experiment_out(
    row: asyncpg.Record,
    phases: list[asyncpg.Record] | None = None,
) -> ExperimentOut:
    return ExperimentOut(
        experiment_id=str(row["experiment_id"]),
        tenant_id=row["tenant_id"],
        name=row["name"],
        status=row["status"],
        router_interfaces=list(row["router_interfaces"]),
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        phases=[_phase_out(p) for p in phases or []],
    )


async def _get_or_404(
    pool: asyncpg.Pool,
    tenant_id: str,
    experiment_id: UUID,
) -> asyncpg.Record:
    row = await exp_repo.get(pool, tenant_id, experiment_id)
    if row is None:
        raise HTTPException(status_code=404, detail="experiment not found")
    return row


@router.post("/experiments", status_code=201)
async def create_experiment(
    body: ExperimentCreate,
    request: Request,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    pool: Annotated[asyncpg.Pool, Depends(get_pool)],
) -> ExperimentOut:
    if body.enable_router_export:
        mikrotik = request.app.state.mikrotik
        if not mikrotik.configured:
            raise HTTPException(
                status_code=503, detail="mikrotik is not configured",
            )
        try:
            await mikrotik.ensure_target()
            await mikrotik.set_traffic_flow(True, body.interfaces)
        except MikroTikError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
    row = await exp_repo.create(pool, user.tenant_id, body.name, body.interfaces)
    phases = await exp_repo.phases(pool, row["experiment_id"])
    return _experiment_out(row, phases)


@router.get("/experiments")
async def list_experiments(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    pool: Annotated[asyncpg.Pool, Depends(get_pool)],
) -> list[ExperimentOut]:
    rows = await exp_repo.list_for_tenant(pool, user.tenant_id)
    return [_experiment_out(row) for row in rows]


@router.get("/experiments/{experiment_id}")
async def get_experiment(
    experiment_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    pool: Annotated[asyncpg.Pool, Depends(get_pool)],
) -> ExperimentOut:
    row = await _get_or_404(pool, user.tenant_id, experiment_id)
    phases = await exp_repo.phases(pool, experiment_id)
    return _experiment_out(row, phases)


@router.post("/experiments/{experiment_id}/phases", status_code=201)
async def start_phase(
    experiment_id: UUID,
    body: PhaseCreate,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    pool: Annotated[asyncpg.Pool, Depends(get_pool)],
) -> ExperimentPhaseOut:
    row = await _get_or_404(pool, user.tenant_id, experiment_id)
    try:
        phase = await exp_repo.start_phase(pool, row, body.kind, body.note)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    log.info(
        "experiment_phase_started",
        experiment_id=str(experiment_id),
        kind=body.kind,
    )
    return _phase_out(phase)


@router.post("/experiments/{experiment_id}/finish")
async def finish_experiment(
    experiment_id: UUID,
    body: ExperimentFinish,
    request: Request,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    pool: Annotated[asyncpg.Pool, Depends(get_pool)],
) -> ExperimentOut:
    row = await _get_or_404(pool, user.tenant_id, experiment_id)
    try:
        updated = await exp_repo.finish(pool, row)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if body.disable_router_export:
        mikrotik = request.app.state.mikrotik
        if mikrotik.configured:
            try:
                await mikrotik.set_traffic_flow(False, [])
            except MikroTikError:
                log.warning("traffic_flow_disable_failed", exc_info=True)
    phases = await exp_repo.phases(pool, experiment_id)
    return _experiment_out(updated, phases)
