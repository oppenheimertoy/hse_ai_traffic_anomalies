from pydantic import BaseModel, Field

CLASS_UID_NETWORK_ACTIVITY = 4001
CATEGORY_UID_NETWORK = 4

# activity_id по OCSF 1.5.0 Network Activity
ACTIVITY_OPEN = 1
ACTIVITY_CLOSE = 2
ACTIVITY_RESET = 3
ACTIVITY_FAIL = 4
ACTIVITY_REFUSE = 5
ACTIVITY_TRAFFIC = 6

STATUS_UNKNOWN = 0
STATUS_SUCCESS = 1
STATUS_FAILURE = 2


class Endpoint(BaseModel):
    ip: str
    port: int | None = None
    mac: str | None = None
    asset_role: str | None = None
    network_zone: str | None = None
    country: str | None = None
    is_local: bool = False


class ConnectionInfo(BaseModel):
    protocol_num: int = 0
    protocol_name: str = ""
    direction_id: int = 0
    tcp_flags: int | None = None


class Traffic(BaseModel):
    bytes_in: int = 0
    bytes_out: int = 0
    packets_in: int = 0
    packets_out: int = 0


class Metadata(BaseModel):
    uid: str
    version: str = "1.5.0"
    product_name: str = "tap"
    original_event_uid: str | None = None


class NetworkActivity(BaseModel):
    """Подмножество OCSF 1.5.0 Network Activity (class_uid=4001).

    Все timestamp-поля — unix millis (avro timestamp-millis).
    tenant_id и source_file вынесены на верхний уровень: это ключи
    партиционирования и агрегации.
    """

    class_uid: int = CLASS_UID_NETWORK_ACTIVITY
    category_uid: int = CATEGORY_UID_NETWORK
    activity_id: int = ACTIVITY_TRAFFIC
    type_uid: int = CLASS_UID_NETWORK_ACTIVITY * 100 + ACTIVITY_TRAFFIC
    severity_id: int = 1
    time: int
    start_time: int | None = None
    end_time: int | None = None
    duration_ms: int | None = None
    metadata: Metadata
    tenant_id: str
    source_file: str | None = None
    src_endpoint: Endpoint
    dst_endpoint: Endpoint
    connection_info: ConnectionInfo = ConnectionInfo()
    traffic: Traffic = Traffic()
    status_id: int = STATUS_UNKNOWN
    status_code: str | None = None
    app_name: str | None = None
    unmapped: dict[str, str] = Field(default_factory=dict)
