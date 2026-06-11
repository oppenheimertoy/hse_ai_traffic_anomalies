from collections import deque
from dataclasses import dataclass

import numpy as np
from cachetools import LRUCache


@dataclass
class KeyEntry:
    vectors: deque  # scaled-вектора прошлых окон (для последовательностных тиров)
    flows: deque  # n_flows прошлых окон (контекст Chronos)


class KeyHistory:
    """История окон по ключу (tenant, window_size, source_key).

    LRU-вытеснение ограничивает память при большом числе ключей.
    Текущее окно добавляется ПОСЛЕ скоринга, чтобы не попадать
    в собственный контекст.
    """

    def __init__(self, seq_len: int, flows_len: int, max_keys: int) -> None:
        self._seq_len = seq_len
        self._flows_len = flows_len
        self._cache: LRUCache = LRUCache(maxsize=max_keys)

    def get(self, key: tuple[str, int, str]) -> KeyEntry:
        entry = self._cache.get(key)
        if entry is None:
            entry = KeyEntry(
                vectors=deque(maxlen=self._seq_len),
                flows=deque(maxlen=self._flows_len),
            )
            self._cache[key] = entry
        return entry

    def append(
        self,
        key: tuple[str, int, str],
        x_scaled: np.ndarray,
        n_flows: float,
    ) -> None:
        entry = self.get(key)
        entry.vectors.append(x_scaled)
        entry.flows.append(float(n_flows))

    def __len__(self) -> int:
        return len(self._cache)
