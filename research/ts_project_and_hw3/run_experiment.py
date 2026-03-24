"""
Запуск полного эксперимента: обучение всех детекторов, ансамблирование, оценка.

Использование:
    python run_experiment.py
"""
from __future__ import annotations

import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
import matplotlib.pyplot as plt
import seaborn as sns
import torch

matplotlib.use("Agg")
warnings.filterwarnings("ignore")
plt.rcParams["figure.figsize"] = (14, 5)
plt.rcParams["figure.dpi"] = 120
sns.set_style("whitegrid")

_project_root = str(Path(__file__).resolve().parent.parent.parent)
_hw3_root = str(Path(__file__).resolve().parent)

for p in [_hw3_root, _project_root]:
    if p not in sys.path:
        sys.path.insert(0, p)

from config import (
    TRAIN_PATHS,
    TRAIN_LABELS,
    TEST_PATHS,
    TEST_LABELS,
    VALIDATION_SPLIT,
    TARGET_COL,
    MULTIVARIATE_FEATURES,
    NAIVE_THRESHOLD_K,
    SARIMA_ORDER,
    SARIMA_SEASONAL_ORDER,
    CATBOOST_LAG_FEATURES,
    CATBOOST_ROLLING_WINDOWS,
    CATBOOST_PARAMS,
    LSTM_SEQ_LEN,
    LSTM_HIDDEN_DIM,
    LSTM_NUM_LAYERS,
    LSTM_DROPOUT,
    LSTM_EPOCHS,
    LSTM_BATCH_SIZE,
    LSTM_LR,
    LSTM_PATIENCE,
    MIMO_HORIZON,
    PATCHTST_PATCH_LEN,
    PATCHTST_STRIDE,
    PATCHTST_D_MODEL,
    PATCHTST_N_HEADS,
    PATCHTST_N_LAYERS,
    PATCHTST_DROPOUT,
    PATCHTST_EPOCHS,
    PATCHTST_BATCH_SIZE,
    PATCHTST_LR,
    PATCHTST_PATIENCE,
    ENSEMBLE_METHODS,
    RESULTS_DIR,
)
from src.models import (
    NaiveDetector,
    SarimaDetector,
    CatBoostDetector,
    CatBoostClassifierDetector,
    LSTMDetector,
    CatBoostMIMODetector,
    PatchTSTDetector,
    EnsembleDetector,
)
from src.data_loader import (
    prepare_datasets,
    get_feature_columns,
)
from src.evaluation import (
    evaluate_detector,
    reports_to_dataframe,
    aggregate_results,
    plot_model_comparison,
    plot_roc_curves,
    plot_pr_curves,
    plot_anomaly_timeline,
    plot_confusion_matrices,
)


def load_data() -> dict:
    """
    Загрузка и подготовка данных
    """
    datasets = prepare_datasets(
        train_paths=TRAIN_PATHS,
        test_paths=TEST_PATHS,
        train_labels=TRAIN_LABELS,
        test_labels=TEST_LABELS,
        val_ratio=VALIDATION_SPLIT,
    )
    return datasets


def select_train_series(train_scenarios: dict, train_normal: pd.DataFrame) -> pd.Series:
    """
    Выбор univariate ряда для Naive/SARIMA
    """
    normal_scenarios = {
        name: scen_df
        for name, scen_df in train_scenarios.items()
        if (scen_df["is_anomaly"] == 0).all()
    }

    if not normal_scenarios:
        print("⚠ Нет чисто нормальных сценариев, используем train_normal_only")
        return train_normal.set_index("timestamp")[TARGET_COL].astype(float)

    best_name = max(normal_scenarios, key=lambda k: len(normal_scenarios[k]))
    best_df = normal_scenarios[best_name]
    series = best_df.set_index("timestamp")[TARGET_COL].astype(float)
    print(f"Основной нормальный сценарий для SARIMA: {best_name} ({len(series)} окон)")
    return series


