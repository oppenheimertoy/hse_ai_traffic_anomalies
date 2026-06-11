import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("sklearn")

from tap.ml.constants import STACK_DIM, TIER_NAMES  # noqa: E402
from tap.ml.ensemble import Ensemble  # noqa: E402
from tap.ml.tiers.base import WindowContext  # noqa: E402
from tap.ml.tiers.stacking import (  # noqa: E402
    THRESHOLD_MAX,
    THRESHOLD_MIN,
    fit_stacking,
    stack_vector,
)


def test_stack_vector_imputation() -> None:
    scores: dict[str, float | None] = dict.fromkeys(TIER_NAMES)
    scores["tier1_rules"] = 0.9
    vec = stack_vector(scores)
    assert vec.shape == (STACK_DIM,)
    assert vec[0] == 0.9
    assert vec[len(TIER_NAMES)] == 0.0  # tier1 присутствует
    assert vec[len(TIER_NAMES) + 1] == 1.0  # tier2 отсутствует


def test_fit_stacking_separable() -> None:
    rng = np.random.default_rng(42)
    rows: list[dict[str, float | None]] = []
    y = []
    for _ in range(200):
        anomaly = rng.random() < 0.3
        base = 0.8 if anomaly else 0.1
        rows.append(
            {
                name: float(np.clip(base + rng.normal(0, 0.05), 0, 1))
                for name in TIER_NAMES
            },
        )
        y.append(int(anomaly))
    model = fit_stacking(rows, np.array(y))
    assert THRESHOLD_MIN <= model.threshold <= THRESHOLD_MAX
    hot = dict.fromkeys(TIER_NAMES, 0.85)
    cold = dict.fromkeys(TIER_NAMES, 0.05)
    assert model.predict(hot) > model.predict(cold)
    assert model.predict(hot) > model.threshold


class FakeTier:
    def __init__(self, name: str, value: float | None) -> None:
        self.name = name
        self.value = value

    def score(self, ctx: WindowContext) -> float | None:  # noqa: ARG002
        return self.value


class BrokenTier:
    name = "tier3_iforest"

    def score(self, ctx: WindowContext) -> float | None:  # noqa: ARG002
        msg = "boom"
        raise RuntimeError(msg)


def test_ensemble_base_only_max_of_present() -> None:
    ensemble = Ensemble(
        detectors=[
            FakeTier("tier1_rules", 0.7),
            FakeTier("tier2_zscore", None),
            BrokenTier(),
        ],
        threshold=0.5,
    )
    result = ensemble.score_window({"n_flows": 1})
    assert result.tier_scores == {"tier1_rules": 0.7}
    assert result.final_score == 0.7
    assert result.is_anomaly
    assert ensemble.model_version == "base-only"


def test_ensemble_no_scores() -> None:
    ensemble = Ensemble(detectors=[FakeTier("tier1_rules", None)])
    result = ensemble.score_window({})
    assert result.final_score == 0.0
    assert not result.is_anomaly


def test_ensemble_with_stacking() -> None:
    rng = np.random.default_rng(1)
    rows: list[dict[str, float | None]] = []
    y = []
    for _ in range(100):
        anomaly = rng.random() < 0.5
        base = 0.9 if anomaly else 0.1
        rows.append(dict.fromkeys(TIER_NAMES, base))
        y.append(int(anomaly))
    stacking = fit_stacking(rows, np.array(y))
    ensemble = Ensemble(
        detectors=[FakeTier(name, 0.9) for name in TIER_NAMES],
        stacking=stacking,
        model_version="tenant-v3",
    )
    result = ensemble.score_window({"n_flows": 1})
    assert result.is_anomaly
    assert len(result.tier_scores) == len(TIER_NAMES)
