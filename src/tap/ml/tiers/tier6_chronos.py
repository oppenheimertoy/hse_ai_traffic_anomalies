from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import torch

from tap.ml.tiers.base import WindowContext

# короче одного «дня» контекста прогноз слишком шумный
MIN_CONTEXT = 16


def load_chronos(model_name: str, cache_dir: Path | None = None) -> Any:
    """Единственная точка контакта с chronos-forecasting API."""
    from chronos import ChronosPipeline

    return ChronosPipeline.from_pretrained(
        model_name,
        device_map="cpu",
        dtype=torch.float32,
        cache_dir=str(cache_dir) if cache_dir is not None else None,
    )


def normalized_residual(
    pipeline: Any,
    context: Sequence[float],
    actual: float,
    num_samples: int,
) -> float:
    """|actual − median прогноза| в единицах локального std контекста."""
    tensor = torch.tensor(list(context), dtype=torch.float32)
    samples = pipeline.predict(
        tensor.unsqueeze(0),
        prediction_length=1,
        num_samples=num_samples,
    )
    median = float(samples.float().median())
    local_std = float(np.std(np.asarray(context, dtype=np.float64)))
    return abs(actual - median) / max(local_std, 1e-9)


class ChronosDetector:
    """Zero-shot прогноз n_flows; скор — превышение остатка над порогом.

    Порог (P99 остатков на train) — единственная per-tenant часть тира.
    """

    name = "tier6_chronos"

    def __init__(
        self,
        pipeline: Any,
        threshold: float,
        context_len: int = 64,
        num_samples: int = 20,
        window_sizes: Sequence[int] = (60, 3600),
    ) -> None:
        self.pipeline = pipeline
        self.threshold = threshold
        self.context_len = context_len
        self.num_samples = num_samples
        self.window_sizes = frozenset(window_sizes)

    def score(self, ctx: WindowContext) -> float | None:
        if ctx.window.get("window_size_s") not in self.window_sizes:
            return None
        history = list(ctx.flows_history)
        if len(history) < MIN_CONTEXT or self.threshold <= 0:
            return None
        context = history[-self.context_len :]
        actual = float(ctx.window.get("n_flows") or 0.0)
        residual = normalized_residual(
            self.pipeline,
            context,
            actual,
            self.num_samples,
        )
        return float(min(residual / self.threshold, 1.0))
