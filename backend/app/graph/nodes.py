import asyncio

from app.core.db import AsyncSessionLocal
from app.services.ingestion import (
    ingest_document,
    DuplicateDocumentError,
    get_or_create_vendor,
)
from app.services.classification import classify_document
from app.models.db import StageEvent, ReviewItem, ReviewItemType, Document, DocumentType


async def ingest_node(state: dict) -> dict:
    async with AsyncSessionLocal() as session:
        with open(state["file_path"], "rb") as f:
            raw_bytes = f.read()

        try:
            doc = await ingest_document(
                session, state["file_path"], state["filename"], raw_bytes
            )
            document_id = doc.id
            doc_type = doc.doc_type.value
            decision = "proceed"
        except DuplicateDocumentError as e:
            document_id = e.existing_id
            doc_type = "unknown"
            decision = "skip_duplicate"

        session.add(
            StageEvent(
                run_id=state["run_id"],
                stage_name="ingest",
                decision=decision,
                detail={"document_id": document_id},
            )
        )
        await session.commit()

    return {**state, "document_id": document_id, "doc_type": doc_type}


async def slow_processing_node(state: dict) -> dict:
    """Stand-in for compute-heavy work (real extraction lands here in Part 5).
    Exists now so we can test kill/resume before extraction logic complicates it."""
    await asyncio.sleep(state.get("simulated_delay_seconds", 8))

    async with AsyncSessionLocal() as session:
        session.add(
            StageEvent(
                run_id=state["run_id"],
                stage_name="slow_processing",
                decision="proceed",
                detail={},
            )
        )
        await session.commit()

    return state


async def confidence_check_node(state: dict) -> dict:
    async with AsyncSessionLocal() as session:
        doc = await session.get(Document, state["document_id"])
        low_confidence = (doc.doc_type == DocumentType.UNKNOWN) or (
            doc.vendor_id is None
        )
        retry_count = state.get("retry_count", 0)

        if low_confidence and retry_count < 1:
            session.add(
                StageEvent(
                    run_id=state["run_id"],
                    stage_name="confidence_check",
                    decision="retry",
                    detail={"reason": "low confidence, retrying classification"},
                )
            )
            await session.commit()
            return {**state, "route_decision": "retry", "retry_count": retry_count + 1}

        if low_confidence:
            session.add(
                ReviewItem(
                    run_id=state["run_id"],
                    item_type=ReviewItemType.FINDING,
                    ref_id=doc.id,
                    payload={
                        "reason": "Could not confidently classify after retry",
                        "document_id": doc.id,
                    },
                )
            )
            session.add(
                StageEvent(
                    run_id=state["run_id"],
                    stage_name="confidence_check",
                    decision="escalate",
                    detail={"document_id": doc.id},
                )
            )
            await session.commit()
            return {**state, "route_decision": "escalate"}

        session.add(
            StageEvent(
                run_id=state["run_id"],
                stage_name="confidence_check",
                decision="proceed",
                detail={"document_id": doc.id},
            )
        )
        await session.commit()
        return {**state, "route_decision": "proceed"}


async def reclassify_node(state: dict) -> dict:
    async with AsyncSessionLocal() as session:
        doc = await session.get(Document, state["document_id"])
        classification = await classify_document(doc.raw_text, run_id=state["run_id"])

        if classification.doc_type in DocumentType._value2member_map_:
            doc.doc_type = DocumentType(classification.doc_type)
        if (
            classification.vendor_name
            and classification.vendor_name.lower() != "unknown"
        ):
            vendor = await get_or_create_vendor(session, classification.vendor_name)
            doc.vendor_id = vendor.id

        session.add(
            StageEvent(
                run_id=state["run_id"],
                stage_name="reclassify",
                decision="proceed",
                detail={"new_doc_type": doc.doc_type.value},
            )
        )
        await session.commit()
    return state


