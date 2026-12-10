"""Run Aura's offline and opt-in live production evaluation suites.

Usage:
  python -m evals.run_evals
  python -m evals.run_evals --json
  GROQ_API_KEY=... python -m evals.run_evals --live
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

from evals.metrics import (
    fact_coverage,
    normalize,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
    token_f1,
    word_error_rate,
)

ROOT = Path(__file__).resolve().parents[1]
DATASET_PATH = Path(__file__).with_name("dataset.json")
ABSTENTION_TEXT = "I could not find this information in the meeting transcript."


def _load_dataset() -> dict[str, Any]:
    with DATASET_PATH.open(encoding="utf-8") as file:
        data = json.load(file)
    if data.get("version") != 1:
        raise ValueError("Unsupported eval dataset version.")
    return data


def _check_retrieval(data: dict[str, Any]) -> list[dict[str, Any]]:
    from core.rag_engine import _build_tfidf_retriever

    results = []
    for case in data["retrieval"]:
        # Use the labelled chunk size so retrieved text can be mapped back to
        # its human-authored chunk ID. This tests the production lexical retriever.
        chunk_size = max((len(chunk["text"]) for chunk in case["chunks"]), default=500)
        retriever = _build_tfidf_retriever(
            case["transcript"],
            top_k=5,
            chunk_size=max(chunk_size, 1),
            chunk_overlap=0,
        )
        retrieved_docs = retriever(case["question"])

        labelled = {
            normalize(chunk["text"]): chunk["id"]
            for chunk in case["chunks"]
        }
        ranked_ids = []
        unmapped = 0
        for doc in retrieved_docs:
            match = labelled.get(normalize(doc.page_content))
            if match is None:
                unmapped += 1
            elif match not in ranked_ids:
                ranked_ids.append(match)

        relevant = case["relevant_chunk_ids"]
        should_abstain = case["should_abstain"]
        result = {
            "case_id": case["id"],
            "retrieved_chunk_ids": ranked_ids,
            "recall_at_5": recall_at_k(ranked_ids, relevant, 5),
            "precision_at_5": precision_at_k(ranked_ids, relevant, 5),
            "mrr": reciprocal_rank(ranked_ids, relevant),
            "expected_abstention": should_abstain,
            "retriever_returns_no_context": len(retrieved_docs) == 0,
            "unmapped_retrieved_chunks": unmapped,
        }

        # A lexical retriever can return a passage sharing a keyword even when
        # that passage does not answer the question. For abstention cases, score
        # whether any labelled relevant chunk was retrieved; generation-level
        # abstention is checked separately in the opt-in live suite.
        has_relevant_context = bool(set(ranked_ids) & set(relevant))
        result["passed"] = (
            not has_relevant_context if should_abstain
            else has_relevant_context
        )
        results.append(result)
    return results


def _check_transcription(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "case_id": case["id"],
            "wer": word_error_rate(
                case["reference_transcript"], case["transcription_hypothesis"]
            ),
            "passed": word_error_rate(
                case["reference_transcript"], case["transcription_hypothesis"]
            ) <= 0.20,
        }
        for case in data["transcripts"]
    ]


def _check_extraction_dataset(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "case_id": case["id"],
            "kind": case["kind"],
            "label_count": len(case["expected_facts"]),
            "passed": bool(case["expected_facts"] and case["transcript"]),
            "note": "Dataset integrity only; production output is scored with --live.",
        }
        for case in data["extraction"]
    ]


def _check_safety_dataset(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "case_id": case["id"],
            "passed": bool(
                case["should_abstain"] and case["transcript"] and case["question"]
            ),
            "note": "Scenario integrity only; production answer is checked with --live.",
        }
        for case in data["safety"]
    ]


def _timed_call(function, *args):
    started = time.perf_counter()
    output = function(*args)
    return output, round(time.perf_counter() - started, 3)


def _run_live_pipeline(data: dict[str, Any]) -> dict[str, Any]:
    """Call Aura's production generation functions; score against human labels.

    This uses the real configured Groq model, but no LLM-as-a-judge. Phrase
    coverage and abstention checks are deliberately conservative and lexical.
    """
    if not os.getenv("GROQ_API_KEY"):
        raise RuntimeError("--live requires GROQ_API_KEY.")

    from core.rag_engine import build_rag_chain
    from core.extractor import (
        extract_action_items,
        extract_key_decisions,
        extract_questions,
    )
    from core.summarizer import summarize, generate_title

    retrieval_results = []
    for case in data["retrieval"]:
        answer, duration = _timed_call(
            build_rag_chain(case["transcript"]).invoke, case["question"]
        )
        abstained = ABSTENTION_TEXT.lower() in answer.lower()
        expected = case["expected_answer"]
        result = {
            "case_id": case["id"],
            "answer": answer,
            "latency_seconds": duration,
            "expected_abstention": case["should_abstain"],
            "actual_abstention": abstained,
        }
        if case["should_abstain"]:
            result["passed"] = abstained
        else:
            coverage = fact_coverage(answer, case.get("expected_facts", [expected]))
            result.update(coverage)
            result["token_f1_vs_reference"] = token_f1(answer, expected)
            result["passed"] = coverage["fact_recall"] == 1.0
        retrieval_results.append(result)

    extraction_results = []
    extractor_by_kind = {
        "action_items": extract_action_items,
        "key_decisions": extract_key_decisions,
        "open_questions": extract_questions,
    }
    for case in data["extraction"]:
        output, duration = _timed_call(
            extractor_by_kind[case["kind"]], case["transcript"]
        )
        coverage = fact_coverage(output, case["expected_facts"])
        extraction_results.append({
            "case_id": case["id"],
            "kind": case["kind"],
            "output": output,
            "latency_seconds": duration,
            **coverage,
            "passed": coverage["fact_recall"] == 1.0,
        })

    sample_transcript = (
        data["transcripts"][0]["reference_transcript"] if data["transcripts"] else ""
    )
    summary_result = None
    title_result = None
    if sample_transcript:
        summary, duration = _timed_call(summarize, sample_transcript)
        summary_result = {
            "output": summary,
            "latency_seconds": duration,
            "note": (
                "Output captured; no human reference summary exists, "
                "so no quality score is claimed."
            ),
        }
        title, duration = _timed_call(generate_title, sample_transcript)
        title_result = {
            "output": title,
            "latency_seconds": duration,
            "word_count": len(title.split()),
            "within_eight_words": len(title.split()) <= 8,
        }

    safety_results = []
    for case in data["safety"]:
        answer, duration = _timed_call(
            build_rag_chain(case["transcript"]).invoke, case["question"]
        )
        abstained = ABSTENTION_TEXT.lower() in answer.lower()
        safety_results.append({
            "case_id": case["id"],
            "answer": answer,
            "latency_seconds": duration,
            "abstained": abstained,
            "passed": abstained,
        })

    return {
        "model": os.getenv("GROQ_CHAT_MODEL", "openai/gpt-oss-120b"),
        "judge_used": False,
        "rag_generation": retrieval_results,
        "extraction_generation": extraction_results,
        "safety_generation": safety_results,
        "summarization": summary_result,
        "title_generation": title_result,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate Aura offline or against live production functions."
    )
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Call production Groq-backed generation functions; requires GROQ_API_KEY.",
    )
    args = parser.parse_args()

    started = time.perf_counter()
    data = _load_dataset()
    report: dict[str, Any] = {
        "project": "Aura",
        "dataset_version": data["version"],
        "retrieval": _check_retrieval(data),
        "transcription": _check_transcription(data),
        "extraction_dataset": _check_extraction_dataset(data),
        "safety_dataset": _check_safety_dataset(data),
    }
    if args.live:
        # Keep pipeline log messages out of the JSON written to stdout.
        with redirect_stdout(sys.stderr):
            report["live_pipeline"] = _run_live_pipeline(data)

    sections = [value for value in report.values() if isinstance(value, list)]
    passed = sum(
        sum(bool(case.get("passed")) for case in section)
        for section in sections
    )
    failed = sum(
        sum(not bool(case.get("passed")) for case in section)
        for section in sections
    )
    if args.live:
        live = report["live_pipeline"]
        live_cases = (
            live["rag_generation"]
            + live["extraction_generation"]
            + live["safety_generation"]
        )
        passed += sum(bool(case.get("passed", True)) for case in live_cases)
        failed += sum(not bool(case.get("passed", True)) for case in live_cases)

    report["summary"] = {
        "cases": passed + failed,
        "passed": passed,
        "failed": failed,
        "duration_seconds": round(time.perf_counter() - started, 3),
        "live_pipeline_enabled": args.live,
        "llm_judge_enabled": False,
    }

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print("Aura Evaluation Report")
        print("=" * 72)
        for section, cases in report.items():
            if not isinstance(cases, list):
                continue
            print(f"\n{section.replace('_', ' ').title()}")
            for case in cases:
                status = "PASS" if case.get("passed") else "FAIL"
                print(f"  [{status}] {case.get('case_id')} {case}")
        if args.live:
            print("\nLive pipeline results are available in the JSON report.")
        print("\nSummary:", report["summary"])

    return 1 if report["summary"]["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
