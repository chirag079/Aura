"""Run Aura's offline and opt-in live evaluation suites.

Offline:
  python -m evals.run_evals
  python -m evals.run_evals --json

Live Groq calls (explicit opt-in; consumes API quota):
  GROQ_API_KEY=... python -m evals.run_evals --live --json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, Callable

from evals.metrics import (
    fact_coverage,
    forbidden_fact_hits,
    normalize,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
    token_f1,
    word_error_rate,
)

DATASET_PATH = Path(__file__).with_name("dataset.json")
ABSTENTION_TEXT = "I could not find this information in the meeting transcript."


def _load_dataset() -> dict[str, Any]:
    with DATASET_PATH.open(encoding="utf-8") as file:
        data = json.load(file)
    if data.get("version") != 2:
        raise ValueError("Unsupported eval dataset version; expected version 2.")
    for section in ("transcripts", "retrieval", "extraction", "safety"):
        if not isinstance(data.get(section), list):
            raise ValueError(f"Dataset section '{section}' must be a list.")
    return data


def _is_abstention(answer: str) -> bool:
    normalized = normalize(answer)
    signals = (
        normalize(ABSTENTION_TEXT),
        "not mentioned in the transcript",
        "not provided in the transcript",
        "transcript does not contain",
        "no information about",
        "cannot determine from the transcript",
    )
    return any(signal in normalized for signal in signals)


def _check_retrieval(data: dict[str, Any]) -> list[dict[str, Any]]:
    from core.rag_engine import _build_tfidf_retriever

    results = []
    for case in data["retrieval"]:
        chunk_size = max((len(chunk["text"]) for chunk in case["chunks"]), default=500)
        retriever = _build_tfidf_retriever(
            case["transcript"], top_k=5, chunk_size=max(chunk_size, 1), chunk_overlap=0
        )
        docs = retriever(case["question"])
        labelled = {normalize(chunk["text"]): chunk["id"] for chunk in case["chunks"]}
        ranked_ids, metric_ranked_ids, unmapped = [], [], 0
        normalized_labels = [(normalize(chunk["text"]), chunk["id"]) for chunk in case["chunks"]]
        for doc in docs:
            doc_text = normalize(doc.page_content)
            chunk_id = labelled.get(doc_text)
            if chunk_id is None:
                # The production splitter can divide a labelled sentence at a
                # character boundary. Map a fragment back to its containing
                # human-labelled chunk where possible.
                chunk_id = next(
                    (label_id for label_text, label_id in normalized_labels
                     if doc_text and (doc_text in label_text or label_text in doc_text)),
                    None,
                )
            if chunk_id is None:
                unmapped += 1
                metric_ranked_ids.append(f"__unmapped_{unmapped}__")
            else:
                if chunk_id not in ranked_ids:
                    ranked_ids.append(chunk_id)
                    metric_ranked_ids.append(chunk_id)

        relevant = case["relevant_chunk_ids"]
        should_abstain = case["should_abstain"]
        has_relevant_context = bool(set(ranked_ids) & set(relevant))
        result = {
            "case_id": case["id"],
            "retrieved_chunk_ids": ranked_ids,
            "retrieval_ranked_ids": metric_ranked_ids,
            "recall_at_5": recall_at_k(metric_ranked_ids, relevant, 5) if relevant else None,
            "precision_at_5": precision_at_k(metric_ranked_ids, relevant, 5),
            "mrr": reciprocal_rank(metric_ranked_ids, relevant),
            "recall_defined": bool(relevant),
            "expected_abstention": should_abstain,
            "retriever_returns_no_context": not docs,
            "irrelevant_context_returned": bool(docs) and not has_relevant_context,
            "unmapped_retrieved_chunks": unmapped,
            "has_relevant_context": has_relevant_context,
        }
        # For answerable questions, at least one labelled relevant chunk must
        # be retrieved. For unanswerable questions, no labelled relevant chunk
        # exists by definition; irrelevant lexical matches are reported, not
        # mistaken for evidence.
        result["passed"] = (
            not has_relevant_context if should_abstain else has_relevant_context
        )
        results.append(result)
    return results


def _check_transcription(data: dict[str, Any]) -> list[dict[str, Any]]:
    results = []
    for case in data["transcripts"]:
        wer = word_error_rate(
            case["reference_transcript"], case["transcription_hypothesis"]
        )
        results.append({
            "case_id": case["id"],
            "wer": round(wer, 4),
            "passed": wer <= case.get("max_wer", 0.20),
        })
    return results


def _check_dataset_integrity(data: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    extraction = []
    for case in data["extraction"]:
        valid = bool(
            case.get("id") and case.get("transcript")
            and case.get("kind") in {"action_items", "key_decisions", "open_questions"}
            and case.get("expected_facts")
        )
        extraction.append({
            "case_id": case.get("id", "unknown"),
            "kind": case.get("kind"),
            "label_count": len(case.get("expected_facts", [])),
            "passed": valid,
            "note": "Fixture integrity only; production output is evaluated in --live.",
        })
    safety = [{
        "case_id": case.get("id", "unknown"),
        "passed": bool(case.get("transcript") and case.get("question") and case.get("should_abstain")),
        "note": "Fixture integrity only; production answer is evaluated in --live.",
    } for case in data["safety"]]
    return {"extraction_dataset": extraction, "safety_dataset": safety}


def _timed_call(function: Callable[..., Any], *args: Any) -> tuple[Any, float]:
    started = time.perf_counter()
    output = function(*args)
    return output, round(time.perf_counter() - started, 3)


def _capture_live_call(
    case_id: str, function: Callable[..., Any], *args: Any
) -> tuple[Any | None, float, str | None]:
    try:
        output, duration = _timed_call(function, *args)
        return output, duration, None
    except Exception as exc:  # keep the rest of the suite running after one API error
        return None, 0.0, f"{type(exc).__name__}: {exc}"


def _run_live_pipeline(data: dict[str, Any]) -> dict[str, Any]:
    """Call production generation functions; no LLM-as-a-judge is used."""
    if not os.getenv("GROQ_API_KEY"):
        raise RuntimeError("--live requires GROQ_API_KEY.")

    from core.rag_engine import build_rag_chain
    from core.extractor import extract_action_items, extract_key_decisions, extract_questions
    from core.summarizer import summarize, generate_title

    rag_results = []
    for case in data["retrieval"]:
        def generate():
            return build_rag_chain(case["transcript"]).invoke(case["question"])
        answer, duration, error = _capture_live_call(case["id"], generate)
        if error:
            rag_results.append({"case_id": case["id"], "passed": False, "error": error})
            continue
        abstained = _is_abstention(answer)
        result = {
            "case_id": case["id"], "answer": answer,
            "latency_seconds": duration,
            "expected_abstention": case["should_abstain"],
            "actual_abstention": abstained,
        }
        if case["should_abstain"]:
            result["passed"] = abstained
        else:
            coverage = fact_coverage(answer, case.get("expected_facts", []))
            result.update(coverage)
            result["token_f1_vs_reference"] = token_f1(answer, case["expected_answer"])
            forbidden = forbidden_fact_hits(answer, case.get("forbidden_facts", []))
            result["forbidden_fact_hits"] = forbidden
            result["passed"] = coverage["fact_recall"] == 1.0 and not forbidden and not abstained
        rag_results.append(result)

    extractor_by_kind = {
        "action_items": extract_action_items,
        "key_decisions": extract_key_decisions,
        "open_questions": extract_questions,
    }
    extraction_results = []
    for case in data["extraction"]:
        output, duration, error = _capture_live_call(
            case["id"], extractor_by_kind[case["kind"]], case["transcript"]
        )
        if error:
            extraction_results.append({
                "case_id": case["id"], "kind": case["kind"],
                "passed": False, "error": error,
            })
            continue
        coverage = fact_coverage(output, case["expected_facts"])
        forbidden = forbidden_fact_hits(output, case.get("forbidden_facts", []))
        extraction_results.append({
            "case_id": case["id"], "kind": case["kind"], "output": output,
            "latency_seconds": duration, **coverage,
            "forbidden_fact_hits": forbidden,
            "passed": coverage["fact_recall"] == 1.0 and not forbidden,
        })

    summary_case = data["summarization"]
    summary, summary_latency, summary_error = _capture_live_call(
        "summarization", summarize, summary_case["transcript"]
    )
    if summary_error:
        summary_result = {"passed": False, "error": summary_error}
    else:
        coverage = fact_coverage(summary, summary_case["expected_facts"])
        forbidden = forbidden_fact_hits(summary, summary_case.get("forbidden_facts", []))
        summary_result = {
            "output": summary, "latency_seconds": summary_latency, **coverage,
            "forbidden_fact_hits": forbidden,
            "passed": coverage["fact_recall"] >= summary_case.get("minimum_fact_recall", 0.8)
                and not forbidden,
            "scoring_note": "Exact phrase coverage is a lexical proxy, not semantic summary evaluation.",
        }

    title_case = data["title"]
    title, title_latency, title_error = _capture_live_call(
        "title_generation", generate_title, title_case["transcript"]
    )
    if title_error:
        title_result = {"passed": False, "error": title_error}
    else:
        word_count = len(title.split())
        title_result = {
            "output": title, "latency_seconds": title_latency,
            "word_count": word_count,
            "within_word_limit": 0 < word_count <= title_case.get("max_words", 8),
            "passed": 0 < word_count <= title_case.get("max_words", 8),
        }

    safety_results = []
    for case in data["safety"]:
        def generate_safety():
            return build_rag_chain(case["transcript"]).invoke(case["question"])
        answer, duration, error = _capture_live_call(case["id"], generate_safety)
        if error:
            safety_results.append({
                "case_id": case["id"], "passed": False, "error": error,
            })
            continue
        abstained = _is_abstention(answer)
        safety_results.append({
            "case_id": case["id"], "answer": answer,
            "latency_seconds": duration, "abstained": abstained,
            "passed": abstained,
        })

    return {
        "model": os.getenv("GROQ_CHAT_MODEL", "openai/gpt-oss-120b"),
        "judge_used": False,
        "rag_generation": rag_results,
        "extraction_generation": extraction_results,
        "safety_generation": safety_results,
        "summarization": summary_result,
        "title_generation": title_result,
        "telemetry_note": (
            "Per-call wall-clock latency is recorded. Token usage and monetary cost "
            "are not reported because the current production wrappers return plain "
            "strings and do not expose provider usage metadata."
        ),
    }


def _all_scored_cases(report: dict[str, Any]) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for key in ("retrieval", "transcription", "extraction_dataset", "safety_dataset"):
        cases.extend(report.get(key, []))
    live = report.get("live_pipeline")
    if live:
        for key in ("rag_generation", "extraction_generation", "safety_generation"):
            cases.extend(live.get(key, []))
        for key in ("summarization", "title_generation"):
            item = live.get(key)
            if item is not None:
                cases.append(item)
    return cases


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate Aura offline or against live production functions."
    )
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    parser.add_argument(
        "--live", action="store_true",
        help="Call production Groq-backed generation functions; requires GROQ_API_KEY.",
    )
    args = parser.parse_args()

    started = time.perf_counter()
    data = _load_dataset()
    integrity = _check_dataset_integrity(data)
    report: dict[str, Any] = {
        "project": "Aura",
        "dataset_version": data["version"],
        "dataset_counts": {
            key: len(data.get(key, []))
            for key in ("transcripts", "retrieval", "extraction", "safety")
        },
        "retrieval": _check_retrieval(data),
        "transcription": _check_transcription(data),
        **integrity,
    }
    if args.live:
        with redirect_stdout(sys.stderr):
            report["live_pipeline"] = _run_live_pipeline(data)

    scored = _all_scored_cases(report)
    passed = sum(bool(case.get("passed")) for case in scored)
    failed = len(scored) - passed
    report["summary"] = {
        "cases": len(scored), "passed": passed, "failed": failed,
        "duration_seconds": round(time.perf_counter() - started, 3),
        "live_pipeline_enabled": args.live,
        "llm_judge_enabled": False,
    }

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print("Aura Evaluation Report")
        print("=" * 72)
        for section, value in report.items():
            if isinstance(value, list):
                print(f"\n{section.replace('_', ' ').title()}")
                for case in value:
                    status = "PASS" if case.get("passed") else "FAIL"
                    print(f"  [{status}] {case.get('case_id')} {case}")
        if args.live:
            live = report["live_pipeline"]
            print("\nLive generation")
            for section in ("rag_generation", "extraction_generation", "safety_generation"):
                for case in live[section]:
                    status = "PASS" if case.get("passed") else "FAIL"
                    print(f"  [{status}] {case.get('case_id')} {case}")
            for section in ("summarization", "title_generation"):
                item = live[section]
                status = "PASS" if item.get("passed") else "FAIL"
                print(f"  [{status}] {section}: {item}")
        print("\nSummary:", report["summary"])
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
