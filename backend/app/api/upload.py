import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, UploadFile, File, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session, AsyncSessionLocal
from app.services.ingestion import ingest_document, DuplicateDocumentError
from app.models.db import Run, RunStatus

router = APIRouter()
UPLOAD_DIR = Path("../data/sample_docs/_uploaded")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


@router.post("/upload")
async def upload_document(file: UploadFile = File(...)):
    """Uploads a document and runs it through the FULL pipeline (classify, extract,
    reconcile, compliance, deliverable) — not just classification. This matches
    the brief's minimum contract: upload must be a complete, meaningful operation,
    not a partial one that silently stops short."""
    from app.graph.build import build_graph
    from app.api.runs import get_compiled_graph

    raw_bytes = await file.read()
    dest_path = UPLOAD_DIR / file.filename
    with open(dest_path, "wb") as f:
        f.write(raw_bytes)

    run_id = str(uuid.uuid4())
    async with AsyncSessionLocal() as session:
        session.add(
            Run(
                id=run_id,
                thread_id=run_id,
                status=RunStatus.RUNNING,
                trigger="upload",
                current_stage="ingest",
            )
        )
        await session.commit()

    graph = await get_compiled_graph()
    config = {"configurable": {"thread_id": run_id}}
    initial_state = {
        "run_id": run_id,
        "file_path": str(dest_path),
        "filename": file.filename,
        "simulated_delay_seconds": 1,
        "retry_count": 0,
    }

    try:
        result = await graph.ainvoke(initial_state, config=config)
    except Exception as e:
        async with AsyncSessionLocal() as session:
            run = await session.get(Run, run_id)
            run.status = RunStatus.FAILED
            await session.commit()
        raise HTTPException(status_code=500, detail=f"Processing failed: {e}")

    async with AsyncSessionLocal() as session:
        run = await session.get(Run, run_id)
        run.status = (
            RunStatus.PAUSED_FOR_REVIEW
            if result.get("route_decision") == "escalate"
            else RunStatus.COMPLETED
        )
        run.current_stage = result.get("route_decision", "unknown")
        await session.commit()

    return {"run_id": run_id, **result}
