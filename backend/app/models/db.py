import uuid
import enum
from datetime import datetime

from sqlalchemy import (
    Column,
    String,
    Text,
    DateTime,
    ForeignKey,
    Integer,
    Float,
    Enum,
    JSON,
    Boolean,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import declarative_base, relationship
from pgvector.sqlalchemy import Vector

Base = declarative_base()


def gen_uuid():
    return str(uuid.uuid4())


# ---------- Enums ----------


class DocumentType(str, enum.Enum):
    CONTRACT = "contract"
    AMENDMENT = "amendment"
    INVOICE = "invoice"
    UNKNOWN = "unknown"


class DocumentStatus(str, enum.Enum):
    PENDING = "pending"
    CLASSIFIED = "classified"
    EXTRACTED = "extracted"
    FAILED = "failed"


class RunStatus(str, enum.Enum):
    RUNNING = "running"
    PAUSED_FOR_REVIEW = "paused_for_review"
    COMPLETED = "completed"
    FAILED = "failed"


class ReviewItemType(str, enum.Enum):
    CONFLICT = "conflict"
    FINDING = "finding"
    UPDATE = "update"


class ReviewStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


# ---------- Core tables ----------


class Vendor(Base):
    __tablename__ = "vendors"
    id = Column(String, primary_key=True, default=gen_uuid)
    name = Column(String, nullable=False, unique=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    documents = relationship("Document", back_populates="vendor")


class Document(Base):
    __tablename__ = "documents"
    id = Column(String, primary_key=True, default=gen_uuid)
    vendor_id = Column(String, ForeignKey("vendors.id"), nullable=True)
    filename = Column(String, nullable=False)
    file_path = Column(String, nullable=False)
    doc_type = Column(Enum(DocumentType), default=DocumentType.UNKNOWN)
    status = Column(Enum(DocumentStatus), default=DocumentStatus.PENDING)
    content_hash = Column(String, nullable=False)  # for idempotency / dedup
    ingested_at = Column(DateTime, default=datetime.utcnow)
    raw_text = Column(Text, nullable=True)

    vendor = relationship("Vendor", back_populates="documents")
    chunks = relationship(
        "Chunk", back_populates="document", cascade="all, delete-orphan"
    )
    facts = relationship("Fact", back_populates="source_document")

    __table_args__ = (
        UniqueConstraint("content_hash", name="uq_document_content_hash"),
    )


class Chunk(Base):
    """A retrievable slice of a document, with its source span, for citation."""

    __tablename__ = "chunks"
    id = Column(String, primary_key=True, default=gen_uuid)
    document_id = Column(String, ForeignKey("documents.id"), nullable=False)
    chunk_index = Column(Integer, nullable=False)
    text = Column(Text, nullable=False)
    char_start = Column(Integer, nullable=False)
    char_end = Column(Integer, nullable=False)
    embedding = Column(Vector(384), nullable=True)  # matches all-MiniLM-L6-v2 dim

    document = relationship("Document", back_populates="chunks")


class Fact(Base):
    """An extracted, atomic claim, always traceable to a chunk."""

    __tablename__ = "facts"
    id = Column(String, primary_key=True, default=gen_uuid)
    vendor_id = Column(String, ForeignKey("vendors.id"), nullable=False)
    source_document_id = Column(String, ForeignKey("documents.id"), nullable=False)
    source_chunk_id = Column(String, ForeignKey("chunks.id"), nullable=False)
    fact_type = Column(
        String, nullable=False
    )  # e.g. "payment_terms", "renewal_clause", "invoice_amount"
    key = Column(String, nullable=False)
    value = Column(String, nullable=False)
    effective_date = Column(
        DateTime, nullable=True
    )  # when this fact takes effect (for amendments)
    superseded_by_fact_id = Column(String, ForeignKey("facts.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    run_id = Column(String, ForeignKey("runs.id"), nullable=True)

    source_document = relationship(
        "Document", back_populates="facts", foreign_keys=[source_document_id]
    )


class Conflict(Base):
    """Two facts that disagree; a human resolves which (if either) stands."""

    __tablename__ = "conflicts"
    id = Column(String, primary_key=True, default=gen_uuid)
    vendor_id = Column(String, ForeignKey("vendors.id"), nullable=False)
    fact_a_id = Column(String, ForeignKey("facts.id"), nullable=False)
    fact_b_id = Column(String, ForeignKey("facts.id"), nullable=False)
    description = Column(Text, nullable=False)
    detected_at = Column(DateTime, default=datetime.utcnow)
    run_id = Column(String, ForeignKey("runs.id"), nullable=True)


class Finding(Base):
    """A compliance-playbook violation, always traceable to a source span."""

    __tablename__ = "findings"
    id = Column(String, primary_key=True, default=gen_uuid)
    vendor_id = Column(String, ForeignKey("vendors.id"), nullable=False)
    rule_id = Column(String, nullable=False)
    rule_description = Column(Text, nullable=False)
    source_document_id = Column(String, ForeignKey("documents.id"), nullable=False)
    source_chunk_id = Column(String, ForeignKey("chunks.id"), nullable=False)
    severity = Column(String, nullable=False, default="medium")
    explanation = Column(Text, nullable=False)
    detected_at = Column(DateTime, default=datetime.utcnow)
    run_id = Column(String, ForeignKey("runs.id"), nullable=True)


class ReviewItem(Base):
    """Unified human-gate queue: conflicts, findings, and proposed deliverable updates."""

    __tablename__ = "review_items"
    id = Column(String, primary_key=True, default=gen_uuid)
    run_id = Column(String, ForeignKey("runs.id"), nullable=False)
    item_type = Column(Enum(ReviewItemType), nullable=False)
    ref_id = Column(
        String, nullable=False
    )  # points to conflicts.id / findings.id / a proposed update's id
    payload = Column(
        JSON, nullable=False
    )  # human-readable proposed change, for display
    status = Column(Enum(ReviewStatus), default=ReviewStatus.PENDING)
    decided_by = Column(String, nullable=True)
    decided_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class Run(Base):
    """One execution of the graph — the unit of resumability and concurrency."""

    __tablename__ = "runs"
    id = Column(String, primary_key=True, default=gen_uuid)
    vendor_id = Column(String, ForeignKey("vendors.id"), nullable=True)
    thread_id = Column(
        String, nullable=False, unique=True
    )  # LangGraph checkpoint thread
    status = Column(Enum(RunStatus), default=RunStatus.RUNNING)
    trigger = Column(String, nullable=False)  # "manual" | "watcher" | "mcp"
    started_at = Column(DateTime, default=datetime.utcnow)
    finished_at = Column(DateTime, nullable=True)
    current_stage = Column(String, nullable=True)


class StageEvent(Base):
    """Audit trail: every stage transition, for 'what changed, when, because of which source'."""

    __tablename__ = "stage_events"
    id = Column(String, primary_key=True, default=gen_uuid)
    run_id = Column(String, ForeignKey("runs.id"), nullable=False)
    stage_name = Column(String, nullable=False)
    decision = Column(
        String, nullable=False
    )  # "proceed" | "retry" | "skip" | "escalate"
    detail = Column(JSON, nullable=True)
    timestamp = Column(DateTime, default=datetime.utcnow)


class CostEvent(Base):
    """Per-call cost/latency log, so a run can report what it spent, stage by stage."""

    __tablename__ = "cost_events"
    id = Column(String, primary_key=True, default=gen_uuid)
    run_id = Column(String, ForeignKey("runs.id"), nullable=False)
    stage_name = Column(String, nullable=False)
    model = Column(String, nullable=False)
    prompt_tokens = Column(Integer, default=0)
    completion_tokens = Column(Integer, default=0)
    latency_ms = Column(Integer, default=0)
    estimated_cost_usd = Column(Float, default=0.0)
    timestamp = Column(DateTime, default=datetime.utcnow)


class DeliverableVersion(Base):
    """Snapshot of the register per vendor, so we can prove 'unaffected parts stayed identical'."""

    __tablename__ = "deliverable_versions"
    id = Column(String, primary_key=True, default=gen_uuid)
    vendor_id = Column(String, ForeignKey("vendors.id"), nullable=False)
    run_id = Column(String, ForeignKey("runs.id"), nullable=False)
    version_number = Column(Integer, nullable=False)
    content_json = Column(JSON, nullable=False)  # the full register row(s)
    content_hash = Column(
        String, nullable=False
    )  # for byte-identical proof of "unaffected parts unchanged"
    change_summary = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
