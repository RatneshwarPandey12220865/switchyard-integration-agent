import hashlib
import hmac
import json
import os
import time
from typing import Annotated, Literal
from uuid import uuid4

import httpx
from fastapi import Body, Depends, FastAPI, Header, HTTPException, Query

from app import oauth
from app.data import german_date
from app.state import MODES, SYSTEMS, once, reset, state

app = FastAPI(title="Switchyard sandbox")
Key = Annotated[str | None, Header(alias="Idempotency-Key")]

WEBHOOK_URL = os.getenv("SANDBOX_WEBHOOK_URL", "http://127.0.0.1:8100/api/events/erp")
WEBHOOK_SECRET = os.getenv("SANDBOX_WEBHOOK_SECRET", "sandbox-webhook-secret")


# CRM: snake_case, cursor pagination
crm = Depends(oauth.bearer("crm"))


@app.get("/crm/v1/accounts", dependencies=[crm])
def list_accounts(query: str = "", cursor: str = "0", limit: int = Query(default=4, le=4)) -> dict:
    matches = [a for a in state.accounts if query.lower() in a["name"].lower()]
    start = int(cursor)
    more = start + limit < len(matches)
    page = matches[start : start + limit]
    return {"data": page, "next_cursor": str(start + limit) if more else None}


@app.post("/crm/v1/accounts/{account_id}/notes", status_code=201, dependencies=[crm])
def add_note(account_id: str, text: Annotated[str, Body(embed=True)], key: Key = None) -> dict:
    account = next((a for a in state.accounts if a["id"] == account_id), None)
    if account is None:
        raise HTTPException(404, "account_not_found")

    def make() -> dict:
        note = {"id": f"note_{uuid4().hex[:8]}", "text": text}
        account["notes"].append(note)
        return note

    return once("crm", key, make)


# ERP: PascalCase, numbered pages, German dates, numbers as text
erp = Depends(oauth.bearer("erp"))


def _page(items: list[dict], page: int, size: int = 5) -> dict:
    pages = max(1, -(-len(items) // size))
    return {"Items": items[(page - 1) * size : page * size], "Page": page, "TotalPages": pages}


@app.get("/erp/api/Customers", dependencies=[erp])
def list_customers(page: int = Query(default=1, alias="Page", ge=1)) -> dict:
    return _page(state.customers, page)


@app.get("/erp/api/SalesOrders", dependencies=[erp])
def list_orders(
    page: int = Query(default=1, alias="Page", ge=1),
    status: str = Query(default="", alias="Status"),
    customer: str = Query(default="", alias="CustomerNo"),
) -> dict:
    items = [
        order
        for order in state.orders
        if (not status or order["Status"] == status)
        and (not customer or order["CustomerNo"] == customer)
    ]
    return _page(items, page)


@app.get("/erp/api/Stock/{sku}", dependencies=[erp])
def get_stock(sku: str) -> dict:
    if sku.upper() not in state.stock:
        raise HTTPException(404, "MATERIAL NOT FOUND")
    return state.stock[sku.upper()]


# Mail and chat
@app.post("/mail/send", status_code=202, dependencies=[Depends(oauth.bearer("mail"))])
def send_mail(mail: Annotated[dict, Body()], key: Key = None) -> dict:
    def make() -> dict:
        message = {"id": uuid4().hex, **mail}
        state.mails.append(message)
        return {"id": message["id"]}

    return once("mail", key, make)


@app.post("/chat/messages", status_code=201, dependencies=[Depends(oauth.bearer("chat"))])
def post_message(message: Annotated[dict, Body()], key: Key = None) -> dict:
    def make() -> dict:
        saved = {"id": uuid4().hex, **message}
        state.messages.append(saved)
        return {"id": saved["id"]}

    return once("chat", key, make)


# Controls for demos and tests
@app.get("/control")
def overview() -> dict:
    notes = {a["name"]: a["notes"] for a in state.accounts if a["notes"]}
    return {"modes": state.modes, "mails": state.mails, "messages": state.messages, "notes": notes}


@app.put("/control/{system}")
def set_mode(system: str, mode: Annotated[Literal[MODES], Body(embed=True)]) -> dict:
    if system not in SYSTEMS:
        raise HTTPException(404, "No such system")
    state.modes[system] = mode
    return state.modes


@app.post("/control/reset", status_code=204)
def reset_everything() -> None:
    reset()


@app.post("/control/erp/delay")
async def delay_order(number: Annotated[str, Body(embed=True)] = "SO-88063") -> dict:
    """Push an order back and tell subscribers, as an ERP would."""
    order = next((o for o in state.orders if o["OrderNo"] == number), None)
    if order is None:
        raise HTTPException(404, "ORDER NOT FOUND")
    order.update(PromisedDate=german_date(-1), ExpectedDate=german_date(8))
    event = {"EventId": uuid4().hex, "Type": "SalesOrder.Delayed", "OrderNo": number}
    body = json.dumps(event).encode()
    stamp = str(int(time.time()))
    signature = hmac.new(WEBHOOK_SECRET.encode(), f"{stamp}.".encode() + body, hashlib.sha256)
    headers = {
        "content-type": "application/json",
        "x-erp-timestamp": stamp,
        "x-erp-signature": signature.hexdigest(),
    }
    async with httpx.AsyncClient(timeout=10) as client:
        answer = await client.post(WEBHOOK_URL, content=body, headers=headers)
    return {"event": event, "delivered": answer.status_code}


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


# Registered last: its paths start with a variable.
app.include_router(oauth.router)
