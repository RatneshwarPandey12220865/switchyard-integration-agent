import asyncio
import time
from dataclasses import dataclass, field

from fastapi import HTTPException

from app import data

SYSTEMS = ("crm", "erp", "mail", "chat")
MODES = ("ok", "down", "slow", "throttled")


@dataclass
class State:
    accounts: list[dict] = field(default_factory=data.accounts)
    customers: list[dict] = field(default_factory=data.customers)
    orders: list[dict] = field(default_factory=data.orders)
    stock: dict[str, dict] = field(default_factory=data.stock)
    mails: list[dict] = field(default_factory=list)
    messages: list[dict] = field(default_factory=list)
    modes: dict[str, str] = field(default_factory=lambda: dict.fromkeys(SYSTEMS, "ok"))
    # Idempotency-Key -> first response
    replies: dict[tuple[str, str], dict] = field(default_factory=dict)
    access_tokens: dict[str, tuple[str, float]] = field(default_factory=dict)
    refresh_tokens: dict[str, str] = field(default_factory=dict)
    codes: dict[str, dict] = field(default_factory=dict)
    served: dict[str, float] = field(default_factory=dict)  # last accepted request while throttled


state = State()


def reset() -> None:
    fresh = State()
    for name in State.__dataclass_fields__:
        setattr(state, name, getattr(fresh, name))


async def misbehave(system: str, signing_in: bool = False) -> None:
    """Act out the failure chosen on the control endpoint."""
    mode = state.modes[system]
    if mode == "down":
        raise HTTPException(503, "Service unavailable")
    if mode == "slow":
        await asyncio.sleep(3)
    if mode == "throttled" and not signing_in:  # one request per second
        if time.monotonic() - state.served.get(system, float("-inf")) < 1:
            raise HTTPException(429, "Too many requests", headers={"Retry-After": "1"})
        state.served[system] = time.monotonic()


def once(system: str, key: str | None, make) -> dict:
    """Return the first response again when a request is repeated with the same key."""
    if key is None:
        return make()
    if (system, key) not in state.replies:
        state.replies[system, key] = make()
    return state.replies[system, key]
