import ipaddress
import uuid

from tap.common.models import ocsf
from tap.common.models.zeek import ZeekConn

PROTO_NUM = {"tcp": 6, "udp": 17, "icmp": 1, "icmp6": 58}

# conn_state -> (activity_id, status_id)
CONN_STATE_MAP = {
    "SF": (ocsf.ACTIVITY_CLOSE, ocsf.STATUS_SUCCESS),
    "S0": (ocsf.ACTIVITY_OPEN, ocsf.STATUS_FAILURE),
    "S1": (ocsf.ACTIVITY_OPEN, ocsf.STATUS_SUCCESS),
    "S2": (ocsf.ACTIVITY_OPEN, ocsf.STATUS_SUCCESS),
    "S3": (ocsf.ACTIVITY_OPEN, ocsf.STATUS_SUCCESS),
    "REJ": (ocsf.ACTIVITY_REFUSE, ocsf.STATUS_FAILURE),
    "RSTO": (ocsf.ACTIVITY_RESET, ocsf.STATUS_FAILURE),
    "RSTR": (ocsf.ACTIVITY_RESET, ocsf.STATUS_FAILURE),
    "RSTOS0": (ocsf.ACTIVITY_RESET, ocsf.STATUS_FAILURE),
    "RSTRH": (ocsf.ACTIVITY_RESET, ocsf.STATUS_FAILURE),
    "SH": (ocsf.ACTIVITY_FAIL, ocsf.STATUS_FAILURE),
    "SHR": (ocsf.ACTIVITY_FAIL, ocsf.STATUS_FAILURE),
    "OTH": (ocsf.ACTIVITY_TRAFFIC, ocsf.STATUS_UNKNOWN),
}


def is_private_ip(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip).is_private
    except ValueError:
        return False


def direction_id(local_orig: bool, local_resp: bool) -> int:
    # OCSF direction_id: 1=Inbound, 2=Outbound, 3=Lateral, 0=Unknown
    if local_orig and local_resp:
        return 3
    if local_orig:
        return 2
    if local_resp:
        return 1
    return 0


def map_zeek_conn(
    conn: ZeekConn,
    *,
    tenant_id: str,
    source_file: str | None,
    original_event_uid: str | None = None,
) -> ocsf.NetworkActivity:
    start_ms = int(conn.ts * 1000)
    duration_ms = int(conn.duration * 1000) if conn.duration is not None else None
    end_ms = start_ms + duration_ms if duration_ms is not None else None

    activity_id, status_id = CONN_STATE_MAP.get(
        conn.conn_state or "OTH",
        (ocsf.ACTIVITY_TRAFFIC, ocsf.STATUS_UNKNOWN),
    )

    local_orig = (
        conn.local_orig if conn.local_orig is not None else is_private_ip(conn.orig_h)
    )
    local_resp = (
        conn.local_resp if conn.local_resp is not None else is_private_ip(conn.resp_h)
    )

    unmapped: dict[str, str] = {"uid": conn.uid}
    if conn.history:
        unmapped["history"] = conn.history
    if conn.missed_bytes:
        unmapped["missed_bytes"] = str(conn.missed_bytes)

    return ocsf.NetworkActivity(
        activity_id=activity_id,
        type_uid=ocsf.CLASS_UID_NETWORK_ACTIVITY * 100 + activity_id,
        time=start_ms,
        start_time=start_ms,
        end_time=end_ms,
        duration_ms=duration_ms,
        metadata=ocsf.Metadata(
            uid=str(uuid.uuid4()),
            original_event_uid=original_event_uid or conn.uid,
        ),
        tenant_id=tenant_id,
        source_file=source_file,
        src_endpoint=ocsf.Endpoint(
            ip=conn.orig_h,
            port=conn.orig_p,
            is_local=local_orig,
        ),
        dst_endpoint=ocsf.Endpoint(
            ip=conn.resp_h,
            port=conn.resp_p,
            is_local=local_resp,
        ),
        connection_info=ocsf.ConnectionInfo(
            protocol_num=PROTO_NUM.get(conn.proto.lower(), 0),
            protocol_name=conn.proto.lower(),
            direction_id=direction_id(local_orig, local_resp),
        ),
        traffic=ocsf.Traffic(
            bytes_in=conn.resp_bytes or 0,
            bytes_out=conn.orig_bytes or 0,
            packets_in=conn.resp_pkts,
            packets_out=conn.orig_pkts,
        ),
        status_id=status_id,
        status_code=conn.conn_state,
        app_name=conn.service,
        unmapped=unmapped,
    )
