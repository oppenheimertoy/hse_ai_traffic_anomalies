# Эксперимент: детекция аномалий в домашней сети с MikroTik

Инструкция по подготовке и проведению эксперимента: роутер MikroTik экспортирует
IPFIX в пайплайн (goflow2 → Kafka → normalizer → aggregator → ML-инференс),
через фронтенд включается анализ интерфейса, накапливается baseline нормального
трафика, затем поочерёдно запускаются имитации атак и проверяется реакция системы.

Скрипты атак лежат в `scripts/attacks/` (добавляются отдельно, см. раздел
«Сценарии атак» — там для каждой фазы указан ожидаемый скрипт).

## 1. Топология и предпосылки

- Домашняя сеть за роутером MikroTik (RouterOS v7): телефоны, ПК, консоли, сервер.
- Хост эксперимента (далее «хост») — машина в той же сети с Docker и uv,
  на ней крутится весь пайплайн. Роутер должен доходить до хоста по UDP/2055.
- На роутере включён REST API (см. раздел 3) — backend сам включает/выключает
  IPFIX-экспорт на выбранном интерфейсе.
- Для атак нужна вторая машина-«атакующий» (можно сам хост) и машина-«жертва»
  внутри сети (подойдёт сервер или ПК).

Порты на хосте:

| Порт | Что |
| --- | --- |
| 2055/udp | goflow2, приём IPFIX |
| 8000 | backend API (`/api/v1`) |
| 5173 | frontend (vite dev) |
| 8123 / 9002 | ClickHouse http / native |
| 5433 | Postgres |
| 9092 | Kafka |
| 9000 / 9001 | MinIO API / console |
| 5500 | MLflow UI |

## 2. Подготовка хоста

```bash
git clone <repo> && cd hse_ai_traffic_anomalies
uv sync --extra ml          # ml-extra нужен tap-ml-inference (torch, chronos)
cd frontend && npm install && cd ..
```

Инфраструктура (профиль `flow` поднимает goflow2):

```bash
docker compose -f docker-compose.dev.yml --profile flow up -d
```

Init-SQL Postgres выполняется только при создании тома. Если том уже существует
(БД поднималась раньше), накатить новые миграции вручную:

```bash
docker compose -f docker-compose.dev.yml exec -T postgres \
  psql -U tap -d tap < docker/init/postgres/03_backend.sql
docker compose -f docker-compose.dev.yml exec -T postgres \
  psql -U tap -d tap < docker/init/postgres/04_dev_seed_users.sql
```

Seed-пользователь: `admin@tap.local` / `tap-dev-password`.

## 3. Настройка MikroTik

В терминале RouterOS (Winbox → New Terminal или ssh):

```routeros
# включить REST API (работает поверх www-ssl)
/ip service set www-ssl disabled=no
# self-signed сертификат, если ещё нет
/certificate add name=local-cert common-name=mikrotik key-size=2048
/certificate sign local-cert
/ip service set www-ssl certificate=local-cert

# отдельный пользователь для backend
/user group add name=tap-api policy=read,write,rest-api,api
/user add name=tap group=tap-api password=<пароль>
```

Проверка с хоста:

```bash
curl -k -u tap:<пароль> https://<router-ip>/rest/interface
```

Сам IPFIX-экспорт включать вручную не нужно — backend делает это через REST
(`/ip/traffic-flow` + target) при создании эксперимента. Ручной fallback,
если REST недоступен:

```routeros
/ip traffic-flow set enabled=yes interfaces=bridge \
    active-flow-timeout=1m inactive-flow-timeout=15s
/ip traffic-flow target add dst-address=<host-ip> port=2055 version=ipfix
```

## 4. Конфигурация backend

Роутер должен быть зарегистрирован как сенсор в Postgres — normalizer
определяет tenant по адресу сэмплера (`sampler_address` в записях goflow2,
это IP роутера). Dev-seed уже содержит запись с `192.168.88.1`; если у
роутера другой адрес:

```bash
docker compose -f docker-compose.dev.yml exec postgres \
  psql -U tap -d tap -c \
  "UPDATE sensors SET source_addr='<router-ip>' WHERE sensor_cn='dev-mikrotik-01'"
```

Переменные окружения (префикс `TAP_`), удобно положить в `.env`:

```bash
export TAP_MIKROTIK_HOST=<router-ip>
export TAP_MIKROTIK_USER=tap
export TAP_MIKROTIK_PASSWORD=<пароль>
export TAP_MIKROTIK_FLOW_TARGET_HOST=<host-ip>   # куда роутер шлёт IPFIX
# самоподписанный сертификат — verify_ssl по умолчанию выключен
# в проде обязательно сменить:
export TAP_JWT_SECRET=<случайная строка>
```

