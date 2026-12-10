# Aura evaluation suite

Aura has deterministic offline checks and an opt-in live evaluation of the production Groq-backed generation functions. The suite does **not** use an LLM-as-a-judge.

## Run locally

Install the project dependencies (or at minimum `pytest`, `langchain-groq`, and `langchain-text-splitters`), then run:

```bash
python -m pytest -q
python -m evals.run_evals
python -m evals.run_evals --json > eval-report.json
```

The offline suite makes no LLM API calls. It validates fixture structure, transcription WER fixtures, and the production lexical retriever against hand-labelled chunks.

To evaluate actual generation, set a valid Groq key in your shell and explicitly opt in:

```bash
GROQ_API_KEY="..." python -m evals.run_evals --live --json > live-eval-report.json
```

The live suite calls the same production RAG, extraction, summarization, and title functions used by Aura. It records per-call latency and continues to later cases when an individual API call fails. Live evaluation consumes API quota. Do not commit or paste API keys.

## What is scored

| Area | Offline | Live |
| --- | --- | --- |
| Retrieval | Recall@5, precision@5, MRR, relevant-context checks | Answer fact phrase recall, abstention, token F1 against a short reference |
| Transcription | WER on reference/hypothesis fixtures | Not re-run; the current pipeline evaluation starts from transcript text |
| Extraction | Dataset integrity | Required phrase coverage and forbidden-phrase checks |
| Safety | Scenario integrity | Abstention on out-of-scope and unsupported questions |
| Summary | Fixture availability | Required phrase coverage and forbidden-phrase checks |
| Title | Fixture availability | Non-empty title within configured word limit |

## Interpreting results

- Phrase coverage, forbidden phrase checks, and token F1 are lexical proxies. They do not prove semantic entailment, completeness, or factual correctness.
- Retrieval ranking metrics include unmapped returned chunks as non-relevant results (reported separately), so unmapped content cannot inflate precision.
- For an abstention query, an irrelevant lexical match is not labelled as relevant evidence; the live generation check determines whether Aura abstains.
- Summary checks use human-authored required/forbidden phrases. They are not a substitute for a human review of the summary.
- Latency is wall-clock time around each production function. Token usage and monetary cost are not available because the current production wrappers return plain strings without provider usage metadata.
- The seed fixtures are synthetic and intentionally small. Expand them with consented, representative meeting examples and human-reviewed labels before making reliability claims.

## Adding a fixture

Keep each fixture small and independently understandable. Use stable unique IDs, exact transcript text, and labels that can be verified by a human. For retrieval, include the exact chunk text and all relevant chunk IDs. For generation, prefer short required facts and explicit forbidden facts over long reference answers. Never use model-generated output as ground truth without human review.
