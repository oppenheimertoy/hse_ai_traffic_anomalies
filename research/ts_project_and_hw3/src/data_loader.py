"""
Загрузка и подготовка данных из нескольких сценариев.

важно: каждый сценарий - это отдельный временной ряд (capture с конкретного
устройства за определённый период). Сортировка по timestamp между сценариями
недопустима - она перемешает окна из разных рядов, разрушая автокорреляционную
структуру, лаговые фичи и последовательности для LSTM.

Подходы к обучению на нескольких рядах:
  1. sequential:  ряды кладутся друг за другом, на границах лаги обнуляются
  2. per_scenario: каждый ряд обрабатывается отдельно, результаты агрегируются
  3. batch:        каждый ряд = отдельная последовательность в batch (для DL)

Поддерживает:
- Два режима обучения:
      unsupervised: модель видит только normal окна (Naive, SARIMA, LSTM)
      supervised:   модель видит оба класса с метками (CatBoost с classification)
- Автоматический train/val/test split (per-scenario, не random)
- Стратификация по is_anomaly при split
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from pathlib import Path
from typing import List, Tuple, Optional, Dict
from sklearn.model_selection import train_test_split


# Маркер границы между сценариями
SCENARIO_BOUNDARY = "__SCENARIO_BOUNDARY__"


def load_windows_csv(path: str | Path) -> pd.DataFrame:
    """
    Загрузка одного windows CSV, добавляет колонку scenario.
    сортирует файл по timestamp (один ряд).
    """
    path = Path(path)
    df = pd.read_csv(path, parse_dates=["timestamp"])
    df["scenario"] = path.stem  # имя файла как идентификатор
    df = df.sort_values("timestamp").reset_index(drop=True)
    return df


def load_multiple(
    paths: List[str | Path],
    labels: Optional[List[str]] = None,
) -> pd.DataFrame:
    """
    Загрузка и объединение нескольких windows CSV.

    важно: каждый сценарий сортируется по timestamp внутри себя,
    но между сценариями порядок определяется порядком в paths,
    а не глобальной сортировкой по timestamp (чтобы не перемешать ряды).

    Args:
        paths: список путей к windows CSV
        labels: опционально - человекочитаемые имена для каждого файла

    Returns:
        Единый DataFrame со всеми окнами + колонка scenario.
        Ряды идут последовательно (scenario_1, scenario_2, ...),
        каждый отсортирован по timestamp внутри себя.
    """
    dfs = []
    for i, path in enumerate(paths):
        path = Path(path)
        if not path.exists():
            print(f"Файл не найден: {path}")
            continue

        df = load_windows_csv(path)
        if labels and i < len(labels):
            df["scenario"] = labels[i]

        n_normal = (df["is_anomaly"] == 0).sum()
        n_anomaly = (df["is_anomaly"] == 1).sum()
        print(f"  {path.name}: {len(df)} windows "
              f"(normal={n_normal}, anomaly={n_anomaly}), "
              f"period: {df['timestamp'].min()} -- {df['timestamp'].max()}")
        dfs.append(df)

    if not dfs:
        raise ValueError("Ни один файл не загружен")
    combined = pd.concat(dfs, ignore_index=True)

    print(f"\n  ИТОГО: {len(combined)} windows, "
          f"normal={(combined['is_anomaly']==0).sum()}, "
          f"anomaly={(combined['is_anomaly']==1).sum()}, "
          f"scenarios={combined['scenario'].nunique()}")

    return combined


def get_scenario_groups(df: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    """
    Разбивает общий DataFrame обратно на отдельные сценарии.
    Для моделей, которые обрабатывают ряды отдельно друг от друга
    """
    groups = {}
    for scenario in df["scenario"].unique():
        scen_df = df[df["scenario"] == scenario].reset_index(drop=True)
        groups[scenario] = scen_df
    return groups


def get_scenario_boundaries(df: pd.DataFrame) -> List[int]:
    """
    Возвращает индексы, где начинается новый сценарий.
    Используется для обнуления лагов/rolling на границах.

    Returns:
        Список индексов начала каждого нового сценария (кроме первого).
        Например: [0, 150, 300] -> сценарии занимают строки [0:150), [150:300), [300:...).
    """
    boundaries = [0]
    scenarios = df["scenario"].values
    for i in range(1, len(scenarios)):
        if scenarios[i] != scenarios[i - 1]:
            boundaries.append(i)
    return boundaries


def build_lag_features_safe(
    df: pd.DataFrame,
    columns: List[str],
    lag_features: List[int],
    rolling_windows: List[int],
) -> pd.DataFrame:
    """
    Построение лаговых и rolling-фичей с учётом границ сценариев.

    На границах между сценариями лаги и rolling-средние обнуляются (NaN -> 0),
    чтобы модель не использовала значения из другого ряда.

    Args:
        df: DataFrame с колонкой 'scenario'
        columns: колонки для генерации фичей
        lag_features: список лагов [1, 2, 3, 5, 10]
        rolling_windows: список окон [5, 10, 20]

    Returns:
        DataFrame с лаговыми и rolling-фичами, NaN на границах заполнены 0.
    """
    result = pd.DataFrame(index=df.index)
    scenarios = df["scenario"].values

    for col in columns:
        if col not in df.columns:
            continue
        series = df[col].astype(float)

        for lag in lag_features:
            shifted = series.shift(lag)
            # Обнуляем значения, где лаг пересекает границу сценария
            for i in range(len(df)):
                if i < lag or scenarios[i] != scenarios[i - lag]:
                    shifted.iloc[i] = np.nan
            result[f"{col}_lag{lag}"] = shifted

        for w in rolling_windows:
            rmean = series.rolling(w, min_periods=1).mean()
            rstd = series.rolling(w, min_periods=1).std()
            # Обнуляем rolling на границах
            boundaries = get_scenario_boundaries(df)
            for b in boundaries:
                end = min(b + w, len(df))
                for j in range(b, end):
                    if j > 0 and scenarios[j] != scenarios[b]:
                        break
                    if j >= b + 1:  # первый элемент в сценарии - OK (mean самого себя)
                        # rolling корректен только если все w элементов из одного сценария
                        pass
                # Проще: пересчитать rolling per-scenario
            # Делаем groupby-rolling чтобы гарантировать корректность
            rmean = df.groupby("scenario")[col].transform(
                lambda x: x.astype(float).rolling(w, min_periods=1).mean()
            )
            rstd = df.groupby("scenario")[col].transform(
                lambda x: x.astype(float).rolling(w, min_periods=1).std()
            )
            result[f"{col}_rmean{w}"] = rmean
            result[f"{col}_rstd{w}"] = rstd

    return result.fillna(0)


def prepare_sequences_multi_scenario(
    df: pd.DataFrame,
    features: List[str],
    target_col: str,
    seq_len: int,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Построение LSTM-последовательностей с учётом границ сценариев.

    Последовательности НИКОГДА не пересекают границу сценария.

    Args:
        df: DataFrame с колонкой 'scenario'
        features: список колонок-фичей
        target_col: целевая переменная
        seq_len: длина последовательности

    Returns:
        X: (N, seq_len, n_features)
        y: (N,) - следующее значение target
    """
    target_idx = features.index(target_col)
    x_all, y_all = [], []

    for scenario, group in df.groupby("scenario", sort=False):
        data = group[features].values.astype(np.float32)
        if len(data) <= seq_len:
            print(f"  Сценарий '{scenario}' слишком короткий "
                  f"({len(data)} <= seq_len={seq_len}), пропускаем")
            continue
        for i in range(len(data) - seq_len):
            x_all.append(data[i:i + seq_len])
            y_all.append(data[i + seq_len, target_idx])

    if not x_all:
        msg = f"Не удалось построить ни одной последовательности (seq_len={seq_len})"
        raise ValueError(msg)

    return np.array(x_all), np.array(y_all)


