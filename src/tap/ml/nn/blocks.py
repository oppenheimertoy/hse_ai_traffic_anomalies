import math

import torch
from torch import nn


class MultiHeadSelfAttention(nn.Module):
    """Явные q/k/v/out-проекции вместо nn.MultiheadAttention:
    fused in_proj не таргетируется peft/LoRA.
    """

    def __init__(self, d_model: int, n_heads: int) -> None:
        super().__init__()
        if d_model % n_heads != 0:
            msg = "d_model must be divisible by n_heads"
            raise ValueError(msg)
        self.n_heads = n_heads
        self.d_head = d_model // n_heads
        self.q_proj = nn.Linear(d_model, d_model)
        self.k_proj = nn.Linear(d_model, d_model)
        self.v_proj = nn.Linear(d_model, d_model)
        self.out_proj = nn.Linear(d_model, d_model)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        batch, seq, d_model = x.shape

        def split(t: torch.Tensor) -> torch.Tensor:
            return t.view(batch, seq, self.n_heads, self.d_head).transpose(1, 2)

        q, k, v = split(self.q_proj(x)), split(self.k_proj(x)), split(self.v_proj(x))
        att = torch.softmax(
            q @ k.transpose(-2, -1) / math.sqrt(self.d_head),
            dim=-1,
        )
        out = (att @ v).transpose(1, 2).reshape(batch, seq, d_model)
        return self.out_proj(out)


class EncoderBlock(nn.Module):
    """Pre-norm transformer-блок с явными ff1/ff2 (LoRA-таргеты)."""

    def __init__(
        self,
        d_model: int,
        n_heads: int,
        ff_mult: int = 2,
        dropout: float = 0.1,
    ) -> None:
        super().__init__()
        self.attn = MultiHeadSelfAttention(d_model, n_heads)
        self.ff1 = nn.Linear(d_model, ff_mult * d_model)
        self.ff2 = nn.Linear(ff_mult * d_model, d_model)
        self.norm1 = nn.LayerNorm(d_model)
        self.norm2 = nn.LayerNorm(d_model)
        self.dropout = nn.Dropout(dropout)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = x + self.dropout(self.attn(self.norm1(x)))
        return x + self.dropout(
            self.ff2(torch.nn.functional.gelu(self.ff1(self.norm2(x)))),
        )
