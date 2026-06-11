import torch
from torch import nn

from tap.ml.nn.blocks import EncoderBlock


class PatchTST(nn.Module):
    """Упрощённый PatchTST: патчи по времени, все фичи внутри патча.

    Вход — последовательность scaled-векторов окон одного ключа.
    Выход — логит бинарной классификации последнего окна.
    """

    def __init__(
        self,
        n_features: int = 20,
        seq_len: int = 24,
        patch_len: int = 8,
        stride: int = 4,
        d_model: int = 64,
        n_layers: int = 3,
        n_heads: int = 4,
        dropout: float = 0.1,
    ) -> None:
        super().__init__()
        if seq_len < patch_len:
            msg = "seq_len must be >= patch_len"
            raise ValueError(msg)
        self.seq_len = seq_len
        self.patch_len = patch_len
        self.stride = stride
        n_patches = (seq_len - patch_len) // stride + 1
        self.proj = nn.Linear(patch_len * n_features, d_model)
        self.pos_embed = nn.Parameter(torch.zeros(1, n_patches, d_model))
        self.cls_token = nn.Parameter(torch.zeros(1, 1, d_model))
        self.blocks = nn.ModuleList(
            [EncoderBlock(d_model, n_heads, dropout=dropout) for _ in range(n_layers)],
        )
        self.norm = nn.LayerNorm(d_model)
        self.head = nn.Linear(d_model, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: (batch, seq_len, n_features) -> логиты (batch,)
        patches = x.unfold(1, self.patch_len, self.stride)  # (B, P, F, patch)
        h = self.proj(patches.flatten(2)) + self.pos_embed
        cls = self.cls_token.expand(x.shape[0], -1, -1)
        h = torch.cat([cls, h], dim=1)
        for block in self.blocks:
            h = block(h)
        return self.head(self.norm(h[:, 0])).squeeze(-1)
