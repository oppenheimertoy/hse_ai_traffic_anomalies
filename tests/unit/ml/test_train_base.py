import pytest

np = pytest.importorskip("numpy")
torch = pytest.importorskip("torch")
pd = pytest.importorskip("pandas")
pytest.importorskip("sklearn")

from pathlib import Path  # noqa: E402

from tap.common.models.windows import FEATURE_NAMES  # noqa: E402
from tap.ml.artifacts import load_base_bundle  # noqa: E402
from tap.ml.training import build_sequences  # noqa: E402
from tap.train_base.train import train_base_bundle  # noqa: E402


def test_build_sequences_padding_and_order() -> None:
    x = np.arange(10, dtype=np.float32).reshape(5, 2)
    y = np.array([0, 0, 1, 0, 1], dtype=np.float32)
    keys = np.array(["a", "a", "a", "b", "b"])
    order = np.array([2, 1, 3, 1, 2])
    seqs, labels = build_sequences(x, y, keys, order, seq_len=3)
    assert seqs.shape == (5, 3, 2)
    # ключ a, первая по времени строка (index 1) — паддинг самой собой
    assert np.allclose(seqs[0], np.tile(x[1], (3, 1)))
    # ключ a, последняя по времени (index 2): [row1, row0, row2]
    assert np.allclose(seqs[2], np.stack([x[1], x[0], x[2]]))
    assert labels[2] == 1.0


def make_df(n: int = 120) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    rows = []
    for i in range(n):
        anomaly = i % 4 == 0
        base = 50.0 if anomaly else 5.0
        row = {name: float(base + rng.normal(0, 1)) for name in FEATURE_NAMES}
        row["label"] = int(anomaly)
        row["source_key"] = f"10.0.0.{i % 3}"
        row["window_start"] = 1_000_000 + i * 60_000
        rows.append(row)
    return pd.DataFrame(rows)


def test_train_base_bundle_roundtrip(tmp_path: Path) -> None:
    metrics = train_base_bundle(
        make_df(),
        label_col="label",
        window_label="60s",
        output=tmp_path / "bundle",
        seq_len=8,
        epochs=2,
        batch_size=32,
    )
    assert "ft_val_pr_auc" in metrics
    assert "patchtst_val_pr_auc" in metrics
    bundle = load_base_bundle(tmp_path / "bundle")
    assert bundle.manifest["label"] == "60s"
    out = bundle.make_ft()(torch.randn(2, len(FEATURE_NAMES)))
    assert out.shape == (2,)


def test_train_base_missing_columns() -> None:
    df = pd.DataFrame({"n_flows": [1.0], "label": [0]})
    with pytest.raises(ValueError, match="missing columns"):
        train_base_bundle(
            df,
            label_col="label",
            window_label="60s",
            output=Path("/tmp/unused"),  # noqa: S108
        )
