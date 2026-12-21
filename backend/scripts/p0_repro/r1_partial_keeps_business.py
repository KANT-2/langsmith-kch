"""1. 일부 환불 뒤 새 폐업 공지에서 업체 경로가 '이미 해결'로 빠지는지.

기대: 남은 환불액(112만)이 있으면 업체(business) 경로를 유지한다.
"""

from scripts.p0_repro._common import CLOSURE, client, due_refund, notice, verdict, won

with client() as (c, store):
    k = notice(c, CLOSURE)
    due_refund(c, k["case_id"])
    r = c.post(
        f"/api/cases/{k['case_id']}/refund-check",
        json={"response": "partial", "received_amount": 800000},
    ).json()
    print("일부 80만 →", r.get("status"), "남은", won(r.get("remaining_amount")))
    print(
        "저장된 해결 기록:",
        [(x.kind, x.route, x.settles_all) for x in store.passes["pass-a"].resolutions],
    )
    k2 = notice(
        c,
        "A필라테스 연남점 안내: 12월 31일자로 폐업 처리되었습니다. "
        "남은 회원권 환불은 개별 연락드립니다.",
    )
    excluded = [(e["route"], e["reason"]) for e in k2.get("excluded_routes", [])]
    print(
        "새 폐업 공지 →",
        k2.get("decision"),
        k2.get("reasons"),
        "routes=",
        k2.get("routes"),
        "excluded=",
        excluded,
    )
    verdict("business" in (k2.get("routes") or []))
