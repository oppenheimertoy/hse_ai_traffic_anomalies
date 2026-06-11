import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import precision_recall_curve

from tap.ml.constants import TIER_NAMES

# clamp F1-оптимального порога: защита от вырожденной валидации
THRESHOLD_MIN = 0.3
THRESHOLD_MAX = 0.9


def stack_vector(scores: dict[str, float | None]) -> np.ndarray:
    """(12,): 6 скоров (None→0) + 6 индикаторов отсутствия."""
    values = [scores.get(name) for name in TIER_NAMES]
    feats = [0.0 if v is None else float(v) for v in values]
    missing = [1.0 if v is None else 0.0 for v in values]
    return np.array(feats + missing, dtype=np.float64)


class StackingModel:
    def __init__(self, model: LogisticRegression, threshold: float) -> None:
        self.model = model
        self.threshold = threshold

    def predict(self, scores: dict[str, float | None]) -> float:
        x = stack_vector(scores).reshape(1, -1)
        return float(self.model.predict_proba(x)[0, 1])


def fit_stacking(
    score_rows: list[dict[str, float | None]],
    y: np.ndarray,
) -> StackingModel:
    x = np.stack([stack_vector(row) for row in score_rows])
    model = LogisticRegression(C=1.0, class_weight="balanced", max_iter=1000)
    model.fit(x, y)
    proba = model.predict_proba(x)[:, 1]
    return StackingModel(model, _f1_optimal_threshold(y, proba))


def _f1_optimal_threshold(y: np.ndarray, proba: np.ndarray) -> float:
    precision, recall, thresholds = precision_recall_curve(y, proba)
    if len(thresholds) == 0:
        return 0.5
    # последняя точка PR-кривой не имеет порога — отбрасываем
    f1 = 2 * precision[:-1] * recall[:-1]
    f1 /= np.maximum(precision[:-1] + recall[:-1], 1e-9)
    threshold = float(thresholds[int(np.argmax(f1))])
    return float(np.clip(threshold, THRESHOLD_MIN, THRESHOLD_MAX))
