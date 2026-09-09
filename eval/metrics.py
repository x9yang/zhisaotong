from __future__ import annotations

import re
from typing import Iterable


def normalize_text(text: str) -> str:
    compact = re.sub(r"\s+", "", text or "")
    return compact.lower().replace("-", "")


def normalize_term(term: str) -> str:
    return normalize_text(term)


def contains_any(text: str, terms: Iterable[str]) -> bool:
    normalized = normalize_text(text)
    return any(normalize_term(term) in normalized for term in terms if term)


def keyword_coverage(answer: str, expected_keywords: list[str]) -> float:
    if not expected_keywords:
        return 1.0
    normalized = normalize_text(answer)
    hits = sum(1 for keyword in expected_keywords if normalize_term(keyword) in normalized)
    return hits / len(expected_keywords)


def answer_relevance(answer: str, expected_keywords: list[str]) -> float:
    """Measure answer relevance against the case's expected concepts."""
    return keyword_coverage(answer, expected_keywords)


def source_coverage(answer: str, expected_citations: list[str]) -> float:
    """Measure whether the safe source labels expected by a case are present."""
    if not expected_citations:
        return 1.0
    normalized = normalize_text(answer)
    hits = sum(normalize_term(source) in normalized for source in expected_citations)
    return hits / len(expected_citations)


def faithfulness_proxy(answer: str, forbidden_keywords: list[str], evidence_level: str) -> bool:
    """Conservative, deterministic proxy; it does not replace human fact checking."""
    if hallucination_risk(answer, forbidden_keywords):
        return False
    return evidence_level != "insufficient" or "资料不足" in answer


def retrieval_hit(docs: list[dict], expected_sources: list[str]) -> bool:
    if not expected_sources:
        return True
    haystack_parts = []
    for doc in docs:
        haystack_parts.append(str(doc.get("content", "")))
        metadata = doc.get("metadata", {}) or {}
        haystack_parts.extend(str(value) for value in metadata.values())
    return contains_any("\n".join(haystack_parts), expected_sources)


def hallucination_risk(answer: str, forbidden_keywords: list[str]) -> bool:
    return contains_any(answer, forbidden_keywords)


def ratio(numerator: int | float, denominator: int | float) -> float:
    if not denominator:
        return 0.0
    return float(numerator) / float(denominator)
