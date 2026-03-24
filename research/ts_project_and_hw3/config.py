from pathlib import Path

DATA_ROOT = Path("/home/oppy/HSE/hse_ai_traffic_anomalies/data/iot23")

# Train список файлов (могут содержать и normal, и anomaly окна)
TRAIN_PATHS = [
    DATA_ROOT / "normal_csv/CTU-Honeypot-Capture-4-1.windows_60s.csv",
    DATA_ROOT / "normal_csv/CTU-Honeypot-Capture-5-1.windows_60s.csv",
    DATA_ROOT / "anomaly_csv/CTU-IoT-Malware-Capture-60-1.windows_60s.csv",
    DATA_ROOT / "anomaly_csv/CTU-IoT-Malware-Capture-42-1.windows_60s.csv",
]
TRAIN_LABELS = ["CTU-Honeypot-Capture-4-1", "CTU-Honeypot-Capture-5-1", "CTU-IoT-Malware-Capture-60-1", "CTU-IoT-Malware-Capture-42-1"]  # человекочитаемые имена

TEST_PATHS = [
    DATA_ROOT / "anomaly_csv/CTU-IoT-Malware-Capture-9-1.windows_60s.csv",
    DATA_ROOT / "anomaly_csv/CTU-IoT-Malware-Capture-44-1.windows_60s.csv",
    DATA_ROOT / "anomaly_csv/CTU-IoT-Malware-Capture-52-1.windows_60s.csv",
    DATA_ROOT / "anomaly_csv/CTU-IoT-Malware-Capture-3-1.windows_60s.csv",
    DATA_ROOT / "anomaly_csv/CTU-IoT-Malware-Capture-7-1.windows_60s.csv",
    DATA_ROOT / "anomaly_csv/CTU-IoT-Malware-Capture-35-1.windows_60s.csv",
    DATA_ROOT / "anomaly_csv/CTU-IoT-Malware-Capture-34-1.windows_60s.csv",
]
TEST_LABELS = [
    "CTU-IoT-Malware-Capture-9-1", 
    "CTU-IoT-Malware-Capture-44-1", 
    "CTU-IoT-Malware-Capture-52-1",
    "CTU-IoT-Malware-Capture-3-1",
    "CTU-IoT-Malware-Capture-7-1",
    "CTU-IoT-Malware-Capture-35-1"
]

WINDOW_SIZE = "60s"
TARGET_COL = "n_flows"

MULTIVARIATE_FEATURES = [
    "n_flows",
    "total_orig_pkts",
    "total_resp_pkts",
    "total_orig_bytes",
    "total_resp_bytes",
    "avg_duration",
    "unique_src_ips",
    "unique_dst_ips",
    "unique_dst_ports",
    "unique_services",
    "tcp_ratio",
    "udp_ratio",
    "failed_conn_ratio",
    "entropy_dst_ip",
    "entropy_dst_port",
    "bytes_per_packet",
    "packets_per_flow",
]

NAIVE_THRESHOLD_K = 3.0

SARIMA_ORDER = (2, 1, 2)
SARIMA_SEASONAL_ORDER = (1, 1, 1, 6)

CATBOOST_LAG_FEATURES = [1, 2, 3, 5, 10, 20]
CATBOOST_ROLLING_WINDOWS = [5, 10, 20]
CATBOOST_PARAMS = {
    "iterations": 500,
    "depth": 6,
    "learning_rate": 0.05,
    "loss_function": "RMSE",
    "verbose": 0,
    "random_seed": 42,
}

LSTM_SEQ_LEN = 30
LSTM_HIDDEN_DIM = 64
LSTM_NUM_LAYERS = 2
LSTM_DROPOUT = 0.1
LSTM_EPOCHS = 150
LSTM_BATCH_SIZE = 32
LSTM_LR = 1e-3
LSTM_PATIENCE = 7


MIMO_HORIZON = 5  # прогноз на H шагов вперёд

# PatchTST (Transformer-based MIMO)
PATCHTST_PATCH_LEN = 8  # длина одного патча
PATCHTST_STRIDE = 4  # шаг между патчами
PATCHTST_D_MODEL = 64 # размерность эмбеддинга
PATCHTST_N_HEADS = 4  # число голов внимания
PATCHTST_N_LAYERS = 2 # число слоёв Transformer encoder
PATCHTST_DROPOUT = 0.1
PATCHTST_EPOCHS = 100
PATCHTST_BATCH_SIZE = 32
PATCHTST_LR = 1e-3
PATCHTST_PATIENCE = 10

ENSEMBLE_METHODS = ["average", "weighted", "stacking"]

VALIDATION_SPLIT = 0.2
RANDOM_SEED = 42

CACHE_DIR = Path("./cache")
RESULTS_DIR = Path("./results")