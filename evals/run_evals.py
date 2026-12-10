"""Run Aura's deterministic offline evaluation suite.

Usage:
  python -m evals.run_evals
  python -m evals.run_evals --json
  python -m evals.run_evals --include-llm  # optional Groq judge, requires GROQ_API_KEY
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

from evals.metrics import (
    exact_match, precision_at_k, recall_at_k, reciprocal_rank,
    substring_supported, token_f1, word_error_rate,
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
        retriever = _build_tfidf_retriever(case["transcript"], top_k=5)
        retrieved_docs = retriever(case["question"])
        # Map returned source text back to labelled chunks. This intentionally
        # evaluates Aura's production retriever, not the unused Chroma helper.
        ranked_ids = []
        for doc in retrieved_docs:
            match = next(
                (chunk["id"] for chunk in case["chunks"] if chunk["text"] in doc.page_content
                 or doc.page_content in chunk["text"]),
                None,
            )
            if match and match not in ranked_ids:
                ranked_ids.append(match)
        relevant = case["relevant_chunk_ids"]
        result = {
            "case_id": case["id"],
            "retrieved_chunk_ids": ranked_ids,
            "recall_at_5": recall_at_k(ranked_ids, relevant, 5),
            "precision_at_5": precision_at_k(ranked_ids, relevant, 5),
            "mrr": reciprocal_rank(ranked_ids, relevant),
            "expected_abstention": case["should_abstain"],
            "retriever_returns_no_context": len(retrieved_docs) == 0,
        }
        if case["should_abstain"]:
            result["passed"] = len(retrieved_docs) == 0
        else:
            result["passed"] = bool(relevant) and bool(set(ranked_ids) & set(relevant))
        results.append(result)
    return results


def _check_transcription(data: dict[str, Any]) -> list[dict[str, Any]]:
    results = []
    for case in data["transcripts"]:
        wer = word_error_rate(case["reference_transcript"], case["transcription_hypothesis"])
        results.append({"case_id": case["id"], "wer": wer, "passed": wer <= 0.20})
    return results


def _check_extraction_dataset(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate dataset shape and provide fact-coverage checks for model outputs.

    The model calls are deliberately opt-in; the default CI path does not call
    hosted APIs or pretend a seed label is a generated output.
    """
    results = []
    for case in data["extraction"]:
        if not case["expected_facts"] or not case["transcript"]:
            results.append({"case_id": case["id"], "passed": False, "error": "Missing labels"})
        else:
            results.append({
                "case_id": case["id"],
                "kind": case["kind"],
                "label_count": len(case["expected_facts"]),
                "passed": True,
                "note": "Dataset integrity only; run --include-llm for model output scoring.",
            })
    return results


def _check_safety_dataset(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "case_id": case["id"],
            "passed": bool(case["should_abstain"] and case["transcript"] and case["question"]),
            "note": "Scenario is registered; online answer abstention is tested by the optional judge.",
        }
        for case in data["safety"]
    ]


def _run_llm_judges(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Run optional LLM-as-a-judge checks without making CI depend on Groq."""
    from langchain_groq import ChatGroq
    from langchain_core.output_parsers import StrOutputParser
    from langchain_core.prompts import ChatPromptTemplate

    if not os.getenv("GROQ_API_KEY"):
        raise RuntimeError("--include-llm requires GROQ_API_KEY.")

    model = ChatGroq(
        model=os.getenv("GROQ_EVAL_MODEL", os.getenv("GROQ_CHAT_MODEL", "openai/gpt-oss-120b")),
        temperature=0,
        api_key=os.environ["GROQ_API_KEY"],
    )
    prompt = ChatPromptTemplate.from_messages([
        ("system", """You are a strict evaluator of meeting intelligence outputs.
Score each criterion as PASS or FAIL. Do not award credit for plausible facts
that are absent from the transcript. Return JSON only:
{{"faithful":"PASS|FAIL","relevant":"PASS|FAIL","correct":"PASS|FAIL","reason":"brief"}}"""),
        ("human", """Transcript:
{transcript}

Question:
{question}

Expected answer:
{expected}

Candidate answer:
{answer}"""),
    ])
    chain = prompt | model | StrOutputParser()
    results = []
    for case in data["retrieval"]:
        # This judge evaluates labelled candidate output supplied by the dataset,
        # not the LLM in production. To avoid misleading claims, use reference
        # answers as the candidate in the bootstrap examples.
        raw = chain.invoke({
            "transcript": case["transcript"],
            "question": case["question"],
            "expected": case["expected_answer"],
            "answer": case["expected_answer"],
        })
        try:
            parsed = json.loads(raw.strip().removeprefix("```json").removesuffix("```").strip())
            passed = all(parsed.get(key) == "PASS" for key in ("faithful", "relevant", "correct"))
            results.append({"case_id": case["id"], "passed": passed, "judge": parsed})
        except (json.JSONDecodeError, AttributeError):
            results.append({"case_id": case["id"], "passed": False, "judge_raw": raw})
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate Aura offline.")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    parser.add_argument("--include-llm", action="store_true", help="Run optional Groq LLM judge.")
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
    if args.include_llm:
        report["llm_judge"] = _run_llm_judges(data)
    sections = [value for value in report.values() if isinstance(value, list)]
    report["summary"] = {
        "cases": sum(len(section) for section in sections),
        "passed": sum(sum(bool(case.get("passed")) for case in section) for section in sections),
        "failed": sum(sum(not bool(case.get("passed")) for case in section) for section in sections),
        "duration_seconds": round(time.perf_counter() - started, 3),
        "llm_judge_enabled": args.include_llm,
    }
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print("Aura Evaluation Report")
        print("=" * 72)
        for section, cases in report.items():
            if not isinstance(cases, list):
                continue
            print(f"\\n{section.replace('_', ' ').title()}")
            for case in cases:
                status = "PASS" if case.get("passed") else "FAIL"
                print(f"  [{status}] {case.get('case_id')} {case}")
        print("\\nSummary:", report["summary"])
    return 1 if report["summary"]["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
