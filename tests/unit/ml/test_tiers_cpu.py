import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("sklearn")

from tap.ml.features import window_vector  # noqa: E402
from tap.ml.tiers.base import WindowContext  # noqa: E402
from tap.ml.tiers.tier1_rules import SignatureRules  # noqa: E402
from tap.ml.tiers.tier2_zscore import ZScoreDetector, fit_key_stats  # noqa: E402
from tap.ml.tiers.tier3_iforest import fit_iforest  # noqa: E402


def make_ctx(window: dict) -> WindowContext:
    x = window_vector(window)
    return WindowContext(
        window=window,
        x=x,
        x_scaled=x,
        history=(),
        flows_history=(),
    )


def test_tier1_port_scan() -> None:
    window = {
        "entropy_dst_port": 4.0,
        "syn_scan_ratio": 0.9,
        "unique_dst_ports": 100,
        "unique_dst_ips": 50,
        "n_packets": 100,
        "n_bytes_orig": 100_000,
    }
    assert SignatureRules().score(make_ctx(window)) == 0.9


def test_tier1_benign() -> None:
    window = {
        "n_flows": 3,
        "unique_dst_ips": 10,
        "failed_conn_ratio": 0.05,
        "n_packets": 100,
        "n_bytes_orig": 50_000,
        "n_bytes_resp": 100_000,
    }
    assert SignatureRules().score(make_ctx(window)) == 0.0


def test_tier1_burst_requires_p99() -> None:
    window = {
        "n_flows": 10_000,
        "unique_dst_ips": 100,
        "n_packets": 10_000,
        "n_bytes_orig": 10_000_000,
    }
    assert SignatureRules().score(make_ctx(window)) == 0.0
    assert SignatureRules(flows_p99=100.0).score(make_ctx(window)) == 0.8


def test_tier2_per_key_vs_global() -> None:
    rng = np.random.default_rng(42)
    # k0 — много окон (per-key статистика), k1 — мало (global fallback)
    keys = ["k0"] * 50 + ["k1"] * 2
    x = rng.normal(100.0, 5.0, size=(52, 20))
    stats = fit_key_stats(keys, x)
    assert "k0" in stats.per_key_mean
    assert "k1" not in stats.per_key_mean

    detector = ZScoreDetector(stats)
    normal = make_ctx({"source_key": "k0"})
    normal.x = rng.normal(100.0, 5.0, size=20)
    outlier = make_ctx({"source_key": "k0"})
    outlier.x = np.full(20, 1000.0)
    assert detector.score(outlier) == 1.0
    assert detector.score(outlier) > detector.score(normal)


def test_tier3_outlier_scores_higher() -> None:
    rng = np.random.default_rng(7)
    x = rng.normal(0.0, 1.0, size=(300, 20))
    detector = fit_iforest(x)
    inlier = make_ctx({})
    inlier.x_scaled = np.zeros(20)
    outlier = make_ctx({})
    outlier.x_scaled = np.full(20, 8.0)
    s_in = detector.score(inlier)
    s_out = detector.score(outlier)
    assert s_in is not None
    assert s_out is not None
    assert 0.0 <= s_in <= 1.0
    assert s_out > s_in
    assert s_out > 0.8
