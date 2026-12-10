from evals.metrics import (
    exact_match, fact_coverage, precision_at_k, recall_at_k, reciprocal_rank,
    token_f1, word_error_rate,
)


def test_word_error_rate_identical_transcript():
    assert word_error_rate("one two three", "one two three") == 0.0


def test_word_error_rate_substitution():
    assert word_error_rate("one two three", "one too three") == 1 / 3


def test_exact_match_normalizes_case_and_punctuation():
    assert exact_match("Hello, WORLD!", "hello world") == 1.0


def test_token_f1_partial_overlap():
    assert 0.0 < token_f1("Ravi owns onboarding", "Ravi owns customer onboarding") < 1.0


def test_fact_coverage_matches_normalized_phrases():
    result = fact_coverage("Maya will send the revised budget to Finance by Friday.", ["Maya", "revised budget", "Friday", "Ravi"])
    assert result["fact_recall"] == 0.75
    assert result["missing_facts"] == ["Ravi"]


def test_retrieval_metrics():
    ranked = ["a", "b", "c"]
    relevant = {"b", "c"}
    assert recall_at_k(ranked, relevant, 2) == 0.5
    assert precision_at_k(ranked, relevant, 2) == 0.5
    assert reciprocal_rank(ranked, relevant) == 0.5


def test_no_relevant_retrieval_chunks_is_defined():
    assert recall_at_k(["a"], [], 5) == 1.0
    assert reciprocal_rank(["a"], []) == 0.0
