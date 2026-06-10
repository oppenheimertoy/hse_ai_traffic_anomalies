#!/usr/bin/env bash
set -euo pipefail

BOOTSTRAP="${KAFKA_BOOTSTRAP:-kafka:9092}"
PARTITIONS="${TOPIC_PARTITIONS:-6}"

create() {
    local topic=$1 retention_ms=$2
    /opt/kafka/bin/kafka-topics.sh --bootstrap-server "$BOOTSTRAP" \
        --create --if-not-exists --topic "$topic" \
        --partitions "$PARTITIONS" --replication-factor 1 \
        --config "retention.ms=$retention_ms"
}

DAY=86400000

create uploads.pcap.v1        $DAY
create uploads.pcap.dlq.v1    $((7 * DAY))
create flows.raw.v1           $DAY
create flows.raw.dlq.v1       $((7 * DAY))
create flows.netflow.raw.v1   $DAY
create flows.ocsf.v1          $((7 * DAY))
create windows.10s.v1         $((30 * DAY))
create windows.60s.v1         $((30 * DAY))
create windows.1h.v1          $((30 * DAY))
create detections.v1          $((30 * DAY))
create feedback.v1            -1
create drift.alerts.v1        $((30 * DAY))

/opt/kafka/bin/kafka-topics.sh --bootstrap-server "$BOOTSTRAP" --list
