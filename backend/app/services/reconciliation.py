import re
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.db import Fact, Conflict

COMPARABLE_KEYS = {"payment_days", "auto_renewal_notice_days", "monthly_rate_usd"}


def normalize_value(key: str, value: str) -> str:
    """Normalizes values so formatting differences (commas, $ signs, whitespace,
    trailing .00) don't register as false conflicts. Comparison uses this;
    display always uses the original stored value."""
    cleaned = value.strip().replace(",", "").replace("$", "").replace("USD", "").strip()

    if key in {"monthly_rate_usd"}:
        try:
            return f"{float(cleaned):.2f}"
        except ValueError:
            return cleaned

    if key in {"payment_days", "auto_renewal_notice_days"}:
        match = re.search(r"\d+", cleaned)
        return match.group(0) if match else cleaned

    return cleaned


async def detect_conflicts(
    session: AsyncSession, vendor_id: str, run_id: str
) -> list[Conflict]:
    result = await session.execute(
        select(Fact).where(Fact.vendor_id == vendor_id).order_by(Fact.created_at)
    )
    facts = result.scalars().all()

    existing_result = await session.execute(
        select(Conflict).where(Conflict.vendor_id == vendor_id)
    )
    existing_pairs = {
        frozenset({c.fact_a_id, c.fact_b_id}) for c in existing_result.scalars().all()
    }

    conflicts = []
    seen_by_key: dict[str, Fact] = {}

    for fact in facts:
        if fact.key not in COMPARABLE_KEYS:
            continue
        prior = seen_by_key.get(fact.key)
        if prior and prior.source_document_id != fact.source_document_id:
            if normalize_value(fact.key, prior.value) != normalize_value(
                fact.key, fact.value
            ):
                pair = frozenset({prior.id, fact.id})
                if pair not in existing_pairs:
                    conflict = Conflict(
                        vendor_id=vendor_id,
                        fact_a_id=prior.id,
                        fact_b_id=fact.id,
                        description=(
                            f"'{fact.key}' disagrees across documents: "
                            f"{prior.value} (doc {prior.source_document_id}) vs {fact.value} (doc {fact.source_document_id})"
                        ),
                        run_id=run_id,
                    )
                    session.add(conflict)
                    conflicts.append(conflict)
                    existing_pairs.add(pair)
        seen_by_key[fact.key] = fact

    await session.flush()
    return conflicts
