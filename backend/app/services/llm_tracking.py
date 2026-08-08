import time
from app.core.db import AsyncSessionLocal
from app.models.db import CostEvent
from app.services.pricing import estimate_cost_usd
from app.core.config import settings


async def log_llm_call(
    run_id: str, stage_name: str, start_time: float, response, model: str = None
):
    """Call this right after any structured-output LLM invocation. `response` should
    be the raw AIMessage (before .with_structured_output parsing strips metadata) —
    but since we use with_structured_output, we instead accept token counts directly.
    See call sites for how usage metadata is captured."""
    latency_ms = int((time.time() - start_time) * 1000)
    model = model or settings.groq_model

    prompt_tokens = 0
    completion_tokens = 0
    usage = getattr(response, "usage_metadata", None)
    if usage:
        prompt_tokens = usage.get("input_tokens", 0)
        completion_tokens = usage.get("output_tokens", 0)

    cost = estimate_cost_usd(model, prompt_tokens, completion_tokens)

    if run_id:
        async with AsyncSessionLocal() as session:
            session.add(
                CostEvent(
                    run_id=run_id,
                    stage_name=stage_name,
                    model=model,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    latency_ms=latency_ms,
                    estimated_cost_usd=cost,
                )
            )
            await session.commit()
