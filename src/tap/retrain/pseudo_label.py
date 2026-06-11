import numpy as np
import pandas as pd

from tap.common.models.windows import FEATURE_NAMES
from tap.ml.tiers.base import WindowContext
from tap.ml.tiers.tier1_rules import SignatureRules

# холодный старт: позитив = сработка сигнатур ИЛИ выброс по глобальному z
TIER1_PSEUDO_THRESHOLD = 0.6
ZSCORE_TOP_PERCENTILE = 99.0


def pseudo_labels(df: pd.DataFrame) -> np.ndarray:
    x = df[FEATURE_NAMES].to_numpy(dtype=np.float64)
    rules = SignatureRules()
    tier1 = np.array(
        [
            rules.score(
                WindowContext(
                    window=row,
                    x=x[i],
                    x_scaled=x[i],
                    history=(),
                    flows_history=(),
                ),
            )
            for i, row in enumerate(df.to_dict("records"))
        ],
        dtype=np.float64,
    )
    z = np.abs((x - x.mean(axis=0)) / np.maximum(x.std(axis=0), 1e-9))
    z_max = z.max(axis=1)
    cutoff = np.percentile(z_max, ZSCORE_TOP_PERCENTILE)
    labels = (tier1 >= TIER1_PSEUDO_THRESHOLD) | (z_max > cutoff)
    return labels.astype(np.float32)
