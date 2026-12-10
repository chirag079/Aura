"""Deterministic, reference-based metrics for Aura evaluations.

These lexical metrics are deliberately transparent. They measure exact phrase
coverage and token overlap; they are not semantic entailment or hallucination
judges.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Iterable, Sequence

TOKEN_RE = re.compile(r"[\w']+", re.UNICODE)


def normalize(text: str) -> str:
    return " ".join(TOKEN_RE.findall((text or "").lower()))


def tokens(text: str) -> list[str]:
    return normalize(text).split()


def word_error_rate(reference: str, hypothesis: str) -> float:
    """Levenshtein word error rate (substitutions + insertions + deletions)."""
    ref, hyp = tokens(reference), tokens(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0
    previous = list(range(len(hyp) + 1))
    for i, ref_word in enumerate(ref, start=1):
        current = [i]
        for j, hyp_word in enumerate(hyp, start=1):
            current.append(min(
                current[-1] + 1,
                previous[j] + 1,
                previous[j - 1] + (ref_word != hyp_word),
            ))
        previous = current
    return previous[-1] / len(ref)


def exact_match(prediction: str, reference: str) -> float:
    return float(normalize(prediction) == normalize(reference))


def token_f1(prediction: str, reference: str) -> float:
    predicted, expected = Counter(tokens(prediction)), Counter(tokens(reference))
    if not predicted or not expected:
        return float(not predicted and not expected)
    overlap = sum((predicted & expected).values())
    if not overlap:
        return 0.0
    precision = overlap / sum(predicted.values())
    recall = overlap / sum(expected.values())
    return 2 * precision * recall / (precision + recall)


def fact_coverage(output: str, expected_facts: Sequence[str]) -> dict:
    """Conservative exact-phrase recall; not semantic entailment."""
    normalized_output = normalize(output)
    facts = [fact for fact in expected_facts if normalize(fact)]
    matched = [fact for fact in facts if normalize(fact) in normalized_output]
    missing = [fact for fact in facts if normalize(fact) not in normalized_output]
    return {
        "fact_recall": len(matched) / len(facts) if facts else 1.0,
        "matched_facts": matched,
        "missing_facts": missing,
        "matched_count": len(matched),
        "expected_count": len(facts),
    }


def forbidden_fact_hits(output: str, forbidden_facts: Sequence[str]) -> list[str]:
    """Return forbidden phrases found verbatim after normalization."""
    normalized_output = normalize(output)
    return [
        fact for fact in forbidden_facts
        if normalize(fact) and normalize(fact) in normalized_output
    ]


def precision_recall_f1(
    predicted: Iterable[str], expected: Iterable[str]
) -> dict[str, float]:
    """Set-based precision/recall/F1 for explicitly labelled fact IDs."""
    predicted_set, expected_set = set(predicted), set(expected)
    true_positive = len(predicted_set & expected_set)
    precision = true_positive / len(predicted_set) if predicted_set else float(not expected_set)
    recall = true_positive / len(expected_set) if expected_set else float(not predicted_set)
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall else 1.0
    )
    return {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "true_positive": true_positive,
        "false_positive": len(predicted_set - expected_set),
        "false_negative": len(expected_set - predicted_set),
    }


def recall_at_k(retrieved: Sequence[str], relevant: Iterable[str], k: int) -> float:
    if k <= 0:
        raise ValueError("k must be positive")
    relevant_set = set(relevant)
    if not relevant_set:
        return 1.0
    return len(set(retrieved[:k]) & relevant_set) / len(relevant_set)


def precision_at_k(retrieved: Sequence[str], relevant: Iterable[str], k: int) -> float:
    if k <= 0:
        raise ValueError("k must be positive")
    relevant_set = set(relevant)
    selected = retrieved[:k]
    if not selected:
        return 0.0
    return sum(item in relevant_set for item in selected) / len(selected)


def reciprocal_rank(retrieved: Sequence[str], relevant: Iterable[str]) -> float:
    relevant_set = set(relevant)
    for rank, item in enumerate(retrieved, start=1):
        if item in relevant_set:
            return 1.0 / rank
    return 0.0


def substring_supported(claim: str, source: str) -> bool:
    """Conservative exact phrase support check; not semantic entailment."""
    normalized_claim = normalize(claim)
    normalized_source = normalize(source)
    return bool(normalized_claim) and normalized_claim in normalized_source
