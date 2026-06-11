import pytest

np = pytest.importorskip("numpy")
torch = pytest.importorskip("torch")

from tap.ml.features import window_vector  # noqa: E402
from tap.ml.tiers.base import WindowContext  # noqa: E402
from tap.ml.tiers.tier6_chronos import ChronosDetector  # noqa: E402


class FakePipeline:
    """Прогнозирует медиану, равную последнему значению контекста."""

    def __init__(self) -> None:
        self.calls = 0

    def predict(
        self,
        context: torch.Tensor,
        prediction_length: int,
        num_samples: int,
    ) -> torch.Tensor:
        self.calls += 1
        last = context[0, -1]
        return last.expand(1, num_samples, prediction_length).clone()


def make_ctx(window: dict, flows: list[float]) -> WindowContext:
    x = window_vector(window)
    return WindowContext(
        window=window,
        x=x,
        x_scaled=x,
        history=(),
        flows_history=flows,
    )


def steady_flows() -> list[float]:
    rng = np.random.default_rng(5)
    return [100.0 + float(rng.normal(0, 3)) for _ in range(40)]


def test_skips_disallowed_window_size() -> None:
    detector = ChronosDetector(FakePipeline(), threshold=3.0, window_sizes=(60,))
    ctx = make_ctx({"window_size_s": 10, "n_flows": 100}, steady_flows())
    assert detector.score(ctx) is None


def test_skips_short_context() -> None:
    detector = ChronosDetector(FakePipeline(), threshold=3.0)
    ctx = make_ctx({"window_size_s": 60, "n_flows": 100}, [100.0] * 5)
    assert detector.score(ctx) is None


def test_spike_scores_high_steady_scores_low() -> None:
    pipeline = FakePipeline()
    detector = ChronosDetector(pipeline, threshold=3.0)
    flows = steady_flows()
    normal = detector.score(
        make_ctx({"window_size_s": 60, "n_flows": flows[-1]}, flows),
    )
    spike = detector.score(make_ctx({"window_size_s": 60, "n_flows": 5000}, flows))
    assert normal is not None
    assert spike is not None
    assert normal < 0.5
    assert spike == 1.0
    assert pipeline.calls == 2
