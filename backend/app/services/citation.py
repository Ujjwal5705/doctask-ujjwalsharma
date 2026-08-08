from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.db import Chunk


async def find_source_chunk(
    session: AsyncSession, document_id: str, snippet: str
) -> Chunk | None:
    """Finds the chunk containing the snippet. Falls back to the first chunk if no exact match
    (LLM snippets can have minor whitespace/punctuation drift from the source)."""
    result = await session.execute(
        select(Chunk)
        .where(Chunk.document_id == document_id)
        .order_by(Chunk.chunk_index)
    )
    chunks = result.scalars().all()

    normalized_snippet = " ".join(snippet.split()).lower()
    for chunk in chunks:
        normalized_chunk = " ".join(chunk.text.split()).lower()
        if normalized_snippet and normalized_snippet in normalized_chunk:
            return chunk

    # fallback: fuzzy — try just the first few words
    if normalized_snippet:
        head = " ".join(normalized_snippet.split()[:5])
        for chunk in chunks:
            if head in " ".join(chunk.text.split()).lower():
                return chunk

    return chunks[0] if chunks else None
