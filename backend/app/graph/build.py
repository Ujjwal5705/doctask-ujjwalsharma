from langgraph.graph import StateGraph, END
from app.graph.state import GraphState
from app.graph.nodes import (
    ingest_node,
    slow_processing_node,
    confidence_check_node,
    reclassify_node,
    extract_facts_node,
    compliance_node,
    generate_deliverable_node,
)


def route_after_confidence(state: dict) -> str:
    decision = state.get("route_decision")
    if decision == "retry":
        return "reclassify"
    if decision == "escalate":
        return "end_escalated"
    return "extract_facts"


def build_graph() -> StateGraph:
    graph = StateGraph(GraphState)
    graph.add_node("ingest", ingest_node)
    graph.add_node("slow_processing", slow_processing_node)
    graph.add_node("confidence_check", confidence_check_node)
    graph.add_node("reclassify", reclassify_node)
    graph.add_node("extract_facts", extract_facts_node)
    graph.add_node("compliance", compliance_node)
    graph.add_node("generate_deliverable", generate_deliverable_node)

    graph.set_entry_point("ingest")
    graph.add_edge("ingest", "slow_processing")
    graph.add_edge("slow_processing", "confidence_check")
    graph.add_conditional_edges(
        "confidence_check",
        route_after_confidence,
        {
            "reclassify": "reclassify",
            "end_escalated": END,
            "extract_facts": "extract_facts",
        },
    )
    graph.add_edge("reclassify", "confidence_check")
    graph.add_edge("extract_facts", "compliance")
    graph.add_edge("compliance", "generate_deliverable")
    graph.add_edge("generate_deliverable", END)
    return graph
