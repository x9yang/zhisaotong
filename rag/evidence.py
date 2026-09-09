"""Deterministic evidence assessment for retrieved RAG documents."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Iterable, Sequence


EVIDENCE_LEVELS = frozenset({"high", "partial", "insufficient"})
_GENERIC_BIGRAMS = frozenset({"多久", "怎么", "什么", "如何", "一下", "可以", "是否", "请问"})
_MODEL_PATTERN = re.compile(r"(?:[A-Za-z]+\d+|\d+[A-Za-z]+|型号)")


@dataclass(frozen=True)
class EvidenceAssessment:
    """A safe, display-ready summary of the retrieved evidence."""

    level: str
    score: float
    reason: str
    sources: tuple[str, ...]


def source_labels(docs: Iterable[object], limit: int = 3) -> tuple[str, ...]:
    """Return unique source basenames without exposing internal paths."""
    labels: list[str] = []
    for doc in docs:
        metadata = getattr(doc, "metadata", {}) or {}
        raw_source = str(metadata.get("source") or metadata.get("filepath") or "未知资料")
        label = raw_source.rsplit("/", 1)[-1].rsplit("\\", 1)[-1] or "未知资料"
        if label not in labels:
            labels.append(label)
        if len(labels) >= limit:
            break
    return tuple(labels)


def _normalized(text: str) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", (text or "").lower())


def _query_bigrams(query: str) -> tuple[str, ...]:
    normalized = _normalized(query)
    grams = [normalized[index : index + 2] for index in range(max(0, len(normalized) - 1))]
    return tuple(dict.fromkeys(gram for gram in grams if gram not in _GENERIC_BIGRAMS))


def assess_evidence(query: str, docs: Sequence[object]) -> EvidenceAssessment:
    """Classify retrieval evidence without making an additional model call."""
    sources = source_labels(docs)
    if not docs:
        return EvidenceAssessment("insufficient", 0.0, "no_documents", sources)

    query_grams = _query_bigrams(query)
    context = _normalized(" ".join(str(getattr(doc, "page_content", "")) for doc in docs))
    if not query_grams or not context:
        return EvidenceAssessment("insufficient", 0.0, "no_query_coverage", sources)

    coverage = sum(gram in context for gram in query_grams) / len(query_grams)
    score = round(coverage, 3)
    model_requested = bool(_MODEL_PATTERN.search(query or ""))
    model_covered = not model_requested or bool(_MODEL_PATTERN.search(context))

    if coverage >= 0.15 and model_covered:
        return EvidenceAssessment("high", score, "ngram_coverage", sources)
    if coverage > 0:
        return EvidenceAssessment("partial", min(score, 0.149) if not model_covered else score, "partial_coverage", sources)
    return EvidenceAssessment("insufficient", 0.0, "no_query_coverage", sources)
