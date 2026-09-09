"""Token and cost estimation helpers."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil
from typing import Any


@dataclass(frozen=True)
class CostEstimate:
    model: str
    operation: str
    input_tokens: int
    output_tokens: int
    cost: float
    currency: str = "CNY"


def estimate_text_tokens(text: Any) -> int:
    """Estimate tokens using a dependency-free character fallback."""
    if text is None:
        return 0
    compact = str(text).strip()
    if not compact:
        return 0
    return max(1, ceil(len(compact) / 4))


def _price_for(pricing: dict | None, model_name: str) -> dict:
    if not pricing:
        return {}
    return pricing.get(model_name, {}) or {}


def estimate_chat_cost(
    model_name: str,
    input_text: Any = "",
    output_text: Any = "",
    operation: str = "unknown",
    pricing: dict | None = None,
    currency: str = "CNY",
    input_tokens: int | None = None,
    output_tokens: int | None = None,
) -> CostEstimate:
    in_tokens = estimate_text_tokens(input_text) if input_tokens is None else max(0, int(input_tokens))
    out_tokens = estimate_text_tokens(output_text) if output_tokens is None else max(0, int(output_tokens))
    price = _price_for(pricing, model_name)
    input_price = float(price.get("input_per_1k", 0) or 0)
    output_price = float(price.get("output_per_1k", 0) or 0)
    cost = (in_tokens / 1000 * input_price) + (out_tokens / 1000 * output_price)
    return CostEstimate(
        model=model_name or "unknown",
        operation=operation,
        input_tokens=in_tokens,
        output_tokens=out_tokens,
        cost=round(cost, 8),
        currency=currency,
    )


def estimate_cache_saving(
    model_name: str,
    input_text: Any = "",
    output_text: Any = "",
    layer: str = "unknown",
    pricing: dict | None = None,
    currency: str = "CNY",
) -> CostEstimate:
    return estimate_chat_cost(
        model_name=model_name,
        input_text=input_text,
        output_text=output_text,
        operation=f"cache_saving:{layer}",
        pricing=pricing,
        currency=currency,
    )
