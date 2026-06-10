# Инфраструктура TAP (traffic anomaly pipeline)

Что нужно развернуть на сервере для этапа ingest + потоковой обработки.
Dev-окружение целиком поднимается через `docker-compose.dev.yml`; этот документ —
референс для продакшен-развёртывания тех же компонентов.

## Компоненты

| Компонент | Версия | Назначение | Порты |
|---|---|---|---|
| Kafka (KRaft, без ZooKeeper) | 3.8+ | шина событий | 9092 |
| Confluent Schema Registry | 7.7+ | Avro-схемы, compatibility BACKWARD | 8081 |
| ClickHouse | 24.8 LTS | hot storage: `windows_*`, далее detections | 8123 (http), 9000 (native) |
| PostgreSQL | 16 | control plane: `tenants`, `sensors`, `assets` | 5432 |
| MinIO | актуальный stable | бакеты `pcap`, `archive`, `models` | 9000 (api), 9001 (console) |
| goflow2 | v2.2+ | NetFlow v5/v9/IPFIX + sFlow → Kafka (JSON, стоковый) | udp 2055, udp 6343 |
| Zeek | 7.0 LTS | edge-сенсоры (live capture) + база образа pcap-worker | — |
| Vector | 0.4x | edge: хвостит zeek-логи → HTTPS push в Collector API | исходящий 443 |
| nginx | stable | терминация mTLS перед Collector API | 443 |
| GeoLite2-Country.mmdb | — | geoip-обогащение (опционально, `TAP_GEOIP_MMDB_PATH`) | файл |

Grafana/Loki/OTel и MLflow отложены на следующий этап (ML Core).

## Топики Kafka

Партиций: 6 (env `TOPIC_PARTITIONS`), ключ — `tenant_id`, replication factor
в проде ≥ 2. Создание: `docker/init/create_topics.sh`.

| Топик | Retention | Содержимое |
|---|---|---|
| `uploads.pcap.v1` | 24h | задания на разбор pcap из MinIO |
| `uploads.pcap.dlq.v1` | 7d | битые pcap |
| `flows.raw.v1` | 24h | сырые флоу (Avro envelope, union ZeekConn/Dns/Ssl/Netflow) |
| `flows.raw.dlq.v1` | 7d | невалидные записи нормализатора |
| `flows.netflow.raw.v1` | 24h | нативный JSON goflow2 |
| `flows.ocsf.v1` | 7d | OCSF Network Activity (class_uid=4001) |
| `windows.10s.v1` / `windows.60s.v1` / `windows.1h.v1` | 30d | оконные фичи (20 шт.) |
| `detections.v1` | 30d | результаты ML (следующий этап) |
| `feedback.v1` | compact/∞ | разметка аналитика (следующий этап) |
| `drift.alerts.v1` | 30d | алерты дрифта распределений |

Avro-схемы — `schemas/avro/*.avsc`, регистрация subjects (`<topic>-value`,
BACKWARD) — `docker/init/register_schemas.py`.

## Хранилища

- ClickHouse: `docker/init/clickhouse/01_tables.sql` — таблицы
  `windows_{10s,60s,1h}` (ReplacingMergeTree(computed_at) — дедуп при повторной
  обработке, TTL 7/30/365 дней).
- PostgreSQL: `docker/init/postgres/01_control_plane.sql` — `tenants`,
  `sensors` (CN ↔ tenant, kind zeek|netflow), `assets` (инвентарь хостов).

## Сервисы пайплайна

Все — console scripts uv-проекта (`uv sync`), конфигурация через env с
префиксом `TAP_` (см. `src/tap/settings.py`), либо `.env`.

| Команда | Что делает | Масштабирование |
|---|---|---|
| `tap-collector-api` | FastAPI ingest от edge-сенсоров, за nginx | по ядрам, stateless |
| `tap-pcap-worker` | uploads.pcap → MinIO → zeek -r → flows.raw | по числу одновременных pcap |
| `tap-normalizer` | flows.raw + flows.netflow.raw → flows.ocsf | до числа партиций |
| `tap-aggregator --window 10s\|60s\|1h` | flows.ocsf → windows.* + ClickHouse | 3 процесса (по окну) |
| `tap-inventory` | flows.ocsf → upsert assets (Postgres) | 1 |
| `tap-drift` | windows.60s → drift.alerts | 1 |
| `tap-upload-pcap <file>` | CLI: загрузка pcap в MinIO + publish задания | вручную |

Docker-образы: `docker/Dockerfile` (все python-сервисы),
`docker/Dockerfile.pcap-worker` (на базе zeek/zeek:7.0).

## Edge-сенсоры (Zeek + Vector)

На каждом сенсоре: Zeek в live-режиме пишет JSON-логи
(`LogAscii::use_json=T`), Vector хвостит `conn.log` и батчами шлёт NDJSON в
`POST https://<collector>/v1/ingest/zeek_conn` с клиентским сертификатом.

nginx терминирует mTLS и пробрасывает заголовки:

```nginx
server {
    listen 443 ssl;
    ssl_certificate     /etc/nginx/tls/server.crt;
    ssl_certificate_key /etc/nginx/tls/server.key;
    ssl_client_certificate /etc/nginx/tls/sensors_ca.crt;
    ssl_verify_client on;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header X-SSL-Client-Verify $ssl_client_verify;
        proxy_set_header X-SSL-Client-CN $ssl_client_s_dn_cn;
    }
}
```

CN сертификата должен существовать в таблице `sensors` (`kind='zeek'`,
`enabled=true`), иначе 403. При недоступности Kafka коллектор отвечает
503 + `Retry-After: 5` — Vector ретраит сам.

NetFlow/sFlow-экспортёры направляются напрямую на goflow2 (udp 2055/6343);
привязка к tenant — по `source_addr` в `sensors` (`kind='netflow'`).

## Dev-запуск

```sh
uv sync
docker compose -f docker-compose.dev.yml up -d
uv run python docker/init/register_schemas.py   # subjects в Schema Registry
uv run tap-normalizer &                         # и остальные сервисы
```

Профили compose: `--profile flow` — goflow2, `--profile tools` — kafka-ui
(http://localhost:8090).

E2E-проверка цепочки:

```sh
uv run tap-upload-pcap path/to/sample.pcap --tenant demo
# uploads.pcap → pcap-worker → flows.raw → flows.ocsf → windows.* →
# ClickHouse (SELECT count() FROM tap.windows_60s) и Postgres (TABLE assets)
```

Проверка кода: `uv run ruff check && uv run ruff format --check && uv run pytest`.
