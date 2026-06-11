import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
from sklearn.preprocessing import StandardScaler

from tap.common.models.windows import FEATURE_NAMES, WINDOW_LABELS
from tap.logging import get_logger
from tap.ml.artifacts import BaseBundle, load_base_bundle, save_tenant_bundle
from tap.ml.nn.lora import apply_lora
from tap.ml.registry import (
    ModelRegistry,
    base_model_name,
    register_bundle,
    tenant_model_name,
)
from tap.ml.tiers.base import WindowContext
from tap.ml.tiers.stacking import fit_stacking
from tap.ml.tiers.tier1_rules import SignatureRules
from tap.ml.tiers.tier2_zscore import ZScoreDetector, fit_key_stats
from tap.ml.tiers.tier3_iforest import fit_iforest
from tap.ml.tiers.tier6_chronos import (
    MIN_CONTEXT,
    load_chronos,
    normalized_residual,
)
from tap.ml.training import build_sequences, train_torch_classifier
from tap.retrain.dataset import load_windows_sync
from tap.retrain.pseudo_label import pseudo_labels
from tap.settings import Settings

log = get_logger(__name__)

SIZE_BY_LABEL = {label: size for size, label in WINDOW_LABELS.items()}
VAL_FRAC = 0.2
MIN_LORA_POSITIVES = 20
MIN_POSITIVES = 5
TIER6_RESIDUAL_PERCENTILE = 99.0

# chronos общий на процесс: загрузка с HF дорогая
_chronos_cache: dict[str, Any] = {}


@dataclass
class TrainResult:
    status: str  # done | skipped
    reason: str | None
    metrics: dict
    bundle_dir: Path | None = field(default=None)


