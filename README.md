# bm25-skills-search

BM25-based search and routing for agent skills.

This repo packages the prototype OpenClaw `skill-router` skill, evaluation scripts, raw results, and reports from the local model skill-routing benchmark.

## Recommendation from the benchmark

Use a simple deterministic retrieval layer first:

1. Retrieve top-k candidate skills with BM25, usually top 3.
2. Ask a small/local model to choose one candidate or abstain with `NONE`.
3. Add deterministic score thresholds so obviously irrelevant prompts abstain before model selection.
4. Keep hybrid/vector retrieval experimental until it clearly beats BM25 on larger evals.

## Current headline results

On the 24-prompt benchmark:

- `gemma4:e2b + bm25_top3`: 95.8% total accuracy
- Actionable prompts: 100.0% accuracy
- No-skill/abstention prompts: 75.0% accuracy
- `llama3.2:latest` improved with BM25 but failed abstention, so it is not recommended as the primary router
- Hybrid with `nomic-embed-text` matched BM25 for Gemma in the later run, but did not clearly beat it

## Repository layout

- `skill/` — OpenClaw skill package and BM25/hybrid router implementation
- `evals/` — evaluation scripts and result JSON files
- `reports/` — benchmark reports and report-generation prompt/raw output
- `probes/` — focused model behavior probes used during evaluation

## Quick usage

```bash
python skill/scripts/skill_router.py index --installed-only --output /tmp/skills-index.json
python skill/scripts/skill_router.py search "read a PDF and extract tables" --index /tmp/skills-index.json --top-k 3
```

For hybrid retrieval, the router expects a local Ollama embedding endpoint/model when enabled.

## Notes

This is a research/prototype snapshot, not a polished package yet. Local filesystem paths in public artifacts have been sanitized.
