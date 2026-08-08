from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.db import Fact, Finding
from app.services.playbook import PLAYBOOK
from app.services.reconciliation import normalize_value


async def run_compliance_checks(
    session: AsyncSession, vendor_id: str, run_id: str
) -> list[Finding]:
    result = await session.execute(select(Fact).where(Fact.vendor_id == vendor_id))
    facts = result.scalars().all()

    findings = []
    for fact in facts:
        for rule in PLAYBOOK:
            if rule["applies_to_key"] != fact.key:
                continue
            normalized = normalize_value(fact.key, fact.value)
            try:
                passed = rule["check"](normalized)
            except (ValueError, TypeError):
                passed = False  # unparseable value is itself worth flagging

            if not passed:
                finding = Finding(
                    vendor_id=vendor_id,
                    rule_id=rule["rule_id"],
                    rule_description=rule["description"],
                    source_document_id=fact.source_document_id,
                    source_chunk_id=fact.source_chunk_id,
                    severity=rule["severity"],
                    explanation=f"Fact '{fact.key}'={fact.value} fails rule: {rule['description']}",
                    run_id=run_id,
                )
                session.add(finding)
                findings.append(finding)

    await session.flush()
    return findings
