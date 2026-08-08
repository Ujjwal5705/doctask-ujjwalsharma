import json
import uuid
from pathlib import Path
from datetime import datetime

from mcp.server.fastmcp import FastMCP
from sqlalchemy import select

from app.core.db import AsyncSessionLocal
from app.models.db import Run, RunStatus, ReviewItem, ReviewStatus, CostEvent

mcp = FastMCP("vendor-contract-register")


@mcp.tool()
async def upload_document(file_path: str) -> str:
    """Upload a vendor document (contract, amendment, or invoice) by file path and start processing it."""
    from app.api.runs import get_compiled_graph

    filename = Path(file_path).name
    run_id = str(uuid.uuid4())

    async with AsyncSessionLocal() as session:
        session.add(
            Run(
                id=run_id,
                thread_id=run_id,
                status=RunStatus.RUNNING,
                trigger="mcp",
                current_stage="ingest",
            )
        )
        await session.commit()

    graph = await get_compiled_graph()
    config = {"configurable": {"thread_id": run_id}}
    result = await graph.ainvoke(
        {
            "run_id": run_id,
            "file_path": file_path,
            "filename": filename,
            "simulated_delay_seconds": 1,
            "retry_count": 0,
        },
        config=config,
    )

    async with AsyncSessionLocal() as session:
        run = await session.get(Run, run_id)
        run.status = (
            RunStatus.PAUSED_FOR_REVIEW
            if result.get("route_decision") == "escalate"
            else RunStatus.COMPLETED
        )
        run.current_stage = result.get("route_decision", "unknown")
        await session.commit()

    return json.dumps({"run_id": run_id, **result})


@mcp.tool()
async def list_pending_reviews(run_id: str) -> str:
    """List all pending human-review items (conflicts, findings, proposed updates) for a run."""
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(ReviewItem).where(
                ReviewItem.run_id == run_id, ReviewItem.status == ReviewStatus.PENDING
            )
        )
        items = result.scalars().all()
        payload = [
            {"id": i.id, "item_type": i.item_type.value, "payload": i.payload}
            for i in items
        ]
    return json.dumps(payload)


@mcp.tool()
async def approve_item(item_id: str, decided_by: str = "mcp-client") -> str:
    """Approve a pending review item by its id. Required before it takes effect."""
    return await _decide_item(item_id, decided_by, ReviewStatus.APPROVED)


@mcp.tool()
async def reject_item(item_id: str, decided_by: str = "mcp-client") -> str:
    """Reject a pending review item by its id. Rejecting one item never discards any other pending item."""
    return await _decide_item(item_id, decided_by, ReviewStatus.REJECTED)


async def _decide_item(item_id: str, decided_by: str, new_status: ReviewStatus) -> str:
    async with AsyncSessionLocal() as session:
        item = await session.get(ReviewItem, item_id)
        if not item:
            return json.dumps({"error": "item not found"})

        item.status = new_status
        item.decided_by = decided_by
        item.decided_at = datetime.utcnow()

        pending_check = await session.execute(
            select(ReviewItem).where(
                ReviewItem.run_id == item.run_id,
                ReviewItem.status == ReviewStatus.PENDING,
            )
        )
        if not pending_check.scalars().all():
            run = await session.get(Run, item.run_id)
            if run:
                run.status = RunStatus.COMPLETED
                run.current_stage = "reviewed_and_completed"

        await session.commit()
        return json.dumps({"id": item.id, "status": item.status.value})


@mcp.tool()
async def export_register(vendor_id: str) -> str:
    """Export the current vendor contract register (deliverable) for a given vendor id."""
    from app.services.deliverable import build_register_entry

    async with AsyncSessionLocal() as session:
        entry = await build_register_entry(session, vendor_id)
    return json.dumps(entry)


@mcp.tool()
async def get_run_cost(run_id: str) -> str:
    """Get cost/latency breakdown for a run, stage by stage."""
    from app.models.db import StageEvent

    async with AsyncSessionLocal() as session:
        cost_result = await session.execute(
            select(CostEvent).where(CostEvent.run_id == run_id)
        )
        cost_events = cost_result.scalars().all()

        stage_result = await session.execute(
            select(StageEvent)
            .where(StageEvent.run_id == run_id)
            .order_by(StageEvent.timestamp)
        )
        stage_events = stage_result.scalars().all()

    total_cost = sum(e.estimated_cost_usd for e in cost_events)
    total_tokens = sum(e.prompt_tokens + e.completion_tokens for e in cost_events)

    payload = {
        "run_id": run_id,
        "total_estimated_cost_usd": round(total_cost, 6),
        "total_tokens": total_tokens,
        "llm_calls": [
            {
                "stage": e.stage_name,
                "model": e.model,
                "prompt_tokens": e.prompt_tokens,
                "completion_tokens": e.completion_tokens,
                "latency_ms": e.latency_ms,
                "cost_usd": round(e.estimated_cost_usd, 6),
            }
            for e in cost_events
        ],
        "stage_timeline": [
            {
                "stage": e.stage_name,
                "decision": e.decision,
                "at": e.timestamp.isoformat(),
            }
            for e in stage_events
        ],
    }
    return json.dumps(payload)
