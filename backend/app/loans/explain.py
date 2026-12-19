"""차용 판단의 '왜 이 판단인지' 설명 — Deep Agents(#20 explain_policy) 실행 경로.

- 판단은 이미 결정형 정책(LangGraph)이 냈다. Deep Agents는 정책 스킬(skills/silence-policy)을
  읽기 전용으로 보고 check_personal_policy 도구로 같은 판단을 확인한 뒤 설명만 만든다
- 설명이 판단과 다르거나 실행이 실패하면 설명을 버린다. 판단·결과물·알림은 바뀌지 않는다
- 모델 키가 없으면 '미실행'으로 기록한다 (키는 시연 환경에서만 넣는다)
- 한 번 만든 설명은 사건에 저장해 다시 부르지 않는다 (비용·재현성)
"""

import os
from pathlib import Path

from app.agents.personal_skill import explain_policy
from app.schemas import RecordKind

from . import service as svc

SKILL_ROOT = Path(
    os.environ.get("PERSONAL_SKILL_ROOT") or Path(__file__).resolve().parents[3] / "skills"
)
QUESTION = (
    "check_personal_policy 도구로 판단을 먼저 확인한 뒤, 사용자에게 왜 이렇게 판단했는지 "
    "두세 문장으로 쉽게 설명해 주세요. 판단을 바꾸거나 다른 판단 이름을 쓰지 마세요. "
    "금액·날짜는 사실에 있는 값만 쓰세요."
)


def explain_case(store, model, case_id: str) -> dict:
    hit = store.get_doc(svc.CASE, case_id)
    if hit is None:
        raise svc.LoanError(404, "not_found", f"판단 기록 없음: {case_id}")
    row = hit[1]
    done = row["meta"].get("explanation")
    if done and done["status"] in ("ok", "dropped"):
        return done
    facts = row["meta"].get("facts")
    if facts is None:
        return {"status": "unavailable", "detail": "이 판단은 설명 대상이 아니에요"}
    if model is None:
        out = {"status": "not_run", "detail": "Personal 설명 미실행 (모델 키 없음)"}
    else:
        # 저장소 잠금 밖에서 부른다 (모델 호출이 느려도 다른 요청을 막지 않게)
        try:
            got = explain_policy(model, facts, SKILL_ROOT, QUESTION)
        except PermissionError:
            raise
        except Exception as e:  # 설명 실패는 판단에 영향 없음
            got = {"failure": type(e).__name__, "plan": None, "explanation": None}
        decided = row["case"]["decision"]
        if got.get("failure") or (got.get("plan") or {}).get("decision") != decided:
            out = {"status": "dropped", "detail": f"설명을 버렸어요 ({got.get('failure')})"}
        else:
            out = {
                "status": "ok",
                "text": got["explanation"],
                "delegations": got.get("delegations", 0),
                "engine": "deep_agents",
            }
    with store.lock:
        cur = store.get_doc(svc.CASE, case_id)[1]
        store.put_doc(svc.CASE, case_id, {**cur, "meta": {**cur["meta"], "explanation": out}})
        store.record(RecordKind.DECIDED, f"[차용 설명] {out['status']}", case_id=case_id)
    return out
