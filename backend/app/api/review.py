from datetime import datetime
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.db import AsyncSessionLocal
from app.models.db import ReviewItem, ReviewStatus, Run, RunStatus

router = APIRouter()


@router.get("/runs/{run_id}/review-items")
async def list_review_items(run_id: str, status: str = "pending"):
    async with AsyncSessionLocal() as session:
        query = select(ReviewItem).where(ReviewItem.run_id == run_id)
        if status != "all":
            query = query.where(ReviewItem.status == ReviewStatus(status.lower()))
        result = await session.execute(query)
        items = result.scalars().all()
        return [
            {
                "id": i.id,
                "item_type": i.item_type.value,
                "ref_id": i.ref_id,
                "payload": i.payload,
                "status": i.status.value,
            }
            for i in items
        ]


class DecisionRequest(BaseModel):
    decided_by: str = "reviewer"


async def _check_run_completion(session: AsyncSession, run_id: str):
    """A run stays PAUSED_FOR_REVIEW until every pending item has a decision."""
    result = await session.execute(
        select(ReviewItem).where(
            ReviewItem.run_id == run_id, ReviewItem.status == ReviewStatus.PENDING
        )
    )
    still_pending = result.scalars().all()
    if not still_pending:
        run = await session.get(Run, run_id)
        if run:
            run.status = RunStatus.COMPLETED
            run.current_stage = "reviewed_and_completed"


@router.post("/review-items/{item_id}/approve")
async def approve_item(item_id: str, req: DecisionRequest):
    async with AsyncSessionLocal() as session:
        item = await session.get(ReviewItem, item_id)
        if not item:
            raise HTTPException(404, "Review item not found")
        item.status = ReviewStatus.APPROVED
        item.decided_by = req.decided_by
        item.decided_at = datetime.utcnow()
        await _check_run_completion(session, item.run_id)
        await session.commit()
        return {"id": item.id, "status": item.status.value}


@router.post("/review-items/{item_id}/reject")
async def reject_item(item_id: str, req: DecisionRequest):
    async with AsyncSessionLocal() as session:
        item = await session.get(ReviewItem, item_id)
        if not item:
            raise HTTPException(404, "Review item not found")
        item.status = ReviewStatus.REJECTED
        item.decided_by = req.decided_by
        item.decided_at = datetime.utcnow()
        # Rejecting this item does nothing to any other item's row — each is decided independently.
        await _check_run_completion(session, item.run_id)
        await session.commit()
        return {"id": item.id, "status": item.status.value}
