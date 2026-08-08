import uuid
import logging
from pathlib import Path
from app.core.db import AsyncSessionLocal
from app.models.db import Run, RunStatus

logger = logging.getLogger("run_trigger")


async def trigger_run_for_new_file(file_path: str):
    """Called by the watcher when a new file lands. Starts a graph run scoped
    to just that document — the graph naturally does 'focused update' work
    because extract_facts/compliance/deliverable only touch that document's
    vendor, and save_deliverable_version no-ops if nothing actually changed."""
    from app.api.runs import (
        get_compiled_graph,
    )  # local import avoids circular import at module load time

    filename = Path(file_path).name
    run_id = str(uuid.uuid4())

    async with AsyncSessionLocal() as session:
        session.add(
            Run(
                id=run_id,
                thread_id=run_id,
                status=RunStatus.RUNNING,
                trigger="watcher",
                current_stage="ingest",
            )
        )
        await session.commit()

    try:
        graph = await get_compiled_graph()
        config = {"configurable": {"thread_id": run_id}}
        initial_state = {
            "run_id": run_id,
            "file_path": file_path,
            "filename": filename,
            "simulated_delay_seconds": 1,
            "retry_count": 0,
        }
        result = await graph.ainvoke(initial_state, config=config)

        async with AsyncSessionLocal() as session:
            run = await session.get(Run, run_id)
            run.status = (
                RunStatus.PAUSED_FOR_REVIEW
                if result.get("route_decision") == "escalate"
                else RunStatus.COMPLETED
            )
            run.current_stage = result.get("route_decision", "unknown")
            await session.commit()

        logger.info(
            f"Watcher-triggered run {run_id} for {filename}: {result.get('route_decision')}"
        )
    except Exception as e:
        logger.error(f"Watcher-triggered run {run_id} for {filename} failed: {e}")
        async with AsyncSessionLocal() as session:
            run = await session.get(Run, run_id)
            run.status = RunStatus.FAILED
            await session.commit()
