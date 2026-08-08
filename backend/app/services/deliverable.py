import hashlib
import json
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.db import Fact, Vendor, Conflict, DeliverableVersion, ReviewStatus


async def build_register_entry(session: AsyncSession, vendor_id: str) -> dict:
    """Builds one vendor's register row from facts. Any KEY that has an unresolved
    conflict anywhere is omitted entirely — not just the specific fact rows involved —
    so a disputed field never shows a value, even if a newer, non-conflicting fact
    for that same key happens to exist."""
    vendor = await session.get(Vendor, vendor_id)

    conflicted_result = await session.execute(
        select(Conflict).where(Conflict.vendor_id == vendor_id)
    )
    conflicts = conflicted_result.scalars().all()
    conflicted_fact_ids = set()
    for c in conflicts:
        conflicted_fact_ids.add(c.fact_a_id)
        conflicted_fact_ids.add(c.fact_b_id)

    facts_result = await session.execute(
        select(Fact).where(Fact.vendor_id == vendor_id).order_by(Fact.created_at)
    )
    facts = facts_result.scalars().all()
    facts_by_id = {f.id: f for f in facts}

    disputed_keys = {
        facts_by_id[fid].key for fid in conflicted_fact_ids if fid in facts_by_id
    }

    terms = {}
    citations = {}
    for fact in facts:
        if fact.key in disputed_keys:
            continue
        terms[fact.key] = fact.value
        citations[fact.key] = {
            "source_document_id": fact.source_document_id,
            "source_chunk_id": fact.source_chunk_id,
        }

    unresolved_conflicts = [
        {"description": c.description, "conflict_id": c.id} for c in conflicts
    ]

    return {
        "vendor_id": vendor_id,
        "vendor_name": vendor.name,
        "terms": terms,
        "citations": citations,
        "unresolved_conflicts": unresolved_conflicts,
        "note": (
            "Fields involved in unresolved conflicts are omitted pending human review."
            if unresolved_conflicts
            else None
        ),
    }


def content_hash(entry: dict) -> str:
    stable = json.dumps(entry, sort_keys=True)
    return hashlib.sha256(stable.encode()).hexdigest()


async def save_deliverable_version(
    session: AsyncSession, vendor_id: str, run_id: str, entry: dict
) -> DeliverableVersion:
    prior_result = await session.execute(
        select(DeliverableVersion)
        .where(DeliverableVersion.vendor_id == vendor_id)
        .order_by(DeliverableVersion.version_number.desc())
        .limit(1)
    )
    prior = prior_result.scalar_one_or_none()
    new_hash = content_hash(entry)

    if prior and prior.content_hash == new_hash:
        return prior  # genuinely unchanged — do not create a redundant version, prove idempotency

    version_number = (prior.version_number + 1) if prior else 1
    version = DeliverableVersion(
        vendor_id=vendor_id,
        run_id=run_id,
        version_number=version_number,
        content_json=entry,
        content_hash=new_hash,
        change_summary=f"Updated to v{version_number}" if prior else "Initial version",
    )
    session.add(version)
    await session.flush()
    return version
