import torch
from torch import nn

from tap.ml.nn.blocks import EncoderBlock


class FTTransformer(nn.Module):
    """FT-Transformer для табличного окна: per-feature tokenizer + CLS.

    Гиперпараметры из research (~150K параметров): d=64, 3 слоя, 4 головы.
    Выход — логит бинарной классификации (аномалия/нет).
    """

    def __init__(
        self,
        n_features: int = 20,
        d_model: int = 64,
        n_layers: int = 3,
        n_heads: int = 4,
        dropout: float = 0.1,
    ) -> None:
        super().__init__()
        self.feature_weight = nn.Parameter(torch.empty(n_features, d_model))
        self.feature_bias = nn.Parameter(torch.zeros(n_features, d_model))
        nn.init.normal_(self.feature_weight, std=0.02)
        self.cls_token = nn.Parameter(torch.zeros(1, 1, d_model))
        self.blocks = nn.ModuleList(
            [EncoderBlock(d_model, n_heads, dropout=dropout) for _ in range(n_layers)],
        )
        self.norm = nn.LayerNorm(d_model)
        self.head = nn.Linear(d_model, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: (batch, n_features) -> логиты (batch,)
        tokens = x.unsqueeze(-1) * self.feature_weight + self.feature_bias
        cls = self.cls_token.expand(x.shape[0], -1, -1)
        h = torch.cat([cls, tokens], dim=1)
        for block in self.blocks:
            h = block(h)
        return self.head(self.norm(h[:, 0])).squeeze(-1)
