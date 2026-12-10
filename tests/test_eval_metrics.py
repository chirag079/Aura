from evals.metrics import (
    exact_match,
    fact_coverage,
    forbidden_fact_hits,
    precision_at_k,
    precision_recall_f1,
    recall_at_k,
    reciprocal_rank,
    token_f1,
    word_error_rate,
)
from evals.run_evals import _check_dataset_integrity, _load_dataset


def test_word_error_rate_identical_and_substitution():
    assert word_error_rate("one two three", "one two three") == 0.0
    assert word_error_rate("one two three", "one too three") == 1 / 3


def test_exact_match_normalizes_case_and_punctuation():
    assert exact_match("Hello, WORLD!", "hello world") == 1.0


def test_token_f1_partial_overlap():
    assert 0.0 < token_f1("Ravi owns onboarding", "Ravi owns customer onboarding") < 1.0


def test_fact_coverage_reports_missing_phrases():
    result = fact_coverage(
        "Maya will send the revised budget to Finance by Friday.",
        ["Maya", "revised budget", "Friday", "Ravi"],
    )
    assert result["fact_recall"] == 0.75
    assert result["missing_facts"] == ["Ravi"]


def test_forbidden_facts_are_detected():
    assert forbidden_fact_hits(
        "Legal approved the vendor agreement.", ["Legal approved the vendor agreement"]
    ) == ["Legal approved the vendor agreement"]
    assert forbidden_fact_hits("Legal has not approved it.", ["Maya owns finance"]) == []


def test_set_precision_recall_f1():
    result = precision_recall_f1(["a", "b", "extra"], ["a", "b", "c"])
    assert result == {
        "precision": 2 / 3, "recall": 2 / 3, "f1": 2 / 3,
        "true_positive": 2, "false_positive": 1, "false_negative": 1,
    }


def test_retrieval_metrics():
    ranked, relevant = ["a", "b", "c"], {"b", "c"}
    assert recall_at_k(ranked, relevant, 2) == 0.5
    assert precision_at_k(ranked, relevant, 2) == 0.5
    assert reciprocal_rank(ranked, relevant) == 0.5


def test_retrieval_metrics_validate_k():
    import pytest
    with pytest.raises(ValueError):
        precision_at_k(["a"], ["a"], 0)
    with pytest.raises(ValueError):
        recall_at_k(["a"], ["a"], -1)


def test_unmapped_retrieval_chunks_reduce_precision():
    assert precision_at_k(["relevant", "__unmapped_1"], {"relevant"}, 5) == 0.5


def test_no_relevant_retrieval_chunks_are_defined():
    assert recall_at_k(["a"], [], 5) == 1.0
    assert reciprocal_rank(["a"], []) == 0.0


def test_expanded_dataset_has_all_required_sections_and_labels():
    data = _load_dataset()
    assert data["version"] == 2
    assert len(data["retrieval"]) >= 10
    assert len(data["extraction"]) >= 4
    assert len(data["safety"]) >= 4
    assert data["summarization"]["expected_facts"]
    assert data["title"]["max_words"] == 8


def test_dataset_integrity_checks():
    data = _load_dataset()
    results = _check_dataset_integrity(data)
    assert all(case["passed"] for case in results["extraction_dataset"])
    assert all(case["passed"] for case in results["safety_dataset"])
