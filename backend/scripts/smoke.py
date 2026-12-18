"""배포 점검: 세션 → S01 공지 → 판정 → 요청서 수정·거절·승인 → 모의 발송함·기록 → 세션 격리.

    uv run python scripts/smoke.py https://<배포 주소>     # 기본 http://localhost:8000

외부 발송 없음(모의 발송함만). 실패하면 어느 단계인지 출력하고 종료 코드 1.
"""

import sys
import time

import httpx

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
CLOSURE = "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다."


def check(cond: bool, what: str) -> None:
    print(("  ok  " if cond else "  FAIL") + f" {what}")
    if not cond:
        sys.exit(1)


def wait_case(c: httpx.Client, url: str) -> dict:
    for _ in range(60):
        r = c.get(url)
        if r.status_code == 200:
            return r.json()
        check(r.status_code == 202, f"사건 처리 중 ({r.status_code})")
        time.sleep(0.5)
    check(False, "사건이 30초 안에 끝나지 않음")
    return {}


def retry_busy(call):
    """처리 마무리 중이면 409 busy + retry_after_s. 그만큼 기다렸다 다시 (API 규약)."""
    for _ in range(10):
        r = call()
        if r.status_code != 409 or r.json().get("error") != "busy":
            return r
        time.sleep(r.json().get("retry_after_s", 1))
    return r


def main() -> None:
    print(f"점검 대상: {BASE}")
    with httpx.Client(base_url=BASE, timeout=60) as anon:
        h = anon.get("/health").json()
        check(h.get("status") == "ok", f"/health {h}")
        check(anon.get("/api/passes").status_code == 401, "세션 없이 /api/passes → 401")

    a = httpx.Client(base_url=BASE, timeout=30)
    b = httpx.Client(base_url=BASE, timeout=30)
    check(a.post("/api/session").status_code == 201, "세션 A 생성")
    check(b.post("/api/session").status_code == 201, "세션 B 생성")
    passes = a.get("/api/passes").json()
    check(len(passes) >= 1, f"예제 이용권 {len(passes)}개")
    pass_id = passes[0]["pass_id"]

    r = a.post("/api/notices", json={"pass_id": pass_id, "body": CLOSURE})
    check(r.status_code == 202, "S01 공지 접수 202")
    acc = r.json()
    case = wait_case(a, acc["case_url"])
    check(case["decision"] == "ACTION", f"S01 판정 {case['decision']} {case['reasons']}")
    drafts = a.get(f"/api/cases/{acc['case_id']}/drafts").json()
    check(len(drafts) >= 1, f"요청서 {len(drafts)}건")

    d0 = drafts[0]
    body = d0["body"] + " 확인 부탁드립니다."
    r = retry_busy(lambda: a.put(f"/api/drafts/{d0['draft_id']}", json={"body": body}))
    check(r.status_code == 201, f"요청서 수정 → 새 버전 201 ({r.status_code} {r.text[:120]})")
    edited = r.json()
    r = retry_busy(lambda: a.post(f"/api/drafts/{edited['draft_id']}/approve"))
    check(
        r.status_code == 200 and r.json()["status"] == "mock_sent",
        f"승인 → 모의 발송 ({r.status_code} {r.text[:120]})",
    )
    check(bool(edited["citations"]), f"요청서 근거 인용 {len(edited['citations'])}건")
    if len(drafts) > 1:
        r = retry_busy(lambda: a.post(f"/api/drafts/{drafts[1]['draft_id']}/reject"))
        check(r.status_code == 200 and r.json()["status"] == "rejected", "요청서 거절 200")
    out = a.get("/api/outbox").json()
    check(len(out) == 1, f"모의 발송함 {len(out)}건")
    kinds = [x["kind"] for x in a.get(f"/api/records?case_id={acc['case_id']}").json()]
    check("mock_sent" in kinds, "처리 기록에 모의 발송 남음")

    check(b.get(f"/api/cases/{acc['case_id']}").status_code == 404, "세션 B는 A의 사건을 못 봄")
    check(b.get("/api/outbox").json() == [], "세션 B 발송함 비어 있음")

    check(a.delete("/api/session").status_code == 204, "세션 A 삭제")
    check(a.get("/api/passes").status_code == 401, "삭제 후 401")
    b.delete("/api/session")
    print("모두 통과")


if __name__ == "__main__":
    main()
