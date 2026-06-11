from pathlib import Path

import numpy as np
import pandas as pd
import torch
from sklearn.preprocessing import StandardScaler

from tap.common.models.windows import FEATURE_NAMES
from tap.logging import get_logger
from tap.ml.artifacts import save_base_bundle
from tap.ml.nn.ft_transformer import FTTransformer
from tap.ml.nn.patchtst import PatchTST
from tap.ml.training import build_sequences, train_torch_classifier

log = get_logger(__name__)

FT_PARAMS = {
    "n_features": len(FEATURE_NAMES),
    "d_model": 64,
    "n_layers": 3,
    "n_heads": 4,
}


def load_dataset(path: Path) -> pd.DataFrame:
    if path.suffix == ".parquet":
        return pd.read_parquet(path)
    return pd.read_csv(path)


def train_base_bundle(
    df: pd.DataFrame,
    label_col: str,
    window_label: str,
    output: Path,
    seq_len: int = 24,
    epochs: int = 10,
    batch_size: int = 256,
    val_frac: float = 0.2,
    seed: int = 42,
) -> dict[str, float]:
    missing = [c for c in [*FEATURE_NAMES, label_col] if c not in df.columns]
    if missing:
        msg = f"dataset is missing columns: {missing}"
        raise ValueError(msg)

    x = df[FEATURE_NAMES].to_numpy(dtype=np.float64)
    y = df[label_col].to_numpy(dtype=np.float32)
    scaler = StandardScaler().fit(x[y == 0] if (y == 0).any() else x)
    x_scaled = scaler.transform(x).astype(np.float32)

    rng = np.random.default_rng(seed)
    perm = rng.permutation(len(x))
    n_val = max(int(len(x) * val_frac), 1)
    val_idx, train_idx = perm[:n_val], perm[n_val:]

    ft_model = FTTransformer(**FT_PARAMS)
    ft_metrics = train_torch_classifier(
        ft_model,
        torch.from_numpy(x_scaled[train_idx]),
        torch.from_numpy(y[train_idx]),
        torch.from_numpy(x_scaled[val_idx]),
        torch.from_numpy(y[val_idx]),
        epochs=epochs,
        batch_size=batch_size,
    )
    log.info("ft_trained", **ft_metrics)

    keys = (
        df["source_key"].to_numpy(dtype=str)
        if "source_key" in df.columns
        else np.zeros(len(df), dtype=str)
    )
    order = (
        df["window_start"].to_numpy(dtype=np.int64)
        if "window_start" in df.columns
        else np.arange(len(df), dtype=np.int64)
    )
    seqs, seq_labels = build_sequences(x_scaled, y, keys, order, seq_len)
    patch_params = {**FT_PARAMS, "seq_len": seq_len}
    patchtst_model = PatchTST(**patch_params)
    patch_metrics = train_torch_classifier(
        patchtst_model,
        torch.from_numpy(seqs[train_idx]),
        torch.from_numpy(seq_labels[train_idx]),
        torch.from_numpy(seqs[val_idx]),
        torch.from_numpy(seq_labels[val_idx]),
        epochs=epochs,
        batch_size=batch_size,
    )
    log.info("patchtst_trained", **patch_metrics)

    metrics = {f"ft_{k}": v for k, v in ft_metrics.items()}
    metrics |= {f"patchtst_{k}": v for k, v in patch_metrics.items()}
    manifest = {
        "kind": "base",
        "label": window_label,
        "feature_names": FEATURE_NAMES,
        "ft_params": FT_PARAMS,
        "patchtst_params": patch_params,
        "metrics": metrics,
    }
    save_base_bundle(output, manifest, scaler, ft_model, patchtst_model)
    return metrics
