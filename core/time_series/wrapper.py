import enum
import tempfile
from pathlib import Path
from typing import Any, Dict

import numpy as np
import pandas as pd
import requests

from core.time_series.pcap_converter import PCAPConverter
from core.time_series.ts_models import TimeSeriesAnomalyDetector


class AnomaliesDetectorModels(enum.Enum):
    IsolationForest = "isolation_forest"
    Arima = "arima"
    Sarima = "sarima"
    Prophet = "prophet"


class AnomaliesDetector:
    """
    Wrapper on anomalies detector models to be externally used
    """

    def __init__(self, window_size: int = 10):
        self._ts_detector = TimeSeriesAnomalyDetector()
        self._pcap_converter = PCAPConverter(window_size=window_size)

    def detect(
        self,
        pcap: bytes | str,
        *,
        models: list[AnomaliesDetectorModels] = [
            AnomaliesDetectorModels.IsolationForest,
        ],
        target_col: str = "packet_count",
        train_ratio: float = 0.7,
        feature_cols: list[str] | None = None,
    ) -> Dict[str, Any]:
        """
        Detect anomalies in PCAP file (single file analysis with train/test split)

        :param pcap: accepts file bytes or url string
        :type pcap: bytes | str
        """
        pcap_bytes = (
            requests.get(pcap, timeout=10).content if isinstance(pcap, str) else pcap
        )

        with tempfile.NamedTemporaryFile(suffix=".pcap") as tmp:
            tmp.write(pcap_bytes)
            tmp.flush()
            df = self._pcap_converter.convert(tmp.name)

        if df.empty:
            return self._serialize_result({"data": df, "result": None})

        if len(df) < 2:
            return self._serialize_result({"data": df, "result": None})

        split_idx = int(len(df) * train_ratio)
        split_idx = min(max(1, split_idx), len(df) - 1)
        train_df = df.iloc[:split_idx]
        test_df = df.iloc[split_idx:]
        result = {}
        
        for model in models:
            if model.value == "isolation_forest":
                result[model.value] = self._ts_detector.detect_with_isolation_forest_ts(
                    train_df,
                    test_df,
                    feature_cols=feature_cols,
                )
            elif model.value == "arima":
                train_series, test_series = self._split_series(
                    df,
                    target_col,
                    split_idx,
                )
                result[model.value] = self._ts_detector.detect_with_arima(
                    train_series,
                    test_series,
                )
            elif model.value == "sarima":
                train_series, test_series = self._split_series(
                    df,
                    target_col,
                    split_idx,
                )
                result[model.value] = self._ts_detector.detect_with_sarima(
                    train_series,
                    test_series,
                )
            elif model.value == "prophet":
                train_series, test_series = self._split_series(
                    df,
                    target_col,
                    split_idx,
                )
                result[model.value] = self._ts_detector.detect_with_prophet(
                    train_series,
                    test_series,
                )
            else:
                raise ValueError(f"unknown model: {model}")
                
        return self._serialize_result(result)

    def quick_detect(
        self,
        pcap_path: str | Path,
        *,
        models: list[str] = ["isolation_forest"],
        target_col: str = "packet_count",
        feature_cols: list[str] | None = None,
    ) -> Dict[str, Any]:
        """
        Quick anomaly detection using default pre-trained approach
        (uses train/test split from single file)
        
        :param pcap_path: path to PCAP file
        :param models: list of model names to use
        :param target_col: target column for time series models
        :param feature_cols: feature columns for isolation forest
        """
        df = self._pcap_converter.convert(str(pcap_path))

        if df.empty or len(df) < 2:
            return self._serialize_result({
                "status": "insufficient_data",
                "data": df,
                "results": None,
            })

        # split 70/30 for quick analysis
        split_idx = int(len(df) * 0.7)
        split_idx = min(max(1, split_idx), len(df) - 1)
        train_df = df.iloc[:split_idx]
        test_df = df.iloc[split_idx:]

        results = {}
        for model_name in models:
            try:
                if model_name == "isolation_forest":
                    results[model_name] = self._ts_detector.detect_with_isolation_forest_ts(
                        train_df,
                        test_df,
                        feature_cols=feature_cols,
                    )
                elif model_name == "arima":
                    train_series, test_series = self._split_series(df, target_col, split_idx)
                    results[model_name] = self._ts_detector.detect_with_arima(
                        train_series,
                        test_series,
                    )
                elif model_name == "sarima":
                    train_series, test_series = self._split_series(df, target_col, split_idx)
                    results[model_name] = self._ts_detector.detect_with_sarima(
                        train_series,
                        test_series,
                    )
                elif model_name == "prophet":
                    train_series, test_series = self._split_series(df, target_col, split_idx)
                    results[model_name] = self._ts_detector.detect_with_prophet(
                        train_series,
                        test_series,
                    )
            except Exception as e:
                results[model_name] = {"error": str(e)}

        return self._serialize_result({
            "status": "completed",
            "data": df,
            "results": results,
        })

    def train_models(
        self,
        train_pcap_paths: list[str | Path],
        *,
        models: list[str] = ["isolation_forest"],
        target_col: str = "packet_count",
        contamination: float = 0.05,
        output_dir: str | Path | None = None,
    ) -> Dict[str, Any]:
        """
        Train models on multiple PCAP files (for custom projects)
        
        :param train_pcap_paths: list of training PCAP file paths
        :param models: list of model names to train
        :param target_col: target column for time series
        :param contamination: contamination parameter for isolation forest
        :param output_dir: directory to save trained models
        :return: dict with trained model paths and metrics
        """
        # Load and concatenate all training files
        train_dfs = []
        for pcap_path in train_pcap_paths:
            df = self._pcap_converter.convert(str(pcap_path), label="normal")
            if not df.empty:
                train_dfs.append(df)

        if not train_dfs:
            raise ValueError("No valid training data found")

        train_df = pd.concat(train_dfs, ignore_index=True)

        trained_models = {}
        metrics = {}

        for model_name in models:
            try:
                if model_name == "isolation_forest":
                    from sklearn.ensemble import IsolationForest
                    import joblib

                    feature_cols = [
                        c for c in train_df.columns 
                        if c not in {"timestamp", "label", "source"}
                    ]
                    X_train = train_df[feature_cols].values

                    model = IsolationForest(
                        contamination=contamination,
                        random_state=42,
                        n_jobs=-1,
                    )
                    model.fit(X_train)

                    if output_dir:
                        output_path = Path(output_dir) / f"{model_name}.joblib"
                        output_path.parent.mkdir(parents=True, exist_ok=True)
                        joblib.dump(model, output_path)
                        trained_models[model_name] = str(output_path)

                    scores = model.score_samples(X_train)
                    metrics[model_name] = {
                        "train_samples": len(X_train),
                        "contamination": contamination,
                        "score_mean": float(np.mean(scores)),
                        "score_std": float(np.std(scores)),
                    }

                elif model_name in ["arima", "sarima"]:
                    import pickle

                    train_series = train_df.set_index("timestamp")[target_col].astype(float)

                    if model_name == "arima":
                        from statsmodels.tsa.arima.model import ARIMA
                        model = ARIMA(train_series, order=(2, 1, 2)).fit()
                    else:  # sarima
                        from statsmodels.tsa.statespace.sarimax import SARIMAX
                        model = SARIMAX(
                            train_series,
                            order=(1, 1, 1),
                            seasonal_order=(1, 0, 1, 6),
                            enforce_stationarity=False,
                            enforce_invertibility=False,
                        ).fit(disp=False)

                    if output_dir:
                        output_path = Path(output_dir) / f"{model_name}.pkl"
                        output_path.parent.mkdir(parents=True, exist_ok=True)
                        with open(output_path, "wb") as f:
                            pickle.dump(model, f)
                        trained_models[model_name] = str(output_path)

                    metrics[model_name] = {
                        "aic": float(model.aic),
                        "bic": float(model.bic),
                        "train_samples": len(train_series),
                    }

            except Exception as e:
                metrics[model_name] = {"error": str(e)}

        return {
            "trained_models": trained_models,
            "metrics": metrics,
            "train_data_path": str(Path(output_dir) / "train_data.pkl") if output_dir else None,
        }

    def predict_with_trained_models(
        self,
        test_pcap_path: str | Path,
        models_dir: str | Path,
        model_names: list[str],
        target_col: str = "packet_count",
    ) -> Dict[str, Any]:
        """
        Predict anomalies using pre-trained models
        
        :param test_pcap_path: path to test PCAP file
        :param models_dir: directory containing trained models
        :param model_names: list of model names to use
        :param target_col: target column for time series
        """
        test_df = self._pcap_converter.convert(str(test_pcap_path))

        if test_df.empty:
            return {"error": "Empty test data"}

        test_series = test_df.set_index("timestamp")[target_col].astype(float)
        feature_cols = [
            c for c in test_df.columns 
            if c not in {"timestamp", "label", "source"}
        ]

        results = {}

        for model_name in model_names:
            try:
                if model_name == "isolation_forest":
                    import joblib

                    model_path = Path(models_dir) / f"{model_name}.joblib"
                    model = joblib.load(model_path)

                    X_test = test_df[feature_cols].values
                    predictions = model.predict(X_test)
                    scores = model.score_samples(X_test)

                    anomalies = predictions == -1

                    results[model_name] = {
                        "anomalies": anomalies.tolist(),
                        "scores": scores.tolist(),
                        "anomaly_count": int(anomalies.sum()),
                        "anomaly_ratio": float(anomalies.sum() / len(anomalies)),
                        "timestamps": test_df["timestamp"].tolist(),
                    }

                elif model_name in ["arima", "sarima"]:
                    import pickle

                    model_path = Path(models_dir) / f"{model_name}.pkl"
                    with open(model_path, "rb") as f:
                        model = pickle.load(f)

                    # forecast
                    forecast = model.forecast(steps=len(test_series))
                    forecast.index = test_series.index

                    # calculate threshold from training residuals
                    train_pred = model.fittedvalues
                    train_series = model.data.orig_endog
                    train_resid = (train_series - train_pred).dropna()
                    threshold = float(np.quantile(np.abs(train_resid), 0.995))

                    # detect anomalies
                    resid = (test_series - forecast).values
                    anomalies = np.abs(resid) > threshold

                    results[model_name] = {
                        "anomalies": anomalies.tolist(),
                        "scores": np.abs(resid).tolist(),
                        "anomaly_count": int(anomalies.sum()),
                        "anomaly_ratio": float(anomalies.sum() / len(anomalies)),
                        "timestamps": test_df["timestamp"].tolist(),
                        "threshold": threshold,
                    }

            except Exception as e:
                results[model_name] = {"error": str(e)}

        return self._serialize_result(results)

    @staticmethod
    def _split_series(
        df: pd.DataFrame,
        target_col: str,
        split_idx: int,
    ) -> tuple[pd.Series, pd.Series]:
        if target_col not in df.columns:
            raise ValueError(f"missing target column: {target_col}")

        series = df[target_col]
        series.index = df["timestamp"]
        return series.iloc[:split_idx], series.iloc[split_idx:]

    @staticmethod
    def _serialize_result(payload: Any) -> dict[str, Any]:
        def to_jsonable(value: Any) -> Any:
            if isinstance(value, pd.DataFrame):
                return value.to_dict(orient="records")
            if isinstance(value, pd.Series):
                return [
                    {"timestamp": str(idx), "value": to_jsonable(val)}
                    for idx, val in value.items()
                ]
            if isinstance(value, np.ndarray):
                return [to_jsonable(v) for v in value.tolist()]
            if isinstance(value, np.generic):
                return value.item()
            if isinstance(value, pd.Timestamp):
                return value.isoformat()
            if isinstance(value, dict):
                return {
                    str(k): to_jsonable(v)
                    for k, v in value.items()
                    if k != "model"
                }
            if isinstance(value, (list, tuple)):
                return [to_jsonable(v) for v in value]
            return value

        return to_jsonable(payload)
