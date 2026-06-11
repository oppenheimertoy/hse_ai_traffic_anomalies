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
