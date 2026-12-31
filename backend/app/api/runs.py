from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from app import services
from app.deps import Approver, Asker, Db
from app.models import HttpCall, Run, ToolCall
from app.schemas import (
    AskIn,
    DecisionsIn,
    HttpCallOut,
    RunDetail,
    RunOut,
    ToolCallDetail,
    ToolCallOut,
)

router = APIRouter(prefix="/api/runs", tags=["runs"])


@router.get("")
async def list_runs(
    db: Db, _: Asker, status: str | None = None, limit: int = Query(default=30, ge=1, le=100)
) -> list[RunOut]:
    query = select(Run).order_by(Run.created_at.desc()).limit(limit)
    if status:
        query = query.where(Run.status == status)
    return list(await db.scalars(query))


@router.post("", status_code=201)
async def ask(body: AskIn, db: Db, user: Asker) -> RunOut:
    return await services.start_run(db, body.question, user.email)


async def _detail(db, run_id: str) -> RunDetail:
    run = await db.get(Run, run_id, populate_existing=True)
    if run is None:
        raise HTTPException(404, "No such run")
    query = select(ToolCall).where(ToolCall.run_id == run_id).order_by(ToolCall.position)
    calls = (await db.scalars(query.execution_options(populate_existing=True))).all()
    requests: dict[str, list[HttpCallOut]] = {call.id: [] for call in calls}
    rows = await db.scalars(
        select(HttpCall).where(HttpCall.tool_call_id.in_(requests)).order_by(HttpCall.at)
    )
    for row in rows:
        requests[row.tool_call_id].append(HttpCallOut.model_validate(row))
    return RunDetail(
        **RunOut.model_validate(run).model_dump(),
        tool_calls=[
            ToolCallDetail(
                **ToolCallOut.model_validate(call).model_dump(), requests=requests[call.id]
            )
            for call in calls
        ],
    )


@router.get("/{run_id}")
async def get_run(run_id: str, db: Db, _: Asker) -> RunDetail:
    return await _detail(db, run_id)


@router.post("/{run_id}/decisions")
async def decide(run_id: str, body: DecisionsIn, db: Db, user: Approver) -> RunDetail:
    await services.decide(db, run_id, body.decisions, user.email)
    return await _detail(db, run_id)


@router.post("/{run_id}/cancel")
async def cancel(run_id: str, db: Db, _: Asker) -> RunDetail:
    await services.cancel(db, run_id)
    return await _detail(db, run_id)
