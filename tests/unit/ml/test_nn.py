import pytest

np = pytest.importorskip("numpy")
torch = pytest.importorskip("torch")
pytest.importorskip("peft")

from pathlib import Path  # noqa: E402

from tap.ml.nn.ft_transformer import FTTransformer  # noqa: E402
from tap.ml.nn.lora import apply_lora, load_lora, save_lora  # noqa: E402
from tap.ml.nn.patchtst import PatchTST  # noqa: E402
from tap.ml.tiers.base import WindowContext  # noqa: E402
from tap.ml.tiers.tier4_ft import FTDetector  # noqa: E402
from tap.ml.tiers.tier5_patchtst import PatchTSTDetector  # noqa: E402

N_FEATURES = 20
SEQ_LEN = 24


def small_ft() -> FTTransformer:
    return FTTransformer(n_features=N_FEATURES, d_model=16, n_layers=1, n_heads=2)


def small_patchtst() -> PatchTST:
    return PatchTST(
        n_features=N_FEATURES,
        seq_len=SEQ_LEN,
        d_model=16,
        n_layers=1,
        n_heads=2,
    )


def test_ft_forward_shape() -> None:
    model = small_ft()
    out = model(torch.randn(4, N_FEATURES))
    assert out.shape == (4,)


def test_patchtst_forward_shape() -> None:
    model = small_patchtst()
    out = model(torch.randn(4, SEQ_LEN, N_FEATURES))
    assert out.shape == (4,)


def test_ft_tiny_overfit() -> None:
    torch.manual_seed(0)
    model = small_ft()
    x = torch.cat([torch.zeros(16, N_FEATURES), torch.ones(16, N_FEATURES) * 3])
    y = torch.cat([torch.zeros(16), torch.ones(16)])
    opt = torch.optim.AdamW(model.parameters(), lr=1e-2)
    loss_fn = torch.nn.BCEWithLogitsLoss()
    for _ in range(60):
        opt.zero_grad()
        loss = loss_fn(model(x), y)
        loss.backward()
        opt.step()
    model.eval()
    with torch.no_grad():
        pred = (torch.sigmoid(model(x)) > 0.5).float()
    assert (pred == y).float().mean() > 0.9


def test_lora_roundtrip(tmp_path: Path) -> None:
    torch.manual_seed(0)
    base = small_ft()
    peft_model = apply_lora(base, r=2, alpha=4)
    # сдвигаем LoRA-веса, чтобы выход отличался от base
    with torch.no_grad():
        for name, param in peft_model.named_parameters():
            if "lora_B" in name:
                param.add_(0.5)
    x = torch.randn(3, N_FEATURES)
    peft_model.eval()
    with torch.no_grad():
        expected = peft_model(x)
    save_lora(peft_model, tmp_path / "lora")

    torch.manual_seed(0)
    fresh_base = small_ft()
    loaded = load_lora(fresh_base, tmp_path / "lora")
    loaded.eval()
    with torch.no_grad():
        actual = loaded(x)
    assert torch.allclose(expected, actual, atol=1e-6)


def make_ctx(history_len: int) -> WindowContext:
    rng = np.random.default_rng(3)
    x = rng.normal(size=N_FEATURES)
    return WindowContext(
        window={},
        x=x,
        x_scaled=x,
        history=[rng.normal(size=N_FEATURES) for _ in range(history_len)],
        flows_history=[],
    )


def test_ft_detector_score_range() -> None:
    detector = FTDetector(small_ft())
    score = detector.score(make_ctx(0))
    assert score is not None
    assert 0.0 <= score <= 1.0


def test_patchtst_detector_cold_key() -> None:
    detector = PatchTSTDetector(small_patchtst(), seq_len=SEQ_LEN, min_context=8)
    assert detector.score(make_ctx(2)) is None
    score = detector.score(make_ctx(10))
    assert score is not None
    assert 0.0 <= score <= 1.0


def test_patchtst_detector_full_history() -> None:
    detector = PatchTSTDetector(small_patchtst(), seq_len=SEQ_LEN)
    score = detector.score(make_ctx(40))
    assert score is not None
    assert 0.0 <= score <= 1.0
