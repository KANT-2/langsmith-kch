import json, sys
from pathlib import Path
ROOT = Path.cwd()
sys.path.insert(0, str(ROOT / "eval" / "experiments")); sys.path.insert(0, str(ROOT / "backend"))
import hit_at_3 as H
from app.rag.tools import build_searcher
s = build_searcher(H.CORPUS, embedder=None)
data = H.load_questions()
qs = data["questions"] if isinstance(data, dict) and "questions" in data else data
corpus = H.load_corpus() if hasattr(H, "load_corpus") else None
src = {}
import glob
for f in glob.glob(str(ROOT / "data/sources/**/*.json"), recursive=True):
    d = json.loads(Path(f).read_text(encoding="utf-8"))
    for a in d.get("articles", []): src[a["article_id"]] = (d["source_id"], a["article"], a.get("heading"), a["text"])
MISS = ["RQ-P08", "RQ-P16", "RQ-L01", "RQ-L07", "RQ-L08", "RQ-L09", "RQ-L10", "RQ-L13", "RQ-L14"]
def rank_in(rows, gold):
    for i, r in enumerate(rows, 1):
        if any(H.matches(r["id"], g) for g in gold): return i
for q in qs:
    if q["id"] not in MISS: continue
    f = q["filters"]
    rows = [H.normalize_row(r) for r in s.search(q["question"], 50, mode="bm25", kinds=f.get("kinds"), applies_to=f.get("applies_to"), as_of=f.get("as_of")).rows]
    rows_nf = [H.normalize_row(r) for r in s.search(q["question"], 50, mode="bm25").rows]
    print(f"\n### {q['id']} | {q['question']}")
    print("   filters:", f, "| gold:", q["gold"])
    print("   gold rank (필터 O, top50):", rank_in(rows, q["gold"]), "| (필터 X):", rank_in(rows_nf, q["gold"]), "| 필터 후 후보 수:", len(rows))
    for g in q["gold"]:
        hit = [k for k in src if H.matches(k, g)]
        for k in hit[:2]:
            sid, art, hd, tx = src[k]; print(f"   정답 {k} [{art} {hd}] {tx[:110]!r}")
        if not hit: print(f"   정답 {g} → 코퍼스에 없음")
    for r in rows[:3]:
        k = r["id"].split("#")[0]; sid, art, hd, tx = src.get(k, ("?", "?", "?", ""))
        print(f"   top: {r['id']} [{art} {hd}] {tx[:70]!r}")
