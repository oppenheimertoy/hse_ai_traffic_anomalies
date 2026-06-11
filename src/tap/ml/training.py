import copy

import numpy as np
import torch
from sklearn.metrics import average_precision_score, roc_auc_score
from torch import nn

from tap.logging import get_logger

log = get_logger(__name__)


def train_torch_classifier(
    model: nn.Module,
    x_train: torch.Tensor,
    y_train: torch.Tensor,
    x_val: torch.Tensor,
    y_val: torch.Tensor,
    epochs: int = 10,
    batch_size: int = 256,
    lr: float = 5e-4,
    patience: int = 3,
    seed: int = 42,
) -> dict[str, float]:
    """BCE c pos_weight + AdamW + cosine, early stop по val PR-AUC.

    Работает и для полного обучения backbone, и для LoRA fine-tune:
    оптимизируются только параметры с requires_grad.
    """
    generator = torch.Generator().manual_seed(seed)
    n_pos = float(y_train.sum())
    pos_weight = torch.tensor(max((len(y_train) - n_pos) / max(n_pos, 1.0), 1.0))
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=pos_weight)
    params = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(params, lr=lr)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)

    best_pr_auc = -1.0
    best_state: dict | None = None
    patience_left = patience
    for epoch in range(epochs):
        model.train()
        perm = torch.randperm(len(x_train), generator=generator)
        for start in range(0, len(perm), batch_size):
            idx = perm[start : start + batch_size]
            optimizer.zero_grad()
            loss = loss_fn(model(x_train[idx]), y_train[idx])
            loss.backward()
            optimizer.step()
        scheduler.step()

        pr_auc = _pr_auc(model, x_val, y_val)
        log.info("train_epoch", epoch=epoch, val_pr_auc=round(pr_auc, 4))
        if pr_auc > best_pr_auc:
            best_pr_auc = pr_auc
            best_state = copy.deepcopy(model.state_dict())
            patience_left = patience
        else:
            patience_left -= 1
            if patience_left <= 0:
                break

    if best_state is not None:
        model.load_state_dict(best_state)
    model.eval()
    with torch.no_grad():
        proba = torch.sigmoid(model(x_val)).numpy()
    metrics = {"val_pr_auc": float(best_pr_auc)}
    if len(np.unique(y_val.numpy())) > 1:
        metrics["val_roc_auc"] = float(roc_auc_score(y_val.numpy(), proba))
    return metrics


def _pr_auc(model: nn.Module, x_val: torch.Tensor, y_val: torch.Tensor) -> float:
    model.eval()
    with torch.no_grad():
        proba = torch.sigmoid(model(x_val)).numpy()
    y = y_val.numpy()
    if len(np.unique(y)) < 2:  # noqa: PLR2004
        return 0.0
    return float(average_precision_score(y, proba))


def build_sequences(
    x_scaled: np.ndarray,
    y: np.ndarray,
    keys: np.ndarray,
    order: np.ndarray,
    seq_len: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Последовательность на каждую строку: история её ключа до неё.

    Холодное начало добивается слева первой строкой — как в tier5 на инференсе.
    """
    seqs = np.empty((len(x_scaled), seq_len, x_scaled.shape[1]), dtype=np.float32)
    labels = np.empty(len(x_scaled), dtype=np.float32)
    pos = 0
    for key in np.unique(keys):
        idx = np.flatnonzero(keys == key)
        idx = idx[np.argsort(order[idx], kind="stable")]
        rows = x_scaled[idx]
        for i in range(len(idx)):
            start = max(0, i - seq_len + 1)
            chunk = rows[start : i + 1]
            if len(chunk) < seq_len:
                pad = np.repeat(chunk[:1], seq_len - len(chunk), axis=0)
                chunk = np.concatenate([pad, chunk])
            seqs[pos] = chunk
            labels[pos] = y[idx[i]]
            pos += 1
    return seqs, labels
