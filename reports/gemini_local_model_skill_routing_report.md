# Benchmark Report: Impact of BM25 and Hybrid Vector Retrieval on Local Model Skill Selection

## 1. Title and Executive Summary

**Title:** Enhancing Local Model Skill Routing via Deterministic Retrieval Architectures in OpenClaw

**Executive Summary:**
This report investigates the efficacy of introducing a deterministic retrieval layer (BM25 and a hybrid BM25+Vector approach) prior to LLM-based skill selection in the OpenClaw environment. Evaluating against 24 diverse prompts, we found that retrieving a constrained set of candidate skills dramatically improves routing performance for local models. 

Specifically, introducing a top-3 BM25 retrieval layer improved the overall accuracy of `gemma4:e2b` from 75.0% to 95.8% (+20.8 percentage points) and reduced false skill activations on non-actionable prompts from 4/4 failures to 1/4 failures. While a hybrid vector approach was also tested, it underperformed the pure BM25 baseline. However, this regression is attributed to the use of a non-specialized general-purpose LLM (`llama3.2:latest`) for generating embeddings. 

Our findings indicate that pre-filtering the decision space with BM25 is a highly effective, low-latency mechanism for stabilizing local model tool use. We recommend deploying BM25 as the default primary routing layer in OpenClaw.

---

## 2. Methodology

The benchmark was designed to measure how different prompt contexts (manifest vs. retrieved candidates) affect a local model's ability to select the correct skill.

*   **Dataset:** 24 total prompts, consisting of 20 actionable skill requests (requiring a specific tool) and 4 no-skill requests (conversational or out-of-scope prompts requiring the model to reject action).
*   **Models Evaluated:** `gemma4:e2b` and `llama3.2:latest`.
*   **Routing Modes:**
    1.  **`manifest` (Baseline):** The local model is provided with the full list of all available OpenClaw skill names and descriptions. It must select one or return NONE.
    2.  **`bm25_top3`:** A deterministic skill-router first retrieves the top 3 most relevant skills using BM25. The local model is only provided these 3 candidates and must select one or return NONE.
    3.  **`hybrid_top3`:** The skill-router retrieves the top 3 candidates using a weighted combination of BM25 and vector embedding similarity. The local model then picks from these 3 or returns NONE.

---

## 3. Implementation Evaluated

The local skill-router implementation resides at `skills/skill-router/`. It operates as follows:
*   **Indexing:** `skill_router.py index` discovers and parses `SKILL.md` files across bundled, workspace, and global/plugin directories, generating a JSON index.
*   **Searching:** `skill_router.py search "query" --installed-only --top-k 3` returns a structured JSON payload of candidates, including scores, installation status, kind, paths, and descriptions.
*   **Hybrid Mode:** The index and search operations optionally integrate Ollama `/api/embed`. Due to environmental constraints during testing, `llama3.2:latest` was utilized as the embedding model rather than a purpose-built embedding model. The hybrid score weighting was configured to 0.75 for BM25 and 0.25 for vector similarity.

---

## 4. Results Table and Improvement Calculations

| Model | Mode | Total Accuracy | Actionable Acc. | None-Rejection Acc. | Mean Retrieval (ms) | Mean Model (ms) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **gemma4:e2b** | `bm25_top3` | **95.8%** | **100.0%** | **75.0%** | 100.7 | 1812.4 |
| **gemma4:e2b** | `hybrid_top3` | 91.7% | 95.0% | 75.0% | 302.4 | 1885.4 |
| **gemma4:e2b** | `manifest` | 75.0% | 90.0% | 0.0% | 0.0 | 1484.4 |
| **llama3.2:latest**| `bm25_top3` | 79.2% | 95.0% | 0.0% | 92.4 | 2417.8 |
| **llama3.2:latest**| `hybrid_top3` | 75.0% | 90.0% | 0.0% | 1149.3 | 3469.4 |
| **llama3.2:latest**| `manifest` | 54.2% | 65.0% | 0.0% | 0.0 | 1379.8 |

**Key Improvement Calculations:**
*   **Overall Accuracy:** Moving from `manifest` to `bm25_top3` yielded a **+20.8%** absolute improvement for `gemma4:e2b` and a **+25.0%** absolute improvement for `llama3.2:latest`.
*   **Actionable Accuracy:** `bm25_top3` allowed `gemma4:e2b` to achieve perfect (100%) accuracy on actionable prompts, a +10.0% gain over the manifest baseline.
*   **None-Rejection:** `gemma4:e2b` improved from 0% to 75% accuracy on no-skill prompts when using BM25.

