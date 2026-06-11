import json

import asyncpg


async def create_job(
    pool: asyncpg.Pool,
    tenant_id: str,
    label: str,
    trigger: str,
) -> int:
    row = await pool.fetchrow(
        """
        INSERT INTO retrain_jobs (tenant_id, status, trigger, started_at, details)
        VALUES ($1, 'running', $2, now(), $3::jsonb)
        RETURNING job_id
        """,
        tenant_id,
        trigger,
        json.dumps({"label": label}),
    )
    return row["job_id"]


async def finish_job(
    pool: asyncpg.Pool,
    job_id: int,
    status: str,
    details: dict,
) -> None:
    await pool.execute(
        """
        UPDATE retrain_jobs
        SET status = $2, finished_at = now(), details = details || $3::jsonb
        WHERE job_id = $1
        """,
        job_id,
        status,
        json.dumps(details, default=str),
    )
