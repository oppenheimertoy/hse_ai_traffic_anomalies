from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from tap.logging import get_logger
from tap.ml.features import window_vector
from tap.ml.tiers.base import TierDetector, WindowContext
from tap.ml.tiers.stacking import StackingModel

log = get_logger(__name__)


@dataclass
class ScoredWindow:
    tier_scores: dict[str, float]  # только успешно посчитанные тиры
    final_score: float
    threshold: float
    is_anomaly: bool


class Ensemble:
    """Скоринг окна набором тиров + stacking.

    Без stacking (base-only) финальный скор — максимум доступных тиров.
    Исключение в тире логируется и трактуется как отсутствующий скор.
    """

    def __init__(
        self,
        detectors: Sequence[TierDetector],
        scaler: Any | None = None,
        stacking: StackingModel | None = None,
        threshold: float = 0.5,
        model_version: str = "base-only",
    ) -> None:
        self.detectors = list(detectors)
        self.scaler = scaler
        self.stacking = stacking
        self.threshold = threshold
        self.model_version = model_version

    def scale(self, x: np.ndarray) -> np.ndarray:
        if self.scaler is None:
            return x
        return self.scaler.transform(x.reshape(1, -1))[0]

    def score_window(
        self,
        window: dict,
        history: Sequence[np.ndarray] = (),
        flows_history: Sequence[float] = (),
    ) -> ScoredWindow:
        x = window_vector(window)
        x_scaled = self.scale(x)
        ctx = WindowContext(
            window=window,
            x=x,
            x_scaled=x_scaled,
            history=history,
            flows_history=flows_history,
        )
        scores: dict[str, float | None] = {}
        for detector in self.detectors:
            try:
                scores[detector.name] = detector.score(ctx)
            except Exception:
                log.exception("tier_failed", tier=detector.name)
                scores[detector.name] = None

        if self.stacking is not None:
            final = self.stacking.predict(scores)
            threshold = self.stacking.threshold
        else:
            present = [v for v in scores.values() if v is not None]
            final = max(present) if present else 0.0
            threshold = self.threshold
        tier_scores = {k: float(v) for k, v in scores.items() if v is not None}
        return ScoredWindow(
            tier_scores=tier_scores,
            final_score=float(final),
            threshold=float(threshold),
            is_anomaly=final >= threshold,
        )