def train_detectors(
    train_series: pd.Series,
    train_normal: pd.DataFrame,
    train_df: pd.DataFrame,
    available_features: list[str],
) -> dict:
    """
    Обучение всех детекторов
    """
    detectors = {}

    # naive
    print("\nNaive baseline...")
    naive = NaiveDetector(k=NAIVE_THRESHOLD_K)
    naive.fit(train_series)
    detectors["Naive"] = naive
    print(f"  threshold={naive.threshold_:.2f}, time={naive.train_time_:.4f}s")

    # sarima
    print("\nSARIMA...")
    sarima = SarimaDetector(order=SARIMA_ORDER, seasonal_order=SARIMA_SEASONAL_ORDER)
    sarima.fit(train_series)
    detectors["SARIMA"] = sarima
    print(f"  AIC={sarima.model_.aic:.1f}, threshold={sarima.threshold_:.2f}, time={sarima.train_time_:.1f}s")

    # catboost regressor
    print("\nCatBoost regressor...")
    catboost = CatBoostDetector(
        features=available_features,
        target=TARGET_COL,
        lag_features=CATBOOST_LAG_FEATURES,
        rolling_windows=CATBOOST_ROLLING_WINDOWS,
        catboost_params=CATBOOST_PARAMS,
    )
    catboost.fit(train_normal)
    detectors["CatBoost_regr"] = catboost
    print(f"  features={len(catboost.feature_names_)}, threshold={catboost.threshold_:.2f}, "
          f"time={catboost.train_time_:.1f}s")

    # catboost classifier
    print("\nCatBoost classifier...")
    catboost_clf = CatBoostClassifierDetector(
        features=available_features,
        lag_features=CATBOOST_LAG_FEATURES,
        rolling_windows=CATBOOST_ROLLING_WINDOWS,
        catboost_params=CATBOOST_PARAMS,
    )
    catboost_clf.fit(train_df)
    detectors["CatBoost_clf"] = catboost_clf
    print(f"  features={len(catboost_clf.feature_names_)}, time={catboost_clf.train_time_:.1f}s")

    # lstm
    print(f"\nLSTM (PyTorch {torch.__version__}, CUDA={torch.cuda.is_available()})...")
    lstm = LSTMDetector(
        features=available_features,
        target=TARGET_COL,
        seq_len=LSTM_SEQ_LEN,
        hidden_dim=LSTM_HIDDEN_DIM,
        num_layers=LSTM_NUM_LAYERS,
        dropout=LSTM_DROPOUT,
        epochs=LSTM_EPOCHS,
        batch_size=LSTM_BATCH_SIZE,
        lr=LSTM_LR,
        patience=LSTM_PATIENCE,
    )
    lstm.fit(train_normal)
    detectors["LSTM"] = lstm
    print(f"  device={lstm.device}, threshold={lstm.threshold_:.4f}, time={lstm.train_time_:.1f}s")

    # catboost MIMO
    print("\nCatBoost MIMO...")
    catboost_mimo = CatBoostMIMODetector(
        features=available_features,
        target=TARGET_COL,
        horizon=MIMO_HORIZON,
        lag_features=CATBOOST_LAG_FEATURES,
        rolling_windows=CATBOOST_ROLLING_WINDOWS,
        catboost_params=CATBOOST_PARAMS,
    )
    catboost_mimo.fit(train_normal)
    detectors["CatBoost_MIMO"] = catboost_mimo
    print(f"  time={catboost_mimo.train_time_:.1f}s")

    # PatchTST
    print("\nPatchTST MIMO...")
    patchtst = PatchTSTDetector(
        features=available_features,
        target=TARGET_COL,
        seq_len=LSTM_SEQ_LEN,
        horizon=MIMO_HORIZON,
        patch_len=PATCHTST_PATCH_LEN,
        stride=PATCHTST_STRIDE,
        d_model=PATCHTST_D_MODEL,
        n_heads=PATCHTST_N_HEADS,
        n_layers=PATCHTST_N_LAYERS,
        dropout=PATCHTST_DROPOUT,
        epochs=PATCHTST_EPOCHS,
        batch_size=PATCHTST_BATCH_SIZE,
        lr=PATCHTST_LR,
        patience=PATCHTST_PATIENCE,
    )
    patchtst.fit(train_normal)
    detectors["PatchTST_MIMO"] = patchtst
    print(f"  time={patchtst.train_time_:.1f}s")

    return detectors


