import uuid
import asyncio
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.core.db import AsyncSessionLocal
from app.core.config import settings
from app.models.db import Run, RunStatus, StageEvent
from app.graph.build import build_graph
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

router = APIRouter()

_compiled_graph = None
_checkpointer_ctx = None
_init_lock = asyncio.Lock()


async def get_compiled_graph():
    global _compiled_graph, _checkpointer_ctx
    if _compiled_graph is not None:
        return _compiled_graph

    async with _init_lock:
        # re-check after acquiring the lock: another coroutine may have
        # finished initializing while we were waiting for it
        if _compiled_graph is not None:
            return _compiled_graph

        conn_str = settings.database_url.replace("postgresql+psycopg", "postgresql")
        _checkpointer_ctx = AsyncPostgresSaver.from_conn_string(conn_str)
        checkpointer = await _checkpointer_ctx.__aenter__()
        await checkpointer.setup()
        _compiled_graph = build_graph().compile(checkpointer=checkpointer)

    return _compiled_graph


class StartRunRequest(BaseModel):
    file_path: str
    filename: str
    simulated_delay_seconds: int = 8


async def _finalize(run_id: str, result: dict):
    async with AsyncSessionLocal() as session:
        run = await session.get(Run, run_id)
        run.status = (
            RunStatus.PAUSED_FOR_REVIEW
            if result.get("route_decision") == "escalate"
            else RunStatus.COMPLETED
        )
        run.current_stage = result.get("route_decision", "unknown")
        await session.commit()


@router.post("/runs/start")
async def start_run(req: StartRunRequest):
    run_id = str(uuid.uuid4())
    async with AsyncSessionLocal() as session:
        session.add(
            Run(
                id=run_id,
                thread_id=run_id,
                status=RunStatus.RUNNING,
                trigger="manual",
                current_stage="ingest",
            )
        )
        await session.commit()

    graph = await get_compiled_graph()
    config = {"configurable": {"thread_id": run_id}}
    initial_state = {
        "run_id": run_id,
        "file_path": req.file_path,
        "filename": req.filename,
        "simulated_delay_seconds": req.simulated_delay_seconds,
        "retry_count": 0,
    }

    result = await graph.ainvoke(initial_state, config=config)
    await _finalize(run_id, result)
    return {"run_id": run_id, "result": result}


@router.post("/runs/{run_id}/resume")
async def resume_run(run_id: str):
    async with AsyncSessionLocal() as session:
        run = await session.get(Run, run_id)
        if run is None:
            raise HTTPException(404, "Run not found")

    graph = await get_compiled_graph()
    config = {"configurable": {"thread_id": run_id}}
    result = await graph.ainvoke(
        None, config=config
    )  # None input = resume from last checkpoint
    await _finalize(run_id, result)
    return {"run_id": run_id, "result": result}


@router.get("/runs/{run_id}/events")
async def get_run_events(run_id: str):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(StageEvent)
            .where(StageEvent.run_id == run_id)
            .order_by(StageEvent.timestamp)
        )
        events = result.scalars().all()
    return [
        {
            "stage": e.stage_name,
            "decision": e.decision,
            "detail": e.detail,
            "at": e.timestamp.isoformat(),
        }
        for e in events
    ]


@router.get("/runs/latest")
async def get_latest_run():
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Run).order_by(Run.started_at.desc()).limit(1)
        )
        run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(404, "No runs yet")
    return {
        "run_id": run.id,
        "status": run.status.value,
        "current_stage": run.current_stage,
    }


@router.get("/runs/{run_id}/cost")
async def get_run_cost(run_id: str):
    from app.models.db import CostEvent
    from sqlalchemy import select as sa_select

    async with AsyncSessionLocal() as session:
        cost_result = await session.execute(
            sa_select(CostEvent).where(CostEvent.run_id == run_id)
        )
        cost_events = cost_result.scalars().all()

        stage_result = await session.execute(
            sa_select(StageEvent)
            .where(StageEvent.run_id == run_id)
            .order_by(StageEvent.timestamp)
        )
        stage_events = stage_result.scalars().all()

    total_cost = sum(e.estimated_cost_usd for e in cost_events)
    total_tokens = sum(e.prompt_tokens + e.completion_tokens for e in cost_events)

    stage_timeline = [
        {"stage": e.stage_name, "decision": e.decision, "at": e.timestamp.isoformat()}
        for e in stage_events
    ]

    return {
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
        "stage_timeline": stage_timeline,
    }
