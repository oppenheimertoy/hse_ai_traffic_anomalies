import io
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("torch")
pytest.importorskip("sklearn")
pytest.importorskip("mlflow")

from pathlib import Path  # noqa: E402

import fastavro  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

from tap.common.avro.registry import load_schema  # noqa: E402
from tap.common.kafka import topics  # noqa: E402
from tap.common.models.windows import FEATURE_NAMES  # noqa: E402
from tap.ml.artifacts import save_base_bundle, save_tenant_bundle  # noqa: E402
from tap.ml.constants import TIER_NAMES  # noqa: E402
from tap.ml.ensemble import ScoredWindow  # noqa: E402
from tap.ml.nn.ft_transformer import FTTransformer  # noqa: E402
from tap.ml.nn.patchtst import PatchTST  # noqa: E402
from tap.ml.tiers.stacking import fit_stacking  # noqa: E402
from tap.ml.tiers.tier2_zscore import fit_key_stats  # noqa: E402
from tap.ml.tiers.tier3_iforest import fit_iforest  # noqa: E402
from tap.ml_inference.runtime import EnsembleRuntime  # noqa: E402
from tap.ml_inference.service import (  # noqa: E402
    CH_COLUMNS,
    MLInferenceService,
    build_detection,
)
from tap.settings import Settings  # noqa: E402

SCHEMAS_DIR = Path(__file__).parents[3] / "schemas" / "avro"

FT_PARAMS = {
    "n_features": len(FEATURE_NAMES),
    "d_model": 16,
    "n_layers": 1,
    "n_heads": 2,
}
PATCH_PARAMS = {**FT_PARAMS, "seq_len": 8, "patch_len": 4, "stride": 2}


def make_window(**overrides) -> dict:
    window = dict.fromkeys(FEATURE_NAMES, 1.0)
    window.update(
        tenant_id="t1",
        source_key="10.0.0.1",
        key_type="HOST",
        window_size_s=60,
        window_start=1_000_000,
        window_end=1_060_000,
        n_flows=1.0,
        failed_conn_ratio=0.0,
        unique_dst_ips=10.0,
    )
    window.update(overrides)
    return window


def port_scan_window() -> dict:
    return make_window(
        entropy_dst_port=4.0,
        syn_scan_ratio=0.9,
        unique_dst_ports=50.0,
    )


class FakeRegistry:
    def __init__(self, versions: dict, paths: dict | None = None) -> None:
        self.versions = versions
        self.paths = paths or {}
        self.calls: list[str] = []

    def current_version_sync(self, name: str) -> str | None:
        self.calls.append(name)
        return self.versions.get(name)

    def download_bundle_sync(
        self,
        name: str,
        version: str,  # noqa: ARG002
        dest: Path,  # noqa: ARG002
    ) -> Path:
        return self.paths[name]


def write_bundles(tmp_path: Path) -> tuple[Path, Path]:
    base_dir = tmp_path / "base"
    save_base_bundle(
        base_dir,
        {"kind": "base", "ft_params": FT_PARAMS, "patchtst_params": PATCH_PARAMS},
        None,
        FTTransformer(**FT_PARAMS),
        PatchTST(**PATCH_PARAMS),
    )
    rng = np.random.default_rng(0)
    x = rng.normal(size=(64, len(FEATURE_NAMES)))
    y = np.array([0.0] * 32 + [1.0] * 32)
    scaler = StandardScaler().fit(x)
    score_rows = [dict.fromkeys(TIER_NAMES, float(yi)) for yi in y]
    tenant_dir = tmp_path / "tenant"
    save_tenant_bundle(
        tenant_dir,
        {"kind": "tenant", "flows_p99": 50.0},
        scaler,
        fit_key_stats(["k"] * 64, x),
        fit_iforest(scaler.transform(x)),
        None,
        None,
        tier6_threshold=2.0,
        stacking=fit_stacking(score_rows, y),
    )
    return base_dir, tenant_dir


