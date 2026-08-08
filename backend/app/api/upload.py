import shutil
from pathlib import Path

from fastapi import APIRouter, UploadFile, File, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.services.ingestion import ingest_document, DuplicateDocumentError

router = APIRouter()
UPLOAD_DIR = Path("../data/sample_docs/_uploaded")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


@router.post("/upload")
async def upload_document(
    file: UploadFile = File(...), session: AsyncSession = Depends(get_session)
):
    raw_bytes = await file.read()
    dest_path = UPLOAD_DIR / file.filename
    with open(dest_path, "wb") as f:
        f.write(raw_bytes)

    try:
        doc = await ingest_document(session, str(dest_path), file.filename, raw_bytes)
    except DuplicateDocumentError as e:
        raise HTTPException(
            status_code=409,
            detail=f"Duplicate document, already ingested as {e.existing_id}",
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return {
        "id": doc.id,
        "filename": doc.filename,
        "doc_type": doc.doc_type.value,
        "vendor_id": doc.vendor_id,
        "status": doc.status.value,
    }
