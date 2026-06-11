import numpy as np
import torch
from torch import nn

from tap.ml.tiers.base import WindowContext


class FTDetector:
    name = "tier4_ft"

    def __init__(self, model: nn.Module) -> None:
        self.model = model.eval()

    def score(self, ctx: WindowContext) -> float | None:
        x = torch.as_tensor(ctx.x_scaled, dtype=torch.float32).unsqueeze(0)
        with torch.no_grad():
            logit = self.model(x)
        return float(torch.sigmoid(logit.reshape(-1))[0])


class PatchTSTDetector:
    name = "tier5_patchtst"

    def __init__(self, model: nn.Module, seq_len: int, min_context: int = 8) -> None:
        self.model = model.eval()
        self.seq_len = seq_len
        # меньше одного патча истории — скорить нечего
        self.min_context = min_context

    def score(self, ctx: WindowContext) -> float | None:
        seq = [*ctx.history, ctx.x_scaled]
        if len(seq) < self.min_context:
            return None
        if len(seq) < self.seq_len:
            # холодный ключ: добиваем слева первым доступным окном
            seq = [seq[0]] * (self.seq_len - len(seq)) + seq
        else:
            seq = seq[-self.seq_len :]
        x = torch.as_tensor(
            np.stack(seq),
            dtype=torch.float32,
        ).unsqueeze(0)
        with torch.no_grad():
            logit = self.model(x)
        return float(torch.sigmoid(logit.reshape(-1))[0])
