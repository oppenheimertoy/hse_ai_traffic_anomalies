from typing import Any
from uuid import UUID

import asyncpg

EXPERIMENT_COLS = (
    "experiment_id, tenant_id, name, status, router_interfaces,"
    " started_at, finished_at"
)
PHASE_COLS = "phase_id, experiment_id, kind, note, started_at, ended_at"

ATTACK_KINDS = {"portscan", "syn_flood", "udp_flood", "dns_tunnel", "beacon", "other"}
PHASE_KINDS = ATTACK_KINDS | {"baseline"}


async def create(
    pool: asyncpg.Pool,
    tenant_id: str,
    name: str,
    interfaces: list[str],
) -> asyncpg.Record:
    async with pool.acquire() as conn, conn.transaction():
        row = await conn.fetchrow(
            "INSERT INTO experiments (tenant_id, name, router_interfaces)"  # noqa: S608
            f" VALUES ($1, $2, $3) RETURNING {EXPERIMENT_COLS}",
            tenant_id,
            name,
            interfaces,
        )
        await conn.execute(
            "INSERT INTO experiment_phases (experiment_id, kind) VALUES ($1, $2)",
            row["experiment_id"],
            "baseline",
        )
        return row


async def get(
    pool: asyncpg.Pool,
    tenant_id: str,
    experiment_id: UUID,
) -> asyncpg.Record | None:
    return await pool.fetchrow(
        f"SELECT {EXPERIMENT_COLS} FROM experiments"  # noqa: S608
        " WHERE experiment_id = $1 AND tenant_id = $2",
        experiment_id,
        tenant_id,
    )


async def list_for_tenant(
    pool: asyncpg.Pool,
    tenant_id: str,
    limit: int = 50,
) -> list[asyncpg.Record]:
    return await pool.fetch(
        f"SELECT {EXPERIMENT_COLS} FROM experiments"  # noqa: S608
        " WHERE tenant_id = $1 ORDER BY started_at DESC LIMIT $2",
        tenant_id,
        limit,
    )


async def phases(pool: asyncpg.Pool, experiment_id: UUID) -> list[asyncpg.Record]:
    return await pool.fetch(
        f"SELECT {PHASE_COLS} FROM experiment_phases"  # noqa: S608
        " WHERE experiment_id = $1 ORDER BY started_at",
        experiment_id,
    )


def next_status(current: str, phase_kind: str) -> str:
    """Статус эксперимента после открытия фазы phase_kind.

    Допустимые переходы: baseline <-> attack, done — терминальный."""
    if current == "done":
        raise ValueError("experiment is finished")  # noqa: TRY003
    if phase_kind not in PHASE_KINDS:
        raise ValueError(f"unknown phase kind: {phase_kind}")  # noqa: TRY003
    return "attack" if phase_kind in ATTACK_KINDS else "baseline"


async def start_phase(
    pool: asyncpg.Pool,
    experiment: asyncpg.Record,
    kind: str,
    note: str | None,
) -> asyncpg.Record:
    status = next_status(experiment["status"], kind)
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute(
            "UPDATE experiment_phases SET ended_at = now()"
            " WHERE experiment_id = $1 AND ended_at IS NULL",
            experiment["experiment_id"],
        )
        row = await conn.fetchrow(
            "INSERT INTO experiment_phases (experiment_id, kind, note)"  # noqa: S608
            f" VALUES ($1, $2, $3) RETURNING {PHASE_COLS}",
            experiment["experiment_id"],
            kind,
            note,
        )
        await conn.execute(
            "UPDATE experiments SET status = $2 WHERE experiment_id = $1",
            experiment["experiment_id"],
            status,
        )
        return row


async def finish(pool: asyncpg.Pool, experiment: asyncpg.Record) -> asyncpg.Record:
    if experiment["status"] == "done":
        raise ValueError("experiment is finished")  # noqa: TRY003
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute(
            "UPDATE experiment_phases SET ended_at = now()"
            " WHERE experiment_id = $1 AND ended_at IS NULL",
            experiment["experiment_id"],
        )
        row: Any = await conn.fetchrow(
            "UPDATE experiments SET status = 'done', finished_at = now()"  # noqa: S608
            f" WHERE experiment_id = $1 RETURNING {EXPERIMENT_COLS}",
            experiment["experiment_id"],
        )
        return row
