from dataclasses import dataclass

import numpy as np

from tap.ml.tiers.base import WindowContext

# ключи с меньшим числом benign-окон скорим по глобальной статистике
MIN_KEY_WINDOWS = 5


@dataclass
class KeyStatsModel:
    per_key_mean: dict[str, np.ndarray]
    per_key_std: dict[str, np.ndarray]
    global_mean: np.ndarray
    global_std: np.ndarray
    z_max: float  # P99.9 max|z| на train — нормировка скора в [0..1]


class ZScoreDetector:
    name = "tier2_zscore"

    def __init__(self, stats: KeyStatsModel) -> None:
        self._stats = stats

    def score(self, ctx: WindowContext) -> float | None:
        key = str(ctx.window.get("source_key", ""))
        mean = self._stats.per_key_mean.get(key, self._stats.global_mean)
        std = self._stats.per_key_std.get(key, self._stats.global_std)
        z = np.abs((ctx.x - mean) / np.maximum(std, 1e-9))
        return float(min(z.max() / self._stats.z_max, 1.0))


def fit_key_stats(keys: list[str], x: np.ndarray) -> KeyStatsModel:
    global_mean = x.mean(axis=0)
    global_std = x.std(axis=0)
    per_key_mean: dict[str, np.ndarray] = {}
    per_key_std: dict[str, np.ndarray] = {}
    keys_arr = np.asarray(keys)
    for key in np.unique(keys_arr):
        rows = x[keys_arr == key]
        if len(rows) < MIN_KEY_WINDOWS:
            continue
        per_key_mean[str(key)] = rows.mean(axis=0)
        per_key_std[str(key)] = rows.std(axis=0)
    z_top = np.empty(len(keys_arr))
    for i, key in enumerate(keys_arr):
        mean = per_key_mean.get(str(key), global_mean)
        std = per_key_std.get(str(key), global_std)
        z = np.abs((x[i] - mean) / np.maximum(std, 1e-9))
        z_top[i] = z.max()
    z_max = float(np.percentile(z_top, 99.9)) if len(z_top) else 1.0
    return KeyStatsModel(
        per_key_mean=per_key_mean,
        per_key_std=per_key_std,
        global_mean=global_mean,
        global_std=global_std,
        z_max=max(z_max, 1.0),
    )
