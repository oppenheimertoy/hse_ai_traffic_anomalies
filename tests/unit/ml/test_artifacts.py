import pytest

np = pytest.importorskip("numpy")
torch = pytest.importorskip("torch")
pytest.importorskip("peft")
pytest.importorskip("sklearn")
pytest.importorskip("joblib")

from pathlib import Path  # noqa: E402

from sklearn.preprocessing import StandardScaler  # noqa: E402

from tap.ml.artifacts import (  # noqa: E402
    load_base_bundle,
    load_tenant_bundle,
    save_base_bundle,
    save_tenant_bundle,
)
from tap.ml.constants import TIER_NAMES  # noqa: E402
from tap.ml.nn.ft_transformer import FTTransformer  # noqa: E402
from tap.ml.nn.lora import apply_lora  # noqa: E402
from tap.ml.nn.patchtst import PatchTST  # noqa: E402
from tap.ml.tiers.stacking import fit_stacking  # noqa: E402
from tap.ml.tiers.tier2_zscore import fit_key_stats  # noqa: E402
from tap.ml.tiers.tier3_iforest import fit_iforest  # noqa: E402

FT_PARAMS = {"n_features": 20, "d_model": 16, "n_layers": 1, "n_heads": 2}
PATCH_PARAMS = {
    "n_features": 20,
    "seq_len": 24,
    "d_model": 16,
    "n_layers": 1,
    "n_heads": 2,
}


def make_base_dir(path: Path) -> None:
    rng = np.random.default_rng(0)
    scaler = StandardScaler().fit(rng.normal(size=(50, 20)))
    manifest = {
        "kind": "base",
        "label": "60s",
        "ft_params": FT_PARAMS,
        "patchtst_params": PATCH_PARAMS,
    }
    save_base_bundle(
        path,
        manifest,
        scaler,
        FTTransformer(**FT_PARAMS),
        PatchTST(**PATCH_PARAMS),
    )


def test_base_bundle_roundtrip(tmp_path: Path) -> None:
    make_base_dir(tmp_path / "base")
    bundle = load_base_bundle(tmp_path / "base")
    assert bundle.manifest["label"] == "60s"
    x = torch.randn(2, 20)
    out = bundle.make_ft()(x)
    assert out.shape == (2,)
    out_seq = bundle.make_patchtst()(torch.randn(2, 24, 20))
    assert out_seq.shape == (2,)


def test_tenant_bundle_roundtrip(tmp_path: Path) -> None:
    rng = np.random.default_rng(1)
    make_base_dir(tmp_path / "base")
    base = load_base_bundle(tmp_path / "base")

    x = rng.normal(size=(60, 20))
    keys = ["k0"] * 30 + ["k1"] * 30
    key_stats = fit_key_stats(keys, x)
    iforest = fit_iforest(x)
    scaler = StandardScaler().fit(x)
    rows = [dict.fromkeys(TIER_NAMES, float(i % 2)) for i in range(40)]
    stacking = fit_stacking(rows, np.array([i % 2 for i in range(40)]))
    ft_lora = apply_lora(base.make_ft(), r=2, alpha=4)
    patch_lora = apply_lora(base.make_patchtst(), r=2, alpha=4)

    manifest = {"kind": "tenant", "tenant_id": "t1", "label": "60s"}
    save_tenant_bundle(
        tmp_path / "tenant",
        manifest,
        scaler,
        key_stats,
        iforest,
        ft_lora,
        patch_lora,
        tier6_threshold=4.2,
        stacking=stacking,
    )
    bundle = load_tenant_bundle(tmp_path / "tenant", base)
    assert bundle.manifest["tenant_id"] == "t1"
    assert bundle.tier6_threshold == 4.2
    assert set(bundle.key_stats.per_key_mean) == {"k0", "k1"}
    assert bundle.key_stats.z_max == key_stats.z_max
    assert bundle.ft_model is not None
    assert bundle.patchtst_model is not None
    ft_lora.eval()
    bundle.ft_model.eval()
    with torch.no_grad():
        expected = ft_lora(torch.ones(1, 20))
        actual = bundle.ft_model(torch.ones(1, 20))
    assert torch.allclose(expected, actual, atol=1e-6)
    assert bundle.stacking.threshold == stacking.threshold


def test_tenant_bundle_without_lora(tmp_path: Path) -> None:
    rng = np.random.default_rng(2)
    make_base_dir(tmp_path / "base")
    base = load_base_bundle(tmp_path / "base")
    x = rng.normal(size=(30, 20))
    save_tenant_bundle(
        tmp_path / "tenant",
        {"kind": "tenant"},
        StandardScaler().fit(x),
        fit_key_stats(["k"] * 30, x),
        fit_iforest(x),
        ft_lora=None,
        patchtst_lora=None,
        tier6_threshold=0.0,
        stacking=fit_stacking(
            [dict.fromkeys(TIER_NAMES, float(i % 2)) for i in range(20)],
            np.array([i % 2 for i in range(20)]),
        ),
    )
    bundle = load_tenant_bundle(tmp_path / "tenant", base)
    assert bundle.ft_model is None
    assert bundle.patchtst_model is None
