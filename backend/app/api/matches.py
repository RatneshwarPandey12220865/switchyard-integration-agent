from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app import matching
from app.connectors import crm
from app.connectors.errors import ConnectorError
from app.deps import Approver, Asker, Db
from app.models import Match
from app.schemas import MatchIn, MatchOut

router = APIRouter(prefix="/api/matches", tags=["matches"])


async def _accounts() -> list[dict]:
    try:
        found = await crm.find_accounts()
    except ConnectorError as error:
        raise HTTPException(502, str(error)) from error
    return [{"id": account.id, "name": account.name} for account in found]


@router.get("")
async def list_matches(db: Db, _: Asker) -> list[MatchOut]:
    rows = list(await db.scalars(select(Match).order_by(Match.customer_no)))
    if rows:
        return rows
    return await refresh(_)


@router.post("/refresh")
async def refresh(_: Asker) -> list[MatchOut]:
    try:
        return await matching.refresh()
    except ConnectorError as error:
        raise HTTPException(502, str(error)) from error


@router.get("/accounts")
async def accounts(_: Asker) -> list[dict]:
    return await _accounts()


@router.put("/{customer_no}")
async def decide(customer_no: str, body: MatchIn, db: Db, user: Approver) -> MatchOut:
    row = await db.get(Match, customer_no)
    if row is None:
        raise HTTPException(404, "No such customer")
    name = None
    if body.account_id is not None:
        name = next((a["name"] for a in await _accounts() if a["id"] == body.account_id), None)
        if name is None:
            raise HTTPException(422, "No such CRM account")
    row.account_id, row.account_name = body.account_id, name
    row.status = "confirmed" if name else "unmatched"
    row.method, row.decided_by = "Decided by a person", user.email
    row.confidence = 1.0
    await db.commit()
    return row
