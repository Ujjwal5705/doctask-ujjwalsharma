import asyncio
import pytest
from app.services.ingestion import ingest_document, DuplicateDocumentError


@pytest.mark.asyncio
async def test_duplicate_upload_raises_not_crashes(db_session, tmp_path):
    content = b"INVOICE\nVendor: Test Co\nPayment Terms: Net 30\nAmount Due: $500.00"
    file_path = tmp_path / "doc.txt"
    file_path.write_bytes(content)

    doc1 = await ingest_document(db_session, str(file_path), "doc.txt", content)
    assert doc1.id is not None

    with pytest.raises(DuplicateDocumentError) as exc_info:
        await ingest_document(db_session, str(file_path), "doc.txt", content)

    assert exc_info.value.existing_id == doc1.id


@pytest.mark.asyncio
async def test_concurrent_identical_uploads_produce_exactly_one_document(tmp_path):
    """Reproduces the same race as the manual curl test: two coroutines racing
    ingest_document with identical content must converge to exactly one document row,
    never crash, never duplicate."""
    from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
    from sqlalchemy import text, select
    from app.models.db import Base, Document

    from tests.conftest import TEST_DATABASE_URL

    engine = create_async_engine(TEST_DATABASE_URL)
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

    content = b"INVOICE\nVendor: Race Co\nPayment Terms: Net 30\nAmount Due: $999.00"
    file_path = tmp_path / "race.txt"
    file_path.write_bytes(content)

    async def do_ingest():
        async with SessionLocal() as session:
            try:
                doc = await ingest_document(
                    session, str(file_path), "race.txt", content
                )
                return doc.id
            except DuplicateDocumentError as e:
                return e.existing_id

    results = await asyncio.gather(do_ingest(), do_ingest())

    assert (
        results[0] == results[1]
    ), "both concurrent uploads must resolve to the same document id"

    async with SessionLocal() as session:
        result = await session.execute(
            select(Document).where(Document.filename == "race.txt")
        )
        rows = result.scalars().all()
        assert len(rows) == 1, f"expected exactly 1 document row, found {len(rows)}"

    await engine.dispose()
