from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from tap.backend.deps import CurrentUser, get_current_user, get_settings
from tap.backend.mikrotik.client import MikroTikClient, MikroTikError
from tap.backend.schemas import RouterInterface, TrafficFlowState, TrafficFlowUpdate
from tap.settings import Settings

router = APIRouter(tags=["router"])


def get_mikrotik(request: Request) -> MikroTikClient:
    client: MikroTikClient = request.app.state.mikrotik
    if not client.configured:
        raise HTTPException(status_code=503, detail="mikrotik is not configured")
    return client


def _handle(exc: MikroTikError) -> HTTPException:
    return HTTPException(status_code=502, detail=str(exc))


@router.get("/router/interfaces")
async def interfaces(
    _user: Annotated[CurrentUser, Depends(get_current_user)],
    mikrotik: Annotated[MikroTikClient, Depends(get_mikrotik)],
) -> list[RouterInterface]:
    try:
        rows = await mikrotik.list_interfaces()
    except MikroTikError as exc:
        raise _handle(exc) from exc
    return [RouterInterface(**row) for row in rows]


@router.get("/router/traffic-flow")
async def traffic_flow(
    _user: Annotated[CurrentUser, Depends(get_current_user)],
    mikrotik: Annotated[MikroTikClient, Depends(get_mikrotik)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TrafficFlowState:
    try:
        state = await mikrotik.get_traffic_flow()
    except MikroTikError as exc:
        raise _handle(exc) from exc
    return TrafficFlowState(
        **state,
        target_host=settings.mikrotik_flow_target_host or None,
        target_port=settings.mikrotik_flow_target_port,
    )


@router.post("/router/traffic-flow")
async def update_traffic_flow(
    body: TrafficFlowUpdate,
    _user: Annotated[CurrentUser, Depends(get_current_user)],
    mikrotik: Annotated[MikroTikClient, Depends(get_mikrotik)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TrafficFlowState:
    try:
        if body.enabled:
            await mikrotik.ensure_target()
        await mikrotik.set_traffic_flow(body.enabled, body.interfaces)
        state = await mikrotik.get_traffic_flow()
    except MikroTikError as exc:
        raise _handle(exc) from exc
    return TrafficFlowState(
        **state,
        target_host=settings.mikrotik_flow_target_host or None,
        target_port=settings.mikrotik_flow_target_port,
    )
