import numpy as np

from tap.common.models.windows import FEATURE_NAMES


def window_vector(window: dict) -> np.ndarray:
    """Вектор фичей окна в фиксированном порядке FEATURE_NAMES."""
    return np.array(
        [float(window.get(name) or 0.0) for name in FEATURE_NAMES],
        dtype=np.float64,
    )


def bytes_per_packet(window: dict) -> float:
    n_packets = window.get("n_packets") or 0
    if n_packets <= 0:
        return 0.0
    total = (window.get("n_bytes_orig") or 0) + (window.get("n_bytes_resp") or 0)
    return total / n_packets
