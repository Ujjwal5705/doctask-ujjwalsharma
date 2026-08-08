import pytest
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
from typing import TypedDict


class SimState(TypedDict, total=False):
    step_log: list
    should_fail_once: bool
    failed_already: bool


async def step_a(state: dict) -> dict:
    log = state.get("step_log", []) + ["a"]
    return {**state, "step_log": log}


async def step_b_may_fail(state: dict) -> dict:
    """Simulates a node that crashes the process mid-execution on the first attempt.
    In a real kill, the process dies before this node's checkpoint commits, so on
    resume, LangGraph re-executes this node from the last successfully checkpointed
    state (after step_a), not from the very beginning."""
    if state.get("should_fail_once") and not state.get("failed_already"):
        raise RuntimeError("simulated crash mid-step_b")
    log = state.get("step_log", []) + ["b"]
    return {**state, "step_log": log}


async def step_c(state: dict) -> dict:
    log = state.get("step_log", []) + ["c"]
    return {**state, "step_log": log}


def build_test_graph():
    graph = StateGraph(SimState)
    graph.add_node("a", step_a)
    graph.add_node("b", step_b_may_fail)
    graph.add_node("c", step_c)
    graph.set_entry_point("a")
    graph.add_edge("a", "b")
    graph.add_edge("b", "c")
    graph.add_edge("c", END)
    return graph


@pytest.mark.asyncio
async def test_kill_mid_run_resumes_without_repeating_completed_steps():
    checkpointer = MemorySaver()
    compiled = build_test_graph().compile(checkpointer=checkpointer)
    config = {"configurable": {"thread_id": "test-thread-1"}}

    # First attempt: step_b will raise, simulating a process kill mid-stage
    with pytest.raises(RuntimeError, match="simulated crash mid-step_b"):
        await compiled.ainvoke(
            {"should_fail_once": True, "failed_already": False}, config=config
        )

    # Confirm step_a's work was checkpointed before the crash
    state_after_crash = await compiled.aget_state(config)
    assert state_after_crash.values.get("step_log") == [
        "a"
    ], "step_a should be checkpointed even though step_b crashed"

    # Patch the failure flag in place (does NOT re-enter the graph), then resume
    # exactly the way our production /resume endpoint does: ainvoke(None, ...).
    await compiled.aupdate_state(config, {"failed_already": True})
    result = await compiled.ainvoke(None, config=config)

    assert result["step_log"] == [
        "a",
        "b",
        "c",
    ], f"expected step_a to run exactly once and not repeat, got {result['step_log']}"
