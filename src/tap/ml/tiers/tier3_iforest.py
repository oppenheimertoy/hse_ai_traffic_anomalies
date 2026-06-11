import numpy as np
from sklearn.ensemble import IsolationForest

from tap.ml.tiers.base import WindowContext


class IForestDetector:
    name = "tier3_iforest"

    def __init__(
        self,
        model: IsolationForest,
        score_min: float,
        score_max: float,
    ) -> None:
        self.model = model
        # min/max -decision_function на train — нормировка скора в [0..1]
        self.score_min = score_min
        self.score_max = score_max

    def score(self, ctx: WindowContext) -> float | None:
        raw = float(-self.model.decision_function(ctx.x_scaled.reshape(1, -1))[0])
        span = self.score_max - self.score_min
        if span <= 0:
            return 0.0
        return float(np.clip((raw - self.score_min) / span, 0.0, 1.0))


def fit_iforest(x_scaled: np.ndarray, random_state: int = 42) -> IForestDetector:
    model = IsolationForest(n_estimators=200, random_state=random_state)
    model.fit(x_scaled)
    raw = -model.decision_function(x_scaled)
    return IForestDetector(model, float(raw.min()), float(raw.max()))
