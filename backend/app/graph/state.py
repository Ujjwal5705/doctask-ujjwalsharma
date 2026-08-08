from typing import TypedDict, Optional


class GraphState(TypedDict, total=False):
    run_id: str
    document_id: str
    file_path: str
    filename: str
    doc_type: str
    simulated_delay_seconds: int
    retry_count: int
    route_decision: (
        str  # "proceed" | "retry" | "escalate" | "skip_duplicate" | "completed"
    )
    fact_count: int
    conflict_count: int
    finding_count: int
    deliverable_version: int
