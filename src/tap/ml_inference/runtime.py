import tempfile
import time
from pathlib import Path

from tap.common.models.windows import WINDOW_LABELS
from tap.logging import get_logger
from tap.ml.artifacts import (
    BaseBundle,
    TenantBundle,
    load_base_bundle,
    load_tenant_bundle,
)
from tap.ml.ensemble import Ensemble, ScoredWindow
from tap.ml.features import window_vector
from tap.ml.history import KeyHistory
from tap.ml.registry import ModelRegistry, base_model_name, tenant_model_name
from tap.ml.tiers.tier1_rules import SignatureRules
from tap.ml.tiers.tier2_zscore import ZScoreDetector
from tap.ml.tiers.tier4_ft import FTDetector
from tap.ml.tiers.tier5_patchtst import PatchTSTDetector
from tap.ml.tiers.tier6_chronos import ChronosDetector, load_chronos
from tap.settings import Settings

log = get_logger(__name__)


class EnsembleRuntime:
    """Скоринговое ядро инференса: ансамбли per (tenant, label) + hot-swap.

    Все методы синхронные — сервис гоняет их через asyncio.to_thread.
    Без tenant-бандла окно скорится base-only ансамблем (только tier1).
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.registry = ModelRegistry(settings)
        self.history = KeyHistory(
            seq_len=settings.ml_seq_len,
            flows_len=settings.ml_history_len,
            max_keys=settings.ml_max_keys,
        )
        self.chronos = None
        self._base: dict[str, BaseBundle] = {}
        self._base_versions: dict[str, str] = {}
        self._ensembles: dict[tuple[str, str], Ensemble] = {}
        self._versions: dict[tuple[str, str], str] = {}
        # (tenant, label) без модели в registry -> monotonic-время до ретрая
        self._negative: dict[tuple[str, str], float] = {}
        self._seen: set[tuple[str, str]] = set()
        self._last_poll = float("-inf")
        self._base_only = Ensemble(
            [SignatureRules()],
            threshold=settings.ml_default_threshold,
        )

    def load_initial(self) -> None:
        try:
            self.chronos = load_chronos(
                self.settings.ml_chronos_model,
                self.settings.ml_hf_cache_dir,
            )
        except Exception:
            log.exception("chronos_load_failed")
        self.refresh(force=True)

    def score_batch(self, windows: list[dict]) -> list[tuple[ScoredWindow, str]]:
        return [self.score_window(w) for w in windows]

    def score_window(self, window: dict) -> tuple[ScoredWindow, str]:
        label = WINDOW_LABELS[window["window_size_s"]]
        pair = (window["tenant_id"], label)
        self._seen.add(pair)
        ensemble = self._ensembles.get(pair, self._base_only)
        key = (window["tenant_id"], window["window_size_s"], window["source_key"])
        entry = self.history.get(key)
        scored = ensemble.score_window(
            window,
            history=list(entry.vectors),
            flows_history=list(entry.flows),
        )
        # история пополняется после скоринга — окно не видит само себя;
        # при hot-swap масштаб старых векторов от прежнего scaler'а
        self.history.append(
            key,
            ensemble.scale(window_vector(window)),
            float(window.get("n_flows") or 0.0),
        )
        return scored, ensemble.model_version

    def refresh(self, force: bool = False) -> None:
        now = time.monotonic()
        due = force or now - self._last_poll >= self.settings.mlflow_registry_poll_s
        if due:
            self._last_poll = now
            for label in WINDOW_LABELS.values():
                try:
                    self._refresh_base(label)
                except Exception:
                    log.exception("base_refresh_failed", label=label)
            pairs = sorted(self._seen)
        else:
            # новые пары не ждут planового опроса
            pairs = sorted(self._unresolved_pairs(now))
        for pair in pairs:
            try:
                self._refresh_tenant(pair, now)
            except Exception:
                log.exception(
                    "tenant_refresh_failed",
                    tenant=pair[0],
                    label=pair[1],
                )

    def _unresolved_pairs(self, now: float) -> set[tuple[str, str]]:
        return {
            pair
            for pair in self._seen
            if pair not in self._ensembles and now >= self._negative.get(pair, 0.0)
        }

    def _refresh_base(self, label: str) -> None:
        name = base_model_name(label)
        version = self.registry.current_version_sync(name)
        if version is None or version == self._base_versions.get(label):
            return
        dest = Path(tempfile.mkdtemp(prefix=f"tap-base-{label}-"))
        local = self.registry.download_bundle_sync(name, version, dest)
        self._base[label] = load_base_bundle(local)
        self._base_versions[label] = version
        # tenant-ансамбли собраны поверх прежнего base — пересоберутся ниже
        for pair in [p for p in self._ensembles if p[1] == label]:
            del self._ensembles[pair]
            self._versions.pop(pair, None)
        log.info("base_bundle_loaded", label=label, version=version)

    def _refresh_tenant(self, pair: tuple[str, str], now: float) -> None:
        tenant_id, label = pair
        if pair not in self._ensembles and now < self._negative.get(pair, 0.0):
            return
        name = tenant_model_name(tenant_id, label)
        version = self.registry.current_version_sync(name)
        if version is None:
            self._negative[pair] = now + self.settings.ml_unknown_tenant_ttl_s
            return
        self._negative.pop(pair, None)
        if version == self._versions.get(pair):
            return
        base = self._base.get(label)
        if base is None:
            log.warning("tenant_skipped_no_base", tenant=tenant_id, label=label)
            return
        dest = Path(tempfile.mkdtemp(prefix=f"tap-tenant-{tenant_id}-{label}-"))
        local = self.registry.download_bundle_sync(name, version, dest)
        bundle = load_tenant_bundle(local, base)
        self._ensembles[pair] = self._build_ensemble(pair, version, bundle, base)
        self._versions[pair] = version
        log.info(
            "tenant_ensemble_loaded",
            tenant=tenant_id,
            label=label,
            version=version,
        )

    def _build_ensemble(
        self,
        pair: tuple[str, str],
        version: str,
        bundle: TenantBundle,
        base: BaseBundle,
    ) -> Ensemble:
        tenant_id, label = pair
        s = self.settings
        ft = bundle.ft_model if bundle.ft_model is not None else base.make_ft()
        patchtst = (
            bundle.patchtst_model
            if bundle.patchtst_model is not None
            else base.make_patchtst()
        )
        detectors = [
            SignatureRules(flows_p99=bundle.manifest.get("flows_p99")),
            ZScoreDetector(bundle.key_stats),
            bundle.iforest,
            FTDetector(ft),
            PatchTSTDetector(
                patchtst,
                seq_len=base.manifest["patchtst_params"]["seq_len"],
            ),
        ]
        if self.chronos is not None:
            detectors.append(
                ChronosDetector(
                    self.chronos,
                    bundle.tier6_threshold,
                    context_len=s.ml_chronos_context,
                    num_samples=s.ml_chronos_num_samples,
                    window_sizes=s.ml_tier6_window_sizes,
                ),
            )
        return Ensemble(
            detectors,
            scaler=bundle.scaler,
            stacking=bundle.stacking,
            threshold=bundle.stacking.threshold,
            model_version=f"{tenant_model_name(tenant_id, label)}:{version}",
        )
