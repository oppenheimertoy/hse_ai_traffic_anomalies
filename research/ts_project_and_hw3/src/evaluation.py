"""
Оценка детекторов аномалий с поокнной ground truth разметкой.

Теперь у каждого окна есть is_anomaly (из malicious_ratio conn.log),
поэтому работают полноценные метрики: F1, Precision, Recall, ROC-AUC, PR-AUC.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from typing import Dict, List, Optional
from dataclasses import dataclass

from sklearn.metrics import (
    precision_recall_fscore_support,
    roc_auc_score,
    average_precision_score,
    confusion_matrix,
    precision_recall_curve,
    roc_curve,
    f1_score,
)


@dataclass
class EvalReport:
    model_name: str
    dataset_name: str
    precision: float
    recall: float
    f1: float
    roc_auc: float
    pr_auc: float
    fpr: float             # false positive rate на нормальных окнах
    detection_rate: float  # recall на аномальных окнах
    n_anomaly: int
    n_normal: int
    n_detected: int
    n_total: int
    train_time: float
    inference_time: float


def evaluate_detector(
    y_true: np.ndarray,
    anomaly_scores: np.ndarray,
    anomalies_pred: np.ndarray,
    model_name: str = "",
    dataset_name: str = "",
    train_time: float = 0,
    inference_time: float = 0,
) -> EvalReport:
    """
    Полная оценка детектора с поокнными GT метками.
    """
    # Выравниваем длину
    min_len = min(len(y_true), len(anomaly_scores), len(anomalies_pred))
    y = y_true[-min_len:].astype(int)
    scores = anomaly_scores[-min_len:].astype(float)
    preds = anomalies_pred[-min_len:].astype(bool)

    # Бинарные метрики
    precision, recall, f1, _ = precision_recall_fscore_support(
        y, preds, average="binary", zero_division=0
    )

    # AUC метрики
    roc_auc = 0.0
    pr_auc = 0.0
    if len(np.unique(y)) > 1 and len(np.unique(scores)) > 1:
        try:
            roc_auc = roc_auc_score(y, scores)
            pr_auc = average_precision_score(y, scores)
        except ValueError:
            pass

    # FPR и Detection Rate
    normal_mask = y == 0
    anomaly_mask = y == 1
    fpr = preds[normal_mask].sum() / max(normal_mask.sum(), 1)
    detection_rate = preds[anomaly_mask].sum() / max(anomaly_mask.sum(), 1)

    return EvalReport(
        model_name=model_name,
        dataset_name=dataset_name,
        precision=precision,
        recall=recall,
        f1=f1,
        roc_auc=roc_auc,
        pr_auc=pr_auc,
        fpr=fpr,
        detection_rate=detection_rate,
        n_anomaly=int(anomaly_mask.sum()),
        n_normal=int(normal_mask.sum()),
        n_detected=int(preds.sum()),
        n_total=len(y),
        train_time=train_time,
        inference_time=inference_time,
    )


def reports_to_dataframe(reports: List[EvalReport]) -> pd.DataFrame:
    return pd.DataFrame([
        {
            "model": r.model_name,
            "dataset": r.dataset_name,
            "f1": round(r.f1, 4),
            "precision": round(r.precision, 4),
            "recall": round(r.recall, 4),
            "roc_auc": round(r.roc_auc, 4),
            "pr_auc": round(r.pr_auc, 4),
            "fpr": round(r.fpr, 4),
            "detection_rate": round(r.detection_rate, 4),
            "n_anomaly": r.n_anomaly,
            "n_normal": r.n_normal,
            "n_detected": r.n_detected,
            "n_total": r.n_total,
            "train_time_s": round(r.train_time, 2),
        }
        for r in reports
    ])


def aggregate_results(df: pd.DataFrame) -> pd.DataFrame:
    """
    Агрегация по моделям (если несколько датасетов).
    """
    agg = df.groupby("model").agg(
        f1_mean=("f1", "mean"),
        f1_std=("f1", "std"),
        precision_mean=("precision", "mean"),
        recall_mean=("recall", "mean"),
        roc_auc_mean=("roc_auc", "mean"),
        pr_auc_mean=("pr_auc", "mean"),
        fpr_mean=("fpr", "mean"),
        detection_rate_mean=("detection_rate", "mean"),
        train_time=("train_time_s", "first"),
        n_datasets=("dataset", "count"),
    ).round(4)
    return agg.sort_values("f1_mean", ascending=False)


def plot_model_comparison(results_df: pd.DataFrame, save_path=None):
    """
    Барплот F1 + разбивка FPR/DR.
    """
    agg = aggregate_results(results_df) if "f1_mean" not in results_df.columns else results_df

    fig, axes = plt.subplots(1, 3, figsize=(18, 6))
    models = agg.index.tolist()
    x = np.arange(len(models))

    # F1
    ax = axes[0]
    f1_col = "f1_mean" if "f1_mean" in agg.columns else "f1"
    std_col = "f1_std" if "f1_std" in agg.columns else None
    means = agg[f1_col].values
    stds = agg[std_col].fillna(0).values if std_col and std_col in agg.columns else np.zeros(len(means))
    colors = ["#D85A30" if m.startswith("Ensemble") else "#378ADD" for m in models]
    bars = ax.bar(x, means, yerr=stds, capsize=4, color=colors, edgecolor="black", linewidth=0.5)
    for bar, m in zip(bars, means):
        ax.text(bar.get_x() + bar.get_width()/2, bar.get_height()+0.02, f"{m:.3f}", ha="center", fontsize=9)
    ax.set_xticks(x); ax.set_xticklabels(models, rotation=30, ha="right", fontsize=9)
    ax.set_ylabel("F1"); ax.set_title("F1-Score"); ax.set_ylim(0, 1.05)

    # ROC-AUC
    ax = axes[1]
    auc_col = "roc_auc_mean" if "roc_auc_mean" in agg.columns else "roc_auc"
    aucs = agg[auc_col].values
    ax.bar(x, aucs, color=colors, edgecolor="black", linewidth=0.5)
    for i, v in enumerate(aucs):
        ax.text(i, v+0.02, f"{v:.3f}", ha="center", fontsize=9)
    ax.set_xticks(x); ax.set_xticklabels(models, rotation=30, ha="right", fontsize=9)
    ax.set_ylabel("ROC-AUC"); ax.set_title("ROC-AUC"); ax.set_ylim(0, 1.05)

    # FPR vs DR
    ax = axes[2]
    fpr_col = "fpr_mean" if "fpr_mean" in agg.columns else "fpr"
    dr_col = "detection_rate_mean" if "detection_rate_mean" in agg.columns else "detection_rate"
    w = 0.35
    ax.bar(x-w/2, agg[fpr_col], w, label="FPR", color="#378ADD", alpha=0.7)
    ax.bar(x+w/2, agg[dr_col], w, label="Det. Rate", color="#D85A30", alpha=0.7)
    ax.set_xticks(x); ax.set_xticklabels(models, rotation=30, ha="right", fontsize=9)
    ax.set_ylabel("Rate"); ax.set_title("FPR vs Detection Rate"); ax.legend(); ax.set_ylim(0, 1.05)

    plt.tight_layout()
    if save_path:
        plt.savefig(save_path, dpi=150, bbox_inches="tight")
    plt.show()


def plot_roc_curves(y_true, model_scores: Dict[str, np.ndarray], save_path=None):
    """
    ROC-кривые для всех моделей.
    """
    fig, ax = plt.subplots(figsize=(8, 8))
    for name, scores in model_scores.items():
        min_len = min(len(y_true), len(scores))
        y, s = y_true[-min_len:], scores[-min_len:]
        if len(np.unique(y)) < 2:
            continue
        fpr, tpr, _ = roc_curve(y, s)
        auc_val = roc_auc_score(y, s)
        ax.plot(fpr, tpr, label=f"{name} (AUC={auc_val:.3f})", linewidth=1.5)
    ax.plot([0,1],[0,1], "k--", alpha=0.3)
    ax.set_xlabel("FPR"); ax.set_ylabel("TPR"); ax.set_title("ROC curves")
    ax.legend(fontsize=9); ax.grid(True, alpha=0.3)
    plt.tight_layout()
    if save_path:
        plt.savefig(save_path, dpi=150, bbox_inches="tight")
    plt.show()


def plot_pr_curves(y_true, model_scores: Dict[str, np.ndarray], save_path=None):
    """
    Precision-Recall кривые.
    """
    fig, ax = plt.subplots(figsize=(8, 8))
    for name, scores in model_scores.items():
        min_len = min(len(y_true), len(scores))
        y, s = y_true[-min_len:], scores[-min_len:]
        if len(np.unique(y)) < 2:
            continue
        prec, rec, _ = precision_recall_curve(y, s)
        ap = average_precision_score(y, s)
        ax.plot(rec, prec, label=f"{name} (AP={ap:.3f})", linewidth=1.5)
    ax.set_xlabel("Recall"); ax.set_ylabel("Precision"); ax.set_title("Precision-Recall curves")
    ax.legend(fontsize=9); ax.grid(True, alpha=0.3)
    plt.tight_layout()
    if save_path:
        plt.savefig(save_path, dpi=150, bbox_inches="tight")
    plt.show()


def plot_anomaly_timeline(
    windows_df: pd.DataFrame, results: Dict, dataset_name="", save_path=None,
):
    """
    Таймлайн: трафик + GT + детекции.
    """
    n = len(results)
    fig, axes = plt.subplots(n + 1, 1, figsize=(16, 3*(n+1)), sharex=True)

    # Трафик + GT
    ax = axes[0]
    values = windows_df["n_flows"].values
    gt = windows_df["is_anomaly"].values
    ax.plot(values, color="steelblue", linewidth=0.5, label="n_flows")
    anom_idx = np.where(gt == 1)[0]
    if len(anom_idx) > 0:
        ax.fill_between(range(len(values)), 0, values,
                        where=gt==1, color="red", alpha=0.15, label="GT anomaly")
    ax.set_ylabel("n_flows"); ax.set_title(f"{dataset_name} | GT anomaly windows: {gt.sum()}/{len(gt)}")
    ax.legend(fontsize=8)

    # Детекторы
    for idx, (name, result) in enumerate(results.items(), 1):
        ax = axes[idx]
        scores = result.anomaly_scores[-len(values):]
        preds = result.anomalies[-len(values):]
        ax.plot(scores, color="gray", alpha=0.5, linewidth=0.5)
        if preds.any():
            ax.scatter(np.where(preds)[0], scores[preds], c="red", s=10, zorder=5)
        pct = 100*preds.sum()/max(len(preds),1)
        ax.set_ylabel("score")
        ax.set_title(f"{name} | {preds.sum()}/{len(preds)} ({pct:.1f}%)", fontsize=10)

    axes[-1].set_xlabel("window index")
    plt.tight_layout()
    if save_path:
        plt.savefig(save_path, dpi=150, bbox_inches="tight")
    plt.show()


def plot_confusion_matrices(y_true, model_preds: Dict[str, np.ndarray], save_path=None):
    """
    Confusion matrices для всех моделей.
    """
    n = len(model_preds)
    fig, axes = plt.subplots(1, n, figsize=(4*n, 4))
    if n == 1:
        axes = [axes]
    for ax, (name, preds) in zip(axes, model_preds.items()):
        min_len = min(len(y_true), len(preds))
        cm = confusion_matrix(y_true[-min_len:], preds[-min_len:])
        sns.heatmap(cm, annot=True, fmt="d", cmap="Blues", ax=ax,
                    xticklabels=["Normal","Anomaly"], yticklabels=["Normal","Anomaly"])
        ax.set_title(name, fontsize=10); ax.set_ylabel("True"); ax.set_xlabel("Predicted")
    plt.tight_layout()
    if save_path:
        plt.savefig(save_path, dpi=150, bbox_inches="tight")
    plt.show()