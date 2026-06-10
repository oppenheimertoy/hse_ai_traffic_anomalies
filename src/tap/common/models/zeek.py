from pydantic import BaseModel, ConfigDict, Field


class ZeekConn(BaseModel):
    """Запись conn.log (zeek json)."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    ts: float
    uid: str
    orig_h: str = Field(alias="id.orig_h")
    orig_p: int = Field(alias="id.orig_p")
    resp_h: str = Field(alias="id.resp_h")
    resp_p: int = Field(alias="id.resp_p")
    proto: str
    service: str | None = None
    duration: float | None = None
    orig_bytes: int | None = None
    resp_bytes: int | None = None
    conn_state: str | None = None
    local_orig: bool | None = None
    local_resp: bool | None = None
    missed_bytes: int = 0
    history: str | None = None
    orig_pkts: int = 0
    orig_ip_bytes: int = 0
    resp_pkts: int = 0
    resp_ip_bytes: int = 0


class ZeekDns(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    ts: float
    uid: str
    orig_h: str = Field(alias="id.orig_h")
    orig_p: int = Field(alias="id.orig_p")
    resp_h: str = Field(alias="id.resp_h")
    resp_p: int = Field(alias="id.resp_p")
    proto: str
    query: str | None = None
    qtype_name: str | None = None
    rcode_name: str | None = None
    answers: list[str] | None = None
    rejected: bool | None = None


class ZeekSsl(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    ts: float
    uid: str
    orig_h: str = Field(alias="id.orig_h")
    orig_p: int = Field(alias="id.orig_p")
    resp_h: str = Field(alias="id.resp_h")
    resp_p: int = Field(alias="id.resp_p")
    version: str | None = None
    cipher: str | None = None
    server_name: str | None = None
    established: bool | None = None
    validation_status: str | None = None