def calibrate_ensembles(
    detectors: dict,
    val_df: pd.DataFrame,
    val_normal: pd.DataFrame,
    train_series: pd.Series,
    train_df: pd.DataFrame,
) -> dict:
    """
    Калибровка ансамблей на валидационных данных
    """
    val_series_cal = (
        val_normal.set_index("timestamp")[TARGET_COL].astype(float)
        if len(val_normal) > 0
        else train_series[-50:]
    )
    val_df_cal = val_df if len(val_df) > 0 else train_df.tail(50)
    val_y_cal = (
        val_df_cal["is_anomaly"].values
        if "is_anomaly" in val_df_cal.columns
        else np.zeros(len(val_df_cal))
    )

    ensembles = {}
    for method in ENSEMBLE_METHODS:
        print(f"\nEnsemble method: {method}")
        ens = EnsembleDetector(detectors, method=method)
        ens.calibrate(val_df_cal, val_series_cal, val_y_cal)
        ensembles[f"Ensemble_{method}"] = ens

    return ensembles


def evaluate_on_test(
    detectors: dict,
    ensembles: dict,
    test_per_scenario: dict,
) -> tuple[list, dict, np.ndarray, dict, dict]:
    """
    Оценка на тестовых данных
    """
    all_reports = []
    all_results = {}
    all_scores_by_model = {}
    all_preds_by_model = {}
    all_y_true = []

    for scen_name, test_df in test_per_scenario.items():
        n_norm = (test_df["is_anomaly"] == 0).sum()
        n_anom = (test_df["is_anomaly"] == 1).sum()
        print(f"\ntest: {scen_name} ({len(test_df)} windows, normal={n_norm}, anomaly={n_anom})")

        test_series = test_df.set_index("timestamp")[TARGET_COL].astype(float)
        y_true = test_df["is_anomaly"].values
        file_results = {}

        for det_name, detector in detectors.items():
            if isinstance(detector, (NaiveDetector, SarimaDetector)):
                result = detector.detect(test_series)
            else:
                result = detector.detect(test_df)

            report = evaluate_detector(
                y_true=y_true,
                anomaly_scores=result.anomaly_scores,
                anomalies_pred=result.anomalies,
                model_name=det_name,
                dataset_name=scen_name,
                train_time=getattr(detector, "train_time_", 0),
                inference_time=result.inference_time,
            )
            all_reports.append(report)
            file_results[det_name] = result

            print(f"  {det_name:20s}: F1={report.f1:.4f}  "
                  f"P={report.precision:.4f}  R={report.recall:.4f}  "
                  f"AUC={report.roc_auc:.4f}  detected={report.n_detected}/{report.n_total}")

        for ens_name, ensemble in ensembles.items():
            result = ensemble.detect(test_df, test_series)

            report = evaluate_detector(
                y_true=y_true,
                anomaly_scores=result.anomaly_scores,
                anomalies_pred=result.anomalies,
                model_name=ens_name,
                dataset_name=scen_name,
                inference_time=result.inference_time,
            )
            all_reports.append(report)
            file_results[ens_name] = result

            print(f"  {ens_name:20s}: F1={report.f1:.4f}  "
                  f"P={report.precision:.4f}  R={report.recall:.4f}  "
                  f"AUC={report.roc_auc:.4f}  detected={report.n_detected}/{report.n_total}")

        all_results[scen_name] = file_results

        min_len = len(y_true)
        all_y_true.append(y_true)
        for name, res in file_results.items():
            scores = res.anomaly_scores[-min_len:]
            preds = res.anomalies[-min_len:]
            all_scores_by_model.setdefault(name, []).append(scores)
            all_preds_by_model.setdefault(name, []).append(preds)

    y_true_all = np.concatenate(all_y_true)
    scores_all = {name: np.concatenate(s) for name, s in all_scores_by_model.items()}
    preds_all = {name: np.concatenate(p) for name, p in all_preds_by_model.items()}

    return all_reports, all_results, y_true_all, scores_all, preds_all


