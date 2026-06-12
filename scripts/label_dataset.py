"""Разметка окон из ClickHouse по фазам атак эксперимента.

Выгружает окна тенанта (как при ретрене), ставит label=1 окнам,
пересекающимся с фазами атак из experiment_phases, и сохраняет датасет
для tap-train-base.

Пример:
    uv run python scripts/label_dataset.py --tenant default --window 60s \
        --output windows_60s_labeled.parquet
"""

import argparse
import asyncio
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from uuid import UUID

import asyncpg
import numpy as np

from tap.common.models.windows import WINDOW_LABELS
from tap.retrain.dataset import load_windows_sync
from tap.settings import Settings

SIZE_BY_LABEL = {label: size for size, label in WINDOW_LABELS.items()}

PHASES_SQL = """
SELECT p.kind, p.started_at,
       coalesce(p.ended_at, e.finished_at, now()) AS ended_at
FROM experiment_phases p
JOIN experiments e USING (experiment_id)
WHERE e.tenant_id = $1 AND p.kind <> 'baseline' AND p.started_at IS NOT NULL
"""


async def fetch_attack_phases(
    dsn: str,
    tenant_id: str,
    experiment_id: UUID | None,
) -> list[tuple[str, datetime, datetime]]:
    conn = await asyncpg.connect(dsn)
    try:
        sql, args = PHASES_SQL, [tenant_id]
        if experiment_id is not None:
            sql += " AND e.experiment_id = $2"
            args.append(experiment_id)
        rows = await conn.fetch(sql + " ORDER BY p.started_at", *args)
        return [(r["kind"], r["started_at"], r["ended_at"]) for r in rows]
    finally:
        await conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant", default="default")
    parser.add_argument("--window", default="60s", choices=["10s", "60s", "1h"])
    parser.add_argument(
        "--experiment-id",
        type=UUID,
        default=None,
        help="ограничить фазами одного эксперимента (по умолчанию — все)",
    )
    parser.add_argument("--lookback-days", type=int, default=30)
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help=".parquet или .csv (default: windows_<window>_labeled.parquet)",
    )
    args = parser.parse_args()
    output = args.output or Path(f"windows_{args.window}_labeled.parquet")

    settings = Settings()
    df = load_windows_sync(settings, args.tenant, args.window, args.lookback_days)
    if df.empty:
        sys.exit(f"нет окон {args.window} тенанта {args.tenant!r} в ClickHouse")

    phases = asyncio.run(
        fetch_attack_phases(settings.postgres_dsn, args.tenant, args.experiment_id),
    )
    if not phases:
        sys.exit("в experiment_phases нет фаз атак — train-base не на чем учить")

    size_ms = SIZE_BY_LABEL[args.window] * 1000
    starts = df["window_start"].to_numpy(dtype=np.int64)
    ends = starts + size_ms
    label = np.zeros(len(df), dtype=np.int64)
    kind_col = np.full(len(df), "", dtype=object)
    for kind, p_start, p_end in phases:
        p0 = int(p_start.timestamp() * 1000)
        p1 = int(p_end.timestamp() * 1000)
        mask = (starts < p1) & (ends > p0)
        label[mask] = 1
        kind_col[mask] = kind
    df["label"] = label
    df["attack_kind"] = kind_col

    if output.suffix == ".csv":
        df.to_csv(output, index=False)
    else:
        df.to_parquet(output, index=False)

    by_kind = Counter(k for k in kind_col if k)
    print(f"окон: {len(df)}, позитивов: {int(label.sum())} {dict(by_kind)}")
    print("фазы атак:")
    for kind, p_start, p_end in phases:
        print(f"  {kind}: {p_start:%Y-%m-%d %H:%M:%S} — {p_end:%H:%M:%S}")
    print(f"сохранено: {output}")
    print(
        "дальше: uv run tap-train-base "
        f"--data {output} --window-label {args.window}",
    )


if __name__ == "__main__":
    main()