def train_tenant_bundle(
    df: pd.DataFrame,
    base: BaseBundle,
    tenant_id: str,
    label: str,
    output: Path,
    epochs: int = 5,
    lr: float = 5e-4,
    batch_size: int = 256,
    min_windows: int = 300,
    base_version: str | None = None,
    chronos: Any | None = None,
    chronos_context: int = 64,
    chronos_num_samples: int = 20,
) -> TrainResult:
    """Полный per-tenant цикл: pseudo-labels → тиры → stacking → бандл."""
    n = len(df)
    if n < min_windows:
        return TrainResult("skipped", "not_enough_windows", {"n_windows": n})

    x = df[FEATURE_NAMES].to_numpy(dtype=np.float64)
    y = pseudo_labels(df)
    keys = df["source_key"].to_numpy(dtype=str)
    order = df["window_start"].to_numpy(dtype=np.int64)
    n_pos = int(y.sum())
    if n_pos < MIN_POSITIVES or n_pos == n:
        return TrainResult(
            "skipped",
            "degenerate_pseudo_labels",
            {"n_windows": n, "n_positives": n_pos},
        )

    benign = y == 0
    scaler = StandardScaler().fit(x[benign])
    flows = df["n_flows"].to_numpy(dtype=np.float64)
    flows_p99 = float(np.percentile(flows[benign], 99))
    key_stats = fit_key_stats([str(k) for k in keys[benign]], x[benign])
    iforest = fit_iforest(scaler.transform(x[benign]))
    x_scaled = scaler.transform(x).astype(np.float32)

    order_idx = np.argsort(order, kind="stable")
    n_val = max(int(n * VAL_FRAC), 1)
    train_idx, val_idx = order_idx[:-n_val], order_idx[-n_val:]
    if len(np.unique(y[val_idx])) < 2:  # noqa: PLR2004
        return TrainResult(
            "skipped",
            "single_class_validation",
            {"n_windows": n, "n_positives": n_pos},
        )

    metrics: dict[str, float] = {"n_windows": n, "n_positives": n_pos}
    seq_len = base.manifest["patchtst_params"]["seq_len"]
    seqs, seq_labels = build_sequences(x_scaled, y, keys, order, seq_len)

    ft_lora = None
    patchtst_lora = None
    if int(y[train_idx].sum()) >= MIN_LORA_POSITIVES:
        ft_lora = apply_lora(base.make_ft())
        ft_metrics = train_torch_classifier(
            ft_lora,
            torch.from_numpy(x_scaled[train_idx]),
            torch.from_numpy(y[train_idx]),
            torch.from_numpy(x_scaled[val_idx]),
            torch.from_numpy(y[val_idx]),
            epochs=epochs,
            batch_size=batch_size,
            lr=lr,
        )
        metrics |= {f"ft_{k}": v for k, v in ft_metrics.items()}
        patchtst_lora = apply_lora(base.make_patchtst())
        patch_metrics = train_torch_classifier(
            patchtst_lora,
            torch.from_numpy(seqs[train_idx]),
            torch.from_numpy(seq_labels[train_idx]),
            torch.from_numpy(seqs[val_idx]),
            torch.from_numpy(seq_labels[val_idx]),
            epochs=epochs,
            batch_size=batch_size,
            lr=lr,
        )
        metrics |= {f"patchtst_{k}": v for k, v in patch_metrics.items()}
    else:
        log.info("lora_skipped", n_positives=int(y[train_idx].sum()))

    tier6_threshold, tier6_scores = _tier6_threshold(
        chronos,
        flows,
        keys,
        order,
        set(val_idx.tolist()),
        chronos_context,
        chronos_num_samples,
    )
    metrics["tier6_threshold"] = tier6_threshold

    score_rows = _val_score_rows(
        df.to_dict("records"),
        x,
        x_scaled,
        seqs,
        val_idx,
        flows_p99=flows_p99,
        key_stats=key_stats,
        iforest=iforest,
        ft_model=ft_lora if ft_lora is not None else base.make_ft(),
        patchtst_model=(
            patchtst_lora if patchtst_lora is not None else base.make_patchtst()
        ),
        tier6_scores=tier6_scores,
    )
    stacking = fit_stacking(score_rows, y[val_idx])
    metrics["stacking_threshold"] = stacking.threshold

    manifest = {
        "kind": "tenant",
        "tenant_id": tenant_id,
        "label": label,
        "base_version": base_version,
        "flows_p99": flows_p99,
        "tier6_threshold": tier6_threshold,
        "metrics": metrics,
    }
    save_tenant_bundle(
        output,
        manifest,
        scaler,
        key_stats,
        iforest,
        ft_lora,
        patchtst_lora,
        tier6_threshold,
        stacking,
    )
    return TrainResult("done", None, metrics, output)


def _tier6_threshold(
    chronos: Any | None,
    flows: np.ndarray,
    keys: np.ndarray,
    order: np.ndarray,
    val_set: set[int],
    context_len: int,
    num_samples: int,
) -> tuple[float, dict[int, float]]:
    """P99 нормированного остатка на валидации + скоры val-строк."""
    if chronos is None:
        return 0.0, {}
    residuals: dict[int, float] = {}
    by_key: dict[str, list[float]] = {}
    for i in np.argsort(order, kind="stable"):
        hist = by_key.setdefault(str(keys[i]), [])
        if int(i) in val_set and len(hist) >= MIN_CONTEXT:
            residuals[int(i)] = normalized_residual(
                chronos,
                hist[-context_len:],
                float(flows[i]),
                num_samples,
            )
        hist.append(float(flows[i]))
    if not residuals:
        return 0.0, {}
    threshold = max(
        float(np.percentile(list(residuals.values()), TIER6_RESIDUAL_PERCENTILE)),
        1e-9,
    )
    scores = {i: min(r / threshold, 1.0) for i, r in residuals.items()}
    return threshold, scores


def _batch_sigmoid(model: Any, x: np.ndarray) -> np.ndarray:
    model.eval()
    with torch.no_grad():
        logits = model(torch.from_numpy(x))
    return torch.sigmoid(logits.reshape(-1)).numpy()