def save_results(all_reports: list, results_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Сохранение и вывод результатов
    """
    results_dir.mkdir(exist_ok=True, parents=True)

    results_df = reports_to_dataframe(all_reports)
    summary_df = aggregate_results(results_df)

    results_df.to_csv(results_dir / "results_per_scenario.csv", index=False)
    summary_df.to_csv(results_dir / "results_aggregated.csv")

    print("\nСводные метрики по моделям:")
    print(summary_df.to_string())

    print("\nRanking по F1-Score:")
    for i, (model, row) in enumerate(summary_df.iterrows(), 1):
        f1_bar = "*" * int(row["f1_mean"] * 40)
        print(f"  {i}. {model:25s}: F1={row['f1_mean']:.4f}  {f1_bar}")

    return results_df, summary_df


def save_plots(
    results_df: pd.DataFrame,
    y_true_all: np.ndarray,
    scores_all: dict,
    preds_all: dict,
    all_results: dict,
    test_per_scenario: dict,
    results_dir: Path,
) -> None:
    """
    Сохранение всех графиков
    """
    plot_model_comparison(results_df, save_path=str(results_dir / "model_comparison.png"))
    plot_roc_curves(y_true_all, scores_all, save_path=str(results_dir / "roc_curves.png"))
    plot_pr_curves(y_true_all, scores_all, save_path=str(results_dir / "pr_curves.png"))
    plot_confusion_matrices(y_true_all, preds_all, save_path=str(results_dir / "confusion_matrices.png"))

    for scen_name, file_results in all_results.items():
        test_df_scen = test_per_scenario[scen_name]
        plot_anomaly_timeline(
            test_df_scen, file_results, dataset_name=scen_name,
            save_path=str(results_dir / f"timeline_{scen_name[:40]}.png"),
        )

    print(f"Графики сохранены в {results_dir}/")


def print_hypothesis_analysis(summary_df: pd.DataFrame) -> None:
    """
    Анализ гипотезы: ансамбли vs одиночные модели
    """
    single_mask = ~summary_df.index.str.startswith("Ensemble")
    single_models = summary_df.loc[single_mask].sort_values("f1_mean", ascending=False)
    ensemble_models = summary_df.loc[~single_mask].sort_values("f1_mean", ascending=False)

    best_single = single_models.iloc[0]

    print(f"\nЛучшая одиночная модель: {best_single.name}")
    print(f"  F1 = {best_single['f1_mean']:.4f} (±{best_single['f1_std']:.4f})")
    print(f"  ROC-AUC = {best_single['roc_auc_mean']:.4f}")

    print("\nВсе ансамбли:")
    for idx, row in ensemble_models.iterrows():
        f1_diff = row["f1_mean"] - best_single["f1_mean"]
        auc_diff = row["roc_auc_mean"] - best_single["roc_auc_mean"]
        better_f1 = "[+] лучше" if f1_diff > 0 else "[-] хуже"
        better_auc = "[+] лучше" if auc_diff > 0 else "[-] хуже"

        print(f"\n  {idx}")
        print(f"  F1 = {row['f1_mean']:.4f} (Δ={f1_diff:+.4f} {better_f1})")
        print(f"  ROC-AUC = {row['roc_auc_mean']:.4f} (Δ={auc_diff:+.4f} {better_auc})")
        print(f"  PR-AUC = {row['pr_auc_mean']:.4f}")
        print(f"  FPR = {row['fpr_mean']:.4f},  Recall = {row['recall_mean']:.4f}")


def main() -> None:
    total_start = time.time()

    # загрузка данных
    print("Загрузка данных...")
    datasets = load_data()
    train_df = datasets["train_full"]
    train_normal = datasets["train_normal_only"]
    val_df = datasets["val_full"]
    val_normal = datasets["val_normal_only"]
    test_per_scenario = datasets["test_per_scenario"]
    train_scenarios = datasets["train_scenarios"]

    available_features = get_feature_columns(train_df, MULTIVARIATE_FEATURES)
    print(f"Доступно {len(available_features)}/{len(MULTIVARIATE_FEATURES)} фичей")

    train_series = select_train_series(train_scenarios, train_normal)

    # обучение
    print("\nОбучение детекторов...")
    detectors = train_detectors(train_series, train_normal, train_df, available_features)

    # ансамбли
    print("\nКалибровка ансамблей...")
    ensembles = calibrate_ensembles(detectors, val_df, val_normal, train_series, train_df)

    # оценка
    print("\nОценка на тестовых данных...")
    all_reports, all_results, y_true_all, scores_all, preds_all = evaluate_on_test(
        detectors, ensembles, test_per_scenario,
    )

    # результаты
    results_df, summary_df = save_results(all_reports, RESULTS_DIR)

    # графики
    save_plots(results_df, y_true_all, scores_all, preds_all, all_results, test_per_scenario, RESULTS_DIR)

    # анализ гипотезы
    print_hypothesis_analysis(summary_df)

    total_time = time.time() - total_start
    print(f"\nОбщее время: {total_time:.1f}s")


if __name__ == "__main__":
    main()