## 5. Запуск сервисов

Каждый сервис — отдельный процесс (отдельная вкладка терминала / tmux):

```bash
uv run tap-normalizer
uv run tap-aggregator --window 10s
uv run tap-aggregator --window 60s
uv run tap-aggregator --window 1h
uv run tap-ml-inference        # первый запуск скачает chronos-t5-small
uv run tap-drift               # опционально
uv run tap-inventory           # опционально, нужен для списка активов
uv run tap-backend
cd frontend && npm run dev     # http://localhost:5173
```

## 6. Проверка пайплайна до эксперимента

1. Включить traffic-flow вручную на минуту (раздел 3, fallback) или дождаться
   шага 7 — и убедиться, что флоу идут:
   - топик `flows.netflow.raw.v1` наполняется
     (`docker compose -f docker-compose.dev.yml --profile tools up -d kafka-ui`,
     далее http://localhost:8080);
   - ClickHouse: `SELECT count() FROM tap.windows_10s` растёт
     (`curl -u tap:tap 'http://localhost:8123/?query=SELECT%20count()%20FROM%20tap.windows_10s'`);
   - `curl http://localhost:8000/healthz` и `/readyz` отвечают ok.
2. Войти в UI (`admin@tap.local` / `tap-dev-password`), открыть вкладку
   **Experiment** — статус-бар должен показывать flows/sec > 0 после включения
   экспорта.

## 7. Проведение эксперимента

### 7.1 Старт и baseline

1. На вкладке Experiment в блоке «Router» выбрать интерфейс (обычно `bridge`)
   и убедиться, что роутер доступен.
2. Создать эксперимент: имя, интерфейсы, галка «включить экспорт на роутере».
   Backend включит traffic-flow и создаст фазу `baseline`.
3. Дать системе поработать на чистом трафике **минимум 30–60 минут**
   (лучше дольше: веб-сёрфинг, стриминг, игры — обычная активность сети).
   На таймлайне должен быть ровный фон без всплесков детекций.

### 7.2 Фазы атак

Общий порядок для каждой атаки:

1. В UI нажать кнопку соответствующей фазы (или `scripts/attacks/label_phase.sh`,
   когда появится) — это фиксирует момент начала в `experiment_phases`,
   фаза подсвечивается на таймлайне.
2. Запустить скрипт атаки с атакующей машины.
3. По окончании скрипта вернуть фазу `baseline` (кнопка в UI) и подождать
   5–10 минут «тишины» перед следующей атакой.

| Фаза | Скрипт (будет добавлен) | Суть | Ожидаемая реакция |
| --- | --- | --- | --- |
| `portscan` | `scripts/attacks/portscan.sh <victim-ip>` | nmap-скан портов жертвы | всплеск уникальных dst-портов, детекции по жертве/атакующему за 1–2 окна 60s |
| `syn_flood` | `scripts/attacks/syn_flood.sh <victim-ip> <port>` | hping3 SYN-флуд (root) | резкий рост pps/число флоу без ответного трафика, детекции почти сразу |
| `udp_flood` | `scripts/attacks/udp_flood.sh <victim-ip> <port>` | hping3 UDP-флуд (root) | рост байт/пакетов UDP, детекции аналогично SYN |
| `dns_tunnel` | `scripts/attacks/dns_tunnel.py` | частые DNS-запросы с длинными поддоменами (имитация экзфильтрации) | аномальный объём/энтропия DNS, реакция медленнее — держать 10–15 минут |
| `beacon` | `scripts/attacks/beacon.py` | периодические мелкие соединения к одному хосту (имитация C2) | ловится на больших окнах (60s/1h), держать 20–30 минут |

Рекомендуемые длительности: portscan — пока работает nmap (минуты),
флуды — 2–3 минуты (не дольше, чтобы не положить роутер),
dns_tunnel — 10–15 минут, beacon — 20–30 минут.

Здесь — время запускать SYN-флуд: нажать фазу `syn_flood` в UI и выполнить
`scripts/attacks/syn_flood.sh` на атакующей машине. Аналогично для остальных фаз.

### 7.3 Завершение

1. Перевести фазу в `baseline` и подождать несколько минут.
2. Нажать «Завершить эксперимент» — статус станет `done`; при включённой опции
   backend выключит traffic-flow на роутере.

## 8. Длинный эксперимент: подключение верхних тиров

После базового прогона (раздел 7) детекции даёт фактически только Tier 1
(сигнатурные правила). Верхние тиры включаются по мере появления model-бандлов
в MLflow registry — `tap-ml-inference` подхватывает их сам (hot-swap, опрос
registry раз в 60 с), перезапускать сервисы не нужно.

| Тир | Что требуется | Откуда берётся |
| --- | --- | --- |
| Tier 1 — сигнатуры | ничего | работает сразу |
| Tier 2 — per-host z-score | tenant-бандл | `tap-retrain` |
| Tier 3 — Isolation Forest | tenant-бандл | `tap-retrain` |
| Tier 4 — FT-Transformer | base-бандл (+LoRA из ретрена) | `tap-train-base` |
| Tier 5 — PatchTST | base-бандл (+LoRA из ретрена) | `tap-train-base` |
| Tier 6 — Chronos | threshold из tenant-бандла | `tap-retrain` |
| Stacking meta-learner | tenant-бандл | `tap-retrain` |

Важно: `tap-retrain` требует наличия base-бандла в registry (даже для
Tier 2/3) — без него ретрен скипается с `reason=no_base_model`.

`tenant` в командах ниже — `default`: dev-seed тенант, к которому normalizer
относит роутер по IP из таблицы `sensors` (раздел 4).

### 8.1 Накопление baseline

Держать фазу `baseline` дольше, чем в коротком сценарии: минимум 2–3 часа,
лучше сутки. Ограничения ретрена (`src/tap/settings.py`):

- нужно ≥300 окон (`retrain_min_windows`) данного разрешения в ClickHouse
  за lookback-период (30 дней);
- LoRA-адаптеры Tier 4–5 обучаются только при ≥20 псевдо-позитивов в данных —
  на чистом baseline их не будет, поэтому LoRA реально появляется после
  первых фаз атак.

### 8.2 Base-бандл — обязательный первый шаг

**Без base-бандла ретрен скипается** (`status=skipped, reason=no_base_model`):
base нужен не только для Tier 4–5, но и для stacking-валидации, поэтому
порядок строгий — сначала `tap-train-base`, потом `tap-retrain`.

`tap-train-base` обучает backbones (FT-Transformer + PatchTST) на размеченном
датасете: parquet/csv с 20 колонками фич окна (список — `FEATURE_NAMES` в
`src/tap/common/models/windows.py`), колонкой `label` (0/1) и, желательно,
`source_key` + `window_start` (нужны PatchTST для построения последовательностей).

Варианты датасета:

- **А — публичный** (IoT-23, UNSW-NB15, CICIDS), сагрегированный в те же фичи;
- **Б — собственный прошлый эксперимент** (раздел 7 с фазами атак): выгрузить
  окна из ClickHouse и разметить по интервалам фаз.

Выгрузка (вариант Б):

```bash
curl -u tap:tap 'http://localhost:8123/' --data-binary "
SELECT toUnixTimestamp64Milli(timestamp) AS window_start, source_key,
       * EXCEPT (tenant_id, source_key, key_type, timestamp, window_end,
                 source_file, n_late_dropped, computed_at)
FROM tap.windows_60s WHERE tenant_id = 'default'
FORMAT CSVWithNames" > windows_60s.csv
```

Интервалы фаз — из Postgres:

```bash
docker compose -f docker-compose.dev.yml exec postgres \
  psql -U tap -d tap -c \
  "SELECT kind, started_at, ended_at FROM experiment_phases ORDER BY started_at"
```

`label = 1` для окон, чей `window_start` попадает в интервал фазы атаки,
`label = 0` для baseline (разметить в pandas). Затем:

```bash
uv run tap-train-base --data windows_60s_labeled.csv --window-label 60s --epochs 10
```

Появится `models:/tap-base-60s` (alias `current`). Повторить для `10s` и `1h`,
если планируется ретрен этих разрешений.

### 8.3 Ретрен тенанта: Tier 2, 3, 6 и stacking

```bash
uv run tap-retrain --once --tenant default --window 60s
uv run tap-retrain --once --tenant default --window 10s
uv run tap-retrain --once --tenant default --window 1h
```

В registry появятся модели `tap-tenant-default-{10s,60s,1h}` с alias
`current`. В логах `tap-ml-inference` в течение минуты — сообщение о
загрузке нового ансамбля; в детекциях появится per-tier breakdown со
скорами tier2/tier3/tier6, а при ≥20 псевдо-позитивов — ещё и LoRA-адаптеры
для tier4/tier5.

### 8.4 Постоянный режим ретрена

Вместо ручных `--once` можно держать оркестратор как ещё один сервис:

```bash
uv run tap-retrain
```

Он ретренит ежедневно в 3:00 (`retrain_cron_hour`) и по drift-алертам
(для этого должен работать `tap-drift`), но не чаще раза в 6 часов
(`retrain_min_interval_s`). Джобы пишутся в Postgres `retrain_jobs`.

### 8.5 MLflow: контроль прогресса дообучения

UI — http://localhost:5500.

- **Experiments**: `tap-train-base` (раны обучения base) и `tap-retrain` —
  по рану на каждый ретрен с параметрами и метриками (val-метрики по тирам,
  threshold stacking'а).
- **Models**: `tap-base-{label}` и `tap-tenant-default-{label}` — версии
  бандлов; alias `current` указывает, что развёрнуто в инференсе.
- Прогресс на одной и той же топологии = серия ранов `tap-retrain` одного
  тенанта: сравнивать метрики между ранами по времени (выбрать раны →
  Compare). Учитывать, что метрики ретрена считаются на pseudo-labels,
  поэтому абсолютные значения условны; честная оценка — precision/recall
  по интервалам фаз (раздел 9).
- Откат: переставить alias `current` на предыдущую версию модели — инференс
  подхватит её в течение минуты.

### 8.6 Рекомендуемый план

1. **День 1**: эксперимент по разделу 7 с baseline 2–3 часа и всеми фазами
   атак → завершить.
2. Выгрузить и разметить датасет (8.2, вариант Б) → `tap-train-base`.
3. `tap-retrain --once` для всех трёх окон → проверить в MLflow, что в
   артефактах tenant-рана появились `tier4_lora/` и `tier5_lora/`.
4. **День 2**: новый эксперимент на той же топологии: baseline 30–60 минут →
   те же фазы атак. Ожидаемо: per-tier breakdown с ненулевыми скорами верхних
   тиров, более уверенная реакция на медленные атаки (dns_tunnel, beacon).
5. Оставить `tap-retrain` в режиме оркестратора и наблюдать динамику ранов
   в MLflow между днями.

## 9. Интерпретация результатов

Эксперимент успешен, если:

- на каждую активную фазу атаки приходятся детекции в ленте, попадающие
  во временной интервал фазы (фазы подсвечены на таймлайне);
- в baseline-периодах детекций нет или единичные (false positive rate низкий);
- по портскану/флудам реакция в течение 1–2 минут, по dns_tunnel/beacon —
  в пределах длительности фазы.

Разметка фаз хранится в Postgres (`experiment_phases`), детекции и окна — в
ClickHouse (`tap.detections`, `tap.windows_*`), так что после эксперимента можно
посчитать метрики (precision/recall по интервалам фаз) офлайн.

## 10. Troubleshooting

| Симптом | Что проверить |
| --- | --- |
| flows/sec = 0 | роутер шлёт на верный ip:2055? `docker compose ... logs goflow2`; firewall хоста (udp/2055) |
| 503 на /router/* | `TAP_MIKROTIK_HOST` не задан — backend стартовал без конфигурации роутера |
| 502 на /router/* | REST недоступен: www-ssl включён? политика `rest-api` у пользователя? `curl -k -u ...` с хоста |
| окна не появляются в ClickHouse | живы ли normalizer и все три aggregator'а; лаг консьюмеров в kafka-ui |
| сырой топик наполняется, ocsf — нет | роутер не зарегистрирован в `sensors` (раздел 4): записи уходят в DLQ `flows.raw.dlq.v1` с ошибкой UnknownSampler; после UPDATE подождать до минуты (кэш) |
| нет детекций вообще | запущен ли tap-ml-inference; смотреть его логи (скачивание модели при первом старте занимает время) |
| login не проходит | накатан ли `04_dev_seed_users.sql` (старый том Postgres — раздел 2) |
| ретрен skipped | `no_base_model` — сначала `tap-train-base` (раздел 8.2); `not_enough_windows` — окон меньше 300, копить baseline дольше; `degenerate_pseudo_labels` / `single_class_validation` — мало вариативности в данных, добавить активности/атак |
| tier4/tier5 скоры всегда null | нет base-бандла в registry (раздел 8.3) или при ретрене было <20 псевдо-позитивов (LoRA не обучалась) |
| инференс не подхватывает новую модель | alias `current` установлен? `TAP_MLFLOW_TRACKING_URI` совпадает у retrain и inference? ждать до 60 с (poll) |
| CORS-ошибки в браузере | фронт не на :5173 — добавить origin в `TAP_BACKEND_CORS_ORIGINS` |
