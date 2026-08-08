"""Approximate Groq pricing per model, USD per 1M tokens. Update as needed —
this is a best-effort estimate for a 'what did this run cost' report, not a
billing-grade reconciliation against Groq's actual invoice."""

PRICING_PER_MILLION_TOKENS = {
    "llama-3.3-70b-versatile": {"input": 0.59, "output": 0.79},
}

DEFAULT_PRICE = {"input": 0.59, "output": 0.79}


def estimate_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    price = PRICING_PER_MILLION_TOKENS.get(model, DEFAULT_PRICE)
    return (prompt_tokens / 1_000_000) * price["input"] + (
        completion_tokens / 1_000_000
    ) * price["output"]
