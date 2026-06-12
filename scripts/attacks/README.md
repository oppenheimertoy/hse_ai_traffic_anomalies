# Скрипты имитации атак

Скрипты предназначены **только для запуска в собственной сети** в рамках
эксперимента по проверке детектора аномалий (см. `docs/experiment_runbook.md`).
Не направляйте их на чужие хосты.

Сами скрипты добавляются отдельно. Ожидаемый набор и интерфейс:

| Скрипт | Зависимости | Вызов |
| --- | --- | --- |
| `portscan.sh` | nmap | `./portscan.sh <victim-ip>` |
| `syn_flood.sh` | hping3, root | `./syn_flood.sh <victim-ip> <port>` |
| `udp_flood.sh` | hping3, root | `./udp_flood.sh <victim-ip> <port>` |
| `dns_tunnel.py` | python3, stdlib | `./dns_tunnel.py --resolver <router-ip>` |
| `beacon.py` | python3, stdlib | `./beacon.py --target <host:port>` |
| `label_phase.sh` | curl, jq | `./label_phase.sh <experiment-id> <kind>` — POST `/api/v1/experiments/{id}/phases` |

Допустимые значения фаз (`kind`): `baseline`, `portscan`, `syn_flood`,
`udp_flood`, `dns_tunnel`, `beacon`, `other`.
