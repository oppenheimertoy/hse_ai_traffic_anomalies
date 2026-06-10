from tap.aggregator.window_state import WindowStore


def make_store(**kwargs: object) -> WindowStore:
    defaults: dict = {
        "window_size_s": 60,
        "grace_s": 120,
        "idle_flush_s": 300,
        "max_open": 1000,
    }
    defaults.update(kwargs)
    return WindowStore(**defaults)


EVENT: dict = {"traffic": {}, "src_endpoint": {}, "dst_endpoint": {}}

T0 = 1_700_000_020_000  # 40 секунд после границы минутного окна


def test_window_boundaries() -> None:
    store = make_store()
    store.add("t", "h1", "HOST", T0, EVENT)
    store.add("t", "h1", "HOST", T0 + 10_000, EVENT)  # то же окно
    store.add("t", "h1", "HOST", T0 + 30_000, EVENT)  # следующее окно
    assert store.n_open == 2


def test_watermark_closes_windows() -> None:
    store = make_store()
    store.add("t", "h1", "HOST", T0, EVENT)
    assert store.pop_ready() == []

    # событие сильно позже: watermark перешагнул конец первого окна
    store.add("t", "h1", "HOST", T0 + 250_000, EVENT)
    ready = store.pop_ready()
    assert len(ready) == 1
    win, n_late = ready[0]
    assert win.window_start == T0 - 40_000
    assert win.acc.n_flows == 1
    assert n_late == 0
    assert store.n_open == 1


def test_late_event_dropped_and_counted() -> None:
    store = make_store()
    store.add("t", "h1", "HOST", T0, EVENT)
    store.add("t", "h1", "HOST", T0 + 250_000, EVENT)
    assert len(store.pop_ready()) == 1

    # событие в уже закрытое окно
    store.add("t", "h1", "HOST", T0 + 1, EVENT)
    assert store.n_open == 1

    store.add("t", "h1", "HOST", T0 + 500_000, EVENT)
    ready = store.pop_ready()
    assert len(ready) == 1
    _, n_late = ready[0]
    assert n_late == 1


def test_keys_are_independent() -> None:
    store = make_store()
    store.add("t", "h1", "HOST", T0, EVENT)
    store.add("t", "h2", "HOST", T0, EVENT)
    store.add("t2", "h1", "HOST", T0, EVENT)
    assert store.n_open == 3


def test_idle_flush() -> None:
    store = make_store(idle_flush_s=0)
    store.add("t", "f.pcap", "FILE", T0, EVENT)
    ready = store.pop_idle()
    assert len(ready) == 1
    assert ready[0][0].key_type == "FILE"
    assert store.n_open == 0


def test_max_open_overflow_flushes_oldest() -> None:
    store = make_store(max_open=2, grace_s=10_000)
    store.add("t", "h1", "HOST", T0, EVENT)
    store.add("t", "h2", "HOST", T0 + 60_000, EVENT)
    store.add("t", "h3", "HOST", T0 + 120_000, EVENT)
    ready = store.pop_ready()
    assert len(ready) == 1
    assert ready[0][0].source_key == "h1"
    assert store.n_open == 2
