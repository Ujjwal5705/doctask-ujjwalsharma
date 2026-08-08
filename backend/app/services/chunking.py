from dataclasses import dataclass


@dataclass
class ChunkSpan:
    text: str
    char_start: int
    char_end: int
    index: int


def chunk_text(
    text: str, chunk_size: int = 1200, overlap: int = 150
) -> list[ChunkSpan]:
    """Simple sliding-window chunker that preserves exact char offsets for citation."""
    chunks = []
    start = 0
    idx = 0
    n = len(text)

    while start < n:
        end = min(start + chunk_size, n)
        # try not to cut mid-sentence: extend to next period within 100 chars if possible
        if end < n:
            lookahead = text.find(". ", end, end + 100)
            if lookahead != -1:
                end = lookahead + 1

        chunk_str = text[start:end]
        if chunk_str.strip():
            chunks.append(
                ChunkSpan(text=chunk_str, char_start=start, char_end=end, index=idx)
            )
            idx += 1

        if end >= n:
            break
        start = end - overlap

    return chunks
