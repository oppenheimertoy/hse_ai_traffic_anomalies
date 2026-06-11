import time

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("torch")
pd = pytest.importorskip("pandas")
pytest.importorskip("sklearn")
pytest.importorskip("mlflow")

from pathlib import Path  # noqa: E402

from tap.common.models.windows import FEATURE_NAMES  # noqa: E402
from tap.ml.artifacts import load_tenant_bundle, save_base_bundle  # noqa: E402
from tap.ml.nn.ft_transformer import FTTransformer  # noqa: E402
from tap.ml.nn.patchtst import PatchTST  # noqa: E402
from tap.retrain.orchestrator import RetrainOrchestrator  # noqa: E402
from tap.retrain.pseudo_label import pseudo_labels  # noqa: E402
from tap.retrain.train_tenant import train_tenant_bundle  # noqa: E402
from tap.settings import Settings  # noqa: E402
from tap.train_base.train import train_base_bundle  # noqa: E402

FT_PARAMS = {
    "n_features": len(FEATURE_NAMES),
    "d_model": 16,
    "n_layers": 1,
    "n_heads": 2,
}
PATCH_PARAMS = {**FT_PARAMS, "seq_len": 8, "patch_len": 4, "stride": 2}


def make_df(n: int = 400) -> pd.DataFrame:
    rng = np.random.default_rng(7)
    rows = []
    for i in range(n):
        anomaly = i % 5 == 0
        row = {name: float(abs(rng.normal(5, 1))) for name in FEATURE_NAMES}
        row["failed_conn_ratio"] = 0.0
        row["unique_dst_ips"] = 10.0
        if anomaly:
            # сигнатура port scan -> tier1 = 0.9 -> pseudo-позитив
            row["entropy_dst_port"] = 4.0
            row["syn_scan_ratio"] = 0.9
            row["unique_dst_ports"] = 50.0
        row["source_key"] = f"10.0.0.{i % 3}"
        row["window_start"] = 1_000_000 + i * 60_000
        rows.append(row)
    return pd.DataFrame(rows)


def make_base(path: Path):  # noqa: ANN201
    from tap.ml.artifacts import load_base_bundle

    save_base_bundle(
        path,
        {"kind": "base", "ft_params": FT_PARAMS, "patchtst_params": PATCH_PARAMS},
        None,
        FTTransformer(**FT_PARAMS),
        PatchTST(**PATCH_PARAMS),
    )
    return load_base_bundle(path)


def test_pseudo_labels_signature_and_outliers() -> None:
    df = make_df(200)
    labels = pseudo_labels(df)
    anomaly_idx = [i for i in range(200) if i % 5 == 0]
    assert all(labels[i] == 1.0 for i in anomaly_idx)
    # benign-строки в основном не размечены позитивом
    benign = [i for i in range(200) if i % 5 != 0]
    assert labels[benign].mean() < 0.05


def test_train_tenant_bundle_roundtrip(tmp_path: Path) -> None:
    base = make_base(tmp_path / "base")
    result = train_tenant_bundle(
        make_df(),
        base,
        tenant_id="t1",
        label="60s",
        output=tmp_path / "tenant",
        epochs=1,
        min_windows=100,
        base_version="1",
    )
    assert result.status == "done"
    assert result.metrics["n_positives"] >= 20
    assert "ft_val_pr_auc" in result.metrics
    bundle = load_tenant_bundle(tmp_path / "tenant", base)
    assert bundle.manifest["flows_p99"] > 0
    assert bundle.manifest["base_version"] == "1"
    assert bundle.ft_model is not None
    assert bundle.patchtst_model is not None
    assert bundle.tier6_threshold == 0.0  # chronos не передан
    assert 0.3 <= bundle.stacking.threshold <= 0.9


def test_train_tenant_skips_small(tmp_path: Path) -> None:
    base = make_base(tmp_path / "base")
    result = train_tenant_bundle(
        make_df(50),
        base,
        tenant_id="t1",
        label="60s",
        output=tmp_path / "tenant",
    )
    assert result.status == "skipped"
    assert result.reason == "not_enough_windows"


def test_orchestrator_enqueue_dedup_and_cooldown() -> None:
    orch = RetrainOrchestrator(Settings())
    assert orch.enqueue("t1", "60s", "drift")
    # дубль, пока заявка в очереди
    assert not orch.enqueue("t1", "60s", "drift")
    orch._queued.discard(("t1", "60s"))  # noqa: SLF001
    orch._last_run[("t1", "60s")] = time.monotonic()  # noqa: SLF001
    # cooldown после запуска
    assert not orch.enqueue("t1", "60s", "cron")
    # другая пара label не блокируется
    assert orch.enqueue("t1", "1h", "drift")


def test_train_base_and_tenant_share_features(tmp_path: Path) -> None:
    # smoke: base, обученный train_base, годится для train_tenant
    df = make_df(160)
    df["label"] = [int(i % 5 == 0) for i in range(160)]
    train_base_bundle(
        df,
        label_col="label",
        window_label="60s",
        output=tmp_path / "base",
        seq_len=8,
        epochs=1,
        batch_size=64,
    )
    from tap.ml.artifacts import load_base_bundle

    base = load_base_bundle(tmp_path / "base")
    result = train_tenant_bundle(
        df.drop(columns=["label"]),
        base,
        tenant_id="t1",
        label="60s",
        output=tmp_path / "tenant",
        epochs=1,
        min_windows=100,
    )
    assert result.status == "done"