def test_detection_matches_avro_schema() -> None:
    scored = ScoredWindow(
        tier_scores={"tier1_rules": 0.9},
        final_score=0.9,
        threshold=0.5,
        is_anomaly=True,
    )
    detection = build_detection(make_window(), scored, "base-only", 1_070_000)
    schema = load_schema(SCHEMAS_DIR, "detections.v1").schema
    buf = io.BytesIO()
    fastavro.schemaless_writer(buf, schema, detection)
    buf.seek(0)
    decoded = fastavro.schemaless_reader(buf, schema)
    assert decoded["final_score"] == 0.9
    assert decoded["is_anomaly"] is True
    assert decoded["tier_scores"] == {"tier1_rules": 0.9}
    assert decoded["model_version"] == "base-only"
    assert decoded["key_type"] == "HOST"


def test_runtime_base_only_scoring() -> None:
    runtime = EnsembleRuntime(Settings())
    scored, version = runtime.score_window(make_window())
    assert version == "base-only"
    assert not scored.is_anomaly
    scored, _ = runtime.score_window(port_scan_window())
    assert scored.is_anomaly
    assert scored.tier_scores["tier1_rules"] == 0.9
    # история пополняется после каждого окна
    assert len(runtime.history) == 1
    entry = runtime.history.get(("t1", 60, "10.0.0.1"))
    assert len(entry.vectors) == 2


def test_runtime_hot_swap(tmp_path: Path) -> None:
    base_dir, tenant_dir = write_bundles(tmp_path)
    runtime = EnsembleRuntime(Settings())
    runtime.registry = FakeRegistry(
        versions={"tap-base-60s": "1", "tap-tenant-t1-60s": "3"},
        paths={"tap-base-60s": base_dir, "tap-tenant-t1-60s": tenant_dir},
    )
    _, version = runtime.score_window(make_window())
    assert version == "base-only"
    runtime.refresh(force=True)
    scored, version = runtime.score_window(make_window())
    assert version == "tap-tenant-t1-60s:3"
    # все CPU-тиры посчитались; tier5 без истории, tier6 без chronos
    for name in ("tier1_rules", "tier2_zscore", "tier3_iforest", "tier4_ft"):
        assert name in scored.tier_scores
    assert "tier6_chronos" not in scored.tier_scores
    assert 0.3 <= scored.threshold <= 0.9


def test_runtime_negative_cache() -> None:
    runtime = EnsembleRuntime(Settings())
    registry = FakeRegistry(versions={})
    runtime.registry = registry
    runtime.score_window(make_window())
    runtime.refresh(force=True)
    assert "tap-tenant-t1-60s" in registry.calls
    registry.calls.clear()
    runtime.refresh(force=True)
    assert "tap-tenant-t1-60s" not in registry.calls


class FakeSerde:
    async def deserialize(self, data: dict) -> dict:
        return data


class FakeProducer:
    def __init__(self) -> None:
        self.sent: list[tuple] = []

    async def send(self, topic: str, record: dict, key: str | None = None) -> None:
        self.sent.append((topic, record, key))


class FakeSink:
    def __init__(self) -> None:
        self.rows: list[list] = []

    def add(self, row: list) -> None:
        self.rows.append(row)

    async def maybe_flush(self) -> None:
        pass


class FakeRuntime:
    def score_batch(self, windows: list[dict]) -> list[tuple[ScoredWindow, str]]:
        scored = ScoredWindow(
            tier_scores={"tier1_rules": 0.9},
            final_score=0.9,
            threshold=0.5,
            is_anomaly=True,
        )
        return [(scored, "base-only") for _ in windows]


async def test_service_handle_batch() -> None:
    service = MLInferenceService(Settings(), runtime=FakeRuntime())
    service.serde = FakeSerde()
    service.producer = FakeProducer()
    service._sink = FakeSink()  # noqa: SLF001
    records = [SimpleNamespace(value=make_window())]
    await service.handle_batch(records)
    assert len(service.producer.sent) == 1
    topic, detection, key = service.producer.sent[0]
    assert topic == topics.DETECTIONS
    assert key == "t1"
    assert detection["is_anomaly"] is True
    assert len(service._sink.rows) == 1  # noqa: SLF001
    assert len(service._sink.rows[0]) == len(CH_COLUMNS)  # noqa: SLF001
