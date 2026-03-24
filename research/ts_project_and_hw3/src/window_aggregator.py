"""
Агрегация conn.log CSV -> оконные признаки с ground truth.

Обрабатывает CSV, где последние 3 поля (tunnel_parents, label, detailed-label)
склеены в одну колонку через пробелы. Разбираем при загрузке.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from pathlib import Path
from typing import Optional


NUMERIC_COLS = [
    "duration", "orig_bytes", "resp_bytes", "missed_bytes",
    "orig_pkts", "orig_ip_bytes", "resp_pkts", "resp_ip_bytes",
]


def _split_last_column(df: pd.DataFrame) -> pd.DataFrame:
    """
    Находит склеенную колонку и разбивает на tunnel_parents, label, detailed_label.

    Формат последней колонки в CSV:
      "(empty)   Malicious   PartOfAHorizontalPortScan"
      "-   benign   -"
      "(empty)   Benign   -"
    """
    # Ищем колонку, содержащую "label" в названии через пробел
    merged_col = None
    for col in df.columns:
        if "label" in col.lower() and ("tunnel" in col.lower() or "   " in col):
            merged_col = col
            break

    # Может быть просто последняя колонка, если имя содержит пробелы
    if merged_col is None:
        last_col = df.columns[-1]
        # Проверяем: если в первых значениях есть пробелы + Benign/Malicious
        sample = df[last_col].dropna().head(20).astype(str)
        has_labels = sample.str.contains("(?i)benign|malicious", regex=True).any()
        if has_labels and sample.str.contains(r"\s{2,}", regex=True).any():
            merged_col = last_col

    if merged_col is None:
        # Проверяем может label уже отдельная колонка
        if "label" in df.columns:
            df["label"] = df["label"].fillna("").astype(str).str.strip().str.lower()
            if "detailed_label" not in df.columns:
                df["detailed_label"] = ""
            if "tunnel_parents" not in df.columns:
                df["tunnel_parents"] = ""
            return df
        print("Не удалось найти колонку с label")
        df["label"] = ""
        df["detailed_label"] = ""
        df["tunnel_parents"] = ""
        return df

    print(f"Splitting merged column: '{merged_col[:50]}...'")

    def parse_merged(val):
        """Разбираем '(empty)   Malicious   PartOfAHorizontalPortScan'"""
        if pd.isna(val):
            return "", "", ""
        val = str(val).strip()
        # Split по 2+ пробелам (в Zeek поля разделены несколькими пробелами)
        parts = [p.strip() for p in val.split() if p.strip()]

        if len(parts) >= 3:
            # tunnel_parents = первая часть, label = вторая, detailed = остальное
            tunnel = parts[0]
            label = parts[1]
            detailed = " ".join(parts[2:])  # detailed-label может содержать пробелы
        elif len(parts) == 2:
            tunnel = parts[0]
            label = parts[1]
            detailed = ""
        elif len(parts) == 1:
            tunnel = ""
            label = parts[0]
            detailed = ""
        else:
            tunnel = ""
            label = ""
            detailed = ""

        # Нормализуем
        if tunnel in ("-", "(empty)"):
            tunnel = ""
        if detailed in ("-", "(empty)"):
            detailed = ""

        return tunnel, label.lower().strip(), detailed

    parsed = df[merged_col].apply(parse_merged)
    df["tunnel_parents"] = parsed.apply(lambda x: x[0])
    df["label"] = parsed.apply(lambda x: x[1])
    df["detailed_label"] = parsed.apply(lambda x: x[2])

    # Убираем исходную склеенную колонку
    df = df.drop(columns=[merged_col])

    return df


def load_connlog_csv(
    path: str | Path,
    chunksize: int = 200_000,
) -> pd.DataFrame:
    """
    Загрузка conn.log CSV с корректным парсингом склеенных label-полей.
    """
    path = Path(path)
    print(f"Loading {path.name}...")

    chunks = []
    for chunk in pd.read_csv(path, chunksize=chunksize, low_memory=False):
        chunks.append(chunk)

    df = pd.concat(chunks, ignore_index=True)
    print(f"Raw rows: {len(df):,}, columns: {list(df.columns)[-3:]}")

    # Разбираем склеенные label-поля
    df = _split_last_column(df)

    # ts → datetime
    df["ts"] = pd.to_datetime(df["ts"], unit="s", errors="coerce")

    # Нормализуем имена колонок
    df.columns = [c.strip().replace(".", "_").replace("-", "_") for c in df.columns]

    # Числовые колонки
    for col in NUMERIC_COLS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

    for col in ["id_orig_p", "id_resp_p"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int)

    # is_malicious из label
    df["is_malicious"] = df["label"].str.contains("malicious", case=False, na=False).astype(int)

    df = df.dropna(subset=["ts"]).sort_values("ts").reset_index(drop=True)

    print(f"Parsed: {len(df):,} flows")
    print(f"Benign: {(df['is_malicious']==0).sum():,}  "
          f"Malicious: {(df['is_malicious']==1).sum():,}")

    if "detailed_label" in df.columns:
        attacks = df[df["is_malicious"] == 1]["detailed_label"].value_counts()
        if len(attacks) > 0:
            print(f"Attack types: {dict(attacks.head(5))}")

    return df


def aggregate_to_windows(
    df: pd.DataFrame,
    window: str = "60s",
    min_flows: int = 1,
) -> pd.DataFrame:
    """
    Агрегация flows временные окна с GT.
    """
    df = df.set_index("ts")

    # Основные агрегаты
    agg = df.resample(window).agg(
        n_flows=("is_malicious", "count"),  # count any column
        total_orig_pkts=("orig_pkts", "sum"),
        total_resp_pkts=("resp_pkts", "sum"),
        total_orig_bytes=("orig_ip_bytes", "sum"),
        total_resp_bytes=("resp_ip_bytes", "sum"),
        avg_duration=("duration", "mean"),
        max_duration=("duration", "max"),
        avg_orig_bytes=("orig_ip_bytes", "mean"),
        avg_resp_bytes=("resp_ip_bytes", "mean"),
        unique_src_ips=("id_orig_h", "nunique"),
        unique_dst_ips=("id_resp_h", "nunique"),
        unique_dst_ports=("id_resp_p", "nunique"),
        n_malicious=("is_malicious", "sum"),
    )

    # Протоколы
    if "proto" in df.columns:
        proto_counts = df.groupby([pd.Grouper(freq=window), "proto"]).size().unstack(fill_value=0)
        for proto in ["tcp", "udp", "icmp"]:
            agg[f"{proto}_count"] = proto_counts[proto] if proto in proto_counts.columns else 0
        agg["tcp_ratio"] = agg["tcp_count"] / agg["n_flows"].replace(0, 1)
        agg["udp_ratio"] = agg["udp_count"] / agg["n_flows"].replace(0, 1)
    else:
        agg["tcp_ratio"] = 0
        agg["udp_ratio"] = 0

    # Сервисы
    if "service" in df.columns:
        agg["unique_services"] = df.groupby(pd.Grouper(freq=window))["service"].nunique()
    else:
        agg["unique_services"] = 0

    # Состояния соединений
    if "conn_state" in df.columns:
        state_counts = df.groupby([pd.Grouper(freq=window), "conn_state"]).size().unstack(fill_value=0)
        for state in ["S0", "REJ", "SF", "RSTO", "RSTR"]:
            agg[f"state_{state}_count"] = state_counts[state] if state in state_counts.columns else 0
        failed = sum(agg.get(f"state_{s}_count", 0) for s in ["S0", "REJ", "RSTO", "RSTR"])
        agg["failed_conn_count"] = failed
        agg["failed_conn_ratio"] = agg["failed_conn_count"] / agg["n_flows"].replace(0, 1)
    else:
        agg["failed_conn_ratio"] = 0

    # Энтропия
    def _entropy(group, col):
        counts = group[col].value_counts()
        if len(counts) <= 1:
            return 0.0
        probs = counts / counts.sum()
        return float(-(probs * np.log2(probs.clip(1e-10))).sum())

    agg["entropy_dst_ip"] = df.groupby(pd.Grouper(freq=window)).apply(
        lambda g: _entropy(g, "id_resp_h"), include_groups=False
    )
    agg["entropy_dst_port"] = df.groupby(pd.Grouper(freq=window)).apply(
        lambda g: _entropy(g, "id_resp_p"), include_groups=False
    )

    # GT
    agg["n_benign"] = agg["n_flows"] - agg["n_malicious"]
    agg["malicious_ratio"] = agg["n_malicious"] / agg["n_flows"].replace(0, 1)
    agg["is_anomaly"] = (agg["malicious_ratio"] > 0.5).astype(int)

    # Типы атак
    if "detailed_label" in df.columns:
        agg["attack_types"] = df[df["is_malicious"] == 1].groupby(
            pd.Grouper(freq=window)
        )["detailed_label"].apply(
            lambda x: ",".join(x.dropna().unique()) if len(x.dropna()) > 0 else ""
        )
    else:
        agg["attack_types"] = ""

    # Производные
    agg["bytes_per_packet"] = agg["total_orig_bytes"] / agg["total_orig_pkts"].replace(0, 1)
    agg["packets_per_flow"] = agg["total_orig_pkts"] / agg["n_flows"].replace(0, 1)

    # Чистка
    agg = agg[agg["n_flows"] >= min_flows].copy()
    agg = agg.reset_index().rename(columns={"ts": "timestamp"})
    agg = agg.fillna(0)

    return agg


def process_scenario(
    csv_path: str | Path,
    window: str = "60s",
    chunksize: int = 200_000,
    save_path: Optional[str | Path] = None,
) -> pd.DataFrame:
    """
    Полный pipeline: CSV -> оконные фичи с GT.
    """
    csv_path = Path(csv_path)
    df = load_connlog_csv(csv_path, chunksize=chunksize)
    print(f"  Period: {df['ts'].min()} → {df['ts'].max()}")

    print(f"Aggregating to {window} windows...")
    windows = aggregate_to_windows(df, window=window)
    print(f"  Windows: {len(windows)}")
    print(f"  Normal: {(windows['is_anomaly']==0).sum()}")
    print(f"  Anomaly: {(windows['is_anomaly']==1).sum()}")

    if save_path:
        save_path = Path(save_path)
        windows.to_csv(save_path, index=False)
        print(f"  Saved: {save_path}")

    return windows


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("python window_aggregator.py <csv_path> [window_size]")
        sys.exit(1)

    csv_path = sys.argv[1]
    window = sys.argv[2] if len(sys.argv) > 2 else "60s"
    out_path = Path(csv_path).with_suffix(f".windows_{window}.csv")
    windows = process_scenario(csv_path, window=window, save_path=out_path)
    print(f"\nFeatures ({len(windows.columns)}):")
    print(windows.columns.tolist())
    print(f"\nSample:")
    print(windows.head(3).T)