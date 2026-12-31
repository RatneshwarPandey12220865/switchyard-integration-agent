from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Run, ToolCall, now
from app.queue import dispatch
from app.schemas import Decision


async def start_run(
    db: AsyncSession, question: str, started_by: str, source: str = "person"
) -> Run:
    run = Run(question=question.strip(), started_by=started_by, source=source)
    db.add(run)
    await db.commit()
    await dispatch(run.id)
    return run


async def decide(db: AsyncSession, run_id: str, decisions: list[Decision], email: str) -> None:
    """Record decisions. The run continues once none of its actions is waiting."""
    run = await db.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "No such run")
    if run.status != "waiting":
        raise HTTPException(409, "This run is not waiting for a decision")
    for decision in decisions:
        row = await db.get(ToolCall, decision.tool_call_id)
        if row is None or row.run_id != run_id:
            raise HTTPException(404, "No such action in this run")
        arguments = row.arguments
        if decision.approve and decision.arguments is not None:
            if set(decision.arguments) != set(row.arguments) or not all(
                isinstance(value, str) and value.strip() for value in decision.arguments.values()
            ):
                raise HTTPException(422, "Every field of the action needs a value")
            arguments = decision.arguments
        changed = await db.execute(
            update(ToolCall)
            .where(ToolCall.id == row.id, ToolCall.status == "proposed")
            .values(
                status="approved" if decision.approve else "rejected",
                arguments=arguments,
                edited=arguments != row.arguments,
                note=decision.note.strip(),
                decided_by=email,
                decided_at=now(),
            )
        )
        if not changed.rowcount:
            await db.rollback()
            raise HTTPException(409, "Someone has already decided on one of these actions")
    left = await db.scalar(
        select(ToolCall.id).where(ToolCall.run_id == run_id, ToolCall.status == "proposed").limit(1)
    )
    resumed = 0
    if left is None:
        resumed = (
            await db.execute(
                update(Run).where(Run.id == run_id, Run.status == "waiting").values(status="queued")
            )
        ).rowcount
    await db.commit()
    if resumed:
        await dispatch(run_id)


async def cancel(db: AsyncSession, run_id: str) -> None:
    changed = await db.execute(
        update(Run)
        .where(Run.id == run_id, Run.status.in_(["queued", "running", "waiting"]))
        .values(status="cancelled", finished_at=now())
    )
    if not changed.rowcount:
        raise HTTPException(409, "This run has already finished")
    await db.execute(
        update(ToolCall)
        .where(ToolCall.run_id == run_id, ToolCall.status.in_(["proposed", "approved"]))
        .values(status="rejected", note="The run was cancelled", decided_at=now())
    )
    await db.commit()
