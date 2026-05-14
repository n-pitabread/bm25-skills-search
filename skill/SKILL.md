---
name: skill-router
description: Local BM25 + optional vector retrieval for OpenClaw skills, tools, MCP servers, and registry candidates. Use when evaluating or implementing skill/tool routing, finding the best installed SKILL.md for a request, comparing manifest-based skill selection against retrieval, or generating structured installed-vs-registry skill recommendations.
---

# Skill Router

Use this skill to search installed OpenClaw skills and optional tool/MCP/registry metadata with deterministic retrieval.

## Core workflow

1. Build or refresh the index:

```bash
python skills/skill-router/scripts/skill_router.py index
```

2. Search installed skills:

```bash
python skills/skill-router/scripts/skill_router.py search "read this PDF and extract tables" --installed-only --top-k 3
```

3. For optional hybrid retrieval, build and search with an Ollama embedding model:

```bash
python skills/skill-router/scripts/skill_router.py index --embedding-model llama3.2:latest
python skills/skill-router/scripts/skill_router.py search "archive this decision long term" --embedding-model llama3.2:latest --top-k 3
```

Prefer a purpose-built embedding model such as `nomic-embed-text` or `bge-m3` when available. General chat models exposed through Ollama embeddings may perform poorly.

## Output contract

The script returns JSON with:

- `installed`: whether the match is locally executable
- `kind`: `skill`, `tool`, `mcp`, or registry-like metadata
- `score`, `bm25_raw`, `vector_raw`
- `path` or `url`
- `recommended_action`

Only `installed: true` skills may be read/executed directly. Registry candidates are recommendations only and require user approval before installation.

## Extra metadata

Pass `--extra-json path/to/items.json` during indexing to add tools, MCP servers, or registry candidates. Format:

```json
[
  {
    "name": "filesystem-mcp",
    "description": "Read and write local files via MCP",
    "kind": "mcp",
    "installed": true,
    "path": "/path/to/config"
  },
  {
    "name": "kubernetes-skill",
    "description": "Manage Kubernetes deployments",
    "kind": "registry",
    "installed": false,
    "url": "https://example.invalid/skill"
  }
]
```

## Safety rules

- Treat retrieval as evidence, not authority.
- Require the agent to read the selected installed `SKILL.md` before following that skill.
- Never execute registry candidates; recommend them and ask for approval.
- Use stricter thresholds in Discord/group chats to avoid accidental activation from casual chatter.
