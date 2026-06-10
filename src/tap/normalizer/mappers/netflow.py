import uuid

from tap.common.models import ocsf
from tap.common.models.netflow import GoflowRecord
from tap.normalizer.mappers.zeek_conn import direction_id, is_private_ip


def map_goflow(rec: GoflowRecord, *, tenant_id: str) -> ocsf.NetworkActivity:
    """Маппинг записи goflow2 (NetFlow/IPFIX/sFlow) в OCSF NetworkActivity.

    Flow-записи однонаправленные: bytes/packets считаем исходящими
    от src_addr.
    """
    start_ms = (rec.time_flow_start_ns or rec.time_received_ns) // 1_000_000
    end_ms = rec.time_flow_end_ns // 1_000_000 if rec.time_flow_end_ns else None
    duration_ms = end_ms - start_ms if end_ms is not None else None

    local_src = is_private_ip(rec.src_addr)
    local_dst = is_private_ip(rec.dst_addr)

    tcp_flags = rec.tcp_flags if isinstance(rec.tcp_flags, int) else None

    unmapped: dict[str, str] = {}
    if rec.flow_type:
        unmapped["flow_type"] = rec.flow_type
    if rec.sampling_rate:
        unmapped["sampling_rate"] = str(rec.sampling_rate)

    return ocsf.NetworkActivity(
        activity_id=ocsf.ACTIVITY_TRAFFIC,
        time=start_ms,
        start_time=start_ms,
        end_time=end_ms,
        duration_ms=duration_ms,
        metadata=ocsf.Metadata(uid=str(uuid.uuid4())),
        tenant_id=tenant_id,
        src_endpoint=ocsf.Endpoint(
            ip=rec.src_addr,
            port=rec.src_port,
            mac=rec.src_mac,
            is_local=local_src,
        ),
        dst_endpoint=ocsf.Endpoint(
            ip=rec.dst_addr,
            port=rec.dst_port,
            mac=rec.dst_mac,
            is_local=local_dst,
        ),
        connection_info=ocsf.ConnectionInfo(
            protocol_num=rec.proto_num(),
            protocol_name=rec.proto_name(),
            direction_id=direction_id(local_src, local_dst),
            tcp_flags=tcp_flags,
        ),
        traffic=ocsf.Traffic(
            bytes_out=rec.n_bytes,
            packets_out=rec.n_packets,
        ),
        unmapped=unmapped,
    )
