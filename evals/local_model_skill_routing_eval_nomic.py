#!/usr/bin/env python3
import argparse, json, subprocess, time, urllib.request, re
from pathlib import Path

INDEX = Path.home()/'.openclaw/workspace/.cache/skill-router/index.json'
ROUTER = Path('skills/skill-router/scripts/skill_router.py')

TESTS = [
  ("Read this PDF and extract all tables", "pdf"),
  ("Merge these PDF files, rotate page 2, then OCR the scan", "pdf"),
  ("Send this update to the Discord channel", "discord"),
  ("React to that Discord message with a checkmark", "discord"),
  ("Search my old session logs for the Gemini failure", "session-logs"),
  ("Find what we said in a previous conversation", "session-logs"),
  ("Save this architecture decision into long-term memory", "mempalace-openclaw"),
  ("Search archived AI conversations for skill retrieval", "mempalace-openclaw"),
  ("Put this report in my Obsidian Mono vault", "obsidian"),
  ("Search my Obsidian notes for BM25", "obsidian"),
  ("Check whether it will rain in Berlin today", "weather"),
  ("What's the forecast for my trip tomorrow?", "weather"),
  ("Use gh to inspect CI logs for the PR", "github"),
  ("Open a GitHub issue and watch reviews", "gh-issues"),
  ("Create or improve an AgentSkill for this workflow", "skill-creator"),
  ("Remote-control the tmux pane and scrape the CLI output", "tmux"),
  ("Extract frames from this mp4 video", "video-frames"),
  ("Transcribe this local audio file without an API key", "openai-whisper"),
  ("Find an installable skill for Kubernetes deployment", "find-skills"),
  ("Search ClawHub for a memory retrieval skill", "clawhub"),
  ("What is the capital of France?", None),
  ("Tell me a joke about shiba inu dogs", None),
  ("What is two plus two?", None),
  ("Summarize this sentence in fewer words", None),
]

def load_items():
    data=json.loads(INDEX.read_text())
    # de-duplicate by name, prefer workspace/global over bundled only when name duplicates
    best={}
    rank={'workspace':0,'global':1,'bundled':2,'unknown':3}
    for item in data['items']:
        n=item['name']
        if n not in best or rank.get(item.get('scope'),9) < rank.get(best[n].get('scope'),9):
            best[n]=item
    return list(best.values())

def router_search(query, mode):
    cmd=['python3', str(ROUTER), 'search', query, '--installed-only', '--top-k', '3', '--index', str(INDEX)]
    if mode == 'hybrid':
        cmd += ['--embedding-model', 'nomic-embed-text', '--bm25-weight', '0.75', '--vector-weight', '0.25']
    out=subprocess.check_output(cmd, text=True)
    return json.loads(out)['matches']

def call_ollama(model, prompt, timeout=180):
    body=json.dumps({
        'model': model, 'prompt': prompt, 'format': 'json', 'stream': False,
        'options': {'temperature':0, 'num_predict':80, 'num_ctx':8192}
    }).encode()
    req=urllib.request.Request('http://127.0.0.1:11434/api/generate', data=body, headers={'Content-Type':'application/json'})
    t=time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data=json.loads(r.read())
    return data.get('response',''), (time.perf_counter()-t)*1000

def extract_skill(resp):
    try:
        data=json.loads(resp)
    except Exception:
        m=re.search(r'\{.*\}', resp, re.S)
        if not m: return None, {'parse_error': resp[:200]}
        try: data=json.loads(m.group(0))
        except Exception: return None, {'parse_error': resp[:200]}
    s=data.get('skill') or data.get('selected_skill') or data.get('name')
    if s in ('NONE','none','null',''): s=None
    return s, data

def manifest_prompt(items, query):
    lines='\n'.join(f'- {x["name"]}: {x.get("description","")[:220]}' for x in items)
    return f'''You are selecting an OpenClaw skill for a user request.\nAvailable skills:\n{lines}\n\nUser request: {query}\n\nReturn JSON only with fields: skill (exact skill name or "NONE"), confidence (0-1), reason (short). Pick NONE if no skill is needed.'''

def retrieved_prompt(matches, query):
    payload=json.dumps(matches, ensure_ascii=False)[:5000]
    return f'''You are selecting an OpenClaw skill for a user request. A deterministic retriever has already selected candidates.\nRules:\n- Choose only from candidates where installed is true and recommended_action starts with "read installed" or "use installed".\n- If none are relevant, return skill "NONE".\n- Do not invent skills.\n\nRetrieved candidates JSON:\n{payload}\n\nUser request: {query}\n\nReturn JSON only with fields: skill (exact skill name or "NONE"), confidence (0-1), reason (short).'''

def run_model(model, modes):
    items=load_items(); rows=[]
    for mode in modes:
        for query,gold in TESTS:
            if mode == 'manifest':
                prompt=manifest_prompt(items, query); retrieval_ms=0; matches=[]
            else:
                t=time.perf_counter(); matches=router_search(query, 'hybrid' if mode == 'hybrid_top3' else 'bm25'); retrieval_ms=(time.perf_counter()-t)*1000
                prompt=retrieved_prompt(matches, query)
            resp, model_ms=call_ollama(model, prompt)
            pred, parsed=extract_skill(resp)
            ok=(pred==gold)
            rows.append({'model':model,'mode':mode,'query':query,'gold':gold,'pred':pred,'ok':ok,'retrieval_ms':retrieval_ms,'model_ms':model_ms,'matches':[m.get('name') for m in matches], 'raw':parsed})
            print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
    return rows

def summarize(rows):
    out=[]
    for key in sorted(set((r['model'],r['mode']) for r in rows)):
        part=[r for r in rows if (r['model'],r['mode'])==key]
        no=[r for r in part if r['gold'] is None]; act=[r for r in part if r['gold'] is not None]
        out.append({
            'model':key[0], 'mode':key[1], 'n':len(part),
            'accuracy':sum(r['ok'] for r in part)/len(part),
            'actionable_accuracy':sum(r['ok'] for r in act)/len(act),
            'none_rejection_accuracy':sum(r['ok'] for r in no)/len(no),
            'mean_retrieval_ms':sum(r['retrieval_ms'] for r in part)/len(part),
            'mean_model_ms':sum(r['model_ms'] for r in part)/len(part),
        })
    return out

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--models', nargs='+', default=['gemma4:e2b'])
    ap.add_argument('--modes', nargs='+', default=['manifest','bm25_top3','hybrid_top3'])
    ap.add_argument('--out', default='tmp/local_model_skill_routing_eval_results.json')
    args=ap.parse_args()
    all_rows=[]
    for m in args.models:
        all_rows.extend(run_model(m, args.modes))
    result={'generated_at':'2026-05-13','tests':len(TESTS),'models':args.models,'modes':args.modes,'summary':summarize(all_rows),'rows':all_rows}
    Path(args.out).write_text(json.dumps(result, indent=2, ensure_ascii=False))
    print(json.dumps({'summary':result['summary'], 'out':args.out}, indent=2))
if __name__=='__main__': main()
