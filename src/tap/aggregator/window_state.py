import time
from dataclasses import dataclass, field

from tap.aggregator.features import WindowAccumulator


@dataclass
class OpenWindow:
    tenant_id: str
    source_key: str
    key_type: str  # HOST | FILE
    window_start: int  # unix millis
    acc: WindowAccumulator = field(default_factory=WindowAccumulator)
    last_update: float = field(default_factory=time.monotonic)


class WindowStore:
    """Tumbling event-time окна с watermark, grace-периодом и idle-flush.

    Watermark общий на консьюмер: max(event_time) - grace. Поздние события
    (окно уже закрыто) считаются в n_late_dropped следующего окна того же
    ключа. Idle-flush нужен pcap-реплеям: после конца файла event time
    останавливается и watermark сам окна не закроет.
    """

    def __init__(
        self,
        *,
        window_size_s: int,
        grace_s: int,
        idle_flush_s: float,
        max_open: int,
    ) -> None:
        self._size_ms = window_size_s * 1000
        self._grace_ms = grace_s * 1000
        self._idle_flush_s = idle_flush_s
        self._max_open = max_open
        self._windows: dict[tuple[str, str, int], OpenWindow] = {}
        self._late: dict[tuple[str, str], int] = {}
        self._max_event_ms = 0

    @property
    def watermark_ms(self) -> int:
        return self._max_event_ms - self._grace_ms

    @property
    def n_open(self) -> int:
        return len(self._windows)

    def add(
        self,
        tenant_id: str,
        source_key: str,
        key_type: str,
        event_time_ms: int,
        event: dict,
    ) -> None:
        self._max_event_ms = max(self._max_event_ms, event_time_ms)
        start = event_time_ms - event_time_ms % self._size_ms
        key = (tenant_id, source_key, start)
        win = self._windows.get(key)
        if win is None:
            if start + self._size_ms <= self.watermark_ms:
                late_key = (tenant_id, source_key)
                self._late[late_key] = self._late.get(late_key, 0) + 1
                return
            win = OpenWindow(tenant_id, source_key, key_type, start)
            self._windows[key] = win
        win.acc.add(event)
        win.last_update = time.monotonic()

    def pop_ready(self) -> list[tuple[OpenWindow, int]]:
        """Окна, закрытые watermark'ом, плюс старейшие сверх лимита открытых."""
        keys = [
            k
            for k, w in self._windows.items()
            if w.window_start + self._size_ms <= self.watermark_ms
        ]
        overflow = len(self._windows) - len(keys) - self._max_open
        if overflow > 0:
            remaining = sorted(
                (k for k in self._windows if k not in set(keys)),
                key=lambda k: k[2],
            )
            keys.extend(remaining[:overflow])
        return self._pop(keys)

    def pop_idle(self) -> list[tuple[OpenWindow, int]]:
        now = time.monotonic()
        keys = [
            k
            for k, w in self._windows.items()
            if now - w.last_update >= self._idle_flush_s
        ]
        return self._pop(keys)

    def _pop(self, keys: list[tuple[str, str, int]]) -> list[tuple[OpenWindow, int]]:
        result = []
        for key in sorted(keys, key=lambda k: k[2]):
            win = self._windows.pop(key)
            late = self._late.pop((win.tenant_id, win.source_key), 0)
            result.append((win, late))
        return result