async def extract_facts_node(state: dict) -> dict:
    from app.services.extraction import extract_facts
    from app.services.citation import find_source_chunk
    from app.services.reconciliation import detect_conflicts
    from app.models.db import Fact, Document, ReviewItem, ReviewItemType

    async with AsyncSessionLocal() as session:
        doc = await session.get(Document, state["document_id"])
        extraction = await extract_facts(doc.raw_text, run_id=state["run_id"])

        if extraction.contains_embedded_instructions:
            session.add(
                ReviewItem(
                    run_id=state["run_id"],
                    item_type=ReviewItemType.FINDING,
                    ref_id=doc.id,
                    payload={
                        "reason": "Document contains embedded instruction-like text; treated as data, not followed.",
                        "snippet": extraction.embedded_instruction_snippet,
                        "document_id": doc.id,
                    },
                )
            )
            session.add(
                StageEvent(
                    run_id=state["run_id"],
                    stage_name="extract_facts",
                    decision="flag_injection",
                    detail={"snippet": extraction.embedded_instruction_snippet},
                )
            )

        created_fact_ids = []
        for ef in extraction.facts:
            chunk = await find_source_chunk(session, doc.id, ef.quote_snippet)
            fact = Fact(
                vendor_id=doc.vendor_id,
                source_document_id=doc.id,
                source_chunk_id=chunk.id if chunk else None,
                fact_type=ef.fact_type,
                key=ef.key,
                value=ef.value,
                run_id=state["run_id"],
            )
            session.add(fact)
            await session.flush()
            created_fact_ids.append(fact.id)

        session.add(
            StageEvent(
                run_id=state["run_id"],
                stage_name="extract_facts",
                decision="proceed",
                detail={"fact_count": len(created_fact_ids)},
            )
        )

        conflicts = []
        if doc.vendor_id:
            conflicts = await detect_conflicts(session, doc.vendor_id, state["run_id"])
            for c in conflicts:
                session.add(
                    ReviewItem(
                        run_id=state["run_id"],
                        item_type=ReviewItemType.CONFLICT,
                        ref_id=c.id,
                        payload={"description": c.description},
                    )
                )

        session.add(
            StageEvent(
                run_id=state["run_id"],
                stage_name="reconcile",
                decision="escalate" if conflicts else "proceed",
                detail={"conflict_count": len(conflicts)},
            )
        )
        await session.commit()

    route = "escalate" if conflicts else "completed"
    return {
        **state,
        "route_decision": route,
        "fact_count": len(created_fact_ids),
        "conflict_count": len(conflicts),
    }


async def compliance_node(state: dict) -> dict:
    from app.services.compliance import run_compliance_checks
    from app.models.db import Document, ReviewItem, ReviewItemType

    async with AsyncSessionLocal() as session:
        doc = await session.get(Document, state["document_id"])
        findings = []
        if doc.vendor_id:
            findings = await run_compliance_checks(
                session, doc.vendor_id, state["run_id"]
            )
            for f in findings:
                session.add(
                    ReviewItem(
                        run_id=state["run_id"],
                        item_type=ReviewItemType.FINDING,
                        ref_id=f.id,
                        payload={
                            "rule_id": f.rule_id,
                            "explanation": f.explanation,
                            "severity": f.severity,
                        },
                    )
                )

        session.add(
            StageEvent(
                run_id=state["run_id"],
                stage_name="compliance",
                decision="escalate" if findings else "proceed",
                detail={"finding_count": len(findings)},
            )
        )
        await session.commit()

    return {**state, "finding_count": len(findings)}


async def generate_deliverable_node(state: dict) -> dict:
    from app.services.deliverable import build_register_entry, save_deliverable_version
    from app.models.db import Document, ReviewItem, ReviewItemType

    async with AsyncSessionLocal() as session:
        doc = await session.get(Document, state["document_id"])
        if not doc.vendor_id:
            session.add(
                StageEvent(
                    run_id=state["run_id"],
                    stage_name="generate_deliverable",
                    decision="skip",
                    detail={"reason": "no vendor associated"},
                )
            )
            await session.commit()
            return {**state, "route_decision": "completed"}

        entry = await build_register_entry(session, doc.vendor_id)
        version = await save_deliverable_version(
            session, doc.vendor_id, state["run_id"], entry
        )

        session.add(
            ReviewItem(
                run_id=state["run_id"],
                item_type=ReviewItemType.UPDATE,
                ref_id=version.id,
                payload={
                    "vendor_name": entry["vendor_name"],
                    "version": version.version_number,
                    "terms": entry["terms"],
                },
            )
        )
        session.add(
            StageEvent(
                run_id=state["run_id"],
                stage_name="generate_deliverable",
                decision="proceed",
                detail={
                    "version": version.version_number,
                    "content_hash": version.content_hash,
                },
            )
        )
        await session.commit()

    has_pending_gate = (
        state.get("conflict_count", 0) > 0 or state.get("finding_count", 0) > 0
    )
    route = "escalate" if has_pending_gate else "completed"
    return {
        **state,
        "route_decision": route,
        "deliverable_version": version.version_number,
    }
