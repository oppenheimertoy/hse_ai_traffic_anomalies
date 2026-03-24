# Гипотеза 5: Ансамблирование детекторов аномалий в сетевом трафике

## Постановка задачи

**Гипотеза:** Ансамблирование разнородных детекторов аномалий в сетевом трафике
(статистический + ML + DL) даёт более стабильное обнаружение аномалий по сравнению
с лучшей одиночной моделью, даже если не всегда превосходит её по средней метрике.

**Домен:** Детекция аномалий в сетевом трафике IoT-устройств.

**Данные:** [IoT-23 Dataset](https://www.stratosphereips.org/datasets-iot23)

## Прогрессия решения

| Этап | Модель | Класс | Вход |
|------|--------|-------|------|
| 1 | Naive (z-score) | Baseline | univariate |
| 2 | SARIMA | Classical TS | univariate |
| 3 | CatBoost | ML (gradient boosting) | multivariate |
| 4 | LSTM | DL (recurrent) | multivariate |
| 5 | Ensemble (avg/weighted/stacking) | Комбинация | все скоры |

## Структура репозитория

```
├── README.md
├── requirements.txt
├── config.py                  # все гиперпараметры
├── run_experiment.py          # точка входа
├── src/
│   ├── models.py              # Naive, SARIMA, CatBoost, LSTM, Ensemble
│   └── evaluation.py          # метрики, визуализация, сравнение
├── results/
│   ├── analysis_results.ipynb # Jupyter с полным анализом
│   ├── results_per_file.csv   # метрики по файлам
│   ├── results_aggregated.csv # агрегированные метрики
│   └── *.png                  # графики
└── report.pdf                 # итоговый отчёт
```

## Запуск

```bash
pip install -r requirements.txt
python run_experiment.py
```

Для запуска в Google Colab — используйте `results/analysis_results.ipynb`.

## Метрики

- **F1-Score** (бинарная, по порогу) — основная
- **ROC-AUC** — качество ранжирования
- **PR-AUC** — качество при дисбалансе классов
- **F1 std** — стабильность по тестовым файлам (ключевая для гипотезы)

## Автор

[Ваше имя] — HSE, 2025/2026
