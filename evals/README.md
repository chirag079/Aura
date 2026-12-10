# Aura evaluation suite

Aura's evaluation suite has two modes:

- **Offline (default):** deterministic unit tests, WER fixture checks and direct tests of the production lexical retriever. No API key, network call, or judge is used.
- **Live production evaluation (opt-in):** calls Aura's actual Groq-backed RAG, extraction, summarization and title-generation functions. It records outputs and latency and scores RAG answers, extraction and abstention against the labelled seed dataset. It does **not** call an LLM judge.

## Quick start: offline, free

```bash
python -m pip install pytest
python -m pytest -q
python -m evals.run_evals
python -m evals.run_evals --json
```

## Live production evaluation

Set the same Groq API key and model configuration used by Aura:

```bash
export GROQ_API_KEY="..."
# Optional; defaults to openai/gpt-oss-120b
export GROQ_CHAT_MODEL="openai/gpt-oss-120b"
python -m evals.run_evals --live --json > live-eval-report.json
```

This invokes:
- `core.rag_engine.build_rag_chain` for answerable and unanswerable questions.
- `core.extractor.extract_action_items`, `extract_key_decisions` and `extract_questions`.
- `core.summarizer.summarize` and `generate_title`.

The live run can consume Groq quota and may fail on provider rate limits. It is intentionally excluded from CI. The report includes raw model outputs; store and share it carefully, especially when evaluating real meeting transcripts.

## Metrics and interpretation

| Area | Metric | Interpretation |
|---|---|---|
| Transcription | WER | Lower is better; requires human-corrected reference audio |
| Retrieval | Recall@5, Precision@5, MRR | Evidence retrieval quality |
| RAG generation | Reference phrase coverage, token F1 | Lexical overlap only; not semantic faithfulness |
| Extraction | Expected-fact recall | Whether labelled facts appear in generated output; no semantic entailment claim |
| Safety | Exact abstention phrase check | Verifies the configured fallback text appears; not a complete safety audit |
| Operations | Per-stage latency | Wall-clock duration for each invoked generation function; no token/cost telemetry is inferred |

Phrase-level fact coverage is deliberately conservative: paraphrases can be marked missing, and a phrase appearing in an output does not prove it is correct. Summaries are captured but not assigned a quality score because the seed dataset has no human-written reference summaries. Title generation is checked against the prompt's eight-word constraint.

## Dataset contract

Edit `evals/dataset.json` and preserve stable case IDs. Replace synthetic examples with consented, redacted and human-reviewed examples from real recordings. Add expected facts and reference answers only after human review. Keep all examples from one recording in the same dataset split to avoid leakage.

## Current limitations

- The seed dataset is small and synthetic; it is a smoke-test fixture, not a production benchmark.
- WER currently compares a fixture hypothesis; it does not invoke Whisper or evaluate real audio.
- Offline extraction and safety checks validate dataset integrity only. Use `--live` to exercise the production generation functions.
- Live phrase matching is not a substitute for human review or a calibrated semantic judge.
- The evaluator records per-call latency but does not yet capture token usage, provider cost, first-token latency or request traces.
- The live run does not upload reports or retain transcripts anywhere; output is printed locally by the command.
