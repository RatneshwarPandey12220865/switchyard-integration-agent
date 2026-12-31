"""Webhooks from other systems."""

import json

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.config import get_settings
from app.deps import Asker, Db
from app.models import Event
from app.schemas import EventOut
from app.security import verify_event
from app.services import start_run

router = APIRouter(prefix="/api/events", tags=["events"])


@router.get("")
async def list_events(db: Db, _: Asker) -> list[EventOut]:
    return list(await db.scalars(select(Event).order_by(Event.received_at.desc()).limit(50)))


@router.post("/erp", status_code=202)
async def receive(request: Request, db: Db) -> dict:
    body = await request.body()
    settings, headers = get_settings(), request.headers
    signature = headers.get("x-erp-signature", "")
    if not verify_event(
        settings.webhook_secret, headers.get("x-erp-timestamp", ""), body, signature
    ):
        raise HTTPException(401, "The signature is missing, wrong or too old")
    try:
        payload = json.loads(body)
        event = Event(
            id=payload["EventId"][:80], system="erp", type=payload["Type"][:60], payload=payload
        )
    except (ValueError, KeyError, TypeError) as error:
        raise HTTPException(400, "The event is not in the expected format") from error
    db.add(event)
    try:
        await db.commit()
    except IntegrityError:
        return {"status": "already received"}

    order = str(payload.get("OrderNo", ""))
    # The text becomes part of a question to the agent, so only a real order number gets through.
    valid = order.startswith("SO-") and order[3:].isdigit()
    if settings.react_to_events and event.type == "SalesOrder.Delayed" and valid:
        question = f"Order {order} has just been delayed. Notify the account manager by email."
        run = await start_run(db, question, "ERP event", source="event")
        event.run_id = run.id
        await db.commit()
    return {"status": "accepted"}
