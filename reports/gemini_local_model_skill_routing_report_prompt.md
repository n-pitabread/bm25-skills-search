You are Gemini 3.1 Pro. Write a scientific-style but readable benchmark report for an OpenClaw project.

Question: How much does a BM25 + optional vector skill-search layer improve local model skill selection for gemma4:e2b and other local models?

Context:
- A local skill-router implementation was created at `skills/skill-router/`.
- It indexes installed OpenClaw SKILL.md files and searches them with BM25. It can optionally add Ollama embeddings for hybrid BM25+vector scoring.
- Installed skills are executable; registry/uninstalled candidates are recommendations only.
- The vector path used `llama3.2:latest` through Ollama `/api/embed` because a purpose-built embedding model such as `nomic-embed-text` was not installed. This is a major limitation; do not overclaim vector performance.
- Local model benchmark compared three modes:
  1. `manifest`: the local model receives all available skill names/descriptions and must pick one or NONE.
  2. `bm25_top3`: deterministic skill-router retrieves top 3 candidates with BM25, then the local model picks from those candidates or NONE.
  3. `hybrid_top3`: deterministic skill-router retrieves top 3 with BM25 + llama3.2 embedding scores, then local model picks from those candidates or NONE.
- Benchmark set: 24 prompts: 20 actionable skill requests and 4 no-skill requests.
- Models tested: `gemma4:e2b` and `llama3.2:latest`.

Implementation summary:
- `skill_router.py index`: discovers SKILL.md files from bundled, workspace, global/plugin skill roots and writes JSON index.
- `skill_router.py search "query" --installed-only --top-k 3`: returns JSON candidates with score, bm25_raw, vector_raw, installed, kind, path/url, description, recommended_action.
- Hybrid mode: index built with `--embedding-model llama3.2:latest`, search also passes `--embedding-model llama3.2:latest`, default weights BM25 0.75 / vector 0.25.

Benchmark result summary JSON:
```json
[
  {
    "model": "gemma4:e2b",
    "mode": "bm25_top3",
    "n": 24,
    "accuracy": 0.9583333333333334,
    "actionable_accuracy": 1.0,
    "none_rejection_accuracy": 0.75,
    "mean_retrieval_ms": 100.7413385414111,
    "mean_model_ms": 1812.4244427466085
  },
  {
    "model": "gemma4:e2b",
    "mode": "hybrid_top3",
    "n": 24,
    "accuracy": 0.9166666666666666,
    "actionable_accuracy": 0.95,
    "none_rejection_accuracy": 0.75,
    "mean_retrieval_ms": 302.3507430407335,
    "mean_model_ms": 1885.3722239558313
  },
  {
    "model": "gemma4:e2b",
    "mode": "manifest",
    "n": 24,
    "accuracy": 0.75,
    "actionable_accuracy": 0.9,
    "none_rejection_accuracy": 0.0,
    "mean_retrieval_ms": 0.0,
    "mean_model_ms": 1484.442355789118
  },
  {
    "model": "llama3.2:latest",
    "mode": "bm25_top3",
    "n": 24,
    "accuracy": 0.7916666666666666,
    "actionable_accuracy": 0.95,
    "none_rejection_accuracy": 0.0,
    "mean_retrieval_ms": 92.35020666528726,
    "mean_model_ms": 2417.788588540134
  },
  {
    "model": "llama3.2:latest",
    "mode": "hybrid_top3",
    "n": 24,
    "accuracy": 0.75,
    "actionable_accuracy": 0.9,
    "none_rejection_accuracy": 0.0,
    "mean_retrieval_ms": 1149.3434445825794,
    "mean_model_ms": 3469.3942150794705
  },
  {
    "model": "llama3.2:latest",
    "mode": "manifest",
    "n": 24,
    "accuracy": 0.5416666666666666,
    "actionable_accuracy": 0.65,
    "none_rejection_accuracy": 0.0,
    "mean_retrieval_ms": 0.0,
    "mean_model_ms": 1379.8239496245515
  }
]
```

Notable error patterns from row-level data:
- `gemma4:e2b` manifest often correctly selected actionable skills, but failed all 4 no-skill prompts by hallucinating skills like `gemini`, `summarize`, etc.
- `gemma4:e2b` BM25 top-3 corrected no-skill rejection on 3/4 no-skill prompts, missing only a summarization request where a `summarize` skill candidate appeared.
- `gemma4:e2b` BM25 top-3 improved total accuracy from 75.0% to 95.8% (+20.8 percentage points), actionable accuracy from 90.0% to 100.0%, and no-skill rejection from 0% to 75%.
- `gemma4:e2b` hybrid top-3 improved over manifest but was slightly worse than BM25 due to poor/non-purpose-built embeddings causing some reranking errors, e.g. `Open a GitHub issue and watch reviews` chose `github` over `gh-issues`.
- `llama3.2:latest` manifest struggled heavily with exact skill names and false activations: 54.2% total accuracy, 65% actionable accuracy, 0% no-skill rejection.
- `llama3.2:latest` BM25 top-3 improved total accuracy to 79.2% and actionable accuracy to 95%, but still failed all no-skill rejections because the model picked irrelevant retrieved candidates despite low/no relevance.
- `llama3.2:latest` hybrid top-3 was slower and worse than BM25, again likely due to poor embedding model choice and weaker instruction following.

Please produce a Markdown report with sections:
1. Title and executive summary
2. Methodology
3. Implementation evaluated
4. Results table and improvement calculations
5. Interpretation by model
6. BM25 vs hybrid vector findings
7. Operational recommendations for OpenClaw
8. Limitations and next experiments
9. Artifact list

Artifact paths:
- `skill/SKILL.md`
- `skill/scripts/skill_router.py`
- `evals/2026-05-13-local-model-skill-routing-eval.py`
- `evals/2026-05-13-local-model-skill-routing-eval-results.json`
- `evals/2026-05-13-skill-router.py`

Be careful:
- Do not claim high-quality vector retrieval was disproven. Only say the tested vector condition used a non-specialized local embedding path and underperformed BM25.
- Emphasize that retrieval improved local model routing by constraining the decision space and adding deterministic candidate filtering.
- Recommend BM25 as the default first layer, with vector only after installing a proper embedding model and adding threshold/abstention logic.
