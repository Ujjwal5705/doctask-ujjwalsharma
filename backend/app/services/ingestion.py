from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.db import Document, Chunk, Vendor, DocumentType, DocumentStatus
from app.services.text_extraction import extract_text, compute_hash
from app.services.chunking import chunk_text
from app.services.embeddings import embed_texts
from app.services.classification import classify_document

from sqlalchemy.exc import IntegrityError


class DuplicateDocumentError(Exception):
    def __init__(self, existing_id: str):
        self.existing_id = existing_id
        super().__init__(f"Document already ingested as {existing_id}")


async def get_or_create_vendor(session: AsyncSession, name: str) -> Vendor:
    result = await session.execute(select(Vendor).where(Vendor.name == name))
    vendor = result.scalar_one_or_none()
    if vendor:
        return vendor
    vendor = Vendor(name=name)
    session.add(vendor)
    await session.flush()
    return vendor


async def ingest_document(
    session: AsyncSession, file_path: str, filename: str, raw_bytes: bytes
) -> Document:
    content_hash = compute_hash(raw_bytes)

    existing = await session.execute(
        select(Document).where(Document.content_hash == content_hash)
    )
    existing_doc = existing.scalar_one_or_none()
    if existing_doc:
        raise DuplicateDocumentError(existing_doc.id)

    text = extract_text(file_path)

    doc = Document(
        filename=filename,
        file_path=file_path,
        content_hash=content_hash,
        raw_text=text,
        status=DocumentStatus.PENDING,
    )
    session.add(doc)

    try:
        await session.flush()
    except IntegrityError:
        # Lost a race: another concurrent request inserted the same content_hash
        # between our pre-check and our insert. The DB constraint is the real
        # source of truth here — fall back to it instead of trusting the pre-check.
        await session.rollback()
        existing = await session.execute(
            select(Document).where(Document.content_hash == content_hash)
        )
        existing_doc = existing.scalar_one_or_none()
        if existing_doc:
            raise DuplicateDocumentError(existing_doc.id)
        raise  # genuinely unexpected — re-raise

    spans = chunk_text(text)
    if spans:
        embeddings = embed_texts([s.text for s in spans])
        for span, emb in zip(spans, embeddings):
            session.add(
                Chunk(
                    document_id=doc.id,
                    chunk_index=span.index,
                    text=span.text,
                    char_start=span.char_start,
                    char_end=span.char_end,
                    embedding=emb,
                )
            )

    classification = await classify_document(text)
    doc.doc_type = (
        DocumentType(classification.doc_type)
        if classification.doc_type in DocumentType._value2member_map_
        else DocumentType.UNKNOWN
    )
    doc.status = DocumentStatus.CLASSIFIED

    if classification.vendor_name and classification.vendor_name.lower() != "unknown":
        vendor = await get_or_create_vendor(session, classification.vendor_name)
        doc.vendor_id = vendor.id

    await session.commit()
    await session.refresh(doc)
    return doc
