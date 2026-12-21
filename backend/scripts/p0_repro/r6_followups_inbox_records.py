"""(참고) H9 흐름에서 A12·A13 후속 행동 ↔ 알림함 ↔ 처리 기록이 함께 남는지 표로 찍는다.

판정 대상: 예정일 적기와 예정일 경과(N28)도 처리 기록에 남아야 한다(나경님 확인 필요 항목).
"""

from scripts.p0_repro._common import CLOSURE, client, notice, verdict

seen_n, seen_r, gaps = set(), set(), []


def step(c, tag, cid, need_record=True):
    items = c.get("/api/notifications").json()
    items = items.get("items", items) if isinstance(items, dict) else items
    newn = [n for n in items if n["notification_id"] not in seen_n]
    seen_n.update(n["notification_id"] for n in newn)
    recs = c.get(f"/api/records?case_id={cid}").json()
    newr = [r for i, r in enumerate(recs) if i not in seen_r]
    seen_r.update(range(len(recs)))
    print(f"{tag:22} 알림={[n['code'] for n in newn]} 기록={len(newr)}건")
    if need_record and not newr:
        gaps.append(tag)


with client() as (c, _):
    k = notice(c, CLOSURE)
    cid = k["case_id"]
    step(c, "공지 ACTION", cid)
    c.put(f"/api/cases/{cid}/refund-plan", json={"expected_refund_on": "2026-12-10"})
    step(c, "예정일 적기", cid)
    c.post("/api/passes/refund-checks", json={"as_of": "2026-12-11T09:00:00+09:00"})
    step(c, "예정일 경과 tick", cid)
    r = c.post(
        f"/api/cases/{cid}/refund-check", json={"response": "partial", "received_amount": 800000}
    ).json()
    print("   next_steps:", [x["code"] + ":" + x["kind"] for x in r["next_steps_detail"]])
    step(c, "일부 80만", cid)
    c.post(f"/api/cases/{cid}/refund-check", json={"response": "not_received"})
    step(c, "못 받음", cid)
    rr = c.post(f"/api/cases/{cid}/re-request")
    print(f"   A12 다시 요청서(첫 요청서 미승인) → {rr.status_code} {rr.json().get('error')}")
    c.post(f"/api/cases/{cid}/refund-check", json={"response": "received"})
    step(c, "다 받음", cid)
print("처리 기록이 없는 단계:", gaps)
verdict(not gaps)
