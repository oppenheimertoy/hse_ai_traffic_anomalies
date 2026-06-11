import pytest

np = pytest.importorskip("numpy")

from tap.common.models.windows import FEATURE_NAMES  # noqa: E402
from tap.ml.features import bytes_per_packet, window_vector  # noqa: E402
from tap.ml.history import KeyHistory  # noqa: E402


def test_window_vector_order_and_defaults() -> None:
    window = {"n_flows": 7, "tcp_ratio": 0.5, "source_key": "10.0.0.1"}
    vec = window_vector(window)
    assert vec.shape == (len(FEATURE_NAMES),)
    assert vec[FEATURE_NAMES.index("n_flows")] == 7.0
    assert vec[FEATURE_NAMES.index("tcp_ratio")] == 0.5
    assert vec[FEATURE_NAMES.index("n_bytes_orig")] == 0.0


def test_window_vector_none_values() -> None:
    window = dict.fromkeys(FEATURE_NAMES)
    assert window_vector(window).sum() == 0.0


def test_bytes_per_packet() -> None:
    assert bytes_per_packet({"n_packets": 0}) == 0.0
    win = {"n_packets": 10, "n_bytes_orig": 300, "n_bytes_resp": 700}
    assert bytes_per_packet(win) == 100.0


def test_history_append_and_maxlen() -> None:
    hist = KeyHistory(seq_len=3, flows_len=2, max_keys=10)
    key = ("t1", 60, "10.0.0.1")
    for i in range(5):
        hist.append(key, np.full(2, float(i)), n_flows=i)
    entry = hist.get(key)
    assert len(entry.vectors) == 3
    assert list(entry.flows) == [3.0, 4.0]
    assert entry.vectors[-1][0] == 4.0


def test_history_lru_eviction() -> None:
    hist = KeyHistory(seq_len=4, flows_len=4, max_keys=2)
    for i in range(3):
        hist.append(("t1", 60, f"k{i}"), np.zeros(1), n_flows=1)
    assert len(hist) == 2
    fresh = hist.get(("t1", 60, "k0"))
    assert len(fresh.vectors) == 0