def _val_score_rows(
    records: list[dict],
    x: np.ndarray,
    x_scaled: np.ndarray,
    seqs: np.ndarray,
    val_idx: np.ndarray,
    *,
    flows_p99: float,
    key_stats: Any,
    iforest: Any,
    ft_model: Any,
    patchtst_model: Any,
    tier6_scores: dict[int, float],
) -> list[dict[str, float | None]]:
    tier1 = SignatureRules(flows_p99=flows_p99)
    tier2 = ZScoreDetector(key_stats)
    ft_scores = _batch_sigmoid(ft_model, x_scaled[val_idx])
    patch_scores = _batch_sigmoid(patchtst_model, seqs[val_idx])
    rows = []
    for j, i in enumerate(val_idx):
        ctx = WindowContext(
            window=records[int(i)],
            x=x[i],
            x_scaled=x_scaled[i],
            history=(),
            flows_history=(),
        )
        rows.append(
            {
                "tier1_rules": tier1.score(ctx),
                "tier2_zscore": tier2.score(ctx),
                "tier3_iforest": iforest.score(ctx),
                "tier4_ft": float(ft_scores[j]),
                "tier5_patchtst": float(patch_scores[j]),
                "tier6_chronos": tier6_scores.get(int(i)),
            },
        )
    return rows


def _get_chronos(settings: Settings) -> Any:
    name = settings.ml_chronos_model
    if name not in _chronos_cache:
        _chronos_cache[name] = load_chronos(name, settings.ml_hf_cache_dir)
    return _chronos_cache[name]


def retrain_tenant_sync(
    settings: Settings,
    tenant_id: str,
    label: str,
    trigger: str = "manual",
) -> dict:
    """Синхронный ретрен одного тенанта: данные → бандл → MLflow."""
    registry = ModelRegistry(settings)
    base_name = base_model_name(label)
    base_ver = registry.current_version_sync(base_name)
    if base_ver is None:
        return {
            "status": "skipped",
            "reason": "no_base_model",
            "tenant_id": tenant_id,
            "label": label,
        }
    base_dir = registry.download_bundle_sync(
        base_name,
        base_ver,
        Path(tempfile.mkdtemp(prefix=f"tap-base-{label}-")),
    )
    base = load_base_bundle(base_dir)
    df = load_windows_sync(settings, tenant_id, label, settings.retrain_lookback_days)
    chronos = None
    if SIZE_BY_LABEL[label] in settings.ml_tier6_window_sizes:
        try:
            chronos = _get_chronos(settings)
        except Exception:
            log.exception("chronos_load_failed")
    output = Path(tempfile.mkdtemp(prefix=f"tap-tenant-{tenant_id}-{label}-"))
    result = train_tenant_bundle(
        df,
        base,
        tenant_id,
        label,
        output,
        epochs=settings.retrain_lora_epochs,
        lr=settings.retrain_lora_lr,
        min_windows=settings.retrain_min_windows,
        base_version=base_ver,
        chronos=chronos,
        chronos_context=settings.ml_chronos_context,
        chronos_num_samples=settings.ml_chronos_num_samples,
    )
    summary = {
        "status": result.status,
        "reason": result.reason,
        "tenant_id": tenant_id,
        "label": label,
        "metrics": result.metrics,
    }
    if result.status == "done" and result.bundle_dir is not None:
        version = register_bundle(
            settings,
            experiment="tap-retrain",
            model_name=tenant_model_name(tenant_id, label),
            bundle_dir=result.bundle_dir,
            params={"trigger": trigger, "base_version": base_ver},
            metrics={
                k: float(v)
                for k, v in result.metrics.items()
                if isinstance(v, (int, float))
            },
        )
        summary["version"] = version
        log.info(
            "tenant_registered",
            tenant=tenant_id,
            label=label,
            version=version,
        )
    return summary
