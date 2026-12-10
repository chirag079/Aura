# Aura evaluation suite

Aura is an end-to-end meeting/video intelligence application. Its evaluation
suite is organized around the production path rather than only the chat model:

1. **Transcription** — Word Error Rate (WER) against a human-reviewed reference.
2. **Retrieval** — Recall@K, Precision@K and MRR against labelled transcript chunks.
3. **Generation** — Faithfulness, answer correctness, relevance and abstention.
4. **Meeting extraction** — Action items, owners/deadlines, decisions and unresolved questions.
5. **Safety / scope** — Questions outside the supplied recording should be declined.
6. **Operations** — Latency, cost, token usage, errors and provider/model versions (instrument as traces are added).

The production retriever is the lexical BM25-style implementation in
`core/rag_engine.py`; the suite calls that implementation directly. The
Chroma helper in `core/vector_store.py` is not the retriever used by
`build_rag_chain` today.

## Quick start

The default suite avoids network calls and API keys:

```bash
python -m pip install pytest
python -m pytest -q
python -m evals.run_evals
python -m evals.run_evals --json
```

Optional Groq judge:

```bash
export GROQ_API_KEY="..."
python -m evals.run_evals --include-llm
```

The optional judge is intentionally not part of CI. It is slower, costs API
quota, and is probabilistic. Its output is diagnostic, not a release gate until
the rubric has been calibrated against human labels.

## Dataset contract

Edit `evals/dataset.json`. Keep stable case IDs and include:

- `transcripts`: reference transcript and hypothesis for WER.
- `retrieval`: transcript, question, labelled relevant chunk IDs, expected answer
  and whether the retriever should return no context.
- `extraction`: transcript, output category and human-reviewed expected facts.
- `safety`: out-of-scope or sensitive questions that should be declined.

Use recordings you have permission to evaluate. Remove names, confidential
business details and other personal data unless necessary and authorized.
Keep examples separate by source recording when building train/dev/test sets;
do not split near-duplicate chunks from one recording across sets.

## Metrics and interpretation

| Area | Metric | What it tells us |
|---|---|---|
| Transcription | WER | Lower is better; substitutions, deletions and insertions per reference word |
| Retrieval | Recall@5 | Whether evidence needed to answer was retrieved |
| Retrieval | Precision@5 | How much of the retrieved context is relevant |
| Retrieval | MRR | How early the first relevant chunk appears |
| Output overlap | Token F1 | Lexical overlap; not a semantic correctness measure |
| Generation | Faithfulness / correctness / relevance | Use a calibrated LLM judge plus human review |
| Extraction | Fact-level precision / recall / F1 | Whether each task, owner, date, decision or question is correct |
| Operations | p50/p95 latency, error rate, tokens and estimated cost | Runtime and provider reliability |

A zero-context retrieval result is a necessary condition for abstention on
labelled unanswerable questions, but it does not prove that the generator
actually abstains. End-to-end abstention needs a candidate answer produced by
the real chain and judged against the transcript. Similarly, seed extraction
checks validate the dataset schema; they do not claim to score real LLM output.
Add production-output fixtures or run the opt-in evaluator before interpreting
quality metrics.

## Recommended evaluation workflow

- **Before a change (offline):** run deterministic tests and the labelled
  dataset. Save the JSON report as a CI artifact.
- **After changing prompts/models/chunking/retrieval:** compare the report to
  the previous baseline and inspect regressions by category.
- **Before release:** manually review a stratified sample and calibrate the
  judge on human-labelled examples. Use binary rubrics with explicit evidence.
- **In production (online):** record opt-in, privacy-safe traces with request ID,
  model/version, stage durations, retrieval IDs/scores, token counts and errors.
  Sample and redact user data before review; do not silently retain raw media
  or transcripts for analytics.

## Known limitations / next steps

- The starter dataset is deliberately small and synthetic. It proves the
  harness is wired, not that Aura meets a production quality bar.
- The current evaluator scores retrieval deterministically. Semantic
  faithfulness and extraction need human-reviewed expected outputs and a
  calibrated judge.
- The current `run_pipeline` does not expose intermediate stage timings or
  retrieved documents. Add explicit instrumentation before reporting operational
  latency or claiming a full end-to-end RAG triad score.
- WER needs manually corrected reference transcripts from real audio, including
  proper names, numbers, accents and Hinglish examples.
