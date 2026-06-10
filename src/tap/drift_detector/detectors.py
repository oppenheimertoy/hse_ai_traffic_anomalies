from dataclasses import dataclass, field

from river import drift


@dataclass
class DriftEvent:
    detector: str  # ADWIN | PAGE_HINKLEY
    reference_mean: float | None
    current_mean: float | None
    n_samples_seen: int


@dataclass
class _RunningStats:
    """Welford: бегущие mean/std для стандартизации потока."""

    n: int = 0
    mean: float = 0.0
    m2: float = 0.0

    def update(self, x: float) -> None:
        self.n += 1
        d = x - self.mean
        self.mean += d / self.n
        self.m2 += d * (x - self.mean)

    @property
    def std(self) -> float:
        if self.n < 2:  # noqa: PLR2004
            return 0.0
        return (self.m2 / self.n) ** 0.5

    def zscore(self, x: float) -> float:
        std = self.std
        if std < 1e-9:  # noqa: PLR2004
            return 0.0
        return (x - self.mean) / std


def _make_ph() -> drift.PageHinkley:
    # дефолтный delta=0.005 даёт ложные срабатывания на стационарном шуме;
    # на z-нормированном потоке threshold=50/delta=0.1 — ~0 FP на 10k окон
    return drift.PageHinkley(threshold=50, delta=0.1)


# пока baseline не набрал столько сэмплов, z-score слишком шумный для PH
PH_WARMUP_SAMPLES = 30


@dataclass
class FeatureMonitor:
    """Пара онлайн-детекторов на один временной ряд значений фичи.

    ADWIN работает по сырым значениям, PageHinkley — по z-score
    относительно бегущей статистики (масштабы фичей различаются на порядки).
    """

    adwin: drift.ADWIN = field(default_factory=drift.ADWIN)
    ph: drift.PageHinkley = field(default_factory=_make_ph)
    stats: _RunningStats = field(default_factory=_RunningStats)
    n_seen: int = 0
    # бегущее среднее с момента последнего дрифта — «эталон» для алерта
    ref_sum: float = 0.0
    ref_n: int = 0

    def update(self, value: float) -> list[DriftEvent]:
        self.n_seen += 1
        events = []

        self.adwin.update(value)
        if self.adwin.drift_detected:
            events.append(
                DriftEvent(
                    detector="ADWIN",
                    reference_mean=self._reference_mean(),
                    current_mean=float(self.adwin.estimation),
                    n_samples_seen=self.n_seen,
                ),
            )

        warmed_up = self.stats.n >= PH_WARMUP_SAMPLES
        zscore = self.stats.zscore(value)
        self.stats.update(value)
        if warmed_up:
            self.ph.update(zscore)
        if warmed_up and self.ph.drift_detected:
            events.append(
                DriftEvent(
                    detector="PAGE_HINKLEY",
                    reference_mean=self._reference_mean(),
                    current_mean=value,
                    n_samples_seen=self.n_seen,
                ),
            )
            # после дрифта baseline для z-score переучиваем с нуля
            self.stats = _RunningStats()

        if events:
            self.ref_sum = 0.0
            self.ref_n = 0
        else:
            self.ref_sum += value
            self.ref_n += 1
        return events

    def _reference_mean(self) -> float | None:
        if self.ref_n == 0:
            return None
        return self.ref_sum / self.ref_n