def prepare_sequences_mimo(
    df: pd.DataFrame,
    features: List[str],
    target_col: str,
    seq_len: int,
    horizon: int,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Построение MIMO-последовательностей: предсказываем H будущих значений target.

    Каждая последовательность НЕ пересекает границу сценария.

    MIMO (Multiple Input Multiple Output):
    - Input:  X[t-L+1 : t]  - окно из L шагов, все фичи
    - Output: [y_{t+1}, y_{t+2}, ..., y_{t+H}] - следующие H значений target

    Преимущество MIMO: каждое окно t получает до H независимых прогнозов
    (от разных стартовых позиций), что делает anomaly score более устойчивым.

    Args:
        df: DataFrame с колонкой 'scenario'
        features: список колонок-фичей
        target_col: целевая переменная
        seq_len: длина входной последовательности (L)
        horizon: горизонт прогноза (H)

    Returns:
        X: (N, seq_len, n_features)
        y: (N, horizon) - следующие H значений target
    """
    target_idx = features.index(target_col)
    x_all, y_all = [], []

    for scenario, group in df.groupby("scenario", sort=False):
        data = group[features].values.astype(np.float32)
        min_len = seq_len + horizon
        if len(data) <= min_len:
            print(f"  Сценарий '{scenario}' слишком короткий "
                  f"({len(data)} <= seq_len+horizon={min_len}), пропускаем")
            continue
        for i in range(len(data) - min_len):
            x_all.append(data[i:i + seq_len])
            y_all.append(data[i + seq_len:i + seq_len + horizon, target_idx])

    if not x_all:
        msg = (f"Не удалось построить ни одной MIMO-последовательности "
               f"(seq_len={seq_len}, horizon={horizon})")
        raise ValueError(msg)

    return np.array(x_all), np.array(y_all)


def prepare_datasets(
    train_paths: List[str | Path],
    test_paths: List[str | Path],
    train_labels: Optional[List[str]] = None,
    test_labels: Optional[List[str]] = None,
    val_ratio: float = 0.2,
    random_seed: int = 42,
) -> Dict[str, pd.DataFrame]:
    """
    Полная подготовка данных.

    Для train/val split используем два подхода в зависимости от данных:
    - Если один сценарий: temporal split (последние val_ratio% → val)
    - Если несколько: отделяем целые сценарии или делаем temporal split
      ВНУТРИ каждого сценария (чтобы не нарушить временную структуру)

    Args:
        train_paths: CSV для обучения (могут содержать и normal, и anomaly)
        test_paths:  CSV для тестирования
        val_ratio:   доля от train на валидацию
        random_seed: для воспроизводимости

    Returns:
        dict с ключами:
        - "train_full":        все train окна (normal + anomaly) с метками
        - "train_normal_only": только normal окна из train (для unsupervised)
        - "val_full":          валидация (оба класса)
        - "val_normal_only":   валидация (только normal, для калибровки threshold)
        - "test":              все test окна с метками
        - "test_per_scenario": dict {scenario_name: df} для per-file анализа
        - "train_scenarios":   dict {scenario_name: df} - отдельные train-ряды
        - "val_scenarios":     dict {scenario_name: df} - отдельные val-ряды
    """
    print("TRAIN DATA:")
    train_all = load_multiple(train_paths, train_labels)

    print("\nTEST DATA:")
    test_all = load_multiple(test_paths, test_labels)

    # Делаем split ВНУТРИ каждого сценария, чтобы:
    # 1. Не нарушить временную структуру (val = конец ряда)
    # 2. Не создавать утечку данных из будущего
    train_parts = []
    val_parts = []

    for scenario, group in train_all.groupby("scenario", sort=False):
        group = group.sort_values("timestamp").reset_index(drop=True)
        n = len(group)

        if val_ratio > 0 and n > 5:
            split_point = int(n * (1 - val_ratio))
            train_parts.append(group.iloc[:split_point])
            val_parts.append(group.iloc[split_point:])
        else:
            train_parts.append(group)

    train_df = pd.concat(train_parts, ignore_index=True) if train_parts else pd.DataFrame()
    val_df = pd.concat(val_parts, ignore_index=True) if val_parts else pd.DataFrame()

    # Фильтрация normal-only
    train_normal = train_df[train_df["is_anomaly"] == 0].reset_index(drop=True)
    val_normal = val_df[val_df["is_anomaly"] == 0].reset_index(drop=True) if len(val_df) > 0 else pd.DataFrame()

    # Отдельные сценарии для per-scenario обучения
    train_scenarios = get_scenario_groups(train_df)
    val_scenarios = get_scenario_groups(val_df) if len(val_df) > 0 else {}

    # Test per scenario
    test_per_scenario = get_scenario_groups(test_all)

    # Статистика
    print("\nSPLIT SUMMARY:")
    print(f"  Train full:        {len(train_df)} "
          f"(normal={(train_df['is_anomaly']==0).sum()}, "
          f"anomaly={(train_df['is_anomaly']==1).sum()})")
    print(f"  Train normal-only: {len(train_normal)}")
    print(f"  Train scenarios:   {list(train_scenarios.keys())}")
    print(f"  Val full:          {len(val_df)} "
          f"(normal={(val_df['is_anomaly']==0).sum() if len(val_df)>0 else 0}, "
          f"anomaly={(val_df['is_anomaly']==1).sum() if len(val_df)>0 else 0})")
    print(f"  Val normal-only:   {len(val_normal)}")
    print(f"  Test:              {len(test_all)} "
          f"(normal={(test_all['is_anomaly']==0).sum()}, "
          f"anomaly={(test_all['is_anomaly']==1).sum()})")
    print(f"  Test scenarios:    {list(test_per_scenario.keys())}")

    # Предупреждение о перекрывающихся временных диапазонах
    _warn_overlapping_timestamps(train_df)

    return {
        "train_full": train_df,
        "train_normal_only": train_normal,
        "val_full": val_df,
        "val_normal_only": val_normal,
        "test": test_all,
        "test_per_scenario": test_per_scenario,
        "train_scenarios": train_scenarios,
        "val_scenarios": val_scenarios,
    }


def _warn_overlapping_timestamps(df: pd.DataFrame) -> None:
    """
    Предупреждает если временные диапазоны сценариев перекрываются.
    """
    ranges = {}
    for scenario, group in df.groupby("scenario", sort=False):
        ranges[scenario] = (group["timestamp"].min(), group["timestamp"].max())

    scenarios = list(ranges.keys())
    for i in range(len(scenarios)):
        for j in range(i + 1, len(scenarios)):
            s1, s2 = scenarios[i], scenarios[j]
            r1, r2 = ranges[s1], ranges[s2]
            # Проверяем пересечение
            if r1[0] <= r2[1] and r2[0] <= r1[1]:
                print("перекрытие временных диапазонов!")
                print(f"{s1}: {r1[0]} -- {r1[1]}")
                print(f"{s2}: {r2[0]} -- {r2[1]}")
                print("Глобальная сортировка по timestamp перемешает эти ряды.")
                print("Используйте per-scenario обработку.\n")


def get_feature_columns(df: pd.DataFrame, feature_list: List[str]) -> List[str]:
    """
    Возвращает фичи из списка, которые реально есть в DataFrame.
    """
    available = [f for f in feature_list if f in df.columns]
    missing = set(feature_list) - set(available)
    if missing:
        print(f"  Missing features: {missing}")
    return available