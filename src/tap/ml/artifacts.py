import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import torch
from torch import nn

from tap.ml.nn.ft_transformer import FTTransformer
from tap.ml.nn.lora import load_lora, save_lora
from tap.ml.nn.patchtst import PatchTST
from tap.ml.tiers.stacking import StackingModel
from tap.ml.tiers.tier2_zscore import KeyStatsModel
from tap.ml.tiers.tier3_iforest import IForestDetector

MANIFEST = "manifest.json"
SCALER = "scaler.pkl"
FT_BACKBONE = "ft_backbone.pt"
PATCHTST_BACKBONE = "patchtst_backbone.pt"
TIER2_STATS = "tier2_stats.json"
TIER3_IFOREST = "tier3_iforest.pkl"
TIER4_LORA = "tier4_lora"
TIER5_LORA = "tier5_lora"
TIER6_JSON = "tier6.json"
STACKING = "stacking.pkl"


@dataclass
class BaseBundle:
    """Общие для всех тенантов артефакты одного разрешения окна."""

    manifest: dict
    scaler: Any
    ft_state: dict
    patchtst_state: dict

    def make_ft(self) -> FTTransformer:
        model = FTTransformer(**self.manifest["ft_params"])
        model.load_state_dict(self.ft_state)
        return model

    def make_patchtst(self) -> PatchTST:
        model = PatchTST(**self.manifest["patchtst_params"])
        model.load_state_dict(self.patchtst_state)
        return model


@dataclass
class TenantBundle:
    manifest: dict
    scaler: Any
    key_stats: KeyStatsModel
    iforest: IForestDetector
    ft_model: nn.Module | None
    patchtst_model: nn.Module | None
    tier6_threshold: float
    stacking: StackingModel


def save_base_bundle(
    path: Path,
    manifest: dict,
    scaler: Any,
    ft_model: nn.Module,
    patchtst_model: nn.Module,
) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / MANIFEST).write_text(json.dumps(manifest, indent=2))
    joblib.dump(scaler, path / SCALER)
    torch.save(ft_model.state_dict(), path / FT_BACKBONE)
    torch.save(patchtst_model.state_dict(), path / PATCHTST_BACKBONE)


def load_base_bundle(path: Path) -> BaseBundle:
    manifest = json.loads((path / MANIFEST).read_text())
    return BaseBundle(
        manifest=manifest,
        scaler=joblib.load(path / SCALER),
        ft_state=torch.load(path / FT_BACKBONE, weights_only=True),
        patchtst_state=torch.load(path / PATCHTST_BACKBONE, weights_only=True),
    )


def save_tenant_bundle(
    path: Path,
    manifest: dict,
    scaler: Any,
    key_stats: KeyStatsModel,
    iforest: IForestDetector,
    ft_lora: Any | None,
    patchtst_lora: Any | None,
    tier6_threshold: float,
    stacking: StackingModel,
) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / MANIFEST).write_text(json.dumps(manifest, indent=2))
    joblib.dump(scaler, path / SCALER)
    (path / TIER2_STATS).write_text(json.dumps(_key_stats_to_json(key_stats)))
    joblib.dump(iforest, path / TIER3_IFOREST)
    if ft_lora is not None:
        save_lora(ft_lora, path / TIER4_LORA)
    if patchtst_lora is not None:
        save_lora(patchtst_lora, path / TIER5_LORA)
    (path / TIER6_JSON).write_text(json.dumps({"threshold": tier6_threshold}))
    joblib.dump(stacking, path / STACKING)


def load_tenant_bundle(path: Path, base: BaseBundle) -> TenantBundle:
    manifest = json.loads((path / MANIFEST).read_text())
    tier6 = json.loads((path / TIER6_JSON).read_text())
    ft_model = None
    if (path / TIER4_LORA).is_dir():
        # LoRA инжектится в модель — каждому тенанту свой экземпляр base
        ft_model = load_lora(base.make_ft(), path / TIER4_LORA)
    patchtst_model = None
    if (path / TIER5_LORA).is_dir():
        patchtst_model = load_lora(base.make_patchtst(), path / TIER5_LORA)
    return TenantBundle(
        manifest=manifest,
        scaler=joblib.load(path / SCALER),
        key_stats=_key_stats_from_json(
            json.loads((path / TIER2_STATS).read_text()),
        ),
        iforest=joblib.load(path / TIER3_IFOREST),
        ft_model=ft_model,
        patchtst_model=patchtst_model,
        tier6_threshold=float(tier6["threshold"]),
        stacking=joblib.load(path / STACKING),
    )


def _key_stats_to_json(stats: KeyStatsModel) -> dict:
    return {
        "per_key": {
            key: {
                "mean": stats.per_key_mean[key].tolist(),
                "std": stats.per_key_std[key].tolist(),
            }
            for key in stats.per_key_mean
        },
        "global_mean": stats.global_mean.tolist(),
        "global_std": stats.global_std.tolist(),
        "z_max": stats.z_max,
    }


def _key_stats_from_json(data: dict) -> KeyStatsModel:
    return KeyStatsModel(
        per_key_mean={
            key: np.array(item["mean"]) for key, item in data["per_key"].items()
        },
        per_key_std={
            key: np.array(item["std"]) for key, item in data["per_key"].items()
        },
        global_mean=np.array(data["global_mean"]),
        global_std=np.array(data["global_std"]),
        z_max=float(data["z_max"]),
    )
