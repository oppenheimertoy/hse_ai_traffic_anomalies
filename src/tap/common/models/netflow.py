from pydantic import BaseModel, ConfigDict, Field

# goflow2 -format=json рендерит proto/etype/tcp_flags то числом, то строкой
# в зависимости от версии и настроек, поэтому типы либеральные

PROTO_NAME_TO_NUM = {"TCP": 6, "UDP": 17, "ICMP": 1, "IPv6-ICMP": 58, "GRE": 47}
PROTO_NUM_TO_NAME = {v: k for k, v in PROTO_NAME_TO_NUM.items()}


class GoflowRecord(BaseModel):
    """Запись из JSON-вывода goflow2 (NetFlow v5/v9, IPFIX, sFlow)."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    flow_type: str = Field("", alias="type")
    time_received_ns: int = 0
    time_flow_start_ns: int = 0
    time_flow_end_ns: int = 0
    sampler_address: str = ""
    sequence_num: int = 0
    sampling_rate: int = 0
    src_addr: str = ""
    dst_addr: str = ""
    src_port: int = 0
    dst_port: int = 0
    proto: int | str = 0
    etype: int | str = 0
    n_bytes: int = Field(0, alias="bytes")
    n_packets: int = Field(0, alias="packets")
    tcp_flags: int | str = 0
    src_mac: str | None = None
    dst_mac: str | None = None
    in_if: int | None = None
    out_if: int | None = None

    def proto_num(self) -> int:
        if isinstance(self.proto, int):
            return self.proto
        return PROTO_NAME_TO_NUM.get(self.proto.upper(), 0)

    def proto_name(self) -> str:
        if isinstance(self.proto, str):
            return self.proto.lower()
        return PROTO_NUM_TO_NAME.get(self.proto, str(self.proto)).lower()
