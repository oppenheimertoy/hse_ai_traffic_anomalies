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

## 8. Интерпретация результатов

Эксперимент успешен, если:

- на каждую активную фазу атаки приходятся детекции в ленте, попадающие
  во временной интервал фазы (фазы подсвечены на таймлайне);
- в baseline-периодах детекций нет или единичные (false positive rate низкий);
- по портскану/флудам реакция в течение 1–2 минут, по dns_tunnel/beacon —
  в пределах длительности фазы.

Разметка фаз хранится в Postgres (`experiment_phases`), детекции и окна — в
ClickHouse (`tap.detections`, `tap.windows_*`), так что после эксперимента можно
посчитать метрики (precision/recall по интервалам фаз) офлайн.

## 9. Troubleshooting

| Симптом | Что проверить |
| --- | --- |
| flows/sec = 0 | роутер шлёт на верный ip:2055? `docker compose ... logs goflow2`; firewall хоста (udp/2055) |
| 503 на /router/* | `TAP_MIKROTIK_HOST` не задан — backend стартовал без конфигурации роутера |
| 502 на /router/* | REST недоступен: www-ssl включён? политика `rest-api` у пользователя? `curl -k -u ...` с хоста |
| окна не появляются в ClickHouse | живы ли normalizer и все три aggregator'а; лаг консьюмеров в kafka-ui |
| сырой топик наполняется, ocsf — нет | роутер не зарегистрирован в `sensors` (раздел 4): записи уходят в DLQ `flows.raw.dlq.v1` с ошибкой UnknownSampler; после UPDATE подождать до минуты (кэш) |
| нет детекций вообще | запущен ли tap-ml-inference; смотреть его логи (скачивание модели при первом старте занимает время) |
| login не проходит | накатан ли `04_dev_seed_users.sql` (старый том Postgres — раздел 2) |
| CORS-ошибки в браузере | фронт не на :5173 — добавить origin в `TAP_BACKEND_CORS_ORIGINS` |
