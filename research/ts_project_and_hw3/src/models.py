"""
Модели:
    1. NaiveDetector               - rolling mean + k*sigma
    2. SarimaDetector              - SARIMA forecast -> residual
    3. CatBoostDetector            - CatBoost regression (unsupervised, normal-only)
    4. CatBoostClassifierDetector  - CatBoost classification (supervised, с метками)
    5. LSTMDetector                - LSTM forecast (uni/multivariate)
    6. CatBoostMIMODetector        - CatBoost MIMO: H отдельных моделей (direct strategy)
    7. PatchTSTDetector            - PatchTST MIMO: Transformer с патчами
    8. EnsembleDetector            - комбинация скоров
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
import warnings
import time

import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from statsmodels.tsa.statespace.sarimax import SARIMAX
from catboost import CatBoostRegressor, CatBoostClassifier

warnings.filterwarnings("ignore")

@dataclass
class DetectionResult:
    anomaly_scores: np.ndarray
    threshold: float
    anomalies: np.ndarray
    predictions: Optional[np.ndarray] = None
    model_name: str = ""
    train_time: float = 0.0
    inference_time: float = 0.0

class NaiveDetector:
    """
    Z-score относительно mean/std тренировочных данных
    """

    def __init__(self, window: int = 30, k: float = 3.0):
        self.window = window
        self.k = k
        self.train_mean = None
        self.train_std = None
        self.train_time_ = 0

    def fit(self, train_series: pd.Series):
        t0 = time.time()
        self.train_mean = train_series.mean()
        self.train_std = train_series.std()
        residuals = np.abs(train_series.values - self.train_mean) / max(self.train_std, 1e-8)
        self.threshold_ = np.quantile(residuals, 0.95)
        self.train_time_ = time.time() - t0
        return self

    def detect(self, test_series: pd.Series, **kw) -> DetectionResult:
        t0 = time.time()
        values = test_series.values.astype(float)
        scores = np.abs(values - self.train_mean) / max(self.train_std, 1e-8)
        anomalies = scores > self.threshold_
        return DetectionResult(
            anomaly_scores=scores, threshold=self.threshold_, anomalies=anomalies,
            predictions=np.full_like(values, self.train_mean),
            model_name="Naive", train_time=self.train_time_, inference_time=time.time() - t0,
        )


class SarimaDetector:
    def __init__(self, order=(2, 1, 2), seasonal_order=(1, 1, 1, 6)):
        self.order = order
        self.seasonal_order = seasonal_order
        self.model_ = None
        self.train_time_ = 0

    def fit(self, train_series: pd.Series):
        t0 = time.time()
        model = SARIMAX(train_series, order=self.order,
                        seasonal_order=self.seasonal_order,
                        enforce_stationarity=False, enforce_invertibility=False)
        self.model_ = model.fit(disp=False, maxiter=200)
        train_residuals = np.abs(self.model_.resid.dropna())
        self.threshold_ = np.quantile(train_residuals, 0.95)
        self.train_time_ = time.time() - t0
        return self

    def detect(self, test_series: pd.Series, **kw) -> DetectionResult:
        t0 = time.time()
        forecast = self.model_.forecast(steps=len(test_series))
        if len(forecast) != len(test_series):
            forecast = forecast[:len(test_series)]
        residuals = np.abs(test_series.values - forecast.values)
        scores = residuals  # raw residuals как score
        anomalies = residuals > self.threshold_
        return DetectionResult(
            anomaly_scores=scores, threshold=self.threshold_, anomalies=anomalies,
            predictions=forecast.values,
            model_name="SARIMA", train_time=self.train_time_, inference_time=time.time() - t0,
        )


class _CatBoostFeatureBuilder:
    """
    Общий builder лаговых/оконных фичей для CatBoost
    """

    def __init__(self, features, lag_features=None, rolling_windows=None):
        self.features = features
        self.lag_features = lag_features or [1, 2, 3, 5, 10]
        self.rolling_windows = rolling_windows or [5, 10, 20]
        self._max_lag = max(self.lag_features + self.rolling_windows)

    def build(self, df: pd.DataFrame) -> pd.DataFrame:
        result = pd.DataFrame(index=df.index)
        for col in self.features:
            if col not in df.columns:
                continue
            series = df[col].astype(float)
            for lag in self.lag_features:
                result[f"{col}_lag{lag}"] = series.shift(lag)
            for w in self.rolling_windows:
                result[f"{col}_rmean{w}"] = series.rolling(w).mean()
                result[f"{col}_rstd{w}"] = series.rolling(w).std()
        if "total_orig_bytes" in df.columns and "total_orig_pkts" in df.columns:
            pkts = df["total_orig_pkts"].astype(float).replace(0, np.nan)
            result["bytes_per_pkt_ratio"] = df["total_orig_bytes"].astype(float) / pkts
        if "unique_src_ips" in df.columns and "unique_dst_ips" in df.columns:
            result["ip_ratio"] = (
                df["unique_src_ips"].astype(float) /
                df["unique_dst_ips"].astype(float).replace(0, np.nan)
            )
        return result.fillna(0)


class CatBoostDetector:
    """
    CatBoost в режиме regression (unsupervised)
    Обучается на normal-only: прогнозирует target, аномалия = большой residual
    """
    def __init__(self, features, target="n_flows",
                 lag_features=None, rolling_windows=None, catboost_params=None):
        self.target = target
        self.catboost_params = catboost_params or {}
        self._fb = _CatBoostFeatureBuilder(features, lag_features, rolling_windows)
        self.model_ = None
        self.feature_names_ = []
        self.train_time_ = 0

    def fit(self, train_df: pd.DataFrame):
        t0 = time.time()
        X = self._fb.build(train_df)
        y = train_df[self.target].astype(float)
        ml = self._fb._max_lag
        X, y = X.iloc[ml:], y.iloc[ml:]
        self.feature_names_ = X.columns.tolist()
        self.model_ = CatBoostRegressor(**self.catboost_params)
        self.model_.fit(X.values, y.values, verbose=0)
        preds = self.model_.predict(X.values)
        self.threshold_ = np.quantile(np.abs(y.values - preds), 0.95)
        self.train_time_ = time.time() - t0
        return self

    def detect(self, test_df: pd.DataFrame, **kw) -> DetectionResult:
        t0 = time.time()
        X = self._fb.build(test_df)
        ml = self._fb._max_lag
        X = X.iloc[ml:]
        y_true = test_df[self.target].astype(float).values[ml:]
        y_pred = self.model_.predict(X.values)
        residuals = np.abs(y_true - y_pred)
        anomalies = residuals > self.threshold_
        pad = ml
        return DetectionResult(
            anomaly_scores=np.concatenate([np.zeros(pad), residuals]),
            threshold=self.threshold_,
            anomalies=np.concatenate([np.zeros(pad, dtype=bool), anomalies]),
            predictions=np.concatenate([np.full(pad, np.nan), y_pred]),
            model_name="CatBoost_regr", train_time=self.train_time_,
            inference_time=time.time() - t0,
        )

    def get_feature_importance(self) -> pd.Series:
        if self.model_ is None:
            return pd.Series()
        return pd.Series(
            self.model_.get_feature_importance(), index=self.feature_names_
        ).sort_values(ascending=False)


class CatBoostClassifierDetector:
    """
    CatBoost в режиме classification (supervised)
    Обучается на данных с метками is_anomaly. Скор = predict_proba(:,1)
    """
    def __init__(self, features, lag_features=None, rolling_windows=None,
                 catboost_params=None):
        self.catboost_params = catboost_params or {}
        self._fb = _CatBoostFeatureBuilder(features, lag_features, rolling_windows)
        self.model_ = None
        self.feature_names_ = []
        self.train_time_ = 0

    def fit(self, train_df: pd.DataFrame):
        """
        train_df должен содержать колонку is_anomaly (0/1).
        Может содержать и normal, и anomaly окна.
        """
        t0 = time.time()
        X = self._fb.build(train_df)
        y = train_df["is_anomaly"].astype(int)
        ml = self._fb._max_lag
        X, y = X.iloc[ml:], y.iloc[ml:]
        self.feature_names_ = X.columns.tolist()

        params = {**self.catboost_params}
        params.pop("loss_function", None)  # убираем RMSE, classifier сам поставит
        params["auto_class_weights"] = "Balanced"

        self.model_ = CatBoostClassifier(**params)
        self.model_.fit(X.values, y.values, verbose=0)
        self.train_time_ = time.time() - t0
        return self

    def detect(self, test_df: pd.DataFrame, **kw) -> DetectionResult:
        t0 = time.time()
        X = self._fb.build(test_df)
        ml = self._fb._max_lag
        X = X.iloc[ml:]
        proba = self.model_.predict_proba(X.values)[:, 1]
        anomalies = proba > 0.5
        pad = ml
        return DetectionResult(
            anomaly_scores=np.concatenate([np.zeros(pad), proba]),
            threshold=0.5,
            anomalies=np.concatenate([np.zeros(pad, dtype=bool), anomalies]),
            model_name="CatBoost_clf", train_time=self.train_time_,
            inference_time=time.time() - t0,
        )

    def get_feature_importance(self) -> pd.Series:
        if self.model_ is None:
            return pd.Series()
        return pd.Series(
            self.model_.get_feature_importance(), index=self.feature_names_
        ).sort_values(ascending=False)


class LSTMDetector:
    def __init__(self, features, target="n_flows", seq_len=30,
                 hidden_dim=64, num_layers=2, dropout=0.1,
                 epochs=50, batch_size=32, lr=1e-3, patience=7, device="auto"):
        self.features = features
        self.target = target
        self.seq_len = seq_len
        self.hidden_dim = hidden_dim
        self.num_layers = num_layers
        self.dropout = dropout
        self.epochs = epochs
        self.batch_size = batch_size
        self.lr = lr
        self.patience = patience
        if device == "auto":
            self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        else:
            self.device = torch.device(device)
        self.model_ = None
        self.scaler_ = None
        self.train_time_ = 0

    def _prepare_sequences(self, df):
        data = df[self.features].values.astype(np.float32)
        target_idx = self.features.index(self.target)
        X, y = [], []
        for i in range(len(data) - self.seq_len):
            X.append(data[i:i + self.seq_len])
            y.append(data[i + self.seq_len, target_idx])
        return np.array(X), np.array(y)

    def fit(self, train_df):
        t0 = time.time()
        self.scaler_ = StandardScaler()
        train_scaled = train_df[self.features].copy()
        train_scaled[self.features] = self.scaler_.fit_transform(train_df[self.features].values)
        X, y = self._prepare_sequences(train_scaled)

        split = int(len(X) * 0.8)
        X_tr, X_val = X[:split], X[split:]
        y_tr, y_val = y[:split], y[split:]

        train_ds = TensorDataset(torch.FloatTensor(X_tr), torch.FloatTensor(y_tr))
        val_ds = TensorDataset(torch.FloatTensor(X_val), torch.FloatTensor(y_val))
        train_loader = DataLoader(train_ds, batch_size=self.batch_size, shuffle=True)
        val_loader = DataLoader(val_ds, batch_size=self.batch_size)

        n_feat = len(self.features)
        self.model_ = _LSTMForecaster(n_feat, self.hidden_dim, self.num_layers, self.dropout).to(self.device)
        optimizer = torch.optim.Adam(self.model_.parameters(), lr=self.lr)
        criterion = nn.MSELoss()
        scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(optimizer, patience=3, factor=0.5)

        best_val, patience_cnt, best_state = float("inf"), 0, None
        for epoch in range(self.epochs):
            self.model_.train()
            for xb, yb in train_loader:
                xb, yb = xb.to(self.device), yb.to(self.device)
                loss = criterion(self.model_(xb).squeeze(), yb)
                optimizer.zero_grad(); loss.backward(); optimizer.step()

            self.model_.eval()
            val_loss = 0
            with torch.no_grad():
                for xb, yb in val_loader:
                    xb, yb = xb.to(self.device), yb.to(self.device)
                    val_loss += criterion(self.model_(xb).squeeze(), yb).item() * len(xb)
            val_loss /= max(len(X_val), 1)
            scheduler.step(val_loss)

            if val_loss < best_val:
                best_val = val_loss; patience_cnt = 0
                best_state = {k: v.clone() for k, v in self.model_.state_dict().items()}
            else:
                patience_cnt += 1
                if patience_cnt >= self.patience:
                    print(f"  Early stopping at epoch {epoch+1}"); break
            if (epoch + 1) % 10 == 0:
                print(f"  Epoch {epoch+1}/{self.epochs} | val_loss={val_loss:.6f}")

        if best_state:
            self.model_.load_state_dict(best_state)

        self.model_.eval()
        preds = []
        with torch.no_grad():
            for xb, _ in DataLoader(train_ds, batch_size=256):
                preds.append(self.model_(xb.to(self.device)).squeeze().cpu().numpy())
        train_preds = np.concatenate(preds)
        train_res = np.abs(y[:len(train_preds)] - train_preds)
        self.threshold_ = np.quantile(train_res, 0.95)
        self.train_time_ = time.time() - t0
        return self

    def detect(self, test_df, **kw):
        t0 = time.time()
        test_scaled = test_df[self.features].copy()
        test_scaled[self.features] = self.scaler_.transform(test_df[self.features].values)
        X, y_true = self._prepare_sequences(test_scaled)

        self.model_.eval()
        preds = []
        with torch.no_grad():
            for i in range(0, len(X), 256):
                batch = torch.FloatTensor(X[i:i+256]).to(self.device)
                preds.append(self.model_(batch).squeeze().cpu().numpy())
        preds = np.concatenate(preds)
        residuals = np.abs(y_true[:len(preds)] - preds)
        scores = residuals
        anomalies = residuals > self.threshold_

        pad = len(test_df) - len(scores)
        return DetectionResult(
            anomaly_scores=np.concatenate([np.zeros(pad), scores]),
            threshold=self.threshold_,
            anomalies=np.concatenate([np.zeros(pad, dtype=bool), anomalies]),
            predictions=np.concatenate([np.full(pad, np.nan), preds]),
            model_name=f"LSTM ({'multi' if len(self.features) > 1 else 'uni'}variate)",
            train_time=self.train_time_, inference_time=time.time() - t0,
        )


class _LSTMForecaster(nn.Module):
        def __init__(self, n_features, hidden_dim, num_layers, dropout):
            super().__init__()
            self.lstm = nn.LSTM(input_size=n_features, hidden_size=hidden_dim,
                                num_layers=num_layers, batch_first=True,
                                dropout=dropout if num_layers > 1 else 0)
            self.fc = nn.Sequential(
                nn.Linear(hidden_dim, hidden_dim // 2), nn.ReLU(),
                nn.Linear(hidden_dim // 2, 1),
            )
        def forward(self, x):
            out, _ = self.lstm(x)
            return self.fc(out[:, -1, :])

class CatBoostMIMODetector:
    """
    CatBoost MIMO: direct multi-step forecast.

    Стратегия Direct: обучаем H отдельных CatBoost-моделей,
    каждая прогнозирует target на горизонте h=1,...,H.

    Anomaly scoring (MIMO-агрегация):
    Каждое окно t получает до H независимых предсказаний (от разных стартовых
    позиций). Score = среднее |actual - predicted| по всем горизонтам.
    Это делает скор более устойчивым, чем one-step-ahead.

    Обучается на normal-only (unsupervised regime).
    """

    def __init__(self, features, target="n_flows", horizon=5,
                 lag_features=None, rolling_windows=None, catboost_params=None):
        self.target = target
        self.horizon = horizon
        self.catboost_params = catboost_params or {}
        self._fb = _CatBoostFeatureBuilder(features, lag_features, rolling_windows)
        self.models_ = {}       # {h: CatBoostRegressor}
        self.feature_names_ = []
        self.train_time_ = 0
        self.threshold_ = 0.0

    def fit(self, train_df: pd.DataFrame):
        """
        Обучение H моделей (direct strategy) на normal-only данных.
        """
        t0 = time.time()
        X = self._fb.build(train_df)
        target_vals = train_df[self.target].astype(float)
        ml = self._fb._max_lag
        self.feature_names_ = X.columns.tolist()

        n = len(X)
        score_sum = np.zeros(n)
        score_count = np.zeros(n)

        for h in range(1, self.horizon + 1):
            # Target сдвинут на h шагов вперёд
            y_h = target_vals.shift(-h)
            # Убираем начало (лаги) и конец (сдвиг)
            end = n - h
            if end <= ml:
                print(f"  Horizon {h}: недостаточно данных, пропускаем")
                continue
            X_valid = X.iloc[ml:end]
            y_valid = y_h.iloc[ml:end].values

            model = CatBoostRegressor(**self.catboost_params)
            model.fit(X_valid.values, y_valid, verbose=0)
            self.models_[h] = model

            preds = model.predict(X_valid.values)
            residuals = np.abs(y_valid - preds)
            # Accumulate per-window scores (each window gets residuals
            # from multiple horizons that cover it)
            for j, idx in enumerate(range(ml, end)):
                target_idx = idx + h  # the window being predicted
                if target_idx < n:
                    score_sum[target_idx] += residuals[j]
                    score_count[target_idx] += 1

        # Порог по агрегированным residuals на train
        mask = score_count > 0
        combined_res = score_sum[mask] / score_count[mask]
        self.threshold_ = float(np.quantile(combined_res, 0.95))
        self.train_time_ = time.time() - t0
        print(f"  CatBoost_MIMO: {len(self.models_)} models (H={self.horizon}), "
              f"threshold={self.threshold_:.2f}, train_time={self.train_time_:.1f}s")
        return self

    def detect(self, test_df: pd.DataFrame, **kw) -> DetectionResult:
        """
        MIMO-детекция: каждое окно получает до H предсказаний.

        Окно t предсказывается:
          - моделью h=1 из позиции t-1
          - моделью h=2 из позиции t-2
          - ...
          - моделью h=H из позиции t-H

        Score(t) = mean(|actual(t) - pred(t, h)|)  для всех валидных h.
        """
        t0 = time.time()

        X = self._fb.build(test_df)
        target_vals = test_df[self.target].astype(float).values
        ml = self._fb._max_lag
        n = len(test_df)

        score_sum = np.zeros(n)
        score_count = np.zeros(n)

        for h, model in self.models_.items():
            end = n - h
            if end <= ml:
                continue
            X_valid = X.iloc[ml:end]
            preds = model.predict(X_valid.values)

            # pred[i] предсказывает target в позиции (ml + i + h)
            target_indices = np.arange(ml + h, ml + h + len(preds))
            valid = target_indices < n
            for j in np.where(valid)[0]:
                idx = target_indices[j]
                score_sum[idx] += abs(target_vals[idx] - preds[j])
                score_count[idx] += 1

        scores = np.where(score_count > 0, score_sum / score_count, 0.0)
        anomalies = scores > self.threshold_

        return DetectionResult(
            anomaly_scores=scores,
            threshold=self.threshold_,
            anomalies=anomalies,
            model_name="CatBoost_MIMO",
            train_time=self.train_time_,
            inference_time=time.time() - t0,
        )

    def get_feature_importance(self) -> pd.Series:
        """
        Средняя важность фичей по всем H моделям.
        """
        if not self.models_:
            return pd.Series()
        importances = []
        for h, model in self.models_.items():
            importances.append(model.get_feature_importance())
        avg_imp = np.mean(importances, axis=0)
        return pd.Series(avg_imp, index=self.feature_names_).sort_values(ascending=False)


class PatchTSTDetector:
    """
    PatchTST MIMO: Transformer-based multi-horizon forecaster.

    Архитектура (Nie et al., 2023 - "A Time Series is Worth 64 Words"):
    1. Patching: входная последовательность разбивается на патчи
       (перекрывающиеся фрагменты длиной patch_len с шагом stride)
    2. Linear embedding: каждый патч -> d_model
    3. Positional encoding (learnable)
    4. Transformer encoder (self-attention между патчами)
    5. Linear head -> прогноз H будущих значений target

    MIMO scoring: аналогично CatBoostMIMO - каждое окно получает
    до H независимых предсказаний, score = средний residual.

    Обучается на normal-only (unsupervised).
    """

    def __init__(self, features, target="n_flows", seq_len=30, horizon=5,
                 patch_len=8, stride=4, d_model=64, n_heads=4, n_layers=2,
                 dropout=0.1, epochs=100, batch_size=32, lr=1e-3,
                 patience=10, device="auto"):
        self.features = features
        self.target = target
        self.seq_len = seq_len
        self.horizon = horizon
        self.patch_len = patch_len
        self.stride = stride
        self.d_model = d_model
        self.n_heads = n_heads
        self.n_layers = n_layers
        self.dropout = dropout
        self.epochs = epochs
        self.batch_size = batch_size
        self.lr = lr
        self.patience = patience

        if device == "auto":
            self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        else:
            self.device = torch.device(device)

        self.model_ = None
        self.scaler_ = None
        self.threshold_ = 0.0
        self.train_time_ = 0

    def _prepare_mimo_sequences(self, df):
        """
        Построение MIMO-последовательностей: X -> y[H].
        """
        data = df[self.features].values.astype(np.float32)
        target_idx = self.features.index(self.target)
        X, Y = [], []
        min_len = self.seq_len + self.horizon
        for i in range(len(data) - min_len):
            X.append(data[i:i + self.seq_len])
            Y.append(data[i + self.seq_len:i + self.seq_len + self.horizon, target_idx])
        return np.array(X), np.array(Y)

    def fit(self, train_df):
        t0 = time.time()
        self.scaler_ = StandardScaler()
        train_scaled = train_df[self.features].copy()
        train_scaled[self.features] = self.scaler_.fit_transform(
            train_df[self.features].values
        )
        X, Y = self._prepare_mimo_sequences(train_scaled)
        print(f"  PatchTST: {len(X)} sequences, "
              f"input=({self.seq_len}, {len(self.features)}), "
              f"output=H={self.horizon}")

        split = int(len(X) * 0.8)
        X_tr, X_val = X[:split], X[split:]
        Y_tr, Y_val = Y[:split], Y[split:]

        train_ds = TensorDataset(torch.FloatTensor(X_tr), torch.FloatTensor(Y_tr))
        val_ds = TensorDataset(torch.FloatTensor(X_val), torch.FloatTensor(Y_val))
        train_loader = DataLoader(train_ds, batch_size=self.batch_size, shuffle=True)
        val_loader = DataLoader(val_ds, batch_size=self.batch_size)

        n_feat = len(self.features)
        self.model_ = _PatchTSTModel(
            n_features=n_feat, seq_len=self.seq_len,
            patch_len=self.patch_len, stride=self.stride,
            d_model=self.d_model, n_heads=self.n_heads,
            n_layers=self.n_layers, dropout=self.dropout,
            horizon=self.horizon,
        ).to(self.device)

        optimizer = torch.optim.Adam(self.model_.parameters(), lr=self.lr)
        criterion = nn.MSELoss()
        scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
            optimizer, patience=3, factor=0.5
        )

        best_val, patience_cnt, best_state = float("inf"), 0, None
        for epoch in range(self.epochs):
            self.model_.train()
            for xb, yb in train_loader:
                xb, yb = xb.to(self.device), yb.to(self.device)
                loss = criterion(self.model_(xb), yb)
                optimizer.zero_grad()
                loss.backward()
                optimizer.step()

            self.model_.eval()
            val_loss = 0
            with torch.no_grad():
                for xb, yb in val_loader:
                    xb, yb = xb.to(self.device), yb.to(self.device)
                    val_loss += criterion(self.model_(xb), yb).item() * len(xb)
            val_loss /= max(len(X_val), 1)
            scheduler.step(val_loss)

            if val_loss < best_val:
                best_val = val_loss
                patience_cnt = 0
                best_state = {k: v.clone() for k, v in self.model_.state_dict().items()}
            else:
                patience_cnt += 1
                if patience_cnt >= self.patience:
                    print(f"  Early stopping at epoch {epoch+1}")
                    break
            if (epoch + 1) % 10 == 0:
                print(f"  Epoch {epoch+1}/{self.epochs} | val_loss={val_loss:.6f}")

        if best_state:
            self.model_.load_state_dict(best_state)

        # Порог из тренировочных residuals (MIMO: mean по горизонтам)
        self.model_.eval()
        all_preds = []
        with torch.no_grad():
            for xb, _ in DataLoader(train_ds, batch_size=256):
                all_preds.append(self.model_(xb.to(self.device)).cpu().numpy())
        train_preds = np.concatenate(all_preds)  # (N, H)
        # Mean absolute residual per sample across horizons
        train_res = np.mean(np.abs(Y[:len(train_preds)] - train_preds), axis=1)
        self.threshold_ = float(np.quantile(train_res, 0.95))
        self.train_time_ = time.time() - t0
        print(f"  PatchTST: threshold={self.threshold_:.4f}, "
              f"train_time={self.train_time_:.1f}s")
        return self

    def detect(self, test_df, **kw) -> DetectionResult:
        """
        MIMO-детекция: predict H future values, aggregate scores.

        Каждое окно получает до H предсказаний (от разных стартовых позиций).
        Score = mean residual по всем покрывающим горизонтам.
        """
        t0 = time.time()

        test_scaled = test_df[self.features].copy()
        test_scaled[self.features] = self.scaler_.transform(
            test_df[self.features].values
        )
        X, Y = self._prepare_mimo_sequences(test_scaled)

        self.model_.eval()
        all_preds = []
        with torch.no_grad():
            for i in range(0, len(X), 256):
                batch = torch.FloatTensor(X[i:i + 256]).to(self.device)
                all_preds.append(self.model_(batch).cpu().numpy())
        preds = np.concatenate(all_preds)  # (N, H)

        # MIMO-агрегация: каждое окно получает скоры от нескольких горизонтов
        n = len(test_df)
        score_sum = np.zeros(n)
        score_count = np.zeros(n)
        pad = self.seq_len  # первые seq_len окон не имеют прогнозов

        for i in range(len(preds)):
            for h in range(self.horizon):
                target_idx = pad + i + h
                if target_idx < n and h < preds.shape[1]:
                    score_sum[target_idx] += abs(Y[i][h] - preds[i][h])
                    score_count[target_idx] += 1

        scores = np.where(score_count > 0, score_sum / score_count, 0.0)
        anomalies = scores > self.threshold_

        return DetectionResult(
            anomaly_scores=scores,
            threshold=self.threshold_,
            anomalies=anomalies,
            model_name="PatchTST_MIMO",
            train_time=self.train_time_,
            inference_time=time.time() - t0,
        )


class _PatchTSTModel(nn.Module):
        """
        Simplified PatchTST (Nie et al., 2023).

        Architecture:
          Input (batch, seq_len, n_features)
          -> Patching: extract overlapping patches
          -> Linear embedding per patch (patch_len * n_features -> d_model)
          -> Learnable positional encoding
          -> Transformer encoder (self-attention between patches)
          -> Linear head -> (batch, horizon)
        """

        def __init__(self, n_features, seq_len, patch_len, stride,
                     d_model, n_heads, n_layers, dropout, horizon):
            super().__init__()
            self.patch_len = patch_len
            self.stride = stride
            self.horizon = horizon
            self.n_features = n_features

            # Number of patches
            self.n_patches = (seq_len - patch_len) // stride + 1

            # Patch embedding: flatten patch → d_model
            self.patch_embed = nn.Linear(patch_len * n_features, d_model)

            # Learnable positional encoding
            self.pos_embed = nn.Parameter(
                torch.randn(1, self.n_patches, d_model) * 0.02
            )

            # Transformer encoder
            encoder_layer = nn.TransformerEncoderLayer(
                d_model=d_model, nhead=n_heads,
                dim_feedforward=d_model * 4,
                dropout=dropout, batch_first=True,
                activation="gelu",
            )
            self.encoder = nn.TransformerEncoder(
                encoder_layer, num_layers=n_layers
            )

            # Prediction head
            self.head = nn.Sequential(
                nn.Linear(self.n_patches * d_model, d_model),
                nn.GELU(),
                nn.Dropout(dropout),
                nn.Linear(d_model, horizon),
            )

        def forward(self, x):
            # x: (batch, seq_len, n_features)
            batch_size, seq_len, n_feat = x.shape

            # Extract patches via unfold: (batch, n_patches, n_feat, patch_len)
            patches = x.unfold(1, self.patch_len, self.stride)
            # → (batch, n_patches, patch_len, n_feat)
            patches = patches.permute(0, 1, 3, 2).contiguous()
            # → (batch, n_patches, patch_len * n_feat)
            patches = patches.reshape(batch_size, self.n_patches, -1)

            # Embed + positional
            emb = self.patch_embed(patches) + self.pos_embed

            # Transformer
            enc_out = self.encoder(emb)  # (batch, n_patches, d_model)

            # Flatten -> predict
            flat = enc_out.reshape(batch_size, -1)
            return self.head(flat)  # (batch, horizon)


class EnsembleDetector:
    """
    Ансамбль детекторов с тремя методами комбинирования

    исправление: калибровка не требует аномальных примеров
    - average: простое среднее нормализованных скоров (не требует калибровки)
    - weighted: веса обратно пропорциональны разбросу скоров на нормальном трафике
    - stacking: используем синтетические аномалии (инъекция шума) для обучения мета-модели

    Нормализация скоров: percentile-based (более устойчива к выбросам).
    Каждый скор делится на 95-й перцентиль скоров на train. После этого
    score > 1.0 означает "более аномальный, чем 95% нормального трафика".
    """

    def __init__(self, detectors: Dict[str, object], method: str = "stacking"):
        self.detectors = detectors
        self.method = method
        self.weights_ = None
        self.meta_model_ = None
        self.score_normalizers_ = {}  # 95th percentile per detector
        self.train_time_ = 0

    def calibrate(
        self,
        val_df: pd.DataFrame,
        val_series: pd.Series,
        val_y_true: np.ndarray,
    ):
        """
        Калибровка ансамбля.

        Для stacking: инъектируем синтетические аномалии в часть валидационных данных,
        чтобы получить два класса для LogisticRegression.
        """
        t0 = time.time()

        # Получаем скоры от каждого детектора на валидации
        all_scores = {}
        for name, detector in self.detectors.items():
            if isinstance(detector, (NaiveDetector, SarimaDetector)):
                result = detector.detect(val_series)
            else:
                result = detector.detect(val_df)
            all_scores[name] = result.anomaly_scores

        # Выравниваем длину
        min_len = min(len(s) for s in all_scores.values())
        min_len = min(min_len, len(val_y_true))

        score_matrix = np.column_stack(
            [scores[-min_len:] for scores in all_scores.values()]
        )

        # Percentile-based нормализация
        for i, name in enumerate(all_scores.keys()):
            p95 = np.percentile(score_matrix[:, i], 95)
            self.score_normalizers_[name] = max(p95, 1e-8)
            score_matrix[:, i] = score_matrix[:, i] / self.score_normalizers_[name]

        self.detector_names_ = list(all_scores.keys())

        if self.method == "average":
            # Не требует калибровки
            self.weights_ = np.ones(len(all_scores)) / len(all_scores)
            print(f"  Average: equal weights ({1/len(all_scores):.3f} each)")

        elif self.method == "weighted":
            # Веса = 1 / std(scores) на нормальном трафике
            # Более стабильные модели получают больший вес
            stds = np.std(score_matrix, axis=0)
            inv_stds = 1.0 / np.maximum(stds, 1e-8)
            self.weights_ = inv_stds / inv_stds.sum()
            print(f"  Weighted (1/std): {dict(zip(self.detector_names_, self.weights_.round(3)))}")

        elif self.method == "stacking":
            # Инъекция синтетических аномалий для создания двух классов
            y_synthetic, X_synthetic = self._create_synthetic_labels(
                score_matrix, val_df, val_series
            )
            self.meta_model_ = LogisticRegression(
                class_weight="balanced", random_state=42, max_iter=1000
            )
            self.meta_model_.fit(X_synthetic, y_synthetic)
            coefs = dict(zip(self.detector_names_, self.meta_model_.coef_[0].round(3)))
            print(f"  Stacking coefficients: {coefs}")

        self.train_time_ = time.time() - t0
        return self

    def _create_synthetic_labels(
        self,
        score_matrix: np.ndarray,
        val_df: pd.DataFrame,
        val_series: pd.Series,
    ) -> Tuple[np.ndarray, np.ndarray]:
        """
        Создаём синтетические аномалии для обучения мета-модели.

        Подход: берём нормализованные скоры. Окна с высокими скорами
        (>90th percentile хотя бы по одной модели) помечаем как "потенциально аномальные".
        Остальные — "нормальные". Это proxy-разметка, но она даёт два класса.

        Дополнительно: инъектируем spike-аномалии (случайные мультипликативные
        выбросы) и считаем скоры для них.
        """
        n_samples = len(score_matrix)

        # Метод 1: top-percentile как "аномалии"
        max_scores = score_matrix.max(axis=1)
        threshold_90 = np.percentile(max_scores, 90)
        y_proxy = (max_scores > threshold_90).astype(int)

        # Если всё ещё один класс (маловероятно), используем top-5%
        if len(np.unique(y_proxy)) < 2:
            threshold_95 = np.percentile(max_scores, 95)
            y_proxy = (max_scores > threshold_95).astype(int)

        # Если всё равно один класс — fallback: случайно помечаем 10% как аномалии
        if len(np.unique(y_proxy)) < 2:
            n_fake = max(int(n_samples * 0.1), 2)
            fake_idx = np.random.choice(n_samples, n_fake, replace=False)
            y_proxy[fake_idx] = 1
            # Увеличиваем скоры для "аномалий" чтобы мета-модель видела разницу
            score_matrix_aug = score_matrix.copy()
            score_matrix_aug[fake_idx] *= 3.0
            return y_proxy, score_matrix_aug

        return y_proxy, score_matrix

    def detect(self, test_df: pd.DataFrame, test_series: pd.Series, **kw) -> DetectionResult:
        t0 = time.time()

        all_scores = {}
        for name, detector in self.detectors.items():
            if isinstance(detector, (NaiveDetector, SarimaDetector)):
                result = detector.detect(test_series)
            else:
                result = detector.detect(test_df)
            all_scores[name] = result.anomaly_scores

        min_len = min(len(s) for s in all_scores.values())
        score_matrix = np.column_stack(
            [scores[-min_len:] for scores in all_scores.values()]
        )

        # Нормализация теми же параметрами
        for i, name in enumerate(all_scores.keys()):
            if name in self.score_normalizers_:
                score_matrix[:, i] = score_matrix[:, i] / self.score_normalizers_[name]

        if self.method == "average":
            combined = score_matrix.mean(axis=1)
        elif self.method == "weighted":
            combined = score_matrix @ self.weights_
        elif self.method == "stacking":
            combined = self.meta_model_.predict_proba(score_matrix)[:, 1]
        else:
            combined = score_matrix.mean(axis=1)

        # Порог: score > 1.0 означает "аномальнее 95% нормального трафика"
        threshold = 1.0 if self.method != "stacking" else 0.5
        anomalies = combined > threshold

        pad = len(test_df) - min_len
        return DetectionResult(
            anomaly_scores=np.concatenate([np.zeros(pad), combined]),
            threshold=threshold,
            anomalies=np.concatenate([np.zeros(pad, dtype=bool), anomalies]),
            model_name=f"Ensemble_{self.method}",
            train_time=self.train_time_, inference_time=time.time() - t0,
        )