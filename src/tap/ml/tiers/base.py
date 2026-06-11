from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass
class WindowContext:
    """Всё, что нужно тиру для скоринга одного окна."""

    window: dict
    x: np.ndarray  # сырые фичи в порядке FEATURE_NAMES
    x_scaled: np.ndarray  # после scaler тенанта (или сырые в base-only)
    history: Sequence[np.ndarray]  # scaled-вектора прошлых окон ключа
    flows_history: Sequence[float]  # n_flows прошлых окон ключа


class TierDetector(Protocol):
    name: str

    def score(self, ctx: WindowContext) -> float | None: ...
