from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class MeOut(BaseModel):
    name: str
    email: str
    role: str
    permissions: list[str]


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=2000)


class RunOut(Out):
    id: str
    question: str
    status: str
    answer: str | None
    error: str | None
    source: str
    started_by: str
    model: str | None
    input_tokens: int
    output_tokens: int
    cost_usd: float
    created_at: datetime
    finished_at: datetime | None


class HttpCallOut(Out):
    system: str
    method: str
    path: str
    attempt: int
    status_code: int | None
    error: str | None
    duration_ms: int
    at: datetime


class ToolCallOut(Out):
    id: str
    position: int
    tool: str
    system: str
    writes: bool
    arguments: dict
    status: str
    result: dict | None
    error: str | None
    note: str
    edited: bool
    decided_by: str | None
    decided_at: datetime | None
    created_at: datetime
    finished_at: datetime | None


class ToolCallDetail(ToolCallOut):
    requests: list[HttpCallOut]


class RunDetail(RunOut):
    tool_calls: list[ToolCallDetail]


class Decision(BaseModel):
    tool_call_id: str
    approve: bool
    arguments: dict[str, Any] | None = None
    note: str = Field(default="", max_length=1000)


class DecisionsIn(BaseModel):
    decisions: list[Decision] = Field(min_length=1)


class MatchOut(Out):
    customer_no: str
    customer_name: str
    account_id: str | None
    account_name: str | None
    method: str
    confidence: float
    status: str
    decided_by: str | None


class MatchIn(BaseModel):
    account_id: str | None = Field(description="null says that no account is this customer")


class EventOut(Out):
    id: str
    system: str
    type: str
    payload: dict
    run_id: str | None
    received_at: datetime