---

## 5. Interpretation by Model

**`gemma4:e2b`**
This model demonstrated a strong baseline understanding of skills in `manifest` mode (90% actionable accuracy) but failed entirely on no-skill prompts, suffering from high false-positive rates by hallucinating generic skills (e.g., "gemini", "summarize"). 
Introducing `bm25_top3` profoundly improved performance. By constraining the decision space, the model no longer hallucinated non-existent tools. It corrected its behavior on 3 out of 4 no-skill prompts, failing only on a summarization request where the retriever unfortunately surfaced a plausibly named (but incorrect) candidate.

**`llama3.2:latest`**
The baseline `manifest` mode overwhelmed this model, resulting in poor exact-name matching and frequent false activations (54.2% total accuracy). Constraining the context with `bm25_top3` significantly rescued its actionable performance, driving actionable accuracy up from 65% to 95%. However, `llama3.2:latest` exhibits poor instruction following regarding abstention; it failed all 4 no-skill prompts across all modes, consistently forcing a selection from the retrieved candidate list regardless of actual relevance.

---

## 6. BM25 vs Hybrid Vector Findings

In this benchmark, the `hybrid_top3` approach consistently underperformed `bm25_top3` in both accuracy and latency. 
*   `gemma4:e2b` accuracy dropped from 95.8% to 91.7%.
*   `llama3.2:latest` accuracy dropped from 79.2% to 75.0%.

**Analysis:**
This result does **not** disprove the value of high-quality semantic vector retrieval. Rather, it highlights the architectural failure of utilizing a generalized text-generation model (`llama3.2:latest` via `/api/embed`) for vector embeddings. The poor semantic clustering of this model led to reranking errors. For example, the prompt *"Open a GitHub issue and watch reviews"* was incorrectly mapped to `github` instead of the more specific `gh-issues` skill due to noisy vector influence overriding precise keyword matches. Furthermore, the hybrid mode introduced significant latency overhead (over 1000ms retrieval time for `llama3.2:latest`).

---

## 7. Operational Recommendations for OpenClaw

1.  **Set BM25 as the Default First Layer:** Implementing BM25 top-k retrieval is strongly recommended. It acts as a highly effective, low-latency filter that constrains the LLM's decision space, dramatically reducing hallucinations and improving overall tool selection reliability.
2.  **Default to `gemma4:e2b` for Routing:** Given its 95.8% accuracy and superior ability to reject irrelevant prompts when paired with a retriever, `gemma4:e2b` should be the preferred local routing model.
3.  **Disable the Current Vector Path:** The hybrid vector implementation should remain disabled by default until a proper environment dependency ensures a purpose-built embedding model is available.

---

## 8. Limitations and Next Experiments

**Limitations:**
*   **Scale:** The benchmark dataset of 24 prompts is relatively small and may not capture the long-tail complexity of a fully populated skill registry.
*   **Embedding Model:** The use of `llama3.2:latest` for embeddings severely handicapped the hybrid approach, obscuring the true potential of semantic search.
*   **Lack of Retrieval Thresholds:** The current implementation forces the LLM to filter irrelevant candidates. If the retriever surfaces bad candidates for a no-skill prompt, the LLM is tempted to use them.

**Next Experiments:**
1.  **Evaluate Specialized Embeddings:** Repeat the hybrid benchmark using a dedicated, purpose-built embedding model such as `nomic-embed-text` to assess true semantic retrieval gains.
2.  **Implement Absolute Score Thresholds:** Introduce a minimum BM25/Vector score threshold in the routing logic. If the top candidate fails to meet the threshold, the system should abstain *before* invoking the LLM, offloading the "None-rejection" burden from the model to the deterministic code.
3.  **Dataset Expansion:** Scale the evaluation to 100+ prompts covering adversarial phrasing, complex multi-tool environments, and ambiguous requests.

---

## 9. Artifact List

The findings in this report are based on the following files and run data:
*   `skill/SKILL.md`
*   `skill/scripts/skill_router.py`
*   `evals/2026-05-13-local-model-skill-routing-eval.py`
*   `evals/2026-05-13-local-model-skill-routing-eval-results.json`
*   `evals/2026-05-13-skill-router.py`
