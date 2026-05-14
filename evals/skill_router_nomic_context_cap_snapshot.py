#!/usr/bin/env python3
"""Local skill/tool/MCP retrieval for OpenClaw.

Indexes installed SKILL.md files and optional registry/tool/MCP metadata, then searches
with BM25 plus optional local Ollama embeddings. Designed as a deterministic gate:
installed matches can be read; registry candidates are recommendations only.
"""
from __future__ import annotations
import argparse, json, math, os, re, sys, time, urllib.request
from collections import Counter
from pathlib import Path
from typing import Any

TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9._/-]*")
DEFAULT_INDEX = Path.home()/".openclaw/workspace/.cache/skill-router/index.json"
DEFAULT_ROOTS = [
    "/opt/homebrew/lib/node_modules/openclaw/skills",
    str(Path.home()/".openclaw/workspace/skills"),
    str(Path.home()/".agents/skills"),
    str(Path.home()/".openclaw/plugin-skills"),
]

def toks(s: str) -> list[str]:
    return TOKEN_RE.findall((s or "").lower())

def parse_frontmatter(text: str) -> tuple[dict[str,str], str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    fm = text[3:end].strip().splitlines()
    body = text[end+4:].lstrip()
    meta = {}
    for line in fm:
        if ":" not in line: continue
        k,v = line.split(":",1)
        v = v.strip().strip('"').strip("'")
        if k.strip() in {"name","description"}:
            meta[k.strip()] = v
    return meta, body

def read_skill(path: Path) -> dict[str, Any] | None:
    try:
        text = path.read_text(errors="ignore")
    except Exception:
        return None
    meta, body = parse_frontmatter(text)
    name = meta.get("name") or path.parent.name
    desc = meta.get("description") or ""
    return {
        "id": name,
        "name": name,
        "description": desc,
        "path": str(path),
        "scope": infer_scope(path),
        "installed": True,
        "kind": "skill",
        "source": "local",
        "text": f"{name}\n{desc}\n{body[:6000]}",
    }

def infer_scope(path: Path) -> str:
    s = str(path)
    if "/opt/homebrew/lib/node_modules/openclaw/skills" in s:
        return "bundled"
    if "/.openclaw/workspace/skills" in s:
        return "workspace"
    if "/.agents/skills" in s or "/.openclaw/plugin-skills" in s:
        return "global"
    return "unknown"

def discover_skills(roots: list[str]) -> list[dict[str, Any]]:
    items=[]; seen=set()
    for root in roots:
        rp=Path(os.path.expanduser(root))
        if not rp.exists(): continue
        for p in rp.glob("*/SKILL.md"):
            item=read_skill(p)
            if not item: continue
            key=(item["name"], item["path"])
            if key in seen: continue
            seen.add(key); items.append(item)
    return sorted(items, key=lambda x:(x["name"], x["path"]))

def load_extra_json(path: str | None) -> list[dict[str, Any]]:
    if not path: return []
    p=Path(os.path.expanduser(path))
    if not p.exists(): return []
    data=json.loads(p.read_text())
    if isinstance(data, dict): data=data.get("items", [])
    out=[]
    for i,x in enumerate(data):
        name=x.get("name") or x.get("id") or x.get("slug") or f"extra-{i}"
        desc=x.get("description") or x.get("summary") or ""
        installed=bool(x.get("installed", False))
        out.append({
            "id": x.get("id") or name,
            "name": name,
            "description": desc,
            "path": x.get("path"),
            "url": x.get("url") or x.get("source_url"),
            "scope": x.get("scope", "registry" if not installed else "unknown"),
            "installed": installed,
            "kind": x.get("kind", "registry" if not installed else "tool"),
            "source": x.get("source", "extra-json"),
            "quality_signal": x.get("quality_signal"),
            "text": "\n".join(str(v) for v in [name, desc, x.get("tags",""), x.get("readme","")] if v),
        })
    return out

class BM25:
    def __init__(self, tokenized_docs: list[list[str]]):
        self.docs=tokenized_docs; self.N=len(tokenized_docs) or 1
        self.avgdl=sum(len(d) for d in tokenized_docs)/self.N if tokenized_docs else 0
        self.df=Counter()
        for d in tokenized_docs:
            for w in set(d): self.df[w]+=1
        self.idf={w: math.log(1+(self.N-f+0.5)/(f+0.5)) for w,f in self.df.items()}
    def scores(self, query: str, k1=1.5, b=0.75) -> list[float]:
        qt=toks(query); out=[]
        for d in self.docs:
            tf=Counter(d); dl=len(d) or 1; s=0.0
            for w in qt:
                f=tf.get(w,0)
                if not f or w not in self.idf: continue
                s += self.idf[w]*(f*(k1+1))/(f+k1*(1-b+b*dl/(self.avgdl or 1)))
            out.append(s)
        return out

def minmax(vals: list[float]) -> list[float]:
    if not vals: return []
    mn=min(vals); mx=max(vals)
    return [(v-mn)/(mx-mn) if mx>mn else 0.0 for v in vals]

def ollama_embed(texts: list[str], model: str, host: str = "http://127.0.0.1:11434", timeout: int = 180) -> list[list[float]]:
    # Keep per-document text under smaller embedding-model context windows.
    # nomic-embed-text rejects ~8000-char inputs with "input length exceeds context length".
    body=json.dumps({"model": model, "input": [t[:4000] for t in texts]}).encode()
    req=urllib.request.Request(host.rstrip('/')+"/api/embed", data=body, headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data=json.loads(r.read())
    return data["embeddings"]

def cosine(a: list[float], b: list[float]) -> float:
    dot=sum(x*y for x,y in zip(a,b)); na=math.sqrt(sum(x*x for x in a)); nb=math.sqrt(sum(y*y for y in b))
    return dot/(na*nb+1e-9)

def build_index(args):
    items=discover_skills(args.roots) + load_extra_json(args.extra_json)
    if args.include_clawhub:
        # Placeholder: users can pre-export registry data into --extra-json. We avoid live registry writes here.
        pass
    docs=[toks(x.get("text") or "") for x in items]
    index={"created_at":time.time(),"items":items,"tokenized_docs":docs,"embedding_model":None,"embeddings":None}
    if args.embedding_model:
        index["embedding_model"]=args.embedding_model
        index["embeddings"]=ollama_embed([x.get("text") or "" for x in items], args.embedding_model)
    args.index.parent.mkdir(parents=True, exist_ok=True)
    args.index.write_text(json.dumps(index, indent=2))
    print(json.dumps({"ok":True,"index":str(args.index),"items":len(items),"embedding_model":index["embedding_model"]}, indent=2))

def recommended_action(item: dict[str, Any], score: float, threshold: float, registry_threshold: float) -> str:
    if score < threshold:
        return "reject as irrelevant"
    if item.get("installed"):
        return "read installed skill" if item.get("kind") == "skill" else "use installed tool"
    if score >= registry_threshold:
        return "recommend candidate; installation requires approval"
    return "reject as weak registry match"

def search(args):
    index=json.loads(args.index.read_text())
    items=index["items"]; bm25=BM25(index["tokenized_docs"])
    bm=bm25.scores(args.query); bm_n=minmax(bm)
    vec=[0.0]*len(items); vec_n=[0.0]*len(items)
    if args.embedding_model and index.get("embeddings"):
        qv=ollama_embed([args.query], args.embedding_model)[0]
        vec=[cosine(qv, ev) for ev in index["embeddings"]]
        vec_n=minmax(vec)
    combined=[args.bm25_weight*b + args.vector_weight*v for b,v in zip(bm_n, vec_n)]
    rows=[]
    for i,item in enumerate(items):
        if args.installed_only and not item.get("installed"): continue
        if args.kind and item.get("kind") != args.kind: continue
        score=combined[i]
        rows.append({
            "name":item.get("name"),"kind":item.get("kind"),"installed":item.get("installed"),"scope":item.get("scope"),
            "score":round(score,6),"bm25_raw":round(bm[i],6),"bm25_norm":round(bm_n[i],6),"vector_raw":round(vec[i],6),"vector_norm":round(vec_n[i],6),
            "path":item.get("path"),"url":item.get("url"),"description":item.get("description"),
            "recommended_action":recommended_action(item, score, args.threshold, args.registry_threshold),
            "why_matched":"Matched query terms/semantics against indexed name, description, and SKILL.md text."
        })
    rows.sort(key=lambda x:x["score"], reverse=True)
    out={"query":args.query,"top_k":args.top_k,"threshold":args.threshold,"embedding_model":args.embedding_model,"matches":rows[:args.top_k]}
    print(json.dumps(out, indent=2))

def main():
    ap=argparse.ArgumentParser(description="BM25 + optional vector skill router")
    sub=ap.add_subparsers(dest="cmd", required=True)
    p=sub.add_parser("index")
    p.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    p.add_argument("--root", dest="roots", action="append", default=[])
    p.add_argument("--extra-json")
    p.add_argument("--embedding-model", help="Optional Ollama embedding model, e.g. nomic-embed-text or llama3.2:latest")
    p.add_argument("--include-clawhub", action="store_true")
    p.set_defaults(func=lambda a: (setattr(a, 'roots', a.roots or DEFAULT_ROOTS), build_index(a)))
    p=sub.add_parser("search")
    p.add_argument("query")
    p.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    p.add_argument("--top-k", type=int, default=5)
    p.add_argument("--threshold", type=float, default=0.25)
    p.add_argument("--registry-threshold", type=float, default=0.55)
    p.add_argument("--bm25-weight", type=float, default=0.75)
    p.add_argument("--vector-weight", type=float, default=0.25)
    p.add_argument("--embedding-model")
    p.add_argument("--installed-only", action="store_true")
    p.add_argument("--kind")
    p.set_defaults(func=search)
    args=ap.parse_args(); args.func(args)
if __name__ == "__main__": main()
