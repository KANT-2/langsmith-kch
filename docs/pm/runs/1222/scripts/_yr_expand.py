import sys, json
from pathlib import Path
ROOT = Path.cwd(); sys.path.insert(0, str(ROOT/"eval/experiments")); sys.path.insert(0, str(ROOT/"backend"))
import hit_at_3 as H
from app.rag.tools import build_searcher
s = build_searcher(H.CORPUS, embedder=None)
# 실험용 일상어 → 법률어 사전 (코드 변경 아님)
LEX = {"빌려준": "소비대차 대주 금전", "빌린": "차주 차용", "빌려": "소비대차", "갚": "변제", "늦": "지체 이행지체", "지연이자": "손해배상 법정이율 금전채무불이행",
       "차용증": "채권증서 반환청구", "원금": "원본 변제충당", "먼저 갚": "변제기전 변제", "권리가 없어": "소멸시효", "몇 년": "소멸시효 기간", "약속한 날": "변제기 반환시기", "돌려받": "환급 반환"}
def expand(q):
    add = [v for k, v in LEX.items() if k in q]
    return q + " " + " ".join(add)
data = H.load_questions(); qs = data["questions"] if isinstance(data, dict) and "questions" in data else data
ids = ["RQ-L01","RQ-L07","RQ-L08","RQ-L09","RQ-L10","RQ-L13","RQ-L14","RQ-P08"]
def rank(q, text):
    f = q["filters"]
    rows = [H.normalize_row(r) for r in s.search(text, 10, mode="bm25", kinds=f.get("kinds"), applies_to=f.get("applies_to"), as_of=f.get("as_of")).rows]
    for i, r in enumerate(rows, 1):
        if any(H.matches(r["id"], g) for g in q["gold"]): return i
# 전체 영향(다른 질문이 나빠지는지)
before = after = 0; worse = []
for q in qs:
    if not q.get("answerable", True): continue
    r0, r1 = rank(q, q["question"]), rank(q, expand(q["question"]))
    b, a = (r0 or 99) <= 3, (r1 or 99) <= 3
    before += b; after += a
    if b and not a: worse.append(q["id"])
    if q["id"] in ids: print(f"{q['id']} 원래 순위={r0} → 법률어 추가 순위={r1}")
print(f"\n전체(정답 있는 질문) Hit@3 개수: {before} → {after}, 나빠진 질문: {worse}")
