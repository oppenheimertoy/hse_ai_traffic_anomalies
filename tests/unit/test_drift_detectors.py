import random

from tap.drift_detector.detectors import FeatureMonitor


def test_no_drift_on_stationary_stream() -> None:
    rng = random.Random(42)
    monitor = FeatureMonitor()
    events = []
    for _ in range(2000):
        events.extend(monitor.update(rng.gauss(100.0, 5.0)))
    assert events == []


def test_detects_mean_shift() -> None:
    rng = random.Random(42)
    monitor = FeatureMonitor()
    events = []
    # стационарный участок, затем резкий сдвиг среднего вверх
    for _ in range(1000):
        events.extend(monitor.update(rng.gauss(100.0, 5.0)))
    assert events == []
    for _ in range(1000):
        events.extend(monitor.update(rng.gauss(500.0, 5.0)))
    assert events
    detectors = {e.detector for e in events}
    assert "ADWIN" in detectors


def test_event_fields_populated() -> None:
    rng = random.Random(7)
    monitor = FeatureMonitor()
    events = []
    for _ in range(500):
        events.extend(monitor.update(rng.gauss(10.0, 1.0)))
    for _ in range(500):
        events.extend(monitor.update(rng.gauss(1000.0, 1.0)))
    assert events
    first = events[0]
    assert first.n_samples_seen > 500
    assert first.current_mean is not None
    # эталон копился на стационарном участке — около 10
    assert first.reference_mean is not None
    assert first.reference_mean < first.current_mean


def test_reference_resets_after_drift() -> None:
    monitor = FeatureMonitor()
    events = []
    for _ in range(500):
        events.extend(monitor.update(10.0))
    for _ in range(500):
        events.extend(monitor.update(1000.0))
    assert events
    assert monitor.ref_n < 1000
