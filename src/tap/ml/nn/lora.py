from pathlib import Path

from peft import LoraConfig, PeftModel, get_peft_model
from torch import nn

# имена совпадают с явными проекциями в EncoderBlock
LORA_TARGET_MODULES = ["q_proj", "k_proj", "v_proj", "out_proj", "ff1", "ff2"]


def apply_lora(model: nn.Module, r: int = 8, alpha: int = 16) -> PeftModel:
    config = LoraConfig(
        r=r,
        lora_alpha=alpha,
        target_modules=LORA_TARGET_MODULES,
        # голова дообучается целиком — у base-модели она универсальная
        modules_to_save=["head"],
    )
    return get_peft_model(model, config)


def save_lora(model: PeftModel, path: Path) -> None:
    model.save_pretrained(str(path))


def load_lora(base_model: nn.Module, path: Path) -> PeftModel:
    return PeftModel.from_pretrained(base_model, str(path))
